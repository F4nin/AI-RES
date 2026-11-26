"""Audit and execute an exact authorized checkpoint command under the two Backend roles."""

import json
from collections import Counter
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_checkpoint_store import StoredCheckpoint, WorkerCheckpointStore
from ai_res.application.worker_input_authority import AuthorizedWorkerResume, WorkerInputAuthority
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import WorkerPlatformAction
from ai_res.modules.iam.service_tokens import _unique
from ai_res.platform.checkpoint_contract import (
    CheckpointList,
    CheckpointListResult,
    CheckpointRead,
    CheckpointReadResult,
    CheckpointReceipt,
    CheckpointRecord,
    CheckpointState,
    CheckpointWrite,
    CheckpointWriteBatch,
    checkpoint_batch_key,
    checkpoint_write_key,
)
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError

CheckpointCommand = CheckpointRead | CheckpointList | CheckpointWrite | CheckpointWriteBatch
CheckpointResponse = CheckpointReadResult | CheckpointListResult | CheckpointReceipt
CHECKPOINT_COMMANDS: dict[WorkerPlatformAction, type[CheckpointCommand]] = {
    WorkerPlatformAction.CHECKPOINT_READ: CheckpointRead,
    WorkerPlatformAction.CHECKPOINT_LIST: CheckpointList,
    WorkerPlatformAction.CHECKPOINT_WRITE: CheckpointWrite,
    WorkerPlatformAction.CHECKPOINT_PENDING_WRITES: CheckpointWriteBatch,
}
_LOCAL_BRANCH = "branch:to:produce_result"
_CHANNELS = {"__start__", _LOCAL_BRANCH, "result_id"}
_GRAPH_NODES = {"__input__", "__start__", "produce_result"}
_TASK_PATHS = {"", "~__pregel_pull, __start__", "~__pregel_pull, produce_result"}


def _invalid_state() -> ProblemError:
    return ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint is outside the supported Worker graph state.")


def _uuid_text(value: object) -> bool:
    try:
        return type(value) is str and str(UUID(value)) == value
    except ValueError:
        return False


def _versions(versions: dict[str, Any]) -> bool:
    return versions.keys() <= _CHANNELS and all(type(value) is int and 0 <= value <= 2**63 - 1 for value in versions.values())


def _safe_value(channel: str, value: Any, result: UUID | None) -> bool:
    if channel == "result_id":
        return result is not None and type(value) is str and value == str(result)
    if channel == "__start__":
        return type(value) is dict and not value
    return channel in {_LOCAL_BRANCH, "__no_writes__"} and value is None


def _require_graph_state(record: CheckpointRecord, result: UUID | None) -> None:
    state, metadata = record.state, record.metadata
    if (state.v != 4 or not _uuid_text(state.id) or record.parent_id is not None and not _uuid_text(record.parent_id)
            or not _versions(state.channel_versions) or not state.versions_seen.keys() <= _GRAPH_NODES
            or not all(_versions(versions) for versions in state.versions_seen.values())
            or not set(state.updated_channels or ()) <= _CHANNELS
            or not all(_safe_value(channel, value, result) for channel, value in state.channel_values.items())
            or not metadata.keys() <= {"source", "step", "parents", "run_id"}
            or metadata.get("source") not in ("input", "loop") or type(metadata.get("step")) is not int
            or metadata.get("parents", {}) != {} or "run_id" in metadata and not _uuid_text(metadata["run_id"])
            or not all(_uuid_text(write.task_id) and _safe_value(write.channel, write.value, result) for write in record.pending_writes)):
        raise _invalid_state()


def _record(row: StoredCheckpoint, result_id: UUID | None) -> CheckpointRecord:
    indices: Counter[str] = Counter()
    writes: list[dict[str, Any]] = []
    for task_id, channel, value in row.pending_writes:
        writes.append({"taskId": task_id, "index": indices[task_id], "channel": channel, "encoding": "json", "value": value})
        indices[task_id] += 1
    result: dict[str, Any] = {"state": CheckpointState.model_validate(row.state, by_name=True), "metadata": row.metadata, "pendingWrites": writes}
    if row.parent_id is not None:
        result["parentId"] = row.parent_id
    record = CheckpointRecord.model_validate(result)
    _require_graph_state(record, result_id)
    return record


class WorkerCheckpointBroker:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], storage: async_sessionmaker[AsyncSession],
        authority: WorkerInputAuthority, *, max_bytes: int, max_page_size: int,
    ) -> None:
        self._factory, self._storage, self.authority = factory, storage, authority
        self._max_bytes, self._max_page = max_bytes, max_page_size

    async def execute(self, authorized: AuthorizedWorkerResume, action: WorkerPlatformAction, raw_body: bytes) -> CheckpointResponse:
        model = CHECKPOINT_COMMANDS.get(action)
        if model is None:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Unsupported checkpoint action.")
        try:
            command = model.model_validate(json.loads(raw_body, object_pairs_hook=_unique))
        except (ValueError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid Worker checkpoint request.") from None
        dispatch = authorized.dispatch
        if (
            command.operation_id, command.assignment_id, command.readiness_evaluation_id, command.run_grant_id,
        ) != (dispatch.operation_id, dispatch.assignment_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id):
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker checkpoint assignment not found.")
        try:
            async with UnitOfWork(self._factory) as uow:
                async def audit_current(session: AsyncSession) -> None:
                    await self.authority.lock_resume(uow.session, authorized, action=action, body=raw_body)
                    key = command.idempotency_key if isinstance(command, (CheckpointWrite, CheckpointWriteBatch)) else None
                    await self._audit_access(session, authorized, action, key)

                locked = await self.authority.lock_resume(uow.session, authorized, action=action, body=raw_body)

                def validate_read(record: StoredCheckpoint) -> None:
                    _record(record, locked.existing_result_id)

                storage = WorkerCheckpointStore(
                    self._storage, dispatch.worker_run_id, max_bytes=self._max_bytes, max_page_size=self._max_page + 1, before_commit=audit_current,
                    validate_read=validate_read,
                )
                return await self._apply(storage, command, locked.existing_result_id)
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker checkpoint storage is unavailable.") from None

    @staticmethod
    async def _audit_access(session: AsyncSession, authorized: AuthorizedWorkerResume, action: WorkerPlatformAction, command_key: str | None) -> None:
        dispatch = authorized.dispatch
        saved = await session.scalar(text("""
            SELECT langgraph.audit_worker_checkpoint(:event,:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:action,:policy,:key)
        """), {"event": new_id(), "assignment": dispatch.assignment_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
               "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id, "digest": authorized.proof.token_digest,
               "expires": authorized.credential_expires_at, "action": action.value, "policy": authorized.policy_version, "key": command_key})
        if saved is not True:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker checkpoint assignment not found.")

    async def _apply(self, storage: WorkerCheckpointStore, command: CheckpointCommand, result: UUID | None) -> CheckpointResponse:
        if isinstance(command, CheckpointRead):
            row = await storage.get(command.checkpoint_id)
            return CheckpointReadResult.model_validate({"checkpoint": _record(row, result) if row is not None else None})
        if isinstance(command, CheckpointList):
            if command.limit > self._max_page:
                raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint page exceeds the configured limit.")
            bounds = [bound for bound in (command.before_checkpoint_id, command.cursor) if bound is not None]
            rows = await storage.list(min(bounds) if bounds else None, command.limit + 1)
            visible = rows[:command.limit]
            return CheckpointListResult.model_validate({
                "items": [_record(row, result) for row in visible], "nextCursor": visible[-1].state["id"] if len(rows) > command.limit else None,
            })
        if isinstance(command, CheckpointWrite):
            record = command.checkpoint
            _require_graph_state(record, result)
            if command.idempotency_key != checkpoint_write_key(record.state.id) or not _versions(command.new_versions):
                raise _invalid_state()
            if record.pending_writes:
                raise ProblemError(ErrorCode.VALIDATION_ERROR, "Checkpoint pending writes use their own command.")
            await storage.put(StoredCheckpoint(record.state.model_dump(mode="json"), record.metadata, record.parent_id), command.new_versions,
                              idempotency_key=command.idempotency_key)
            return CheckpointReceipt.model_validate({"checkpointId": record.state.id})
        if (not _uuid_text(command.checkpoint_id) or not _uuid_text(command.task_id) or command.task_path not in _TASK_PATHS
                or command.idempotency_key != checkpoint_batch_key(command.checkpoint_id, command.task_id)
                or not all(_safe_value(write.channel, write.value, result) for write in command.writes)):
            raise _invalid_state()
        await storage.put_writes(command.checkpoint_id, [(write.channel, write.value) for write in command.writes], command.task_id, command.task_path,
                                 idempotency_key=command.idempotency_key)
        return CheckpointReceipt.model_validate({"checkpointId": command.checkpoint_id})
