"""Persist an authorized Review for a distinct QA run and its immutable result.

The caller owns the trusted Backend tenant UoW and authorization for these
commands. Author disclosure returns an exact ID for the caller's separately
authorized read. There is no Runtime endpoint or scheduling side effect here.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_resolvers, context_resources_current
from ai_res.db.cas import canonical_json
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef
from ai_res.modules.events.aggregate_events import AppendedEvent, EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.modules.worker_verification.decision import IndependentReview, QAOutcome, QAReviewAssignment, VerificationTarget
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

_QA_OUTPUT_STATES = frozenset({"RUNNING", "RESULT_SUBMITTED", "VALIDATING", "REVIEW_PENDING", "QA_PENDING", "COMPLETED"})


@dataclass(frozen=True, slots=True)
class ScheduledWorkerReview:
    id: UUID
    target: VerificationTarget
    reviewer_run_id: UUID
    reviewer_context_version_id: UUID


@dataclass(frozen=True, slots=True)
class RecordedManagerReworkReview:
    id: UUID
    target: VerificationTarget
    verification_id: UUID
    manager_id: UUID
    reason_codes: tuple[str, ...]
    recorded_at: datetime
    correlation_id: UUID


async def _audit(session: AsyncSession, row: RowMapping, review_id: UUID, correlation_id: UUID, action: str) -> None:
    await SqlAuditWriter(session).write(AuditRecord(
        organization_id=str(row.organization_id), project_id=str(row.project_id), actor_type="SYSTEM",
        action=action, resource_type="WORKER_RESULT_REVIEW", resource_id=str(review_id),
        outcome=AuditOutcome.SUCCEEDED, request_id=str(correlation_id),
        details={"sourceWorkerRunId": str(row.source_worker_run_id), "qaWorkerRunId": str(row.reviewer_worker_run_id)},
    ))


def _scheduled(review_id: UUID, row: RowMapping, source_result_id: UUID) -> ScheduledWorkerReview:
    target = VerificationTarget(row.source_worker_run_id, source_result_id, row.source_context_version_id)
    return ScheduledWorkerReview(review_id, target, row.reviewer_worker_run_id, row.reviewer_context_version_id)


def _not_found() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker review scope not found.")


async def record_manager_rework_review(
    session: AsyncSession, *, review_id: UUID, verification_id: UUID, authenticated_manager_id: UUID,
    reason_codes: tuple[str, ...], correlation_id: UUID,
) -> RecordedManagerReworkReview:
    """Persist a Manager Review using already authorized identity and stored verification evidence."""
    async with session.begin_nested():
        source = (await session.execute(text("""
            SELECT run.organization_id,run.project_id,run.id,run.context_package_version_id,assessment.source_result_id
            FROM governance.worker_result_verifications assessment
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id)=
                (assessment.organization_id,assessment.project_id,assessment.source_worker_run_id)
            WHERE assessment.id=:verification FOR NO KEY UPDATE OF run
        """), {"verification": verification_id})).one_or_none()
        if source is None:
            raise _not_found()
        target = VerificationTarget(source.id, source.source_result_id, source.context_package_version_id)
        prior = (await session.execute(text("""
            SELECT verification_id,manager_id,reason_codes,recorded_at,correlation_id FROM governance.worker_manager_rework_reviews
            WHERE id=:review
        """), {"review": review_id})).one_or_none()
        if prior is not None:
            if (prior.verification_id, prior.manager_id, tuple(prior.reason_codes)) != (verification_id, authenticated_manager_id, reason_codes):
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Manager Review differs from the prior command.")
            return RecordedManagerReworkReview(
                review_id, target, verification_id, authenticated_manager_id, reason_codes, prior.recorded_at, prior.correlation_id,
            )

        context = await ContextRepository(session).load(source.organization_id, source.project_id, target.context_version_id)
        if not await context_resources_current(session, context, lock=True):
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Manager Review evidence is unavailable.")
        timestamp = await session.scalar(text("""
            INSERT INTO governance.worker_manager_rework_reviews (
                id,organization_id,project_id,source_worker_run_id,source_result_id,context_package_version_id,
                verification_id,manager_id,reason_codes,correlation_id
            ) VALUES (:id,:org,:project,:run,:result,:context,:verification,:manager,CAST(:reason_codes AS jsonb),:correlation)
            ON CONFLICT (id) DO NOTHING RETURNING recorded_at
        """), {
            "id": review_id, "org": source.organization_id, "project": source.project_id,
            "run": target.run_id, "result": target.result_id, "context": target.context_version_id, "verification": verification_id,
            "manager": authenticated_manager_id, "reason_codes": canonical_json(reason_codes), "correlation": correlation_id,
        })
        if not isinstance(timestamp, datetime):
            raise _not_found()
        return RecordedManagerReworkReview(review_id, target, verification_id, authenticated_manager_id, reason_codes, timestamp, correlation_id)


async def apply_standard_manager_rework(
    session: AsyncSession, *, review_id: UUID, verification_id: UUID, authenticated_manager_id: UUID,
    reason_codes: tuple[str, ...], correlation_id: UUID,
) -> AppendedEvent:
    """Apply an already authorized Manager decision to its exact source Run in the tenant UoW."""
    async with session.begin_nested():
        review = await record_manager_rework_review(
            session, review_id=review_id, verification_id=verification_id, authenticated_manager_id=authenticated_manager_id,
            reason_codes=reason_codes, correlation_id=correlation_id,
        )
        runs = WorkerRunRepository(session)
        run = await runs.get(review.target.run_id)
        if run is None:
            raise _not_found()
        details = {"reviewId": str(review.id), "reworkReasonCodes": list(review.reason_codes), "derivedRunRequired": True}
        if run.status == "REWORK_REQUIRED":
            prior = (await session.execute(text("""
                SELECT event_id,aggregate_sequence,aggregate_version AS row_version
                FROM agents.worker_run_events
                WHERE worker_run_id=:run AND aggregate_sequence=:sequence AND aggregate_version=:version
                  AND event_type='worker_run.rework_required' AND schema_version=1
                  AND from_status='REVIEW_PENDING' AND to_status='REWORK_REQUIRED'
                  AND actor_type='MANAGER' AND actor_id=:manager AND correlation_id=:correlation
                  AND occurred_at>=:recorded_at AND data=CAST(:details AS jsonb)
                  AND governance.standard_worker_rework_evidenced(:org,:project,:run,:result,:context,:verification,occurred_at)
            """), {
                "run": run.id, "sequence": run.last_event_sequence, "version": run.row_version, "manager": review.manager_id,
                "correlation": review.correlation_id, "recorded_at": review.recorded_at, "details": canonical_json(details),
                "org": run.organization_id, "project": run.project_id, "result": review.target.result_id,
                "context": review.target.context_version_id, "verification": review.verification_id,
            })).mappings().one_or_none()
            if prior is None:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "WorkerRun already has a different rework decision.")
            return AppendedEvent(**prior)

        # Apply the STANDARD command only on its own evidence path, including
        # when a historical Manager Review ID also exists in independent QA.
        eligible = run.status == "REVIEW_PENDING" and await session.scalar(text("""
            SELECT governance.standard_worker_rework_evidenced(:org,:project,:run,:result,:context,:verification,clock_timestamp())
        """), {
            "org": run.organization_id, "project": run.project_id, "run": run.id, "result": review.target.result_id,
            "context": review.target.context_version_id, "verification": review.verification_id,
        })
        if not eligible:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "WorkerRun requires current STANDARD rework evidence.")
        return await runs.transition(run, "REWORK_REQUIRED", EventSpec(
            "worker_run.rework_required", 1, "MANAGER", review.correlation_id, (DOMAIN_DESTINATION,),
            data=details, actor_id=review.manager_id,
        ))


_EVIDENCE_TYPES = {
    "RequirementVersion": (ContextItemKind.REQUIREMENT_VERSION, "requirements.requirements"),
    "SourceVersion": (ContextItemKind.SOURCE_VERSION, "sources.sources"),
    "ArtifactVersion": (ContextItemKind.ARTIFACT_VERSION, "artifacts.artifacts"),
}


async def verify_worker_review_evidence(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, context_version_id: UUID, refs: list[Any],
) -> tuple[UUID, ...]:
    """Check exact references against the sealed QA context and current resource metadata."""
    denied = ProblemError(ErrorCode.ACCESS_DENIED, "QA evidence is outside the reviewer's assigned context.")
    context = await ContextRepository(session).load(organization_id, project_id, context_version_id)
    items = {item.ref: item for item in context.manifest.items}
    readers = context_resolvers(session)
    checked: dict[ContextRef, None] = {}
    for raw in refs:
        try:
            kind, table = _EVIDENCE_TYPES[raw["objectType"]]
            ref = ContextRef(kind, UUID(raw["versionId"]))
            object_id = UUID(raw["objectId"])
            item = items[ref]
        except (ValueError, TypeError, AttributeError, KeyError):
            raise denied from None
        if object_id != item.object_id or any(raw.get(field) is not None for field in ("fragmentId", "locator", "quote")):
            raise denied
        checksum = raw.get("checksum")
        if checksum is not None and (not isinstance(checksum, str) or checksum.lower() != item.content_digest):
            raise denied
        if ref in checked:
            continue
        root = await session.scalar(text(
            f"SELECT id FROM {table} WHERE id=:id AND organization_id=:org AND project_id=:project AND status='ACTIVE' FOR SHARE",  # noqa: S608
        ), {"id": object_id, "org": organization_id, "project": project_id})
        if root is None:
            raise denied
        meta = await readers[kind].resolve(ref.version_id, organization_id, project_id)
        if (meta.object_id, meta.version_number, meta.content_digest) != (item.object_id, item.version_number, item.content_digest):
            raise denied
        checked[ref] = None
    if not checked:
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "QA output requires exact version evidence.")
    return tuple(dict.fromkeys(ref.version_id for ref in checked))


async def schedule_worker_review(
    session: AsyncSession, *, source_result_id: UUID, reviewer_run_id: UUID, correlation_id: UUID,
    visible_result_reason: str | None = None,
) -> ScheduledWorkerReview:
    """Bind an unstarted QA run exactly once. Default disclosure is blind-first."""
    if visible_result_reason is not None and not (0 < len(visible_result_reason.strip()) <= 1000):
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "Author visibility requires a documented reason.")
    reason = visible_result_reason.strip() if visible_result_reason is not None else None
    async with session.begin_nested():
        source = await session.scalar(text("""
            SELECT source.id FROM agents.worker_results result
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (result.worker_run_id,result.organization_id,result.project_id)
            WHERE result.id=:target FOR NO KEY UPDATE OF source
        """), {"target": source_result_id})
        if source is None:
            raise _not_found()
        row = (await session.execute(text("""
            SELECT qa.organization_id,qa.project_id,qa.status,qa.started_with_readiness_evaluation_id,
                qa.id AS reviewer_worker_run_id,qa.context_package_version_id AS reviewer_context_version_id,
                source.id AS source_worker_run_id,source.context_package_version_id AS source_context_version_id
            FROM agents.worker_runs qa
            JOIN agents.worker_definition_versions dv ON dv.id=qa.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (qa.derived_from_worker_run_id,qa.organization_id,qa.project_id)
            JOIN agents.worker_results target ON (target.worker_run_id,target.organization_id,target.project_id)=
                (source.id,source.organization_id,source.project_id)
            WHERE qa.id=:reviewer AND target.id=:target AND d.worker_role='QUALITY_ASSURANCE'
              AND qa.derivation_reason='INDEPENDENT_REVIEW' AND qa.context_package_version_id<>source.context_package_version_id
            FOR NO KEY UPDATE OF qa
        """), {"reviewer": reviewer_run_id, "target": source_result_id})).mappings().one_or_none()
        if row is None:
            raise _not_found()
        existing = (await session.execute(text("""
            SELECT id,source_result_id,visible_result_reason FROM governance.worker_result_reviews WHERE reviewer_worker_run_id=:reviewer
        """), {"reviewer": reviewer_run_id})).mappings().one_or_none()
        if existing is not None:
            if existing.source_result_id != source_result_id or existing.visible_result_reason != reason:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker review binding differs from its prior request.")
            return _scheduled(existing.id, row, source_result_id)
        if row.started_with_readiness_evaluation_id is not None or row.status not in {"CREATED", "PREPARING", "WAITING_FOR_GATE", "QUEUED"}:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "A QA review must be bound before the reviewer starts.")
        review_id = new_id()
        await session.execute(text("""
            INSERT INTO governance.worker_result_reviews
                (id,organization_id,project_id,source_worker_run_id,source_result_id,reviewer_worker_run_id,visible_result_reason)
            VALUES (:review,:org,:project,:source,:target,:reviewer,:reason)
        """), {"review": review_id, "org": row.organization_id, "project": row.project_id,
               "source": row.source_worker_run_id, "target": source_result_id, "reviewer": reviewer_run_id, "reason": reason})
        await _audit(session, row, review_id, correlation_id, "WORKER_REVIEW_REQUESTED")
        return _scheduled(review_id, row, source_result_id)


async def _lock_review(session: AsyncSession, review_id: UUID, reviewer_run_id: UUID) -> RowMapping:
    # The reviewer row serializes schedule, finding and disclosure without granting UPDATE on immutable Review records.
    row = (await session.execute(text("""
        SELECT review.*, source.context_package_version_id AS source_context_version_id,
            qa.context_package_version_id AS reviewer_context_version_id, qa.started_with_readiness_evaluation_id,
            d.worker_role,qa.status AS reviewer_status
        FROM governance.worker_result_reviews review
        JOIN agents.worker_runs qa ON (qa.id,qa.organization_id,qa.project_id)=
            (review.reviewer_worker_run_id,review.organization_id,review.project_id)
        JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
            (review.source_worker_run_id,review.organization_id,review.project_id)
        JOIN agents.worker_definition_versions dv ON dv.id=qa.worker_definition_version_id
        JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
        WHERE review.id=:review AND qa.id=:reviewer AND qa.derivation_reason='INDEPENDENT_REVIEW'
          AND qa.derived_from_worker_run_id=source.id AND d.worker_role='QUALITY_ASSURANCE'
          AND qa.context_package_version_id<>source.context_package_version_id
        FOR NO KEY UPDATE OF qa
    """), {"review": review_id, "reviewer": reviewer_run_id})).mappings().one_or_none()
    if row is None:
        raise _not_found()
    return row


async def record_author_review_disclosure(
    session: AsyncSession, *, review_id: UUID, reviewer_run_id: UUID, correlation_id: UUID,
) -> UUID:
    """Record the first author-result exposure decision before the scoped read."""
    async with session.begin_nested():
        row = await _lock_review(session, review_id, reviewer_run_id)
        if row.started_with_readiness_evaluation_id is None or row.reviewer_status not in _QA_OUTPUT_STATES:
            raise _not_found()
        disclosure = await session.scalar(text("""
            SELECT disclosed_at FROM governance.worker_review_disclosures WHERE review_id=:review
        """), {"review": review_id})
        if disclosure is None:
            if row.visible_result_reason is None:
                finding = (await session.execute(text("""
                    SELECT finding.evidence_refs, jsonb_path_query_array(result.payload,'$.findings[*].evidenceRefs[*]') AS evidence
                    FROM governance.worker_review_findings finding
                    JOIN agents.worker_results result ON (result.id,result.worker_run_id,result.organization_id,result.project_id)=
                        (finding.reviewer_result_id,finding.reviewer_worker_run_id,finding.organization_id,finding.project_id)
                    WHERE finding.review_id=:review AND finding.readiness_evaluation_id=:gate
                      AND result.payload->>'resultStatus'='COMPLETED' AND result.payload->>'outcome'=finding.outcome
                """), {"review": review_id, "gate": row.started_with_readiness_evaluation_id})).mappings().one_or_none()
                if finding is None:
                    raise _not_found()
                evidence = await verify_worker_review_evidence(
                    session, organization_id=row.organization_id, project_id=row.project_id,
                    context_version_id=row.reviewer_context_version_id, refs=finding.evidence,
                )
                if evidence != tuple(finding.evidence_refs):
                    raise _not_found()
            await session.execute(text("""
                INSERT INTO governance.worker_review_disclosures (review_id,organization_id,project_id,reviewer_worker_run_id)
                VALUES (:review,:org,:project,:reviewer)
            """), {"review": review_id, "org": row.organization_id, "project": row.project_id, "reviewer": reviewer_run_id})
            await _audit(session, row, review_id, correlation_id, "WORKER_REVIEW_AUTHOR_DISCLOSED")
        source_result_id: UUID = row.source_result_id
        return source_result_id


def _independent_review(review_id: UUID, row: RowMapping, finding: RowMapping, disclosed_at: object) -> IndependentReview:
    scheduled = _scheduled(review_id, row, row.source_result_id)
    assignment = QAReviewAssignment(review_id, scheduled.target, scheduled.reviewer_run_id, scheduled.reviewer_context_version_id,
                                    finding.readiness_evaluation_id, row.worker_role)
    return IndependentReview(assignment, finding.reviewer_result_id, QAOutcome(finding.outcome), tuple(finding.evidence_refs),
                             finding.recorded_at, disclosed_at if isinstance(disclosed_at, datetime) else None, row.visible_result_reason)


async def record_independent_review(
    session: AsyncSession, *, review_id: UUID, reviewer_run_id: UUID, reviewer_result_id: UUID, correlation_id: UUID,
) -> IndependentReview:
    """Record observations from the assigned, already stored QA WorkerResult."""
    params = {"review": review_id, "reviewer": reviewer_run_id, "result": reviewer_result_id}
    async with session.begin_nested():
        row = await _lock_review(session, review_id, reviewer_run_id)
        disclosed = await session.scalar(text("""
            SELECT disclosed_at FROM governance.worker_review_disclosures WHERE review_id=:review
        """), params)
        prior = (await session.execute(text("""
            SELECT reviewer_result_id,readiness_evaluation_id,recorded_at,outcome,evidence_refs
            FROM governance.worker_review_findings WHERE review_id=:review
        """), params)).mappings().one_or_none()
        if prior is not None:
            if prior.reviewer_result_id != reviewer_result_id:
                raise _not_found()
            return _independent_review(review_id, row, prior, disclosed)
        if row.started_with_readiness_evaluation_id is None or row.reviewer_status not in _QA_OUTPUT_STATES:
            raise _not_found()
        facts = (await session.execute(text("""
            SELECT result.payload->>'outcome' AS outcome,result.payload->'blockers' AS blockers,
                jsonb_path_query_array(result.payload,'$.findings[*].evidenceRefs[*]') AS evidence
            FROM agents.worker_results result
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(result.worker_run_id,:gate)
            WHERE result.id=:result AND result.worker_run_id=:reviewer
              AND result.payload->>'resultStatus'='COMPLETED'
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')
        """), params | {"gate": row.started_with_readiness_evaluation_id})).mappings().one_or_none()
        if facts is None:
            raise _not_found()
        try:
            outcome = QAOutcome(facts.outcome)
        except ValueError:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "QA output lacks a supported outcome.") from None
        if outcome is QAOutcome.PASS and facts.blockers != []:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "QA PASS requires an empty blocker list.")
        evidence = await verify_worker_review_evidence(
            session, organization_id=row.organization_id, project_id=row.project_id, context_version_id=row.reviewer_context_version_id,
            refs=facts.evidence,
        )
        finding = (await session.execute(text("""
            INSERT INTO governance.worker_review_findings (review_id,organization_id,project_id,reviewer_worker_run_id,
                reviewer_result_id,readiness_evaluation_id,outcome,evidence_refs)
            VALUES (:review,:org,:project,:reviewer,:result,:gate,:outcome,:evidence)
            RETURNING reviewer_result_id,readiness_evaluation_id,recorded_at,outcome,evidence_refs
        """), params | {"org": row.organization_id, "project": row.project_id, "gate": row.started_with_readiness_evaluation_id,
                        "outcome": outcome.value, "evidence": list(evidence)})).mappings().one()
        await _audit(session, row, review_id, correlation_id, "WORKER_REVIEW_FINDINGS_RECORDED")
        return _independent_review(review_id, row, finding, disclosed)
