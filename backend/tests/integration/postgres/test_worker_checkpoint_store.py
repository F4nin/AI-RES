from asyncio import gather, sleep
from dataclasses import replace
from pathlib import Path
from secrets import token_hex
from typing import TypedDict, cast
from uuid import uuid4

import pytest
from langgraph.checkpoint.base import Checkpoint, CheckpointMetadata
from langgraph.graph import END, START, StateGraph
from psycopg import sql
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from ai_res.application.worker_checkpoint_store import StoredCheckpoint, WorkerCheckpointStore
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.runtime.worker_checkpointer import WorkerCheckpoint, WorkerCheckpointSaver

from .conftest import Pg

pytestmark = pytest.mark.postgres


async def test_checkpoint_store_reopens_exact_thread_with_immutable_pending_writes(migrated: Pg):
    password = token_hex(24)
    provision = Path(__file__).resolve().parents[4] / "infra/config/postgres/worker_checkpoints.sql"
    role = f"checkpoint_test_{uuid4().hex}"
    with migrated.connect() as connection:
        identifier = sql.Identifier(role)
        connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(identifier, sql.Literal(password)))
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE ai_res_db TO {}").format(identifier))
        connection.execute(sql.SQL("GRANT ai_res_checkpointer_group TO {}").format(identifier))
        connection.execute("CREATE SCHEMA IF NOT EXISTS langgraph AUTHORIZATION ai_res_owner")
        connection.execute("""
            SET ROLE ai_res_owner;
            CREATE FUNCTION langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text)
            RETURNS boolean LANGUAGE sql SECURITY DEFINER AS 'SELECT true';
            GRANT EXECUTE ON FUNCTION langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text)
            TO ai_res_checkpointer_group;
            RESET ROLE;
        """)
        for _ in range(2):
            connection.execute(provision.read_text())
        assert connection.execute("""
            SELECT to_regprocedure('langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text)') IS NULL
        """).fetchone() == (True,)

    url = URL.create("postgresql+psycopg", username=role, password=password, host=migrated.host, port=int(migrated.port), database="ai_res_db")
    engine = create_async_engine(url, hide_parameters=True)
    try:
        factory = create_session_factory(engine)
        run, other_run = uuid4(), uuid4()
        store, foreign = (WorkerCheckpointStore(factory, run_id, max_bytes=4096, max_page_size=2) for run_id in (run, other_run))
        root = StoredCheckpoint({"id": "0001", "channel_values": {}}, {"source": "input"}, None)
        child = StoredCheckpoint({"id": "0002", "channel_values": {"result_id": str(uuid4())}}, {"source": "loop", "step": 1}, "0001")
        await gather(*(store.put(root, {}, idempotency_key="root") for _ in range(2)))
        with pytest.raises(ProblemError) as missing_parent:
            await foreign.put(child, {"result_id": 1}, idempotency_key="child")
        assert missing_parent.value.code is ErrorCode.RESOURCE_NOT_FOUND
        await store.put(child, {"result_id": 1}, idempotency_key="child")
        with pytest.raises(ProblemError) as reused_key:
            await store.put(child, {"result_id": 1}, idempotency_key="root")
        assert reused_key.value.code is ErrorCode.IDEMPOTENCY_KEY_REUSED
        with pytest.raises(ProblemError) as different_record:
            await store.put(replace(child, metadata={"source": "loop", "step": 2}), {"result_id": 1}, idempotency_key="retry-child")
        assert different_record.value.code is ErrorCode.VERSION_CONFLICT

        writes = [("value", 1), ("value", 2)]
        await gather(*(store.put_writes("0002", writes, "task-a", "node", idempotency_key="batch-a") for _ in range(2)))
        with pytest.raises(ProblemError) as different_writes:
            await store.put_writes("0002", writes[::-1], "task-a", "node", idempotency_key="other")
        assert different_writes.value.code is ErrorCode.VERSION_CONFLICT
        with pytest.raises(ProblemError) as too_large:
            await store.put_writes("0002", [("value", "x" * 5000)], "task-b", "node", idempotency_key="batch-b")
        assert too_large.value.code is ErrorCode.VALIDATION_ERROR
        await store.put_writes("0001", [("value", "x" * 2500)], "task-a", "node", idempotency_key="root-batch-a")
        with pytest.raises(ProblemError) as combined_limit:
            await store.put_writes("0001", [("value", "y" * 2500)], "task-b", "node", idempotency_key="root-batch-b")
        assert combined_limit.value.code is ErrorCode.VALIDATION_ERROR

        reopened = WorkerCheckpointStore(factory, run, max_bytes=4096, max_page_size=2)
        assert await reopened.get(None) == replace(child, pending_writes=(("task-a", "value", 1), ("task-a", "value", 2)))
        assert await reopened.list("0002", 1) == (replace(root, pending_writes=(("task-a", "value", "x" * 2500),)),)
        assert await foreign.get("0002") is None
        with pytest.raises(ProblemError):
            await reopened.list(None, 3)

        async def deny_before_commit(session):
            assert await session.scalar(text("SELECT count(*) FROM langgraph.worker_checkpoints WHERE checkpoint_id='0003'")) == 1
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Fixture credential expired.")

        uncommitted = WorkerCheckpointStore(factory, run, max_bytes=4096, max_page_size=2, before_commit=deny_before_commit)
        successor = StoredCheckpoint({"id": "0003", "channel_values": {}}, {"source": "loop"}, "0002")
        with pytest.raises(ProblemError) as rejected:
            await uncommitted.put(successor, {}, idempotency_key="successor")
        assert rejected.value.code is ErrorCode.AUTHENTICATION_REQUIRED and await reopened.get("0003") is None
        await reopened.put(successor, {}, idempotency_key="successor")
        assert await reopened.get("0003") == successor

        async with UnitOfWork(factory) as uow:
            assert await uow.session.scalar(text("SELECT count(*) FROM langgraph.worker_checkpoints")) == 0
        for query in ("SELECT count(*) FROM agents.worker_runs", "DELETE FROM langgraph.worker_checkpoints"):
            with pytest.raises(DBAPIError):
                async with UnitOfWork(factory) as uow:
                    await uow.session.execute(text(query))

        graph_run = uuid4()
        graph_store = WorkerCheckpointStore(factory, graph_run, max_bytes=8192, max_page_size=8)

        class Port:
            async def put(self, record, versions):
                await sleep(0.05)
                await graph_store.put(StoredCheckpoint(record.state, record.metadata, record.parent_id), versions, idempotency_key=record.state["id"])

            async def put_writes(self, checkpoint_id, entries, task_id, task_path):
                await graph_store.put_writes(checkpoint_id, entries, task_id, task_path, idempotency_key=f"{checkpoint_id}:{task_id}")

            async def get(self, checkpoint_id):
                row = await graph_store.get(checkpoint_id)
                if row is None:
                    return None
                return WorkerCheckpoint(cast("Checkpoint", row.state), cast("CheckpointMetadata", row.metadata), row.parent_id, row.pending_writes)

            async def list(self, before_id, limit):
                for row in await graph_store.list(before_id, limit):
                    yield WorkerCheckpoint(cast("Checkpoint", row.state), cast("CheckpointMetadata", row.metadata), row.parent_id, row.pending_writes)

        class GraphState(TypedDict):
            count: int

        graph = StateGraph(GraphState)
        graph.add_node("increment", lambda state: {"count": state["count"] + 1})
        graph.add_edge(START, "increment")
        graph.add_edge("increment", END)
        config = {"configurable": {"thread_id": str(graph_run)}}
        saver = WorkerCheckpointSaver(graph_run, Port(), page_limit=8, write_wait_seconds=5)
        assert await graph.compile(checkpointer=saver).ainvoke({"count": 1}, config) == {"count": 2}
        restored_graph = await saver.aget_tuple(config)
        assert restored_graph is not None and restored_graph.checkpoint["channel_values"]["count"] == 2
    finally:
        await engine.dispose()
        with migrated.connect() as connection:
            connection.execute(sql.SQL("REVOKE CONNECT ON DATABASE ai_res_db FROM {}").format(identifier))
            connection.execute(sql.SQL("DROP ROLE {}").format(identifier))
