"""Compact DOC-007 v1.1 coordination proposal, carried by a WorkerNotice."""

from typing import Annotated

from pydantic import Field, StringConstraints

from ai_res.worker_contracts.coordination import (
    AcceptanceCriterion as AcceptanceCriterion,
)
from ai_res.worker_contracts.coordination import (
    CoordinationEvidenceRef,
    CoordinationProposal,
)
from ai_res.worker_contracts.coordination import (
    CoordinationType as CoordinationType,
)
from ai_res.worker_contracts.coordination import (
    OutputSchemaRef as OutputSchemaRef,
)
from ai_res.worker_contracts.models import WorkerNoticeModel


class EvidenceRef(CoordinationEvidenceRef):
    locator: str | None = Field(default=None, repr=False)
    quote: Annotated[str, StringConstraints(max_length=2000)] | None = Field(default=None, repr=False)


class WorkerCoordinationRequest(CoordinationProposal[EvidenceRef]):
    idempotency_key: str = Field(min_length=16, max_length=128, repr=False)


_NOTICE_TYPE = {
    CoordinationType.CONSULTATION: "CONSULTATION_REQUEST",
    CoordinationType.DELEGATED_SUBTASK: "DELEGATED_SUBTASK_PROPOSAL",
    CoordinationType.HANDOFF: "HANDOFF_PROPOSAL",
}


def request_from_notice(notice: WorkerNoticeModel) -> WorkerCoordinationRequest:
    """Bind a canonical, already validated WorkerNotice to its inner proposal."""
    request = WorkerCoordinationRequest.model_validate(notice.coordination_request)
    if (request.source_worker_run_id != notice.worker_run_id or request.contract_version != notice.contract_version
            or _NOTICE_TYPE[request.request_type] != notice.notice_type):
        raise ValueError("coordination proposal does not match its WorkerNotice")
    return request
