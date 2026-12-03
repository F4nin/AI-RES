"""Deterministic checks over server-resolved coordination facts and decisions.

The request is a proposal. A caller must obtain live scope, ACL and decisions
inside its owning Backend boundary. These checks neither reserve budget nor
persist a request, change a Run, or schedule work.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, OutputSchemaRef, WorkerCoordinationRequest
from ai_res.platform.ports import Effect


class CoordinationDenial(StrEnum):
    SCOPE = "SCOPE"
    SOURCE_INACTIVE = "SOURCE_INACTIVE"
    INPUT_REFS = "INPUT_REFS"
    REQUEST_TIME = "REQUEST_TIME"
    OUTSTANDING = "OUTSTANDING"
    DEPTH_OR_CYCLE = "DEPTH_OR_CYCLE"
    DERIVATIVE = "DERIVATIVE"
    BUDGET = "BUDGET"
    MANAGER = "MANAGER"
    POLICY = "POLICY"


@dataclass(frozen=True, slots=True)
class CoordinationBudget:
    timeout: timedelta
    tokens: int
    cost: Decimal
    currency: str

    def __post_init__(self) -> None:
        if (not isinstance(self.timeout, timedelta) or self.timeout <= timedelta(0)
                or type(self.tokens) is not int or self.tokens < 1
                or not isinstance(self.cost, Decimal) or not self.cost.is_finite() or self.cost < 0
                or not isinstance(self.currency, str) or len(self.currency) != 3
                or not self.currency.isascii() or not self.currency.isalpha() or not self.currency.isupper()):
            raise ValueError("invalid coordination budget")


@dataclass(frozen=True, slots=True)
class CoordinationLimits:
    max_depth: int
    max_outstanding: int
    max_request_age: timedelta
    max_budget: CoordinationBudget

    def __post_init__(self) -> None:
        if (type(self.max_depth) is not int or self.max_depth < 1
                or type(self.max_outstanding) is not int or self.max_outstanding < 1
                or not isinstance(self.max_request_age, timedelta) or self.max_request_age <= timedelta(0)
                or not isinstance(self.max_budget, CoordinationBudget)):
            raise ValueError("explicit positive coordination limits are required")


@dataclass(frozen=True, slots=True)
class RunScope:
    """Exact tenant and work scope selected from Backend records."""

    run_id: UUID
    organization_id: UUID
    project_id: UUID
    epic_id: UUID
    task_id: UUID


@dataclass(frozen=True, slots=True)
class RunAuthority(RunScope):
    """Exact per-Run authority selected from Backend records."""

    context_version_id: UUID
    readiness_evaluation_id: UUID
    grant_ids: frozenset[UUID]
    budget_id: UUID


@dataclass(frozen=True, slots=True)
class CoordinationSource:
    """Facts from the authenticated Run. The count excludes the proposal being checked."""

    authority: RunScope
    status: str
    ancestry: tuple[UUID, ...]
    other_outstanding: int
    received_at: datetime
    allowed_input_refs: frozenset[EvidenceRef]


@dataclass(frozen=True, slots=True)
class DerivativeRun:
    authority: RunAuthority
    parent_run_id: UUID
    coordination_request_id: UUID
    purpose: CoordinationType
    budget: CoordinationBudget
    definition_version_id: UUID
    output_schema: OutputSchemaRef
    gate_ready: bool
    gate_expires_at: datetime


@dataclass(frozen=True, slots=True)
class ManagerApproval:
    id: UUID
    coordination_request_id: UUID
    derivative: DerivativeRun
    handoff_disposition_ref: UUID | None = None


@dataclass(frozen=True, slots=True)
class PolicyApproval:
    id: UUID
    manager_decision_id: UUID
    derivative: DerivativeRun
    effect: Effect
    expires_at: datetime


def _aware(value: datetime) -> bool:
    return isinstance(value, datetime) and value.utcoffset() is not None


def check_coordination_request(
    request: WorkerCoordinationRequest, source: CoordinationSource, limits: CoordinationLimits, *, now: datetime,
) -> CoordinationDenial | None:
    run = source.authority
    if (request.source_worker_run_id, request.project_id, request.epic_id, request.task_id) != (
        run.run_id, run.project_id, run.epic_id, run.task_id,
    ):
        return CoordinationDenial.SCOPE
    if source.status != "RUNNING":
        return CoordinationDenial.SOURCE_INACTIVE
    if (not _aware(now) or not _aware(source.received_at)
            or not request.requested_at <= source.received_at <= now or now - source.received_at >= limits.max_request_age):
        return CoordinationDenial.REQUEST_TIME
    if type(source.other_outstanding) is not int or not 0 <= source.other_outstanding < limits.max_outstanding:
        return CoordinationDenial.OUTSTANDING
    if (len(source.ancestry) + 1 > limits.max_depth or run.run_id in source.ancestry
            or len(set(source.ancestry)) != len(source.ancestry)):
        return CoordinationDenial.DEPTH_OR_CYCLE
    if any(ref.quote is not None or ref not in source.allowed_input_refs for ref in request.input_refs):
        return CoordinationDenial.INPUT_REFS
    return None


def check_derivative(
    request: WorkerCoordinationRequest, source: CoordinationSource, child: DerivativeRun, limits: CoordinationLimits,
    manager: ManagerApproval | None, policy: PolicyApproval | None, *, now: datetime,
) -> CoordinationDenial | None:
    """Require exact provenance, distinct authority and currently valid decisions."""
    if (denied := check_coordination_request(request, source, limits, now=now)) is not None:
        return denied
    parent, run = source.authority, child.authority
    if not isinstance(parent, RunAuthority):
        return CoordinationDenial.DERIVATIVE
    if (run.organization_id, run.project_id, run.epic_id) != (parent.organization_id, parent.project_id, parent.epic_id):
        return CoordinationDenial.SCOPE
    if (child.parent_run_id != parent.run_id or child.coordination_request_id != request.coordination_request_id
            or child.purpose is not request.request_type or child.output_schema != request.expected_output_schema
            or run.run_id in (*source.ancestry, parent.run_id) or run.context_version_id == parent.context_version_id
            or run.readiness_evaluation_id == parent.readiness_evaluation_id or run.budget_id == parent.budget_id
            or not run.grant_ids or not run.grant_ids.isdisjoint(parent.grant_ids)
            or child.gate_ready is not True or not _aware(child.gate_expires_at) or child.gate_expires_at <= now
            or child.purpose is CoordinationType.HANDOFF and run.task_id != parent.task_id
            or child.purpose is CoordinationType.DELEGATED_SUBTASK and run.task_id == parent.task_id):
        return CoordinationDenial.DERIVATIVE
    budget, maximum = child.budget, limits.max_budget
    if budget.currency != maximum.currency or budget.timeout > maximum.timeout or budget.tokens > maximum.tokens or budget.cost > maximum.cost:
        return CoordinationDenial.BUDGET
    if (manager is None or manager.coordination_request_id != request.coordination_request_id or manager.derivative != child
            or child.purpose is CoordinationType.HANDOFF and manager.handoff_disposition_ref is None):
        return CoordinationDenial.MANAGER
    if (policy is None or policy.id == manager.id or policy.manager_decision_id != manager.id or policy.derivative != child
            or policy.effect is not Effect.ALLOW or not _aware(policy.expires_at) or policy.expires_at <= now):
        return CoordinationDenial.POLICY
    return None


class RiskTier(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


def manager_may_adjudicate(deterministic_risk: RiskTier | None, *, evidence_refs: tuple[UUID, ...], rationale: str) -> bool:
    """ADR-029. Unknown risk and non-LOW decisions remain with a human."""
    return (
        deterministic_risk is RiskTier.LOW and bool(evidence_refs) and all(isinstance(ref, UUID) for ref in evidence_refs)
        and isinstance(rationale, str) and bool(rationale.strip())
    )
