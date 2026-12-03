"""Private DOC-088 checkpoint wire models shared by Backend and Worker Runtime."""

import json
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr, StringConstraints, field_validator
from pydantic.alias_generators import to_camel

CheckpointID = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128, pattern=r"^[^\x00]+$")]
Version = StrictStr | StrictInt | StrictFloat


def checkpoint_write_key(checkpoint_id: str) -> str:
    return "checkpoint-" + sha256(checkpoint_id.encode()).hexdigest()


def checkpoint_batch_key(checkpoint_id: str, task_id: str) -> str:
    identity = json.dumps((checkpoint_id, task_id), separators=(",", ":")).encode()
    return "writes-" + sha256(identity).hexdigest()


class WireModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", allow_inf_nan=False)


class CheckpointScope(WireModel):
    assignment_id: UUID
    operation_id: UUID
    readiness_evaluation_id: UUID
    run_grant_id: UUID


class CheckpointState(WireModel):
    v: StrictInt = Field(ge=1)
    id: CheckpointID
    ts: AwareDatetime
    channel_values: dict[str, Any]
    channel_versions: dict[str, Version]
    versions_seen: dict[str, dict[str, Version]]
    updated_channels: list[str] | None

    @field_validator("ts", mode="before")
    @classmethod
    def timestamp_is_text(cls, value: object) -> object:
        if type(value) is not str:
            raise ValueError("Checkpoint timestamp must use date-time text.")
        return value


class CheckpointValue(WireModel):
    channel: CheckpointID
    encoding: Literal["json"]
    value: Any


class PendingCheckpointWrite(CheckpointValue):
    task_id: CheckpointID
    index: StrictInt = Field(ge=0)


class CheckpointRecord(WireModel):
    state: CheckpointState
    metadata: dict[str, Any]
    parent_id: CheckpointID | None = Field(default=None, exclude_if=lambda value: value is None)
    pending_writes: tuple[PendingCheckpointWrite, ...] = ()


class CheckpointRead(CheckpointScope):
    checkpoint_id: CheckpointID | None = None

    @field_validator("checkpoint_id", mode="before")
    @classmethod
    def present_id_is_text(cls, value: object) -> object:
        if value is None:
            raise ValueError("Omit checkpointId to read the latest checkpoint.")
        return value


class CheckpointList(CheckpointScope):
    limit: StrictInt = Field(ge=1)
    cursor: CheckpointID | None = None
    before_checkpoint_id: CheckpointID | None = None


class CheckpointWrite(CheckpointScope):
    idempotency_key: CheckpointID
    checkpoint: CheckpointRecord
    new_versions: dict[str, Version]


class CheckpointWriteBatch(CheckpointScope):
    idempotency_key: CheckpointID
    checkpoint_id: CheckpointID
    task_id: CheckpointID
    task_path: StrictStr = Field(default="", max_length=128)
    writes: tuple[CheckpointValue, ...] = Field(min_length=1)


class CheckpointReadResult(WireModel):
    checkpoint: CheckpointRecord | None


class CheckpointListResult(WireModel):
    items: tuple[CheckpointRecord, ...]
    next_cursor: CheckpointID | None


class CheckpointReceipt(WireModel):
    checkpoint_id: CheckpointID
