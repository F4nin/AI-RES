"""Checkpoint broker persistence under the separate ai_res_checkpointer identity."""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import assert_no_sensitive_keys


@dataclass(frozen=True, slots=True, repr=False)
class StoredCheckpoint:
    state: Mapping[str, Any]
    metadata: Mapping[str, Any]
    parent_id: str | None
    pending_writes: tuple[tuple[str, str, Any], ...] = ()


_READ = text("""
    WITH page AS (
        SELECT c.checkpoint_id,c.parent_id,c.state,c.metadata FROM langgraph.worker_checkpoints c
        WHERE c.worker_run_id=:run AND (CAST(:checkpoint AS text) IS NULL OR c.checkpoint_id=:checkpoint)
          AND (CAST(:before AS text) IS NULL OR c.checkpoint_id<:before)
        ORDER BY c.checkpoint_id DESC LIMIT :limit
    )
    SELECT p.parent_id,p.state,p.metadata, COALESCE((
        SELECT jsonb_agg(jsonb_build_array(w.task_id,item.entry->>0,item.entry->1) ORDER BY w.task_id,item.position)
        FROM langgraph.worker_checkpoint_writes w, jsonb_array_elements(w.writes) WITH ORDINALITY item(entry,position)
        WHERE w.worker_run_id=:run AND w.checkpoint_id=p.checkpoint_id
    ),'[]'::jsonb) AS writes FROM page p ORDER BY p.checkpoint_id DESC
""")


class WorkerCheckpointStore:
    """One authorized WorkerRun thread. The broker authenticates before binding this store."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], worker_run_id: UUID, *, max_bytes: int, max_page_size: int,
        before_commit: Callable[[AsyncSession], Awaitable[None]] | None = None, validate_read: Callable[[StoredCheckpoint], None] | None = None,
    ) -> None:
        if type(max_bytes) is not int or type(max_page_size) is not int or min(max_bytes, max_page_size) < 1:
            raise ValueError("Checkpoint storage limits must be positive integers.")
        self._factory, self._run = factory, worker_run_id
        self._max_bytes, self._max_page = max_bytes, max_page_size
        self._before_commit = before_commit
        self._validate_read = validate_read

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        async with UnitOfWork(self._factory) as uow:
            await uow.session.execute(text("SELECT set_config('app.checkpoint_worker_run_id', :run, true)"), {"run": str(self._run)})
            yield uow.session
            if self._before_commit is not None:
                await self._before_commit(uow.session)

    async def _record_key(self, session: AsyncSession, key: str, payload: Any) -> bool:
        """True marks a new command. The marker rolls back with any failed write."""
        self._key(key)
        params = {"run": self._run, "key": key, "digest": sha256(canonical_json(payload).encode()).digest()}
        inserted = await session.scalar(text("""
            INSERT INTO langgraph.worker_checkpoint_commands(worker_run_id,idempotency_key,request_hash)
            VALUES (:run,:key,:digest) ON CONFLICT (worker_run_id,idempotency_key) DO NOTHING RETURNING 1
        """), params)
        if inserted is not None:
            return True
        same = await session.scalar(text("""
            SELECT request_hash=:digest FROM langgraph.worker_checkpoint_commands WHERE worker_run_id=:run AND idempotency_key=:key
        """), params)
        if same is not True:
            raise ProblemError(ErrorCode.IDEMPOTENCY_KEY_REUSED, "Checkpoint command key was reused with different content.")
        return False

    @staticmethod
    def _key(value: object) -> str:
        if type(value) is not str or not 1 <= len(value) <= 128 or "\0" in value:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid checkpoint identifier.")
        return value

    def _encode(self, value: Any, *, check_keys: bool = True) -> str:
        try:
            if check_keys:
                assert_no_sensitive_keys(value)
            raw = canonical_json(value)
        except (ValueError, TypeError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid checkpoint content.") from None
        if len(raw.encode("utf-8")) > self._max_bytes:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint exceeds the configured size.")
        return raw

    def _validate_checkpoint(self, parent: str | None, state: Mapping[str, Any], metadata: Mapping[str, Any], writes: Any) -> None:
        # LangGraph's `source` is an enum describing a graph step, not source content.
        if "source" in metadata and metadata["source"] not in ("input", "loop", "update", "fork"):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid checkpoint metadata source.")
        try:
            assert_no_sensitive_keys((state, {key: value for key, value in metadata.items() if key != "source"}, writes))
        except (ValueError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid checkpoint content.") from None
        self._encode((parent, state, metadata, writes), check_keys=False)

    async def get(self, checkpoint_id: str | None) -> StoredCheckpoint | None:
        if checkpoint_id is not None:
            self._key(checkpoint_id)
        rows = await self._read(checkpoint_id, None, 1)
        return rows[0] if rows else None

    async def list(self, before_id: str | None, limit: int) -> tuple[StoredCheckpoint, ...]:
        if before_id is not None:
            self._key(before_id)
        if type(limit) is not int or not 1 <= limit <= self._max_page:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint page exceeds the configured limit.")
        return await self._read(None, before_id, limit)

    async def _read(self, checkpoint_id: str | None, before_id: str | None, limit: int) -> tuple[StoredCheckpoint, ...]:
        async with self._transaction() as session:
            rows = (await session.execute(_READ, {
                "run": self._run, "checkpoint": checkpoint_id, "before": before_id, "limit": limit,
            })).all()
            result: list[StoredCheckpoint] = []
            for row in rows:
                self._validate_checkpoint(row.parent_id, row.state, row.metadata, row.writes)
                record = StoredCheckpoint(row.state, row.metadata, row.parent_id, tuple((w[0], w[1], w[2]) for w in row.writes))
                if self._validate_read is not None:
                    self._validate_read(record)
                result.append(record)
            return tuple(result)

    async def put(self, record: StoredCheckpoint, new_versions: Mapping[str, str | int | float], *, idempotency_key: str) -> None:
        checkpoint_id = self._key(record.state.get("id"))
        if record.parent_id is not None:
            self._key(record.parent_id)
            if record.parent_id >= checkpoint_id:
                raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint parent must precede its child.")
        if record.pending_writes:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint pending writes use their own command.")
        self._validate_checkpoint(record.parent_id, record.state, record.metadata, [])
        self._encode(new_versions)
        params = {"run": self._run, "id": checkpoint_id, "parent": record.parent_id, "state": canonical_json(record.state),
                  "metadata": canonical_json(record.metadata), "versions": canonical_json(new_versions)}
        async with self._transaction() as session:
            if not await self._record_key(session, idempotency_key, ("put", record.parent_id, record.state, record.metadata, new_versions)):
                return
            result = await session.scalar(text("""
                INSERT INTO langgraph.worker_checkpoints(worker_run_id,checkpoint_id,parent_id,state,metadata,new_versions)
                SELECT :run,:id,:parent,CAST(:state AS jsonb),CAST(:metadata AS jsonb),CAST(:versions AS jsonb)
                WHERE CAST(:parent AS text) IS NULL OR EXISTS (
                    SELECT 1 FROM langgraph.worker_checkpoints WHERE worker_run_id=:run AND checkpoint_id=:parent
                )
                ON CONFLICT (worker_run_id,checkpoint_id) DO NOTHING RETURNING 1
            """), params)
            if result is not None:
                return
            same = await session.scalar(text("""
                SELECT parent_id IS NOT DISTINCT FROM CAST(:parent AS text) AND state=CAST(:state AS jsonb)
                    AND metadata=CAST(:metadata AS jsonb) AND new_versions=CAST(:versions AS jsonb)
                FROM langgraph.worker_checkpoints WHERE worker_run_id=:run AND checkpoint_id=:id
            """), params)
            if same is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Checkpoint parent not found.")
            if not same:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Checkpoint content differs from the recorded version.")

    async def put_writes(self, checkpoint_id: str, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str, *, idempotency_key: str) -> None:
        self._key(checkpoint_id)
        self._key(task_id)
        if type(task_path) is not str or "\0" in task_path or len(task_path) > 128 or not writes:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid checkpoint write batch.")
        for channel, _ in writes:
            self._key(channel)
            if channel == "__error__":
                raise ProblemError(ErrorCode.VALIDATION_ERROR, "Graph errors use the Activity failure channel.")
        params = {"run": self._run, "id": checkpoint_id, "task": task_id, "path": task_path, "writes": self._encode(writes)}
        async with self._transaction() as session:
            if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Checkpoint writes require read committed isolation.")
            if not await self._record_key(session, idempotency_key, ("writes", checkpoint_id, task_id, task_path, writes)):
                return
            await session.execute(text("""
                SELECT pg_advisory_xact_lock(hashtextextended('ai_res.worker_checkpoint:' || CAST(:run AS text) || ':' || :id, 0))
            """), params)
            result = await session.scalar(text("""
                INSERT INTO langgraph.worker_checkpoint_writes(worker_run_id,checkpoint_id,task_id,task_path,writes)
                SELECT :run,:id,:task,:path,CAST(:writes AS jsonb)
                WHERE EXISTS (SELECT 1 FROM langgraph.worker_checkpoints WHERE worker_run_id=:run AND checkpoint_id=:id)
                ON CONFLICT (worker_run_id,checkpoint_id,task_id) DO NOTHING RETURNING 1
            """), params)
            if result is not None:
                row = (await session.execute(_READ, {"run": self._run, "checkpoint": checkpoint_id, "before": None, "limit": 1})).one()
                self._validate_checkpoint(row.parent_id, row.state, row.metadata, row.writes)
                return
            same = await session.scalar(text("""
                SELECT task_path=:path AND writes=CAST(:writes AS jsonb)
                FROM langgraph.worker_checkpoint_writes WHERE worker_run_id=:run AND checkpoint_id=:id AND task_id=:task
            """), params)
            if same is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Checkpoint not found.")
            if not same:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Checkpoint writes differ from the recorded batch.")
