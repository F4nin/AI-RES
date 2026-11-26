"""Pure NCP-30 Manager review DTOs shared by Backend and assigned Runtime."""

import json
from hashlib import sha256
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from ai_res.platform.redaction import scan_secrets

MANAGER_WORKER_REVIEW_REASON_CODES = frozenset({
    "ACCEPTANCE_CRITERIA_SATISFIED", "ACCEPTANCE_CRITERIA_NOT_SATISFIED", "MANDATORY_QA_UNAVAILABLE", "QA_FAILED",
    "QA_UNABLE_TO_VERIFY", "MATERIAL_DISAGREEMENT", "HUMAN_DECISION_REQUIRED", "EVIDENCE_UNAVAILABLE",
})
_REASONS = MANAGER_WORKER_REVIEW_REASON_CODES
_Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ManagerWorkerReviewDecision(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, frozen=True, extra="forbid")

    decision_id: UUID
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_worker_run_version: int = Field(strict=True, ge=1, le=2**63 - 1)
    worker_run_id: UUID
    worker_result_id: UUID
    context_package_version_id: UUID
    qa_review_id: UUID | None
    outcome: Literal["ACCEPT_FOR_ORCHESTRATION", "REQUIRE_REWORK", "ESCALATE"]
    evidence_refs: tuple[UUID, ...] = Field(min_length=1)
    rationale: str = Field(min_length=1, max_length=4000)
    reason_codes: tuple[str, ...] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def valid_opinion(self) -> Self:
        if (not self.rationale.strip() or scan_secrets(self.rationale).found
                or len(self.evidence_refs) != len(set(self.evidence_refs))
                or len(self.reason_codes) != len(set(self.reason_codes)) or not set(self.reason_codes) <= _REASONS):
            raise ValueError("Invalid Manager review opinion.")
        return self


class _ReviewWire(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, frozen=True, extra="forbid")


class ReviewEvidenceReference(_ReviewWire):
    object_type: Literal["SourceVersion", "RequirementVersion", "ArtifactVersion"]
    object_id: UUID
    version_id: UUID
    checksum: _Hash | None = None


class ReviewFinding(_ReviewWire):
    finding_id: str
    classification: Literal["FACT", "SOURCE_ASSERTION", "CONCLUSION", "HYPOTHESIS", "ASSUMPTION", "UNKNOWN"]
    statement: str
    evidence_refs: tuple[ReviewEvidenceReference, ...]
    rationale: str | None = None
    uncertainty: str | None = None
    limitations: tuple[str, ...] = ()


class ReviewProposedChange(_ReviewWire):
    proposal_id: str
    target_object_type: str
    target_object_id: UUID
    change_type: Literal["CREATE_CANDIDATE", "PROPOSE_NEW_VERSION", "ADD_LINK", "REMOVE_LINK_PROPOSAL", "UPDATE_METADATA_PROPOSAL", "CREATE_ARTIFACT_PROPOSAL"]
    rationale: str
    expected_version_id: UUID | None = None
    impact_hints: tuple[str, ...] = ()


class ReviewResultProjection(_ReviewWire):
    contract_version: Literal["1.1"]
    worker_run_id: UUID
    task_id: UUID
    worker_role: Literal["ELICITATION", "RESEARCH", "BUSINESS_ANALYSIS", "REQUIREMENTS", "SYSTEM_ANALYSIS", "API_INTEGRATION",
                         "MODELING_DIAGRAM_VALIDATION", "QUALITY_ASSURANCE", "TRACEABILITY_CHANGE"]
    result_status: Literal["COMPLETED", "PARTIAL", "BLOCKED", "FAILED", "CANCELLED"]
    summary: str
    outcome: str | None
    findings: tuple[ReviewFinding, ...]
    proposed_changes: tuple[ReviewProposedChange, ...]
    artifact_refs: tuple[ReviewEvidenceReference, ...]
    questions: tuple[str, ...]
    blockers: tuple[str, ...]
    risks: tuple[str, ...]
    limitations: tuple[str, ...]
    completed_at: str


class ReviewAcceptanceCriterion(_ReviewWire):
    criterion_id: str
    description: str
    verification_method: Literal["MANAGER_REVIEW", "INDEPENDENT_QA", "SCHEMA_VALIDATION", "TEST_EXECUTION", "HUMAN_REVIEW", "OTHER"]


class ReviewVerificationPlan(_ReviewWire):
    risk_tier: Literal["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    verification_mode: Literal["STANDARD", "ELEVATED", "CRITICAL", "HUMAN"]
    independent_qa_required: bool = Field(strict=True)
    verification_plan_hash: _Hash | None


class ReviewIndependentQA(_ReviewWire):
    reviewer_worker_run_id: UUID
    reviewer_result_id: UUID
    context_package_version_id: UUID
    readiness_evaluation_id: UUID
    outcome: Literal["PASS", "FAIL", "NEEDS_CLARIFICATION", "UNABLE_TO_VERIFY"]
    evidence_refs: tuple[UUID, ...] = Field(min_length=1)
    findings_recorded_at: str
    author_disclosed_at: str | None
    visible_result_reason: str | None
    result: ReviewResultProjection


class ReviewInput(_ReviewWire):
    task_id: UUID
    plan_version_id: UUID
    plan_item_id: UUID
    context_manifest_hash: _Hash
    source_result_checksum: _Hash
    source_result: ReviewResultProjection
    acceptance_criteria: tuple[ReviewAcceptanceCriterion, ...] = Field(min_length=1)
    evidence_refs: tuple[ReviewEvidenceReference, ...]
    verification_plan: ReviewVerificationPlan
    qa: ReviewIndependentQA | None


class ManagerWorkerReviewSnapshot(_ReviewWire):
    operation_id: UUID
    input_hash: _Hash
    worker_run_version: int = Field(strict=True, ge=1, le=2**63 - 1)
    worker_run_id: UUID
    worker_result_id: UUID
    context_package_version_id: UUID
    qa_review_id: UUID | None
    review_input: ReviewInput

    @model_validator(mode="before")
    @classmethod
    def validate_input_hash(cls, raw: Any) -> Any:
        if not isinstance(raw, dict):
            raise ValueError("Invalid Manager review snapshot.")
        try:
            body = {key: value for key, value in raw.items() if key != "inputHash"}
            encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
            decoded = json.dumps(body, ensure_ascii=False, allow_nan=False)
            valid = sha256(encoded.encode()).hexdigest() == raw.get("inputHash") and not scan_secrets(decoded).found
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValueError("Manager review snapshot integrity check failed.")
        return raw


class ManagerWorkerReviewReceipt(_ReviewWire):
    operation_id: UUID
    decision_id: UUID
    outcome: Literal["ACCEPT_FOR_ORCHESTRATION", "REQUIRE_REWORK", "ESCALATE"]
