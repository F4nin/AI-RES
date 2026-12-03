"""Evaluate verification over exact facts loaded by trusted Backend code.

Review assignments, results, disclosure times and deterministic risk must
come from current domain records. This function neither authorizes access
nor records Manager orchestration acceptance or human approval.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from ai_res.worker_contracts.models import QAOutcome as QAOutcome


class VerificationMode(StrEnum):
    STANDARD = "STANDARD"
    ELEVATED = "ELEVATED"
    CRITICAL = "CRITICAL"
    HUMAN = "HUMAN"


class RiskTier(StrEnum):
    UNKNOWN = "UNKNOWN"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class VerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    VERIFIED_WITH_LIMITATIONS = "VERIFIED_WITH_LIMITATIONS"
    DISPUTED = "DISPUTED"
    UNVERIFIED = "UNVERIFIED"


@dataclass(frozen=True, slots=True)
class VerificationTarget:
    run_id: UUID
    result_id: UUID
    context_version_id: UUID


@dataclass(frozen=True, slots=True)
class ManagerVerification:
    target: VerificationTarget
    passed: bool
    evidence_refs: tuple[UUID, ...]
    has_limitations: bool = False


@dataclass(frozen=True, slots=True)
class QAReviewAssignment:
    """Scheduled Review binding with the reviewer role from the Worker registry."""

    review_id: UUID
    target: VerificationTarget
    reviewer_run_id: UUID
    reviewer_context_version_id: UUID
    readiness_evaluation_id: UUID
    reviewer_role: str


@dataclass(frozen=True, slots=True, repr=False)
class IndependentReview:
    assignment: QAReviewAssignment
    qa_result_id: UUID
    outcome: QAOutcome
    evidence_refs: tuple[UUID, ...]
    findings_recorded_at: datetime
    author_disclosed_at: datetime | None = None
    visible_result_reason: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class ManagerAdjudication:
    """Exact facts from a resolved deterministic rule and an applicable Policy ALLOW."""

    target: VerificationTarget
    review_id: UUID
    risk_rule_ref: UUID
    policy_decision_ref: UUID
    evidence_refs: tuple[UUID, ...]
    rationale: str


@dataclass(frozen=True, slots=True)
class VerificationDecision:
    status: VerificationStatus
    qa_outcome: QAOutcome | None
    human_approval_required: bool
    escalation_required: bool = False


def _evidenced(refs: tuple[UUID, ...]) -> bool:
    return bool(refs) and all(isinstance(ref, UUID) for ref in refs)


def _valid_review(target: VerificationTarget, assignment: QAReviewAssignment | None, review: IndependentReview | None) -> bool:
    if (assignment is None or review is None or assignment.target != target or review.assignment != assignment
            or assignment.reviewer_run_id == target.run_id or assignment.reviewer_context_version_id == target.context_version_id
            or assignment.reviewer_role != "QUALITY_ASSURANCE"
            or review.qa_result_id == target.result_id or not isinstance(review.outcome, QAOutcome)
            or not all(isinstance(ref, UUID) for ref in (assignment.review_id, assignment.reviewer_run_id, assignment.reviewer_context_version_id,
                                                        assignment.readiness_evaluation_id, review.qa_result_id))
            or not _evidenced(review.evidence_refs)):
        return False
    if not isinstance(review.findings_recorded_at, datetime) or review.findings_recorded_at.utcoffset() is None:
        return False
    disclosure = review.author_disclosed_at
    if disclosure is None:
        return True
    return isinstance(disclosure, datetime) and disclosure.utcoffset() is not None and (
        review.findings_recorded_at < disclosure
        or (isinstance(review.visible_result_reason, str) and bool(review.visible_result_reason.strip()))
    )


def _resolves_disagreement(
    target: VerificationTarget, risk: RiskTier, review: IndependentReview | None, adjudication: ManagerAdjudication | None,
) -> bool:
    return (
        risk is RiskTier.LOW and review is not None and adjudication is not None
        and adjudication.target == target and adjudication.review_id == review.assignment.review_id
        and isinstance(adjudication.risk_rule_ref, UUID) and isinstance(adjudication.policy_decision_ref, UUID)
        and _evidenced(adjudication.evidence_refs) and bool(adjudication.rationale.strip())
    )


def evaluate_verification(
    target: VerificationTarget, mode: VerificationMode, risk: RiskTier, *,
    manager: ManagerVerification | None = None, assignment: QAReviewAssignment | None = None,
    qa: IndependentReview | None = None, independent_qa_required: bool = False,
    material_disagreement: bool = False, adjudication: ManagerAdjudication | None = None, reserved_authority: bool = False,
) -> VerificationDecision:
    """Return the verification signal without changing any approval or Run status."""
    human_required = mode is VerificationMode.HUMAN
    if not isinstance(mode, VerificationMode) or not isinstance(risk, RiskTier):
        return VerificationDecision(VerificationStatus.UNVERIFIED, None, human_required, escalation_required=True)

    review = qa if _valid_review(target, assignment, qa) else None
    outcome = review.outcome if review is not None else None
    manager_passed = manager is not None and manager.target == target and manager.passed is True and _evidenced(manager.evidence_refs)
    disagreement = material_disagreement or (manager_passed and outcome is QAOutcome.FAIL)
    if disagreement and (reserved_authority or not _resolves_disagreement(target, risk, review, adjudication)):
        return VerificationDecision(VerificationStatus.DISPUTED, outcome, human_required, escalation_required=True)

    requires_qa = (
        independent_qa_required or mode in {VerificationMode.ELEVATED, VerificationMode.CRITICAL}
        or risk in {RiskTier.HIGH, RiskTier.CRITICAL, RiskTier.UNKNOWN} or assignment is not None or qa is not None
    )
    if human_required or manager is None or not manager_passed or (requires_qa and outcome is not QAOutcome.PASS):
        return VerificationDecision(VerificationStatus.UNVERIFIED, outcome, human_required)

    status = VerificationStatus.VERIFIED_WITH_LIMITATIONS if manager.has_limitations else VerificationStatus.VERIFIED
    return VerificationDecision(status, outcome, human_required)
