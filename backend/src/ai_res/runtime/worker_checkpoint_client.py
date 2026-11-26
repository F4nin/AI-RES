"""Worker checkpoint port over the signed, private DOC-088 HTTPS interface."""

from collections.abc import AsyncIterator, Sequence
from typing import Any, cast

from langgraph.checkpoint.base import ChannelVersions, Checkpoint, CheckpointMetadata

from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.platform.checkpoint_contract import (
    CheckpointListResult,
    CheckpointReadResult,
    CheckpointReceipt,
    CheckpointRecord,
    CheckpointState,
    checkpoint_batch_key,
    checkpoint_write_key,
)
from ai_res.platform.worker_runtime_contract import WorkerPlatformAction
from ai_res.runtime.worker_checkpointer import WorkerCheckpoint
from ai_res.runtime.worker_platform_client import WorkerPlatformTransport


class HttpWorkerCheckpointPort:
    def __init__(self, transport: WorkerPlatformTransport) -> None:
        self._transport = transport

    @staticmethod
    def _worker_record(row: CheckpointRecord) -> WorkerCheckpoint:
        state = cast("Checkpoint", row.state.model_dump(mode="json"))
        metadata = cast("CheckpointMetadata", row.metadata)
        return WorkerCheckpoint(state, metadata, row.parent_id, tuple((write.task_id, write.channel, write.value) for write in row.pending_writes))

    async def get(self, checkpoint_id: str | None) -> WorkerCheckpoint | None:
        query = {} if checkpoint_id is None else {"checkpointId": checkpoint_id}
        result = await self._transport.call(WorkerPlatformAction.CHECKPOINT_READ, query, CheckpointReadResult)
        return self._worker_record(result.checkpoint) if result.checkpoint is not None else None

    async def list(self, before_id: str | None, limit: int) -> AsyncIterator[WorkerCheckpoint]:
        fields: dict[str, Any] = {"limit": limit}
        if before_id is not None:
            fields["beforeCheckpointId"] = before_id
        result = await self._transport.call(WorkerPlatformAction.CHECKPOINT_LIST, fields, CheckpointListResult)
        if len(result.items) > limit:
            raise PlatformPermanentError("Checkpoint page exceeds the requested limit")
        for row in result.items:
            yield self._worker_record(row)

    async def put(self, record: WorkerCheckpoint, new_versions: ChannelVersions) -> None:
        wire_state = dict(record.state)
        if wire_state.pop("pending_sends", []):
            raise PlatformPermanentError("Checkpoint contains unsupported pending sends")
        state = CheckpointState.model_validate(wire_state, by_name=True)
        data = CheckpointRecord.model_validate({"state": state, "metadata": record.metadata, "parentId": record.parent_id})
        result = await self._transport.call(WorkerPlatformAction.CHECKPOINT_WRITE, {
            "checkpoint": data.model_dump(mode="json", by_alias=True), "newVersions": new_versions,
            "idempotencyKey": checkpoint_write_key(state.id),
        }, CheckpointReceipt)
        if result.checkpoint_id != state.id:
            raise PlatformPermanentError("Checkpoint receipt has a different identity")

    async def put_writes(self, checkpoint_id: str, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str) -> None:
        result = await self._transport.call(WorkerPlatformAction.CHECKPOINT_PENDING_WRITES, {
            "checkpointId": checkpoint_id, "taskId": task_id, "taskPath": task_path,
            "writes": [{"channel": channel, "encoding": "json", "value": value} for channel, value in writes],
            "idempotencyKey": checkpoint_batch_key(checkpoint_id, task_id),
        }, CheckpointReceipt)
        if result.checkpoint_id != checkpoint_id:
            raise PlatformPermanentError("Checkpoint receipt has a different identity")
