"""Fixed Worker Platform routes defined by DOC-088."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StrictInt, StrictStr, field_validator

from ai_res.platform.checkpoint_contract import WireModel
from ai_res.platform.manager_worker_review_contract import ReviewEvidenceReference

_Label = Annotated[StrictStr, Field(min_length=1)]


class WorkerRuntimeInput(WireModel):
    envelope: dict[str, Any]
    model_profile_id: UUID
    model_purpose: _Label
    data_classification: _Label
    budget_scope: _Label
    max_output_tokens: StrictInt = Field(gt=0)
    timeout_seconds: float = Field(gt=0, strict=True)
    existing_result_id: UUID | None = None
    source_excerpts: tuple[StrictStr, ...] = ()


class WorkerModelReply(WireModel):
    model_profile_id: UUID
    profile_key: _Label
    profile_version: StrictInt = Field(gt=0)
    provider: _Label
    provider_model_id: _Label
    pinned_model_version: _Label
    output: _Label
    input_tokens: StrictInt = Field(ge=0)
    output_tokens: StrictInt = Field(ge=0)
    latency_ms: StrictInt = Field(ge=0)


class WorkerConsultationEvidence(ReviewEvidenceReference):
    @field_validator("checksum", mode="before")
    @classmethod
    def checksum_if_present(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("Consultation checksum must be a digest when present.")
        return value


class WorkerConsultationFinding(WireModel):
    finding_id: StrictStr
    classification: Literal["FACT", "SOURCE_ASSERTION", "CONCLUSION", "HYPOTHESIS", "ASSUMPTION", "UNKNOWN"]
    statement: StrictStr
    evidence_refs: tuple[WorkerConsultationEvidence, ...]


class WorkerConsultationResult(WireModel):
    coordination_request_id: UUID
    worker_result_id: UUID
    findings: tuple[WorkerConsultationFinding, ...]
    limitations: tuple[StrictStr, ...]


class WorkerPlatformAction(StrEnum):
    READ_INPUT = "worker_run.read_input"
    CALL_MODEL = "worker_run.call_model"
    READ_CONSULTATION_RESULT = "worker_run.read_consultation_result"
    STORE_NOTICE = "worker_run.store_notice"
    STORE_RESULT = "worker_run.store_result"
    CHECKPOINT_READ = "worker_run.checkpoint_read"
    CHECKPOINT_LIST = "worker_run.checkpoint_list"
    CHECKPOINT_WRITE = "worker_run.checkpoint_write"
    CHECKPOINT_PENDING_WRITES = "worker_run.checkpoint_pending_writes"


WORKER_CHECKPOINT_ACTIONS = frozenset({
    WorkerPlatformAction.CHECKPOINT_READ, WorkerPlatformAction.CHECKPOINT_LIST,
    WorkerPlatformAction.CHECKPOINT_WRITE, WorkerPlatformAction.CHECKPOINT_PENDING_WRITES,
})

_WORKER_ROUTES = {
    WorkerPlatformAction.READ_INPUT: "input",
    WorkerPlatformAction.CALL_MODEL: "model/call",
    WorkerPlatformAction.READ_CONSULTATION_RESULT: "consultation-result/read",
    WorkerPlatformAction.STORE_NOTICE: "notices",
    WorkerPlatformAction.STORE_RESULT: "result",
    WorkerPlatformAction.CHECKPOINT_READ: "checkpoints/read",
    WorkerPlatformAction.CHECKPOINT_LIST: "checkpoints/list",
    WorkerPlatformAction.CHECKPOINT_WRITE: "checkpoints/write",
    WorkerPlatformAction.CHECKPOINT_PENDING_WRITES: "checkpoints/pending-writes",
}


@dataclass(frozen=True, slots=True)
class WorkerPlatformRequest:
    action: WorkerPlatformAction
    worker_run_id: UUID
    body: bytes

    @property
    def path(self) -> str:
        return f"/internal/v1/worker-runs/{self.worker_run_id}/{_WORKER_ROUTES[self.action]}"
