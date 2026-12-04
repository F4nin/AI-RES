"""Opt-in, live Plan QA consumer and its exact signed first-entry composition.

The trusted host installs input_delivery on its Worker listener in the same
lifecycle as running(). No process is started merely by constructing this
object. Registry, content Policy and model-call Policy remain independent;
the host's governed Gateway must disable paid retries explicitly.
"""

import asyncio
import logging
import math
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import worker_context_resources
from ai_res.application.plan_acceptance_policy import PlanAcceptanceResolution
from ai_res.application.plan_primary_gate import evaluate_prepared_primary
from ai_res.application.plan_primary_producer import PlanPrimaryProducerConfig, PreparedPrimaryAuthority
from ai_res.application.plan_qa_authority import PlanQAAuthorityPreparer
from ai_res.application.plan_qa_producer import PlanQAProducer
from ai_res.application.plan_verification_plan import PlanVerificationConfig
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.plan_worker_result_consumer import (
    PENDING_DECISION_SQL,
    PlanWorkerResultConsumer,
    WorkerResultConsumerBinding,
    WorkerResultConsumerGrant,
    WorkerResultConsumerPolicy,
)
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.qa_input_content_admission import QAContentPolicy, RequirementQAContentAdmission
from ai_res.application.worker_dispatch import WorkerGrantScope, worker_grant_policy_request
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartPurpose
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute, RegisteredQAInputAdmission, WorkerInputDelivery
from ai_res.application.worker_runtime_readiness import load_worker_runtime_readiness
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.llm.registry import ModelRegistry
from ai_res.llm.types import Capability
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

log = logging.getLogger(__name__)
_PROCESSED = metrics.get_meter(__name__).create_counter("ai_res.plan.qa_execution.processed")
_DEFER = frozenset({ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.VERSION_CONFLICT,
                    ErrorCode.STATE_TRANSITION_NOT_ALLOWED, ErrorCode.VALIDATION_ERROR, ErrorCode.OPERATION_NOT_READY,
                    ErrorCode.POLICY_ENGINE_UNAVAILABLE, ErrorCode.DEPENDENCY_UNAVAILABLE})
_PURPOSE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}\Z")


@dataclass(frozen=True, slots=True)
class PlanQAExecutionConfig:
    organization_id: UUID
    project_id: UUID
    namespace: str
    gate: PlanPrimaryProducerConfig
    acceptance: PlanAcceptanceResolution
    model_route: QAInputModelRoute
    qa_output: OutputContractRef
    managed_versions: ManagedVersions | None
    policy_timeout_seconds: float
    input_timeout_seconds: float
    content_byte_limit: int
    processing_timeout_seconds: float
    max_page_size: int
    poll_interval_seconds: float


@dataclass(frozen=True, slots=True)
class PlanQAExecutionResult:
    event_id: UUID
    source_worker_run_id: UUID
    source_result_id: UUID
    reviewer_run_id: UUID
    evaluation_id: UUID
    evaluation_status: str
    gate_outcome: str | None
    dispatch: WorkerDispatch | None


@dataclass(frozen=True, slots=True)
class _SourceSubmission:
    id: UUID
    result_id: UUID
    operation_id: UUID
    assignment_id: UUID


async def _matches_item(session: AsyncSession, cfg: PlanQAExecutionConfig, run_id: UUID) -> bool:
    return await session.scalar(text("""
        SELECT EXISTS(SELECT 1 FROM agents.worker_runs w
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
                (w.organization_id,w.project_id,w.operation_id)
            JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
                (execution.organization_id,execution.project_id,execution.plan_version_id)
            WHERE (w.organization_id,w.project_id,w.id,item.item_id,version.id)=(:org,:project,:run,:item,:plan)
              AND encode(version.content_hash,'hex')=:hash)
    """), {"org": cfg.organization_id, "project": cfg.project_id, "run": run_id,
           "item": cfg.acceptance.binding.plan_item_id, "plan": cfg.acceptance.binding.plan_version_id,
           "hash": cfg.acceptance.binding.plan_hash}) is True


class _ScopedResultPolicy:
    """Narrow the real result Policy to this immutable PlanItem in both phases."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], config: PlanQAExecutionConfig, policy: WorkerResultConsumerPolicy) -> None:
        self._factory, self._config, self._policy = factory, config, policy

    async def authorize(self, binding: WorkerResultConsumerBinding) -> WorkerResultConsumerGrant | None:
        cfg = self._config
        if binding.stage not in {"SUBMISSION", "DECISION"} or (binding.organization_id, binding.project_id) != (cfg.organization_id, cfg.project_id):
            return None
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(cfg.organization_id, cfg.project_id)
            if not await _matches_item(uow.session, cfg, binding.worker_run_id):
                return None
        return await self._policy.authorize(binding)

    async def revalidate(self, session: AsyncSession, grant: WorkerResultConsumerGrant) -> bool:
        return (await _matches_item(session, self._config, grant.binding.worker_run_id)
                and await self._policy.revalidate(session, grant) is True)


class PlanQAExecution:
    """Own the actual guarded result -> QA grant -> Gate -> first-input chain."""

    version: str = PlanQAProducer.version

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], config: PlanQAExecutionConfig, *, policy: PlanWorkerGrantPolicy,
        result_policy: WorkerResultConsumerPolicy, content_policy: QAContentPolicy, authority: WorkerInputAuthority,
        contracts: WorkerContracts, outputs: WorkerOutputContracts, load_registry: Callable[[], Awaitable[ModelRegistry]],
    ) -> None:
        gate, route, acceptance = config.gate, config.model_route, config.acceptance
        qa = gate.verification_plan
        if (not isinstance(qa, PlanVerificationConfig) or not isinstance(policy, PlanWorkerGrantPolicy)
                or not isinstance(authority, WorkerInputAuthority) or not isinstance(contracts, WorkerContracts)
                or not isinstance(outputs, WorkerOutputContracts) or not callable(load_registry)
                or not callable(getattr(content_policy, "authorize", None)) or not callable(getattr(content_policy, "revalidate", None))
                or not callable(getattr(result_policy, "authorize", None)) or not callable(getattr(result_policy, "revalidate", None))
                or not all(isinstance(value, UUID) for value in (config.organization_id, config.project_id))
                or not config.namespace or len(config.namespace) > 255 or scan_secrets(config.namespace).found
                or type(config.max_page_size) is not int or config.max_page_size < 1
                or type(config.content_byte_limit) is not int or config.content_byte_limit < 1
                or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0
                       for value in (config.policy_timeout_seconds, config.input_timeout_seconds,
                                     config.processing_timeout_seconds, config.poll_interval_seconds))
                or gate.acceptance_policy is None or acceptance.binding not in gate.acceptance_policy.bindings
                or (acceptance.policy_version, acceptance.policy_hash) != (gate.acceptance_policy.version, gate.acceptance_policy.fingerprint)
                or gate.lease_lifetime is None or gate.tools
                or (gate.model_profile_id, gate.classification, gate.egress_policy, gate.budget_profile_version, gate.budget) !=
                   (qa.model_profile_id, qa.classification, qa.egress_policy, qa.budget_profile_version, qa.budget)
                or (route.profile_id, route.classification, route.egress.value, route.budget_profile_version) !=
                   (qa.model_profile_id, qa.classification, qa.egress_policy, qa.budget_profile_version)
                or type(route.profile_version) is not int or route.profile_version < 1
                or type(route.max_output_tokens) is not int or route.max_output_tokens < 1
                or not isinstance(route.purpose, str) or _PURPOSE.fullmatch(route.purpose) is None or scan_secrets(route.purpose).found
                or isinstance(route.timeout_seconds, bool) or not math.isfinite(route.timeout_seconds) or route.timeout_seconds <= 0
                or config.qa_output.definition_version_id != qa.qa_definition_version_id
                or outputs.fingerprint(config.qa_output) is None):
            raise ValueError("Plan QA execution requires exact connected Policy, content, model, output and acceptance configuration.")
        self._factory, self._config, self._qa, self._policy, self._outputs = factory, config, qa, policy, outputs
        self._load_registry = load_registry
        self._task: asyncio.Task[None] | None = None
        self._producer = PlanQAProducer(qa, acceptance=acceptance, policy_version=gate.policy_version)
        self._preparer = PlanQAAuthorityPreparer(
            factory, policy, self._producer, qa, policy_version=gate.policy_version,
            grant_lifetime=gate.grant_lifetime, actions=gate.actions, authorization_timeout_seconds=config.policy_timeout_seconds,
        )
        self._consumer = PlanWorkerResultConsumer(
            factory, _ScopedResultPolicy(factory, config, result_policy), contracts, outputs, namespace=config.namespace,
            timeout_seconds=config.processing_timeout_seconds, max_page_size=config.max_page_size,
        )
        self._start_source = PlanWorkerStartFactsSource(factory, policy, gate, verification_mechanism=self,
                                                        runtime_managed_versions=config.managed_versions)
        self._input_start = WorkerInputStart(
            factory, contracts, outputs, self._start_source, lease_lifetime=gate.lease_lifetime,
            purposes=frozenset({WorkerStartPurpose.INDEPENDENT_QA}), facts_in_session=self._start_source.load_in_session,
        )
        content = RequirementQAContentAdmission(factory, content_policy, byte_limit=config.content_byte_limit,
                                                timeout_seconds=config.policy_timeout_seconds)
        self._admission = RegisteredQAInputAdmission(route, load_registry, load_content=content)
        self._input_delivery = WorkerInputDelivery(authority, contracts, admission=self._admission,
                                                   first_start=self._input_start, timeout_seconds=config.input_timeout_seconds)

    @property
    def input_delivery(self) -> WorkerInputDelivery:
        return self._input_delivery

    @property
    def input_admission(self) -> RegisteredQAInputAdmission:
        return self._admission

    @property
    def config(self) -> PlanQAExecutionConfig:
        return self._config

    @property
    def result_contracts(self) -> WorkerOutputContracts:
        return self._outputs

    @property
    def input_start(self) -> WorkerInputStart:
        return self._input_start

    @property
    def start_source(self) -> PlanWorkerStartFactsSource:
        return self._start_source

    def supports(self, config: PlanVerificationConfig) -> bool:
        return (self._task is not None and not self._task.done() and not self._task.cancelling() and config == self._qa
                and self._producer.supports(config) and self._config.gate.verification_plan == config
                and self._outputs.fingerprint(self._config.qa_output) is not None)

    @asynccontextmanager
    async def running(self) -> AsyncIterator["PlanQAExecution"]:
        if self._task is not None:
            raise ValueError("Plan QA execution already has an owned consumer.")
        await self._require_configuration()
        ready = asyncio.Event()
        self._task = asyncio.create_task(self._run(ready), name="ai-res-plan-qa-execution")
        entered = asyncio.create_task(ready.wait())
        try:
            await asyncio.wait((self._task, entered), return_when=asyncio.FIRST_COMPLETED)
            if self._task.done():
                self._task.result()
                raise RuntimeError("Plan QA consumer stopped before activation.")
            yield self
        finally:
            entered.cancel()
            with suppress(asyncio.CancelledError):
                await entered
            self._task.cancel()
            try:
                with suppress(asyncio.CancelledError):
                    await self._task
            finally:
                self._task = None

    async def _require_configuration(self) -> None:
        """Read actual metadata before activation; no content is exported here."""
        cfg, qa = self._config, self._qa
        async with asyncio.timeout(cfg.processing_timeout_seconds):
            registry = await self._load_registry()
            profile = registry.get(qa.model_profile_id)
            route = cfg.model_route
            if (profile is None or not profile.usable_at(utc_now()) or profile.profile_version != route.profile_version
                    or profile.egress != route.egress or route.classification not in profile.data_classifications
                    or Capability.CHAT not in profile.capabilities or route.max_output_tokens > profile.max_output_tokens
                    or route.timeout_seconds > profile.timeout_seconds or profile.cost_rates is None or profile.cost_rates.currency != "USD"
                    or qa.budget.max_total_tokens is None or route.max_output_tokens > qa.budget.max_total_tokens or qa.budget.max_cost is None
                    or profile.cost_rates.cost(0, route.max_output_tokens) > qa.budget.max_cost):
                raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA model route is unavailable.")
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(cfg.organization_id, cfg.project_id)
                context = await ContextRepository(uow.session).load(cfg.organization_id, cfg.project_id, qa.qa_context_version_id)
                if not context.manifest.items or any(item.ref.kind is not ContextItemKind.REQUIREMENT_VERSION for item in context.manifest.items):
                    raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA content route is unsupported.")
                scope = WorkerGrantScope.model_validate({
                    "resources": tuple(sorted(worker_context_resources(context))), "actions": cfg.gate.actions, "tools": (),
                    "modelProfileId": str(qa.model_profile_id), "classification": qa.classification,
                    "egressPolicy": qa.egress_policy, "budgetProfileVersion": qa.budget_profile_version,
                })
                runtime = await load_worker_runtime_readiness(uow.session, definition_version_id=qa.qa_definition_version_id,
                                                               scope=scope, run_purpose="INDEPENDENT_QA", managed_versions=cfg.managed_versions)
                definition = (await uow.session.execute(text("""
                    SELECT output_contract_version,output_schema_id,output_schema_version,acceptance_schema
                    FROM agents.worker_definition_versions WHERE id=:definition
                """), {"definition": qa.qa_definition_version_id})).one_or_none()
                if not runtime.ready or definition is None:
                    raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA runtime is unavailable.")
                reference = OutputContractRef(qa.qa_definition_version_id, definition.output_contract_version,
                                               definition.output_schema_id, definition.output_schema_version)
                actual = WorkerOutputContracts({(reference.schema_id, reference.schema_version): definition.acceptance_schema})
                if cfg.qa_output != reference or self._outputs.fingerprint(reference) != actual.fingerprint(reference):
                    raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA output route is unavailable.")

    async def _run(self, ready: asyncio.Event) -> None:
        cursor = None
        while True:
            cursor = await self.process_page(after=cursor, page_size=self._config.max_page_size)
            ready.set()
            await asyncio.sleep(self._config.poll_interval_seconds)

    async def process_submission(self, event_id: UUID) -> PlanQAExecutionResult | None:
        return await self._process_submission(event_id, previous_blocked_evaluation_id=None)

    async def retry_blocked(self, event_id: UUID, *, previous_evaluation_id: UUID) -> PlanQAExecutionResult | None:
        """Explicitly reassess the exact current denial, without replacing authority."""
        if not isinstance(previous_evaluation_id, UUID):
            raise ValueError("QA retry requires the exact current evaluation UUID.")
        return await self._process_submission(event_id, previous_blocked_evaluation_id=previous_evaluation_id)

    async def _process_submission(self, event_id: UUID, *, previous_blocked_evaluation_id: UUID | None) -> PlanQAExecutionResult | None:
        if not self.supports(self._qa):
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA consumer is not active.")
        cfg = self._config
        async with asyncio.timeout(cfg.processing_timeout_seconds):
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(cfg.organization_id, cfg.project_id)
                run = await uow.session.scalar(text("SELECT worker_run_id FROM agents.worker_run_events WHERE event_id=:event"), {"event": event_id})
                if run is None or not await _matches_item(uow.session, cfg, run):
                    return None
            # This existing consumer proves guarded native submission, exact current
            # Plan v2 lineage and current result Policy before domain progression.
            consumed = await self._consumer.project_submission(event_id, organization_id=cfg.organization_id, project_id=cfg.project_id)
            if consumed is None:
                return None
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(cfg.organization_id, cfg.project_id)
                source_row = (await uow.session.execute(text("""
                    SELECT w.id,r.id AS result_id,w.operation_id,p.id AS assignment_id,
                           'manager.record_qa_result_review'=ANY(p.allowed_actions) AS qa_review_enabled
                    FROM agents.worker_run_events event JOIN agents.worker_runs w ON w.id=event.worker_run_id
                    JOIN agents.worker_results r ON (r.worker_run_id,r.id)=(w.id,(event.data->>'resultRef')::uuid)
                    JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,w.started_with_readiness_evaluation_id)
                    JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                    JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                        (w.organization_id,w.project_id,w.operation_id,w.task_id)
                    JOIN governance.worker_verification_plans obligation ON obligation.source_worker_run_id=w.id
                    WHERE (w.organization_id,w.project_id,event.event_id)=(:org,:project,:event)
                      AND item.item_id=:item AND obligation.configuration=CAST(:config AS jsonb)
                      AND p.namespace=:namespace AND p.workflow_contract_version=2 AND p.workflow_type='PlanExecutionWorkflow'
                      AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id IS NOT NULL
                      AND event.event_type='worker_run.result_submitted' AND event.actor_type='WORKER'
                      AND event.actor_id=w.id AND event.data->>'contentChecksum'=encode(r.payload_hash,'hex')
                      AND w.status IN ('REVIEW_PENDING','QA_PENDING') AND r.payload->>'resultStatus'='COMPLETED'
                """), {"org": cfg.organization_id, "project": cfg.project_id, "event": event_id,
                       "item": cfg.acceptance.binding.plan_item_id, "config": canonical_json(self._qa.metadata()), "namespace": cfg.namespace})).one_or_none()
            if source_row is None:
                return None
            if not source_row.qa_review_enabled:
                raise ProblemError(ErrorCode.OPERATION_NOT_READY, "Independent QA requires the Manager QA review action.")
            source = _SourceSubmission(source_row.id, source_row.result_id, source_row.operation_id, source_row.assignment_id)
            prior = await self._existing(event_id, source.id, source.result_id)
            if prior is not None:
                if previous_blocked_evaluation_id is not None:
                    if (prior.evaluation_id, prior.evaluation_status, prior.gate_outcome) != (
                        previous_blocked_evaluation_id, "COMPLETED", "BLOCKED",
                    ):
                        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The exact blocked QA evaluation changed.")
                    return await self._retry(source, prior)
                if prior.evaluation_status == "EVALUATOR_ERROR":
                    return await self._retry(source, prior)
                return prior
            if previous_blocked_evaluation_id is not None:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The blocked QA evaluation is unavailable.")
            prepared = await self._preparer.prepare(
                organization_id=cfg.organization_id, project_id=cfg.project_id, operation_id=source.operation_id,
                assignment_id=source.assignment_id, source_worker_run_id=source.id, source_result_id=source.result_id,
            )
            try:
                evaluated = await evaluate_prepared_primary(
                    self._factory, self._policy, cfg.gate, prepared, assignment_id=source.assignment_id,
                    verification_mechanism=self, runtime_managed_versions=cfg.managed_versions,
                )
            except ProblemError as error:
                if error.code is not ErrorCode.VERSION_CONFLICT:
                    raise
                prior = await self._existing(event_id, source.id, source.result_id)
                if prior is None:
                    raise
                return prior
            result = await self._existing(event_id, source.id, source.result_id)
            if result is None or result.evaluation_id != evaluated.evaluation_id:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The recorded QA evaluation changed.")
            _PROCESSED.add(1, {"outcome": "ready" if evaluated.dispatch is not None else "blocked"})
            return result

    async def _retry(self, source: _SourceSubmission, previous: PlanQAExecutionResult) -> PlanQAExecutionResult:
        cfg = self._config
        # Reuse the exact old grant/budget. This first local Policy transaction
        # ends before evaluate_prepared_primary repeats the checks under its own fences.
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(cfg.organization_id, cfg.project_id)
            await lock_profile_lifecycle(uow.session, self._qa.model_profile_id, shared=True)
            prepared = await self._producer.prepare(
                uow.session, organization_id=cfg.organization_id, project_id=cfg.project_id,
                operation_id=source.operation_id, assignment_id=source.assignment_id,
                source_worker_run_id=source.id, source_result_id=source.result_id,
            )
            run = await WorkerRunRepository(uow.session).get(prepared.reviewer_run_id)
            row = (await uow.session.execute(text("""
                SELECT g.id,g.expires_at,g.scope_snapshot,b.budget_profile_version,b.max_total_tokens,b.max_cost,b.currency
                FROM agents.worker_runs w JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,(e.grant_snapshot_ref->>'id')::uuid)
                JOIN execution.worker_run_budgets b ON (b.worker_run_id,b.grant_id)=(w.id,g.id)
                WHERE (w.organization_id,w.project_id,w.id,e.id)=(:org,:project,:run,:previous)
                  AND w.status IN ('BLOCKED','WAITING_FOR_GATE') AND w.started_with_readiness_evaluation_id IS NULL
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp() AND g.policy_version=:policy
                  AND encode(g.scope_hash,'hex')=e.grant_snapshot_ref->>'scopeHash'
                  AND NOT EXISTS(SELECT 1 FROM platform.worker_dispatch_assignments a WHERE a.worker_run_id=w.id)
                FOR NO KEY UPDATE OF w FOR SHARE OF g
            """), {"org": cfg.organization_id, "project": cfg.project_id, "run": previous.reviewer_run_id,
                   "previous": previous.evaluation_id, "policy": cfg.gate.policy_version})).one_or_none()
            if (run is None or row is None or run.id != previous.reviewer_run_id
                    or (row.budget_profile_version, row.max_total_tokens, row.max_cost, row.currency) != (
                        self._qa.budget_profile_version, self._qa.budget.max_total_tokens, self._qa.budget.max_cost, self._qa.budget.currency,
                    )):
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The previous QA grant or budget is unavailable.")
            scope = WorkerGrantScope.model_validate(row.scope_snapshot)
            granted = await self._policy.revalidate_for_gate(uow.session, worker_grant_policy_request(run, scope, row.expires_at))
            if granted.effect is not Effect.ALLOW or granted.policy_version != cfg.gate.policy_version:
                raise ProblemError(ErrorCode.ACCESS_DENIED, "The QA reassessment Policy denied the current authority.")
            authority = PreparedPrimaryAuthority(run.id, row.id, run.organization_id, run.project_id, run.operation_id, row.expires_at)
        evaluated = await evaluate_prepared_primary(
            self._factory, self._policy, cfg.gate, authority, assignment_id=source.assignment_id,
            previous_evaluation_id=previous.evaluation_id, verification_mechanism=self, runtime_managed_versions=cfg.managed_versions,
        )
        result = await self._existing(previous.event_id, source.id, source.result_id)
        if result is None or result.evaluation_id != evaluated.evaluation_id:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The QA reassessment changed.")
        return result

    async def _existing(self, event: UUID, source: UUID, result: UUID) -> PlanQAExecutionResult | None:
        cfg = self._config
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(cfg.organization_id, cfg.project_id)
            row = (await uow.session.execute(text("""
                SELECT w.id,e.id AS evaluation_id,w.operation_id,e.evaluation_status,e.gate_outcome,a.id AS assignment_id,a.grant_id
                FROM governance.worker_result_reviews review
                JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id)=
                    (review.organization_id,review.project_id,review.reviewer_worker_run_id)
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,(e.grant_snapshot_ref->>'id')::uuid)
                LEFT JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,e.id)
                WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=(:org,:project,:source,:result)
                  AND ((e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','BLOCKED'))
                       OR (e.evaluation_status='EVALUATOR_ERROR' AND e.gate_outcome IS NULL))
                  AND w.derivation_reason='INDEPENDENT_REVIEW' AND w.derived_from_worker_run_id=:source
                  AND w.worker_definition_version_id=:definition AND w.context_package_version_id=:context
                  AND g.scope_snapshot->>'modelProfileId'=:profile AND g.scope_snapshot->>'classification'=:classification
                  AND g.scope_snapshot->>'egressPolicy'=:egress AND g.scope_snapshot->>'budgetProfileVersion'=:budget
                  AND g.policy_version=:policy AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
            """), {"org": cfg.organization_id, "project": cfg.project_id, "source": source, "result": result,
                   "definition": self._qa.qa_definition_version_id, "context": self._qa.qa_context_version_id,
                   "profile": str(self._qa.model_profile_id), "classification": self._qa.classification,
                   "egress": self._qa.egress_policy, "budget": self._qa.budget_profile_version, "policy": cfg.gate.policy_version})).one_or_none()
        if row is None:
            return None
        dispatch = None if row.assignment_id is None else WorkerDispatch(row.operation_id, row.id, row.assignment_id, row.evaluation_id, row.grant_id)
        return PlanQAExecutionResult(event, source, result, row.id, row.evaluation_id, row.evaluation_status, row.gate_outcome, dispatch)

    async def process_page(self, *, after: UUID | None, page_size: int) -> UUID | None:
        cfg = self._config
        if type(page_size) is not int or not 1 <= page_size <= cfg.max_page_size:
            raise ValueError("Plan QA processing requires a configured bounded page size.")
        async with asyncio.timeout(cfg.processing_timeout_seconds), UnitOfWork(self._factory) as uow:
            await uow.with_tenant(cfg.organization_id, cfg.project_id)
            events = list((await uow.session.scalars(text("""
                SELECT event.event_id FROM agents.worker_run_events event JOIN agents.worker_runs w ON w.id=event.worker_run_id
                JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                    (w.organization_id,w.project_id,w.operation_id,w.task_id)
                JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,w.started_with_readiness_evaluation_id)
                JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                WHERE (w.organization_id,w.project_id,item.item_id)=(:org,:project,:item)
                  AND p.namespace=:namespace AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
                  AND EXISTS(SELECT 1 FROM work.plan_executions execution JOIN work.plan_versions version ON version.id=execution.plan_version_id
                             WHERE execution.operation_id=w.operation_id AND version.id=:plan AND encode(version.content_hash,'hex')=:hash)
                  AND event.event_type='worker_run.result_submitted' AND event.actor_type='WORKER'
                  AND w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW'
                  AND w.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING')
                  AND (CAST(:after AS uuid) IS NULL OR event.event_id>:after)
                ORDER BY event.event_id LIMIT :limit
            """), {"org": cfg.organization_id, "project": cfg.project_id, "item": cfg.acceptance.binding.plan_item_id,
                   "namespace": cfg.namespace, "after": after, "limit": page_size + 1,
                   "plan": cfg.acceptance.binding.plan_version_id, "hash": cfg.acceptance.binding.plan_hash})).all())
        for event in events[:page_size]:
            try:
                await self.process_submission(event)
            except ProblemError as error:
                if error.code not in _DEFER:
                    raise
                _PROCESSED.add(1, {"outcome": "deferred"})
            except (SQLAlchemyError, TimeoutError) as error:
                log.warning("Plan QA processing deferred", extra={"error_class": type(error).__name__})
                _PROCESSED.add(1, {"outcome": "deferred"})
        return events[page_size - 1] if len(events) > page_size else None

    async def process_decision_page(self, *, after: UUID | None, page_size: int) -> UUID | None:
        """Consume only this PlanItem's saved opinions through the same real Policy."""
        cfg = self._config
        if type(page_size) is not int or not 1 <= page_size <= cfg.max_page_size:
            raise ValueError("Plan QA decisions require a configured bounded page size.")
        if not self.supports(self._qa):
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan QA consumer is not active.")
        async with asyncio.timeout(cfg.processing_timeout_seconds), UnitOfWork(self._factory) as uow:
            await uow.with_tenant(cfg.organization_id, cfg.project_id)
            decisions = list((await uow.session.scalars(text(f"""
                SELECT c.id FROM governance.manager_worker_result_decisions c
                JOIN agents.worker_runs w ON w.id=c.worker_run_id
                JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                    (w.organization_id,w.project_id,w.operation_id,w.task_id)
                JOIN platform.operation_execution_assignments p ON p.id=c.assignment_id
                JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
                    (w.organization_id,w.project_id,w.operation_id)
                JOIN work.plan_versions version ON version.id=execution.plan_version_id
                WHERE (w.organization_id,w.project_id,item.item_id,version.id)=(:org,:project,:item,:plan)
                  AND encode(version.content_hash,'hex')=:hash AND p.namespace=:namespace
                  AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
                  AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id=c.workflow_run_id
                  AND {PENDING_DECISION_SQL}
                  AND (CAST(:after AS uuid) IS NULL OR c.id>:after)
                ORDER BY c.id LIMIT :limit
            """), {"org": cfg.organization_id, "project": cfg.project_id, "item": cfg.acceptance.binding.plan_item_id,  # noqa: S608
                   "plan": cfg.acceptance.binding.plan_version_id, "hash": cfg.acceptance.binding.plan_hash,
                   "namespace": cfg.namespace, "after": after, "limit": page_size + 1})).all())
        for decision in decisions[:page_size]:
            try:
                await self._consumer.consume_decision(decision, organization_id=cfg.organization_id, project_id=cfg.project_id)
            except ProblemError as error:
                if error.code not in _DEFER:
                    raise
                _PROCESSED.add(1, {"outcome": "decision_deferred"})
            except (SQLAlchemyError, TimeoutError) as error:
                log.warning("Plan QA decision deferred", extra={"error_class": type(error).__name__})
                _PROCESSED.add(1, {"outcome": "decision_deferred"})
        return decisions[page_size - 1] if len(decisions) > page_size else None
