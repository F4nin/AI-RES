"""Durable audit fact for an original that was rejected or could not be cleared before extraction."""

import re
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.sources.originals import SourceVersionRef
from ai_res.platform.ports import AuditOutcome, AuditRecord

_REASON = re.compile(r"[A-Z][A-Z_]{0,39}")
_NAMESPACE = uuid5(NAMESPACE_URL, "ai-res:source-ingestion-rejected")


def rejection_reason(error: Exception) -> str:
    """The stable reason code of a rejection; anything else is reported as a generic code so no content can enter the audit row."""
    reason = error.args[0] if error.args else None
    return reason if isinstance(reason, str) and _REASON.fullmatch(reason) else "REJECTED"


async def record_ingestion_rejection(session: AsyncSession, ref: SourceVersionRef, *, pipeline: str, reason: str, correlation_id: UUID) -> None:
    """Write in the caller's transaction, after the caller has revalidated its authority. Carries ids and a reason code only.

    One row per (version, pipeline, reason): a retryable outage repeated on every attempt does not grow the audit log.
    """
    await SqlAuditWriter(session).write_once(AuditRecord(
        action="SOURCE_INGESTION_REJECTED", outcome=AuditOutcome.FAILED, actor_type="SYSTEM",
        resource_type="SOURCE_VERSION", resource_id=str(ref.version_id),
        organization_id=str(ref.organization_id), project_id=str(ref.project_id), request_id=str(correlation_id),
        details={"sourceId": str(ref.source_id), "sourceVersionId": str(ref.version_id), "pipeline": pipeline, "reason": reason},
    ), uuid5(_NAMESPACE, f"{ref.version_id}:{pipeline}:{reason}"))
