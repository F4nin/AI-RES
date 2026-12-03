from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from ai_res.modules.worker_verification.decision import (
    IndependentReview,
    ManagerAdjudication,
    ManagerVerification,
    QAOutcome,
    QAReviewAssignment,
    RiskTier,
    VerificationMode,
    VerificationStatus,
    VerificationTarget,
    evaluate_verification,
)

NOW = datetime(2026, 11, 24, tzinfo=UTC)


@pytest.fixture
def evidence() -> tuple[VerificationTarget, ManagerVerification, QAReviewAssignment, IndependentReview]:
    target = VerificationTarget(uuid4(), uuid4(), uuid4())
    manager = ManagerVerification(target, passed=True, evidence_refs=(uuid4(),))
    assignment = QAReviewAssignment(uuid4(), target, uuid4(), uuid4(), uuid4(), reviewer_role="QUALITY_ASSURANCE")
    review = IndependentReview(
        assignment, qa_result_id=uuid4(), outcome=QAOutcome.PASS, evidence_refs=(uuid4(),), findings_recorded_at=NOW,
    )
    return target, manager, assignment, review


def test_standard_needs_manager_verification_of_exact_result(evidence):
    target, manager, _, _ = evidence
    for missing in (None, replace(manager, target=replace(target, result_id=uuid4())), replace(manager, passed=False),
                    replace(manager, evidence_refs=())):
        decision = evaluate_verification(target, VerificationMode.STANDARD, RiskTier.LOW, manager=missing)
        assert decision.status is VerificationStatus.UNVERIFIED
    verified = evaluate_verification(target, VerificationMode.STANDARD, RiskTier.LOW, manager=manager)
    assert verified.status is VerificationStatus.VERIFIED
    bounded = evaluate_verification(target, VerificationMode.STANDARD, RiskTier.LOW, manager=replace(manager, has_limitations=True))
    assert bounded.status is VerificationStatus.VERIFIED_WITH_LIMITATIONS


@pytest.mark.parametrize(("mode", "risk", "mandated"), [
    (VerificationMode.ELEVATED, RiskTier.LOW, False),
    (VerificationMode.CRITICAL, RiskTier.LOW, False),
    (VerificationMode.STANDARD, RiskTier.HIGH, False),
    (VerificationMode.STANDARD, RiskTier.CRITICAL, False),
    (VerificationMode.STANDARD, RiskTier.LOW, True),
    (VerificationMode.STANDARD, RiskTier.UNKNOWN, False),
])
def test_mandatory_independent_qa_cannot_be_replaced_by_manager(mode, risk, mandated, evidence):
    target, manager, assignment, review = evidence
    for missing in (None, replace(review, outcome=QAOutcome.UNABLE_TO_VERIFY), replace(review, outcome=QAOutcome.NEEDS_CLARIFICATION)):
        decision = evaluate_verification(target, mode, risk, manager=manager, assignment=assignment, qa=missing, independent_qa_required=mandated)
        assert decision.status is VerificationStatus.UNVERIFIED
        assert not decision.escalation_required
    checked = evaluate_verification(target, mode, risk, manager=manager, assignment=assignment, qa=review, independent_qa_required=mandated)
    assert checked.status is VerificationStatus.VERIFIED
    assert checked.qa_outcome is QAOutcome.PASS


@pytest.mark.parametrize("risk", [RiskTier.LOW, RiskTier.HIGH, RiskTier.CRITICAL])
def test_independent_failure_disputes_an_exact_evidenced_manager_pass(risk, evidence):
    target, manager, assignment, review = evidence
    review = replace(review, outcome=QAOutcome.FAIL)
    disputed = evaluate_verification(target, VerificationMode.CRITICAL, risk, manager=manager, assignment=assignment, qa=review)
    assert disputed.status is VerificationStatus.DISPUTED and disputed.escalation_required
    assert disputed.qa_outcome is QAOutcome.FAIL
    for invalid_manager in (None, replace(manager, passed=False), replace(manager, evidence_refs=()),
                            replace(manager, target=replace(target, result_id=uuid4()))):
        unverified = evaluate_verification(target, VerificationMode.CRITICAL, risk, manager=invalid_manager, assignment=assignment, qa=review)
        assert unverified.status is VerificationStatus.UNVERIFIED and not unverified.escalation_required


def test_self_assessment_and_qa_reference_substitutions_are_refused(evidence):
    target, manager, assignment, review = evidence
    for invalid in (replace(assignment, reviewer_run_id=target.run_id), replace(assignment, reviewer_context_version_id=target.context_version_id),
                    replace(assignment, reviewer_role="REQUIREMENTS"),
                    replace(assignment, target=replace(target, result_id=uuid4()))):
        decision = evaluate_verification(target, VerificationMode.CRITICAL, RiskTier.HIGH, manager=manager, assignment=invalid,
                                         qa=replace(review, assignment=invalid))
        assert decision.status is VerificationStatus.UNVERIFIED and decision.qa_outcome is None
    for mismatched in (replace(review, assignment=replace(assignment, review_id=uuid4())),
                       replace(review, assignment=replace(assignment, readiness_evaluation_id=uuid4())),
                       replace(review, qa_result_id=target.result_id), replace(review, qa_result_id=None), replace(review, evidence_refs=())):
        decision = evaluate_verification(target, VerificationMode.CRITICAL, RiskTier.HIGH, manager=manager, assignment=assignment, qa=mismatched)
        assert decision.status is VerificationStatus.UNVERIFIED and decision.qa_outcome is None


def test_staged_qa_records_findings_before_disclosure_or_documents_fallback(evidence):
    target, manager, assignment, review = evidence
    for valid in (review, replace(review, author_disclosed_at=NOW + timedelta(seconds=1)),
                  replace(review, author_disclosed_at=NOW, visible_result_reason="Artifact conformance requires the exact artifact.")):
        decision = evaluate_verification(target, VerificationMode.CRITICAL, RiskTier.LOW, manager=manager, assignment=assignment, qa=valid)
        assert decision.status is VerificationStatus.VERIFIED
    for invalid in (replace(review, author_disclosed_at=NOW), replace(review, author_disclosed_at=NOW - timedelta(seconds=1), visible_result_reason=" "),
                    replace(review, findings_recorded_at=NOW.replace(tzinfo=None))):
        decision = evaluate_verification(target, VerificationMode.CRITICAL, RiskTier.LOW, manager=manager, assignment=assignment, qa=invalid)
        assert decision.status is VerificationStatus.UNVERIFIED


def test_material_disagreement_has_narrow_low_risk_resolution(evidence):
    target, manager, assignment, review = evidence
    adjudication = ManagerAdjudication(target, assignment.review_id, uuid4(), uuid4(), (uuid4(),), "Compared the primary evidence.")

    def assess(risk, resolution, qa=review, *, reserved=False):
        return evaluate_verification(target, VerificationMode.CRITICAL, risk, manager=manager, assignment=assignment, qa=qa,
                                     material_disagreement=True, adjudication=resolution, reserved_authority=reserved)

    for risk in (RiskTier.UNKNOWN, RiskTier.MEDIUM, RiskTier.HIGH, RiskTier.CRITICAL):
        decision = assess(risk, adjudication)
        assert decision.status is VerificationStatus.DISPUTED and decision.escalation_required
    for invalid in (None, replace(adjudication, review_id=uuid4()), replace(adjudication, rationale=" "), replace(adjudication, evidence_refs=())):
        decision = assess(RiskTier.LOW, invalid)
        assert decision.status is VerificationStatus.DISPUTED and decision.escalation_required
    assert assess(RiskTier.LOW, adjudication).status is VerificationStatus.VERIFIED
    assert assess(RiskTier.LOW, adjudication, reserved=True).status is VerificationStatus.DISPUTED
    failed = assess(RiskTier.LOW, adjudication, replace(review, outcome=QAOutcome.FAIL))
    assert failed.status is VerificationStatus.UNVERIFIED and failed.qa_outcome is QAOutcome.FAIL


def test_human_approval_is_required_separately(evidence):
    target, manager, assignment, review = evidence
    decision = evaluate_verification(target, VerificationMode.HUMAN, RiskTier.CRITICAL, manager=manager, assignment=assignment, qa=review)
    assert decision.status is VerificationStatus.UNVERIFIED
    assert decision.human_approval_required
    assert decision.qa_outcome is QAOutcome.PASS
