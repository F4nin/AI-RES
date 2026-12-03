from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from typing import Any, TypedDict
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import ChannelVersions
from langgraph.graph import END, START, StateGraph

from ai_res.runtime.worker_checkpointer import WorkerCheckpoint, WorkerCheckpointSaver


class _ScopedStore:
    def __init__(self) -> None:
        self.saved: dict[str, WorkerCheckpoint] = {}

    async def get(self, checkpoint_id: str | None) -> WorkerCheckpoint | None:
        if checkpoint_id is None:
            checkpoint_id = next(reversed(self.saved), None)
        return None if checkpoint_id is None else self.saved.get(checkpoint_id)

    async def list(self, before_id: str | None, limit: int) -> AsyncIterator[WorkerCheckpoint]:
        ordered = list(reversed(self.saved))
        offset = 0 if before_id is None else ordered.index(before_id) + 1
        for checkpoint_id in ordered[offset : offset + limit]:
            yield self.saved[checkpoint_id]

    async def put(self, record: WorkerCheckpoint, new_versions: ChannelVersions) -> None:
        self.saved[record.state["id"]] = record

    async def put_writes(self, checkpoint_id: str, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str) -> None:
        if checkpoint_id in self.saved:
            record = self.saved[checkpoint_id]
            self.saved[checkpoint_id] = replace(record, pending_writes=(*record.pending_writes, *((task_id, k, v) for k, v in writes)))


class _State(TypedDict):
    count: int


def _increment(state: _State) -> _State:
    return {"count": state["count"] + 1}


async def test_langgraph_persists_and_restores_assigned_checkpoints():
    run = uuid4()
    store = _ScopedStore()
    saver = WorkerCheckpointSaver(run, store, page_limit=10, write_wait_seconds=5)
    config: RunnableConfig = {"configurable": {"thread_id": str(run)}}
    graph = StateGraph(_State)
    graph.add_node("increment", _increment)
    graph.add_edge(START, "increment")
    graph.add_edge("increment", END)
    assert await graph.compile(checkpointer=saver).ainvoke({"count": 1}, config) == {"count": 2}
    current = await saver.aget_tuple(config)
    assert current is not None and current.checkpoint["channel_values"]["count"] == 2
    await saver.aput_writes(current.config, [("value", "first")], "task-one")
    await saver.aput_writes(current.config, [("value", "second")], "task-two")
    restored = await saver.aget_tuple(current.config)
    assert restored is not None and restored.pending_writes is not None
    assert restored.pending_writes[-2:] == [("task-one", "value", "first"), ("task-two", "value", "second")]
    older = [row async for row in saver.alist(config, before=current.config, limit=1)]
    assert len(older) == 1 and older[0].checkpoint["id"] != current.checkpoint["id"]


async def test_checkpoint_thread_and_page_scope_fail_closed():
    run = uuid4()
    saver = WorkerCheckpointSaver(run, _ScopedStore(), page_limit=2, write_wait_seconds=5)
    with pytest.raises(ValueError, match="outside this WorkerRun"):
        await saver.aget_tuple({"configurable": {"thread_id": str(uuid4())}})
    with pytest.raises(ValueError, match="outside this WorkerRun"):
        await saver.aget_tuple({"configurable": {"thread_id": str(run), "checkpoint_ns": "unassigned"}})
    with pytest.raises(ValueError, match="outside the configured scope"):
        async for _ in saver.alist({"configurable": {"thread_id": str(run)}}, limit=3):
            pytest.fail("listing exceeded the configured cap")
