"""Evaluate a prepared root PRIMARY without inventing missing Gate authority."""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from jsonschema.exceptions import SchemaError
from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.plan_completeness import load_plan_completeness
from ai_res.application.plan_execution import lock_plan_worker_assignment
from ai_res.application.plan_verification_plan import VerificationPlanMechanism, load_plan_verification_plan, record_plan_verification_plan
from ai_res.application.readiness_dispatch import load_bound_gate_plan_item, load_primary_manager_assessment, locked_task_predecessors_complete
from ai_res.application.rules import FACT_SCHEMA, sealed_context_facts
from ai_res.application.worker_coordination_authority import (
    CoordinationRunScope,
    HandoffGateReservation,
    coordination_run_purpose,
    lock_handoff_gate_reservation,
)
from ai_res.application.worker_dispatch import WorkerGrantScope, record_plan_worker_dispatch, worker_grant_policy_request
from ai_res.application.worker_runtime_readiness import load_worker_runtime_readiness
from ai_res.db.session import UnitOfWork
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, Verdict
from ai_res.modules.readiness.repository import NewCheck, NewEvaluation, ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, TaskRevision, WorkerGrantRef
from ai_res.modules.rules.engine import EvaluationStatus, evaluate_rules
from ai_res.modules.rules.registry import RuleRegistry
from ai_res.modules.rules.repository import RulesRepository
from ai_res.modules.rules.types import EvaluationScope, canonical_hash
from ai_res.modules.worker_runs.repository import WorkerRunRepository, WorkerRunRow
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import AuditOutcome, AuditRecord, Effect
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

if TYPE_CHECKING:
    from ai_res.application.plan_primary_producer import PlanPrimaryProducerConfig, PreparedPrimaryAuthority
    from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy

_EVALUATED = metrics.get_meter(__name__).create_counter("ai_res.plan.primary_gate.evaluated")
_EVALUATOR_VERSION = "plan-primary-gate-v2"


@dataclass(frozen=True, slots=True)
class EvaluatedPrimaryAuthority:
    evaluation_id: UUID
    dispatch: WorkerDispatch | None


@dataclass(frozen=True, slots=True)
class _GateFacts:
    snapshot: GateSnapshot
    evaluation: NewEvaluation
    checks: tuple[NewCheck, ...]
    outputs: WorkerOutputContracts
    authority_expires_at: datetime


def _check(code: CheckCode, passed: bool, reason: str, *, details: dict[str, Any] | None = None) -> NewCheck:
    return NewCheck(
        code.value, Verdict.PASS.value if passed else Verdict.FAIL.value,
        "INFO" if passed else "HIGH", reason_code=None if passed else reason,
        details={} if details is None else details,
    )


async def _facts(
    session: AsyncSession, policy: "PlanWorkerGrantPolicy", config: "PlanPrimaryProducerConfig",
    authority: "PreparedPrimaryAuthority", run: WorkerRunRow, *, evaluation_number: int,
    verification_mechanism: VerificationPlanMechanism | None = None,
    runtime_managed_versions: ManagedVersions | None = None, record_verification_plan: bool = True,
    handoff_decision_id: UUID | None = None,
) -> _GateFacts:
    bound = (await session.execute(text("""
        SELECT d.status AS definition_status,d.output_schema_id,d.output_schema_version,d.acceptance_schema,d.runtime_profile_version,
               g.scope_snapshot,g.scope_hash,g.expires_at,g.policy_version,p.profile_version,
               b.budget_profile_version,b.max_total_tokens,b.max_cost,b.currency,w.output_contract_version,
               w.derivation_reason,w.derived_from_worker_run_id
        FROM agents.worker_runs w
        JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
        JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
            (w.organization_id,w.project_id,w.id,:grant)
        JOIN platform.model_profiles p ON p.id::text=g.scope_snapshot->>'modelProfileId'
        JOIN execution.worker_run_budgets b ON (b.organization_id,b.project_id,b.worker_run_id,b.grant_id)=
            (g.organization_id,g.project_id,g.worker_run_id,g.id)
        WHERE (w.organization_id,w.project_id,w.id,w.status)=(:org,:project,:run,:status)
    """), {"org": run.organization_id, "project": run.project_id, "run": run.id, "grant": authority.grant_id, "status": run.status})).one_or_none()
    if bound is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The prepared PRIMARY grant or budget changed.")
    scope = WorkerGrantScope.model_validate(bound.scope_snapshot)
    scope_hash = bytes(bound.scope_hash).hex()
    context = await ContextRepository(session).load(run.organization_id, run.project_id, run.context_package_version_id)
    completeness = await load_plan_completeness(
        session, organization_id=run.organization_id, project_id=run.project_id, task_id=run.task_id, context=context,
    )
    sources_current = await context_resources_current(session, context, lock=True)
    plan = (await session.execute(text("""
        SELECT t.epic_id,t.row_version,item.item_id,execution.plan_version_id,encode(v.content_hash,'hex') AS plan_hash,
               latest.decision->>'semanticPolicyVersion' AS semantic_version
        FROM work.tasks t
        JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
            (t.organization_id,t.project_id,t.operation_id,t.id)
        JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
            (item.organization_id,item.project_id,item.operation_id)
        JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=
            (execution.organization_id,execution.project_id,execution.plan_version_id)
        JOIN governance.plan_worker_readiness_decisions latest
          ON (latest.organization_id,latest.project_id,latest.operation_id,latest.plan_item_id)=
             (item.organization_id,item.project_id,item.operation_id,item.item_id)
        WHERE (t.organization_id,t.project_id,t.operation_id,t.id)=(:org,:project,:operation,:task)
        ORDER BY latest.ordinal DESC LIMIT 1 FOR SHARE OF t
    """), {"org": run.organization_id, "project": run.project_id, "operation": run.operation_id, "task": run.task_id})).one_or_none()
    if plan is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The approved PRIMARY plan binding is unavailable.")
    task = TaskRevision(
        task_id=run.task_id, task_version=plan.row_version, plan_version_id=plan.plan_version_id,
        plan_item_id=plan.item_id, plan_hash=plan.plan_hash,
        context_package_version_id=run.context_package_version_id, context_manifest_hash=context.content_hash,
    )
    base = GateSnapshot(
        organization_id=run.organization_id, project_id=run.project_id, operation_id=run.operation_id, worker_run_id=run.id,
        task=task, definition_version_id=run.worker_definition_version_id, policy_engine_version=config.policy_version,
        ruleset_hash="", grant_set_hash=scope_hash, tool_registry_hash=canonical_hash(sorted(config.tools)),
        tool_allowlist_hash=canonical_hash(sorted(config.tools)), output_contract_hash="",
        budget_profile_hash=canonical_hash({
            "profileVersion": bound.budget_profile_version,
            "maxTotalTokens": bound.max_total_tokens,
            "maxCost": None if bound.max_cost is None else str(bound.max_cost),
            "currency": bound.currency,
        }),
        dependency_hash="", runtime_profile_hash=canonical_hash({
            "profileId": str(scope.model_profile_id), "profileVersion": bound.profile_version,
            "workerRuntimeProfileVersion": bound.runtime_profile_version,
            "classification": scope.classification, "egressPolicy": scope.egress_policy,
        }),
        manager_assessment_id=None, semantic_policy_version=plan.semantic_version, completeness_hash=completeness.snapshot_hash,
        worker_grant=WorkerGrantRef(authority.grant_id, scope_hash),
        handoff_decision_id=handoff_decision_id,
    )
    plan_item = await load_bound_gate_plan_item(session, base, epic_id=plan.epic_id, operation_type="PLAN_EXECUTION")
    if plan_item is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The approved PRIMARY PlanItem is unavailable.")
    snapshot = replace(base, dependency_hash=canonical_hash(sorted(str(item) for item in plan_item.predecessors)))
    manager = await load_primary_manager_assessment(session, snapshot, required=True)
    assert manager is not None
    snapshot = replace(snapshot, manager_assessment_id=manager.id)

    ruleset_hash = canonical_hash({"registryUnavailable": True})
    rule_status = None
    try:
        rules = await RuleRegistry(session, FACT_SCHEMA).snapshots()
        ruleset_hash = canonical_hash([rule.to_dict() for rule in rules])
        rule_status = evaluate_rules(
            rules, sealed_context_facts(context),
            EvaluationScope(run.organization_id, run.project_id, "CONTEXT_PACKAGE_VERSION", context.version_id, "CONTEXT_ASSESSMENT"),
            utc_now(),
        ).status
    except ProblemError as error:
        if error.code is not ErrorCode.STATE_TRANSITION_NOT_ALLOWED:
            raise
    except ValueError:
        # Invalid evaluator inputs are a recorded failure; database errors
        # still abort the transaction rather than masquerading as a verdict.
        pass
    snapshot = replace(snapshot, ruleset_hash=ruleset_hash)
    try:
        outputs = WorkerOutputContracts({(bound.output_schema_id, bound.output_schema_version): bound.acceptance_schema})
    except (SchemaError, ValueError):
        outputs = WorkerOutputContracts({})
    output_hash = outputs.fingerprint(OutputContractRef(
        run.worker_definition_version_id, bound.output_contract_version, bound.output_schema_id, bound.output_schema_version,
    ))
    snapshot = replace(snapshot, output_contract_hash="" if output_hash is None else output_hash.hex())
    acceptance = None if config.acceptance_policy is None else config.acceptance_policy.resolve(
        plan_version_id=plan.plan_version_id, plan_hash=plan.plan_hash, item=plan_item,
    )
    snapshot = replace(snapshot, acceptance_policy_hash=None if config.acceptance_policy is None else config.acceptance_policy.fingerprint)
    grant = await policy.revalidate_for_gate(session, worker_grant_policy_request(run, scope, bound.expires_at))
    grant_allowed = grant.effect is Effect.ALLOW and grant.policy_version == bound.policy_version == config.policy_version
    risk = None
    independent_qa = bound.derivation_reason == "INDEPENDENT_REVIEW"
    risk_source_id = run.id
    if independent_qa:
        source = await session.scalar(text("""
            SELECT review.source_worker_run_id FROM governance.worker_result_reviews review
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                (review.organization_id,review.project_id,review.source_worker_run_id)
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.id)=
                (source.organization_id,source.project_id,source.id,review.source_result_id)
            WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id,source.id)=(:org,:project,:run,:source)
              AND source.operation_id=:operation AND source.task_id=:task
              AND source.context_package_version_id<>:context AND result.payload->>'resultStatus'='COMPLETED'
              AND source.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING')
              AND review.visible_result_reason IS NULL
            FOR SHARE OF source
        """), {"org": run.organization_id, "project": run.project_id, "run": run.id,
               "source": bound.derived_from_worker_run_id, "operation": run.operation_id,
               "task": run.task_id, "context": run.context_package_version_id})
        if source is None or config.verification_plan is None or (
            run.worker_definition_version_id, run.context_package_version_id, scope.model_profile_id,
            scope.classification, scope.egress_policy, scope.budget_profile_version,
        ) != (
            config.verification_plan.qa_definition_version_id, config.verification_plan.qa_context_version_id,
            config.verification_plan.model_profile_id, config.verification_plan.classification,
            config.verification_plan.egress_policy, config.verification_plan.budget_profile_version,
        ):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The exact independent QA obligation is unavailable.")
        risk_source_id = source
    if acceptance is not None and config.verification_plan is not None:
        if grant_allowed and record_verification_plan and not independent_qa:
            try:
                await record_plan_verification_plan(
                    session, worker_run_id=run.id, acceptance=acceptance, config=config.verification_plan, correlation_id=uuid4(),
                )
            except ProblemError as error:
                if error.code not in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                    raise
                # A known unavailable QA resource is a deterministic veto. A
                # storage failure or conflicting immutable obligation propagates.
        risk = await load_plan_verification_plan(
            session, worker_run_id=risk_source_id, acceptance=acceptance, config=config.verification_plan, mechanism=verification_mechanism,
        )
        snapshot = replace(snapshot, verification_plan_hash=risk.snapshot_hash)
    coordinated_purpose = await coordination_run_purpose(
        session, organization_id=run.organization_id, project_id=run.project_id, worker_run_id=run.id,
        handoff_decision_id=handoff_decision_id,
        delegated_origin=plan_item.delegated_coordination if bound.derivation_reason is None else None,
    )
    purpose = coordinated_purpose or ("INDEPENDENT_QA" if independent_qa else "PRIMARY")
    runtime = await load_worker_runtime_readiness(
        session, definition_version_id=run.worker_definition_version_id, scope=scope, run_purpose=purpose,
        managed_versions=runtime_managed_versions,
    )
    snapshot = replace(snapshot, runtime_readiness_hash=runtime.snapshot_hash, coordination_run_purpose=coordinated_purpose)
    budget = config.budget
    expected_budget = (
        config.budget_profile_version, budget.max_total_tokens, budget.max_cost, budget.currency if budget.max_cost is not None else None,
    )
    stored_budget = (bound.budget_profile_version, bound.max_total_tokens, bound.max_cost, bound.currency)
    checks = () if rule_status is None else (
        _check(CheckCode.TASK, True, "TASK_UNAVAILABLE"),
        _check(CheckCode.PLAN, True, "PLAN_UNAVAILABLE"),
        _check(CheckCode.WORKER, bound.definition_status == "ACTIVE", "WORKER_DEFINITION_UNAVAILABLE"),
        _check(CheckCode.CONTEXT, context.content_hash == task.context_manifest_hash, "CONTEXT_MANIFEST_CHANGED"),
        _check(CheckCode.SOURCES, sources_current, "CONTEXT_SOURCES_UNAVAILABLE"),
        _check(
            CheckCode.COMPLETENESS, completeness.ready,
            "COMPLETENESS_BLOCKED" if completeness.authority_available else "COMPLETENESS_AUTHORITY_UNAVAILABLE",
            details={"authorityAvailable": completeness.authority_available,
                     "blockers": [{"kind": item.kind, "id": str(item.id)} for item in completeness.blockers]},
        ),
        _check(CheckCode.RULES, rule_status is EvaluationStatus.PASS, "RULES_NOT_SATISFIED", details={"status": rule_status.value}),
        _check(CheckCode.GRANT, grant_allowed, "WORKER_GRANT_UNAVAILABLE"),
        NewCheck(CheckCode.TOOLS, Verdict.NOT_APPLICABLE, "INFO") if not config.tools and not scope.tools
        else _check(CheckCode.TOOLS, False, "TOOL_REGISTRY_BINDING_UNAVAILABLE"),
        _check(
            CheckCode.OUTPUT, output_hash is not None and acceptance is not None and bool(plan_item.expected_output and plan_item.expected_output.strip()),
            ("WORKER_OUTPUT_SCHEMA_INVALID" if output_hash is None else "EXPECTED_OUTPUT_UNAVAILABLE"
             if not plan_item.expected_output or not plan_item.expected_output.strip() else "OUTPUT_VERIFICATION_METHODS_UNAVAILABLE"),
            details={} if acceptance is None else acceptance.details(),
        ),
        _check(
            CheckCode.BUDGET,
            stored_budget == expected_budget and bound.expires_at > utc_now(),
            "WORKER_BUDGET_BINDING_MISMATCH",
        ),
        _check(CheckCode.DEPENDENCIES, await locked_task_predecessors_complete(session, snapshot, plan_item.predecessors), "TASK_PREDECESSORS_INCOMPLETE"),
        _check(
            CheckCode.RISK, risk is not None and risk.ready, "RISK_VERIFICATION_AUTHORITY_UNAVAILABLE",
            details={} if risk is None else {
                "verificationPlanId": None if risk.plan is None else str(risk.plan.id), "verificationPlanHash": risk.snapshot_hash,
                "riskTier": risk.risk_tier.value, "verificationMode": risk.verification_mode.value,
                "independentQaRequired": risk.independent_qa_required,
            },
        ),
        _check(CheckCode.RUNTIME, runtime.ready, runtime.reason_code or "RUNTIME_PROFILE_BINDING_UNAVAILABLE", details=runtime.details()),
    )
    evaluation = NewEvaluation(
        worker_run_id=run.id, evaluation_number=evaluation_number,
        evaluation_status="EVALUATOR_ERROR" if rule_status is None else "COMPLETED",
        gate_outcome=None if rule_status is None else "BLOCKED",
        snapshot_hash=snapshot.digest(), task_version=task.task_version, worker_definition_version_id=run.worker_definition_version_id,
        context_package_version_id=run.context_package_version_id, ruleset_version=snapshot.ruleset_hash,
        policy_engine_version=config.policy_version, grant_snapshot_ref=WorkerGrantRef(authority.grant_id, scope_hash).as_snapshot_ref(),
        tool_allowlist_snapshot=sorted(config.tools), output_contract_version=bound.output_contract_version,
        budget_profile_version=config.budget_profile_version,
        dependency_snapshot={"predecessors": sorted(str(item) for item in plan_item.predecessors)},
        evaluator_version=_EVALUATOR_VERSION, evaluated_at=utc_now(), plan_version_id=task.plan_version_id,
    )
    return _GateFacts(snapshot, evaluation, checks, outputs, bound.expires_at)


async def evaluate_prepared_primary(
    factory: async_sessionmaker[AsyncSession], policy: "PlanWorkerGrantPolicy", config: "PlanPrimaryProducerConfig",
    authority: "PreparedPrimaryAuthority", *, assignment_id: UUID, previous_evaluation_id: UUID | None = None,
    verification_mechanism: VerificationPlanMechanism | None = None,
    runtime_managed_versions: ManagedVersions | None = None,
    handoff: HandoffGateReservation | None = None,
) -> EvaluatedPrimaryAuthority:
    """Refresh persisted facts and reuse the existing atomic Gate/dispatch command."""
    if config.lease_lifetime is None:
        raise ValueError("PRIMARY Gate requires an explicit lease lifetime.")
    requested_at = utc_now()
    result: tuple[UUID, WorkerDispatch | None] | None = None
    coordinated_ready = False
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(authority.organization_id, authority.project_id)
        # Rules mutations take the registry lock before other authority locks.
        await RulesRepository(uow.session).lock_registry()
        model_ids = set() if config.model_profile_id is None else {config.model_profile_id}
        if config.verification_plan is not None:
            model_ids.add(config.verification_plan.model_profile_id)
        for model_id in sorted(model_ids):
            await lock_profile_lifecycle(uow.session, model_id, shared=True)
        parent = await lock_plan_worker_assignment(
            uow.session, assignment_id=assignment_id, operation_id=authority.operation_id,
            organization_id=authority.organization_id, project_id=authority.project_id,
        )
        if parent is None or await OperationRepository(uow.session).get(authority.operation_id, lock=True) is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The prepared PRIMARY assignment is unavailable.")
        run = await WorkerRunRepository(uow.session).get(authority.worker_run_id)
        if run is None or run.operation_id != authority.operation_id:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The prepared PRIMARY candidate is unavailable.")
        handoff_expiry = None
        handoff_decision_id = None
        if handoff is not None:
            handoff_decision_id = handoff.decision_id
            handoff_expiry = await lock_handoff_gate_reservation(uow.session, CoordinationRunScope(
                authority.organization_id, authority.project_id, authority.operation_id, run.id, authority.grant_id,
            ), assignment_id, handoff)
        evaluation_number = 1
        expired_ready = False
        if previous_evaluation_id is not None:
            previous = (await uow.session.execute(text("""
                SELECT e.evaluation_number, e.gate_outcome
                FROM agents.worker_runs w
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
                LEFT JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id)=(w.id,e.id)
                WHERE (w.id,e.id)=(:run,:previous)
                  AND w.started_with_readiness_evaluation_id IS NULL
                  AND ((w.status='WAITING_FOR_GATE' AND e.evaluation_status='EVALUATOR_ERROR' AND e.gate_outcome IS NULL)
                    OR (w.status='WAITING_FOR_GATE' AND (e.evaluation_status,e.gate_outcome)=('COMPLETED','READY')
                        AND lease.expires_at<=clock_timestamp())
                    OR (w.status='BLOCKED' AND e.evaluation_status='COMPLETED' AND e.gate_outcome='BLOCKED'))
            """), {"run": run.id, "previous": previous_evaluation_id})).one_or_none()
            if previous is None:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The previous PRIMARY evaluation is no longer retryable.")
            evaluation_number = previous.evaluation_number + 1
            expired_ready = previous.gate_outcome == "READY"
        elif run.status != "PREPARING" and (
            run.status != "WAITING_FOR_GATE" or not await uow.session.scalar(text("""
                SELECT 1 FROM agents.worker_runs w WHERE w.id=:run AND w.latest_readiness_evaluation_id IS NULL
            """), {"run": run.id}) or await coordination_run_purpose(
                uow.session, organization_id=run.organization_id, project_id=run.project_id, worker_run_id=run.id,
                handoff_decision_id=handoff_decision_id,
            ) is None
        ):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The Worker candidate is no longer preparing.")
        facts = await _facts(
            uow.session, policy, config, authority, run, evaluation_number=evaluation_number, verification_mechanism=verification_mechanism,
            runtime_managed_versions=runtime_managed_versions,
            handoff_decision_id=handoff_decision_id,
        )
        if (run.status == "BLOCKED" or expired_ready) and facts.evaluation.evaluation_status == "EVALUATOR_ERROR":
            # Keep prior denial or expiration effective while retaining the
            # failed reassessment for operators.
            await SqlAuditWriter(uow.session).write(AuditRecord(
                action="READINESS_RETRY_FAILED", outcome=AuditOutcome.FAILED, actor_type="SYSTEM",
                resource_type="WORKER_RUN", resource_id=str(run.id), request_id=str(parent),
                organization_id=str(run.organization_id), project_id=str(run.project_id), reason_code="EVALUATOR_ERROR",
                details={"previousEvaluationId": str(previous_evaluation_id)},
            ))
        else:
            result = await record_plan_worker_dispatch(
                uow.session, operation_assignment_id=assignment_id, evaluation=facts.evaluation, checks=facts.checks,
                snapshot=facts.snapshot, output_contracts=facts.outputs, lifetime=config.lease_lifetime,
                authority_expires_at=facts.authority_expires_at if handoff_expiry is None else min(facts.authority_expires_at, handoff_expiry),
                correlation_id=uuid4(), requested_at=requested_at,
                previous_blocked_evaluation_id=previous_evaluation_id if run.status == "BLOCKED" else None,
                previous_prepared_error_evaluation_id=previous_evaluation_id if run.status == "WAITING_FOR_GATE" and not expired_ready else None,
                previous_expired_evaluation_id=previous_evaluation_id if expired_ready else None,
                runtime_managed_versions=runtime_managed_versions,
            )
            if facts.snapshot.coordination_run_purpose is not None:
                coordinated_ready = await ReadinessRepository(uow.session).outcome(result[0]) == ("COMPLETED", "READY")
    if result is None:
        _EVALUATED.add(1, {"outcome": "evaluator_error"})
        raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "The PRIMARY reassessment could not complete.")
    evaluation_id, dispatch = result
    if facts.evaluation.evaluation_status == "EVALUATOR_ERROR":
        outcome = "evaluator_error"
    else:
        outcome = "ready" if dispatch is not None or coordinated_ready else "blocked"
    _EVALUATED.add(1, {"outcome": outcome})
    return EvaluatedPrimaryAuthority(evaluation_id, dispatch)
