"""Backend-owned delivery of trusted, leased assigned Outbox rows."""
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from temporalio.client import Client
from temporalio.service import RPCError

from ai_res.application.handoff_cancellation import confirm_handoff_source_stopped, publish_handoff_cancellation
from ai_res.application.plan_dispatch_wake import publish_plan_dispatch_wake
from ai_res.application.reconcile_operations import (
    bind_verified_initial_run,
    has_confirmed_start,
    has_settled_cancellation,
    prepare_assigned_start,
)
from ai_res.db.session import UnitOfWork
from ai_res.modules.events import delivery
from ai_res.modules.events.outbox_repository import OutboxRow, validate_assigned_namespace
from ai_res.modules.events.temporal_start import AssignedTemporalCancelPublisher, AssignedTemporalStartPublisher
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.orchestration.client import (
    AssignedOperationCanceller,
    AssignedOperationStarter,
    AssignedPlanDispatchWaker,
    AssignedPlanHandoffCanceller,
    require_direct_temporal_mtls,
)
from ai_res.orchestration.contracts import (
    CANCEL_DESTINATION,
    EXECUTION_ASSIGNMENT_REF,
    HANDOFF_CANCEL_DESTINATION,
    START_DESTINATION,
    AssignedCancellation,
    AssignedWorkflowInput,
)
from ai_res.platform.config import ConfigError


class AssignedDeliveryBackend:
    """Owns admission and binding. Run references come from the protected Start RPC."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *,
        start_client: Client, cancel_client: Client, cancel_deadline: timedelta,
    ) -> None:
        start_tls, cancel_tls = require_direct_temporal_mtls(start_client), require_direct_temporal_mtls(cancel_client)
        if (start_client.namespace != cancel_client.namespace
                or start_client.service_client.config.target_host != cancel_client.service_client.config.target_host
                or (start_tls.server_root_ca_cert, start_tls.domain, start_tls.verification_server_name)
                != (cancel_tls.server_root_ca_cert, cancel_tls.domain, cancel_tls.verification_server_name)):
            raise ConfigError("Start and Cancel must target the same protected Temporal namespace")
        if start_tls.client_cert == cancel_tls.client_cert or start_tls.client_private_key == cancel_tls.client_private_key:
            raise ConfigError("Start and Cancel require separate Temporal identities")
        validate_assigned_namespace(start_client.namespace)
        self._factory = factory
        self._namespace = start_client.namespace
        self._start = AssignedTemporalStartPublisher(
            AssignedOperationStarter(start_client), self._bind_start, self._confirmed_start, self._prepare_start, self._resolve_start,
        )
        self._cancel = AssignedTemporalCancelPublisher(AssignedOperationCanceller(cancel_client, deadline=cancel_deadline), self._settled_cancel)
        self._plan_wake = AssignedPlanDispatchWaker(start_client, deadline=cancel_deadline)
        self._handoff_cancel = AssignedPlanHandoffCanceller(cancel_client, deadline=cancel_deadline)

    @property
    def namespace(self) -> str:
        return self._namespace

    async def publish(self, row: OutboxRow) -> None:
        """Dispatch a row obtained by the trusted Outbox claim path."""
        if row.dispatch_namespace != self._namespace:
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)
        if row.destination == START_DESTINATION:
            await self._start.publish(row)
        elif row.destination == CANCEL_DESTINATION:
            await self._cancel.publish(row)
        elif row.destination == HANDOFF_CANCEL_DESTINATION:
            await self._publish_handoff_cancel(row)
        else:
            raise delivery.PermanentDeliveryError(delivery.NO_CONSUMER)

    def _handoff_locator(self, row: OutboxRow) -> tuple[UUID, UUID, UUID, UUID]:
        if row.dispatch_namespace != self._namespace or row.destination != HANDOFF_CANCEL_DESTINATION:
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)
        if (row.aggregate_type, row.event_type, row.schema_version) != ("WORKER_RUN", "worker_run.cancel_requested", 1):
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)
        data = row.envelope.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("refs"), list):
            raise delivery.PermanentDeliveryError(delivery.SCHEMA_REJECTED)
        refs = [ref for ref in data["refs"] if isinstance(ref, dict) and ref.get("resourceType") == EXECUTION_ASSIGNMENT_REF]
        if len(refs) != 1:
            raise delivery.PermanentDeliveryError(delivery.SCHEMA_REJECTED)
        try:
            organization, project, operation = (UUID(data[key]) for key in ("organizationId", "projectId", "operationId"))
            workflow_run = UUID(refs[0]["versionId"])
        except (AttributeError, KeyError, TypeError, ValueError):
            raise delivery.PermanentDeliveryError(delivery.SCHEMA_REJECTED) from None
        return organization, project, operation, workflow_run

    async def _publish_handoff_cancel(self, row: OutboxRow) -> None:
        organization, project, operation, workflow_run = self._handoff_locator(row)
        try:
            settled = await publish_handoff_cancellation(
                self._factory, self._handoff_cancel, organization_id=organization, project_id=project, event_id=row.event_id,
                operation_id=operation, workflow_run_id=workflow_run,
            )
        except (RPCError, OSError, TimeoutError):
            raise delivery.TransientDeliveryError(delivery.PUBLISH_FAILED) from None
        if not settled:
            raise delivery.TransientDeliveryError(delivery.PUBLISH_FAILED)

    async def confirm_handoff_stop(self, row: OutboxRow) -> None:
        organization, project, operation, workflow_run = self._handoff_locator(row)
        if not await confirm_handoff_source_stopped(
            self._factory, organization_id=organization, project_id=project, event_id=row.event_id,
            operation_id=operation, workflow_run_id=workflow_run, namespace=self._namespace,
        ):
            raise delivery.TransientDeliveryError(delivery.PUBLISH_FAILED)

    async def wake_plan_dispatch(self, *, organization_id: UUID, project_id: UUID, dispatch_id: UUID, invalidate: bool) -> bool:
        """Called by the trusted producer or reconciler for one stored dispatch."""
        return await publish_plan_dispatch_wake(
            self._factory, self._plan_wake, organization_id=organization_id, project_id=project_id, dispatch_id=dispatch_id,
            invalidate=invalidate,
        )

    async def _prepare_start(self, request: AssignedWorkflowInput, operation_type: str) -> bool:
        return await prepare_assigned_start(self._factory, request, operation_type=operation_type, namespace=self._namespace)

    async def _resolve_start(self, locator: AssignedWorkflowInput, operation_type: str) -> AssignedWorkflowInput:
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(UUID(locator.operation.organization_id), UUID(locator.operation.project_id))
            request = await OperationAssignments(uow.session).start_input(locator, namespace=self._namespace, operation_type=operation_type)
        if request is None:
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)
        return request

    async def _bind_start(self, request: AssignedWorkflowInput, operation_type: str, run_id: UUID) -> bool:
        return await bind_verified_initial_run(
            self._factory, request, operation_type=operation_type, namespace=self._namespace, run_id=run_id,
        )

    async def _confirmed_start(self, request: AssignedWorkflowInput, operation_type: str) -> bool:
        return await has_confirmed_start(self._factory, request, operation_type=operation_type, namespace=self._namespace)

    async def _settled_cancel(self, request: AssignedCancellation) -> bool:
        return await has_settled_cancellation(self._factory, request, namespace=self._namespace)
