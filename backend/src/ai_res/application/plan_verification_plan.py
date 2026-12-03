"""Plan mandatory independent QA before an author's Run, without claiming a Review.

This immutable obligation names exact resources and explicit future budget
limits. It neither issues a QA grant nor reserves spend or creates a Review.
A concrete configured post-result mechanism must separately support the plan;
absent that mechanism, even a valid saved obligation cannot make RISK ready.
The eventual QA Run still requires its own current Policy, budget and Gate.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from jsonschema.exceptions import SchemaError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_resources_current
from ai_res.application.plan_acceptance_policy import PlanAcceptanceResolution
from ai_res.db.cas import canonical_json
from ai_res.llm.budget import Budget
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.worker_verification.decision import RiskTier, VerificationMode
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z")


@dataclass(frozen=True, slots=True)
class PlanVerificationConfig:
    policy_version: str
    qa_definition_version_id: UUID
    qa_context_version_id: UUID
    model_profile_id: UUID
    classification: str
    egress_policy: str
    budget_profile_version: str
    budget: Budget
    mechanism_version: str
    verification_mode: VerificationMode = VerificationMode.ELEVATED
    risk_tier: RiskTier = RiskTier.UNKNOWN

    def __post_init__(self) -> None:
        if any(not isinstance(value, UUID) for value in (self.qa_definition_version_id, self.qa_context_version_id, self.model_profile_id)):
            raise ValueError("Verification planning requires exact QA resource identifiers.")
        for value in (self.policy_version, self.classification, self.egress_policy, self.budget_profile_version, self.mechanism_version):
            if not isinstance(value, str) or _VERSION.fullmatch(value) is None or scan_secrets(value).found:
                raise ValueError("Verification planning requires safe versioned configuration.")
        if (not isinstance(self.verification_mode, VerificationMode)
                or self.verification_mode not in {VerificationMode.ELEVATED, VerificationMode.CRITICAL} or self.risk_tier is not RiskTier.UNKNOWN):
            raise ValueError("Unassessed risk requires an explicit mandatory independent-QA plan.")
        budget = self.budget
        if (not isinstance(budget, Budget) or type(budget.max_total_tokens) is not int or budget.max_total_tokens <= 0
                or not isinstance(budget.max_cost, Decimal) or not budget.max_cost.is_finite() or budget.max_cost <= 0 or budget.currency != "USD"):
            raise ValueError("QA requires explicit positive token and USD cost limits.")

    def metadata(self) -> dict[str, Any]:
        return {
            "version": "qa-obligation-v1", "policyVersion": self.policy_version,
            "qaDefinitionVersionId": str(self.qa_definition_version_id), "qaContextVersionId": str(self.qa_context_version_id),
            "modelProfileId": str(self.model_profile_id), "classification": self.classification, "egressPolicy": self.egress_policy,
            "budgetProfileVersion": self.budget_profile_version,
            "budget": {"maxTotalTokens": self.budget.max_total_tokens, "maxCost": str(self.budget.max_cost), "currency": self.budget.currency},
            "mechanismVersion": self.mechanism_version, "verificationMode": self.verification_mode.value,
            "riskTier": self.risk_tier.value, "independentQaRequired": True,
        }


class VerificationPlanMechanism(Protocol):
    """Implemented by a concrete configured Backend scheduler, never model output.

    Merely supplying a version string or a boolean is not an implementation.
    supports() must inspect the actual local mechanism's current configuration;
    it must perform no network I/O inside the caller's transaction.
    """
    version: str

    def supports(self, config: PlanVerificationConfig) -> bool: ...


@dataclass(frozen=True, slots=True)
class PlanVerificationPlan:
    id: UUID
    worker_run_id: UUID
    source_context_version_id: UUID
    snapshot_hash: str


@dataclass(frozen=True, slots=True)
class PlanVerificationFacts:
    plan: PlanVerificationPlan | None
    snapshot_hash: str
    verification_mode: VerificationMode
    risk_tier: RiskTier
    independent_qa_required: bool
    ready: bool


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.ACCESS_DENIED, "The exact independent QA plan is unavailable.")


async def _author(session: AsyncSession, worker_run_id: UUID) -> Any:
    return (await session.execute(text("""
        SELECT w.organization_id,w.project_id,w.id,w.task_id,w.context_package_version_id,w.worker_definition_version_id,
               w.status,w.started_with_readiness_evaluation_id,t.acceptance_criteria,item.item_id,e.plan_version_id,
               encode(v.content_hash,'hex') AS plan_hash
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.organization_id,t.project_id,t.id)=(w.organization_id,w.project_id,w.task_id)
        JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
            (w.organization_id,w.project_id,w.operation_id,w.task_id)
        JOIN work.plan_executions e ON (e.organization_id,e.project_id,e.operation_id)=(w.organization_id,w.project_id,w.operation_id)
        JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(e.organization_id,e.project_id,e.plan_version_id)
        WHERE w.id=:run FOR SHARE OF w,t
    """), {"run": worker_run_id})).one_or_none()


def _acceptance_matches(author: Any, acceptance: PlanAcceptanceResolution) -> bool:
    binding = acceptance.binding
    return (
        (author.plan_version_id, author.plan_hash, author.item_id, canonical_hash(author.acceptance_criteria))
        == (binding.plan_version_id, binding.plan_hash, binding.plan_item_id, binding.criteria_hash)
        and len(author.acceptance_criteria) == len(binding.methods)
    )


def _digest(author: Any, acceptance: PlanAcceptanceResolution, config: PlanVerificationConfig) -> str:
    return canonical_hash({
        "sourceWorkerRunId": str(author.id), "sourceTaskId": str(author.task_id),
        "sourceContextVersionId": str(author.context_package_version_id),
        "acceptancePolicyHash": acceptance.policy_hash, "criteriaHash": acceptance.binding.criteria_hash,
        "configuration": config.metadata(),
    })


async def _qa_available(session: AsyncSession, author: Any, config: PlanVerificationConfig) -> bool:
    if config.qa_context_version_id == author.context_package_version_id:
        return False
    await session.execute(text("""
        SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
    """), {"definition": config.qa_definition_version_id})
    definition = (await session.execute(text("""
        SELECT v.status,d.worker_role,v.output_schema_id,v.output_schema_version,v.output_contract_version,v.acceptance_schema
        FROM agents.worker_definition_versions v JOIN agents.worker_definitions d ON d.id=v.worker_definition_id WHERE v.id=:definition
    """), {"definition": config.qa_definition_version_id})).one_or_none()
    if definition is None or definition.status != "ACTIVE" or definition.worker_role != "QUALITY_ASSURANCE":
        return False
    try:
        outputs = WorkerOutputContracts({(definition.output_schema_id, definition.output_schema_version): definition.acceptance_schema})
        if outputs.fingerprint(OutputContractRef(config.qa_definition_version_id, definition.output_contract_version,
                                                definition.output_schema_id, definition.output_schema_version)) is None:
            return False
        contexts = ContextRepository(session)
        source = await contexts.load(author.organization_id, author.project_id, author.context_package_version_id)
        reviewer = await contexts.load(author.organization_id, author.project_id, config.qa_context_version_id)
        if (not {item.ref for item in source.manifest.items} <= {item.ref for item in reviewer.manifest.items}
                or not await context_resources_current(session, source, lock=True)
                or not await context_resources_current(session, reviewer, lock=True)):
            return False
    except (SchemaError, ValueError):
        return False
    except ProblemError as error:
        if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
            return False
        raise
    await lock_profile_lifecycle(session, config.model_profile_id, shared=True)
    await session.execute(text("SELECT set_config('app.model_profile_id',:profile,true)"), {"profile": str(config.model_profile_id)})
    return await session.scalar(text("""
        SELECT EXISTS(SELECT 1 FROM platform.model_profiles p WHERE p.id=:profile AND p.status='APPROVED'
            AND p.approved_at<=clock_timestamp() AND (p.deprecated_at IS NULL OR p.deprecated_at>clock_timestamp())
            AND p.egress=:egress AND :classification=ANY(p.data_classifications) AND 'CHAT'=ANY(p.capabilities)
            AND (p.identity_mode='IMMUTABLE' OR EXISTS (
                SELECT 1 FROM platform.model_admission_controls c
                WHERE c.profile_id=p.id AND NOT c.blocked AND c.current_generation>0)))
    """), {"profile": config.model_profile_id, "egress": config.egress_policy, "classification": config.classification}) is True


async def record_plan_verification_plan(
    session: AsyncSession, *, worker_run_id: UUID, acceptance: PlanAcceptanceResolution,
    config: PlanVerificationConfig, correlation_id: UUID,
) -> PlanVerificationPlan:
    """Save one exact obligation, atomically with audit, in an authorized tenant UoW."""
    author = await _author(session, worker_run_id)
    if author is None or not _acceptance_matches(author, acceptance):
        raise _denied()
    digest = _digest(author, acceptance, config)
    async with session.begin_nested():
        # Serialize even absence; no second obligation may replace this Run's
        # verification contract. Rework creates a new Run with a new obligation.
        await session.execute(text("""
            SELECT pg_advisory_xact_lock(hashtextextended('ai_res.worker_verification_plan:' || CAST(:run AS text),0))
        """), {"run": worker_run_id})
        existing = (await session.execute(text("""
            SELECT id,encode(plan_hash,'hex') AS plan_hash FROM governance.worker_verification_plans WHERE source_worker_run_id=:run
        """), {"run": worker_run_id})).one_or_none()
        if existing is not None:
            if existing.plan_hash != digest:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The WorkerRun has a different immutable verification plan.")
            return PlanVerificationPlan(existing.id, worker_run_id, author.context_package_version_id, digest)
        if (author.status not in {"CREATED", "PREPARING", "WAITING_FOR_GATE", "BLOCKED"}
                or author.started_with_readiness_evaluation_id is not None or not await _qa_available(session, author, config)):
            raise _denied()
        identifier = new_id()
        await session.execute(text("""
            INSERT INTO governance.worker_verification_plans (
                id,organization_id,project_id,source_worker_run_id,source_task_id,source_context_version_id,
                qa_definition_version_id,qa_context_version_id,model_profile_id,acceptance_policy_hash,criteria_hash,
                verification_mode,risk_tier,independent_qa_required,configuration,plan_hash,correlation_id
            ) VALUES (:id,:org,:project,:run,:task,:context,:definition,:qa_context,:model,decode(:acceptance,'hex'),decode(:criteria,'hex'),
                      :mode,'UNKNOWN',true,CAST(:configuration AS jsonb),decode(:digest,'hex'),:correlation)
        """), {
            "id": identifier, "org": author.organization_id, "project": author.project_id, "run": worker_run_id,
            "task": author.task_id, "context": author.context_package_version_id, "definition": config.qa_definition_version_id,
            "qa_context": config.qa_context_version_id, "model": config.model_profile_id, "acceptance": acceptance.policy_hash,
            "criteria": acceptance.binding.criteria_hash, "mode": config.verification_mode.value,
            "configuration": canonical_json(config.metadata()), "digest": digest, "correlation": correlation_id,
        })
        await SqlAuditWriter(session).write(AuditRecord(
            action="WORKER_VERIFICATION_PLANNED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            organization_id=str(author.organization_id), project_id=str(author.project_id), resource_type="WORKER_RUN",
            resource_id=str(worker_run_id), request_id=str(correlation_id), policy_version=config.policy_version,
            details={"verificationPlanId": str(identifier), "riskTier": "UNKNOWN", "independentQaRequired": True},
        ))
    return PlanVerificationPlan(identifier, worker_run_id, author.context_package_version_id, digest)


async def load_plan_verification_plan(
    session: AsyncSession, *, worker_run_id: UUID, acceptance: PlanAcceptanceResolution, config: PlanVerificationConfig,
    mechanism: VerificationPlanMechanism | None = None,
) -> PlanVerificationFacts:
    """Recheck the exact obligation/resources and the concrete configured scheduler."""
    empty = PlanVerificationFacts(None, canonical_hash({"verificationPlanUnavailable": True}), config.verification_mode, RiskTier.UNKNOWN, True, False)
    author = await _author(session, worker_run_id)
    if author is None or not _acceptance_matches(author, acceptance):
        return empty
    digest = _digest(author, acceptance, config)
    saved = (await session.execute(text("""
        SELECT id,encode(plan_hash,'hex') AS plan_hash,configuration,verification_mode,risk_tier,independent_qa_required,
               source_task_id,source_context_version_id,qa_definition_version_id,qa_context_version_id,model_profile_id,
               encode(acceptance_policy_hash,'hex') AS acceptance_policy_hash,encode(criteria_hash,'hex') AS criteria_hash
        FROM governance.worker_verification_plans WHERE source_worker_run_id=:run
    """), {"run": worker_run_id})).one_or_none()
    if saved is None:
        return empty
    plan = PlanVerificationPlan(saved.id, worker_run_id, author.context_package_version_id, saved.plan_hash)
    matches = (
        saved.plan_hash == digest and saved.configuration == config.metadata()
        and (saved.source_task_id, saved.source_context_version_id, saved.qa_definition_version_id, saved.qa_context_version_id, saved.model_profile_id,
             saved.acceptance_policy_hash, saved.criteria_hash, saved.verification_mode, saved.risk_tier, saved.independent_qa_required)
        == (author.task_id, author.context_package_version_id, config.qa_definition_version_id, config.qa_context_version_id, config.model_profile_id,
            acceptance.policy_hash, acceptance.binding.criteria_hash, config.verification_mode.value, "UNKNOWN", True)
    )
    available = matches and await _qa_available(session, author, config)
    configured = mechanism is not None and mechanism.version == config.mechanism_version and mechanism.supports(config) is True
    return PlanVerificationFacts(plan, digest, config.verification_mode, RiskTier.UNKNOWN, True, available and configured)
