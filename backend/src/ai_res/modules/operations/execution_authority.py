"""Trusted assignment issuance and exact binding for private operation callbacks."""
import hashlib
from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.db.cas import affected, canonical_json
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.orchestration.contracts import (
    ASSIGNED_WORKFLOW_TYPES,
    CONTRACT_VERSION,
    MANAGER_TASK_QUEUE,
    AssignedWorkflowInput,
    ContractError,
    OperationRef,
    assert_compact,
    supports_assigned_workflow_major,
    workflow_id_for,
)
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError


def assigned_input_digest(request: AssignedWorkflowInput) -> bytes:
    """Stable logical payload hash shared by dispatch and the trusted authorizer."""
    assert_compact(request)
    return hashlib.sha256(canonical_json(asdict(request)).encode("utf-8")).digest()


@dataclass(frozen=True, slots=True)
class PlatformExecution:
    operation: OperationRef
    correlation_id: UUID


class OperationAssignments:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register(
        self, operation_id: UUID, *, namespace: str, actions: frozenset[PlatformAction], assignment_id: UUID | None = None,
        contract_version: int = CONTRACT_VERSION,
    ) -> AssignedWorkflowInput:
        """Issue an exact assignment for an admitted persisted Operation inside its tenant UoW."""
        operation = (await self._session.execute(text("""
            SELECT organization_id,project_id,operation_type,correlation_id
            FROM operations.operations WHERE id=:operation AND status='ACCEPTED' FOR SHARE
        """), {"operation": operation_id})).one_or_none()
        workflow_type = None if operation is None else ASSIGNED_WORKFLOW_TYPES.get(operation.operation_type)
        if operation is None or workflow_type is None:
            raise ProblemError(ErrorCode.OPERATION_NOT_READY, "Operation cannot be assigned to a workflow.")
        if not supports_assigned_workflow_major(workflow_type, contract_version):
            raise ContractError("unsupported assigned workflow type and major")
        assignment = assignment_id or new_id()
        request = AssignedWorkflowInput(
            contract_version, OperationRef(str(operation_id), str(operation.organization_id), str(operation.project_id)), str(assignment),
        )
        await self._session.execute(text("""
            INSERT INTO platform.operation_execution_assignments (
                id, organization_id, project_id, operation_id, workflow_id, workflow_type, namespace, task_queue,
                workflow_contract_version, input_digest, correlation_id, allowed_actions
            ) VALUES (:id,:org,:project,:operation,:workflow,:workflow_type,:namespace,:queue,:version,:digest,:correlation,:actions)
        """), {"id": assignment, "org": operation.organization_id, "project": operation.project_id, "operation": operation_id,
               "workflow": workflow_id_for(operation_id), "workflow_type": workflow_type, "namespace": namespace,
               "queue": MANAGER_TASK_QUEUE, "version": request.contract_version, "digest": assigned_input_digest(request),
               "correlation": operation.correlation_id, "actions": sorted(action.value for action in actions)})
        return request

    async def start_input(
        self, locator: AssignedWorkflowInput, *, namespace: str, operation_type: str,
    ) -> AssignedWorkflowInput | None:
        """Resolve the immutable Start input from the assignment named by the leased event."""
        ref = locator.operation
        binding = (await self._session.execute(text("""
            SELECT a.workflow_type,a.workflow_contract_version,a.input_digest
            FROM platform.operation_execution_assignments a
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id)=(a.operation_id,a.organization_id,a.project_id)
            WHERE a.id=:assignment AND a.operation_id=:operation AND a.workflow_id=:workflow
              AND a.organization_id=:org AND a.project_id=:project AND a.namespace=:namespace
              AND a.task_queue=:queue AND a.revoked_at IS NULL AND o.operation_type=:operation_type
        """), {
            "assignment": UUID(locator.assignment_id), "operation": UUID(ref.operation_id),
            "workflow": workflow_id_for(UUID(ref.operation_id)), "org": UUID(ref.organization_id), "project": UUID(ref.project_id),
            "namespace": namespace, "queue": MANAGER_TASK_QUEUE, "operation_type": operation_type,
        })).one_or_none()
        if (binding is None or binding.workflow_type != ASSIGNED_WORKFLOW_TYPES.get(operation_type)
                or not supports_assigned_workflow_major(binding.workflow_type, binding.workflow_contract_version)):
            return None
        request = AssignedWorkflowInput(binding.workflow_contract_version, ref, locator.assignment_id)
        return request if assigned_input_digest(request) == binding.input_digest else None

    async def bind_run(self, assignment_id: UUID, operation_id: UUID, workflow_run_id: UUID) -> bool:
        """After trusted Temporal observation; a request body or an ar2 signature cannot set the binding."""
        result = await self._session.execute(text("""
            UPDATE platform.operation_execution_assignments SET workflow_run_id = :run
            WHERE id = :id AND operation_id = :operation AND revoked_at IS NULL
              AND (workflow_run_id IS NULL OR workflow_run_id = :run)
        """), {"id": assignment_id, "operation": operation_id, "run": workflow_run_id})
        return affected(result) == 1

    async def resolve(
        self, assignment_id: UUID, operation_id: UUID, workflow_id: str, workflow_run_id: UUID, action: PlatformAction,
    ) -> PlatformExecution | None:
        scope = (await self._session.execute(text("""
            SELECT organization_id, project_id, correlation_id
            FROM platform.resolve_operation_assignment(:id,:operation,:workflow,:run,:action)
        """), {"id": assignment_id, "operation": operation_id, "workflow": workflow_id,
               "run": workflow_run_id, "action": action.value})).one_or_none()
        if scope is None:
            return None
        return PlatformExecution(
            OperationRef(str(operation_id), str(scope.organization_id), str(scope.project_id)),
            scope.correlation_id,
        )
