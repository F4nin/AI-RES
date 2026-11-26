"""Trusted Backend persistence for the independent verification status of a WorkerResult."""

import hashlib
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.worker_reviews import verify_worker_review_evidence
from ai_res.db.cas import canonical_json
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.worker_verification.decision import (
    IndependentReview,
    ManagerAdjudication,
    ManagerVerification,
    QAOutcome,
    QAReviewAssignment,
    RiskTier,
    VerificationDecision,
    VerificationMode,
    VerificationStatus,
    VerificationTarget,
    evaluate_verification,
)
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class VerificationAssessment:
    """Server-owned inputs. Authorization and fresh Policy/Rule evidence are supplied by the caller."""

    id: UUID
    source_result_id: UUID
    mode: VerificationMode
    risk: RiskTier
    manager: ManagerVerification | None = None
    review_id: UUID | None = None
    independent_qa_required: bool = False
    material_disagreement: bool = False
    adjudication: ManagerAdjudication | None = None
    reserved_authority: bool = False


@dataclass(frozen=True, slots=True)
class RecordedVerification:
    id: UUID
    target: VerificationTarget
    review_id: UUID | None
    decision: VerificationDecision
    recorded_at: datetime


def _intent(assessment: VerificationAssessment, target: VerificationTarget) -> dict[str, object]:
    manager = assessment.manager
    adjudication = assessment.adjudication
    if manager is not None and manager.target != target:
        raise _not_found()
    if adjudication is not None and (adjudication.target != target or adjudication.review_id != assessment.review_id):
        raise _not_found()
    return {
        "sourceResultId": str(target.result_id), "reviewId": None if assessment.review_id is None else str(assessment.review_id),
        "verificationMode": assessment.mode.value, "riskTier": assessment.risk.value,
        "independentQaRequired": assessment.independent_qa_required, "materialDisagreement": assessment.material_disagreement,
        "reservedAuthority": assessment.reserved_authority,
        "managerVerification": None if manager is None else {
            "passed": manager.passed, "hasLimitations": manager.has_limitations, "evidenceRefs": [str(ref) for ref in manager.evidence_refs],
        },
        "adjudication": None if adjudication is None else {
            "riskRuleRef": str(adjudication.risk_rule_ref), "policyDecisionRef": str(adjudication.policy_decision_ref),
            "evidenceRefs": [str(ref) for ref in adjudication.evidence_refs], "rationale": adjudication.rationale,
        },
    }


def _not_found() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker verification scope not found.")


async def _independent_evidence(session: AsyncSession, target: VerificationTarget, review_id: UUID) -> IndependentReview | None:
    row = (await session.execute(text("""
        SELECT reviewer.id AS reviewer_run_id,reviewer.context_package_version_id,registry.worker_role,review.visible_result_reason,
            review.organization_id,review.project_id,qa.payload->>'resultStatus' AS result_status,qa.payload->>'outcome' AS reported_outcome,
            qa.payload->'blockers' AS reported_blockers,
            jsonb_path_query_array(qa.payload,'$.findings[*].evidenceRefs[*]') AS reported_evidence,
            findings.reviewer_result_id,findings.readiness_evaluation_id,findings.outcome,findings.evidence_refs,findings.recorded_at,
            disclosures.disclosed_at
        FROM governance.worker_result_reviews review
        JOIN agents.worker_runs reviewer ON (reviewer.organization_id,reviewer.project_id,reviewer.id)=
            (review.organization_id,review.project_id,review.reviewer_worker_run_id)
        JOIN agents.worker_definition_versions version ON version.id=reviewer.worker_definition_version_id
        JOIN agents.worker_definitions registry ON registry.id=version.worker_definition_id
        LEFT JOIN governance.worker_review_findings findings ON findings.review_id=review.id
        LEFT JOIN governance.worker_review_disclosures disclosures ON disclosures.review_id=review.id
        LEFT JOIN agents.worker_results qa ON (qa.organization_id,qa.project_id,qa.worker_run_id,qa.id)=
            (review.organization_id,review.project_id,reviewer.id,findings.reviewer_result_id)
        WHERE review.id=:review AND review.source_result_id=:result AND review.source_worker_run_id=:source
          AND reviewer.derivation_reason='INDEPENDENT_REVIEW' AND reviewer.derived_from_worker_run_id=:source
          AND reviewer.context_package_version_id<>:source_context AND registry.worker_role='QUALITY_ASSURANCE'
    """), {"review": review_id, "result": target.result_id, "source": target.run_id, "source_context": target.context_version_id})).mappings().one_or_none()
    if row is None:
        raise _not_found()
    if (row.reviewer_result_id is None or row.result_status != "COMPLETED" or row.reported_outcome != row.outcome
            or (row.outcome == QAOutcome.PASS and row.reported_blockers != [])):
        return None
    try:
        evidence = await verify_worker_review_evidence(
            session, organization_id=row.organization_id, project_id=row.project_id, context_version_id=row.context_package_version_id,
            refs=row.reported_evidence,
        )
    except ProblemError as error:
        if error.code in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED, ErrorCode.VALIDATION_ERROR}:
            return None
        raise
    if evidence != tuple(row.evidence_refs):
        return None
    assignment = QAReviewAssignment(review_id, target, row.reviewer_run_id, row.context_package_version_id,
                                    row.readiness_evaluation_id, row.worker_role)
    return IndependentReview(assignment, row.reviewer_result_id, QAOutcome(row.outcome), evidence,
                             row.recorded_at, row.disclosed_at, row.visible_result_reason)


def _evidence_snapshot(qa: IndependentReview | None) -> dict[str, object] | None:
    if qa is None:
        return None
    return {
        "reviewerWorkerRunId": str(qa.assignment.reviewer_run_id), "reviewerResultId": str(qa.qa_result_id),
        "readinessEvaluationId": str(qa.assignment.readiness_evaluation_id), "outcome": qa.outcome.value,
        "findingsRecordedAt": qa.findings_recorded_at.isoformat(),
        "authorDisclosedAt": qa.author_disclosed_at.isoformat() if qa.author_disclosed_at is not None else None,
    }


async def _existing(session: AsyncSession, assessment_id: UUID) -> RowMapping | None:
    return (await session.execute(text("""
        SELECT source_result_id,input_hash,verification_status,qa_outcome,human_approval_required,escalation_required,recorded_at
        FROM governance.worker_result_verifications WHERE id=:id
    """), {"id": assessment_id})).mappings().one_or_none()


def _recorded(assessment: VerificationAssessment, target: VerificationTarget, row: RowMapping) -> RecordedVerification:
    qa_outcome = None if row.qa_outcome is None else QAOutcome(row.qa_outcome)
    decision = VerificationDecision(VerificationStatus(row.verification_status), qa_outcome, row.human_approval_required, row.escalation_required)
    return RecordedVerification(assessment.id, target, assessment.review_id, decision, row.recorded_at)


async def record_worker_verification(
    session: AsyncSession, assessment: VerificationAssessment, *, correlation_id: UUID,
) -> RecordedVerification:
    """Append an assessment and audit atomically. A replay of an ID returns its original result."""
    if not isinstance(assessment.mode, VerificationMode) or not isinstance(assessment.risk, RiskTier):
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "Worker verification requires a supported mode and risk tier.")
    async with session.begin_nested():
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker verification requires read committed isolation.")
        source = (await session.execute(text("""
            SELECT source.organization_id,source.project_id,source.id,source.context_package_version_id,
                result.payload->>'resultStatus' AS result_status
            FROM agents.worker_results result
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                (result.organization_id,result.project_id,result.worker_run_id)
            WHERE result.id=:result FOR NO KEY UPDATE OF source
        """), {"result": assessment.source_result_id})).mappings().one_or_none()
        if source is None:
            raise _not_found()
        target = VerificationTarget(source.id, assessment.source_result_id, source.context_package_version_id)
        intent = _intent(assessment, target)
        digest = hashlib.sha256(canonical_json(intent).encode()).digest()
        prior = await _existing(session, assessment.id)
        if prior is not None:
            if prior.source_result_id != target.result_id or bytes(prior.input_hash) != digest:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker verification differs from its prior assessment.")
            return _recorded(assessment, target, prior)

        qa = None if assessment.review_id is None else await _independent_evidence(session, target, assessment.review_id)
        # Scheduling uses the same source lock. An omitted Review ID cannot
        # turn an already assigned independent review into Manager-only verification.
        review_required = assessment.independent_qa_required or assessment.review_id is not None
        if not review_required:
            review_required = await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM governance.worker_result_reviews
                    WHERE source_worker_run_id=:run AND source_result_id=:result
                )
            """), {"run": target.run_id, "result": target.result_id}) is True
        decision = evaluate_verification(
            target, assessment.mode, assessment.risk, manager=assessment.manager, assignment=None if qa is None else qa.assignment, qa=qa,
            independent_qa_required=review_required,
            material_disagreement=assessment.material_disagreement, adjudication=assessment.adjudication, reserved_authority=assessment.reserved_authority,
        )
        if source.result_status != "COMPLETED" and decision.status in {VerificationStatus.VERIFIED, VerificationStatus.VERIFIED_WITH_LIMITATIONS}:
            decision = replace(decision, status=VerificationStatus.UNVERIFIED)

        result = (await session.execute(text("""
            INSERT INTO governance.worker_result_verifications (id,organization_id,project_id,source_worker_run_id,source_result_id,review_id,
                verification_mode,risk_tier,verification_status,qa_outcome,human_approval_required,escalation_required,input_hash,evidence_snapshot)
            VALUES (:id,:org,:project,:source,:result,:review,:mode,:risk,:status,:qa_outcome,:human,:escalation,:digest,CAST(:snapshot AS jsonb))
            ON CONFLICT (id) DO NOTHING
            RETURNING verification_status,qa_outcome,human_approval_required,escalation_required,recorded_at
        """), {"id": assessment.id, "org": source.organization_id, "project": source.project_id, "source": target.run_id,
               "result": target.result_id, "review": assessment.review_id, "mode": assessment.mode.value, "risk": assessment.risk.value,
               "status": decision.status.value, "qa_outcome": decision.qa_outcome, "human": decision.human_approval_required,
               "escalation": decision.escalation_required, "digest": digest,
               "snapshot": canonical_json({"intent": intent, "qaEvidence": _evidence_snapshot(qa)})})).mappings().one_or_none()
        if result is None:
            # An assessment ID may collide with a concurrent command on another Run or tenant.
            prior = await _existing(session, assessment.id)
            if prior is None:
                raise _not_found()
            if prior.source_result_id != target.result_id or bytes(prior.input_hash) != digest:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker verification differs from its prior assessment.")
            return _recorded(assessment, target, prior)
        await SqlAuditWriter(session).write(AuditRecord(
            organization_id=str(source.organization_id), project_id=str(source.project_id), actor_type="SYSTEM",
            action="WORKER_RESULT_VERIFICATION_RECORDED", outcome=AuditOutcome.SUCCEEDED, resource_type="WORKER_RESULT_VERIFICATION",
            resource_id=str(assessment.id), request_id=str(correlation_id),
            details={"workerRunId": str(target.run_id), "workerResultId": str(target.result_id),
                     "reviewId": None if assessment.review_id is None else str(assessment.review_id), "verificationStatus": decision.status.value},
        ))
        return _recorded(assessment, target, result)
