"""Trusted Backend composition of PRIMARY/QA input and owned result processing.

No Runtime DB access or new permission is supplied. Dedicated Worker listener
authority still authenticates each request; domain work uses its API pool.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_primary_producer import PlanPrimaryProducerConfig
from ai_res.application.plan_qa_execution import PlanQAExecution
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, WorkerInputAuthority
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartFacts, WorkerStartPurpose
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute, RegisteredQAInputAdmission, WorkerInputDelivery
from ai_res.application.worker_review_consumer import process_worker_review_page
from ai_res.db.session import UnitOfWork
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.llm.registry import ModelRegistry
from ai_res.platform.problems import ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts

log = logging.getLogger(__name__)


class PlanWorkerExecutionHost:
    """Install one authorization path and retain QA/consumer lifetime with its listener."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanWorkerGrantPolicy,
        primary: PlanPrimaryProducerConfig, primary_route: QAInputModelRoute, qa: PlanQAExecution, *,
        output_contracts: WorkerOutputContracts, load_registry: Callable[[], Awaitable[ModelRegistry]],
        primary_managed_versions: ManagedVersions | None = None,
    ) -> None:
        if (not isinstance(qa, PlanQAExecution) or not isinstance(policy, PlanWorkerGrantPolicy)
                or not isinstance(output_contracts, WorkerOutputContracts) or output_contracts is not qa.result_contracts or not callable(load_registry)
                or primary.tools or primary.lease_lifetime is None or primary.acceptance_policy is None
                or primary.verification_plan != qa.config.gate.verification_plan
                or primary.acceptance_policy != qa.config.gate.acceptance_policy
                or (primary.model_profile_id, primary.classification, primary.egress_policy, primary.budget_profile_version) !=
                   (primary_route.profile_id, primary_route.classification, primary_route.egress.value, primary_route.budget_profile_version)):
            raise ValueError("Worker host requires exact connected PRIMARY/QA configuration and current Policy.")
        self._factory, self._qa, self._outputs = factory, qa, output_contracts
        self._primary = primary
        self._primary_source = PlanWorkerStartFactsSource(
            factory, policy, primary, verification_mechanism=qa, runtime_managed_versions=primary_managed_versions,
        )
        self._primary_admission = RegisteredQAInputAdmission(primary_route, load_registry)
        self._delivery: WorkerInputDelivery | None = None

    @property
    def result_contracts(self) -> WorkerOutputContracts:
        return self._outputs

    async def _source_in_session(self, session: AsyncSession, first: AuthorizedWorkerFirstInput) -> WorkerStartFacts | None:
        # Purpose is immutable domain lineage, never a body field. The selected
        # source then rechecks the whole assignment, tuple, Policy and Gate facts.
        reason = (await session.execute(text("""
            SELECT derivation_reason FROM agents.worker_runs
            WHERE (organization_id,project_id,operation_id,id)=(:org,:project,:operation,:run)
        """), {"org": first.organization_id, "project": first.project_id,
               "operation": first.dispatch.operation_id, "run": first.dispatch.worker_run_id})).one_or_none()
        if reason is None:
            return None
        source = self._qa.start_source if reason.derivation_reason == "INDEPENDENT_REVIEW" else self._primary_source
        return await source.load_in_session(session, first)

    async def _source(self, first: AuthorizedWorkerFirstInput) -> WorkerStartFacts | None:
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(first.organization_id, first.project_id)
            return await self._source_in_session(uow.session, first)

    def build_input_delivery(self, authority: WorkerInputAuthority, contracts: WorkerContracts) -> WorkerInputDelivery:
        """Called once by the actual listener with its dedicated credential authority."""
        if self._delivery is not None:
            raise ValueError("Worker host is already bound to a listener.")
        assert self._primary.lease_lifetime is not None
        first_start = WorkerInputStart(
            self._factory, contracts, self._outputs, self._source, lease_lifetime=self._primary.lease_lifetime,
            purposes=frozenset({WorkerStartPurpose.PRIMARY, WorkerStartPurpose.INDEPENDENT_QA}),
            facts_in_session=self._source_in_session,
        )
        self._delivery = WorkerInputDelivery(
            authority, contracts, admission=self._qa.input_admission, primary_admission=self._primary_admission,
            first_start=first_start, timeout_seconds=self._qa.config.input_timeout_seconds,
        )
        return self._delivery

    async def _process_results(self) -> None:
        config = self._qa.config
        finding_cursor = decision_cursor = None
        while True:
            try:
                finding_cursor = await process_worker_review_page(
                    self._factory, config.organization_id, config.project_id, namespace=config.namespace,
                    after=finding_cursor, page_size=config.max_page_size, timeout_seconds=config.processing_timeout_seconds,
                )
                decision_cursor = await self._qa.process_decision_page(after=decision_cursor, page_size=config.max_page_size)
            except (ProblemError, SQLAlchemyError, TimeoutError) as error:
                log.warning("Worker result processing deferred", extra={"error_class": type(error).__name__})
            await asyncio.sleep(config.poll_interval_seconds)

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        if self._delivery is None:
            raise ValueError("Worker host must first be installed on its listener.")
        async with self._qa.running(), asyncio.TaskGroup() as tasks:
            processing = tasks.create_task(self._process_results(), name="ai-res-plan-worker-results")
            try:
                yield
            finally:
                processing.cancel()
