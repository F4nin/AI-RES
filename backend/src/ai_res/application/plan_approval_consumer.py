"""Opt-in Backend consumer for committed approvals in trusted tenant scopes."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from opentelemetry import metrics
from opentelemetry.trace import StatusCode, Tracer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_execution import prepare_approved_plan_page
from ai_res.application.plan_primary_page import PrimaryPageCursor, prepare_plan_primary_page
from ai_res.application.plan_primary_producer import _DEFAULT_ACTIONS, PlanPrimaryProducer, PlanPrimaryProducerConfig
from ai_res.application.plan_task_preparation import prepare_plan_task_page
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.reconcile_scheduler import ReconciliationScope, reject_duplicate_keys
from ai_res.llm.budget import Budget
from ai_res.orchestration.contracts import CONTRACT_VERSION, PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION, supports_assigned_workflow_major
from ai_res.platform.config import ConfigError
from ai_res.platform.problems import ProblemError

log = logging.getLogger(__name__)


class PlanPrimaryBudget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    max_total_tokens: int | None = Field(default=None, ge=0)
    max_cost: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None

    def as_budget(self) -> Budget:
        return Budget(max_total_tokens=self.max_total_tokens, max_cost=self.max_cost, currency=self.currency)


class PlanPrimarySchedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    policy_version: str
    model_profile_id: UUID
    classification: str
    egress_policy: str
    budget_profile_version: str
    grant_lifetime_seconds: float = Field(gt=0)
    lease_lifetime_seconds: float | None = Field(default=None, gt=0)
    budget: PlanPrimaryBudget
    actions: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    acceptance_policy: PlanAcceptancePolicy | None = None

    def producer_config(self) -> PlanPrimaryProducerConfig:
        return PlanPrimaryProducerConfig(
            policy_version=self.policy_version, model_profile_id=self.model_profile_id,
            classification=self.classification, egress_policy=self.egress_policy,
            budget_profile_version=self.budget_profile_version,
            grant_lifetime=timedelta(seconds=self.grant_lifetime_seconds), budget=self.budget.as_budget(),
            actions=self.actions or _DEFAULT_ACTIONS,
            tools=self.tools,
            acceptance_policy=self.acceptance_policy,
            lease_lifetime=None if self.lease_lifetime_seconds is None else timedelta(seconds=self.lease_lifetime_seconds),
        )


class PlanApprovalSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    scopes: tuple[ReconciliationScope, ...] = Field(min_length=1)
    interval_seconds: float = Field(gt=0)
    page_timeout_seconds: float = Field(gt=0)
    page_size: int = Field(gt=0, lt=2**63)
    workflow_contract_version: int = CONTRACT_VERSION
    primary: PlanPrimarySchedule | None = None
    require_independent_qa: bool = False

    @field_validator("workflow_contract_version")
    @classmethod
    def supported_workflow_version(cls, version: int) -> int:
        if not supports_assigned_workflow_major(PLAN_EXECUTION_WORKFLOW, version):
            raise ValueError("unsupported Plan workflow contract major")
        return version

    @model_validator(mode="after")
    def validate_qa_workflow_version(self) -> "PlanApprovalSchedule":
        if self.require_independent_qa and self.workflow_contract_version != PLAN_WORKFLOW_CONTRACT_VERSION:
            raise ValueError("independent QA requires Plan workflow v2")
        return self


@asynccontextmanager
async def start_plan_approval_consumer(
    config_file: Path, factory: async_sessionmaker[AsyncSession], dispatch_namespace: str, tracer: Tracer,
) -> AsyncIterator[None]:
    try:
        raw = config_file.read_bytes()
        json.loads(raw, object_pairs_hook=reject_duplicate_keys)
        schedule = PlanApprovalSchedule.model_validate_json(raw)
    except (OSError, ValueError):
        raise ConfigError("invalid plan approval consumer configuration file") from None
    if len(set(schedule.scopes)) != len(schedule.scopes):
        raise ConfigError("plan approval consumer scopes must be unique")
    producer = None
    if schedule.primary is not None:
        if schedule.primary.tools:
            raise ConfigError("PRIMARY tool grants require an explicit trusted tool catalogue")
        config = schedule.primary.producer_config()
        producer = PlanPrimaryProducer(factory, PlanWorkerGrantPolicy(factory, policy_version=config.policy_version), config)
    async with asyncio.TaskGroup() as tasks:
        task = tasks.create_task(_consume(factory=factory, namespace=dispatch_namespace, schedule=schedule, tracer=tracer,
                                          primary_producer=producer), name="plan-approval-consumer")
        try:
            yield
        finally:
            task.cancel()


async def _consume(
    factory: async_sessionmaker[AsyncSession], namespace: str, schedule: PlanApprovalSchedule, tracer: Tracer,
    primary_producer: PlanPrimaryProducer | None = None,
) -> None:
    meter = metrics.get_meter(__name__)
    pages = meter.create_counter("ai_res.plan.approval.pages")
    task_pages = meter.create_counter("ai_res.plan.task_preparation.pages")
    primary_pages = meter.create_counter("ai_res.plan.primary_authority.pages")
    cursors: dict[ReconciliationScope, UUID | None] = {}
    primary_cursors: dict[ReconciliationScope, PrimaryPageCursor | None] = {}
    while True:
        for scope in schedule.scopes:
            with tracer.start_as_current_span("plan.approval.page", record_exception=False, set_status_on_exception=False) as span:
                try:
                    async with asyncio.timeout(schedule.page_timeout_seconds):
                        await prepare_approved_plan_page(
                            factory, scope.organization_id, scope.project_id, dispatch_namespace=namespace, page_size=schedule.page_size,
                            workflow_contract_version=schedule.workflow_contract_version, require_independent_qa=schedule.require_independent_qa,
                        )
                except (SQLAlchemyError, TimeoutError) as exc:
                    span.set_status(StatusCode.ERROR)
                    pages.add(1, {"outcome": "failed"})
                    log.warning("plan approval page failed", extra={"error_class": type(exc).__name__})
                else:
                    pages.add(1, {"outcome": "scanned"})
            if schedule.workflow_contract_version == PLAN_WORKFLOW_CONTRACT_VERSION:
                with tracer.start_as_current_span("plan.task_preparation.page", record_exception=False, set_status_on_exception=False) as span:
                    try:
                        async with asyncio.timeout(schedule.page_timeout_seconds):
                            cursors[scope] = await prepare_plan_task_page(
                                factory, scope.organization_id, scope.project_id, namespace=namespace, page_size=schedule.page_size,
                                after=cursors.get(scope),
                            )
                    except (SQLAlchemyError, TimeoutError) as exc:
                        span.set_status(StatusCode.ERROR)
                        task_pages.add(1, {"outcome": "failed"})
                        log.warning("plan task preparation page failed", extra={"error_class": type(exc).__name__})
                    else:
                        task_pages.add(1, {"outcome": "scanned"})
            if primary_producer is not None:
                with tracer.start_as_current_span("plan.primary_authority.page", record_exception=False, set_status_on_exception=False) as span:
                    try:
                        async with asyncio.timeout(schedule.page_timeout_seconds):
                            primary_cursors[scope] = await prepare_plan_primary_page(
                                factory, primary_producer, scope.organization_id, scope.project_id,
                                namespace=namespace, page_size=schedule.page_size, after=primary_cursors.get(scope),
                                error_retry_delay=timedelta(seconds=schedule.interval_seconds),
                            )
                    except (SQLAlchemyError, TimeoutError, ProblemError) as exc:
                        span.set_status(StatusCode.ERROR)
                        primary_pages.add(1, {"outcome": "failed"})
                        log.warning("plan PRIMARY authority page failed", extra={
                            "error_class": type(exc).__name__,
                            "error_code": exc.code.value if isinstance(exc, ProblemError) else None,
                        })
                    else:
                        primary_pages.add(1, {"outcome": "scanned"})
        await asyncio.sleep(schedule.interval_seconds)
