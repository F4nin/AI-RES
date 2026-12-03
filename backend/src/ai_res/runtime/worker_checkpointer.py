"""Async LangGraph checkpointer bound to one assigned WorkerRun thread."""

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Any, Protocol
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver, ChannelVersions, Checkpoint, CheckpointMetadata, CheckpointTuple

_ERROR_CHANNEL = "__error__"  # LangGraph's pending exception channel. Temporal records the sanitized Activity failure.


@dataclass(frozen=True, slots=True)
class WorkerCheckpoint:
    state: Checkpoint
    metadata: CheckpointMetadata
    parent_id: str | None
    pending_writes: tuple[tuple[str, str, Any], ...] = ()


class WorkerCheckpointPort(Protocol):
    """A private Platform client already bound to the assigned run and its grant."""

    async def get(self, checkpoint_id: str | None) -> WorkerCheckpoint | None: ...

    def list(self, before_id: str | None, limit: int) -> AsyncIterator[WorkerCheckpoint]: ...

    async def put(self, record: WorkerCheckpoint, new_versions: ChannelVersions) -> None: ...

    async def put_writes(self, checkpoint_id: str, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str) -> None: ...


class WorkerCheckpointSaver(BaseCheckpointSaver[int]):
    def __init__(self, worker_run_id: UUID, port: WorkerCheckpointPort, *, page_limit: int, write_wait_seconds: float) -> None:
        super().__init__()
        if type(page_limit) is not int or page_limit <= 0:
            raise ValueError("a positive checkpoint page limit is required")
        if not isfinite(write_wait_seconds) or write_wait_seconds <= 0:
            raise ValueError("a finite checkpoint write wait is required")
        self._thread = str(worker_run_id)
        self._port = port
        self._page_limit = page_limit
        self._write_wait_seconds = write_wait_seconds
        self._durable: dict[str, asyncio.Future[bool]] = {}

    def _commit_status(self, checkpoint_id: str) -> asyncio.Future[bool]:
        if checkpoint_id not in self._durable:
            self._durable[checkpoint_id] = asyncio.get_running_loop().create_future()
        return self._durable[checkpoint_id]

    def _read_config(self, config: RunnableConfig | None) -> str | None:
        scope = config.get("configurable", {}) if config is not None else {}
        if scope.get("thread_id") != self._thread or scope.get("checkpoint_ns", "") != "":
            raise ValueError("the checkpoint thread is outside this WorkerRun")
        checkpoint_id = scope.get("checkpoint_id")
        if checkpoint_id is not None and (type(checkpoint_id) is not str or not 1 <= len(checkpoint_id) <= 128):
            raise ValueError("invalid checkpoint identity")
        return checkpoint_id

    def _config(self, checkpoint_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": self._thread, "checkpoint_ns": "", "checkpoint_id": checkpoint_id}}

    def _view(self, row: WorkerCheckpoint) -> CheckpointTuple:
        return CheckpointTuple(
            self._config(row.state["id"]), row.state, row.metadata,
            None if row.parent_id is None else self._config(row.parent_id), list(row.pending_writes),
        )

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        checkpoint_id = self._read_config(config)
        row = await self._port.get(checkpoint_id)
        if row is not None and checkpoint_id is not None and row.state["id"] != checkpoint_id:
            raise ValueError("checkpoint response has a different identity")
        return None if row is None else self._view(row)

    async def alist(
        self, config: RunnableConfig | None, *, filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None, limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        checkpoint_id = self._read_config(config)
        before_id = self._read_config(before) if before is not None else None
        if filter or checkpoint_id is not None:
            raise ValueError("checkpoint listing requires an unfiltered WorkerRun thread")
        size = self._page_limit if limit is None else limit
        if type(size) is not int or not 1 <= size <= self._page_limit:
            raise ValueError("checkpoint list limit is outside the configured scope")
        count = 0
        async for row in self._port.list(before_id, size):
            count += 1
            if count > size:
                raise ValueError("checkpoint response exceeds the requested limit")
            yield self._view(row)

    async def aput(
        self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions,
    ) -> RunnableConfig:
        parent_id = self._read_config(config)
        checkpoint_config = self._config(checkpoint["id"])
        if self._read_config(checkpoint_config) is None:
            raise ValueError("checkpoint identity is required")
        json.dumps((checkpoint, metadata, new_versions), allow_nan=False)
        committed = self._commit_status(checkpoint["id"])
        succeeded = False
        try:
            await self._port.put(WorkerCheckpoint(checkpoint, metadata, parent_id), new_versions)
            succeeded = True
        finally:
            if not committed.done():
                committed.set_result(succeeded)
        return checkpoint_config

    async def aput_writes(
        self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "",
    ) -> None:
        checkpoint_id = self._read_config(config)
        if checkpoint_id is None:
            raise ValueError("checkpoint identity is required")
        if not 1 <= len(task_id) <= 128 or len(task_path) > 128:
            raise ValueError("invalid graph task identity")
        ordered_writes = tuple((channel, value) for channel, value in writes if channel != _ERROR_CHANNEL)
        if not ordered_writes:
            return
        json.dumps(ordered_writes, allow_nan=False)
        # LangGraph schedules aput and aput_writes independently. The broker
        # admits a batch only after its checkpoint has committed.
        committed = self._commit_status(checkpoint_id)
        async with asyncio.timeout(self._write_wait_seconds):
            if not committed.done():
                existing = await self._port.get(checkpoint_id)
                if existing is not None and existing.state["id"] == checkpoint_id and not committed.done():
                    committed.set_result(True)
            if not await asyncio.shield(committed):
                raise RuntimeError("Checkpoint did not commit before its pending writes")
        await self._port.put_writes(checkpoint_id, ordered_writes, task_id, task_path)
