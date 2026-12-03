"""Compact arguments and receipt for the assigned Worker Activity."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class WorkerDispatch:
    operation_id: UUID
    worker_run_id: UUID
    assignment_id: UUID
    readiness_evaluation_id: UUID
    run_grant_id: UUID


@dataclass(frozen=True, slots=True)
class WorkerExecutionReceipt:
    worker_run_id: UUID
    worker_result_id: UUID


class WorkerRunExecutor(Protocol):
    async def execute(self, dispatch: WorkerDispatch) -> WorkerExecutionReceipt: ...
