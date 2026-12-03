"""Prepare the saved mandatory QA obligation after an exact immutable Result.

The actual producer binds an independent Run and Review; it never supplies a
grant, budget hold, passing Gate, dispatch, model result or Manager opinion.
Only the newest signed Manager readiness tuple may select the prepared QA.
"""

from dataclasses import dataclass
from hashlib import sha256
from typing import ClassVar
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.plan_acceptance_policy import PlanAcceptanceResolution
from ai_res.application.plan_execution import lock_plan_worker_assignment
from ai_res.application.plan_verification_plan import PlanVerificationConfig, _acceptance_matches, _author, _digest, _qa_available
from ai_res.application.worker_reviews import schedule_worker_review
from ai_res.db.cas import canonical_json
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec, append_event
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.worker_runs.repository import WORKER_RUN_KIND, NewWorkerRun, WorkerRunRepository
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True)
class PreparedPlanQA:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    source_worker_run_id: UUID
    source_result_id: UUID
    source_context_version_id: UUID
    reviewer_run_id: UUID
    reviewer_context_version_id: UUID
    review_id: UUID
    verification_plan_id: UUID
    manager_decision_id: UUID


def _unavailable() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The exact QA preparation scope is unavailable.")


class PlanQAProducer:
    """A concrete, explicitly configured post-result producer for one QA contract."""

    version: ClassVar[str] = "plan-qa-producer-v1"

    def __init__(self, config: PlanVerificationConfig, *, acceptance: PlanAcceptanceResolution, policy_version: str) -> None:
        if (not isinstance(config, PlanVerificationConfig) or config.mechanism_version != self.version
                or not isinstance(acceptance, PlanAcceptanceResolution) or not policy_version or len(policy_version) > 128
                or scan_secrets(policy_version).found):
            raise ValueError("The QA producer requires its exact registered configuration.")
        self._config, self._acceptance, self._policy_version = config, acceptance, policy_version

    def supports(self, config: PlanVerificationConfig) -> bool:
        """Register actual producer configuration, rather than accepting a version alone."""
        return isinstance(config, PlanVerificationConfig) and config == self._config and config.mechanism_version == self.version

    async def prepare(
        self, session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
        source_worker_run_id: UUID, source_result_id: UUID,
    ) -> PreparedPlanQA:
        """Idempotently prepare one distinct QA+Review in the caller's tenant UoW."""
        config, acceptance = self._config, self._acceptance
        params = {"org": organization_id, "project": project_id, "operation": operation_id,
                  "source": source_worker_run_id, "result": source_result_id, "assignment": assignment_id}
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "QA preparation requires read committed isolation.")
        async with session.begin_nested():
            correlation = await lock_plan_worker_assignment(
                session, assignment_id=assignment_id, operation_id=operation_id, organization_id=organization_id, project_id=project_id,
            )
            if correlation is None:
                raise _unavailable()
            operation = await OperationRepository(session).get(operation_id, lock=True)
            if (operation is None or operation.organization_id != organization_id or operation.project_id != project_id
                    or operation.operation_type != "PLAN_EXECUTION" or operation.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}):
                raise _unavailable()
            task_id = await session.scalar(text("""
                SELECT task_id FROM agents.worker_runs WHERE (organization_id,project_id,operation_id,id)=(:org,:project,:operation,:source)
            """), params)
            if task_id is None:
                raise _unavailable()
            task_version = await session.scalar(text("""
                SELECT t.row_version FROM work.tasks t
                JOIN work.epics epic ON (epic.organization_id,epic.project_id,epic.id)=(t.organization_id,t.project_id,t.epic_id)
                JOIN project.projects project ON (project.organization_id,project.id)=(t.organization_id,t.project_id)
                WHERE (t.organization_id,t.project_id,t.operation_id,t.id)=(:org,:project,:operation,:task)
                  AND t.status IN ('READY','SCHEDULED','IN_PROGRESS') AND epic.status='ACTIVE' AND project.status='ACTIVE'
                FOR NO KEY UPDATE OF t FOR SHARE OF epic,project
            """), params | {"task": task_id})
            if task_version is None:
                raise _unavailable()
            source = (await session.execute(text("""
                SELECT w.context_package_version_id,w.attempt_number,r.payload,r.payload_hash,event.event_id,event.occurred_at
                FROM agents.worker_runs w
                JOIN agents.worker_results r ON (r.organization_id,r.project_id,r.worker_run_id,r.id)=
                    (w.organization_id,w.project_id,w.id,:result)
                JOIN LATERAL (
                    SELECT event_id,occurred_at FROM agents.worker_run_events
                    WHERE worker_run_id=w.id AND event_type='worker_run.result_submitted' ORDER BY aggregate_sequence DESC LIMIT 1
                ) event ON true
                WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:source)
                  AND w.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING')
                  AND r.payload->>'resultStatus'='COMPLETED' AND w.started_with_readiness_evaluation_id IS NOT NULL
                  AND r.contract_version=w.output_contract_version
                FOR NO KEY UPDATE OF w
            """), params)).one_or_none()
            author = await _author(session, source_worker_run_id) if source is not None else None
            if (source is None or author is None or not _acceptance_matches(author, acceptance)
                    or sha256(canonical_json(source.payload).encode()).digest() != bytes(source.payload_hash)):
                raise _unavailable()
            plan = (await session.execute(text("""
                SELECT id,encode(plan_hash,'hex') AS plan_hash,configuration FROM governance.worker_verification_plans
                WHERE (organization_id,project_id,source_worker_run_id,source_task_id,source_context_version_id)=
                    (:org,:project,:source,:task,:context)
                  AND risk_tier='UNKNOWN' AND independent_qa_required
                  AND qa_definition_version_id=:definition AND qa_context_version_id=:qa_context AND model_profile_id=:model
                  AND encode(acceptance_policy_hash,'hex')=:acceptance AND encode(criteria_hash,'hex')=:criteria
                  AND verification_mode=:mode
            """), params | {
                "task": task_id, "context": source.context_package_version_id, "definition": config.qa_definition_version_id,
                "qa_context": config.qa_context_version_id, "model": config.model_profile_id,
                "acceptance": acceptance.policy_hash, "criteria": acceptance.binding.criteria_hash, "mode": config.verification_mode.value,
            })).one_or_none()
            if (plan is None or plan.configuration != config.metadata() or plan.plan_hash != _digest(author, acceptance, config)
                    or not await _qa_available(session, author, config)):
                raise _unavailable()
            raw = (await session.execute(text("""
                SELECT evidence.decision,evidence.assignment_id,evidence.workflow_run_id,evidence.policy_version,
                       evidence.recorded_at,parent.workflow_run_id AS current_run,
                       'plan.read_worker_readiness_input'=ANY(parent.allowed_actions) AS assigned_input
                FROM governance.plan_worker_readiness_decisions evidence
                JOIN platform.operation_execution_assignments parent ON parent.id=:assignment
                WHERE (evidence.organization_id,evidence.project_id,evidence.operation_id,evidence.plan_item_id)=(:org,:project,:operation,:item)
                ORDER BY evidence.ordinal DESC LIMIT 1
            """), params | {"item": acceptance.binding.plan_item_id})).one_or_none()
            if (raw is None or raw.assignment_id != assignment_id or raw.workflow_run_id != raw.current_run
                    or raw.policy_version != self._policy_version or (raw.assigned_input and raw.recorded_at <= source.occurred_at)):
                raise _unavailable()
            try:
                decision = PlanWorkerReadinessDecision.model_validate(raw.decision)
            except ValidationError:
                raise _unavailable() from None
            qa_context = await ContextRepository(session).load(organization_id, project_id, config.qa_context_version_id)
            if (
                decision.outcome, decision.task_id, decision.task_version, decision.plan_version_id, decision.plan_item_id,
                decision.plan_hash, decision.context_package_version_id, decision.context_manifest_hash, decision.worker_definition_version_id,
            ) != (
                "READY", task_id, task_version, acceptance.binding.plan_version_id, acceptance.binding.plan_item_id,
                acceptance.binding.plan_hash, config.qa_context_version_id, qa_context.content_hash, config.qa_definition_version_id,
            ) or not set(decision.evidence_refs) <= {item.ref.version_id for item in qa_context.manifest.items}:
                raise _unavailable()
            approved = await session.scalar(text("""
                SELECT 1 FROM work.plan_executions e
                JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(e.organization_id,e.project_id,e.plan_version_id)
                JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.last_version)=(v.organization_id,v.project_id,v.plan_id,v.version_number)
                JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash)=
                    (e.organization_id,e.project_id,e.decision_id,v.id,v.content_hash)
                WHERE (e.organization_id,e.project_id,e.operation_id,v.id)=(:org,:project,:operation,:plan)
                  AND encode(v.content_hash,'hex')=:hash AND d.decision='APPROVE' AND :item=ANY(d.approved_items)
                FOR SHARE OF p
            """), params | {"plan": decision.plan_version_id, "hash": decision.plan_hash, "item": decision.plan_item_id})
            if approved is None:
                raise _unavailable()
            existing = (await session.execute(text("""
                SELECT qa.id,qa.context_package_version_id,qa.worker_definition_version_id,review.id AS review_id,review.source_result_id
                FROM agents.worker_runs qa LEFT JOIN governance.worker_result_reviews review ON review.reviewer_worker_run_id=qa.id
                WHERE (qa.organization_id,qa.project_id,qa.operation_id,qa.task_id,qa.derived_from_worker_run_id)=
                    (:org,:project,:operation,:task,:source) AND qa.derivation_reason='INDEPENDENT_REVIEW'
                ORDER BY qa.id
            """), params | {"task": task_id})).all()
            if existing:
                if (len(existing) != 1 or existing[0].review_id is None
                        or (existing[0].context_package_version_id, existing[0].worker_definition_version_id, existing[0].source_result_id)
                        != (config.qa_context_version_id, config.qa_definition_version_id, source_result_id)):
                    raise _unavailable()
                return PreparedPlanQA(organization_id, project_id, operation_id, source_worker_run_id, source_result_id,
                                      source.context_package_version_id, existing[0].id, config.qa_context_version_id,
                                      existing[0].review_id, plan.id, decision.decision_id)
            # The owning Operation and Task locks serialize allocation with
            # competing Run insertion; the Task-scoped UNIQUE is the backstop.
            last_attempt = await session.scalar(text("""
                SELECT attempt_number FROM agents.worker_runs WHERE (organization_id,project_id,task_id)=(:org,:project,:task)
                ORDER BY attempt_number DESC LIMIT 1
            """), params | {"task": task_id})
            if type(last_attempt) is not int or last_attempt < source.attempt_number or last_attempt >= 2**31 - 1:
                raise _unavailable()
            definition = (await session.execute(text("""
                SELECT input_contract_version,output_contract_version FROM agents.worker_definition_versions WHERE id=:definition
            """), {"definition": config.qa_definition_version_id})).one()
            runs = WorkerRunRepository(session)
            reviewer, _ = await runs.create(NewWorkerRun(
                organization_id, project_id, operation_id, task_id, config.qa_definition_version_id, config.qa_context_version_id,
                definition.input_contract_version, definition.output_contract_version, derived_from_worker_run_id=source_worker_run_id,
                derivation_reason="INDEPENDENT_REVIEW", attempt_number=last_attempt + 1,
            ), EventSpec("worker_run.created", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,), causation_id=source.event_id))
            derived = await append_event(
                session, WORKER_RUN_KIND, aggregate_id=reviewer.id, organization_id=organization_id, project_id=project_id,
                operation_id=operation_id, expected_version=reviewer.row_version,
                spec=EventSpec("worker_run.derived", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,), {
                    "sourceWorkerRunId": str(source_worker_run_id), "derivedWorkerRunId": str(reviewer.id), "derivationReason": "INDEPENDENT_REVIEW",
                }, causation_id=source.event_id),
            )
            review = await schedule_worker_review(session, source_result_id=source_result_id, reviewer_run_id=reviewer.id, correlation_id=correlation)
            current = await runs.get(reviewer.id)
            if current is None:
                raise _unavailable()
            await runs.transition(current, "PREPARING", EventSpec(
                "worker_run.preparation_started", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,), causation_id=derived.event_id,
                from_status=current.status, to_status="PREPARING",
            ))
            return PreparedPlanQA(organization_id, project_id, operation_id, source_worker_run_id, source_result_id,
                                  source.context_package_version_id, reviewer.id, config.qa_context_version_id,
                                  review.id, plan.id, decision.decision_id)
