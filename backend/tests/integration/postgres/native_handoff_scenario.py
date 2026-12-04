"""Protected HANDOFF scenario using native Activity tokens and signed Outbox delivery."""

import asyncio
import contextlib
import hashlib
import json
import secrets
import socket
import ssl
from collections import Counter
from contextlib import AsyncExitStack, asynccontextmanager
from copy import copy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from google.protobuf.empty_pb2 import Empty
from google.protobuf.unknown_fields import UnknownFieldSet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from temporalio import activity
from temporalio.client import WorkflowHistory
from temporalio.service import RPCError, RPCStatusCode
from temporalio.worker import Replayer

from ai_res.api.assigned_delivery import create_assigned_delivery_app
from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application.assigned_delivery_control import AssignedDeliveryControl
from ai_res.application.consultation_observer import TemporalConsultationObserver
from ai_res.application.manager_readiness_control import ManagerReadinessControl, PlanWorkerDecisionGrant
from ai_res.application.manager_readiness_input import (
    HandoffReadinessInputConfig,
    ManagerReadinessInputConfig,
    ManagerReadinessInputControl,
    PlanReadinessInputGrant,
)
from ai_res.application.manager_worker_review_control import ManagerWorkerReviewControl
from ai_res.application.plan_completion import complete_plan_operation
from ai_res.application.plan_worker_result_consumer import PlanWorkerResultConsumer
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_consultation_delivery import CONSULTATION_MAX_WINDOW_SECONDS, ConsultationNativeReceipt, ConsultationObservation
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartPurpose
from ai_res.application.worker_model_call import WorkerModelCall, WorkerModelCallConfig
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute, RegisteredQAInputAdmission, WorkerInputDelivery
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.application.worker_review_consumer import process_worker_review_page
from ai_res.cli.assigned_delivery_client import AssignedDeliveryClient
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.llm import LLMGatewayPort, LLMLimits
from ai_res.llm.factory import build_worker_test_transport
from ai_res.llm.gateway import GatewayPolicy
from ai_res.llm.registry import Egress
from ai_res.llm.types import FinishReason, LLMResponse, ModelIdentity, Usage
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.contract import EventContract
from ai_res.modules.events.dispatcher import Dispatcher, DispatcherConfig
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.events.outbox_repository import OutboxRow
from ai_res.modules.iam.platform_credentials import (
    AssignedDeliveryCredentialIssuer,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import HANDOFF_CANCEL_DESTINATION, START_DESTINATION, OperationRef, workflow_id_for
from ai_res.orchestration.manager_workflows import BoundWorkflowCall, PlanExecutionWorkflow
from ai_res.orchestration.platform_port import PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.orchestration.workflows import ACTIVITY_TIMEOUT
from ai_res.platform.clock import utc_now
from ai_res.platform.config import Settings
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_contract import WorkerPlatformAction, WorkerPlatformRequest
from ai_res.platform.worker_runtime_profile import ASSIGNED_WORKER_BUILD_ID
from ai_res.runtime.assigned_worker import MODEL_HEARTBEAT_INTERVAL, _heartbeat
from ai_res.runtime.manager_activities import ManagerReadinessConfig, assigned_manager_worker
from ai_res.runtime.manager_readiness_reasoning import ManagerReadinessModelRoute, ManagerReadinessReasoning
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning, ManagerWorkerReviewReasoningInput
from ai_res.runtime.platform_control_client import (
    ManagerHttpPlatform,
    PlatformControlClient,
    PlatformWorkerReadinessPending,
    PlatformWorkerReviewPending,
)
from ai_res.runtime.worker_checkpoint_client import HttpWorkerCheckpointPort
from ai_res.runtime.worker_checkpointer import WorkerCheckpointSaver
from ai_res.runtime.worker_platform_client import HttpWorkerRunPlatform, WorkerPlatformModelGateway, WorkerPlatformTransport
from ai_res.runtime.worker_reasoning import WorkerReasoning
from ai_res.worker_contracts import WorkerContracts

from .test_manager_worker_review_control import Policy as ReviewPolicy
from .test_plan_qa_execution import _setup as qa_setup
from .test_plan_worker_result_consumer import SyntheticPolicy
from .test_repositories import ORG_A, PRJ_A, tenant_uow
from .test_worker_coordination import exercise_handoff_reservation
from .test_worker_qa_input import _qa_input_request, _signed_worker_input
from .test_worker_result_service import SCHEMA


class PreparedPlanPlatform(ManagerHttpPlatform):
    async def prepare_plan_tasks(self, reference):
        # The fixture has already materialized its approved Plan and Task.
        return await self.acknowledge_manager_start(reference)


@asynccontextmanager
async def _handoff_fixture_engine(pg, engine):
    tls = {"sslmode": "verify-full", "sslrootcert": str(pg.sslrootcert)} if pg.sslrootcert else {"sslmode": "disable"}
    fixture_engine = create_async_engine(
        engine.url.set(username="postgres", password=pg.superuser_pw), connect_args=tls, hide_parameters=True,
    )
    try:
        yield fixture_engine
    finally:
        await fixture_engine.dispose()


async def _insert_historical_handoff(session, successor_id, parent_id, other_child, evaluation_id):
    # The normal first-start guard prevents producing these rows. The caller
    # seeds them on an isolated fixture connection with checks restored before consumption.
    fields = {
        "successor": successor_id, "parent": parent_id, "child": other_child,
        "request": uuid4(), "decision": uuid4(), "authority": uuid4(), "gate": evaluation_id,
    }
    await session.execute(text("""
        INSERT INTO agents.worker_coordination_requests
        SELECT (jsonb_populate_record(NULL::agents.worker_coordination_requests,to_jsonb(r) || jsonb_build_object(
            'id',CAST(:request AS uuid),'source_worker_run_id',CAST(:parent AS uuid),
            'idempotency_key',CAST(:request AS text),'requested_event_id',NULL
        ))).*
        FROM agents.worker_coordination_requests r JOIN agents.worker_coordination_executions e
            ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
               (e.organization_id,e.project_id,e.parent_worker_run_id,e.coordination_request_id)
        WHERE e.child_worker_run_id=:successor
    """), fields)
    await session.execute(text("""
        INSERT INTO agents.worker_coordination_manager_decisions
        SELECT (jsonb_populate_record(NULL::agents.worker_coordination_manager_decisions,to_jsonb(d) || jsonb_build_object(
            'id',CAST(:decision AS uuid),'source_worker_run_id',CAST(:parent AS uuid),'request_id',CAST(:request AS uuid),
            'approved_child_run_id',CAST(:child AS uuid),'handoff_disposition_ref',CAST(:decision AS uuid),'decision_event_id',NULL
        ))).*
        FROM agents.worker_coordination_manager_decisions d JOIN agents.worker_coordination_executions e ON d.id=e.manager_decision_id
        WHERE e.child_worker_run_id=:successor
    """), fields)
    inserted = await session.execute(text("""
        INSERT INTO agents.worker_coordination_executions
        SELECT (jsonb_populate_record(NULL::agents.worker_coordination_executions,to_jsonb(e) || jsonb_build_object(
            'parent_worker_run_id',CAST(:parent AS uuid),'child_worker_run_id',CAST(:child AS uuid),
            'coordination_request_id',CAST(:request AS uuid),'manager_decision_id',CAST(:decision AS uuid),
            'handoff_disposition_ref',CAST(:decision AS uuid),'policy_authority_id',CAST(:authority AS uuid),
            'child_evaluation_id',CAST(:gate AS uuid)
        ))).*
        FROM agents.worker_coordination_executions e WHERE e.child_worker_run_id=:successor
    """), fields)
    assert inserted.rowcount == 1
    return fields


async def _check_ambiguous_handoff_qa(pg, engine, control, item, assignment, successor, source_id, other_child):
    control = copy(control)
    configured = control._handoff  # noqa: SLF001
    assert configured is not None
    async with _handoff_fixture_engine(pg, engine) as fixture_engine, AsyncSession(fixture_engine) as session:
        for parent_id in (source_id, successor.id):
            async with session.begin():
                evaluation_id = uuid4()
                await session.execute(text("SET LOCAL session_replication_role=replica"))
                await session.execute(text("""
                    UPDATE agents.worker_runs
                    SET started_at=clock_timestamp(),started_with_readiness_evaluation_id=:gate,
                        context_package_version_id=(SELECT context_package_version_id FROM agents.worker_runs WHERE id=:parent)
                    WHERE id=:child
                """), {"gate": evaluation_id, "parent": parent_id, "child": other_child})
                await session.execute(text("""
                    UPDATE agents.worker_runs SET status='CANCELLED',finished_at=clock_timestamp() WHERE id=:parent
                """), {"parent": parent_id})
                fields = await _insert_historical_handoff(session, successor.id, parent_id, other_child, evaluation_id)
                if parent_id == successor.id:
                    # Only the last hop matches this Manager assignment. The
                    # earlier link still makes it a chain.
                    await session.execute(text("""
                        UPDATE agents.worker_coordination_manager_decisions d SET manager_id=:different_manager
                        FROM agents.worker_coordination_executions e
                        WHERE e.child_worker_run_id=:successor AND e.manager_decision_id=d.id
                    """), fields | {"different_manager": uuid4()})
                await session.execute(text("SET LOCAL session_replication_role=origin"))
                await session.execute(text("SET LOCAL ROLE ai_res_api"))
                await session.execute(text("""
                    SELECT set_config('app.organization_id',:org,true),set_config('app.project_id',:project,true)
                """), {"org": str(ORG_A), "project": str(PRJ_A)})
                child_route = (await session.execute(text("""
                    SELECT worker_definition_version_id,context_package_version_id FROM agents.worker_runs WHERE id=:child
                """), fields)).one()
                if parent_id == successor.id:
                    control._handoff = replace(  # noqa: SLF001
                        configured, worker_definition_version_id=child_route.worker_definition_version_id,
                        context_package_version_id=child_route.context_package_version_id,
                    )
                else:
                    assert child_route.context_package_version_id != configured.context_package_version_id
                assert await control._handoff_successor(  # noqa: SLF001
                    session, {"item": item, "assignment": assignment}, ORG_A, PRJ_A, successor.operation_id,
                ) is None
                await session.rollback()


async def _seed_fold_conflict(session, kind, successor, source, retired):
    await session.execute(text("SET LOCAL session_replication_role=replica"))
    evaluation_id = uuid4()
    if kind == "competing_successor":
        await session.execute(text("""
            UPDATE agents.worker_runs SET status='COMPLETED',started_at=clock_timestamp(),
                started_with_readiness_evaluation_id=:gate WHERE id=:child
        """), {"gate": evaluation_id, "child": retired})
        await _insert_historical_handoff(session, successor, source, retired, evaluation_id)
    elif kind == "incoming_handoff":
        # The source started on another Gate, so the older link tests
        # incoming adjacency independently of the competing-start predicate.
        await _insert_historical_handoff(session, successor, retired, source, evaluation_id)
    else:
        assert kind == "outgoing_handoff"
        # Even a recorded outgoing handoff whose child never started makes this a chain.
        await _insert_historical_handoff(session, successor, successor, retired, evaluation_id)
    await session.execute(text("SET LOCAL session_replication_role=origin"))


async def exercise_native_handoff(
    w, manager, worker, backend, control, history_for, contract_path, host, ca, cert, key, monkeypatch,
    *, consultation_client, consultation_key, native_dir, deferred_readiness=(None, None, None), terminal_timeout=False,
):
    pg, engine_for = w.iam.pg, w.iam.engine
    with pg.connect() as connection, connection.transaction():
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'HANDOFF fixture')", (ORG_A,))
        connection.execute("""
            INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'HANDOFF fixture','GREENFIELD')
        """, (PRJ_A, ORG_A))

    source_admitted: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
    source_heartbeat = asyncio.Event()
    source_heartbeat.set()
    signed_source_digest: bytes
    source_observation: ConsultationObservation
    consultation_observer = TemporalConsultationObserver(consultation_client, consultation_key, deadline=timedelta(seconds=2))
    successor_outcome: asyncio.Future[Exception | None] = asyncio.get_running_loop().create_future()
    submit_successor_result = asyncio.Event()
    result_outcome: asyncio.Future[WorkerExecutionReceipt | Exception] = asyncio.get_running_loop().create_future()
    qa_outcome: asyncio.Future[WorkerExecutionReceipt | Exception] = asyncio.get_running_loop().create_future()
    qa_fixture_checked = asyncio.Event()
    review_checks: Counter[tuple[str, str, str]] = Counter()

    class ObservedReviewControl(ManagerWorkerReviewControl):
        async def execute(self, credential, command, tenant):
            dispatch = probe.qa_dispatch
            role = "qa" if dispatch is not None and command.worker_run_id == dispatch.worker_run_id else "author"
            action = command.action.value
            try:
                projection = await super().execute(credential, command, tenant)
            except ProblemError as error:
                review_checks[(role, action, error.code.value)] += 1
                raise
            review_checks[(role, action, "accepted")] += 1
            return projection

    async def verify_frontend_route_change(observation):
        with pg.connect("temporal", dbname="temporal_db") as connection:
            def history_owner():
                [(range_id, blob)] = connection.execute(
                    "SELECT range_id,data FROM shards WHERE shard_id=1 AND data_encoding='Proto3'",
                ).fetchall()
                # Temporal v1.29.7 ShardInfo.owner is protobuf field 3.
                [owner] = [field.data for field in UnknownFieldSet(Empty.FromString(blob))
                           if field.field_number == 3 and field.wire_type == 2]
                return range_id, owner

            async def wait_for_owner(previous_range, target):
                while True:
                    current, owner = history_owner()
                    if current > previous_range and owner.startswith(target):
                        return current, owner
                    await asyncio.sleep(0.01)

            async def check_fresh_window():
                fresh = uuid4()
                assert await consultation_observer.observe(observation, window_id=fresh, minimum_remaining_seconds=2) is True
                assert await consultation_observer.observe(observation, window_id=fresh, minimum_remaining_seconds=0) is True

            before, owner = history_owner()
            assert owner.startswith(b"127.0.0.1:")
            old_window = uuid4()
            source_heartbeat.clear()
            try:
                try:
                    # An expired History window cannot satisfy the oracle.
                    async with asyncio.timeout(4):
                        assert await consultation_observer.observe(observation, window_id=old_window, minimum_remaining_seconds=5) is True
                        (native_dir / "consultation-use-peer").touch(exist_ok=False)
                        peer_range, peer_owner = await wait_for_owner(before, b"127.0.0.2:")
                        assert await consultation_observer.observe(observation, window_id=old_window, minimum_remaining_seconds=0) is False
                        with pytest.raises(RPCError) as duplicate:
                            await consultation_observer.observe(observation, window_id=old_window, minimum_remaining_seconds=2)
                        assert duplicate.value.status is RPCStatusCode.PERMISSION_DENIED
                        await check_fresh_window()
                        assert history_owner() == (peer_range, peer_owner)
                    async with asyncio.timeout(4):
                        restart_window = uuid4()
                        assert await consultation_observer.observe(observation, window_id=restart_window, minimum_remaining_seconds=5) is True
                        (native_dir / "consultation-stop-peer").touch(exist_ok=False)
                        while not Path("/history-control/peer-stopped").exists():
                            await asyncio.sleep(0.01)
                        with pytest.raises(RPCError) as offline:
                            await consultation_observer.observe(observation, window_id=restart_window, minimum_remaining_seconds=0)
                        assert offline.value.status is RPCStatusCode.UNAVAILABLE
                        (native_dir / "consultation-start-peer").touch(exist_ok=False)
                        restarted_range, restarted_owner = await wait_for_owner(peer_range, b"127.0.0.2:")
                        assert restarted_owner != peer_owner
                        # Membership did not change. The existing Frontend
                        # transport may still be reconnecting to the same port.
                        while True:
                            try:
                                assert await consultation_observer.observe(observation, window_id=restart_window, minimum_remaining_seconds=0) is False
                            except RPCError as error:
                                assert error.status is RPCStatusCode.UNAVAILABLE
                                await asyncio.sleep(0.05)
                            else:
                                break
                        await check_fresh_window()
                        assert history_owner() == (restarted_range, restarted_owner)
                finally:
                    (native_dir / "consultation-use-primary").touch()
                async with asyncio.timeout(3):
                    primary_range, _ = await wait_for_owner(restarted_range, b"127.0.0.1:")
                    await check_fresh_window()
                    assert history_owner()[0] == primary_range
            finally:
                source_heartbeat.set()

    class Probe:
        namespace = manager.namespace
        source = None
        start_successor = None
        record_successor = None
        qa_env = None
        qa_dispatch = None
        run_qa = None
        successor = None
        readiness_input_control = None
        protected_run = None
        stuck_candidates: dict = {}

        async def start_plan(self, operation):
            row, = w.rows("""
                SELECT id,event_id,destination,aggregate_type,aggregate_id,aggregate_sequence,event_type,schema_version,
                       envelope,attempt_count,replay_count,dispatch_namespace FROM audit.outbox_events
                WHERE destination=%s AND aggregate_id=%s
            """, START_DESTINATION, operation)
            await backend.publish(OutboxRow(*row))
            assignment, workflow_run = w.rows("""
                SELECT id,workflow_run_id FROM platform.operation_execution_assignments WHERE operation_id=%s
            """, operation)[0]
            assert workflow_run is not None
            self.assignment = assignment
            self.workflow_run = workflow_run
            # The Platform listener already carries the late-bound readiness authorities; unbound they reveal nothing.
            assert all(authority is not None for authority in deferred_readiness)
            with pytest.raises(PlatformWorkerReadinessPending):
                await control.read_worker_readiness_input(BoundWorkflowCall(
                    OperationRef(str(operation), str(ORG_A), str(PRJ_A)), str(assignment), workflow_id_for(operation), str(workflow_run),
                ), max_bytes=4096)
            return assignment, workflow_run

        async def source_digest(self, dispatch):
            self.source = dispatch
            await pollers.enter_async_context(manager_poller)
            await pollers.enter_async_context(worker_poller)
            nonlocal signed_source_digest, source_observation
            attempt = 2 if terminal_timeout else 1
            # A failed first delivery can reach its heartbeat timeout before Temporal retries.
            admission_timeout = ACTIVITY_TIMEOUT.total_seconds() if terminal_timeout else 10
            try:
                signed_source_digest = await asyncio.wait_for(source_admitted.get(), admission_timeout)
            except TimeoutError:
                receipts = w.rows("""
                    SELECT attempt FROM platform.worker_activity_receipts
                    WHERE assignment_id=%s AND workflow_run_id=%s ORDER BY attempt
                """, dispatch.assignment_id, self.workflow_run)
                phases = [event.WhichOneof("attributes") for event in history_for(pg, self.workflow_run)[-16:]]
                raise AssertionError(f"Native source attempt {attempt} did not start. Receipts: {receipts}. History: {phases}.") from None
            rows = w.rows("""
                SELECT native_start_request_id,native_start_stamp,scheduled_event_id,namespace FROM platform.worker_activity_receipts
                WHERE token_digest=%s AND assignment_id=%s AND workflow_run_id=%s AND attempt=%s
            """, signed_source_digest, dispatch.assignment_id, self.workflow_run, attempt)
            [(native_start, stamp, scheduled, namespace)] = rows
            assert isinstance(native_start, UUID) and native_start.version == 4 and type(stamp) is int and stamp >= 0
            receipt = ConsultationNativeReceipt(
                namespace=namespace, workflow_run_id=self.workflow_run, scheduled_event_id=scheduled,
                attempt=attempt, start_request_id=native_start, stamp=stamp,
            )
            source_observation = ConsultationObservation(dispatch, signed_source_digest, receipt)
            if terminal_timeout:
                # The remaining variant exercises the final attempt. Leave the
                # separate History ownership and restart probes to normal HANDOFF.
                return signed_source_digest
            (native_dir / "consultation-check-generation").touch(exist_ok=False)
            generation_failure = Path("/history-control/generation-failed")
            async with asyncio.timeout(ACTIVITY_TIMEOUT.total_seconds()):
                while not Path("/history-control/generation-ready").exists():
                    if generation_failure.exists():
                        pytest.fail(f"Native History generation check failed: {generation_failure.read_text().strip()}")
                    await asyncio.sleep(0.05)
            window_id = uuid4()
            assert await consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=0) is False
            openings = await asyncio.gather(
                consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=2),
                consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=3),
                return_exceptions=True,
            )
            assert sum(result is True for result in openings) == 1
            replay, = [result for result in openings if result is not True]
            assert isinstance(replay, RPCError) and replay.status is RPCStatusCode.PERMISSION_DENIED
            assert w.rows("""
                SELECT count(*) FROM platform.platform_request_nonces WHERE issuer='TEMPORAL_AUTH_CONTROL' AND nonce=%s
            """, window_id) == [(1,)]
            assert await consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=0) is True
            assert await consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=0) is False
            with pytest.raises(RPCError) as reopened:
                await consultation_observer.observe(source_observation, window_id=window_id, minimum_remaining_seconds=2)
            assert reopened.value.status is RPCStatusCode.PERMISSION_DENIED
            expired = uuid4()
            assert await consultation_observer.observe(source_observation, window_id=expired, minimum_remaining_seconds=0.01) is True
            await asyncio.sleep(0.03)
            assert await consultation_observer.observe(source_observation, window_id=expired, minimum_remaining_seconds=0) is False
            wrong_start = replace(source_observation, receipt=receipt.model_copy(update={"start_request_id": uuid4()}))
            assert await consultation_observer.observe(wrong_start, window_id=uuid4(), minimum_remaining_seconds=1) is False
            for denied in (
                TemporalConsultationObserver(consultation_client, Ed25519PrivateKey.generate(), deadline=timedelta(seconds=2)),
                TemporalConsultationObserver(worker, consultation_key, deadline=timedelta(seconds=2)),
            ):
                with pytest.raises(RPCError) as error:
                    await denied.observe(source_observation, window_id=uuid4(), minimum_remaining_seconds=1)
                assert error.value.status is RPCStatusCode.PERMISSION_DENIED
            await verify_frontend_route_change(source_observation)
            return signed_source_digest

        async def execute(self, dispatch):
            digest = hashlib.sha256(activity.info().task_token).digest()
            if dispatch == self.source:
                if terminal_timeout and activity.info().attempt == 1:
                    raise PlatformTransientError("Prepare the exact final source attempt.")
                await source_admitted.put(digest)
                while True:
                    await source_heartbeat.wait()
                    activity.heartbeat()
                    await asyncio.sleep(0.1)
            if self.successor is not None and dispatch.worker_run_id != self.successor.worker_run_id:
                assert self.run_qa is not None
                self.qa_dispatch = dispatch
                try:
                    receipt = await self.run_qa(dispatch, digest)
                except Exception as exc:
                    if not qa_outcome.done():
                        qa_outcome.set_result(exc)
                    raise
                if not qa_outcome.done():
                    qa_outcome.set_result(receipt)
                return receipt
            assert self.start_successor is not None
            try:
                await self.start_successor(dispatch, digest)
            except Exception as exc:
                if not successor_outcome.done():
                    successor_outcome.set_result(exc)
                raise
            if not successor_outcome.done():
                successor_outcome.set_result(None)
            assert self.record_successor is not None
            heartbeat = asyncio.create_task(_heartbeat(MODEL_HEARTBEAT_INTERVAL.total_seconds()))
            try:
                receipt = await self.record_successor(dispatch, digest)
            except Exception as exc:
                if not result_outcome.done():
                    result_outcome.set_result(exc)
                raise
            finally:
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
            if not result_outcome.done():
                result_outcome.set_result(receipt)
            return receipt

        async def transfer(self, engine, facts, outputs, max_age, successor, wake_id):
            assert self.source is not None
            # A derived (reviewer-shaped) unstarted Run of the same Task is not a HANDOFF candidate and must survive the transfer.
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                origin = await WorkerRunRepository(uow.session).get(self.source.worker_run_id)
                assert origin is not None
                input_contract, output_contract = (await uow.session.execute(text(
                    "SELECT input_contract_version,output_contract_version FROM agents.worker_runs WHERE id=:id"), {"id": origin.id})).one()
                protected, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
                    ORG_A, PRJ_A, origin.operation_id, origin.task_id, origin.worker_definition_version_id, origin.context_package_version_id,
                    input_contract, output_contract, derived_from_worker_run_id=origin.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=77,
                ), EventSpec("worker_run.created", 1, "SYSTEM", uuid4(), (DOMAIN_DESTINATION,)))
                self.protected_run = protected.id
                # Gate-blocked and queued prepared Runs are never-started candidates too and must be retired with the others.
                self.stuck_candidates = {}
                for attempt, stuck in ((78, "BLOCKED"), (79, "QUEUED")):
                    candidate, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
                        ORG_A, PRJ_A, origin.operation_id, origin.task_id, origin.worker_definition_version_id,
                        origin.context_package_version_id, input_contract, output_contract, attempt_number=attempt,
                    ), EventSpec("worker_run.created", 1, "SYSTEM", uuid4(), (DOMAIN_DESTINATION,)))
                    self.stuck_candidates[candidate.id] = stuck
            for candidate_id, stuck in self.stuck_candidates.items():
                with pg.connect() as connection:
                    # Test-only status fact: the Gate produces BLOCKED and the dispatcher QUEUED; the guard under test reads status only.
                    connection.execute("SET session_replication_role=replica")
                    connection.execute("UPDATE agents.worker_runs SET status=%s WHERE id=%s", (stuck, candidate_id))
            factory = create_session_factory(engine)
            worker_factory = create_session_factory(engine_for("ai_res_worker_platform_api"))
            authority, issuer, ttl = _signed_worker_input(engine, worker_factory)
            contracts = WorkerContracts.from_file(SCHEMA)
            source_facts = PlanWorkerStartFactsSource(
                factory, facts._policy, facts._config, verification_mechanism=facts._mechanism, handoff_max_request_age=max_age,
            )
            self.successor = successor
            qa_start_source = probe.qa_env.execution.start_source

            async def source_in_session(session, first):
                # As in the Backend host: purpose is immutable domain lineage, never a request field.
                reason = (await session.execute(text("""
                    SELECT derivation_reason FROM agents.worker_runs
                    WHERE (organization_id,project_id,operation_id,id)=(:org,:project,:operation,:run)
                """), {"org": first.organization_id, "project": first.project_id,
                       "operation": first.dispatch.operation_id, "run": first.dispatch.worker_run_id})).one_or_none()
                if reason is None:
                    return None
                chosen = qa_start_source if reason.derivation_reason == "INDEPENDENT_REVIEW" else source_facts
                return await chosen.load_in_session(session, first)

            async def start_source(first):
                async with UnitOfWork(factory) as uow:
                    await uow.with_tenant(first.organization_id, first.project_id)
                    return await source_in_session(uow.session, first)

            start = WorkerInputStart(
                factory, contracts, outputs, start_source, lease_lifetime=facts._config.lease_lifetime,
                purposes=frozenset({WorkerStartPurpose.HANDOFF, WorkerStartPurpose.INDEPENDENT_QA}), facts_in_session=source_in_session,
            )

            async def registry():
                async with tenant_uow(engine) as uow:
                    return await load_model_registry(uow.session)

            profile_id = facts._config.model_profile_id
            route = QAInputModelRoute(profile_id, 1, "INTERNAL", Egress.LOCAL, "b1", "HANDOFF", 16, 1)
            delivery = WorkerInputDelivery(
                authority, contracts, admission=probe.qa_env.execution.input_admission,
                coordination_admission=RegisteredQAInputAdmission(route, registry), first_start=start, timeout_seconds=2,
            )
            checkpoints = create_session_factory(engine_for("ai_res_checkpointer"))
            broker = WorkerCheckpointBroker(worker_factory, checkpoints, authority, max_bytes=4096, max_page_size=4)
            results = WorkerResultSubmission(
                worker_factory, authority, contracts, outputs, IdempotencyKeyRing("fixture", {"fixture": secrets.token_bytes(32)}),
            )
            model_transport = build_worker_test_transport(Settings(environment="test"))

            policy_checks = []
            observations = []
            observation_clock = asyncio.get_running_loop().time
            observation_start = observation_clock()

            async def authorize_model(attempt, profile, request):
                purpose = "HANDOFF" if attempt.dispatch == successor else "QA_VERIFICATION" if attempt.dispatch == probe.qa_dispatch else None
                policy_checks.append((purpose, request.purpose, request.data_classification))
                return (purpose is not None and request.purpose == purpose and request.data_classification == "INTERNAL"
                        and profile.id == profile_id and profile.egress is Egress.LOCAL)

            class ModelLiveness:
                async def observe(self, binding, *, window_id, minimum_remaining_seconds):
                    started = observation_clock()
                    elapsed = round(started - observation_start, 3)
                    try:
                        result = await consultation_observer.observe(
                            binding, window_id=window_id, minimum_remaining_seconds=minimum_remaining_seconds,
                        )
                    except RPCError as error:
                        observations.append((minimum_remaining_seconds, error.status.name, elapsed, round(observation_clock() - started, 3)))
                        raise
                    observations.append((minimum_remaining_seconds, result, elapsed, round(observation_clock() - started, 3)))
                    return result

            def model_diagnostics(dispatch):
                counts = w.rows("""
                    SELECT (SELECT status FROM agents.worker_runs WHERE id=%s),
                           (SELECT count(*) FROM execution.product_model_budget_reservations WHERE worker_run_id=%s),
                           (SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_MODEL_DISPATCH_DB_CHECKED')
                """, dispatch.worker_run_id, dispatch.worker_run_id, dispatch.worker_run_id)
                return f"Run status, holds, dispatch checks: {counts}. Model Policy: {policy_checks}. Native observations: {observations}."

            model_call = WorkerModelCall(
                authority, delivery,
                WorkerModelCallConfig(factory, model_transport, authorize_model, ModelLiveness(),
                                      CONSULTATION_MAX_WINDOW_SECONDS, 3.0, GatewayPolicy()),
                max_response_bytes=4096,
            )
            app = create_worker_checkpoint_app(
                broker, max_body_bytes=4096, body_timeout_seconds=2, qa_input_delivery=delivery, result_submission=results, model_call=model_call,
            )
            tls = ssl.create_default_context(cafile=str(ca))
            endpoint = await pollers.enter_async_context(serve_https(app))
            def transport(client, dispatch, digest):
                return WorkerPlatformTransport(
                    client, issuer, dispatch, task_token_digest=digest, ttl=ttl, timeout_seconds=5, max_response_bytes=32768,
                )

            async def request_using_source_token(client, dispatch, command):
                wrong_token = issuer.issue_bound(
                    command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=signed_source_digest,
                )
                return await client.post(
                    command.path, content=command.body, headers={"Authorization": f"Bearer {wrong_token}", "Content-Type": "application/json"},
                )

            async def start_successor(dispatch, digest):
                assert dispatch == successor
                async with httpx.AsyncClient(base_url=endpoint, verify=tls, trust_env=False) as client:
                    command = _qa_input_request(dispatch)
                    denied = await request_using_source_token(client, dispatch, command)
                    assert denied.status_code == 404
                    assert "envelope" not in denied.json()
                    assert w.rows("""
                        SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
                    """, dispatch.worker_run_id) == [("WAITING_FOR_GATE", None)]
                    worker_platform = HttpWorkerRunPlatform(transport(client, dispatch, digest))
                    admitted = await worker_platform.input_for(dispatch)
                    assert admitted.envelope["runPurpose"] == "HANDOFF"
                    assert admitted.envelope["parentWorkerRunId"] == str(self.source.worker_run_id)
                    assert admitted.model_profile_id == profile_id and admitted.model_purpose == "HANDOFF"
                    assert admitted.limits == LLMLimits(16, 1)
                    assert await worker_platform.input_for(dispatch) == admitted

            async def record_successor(dispatch, digest):
                async with httpx.AsyncClient(base_url=endpoint, verify=tls, trust_env=False) as client:
                    attempt_transport = transport(client, dispatch, digest)
                    model_command = WorkerPlatformRequest(
                        WorkerPlatformAction.CALL_MODEL, dispatch.worker_run_id, _qa_input_request(dispatch).body,
                    )
                    assert (await request_using_source_token(client, dispatch, model_command)).status_code == 404
                    gateway = WorkerPlatformModelGateway(attempt_transport)

                    class ResultProbe(HttpWorkerRunPlatform):
                        async def record_result(self, assigned, result, *, idempotency_key):
                            await submit_successor_result.wait()
                            command = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, assigned.worker_run_id, canonical_json({
                                "assignmentId": str(assigned.assignment_id), "operationId": str(assigned.operation_id),
                                "readinessEvaluationId": str(assigned.readiness_evaluation_id), "runGrantId": str(assigned.run_grant_id),
                                "idempotencyKey": idempotency_key, "result": result,
                            }).encode())
                            denied = await request_using_source_token(client, assigned, command)
                            assert denied.status_code == 404
                            assert w.count("agents.worker_results", "worker_run_id=%s", assigned.worker_run_id) == 0
                            source = probe.source
                            assert source is not None
                            late_result = WorkerPlatformRequest(
                                WorkerPlatformAction.STORE_RESULT, source.worker_run_id, canonical_json(
                                    json.loads(_qa_input_request(source).body) | {
                                        "idempotencyKey": f"result:{source.worker_run_id}",
                                        "result": dict(result) | {"workerRunId": str(source.worker_run_id)},
                                    },
                                ).encode(),
                            )
                            refused = await request_using_source_token(client, source, late_result)
                            assert refused.status_code == 404
                            assert w.count("agents.worker_results", "worker_run_id=%s", source.worker_run_id) == 0
                            assert w.count(
                                "audit.outbox_events", "aggregate_id=%s AND event_type='worker_run.result_submitted'", source.worker_run_id,
                            ) == 0
                            result_id = await super().record_result(assigned, result, idempotency_key=idempotency_key)
                            # Force the race window using the real polling host before the graph may finish its writes.
                            async with asyncio.timeout(8):
                                while w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", assigned.worker_run_id) != [("REVIEW_PENDING",)]:
                                    await asyncio.sleep(0.05)
                            return result_id

                    checkpoint_port = HttpWorkerCheckpointPort(attempt_transport)
                    reasoning = WorkerReasoning(
                        gateway, ResultProbe(attempt_transport), contracts,
                        lambda assigned: WorkerCheckpointSaver(
                            assigned.worker_run_id, checkpoint_port, page_limit=4, write_wait_seconds=5,
                        ),
                    )
                    try:
                        receipt = await reasoning.execute(dispatch)
                    except Exception:
                        age = (utc_now() - activity.info().started_time).total_seconds()
                        raise AssertionError(f"Protected HANDOFF model call failed at age {age:.3f}s. {model_diagnostics(dispatch)}") from None
                    command = WorkerPlatformRequest(
                        WorkerPlatformAction.CHECKPOINT_WRITE, dispatch.worker_run_id, _qa_input_request(dispatch).body,
                    )
                    denied = await request_using_source_token(client, dispatch, command)
                    assert denied.status_code == 404
                    assert "checkpoint" not in denied.json()
                    assert w.rows("""
                        SELECT state->'channel_values' FROM langgraph.worker_checkpoints
                        WHERE worker_run_id=%s ORDER BY checkpoint_id DESC LIMIT 1
                    """, dispatch.worker_run_id) == [({"result_id": str(receipt.worker_result_id)},)]
                    assert w.rows("""
                        SELECT DISTINCT audit.details->>'checkpointAction'
                        FROM audit.audit_events audit JOIN agents.worker_run_events review ON review.worker_run_id=audit.object_id
                        WHERE audit.object_id=%s AND audit.action='WORKER_CHECKPOINT_COMMAND'
                          AND review.event_type='worker_run.review_requested' AND audit.occurred_at>=review.occurred_at
                        ORDER BY 1
                    """, dispatch.worker_run_id) == [
                        ("worker_run.checkpoint_pending_writes",), ("worker_run.checkpoint_write",),
                    ]
                call, = model_transport.calls
                profile = call.profile
                assert call.request_id == str(dispatch.assignment_id) and profile.id == profile_id
                assert profile.cost_rates is not None
                actual_cost = profile.cost_rates.cost(4, 4)
                assert w.rows("""
                    SELECT product.actual_tokens,product.actual_cost,worker.actual_tokens,worker.actual_cost
                    FROM execution.product_model_budget_reservations hold
                    JOIN execution.product_model_budget_settlements product ON product.reservation_id=hold.id
                    JOIN execution.worker_budget_settlements worker ON worker.reservation_id=hold.worker_budget_reservation_id
                    WHERE (hold.worker_run_id,hold.worker_grant_id)=(%s,%s)
                """, dispatch.worker_run_id, dispatch.run_grant_id) == [(8, actual_cost, 8, actual_cost)]
                return receipt

            async def run_qa(dispatch, digest):
                async with httpx.AsyncClient(base_url=endpoint, verify=tls, trust_env=False) as client:
                    attempt_transport = transport(client, dispatch, digest)
                    checkpoint_port = HttpWorkerCheckpointPort(attempt_transport)
                    reasoning = WorkerReasoning(
                        WorkerPlatformModelGateway(attempt_transport), HttpWorkerRunPlatform(attempt_transport), contracts,
                        lambda assigned: WorkerCheckpointSaver(assigned.worker_run_id, checkpoint_port, page_limit=4, write_wait_seconds=5),
                    )
                    heartbeat = asyncio.create_task(_heartbeat(MODEL_HEARTBEAT_INTERVAL.total_seconds()))
                    try:
                        # The fixture temporarily changes source facts for negative
                        # guard checks. Finish those before using the live QA window.
                        await qa_fixture_checked.wait()
                        receipt = await reasoning.execute(dispatch)
                    except Exception:
                        age = (utc_now() - activity.info().started_time).total_seconds()
                        raise AssertionError(f"Protected independent QA failed at age {age:.3f}s. {model_diagnostics(dispatch)}") from None
                    finally:
                        heartbeat.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await heartbeat
                assert [call.request_id for call in model_transport.calls] == [str(successor.assignment_id), str(dispatch.assignment_id)]
                assert w.rows("""
                    SELECT product.actual_tokens,worker.actual_tokens
                    FROM execution.product_model_budget_reservations hold
                    JOIN execution.product_model_budget_settlements product ON product.reservation_id=hold.id
                    JOIN execution.worker_budget_settlements worker ON worker.reservation_id=hold.worker_budget_reservation_id
                    WHERE (hold.worker_run_id,hold.worker_grant_id)=(%s,%s)
                """, dispatch.worker_run_id, dispatch.run_grant_id) == [(8, 8)]
                return receipt

            self.run_qa = run_qa
            self.start_successor = start_successor
            self.record_successor = record_successor
            assert await backend.wake_plan_dispatch(
                organization_id=ORG_A, project_id=PRJ_A, dispatch_id=successor.assignment_id, invalidate=False,
            )
            failure = await asyncio.wait_for(successor_outcome, 15)
            if failure is not None:
                raise failure
            assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", self.source.worker_run_id) == [("CANCEL_REQUESTED",)]
            event_id, = w.rows("""
                SELECT event_id FROM audit.outbox_events WHERE aggregate_id=%s AND destination=%s
            """, self.source.worker_run_id, HANDOFF_CANCEL_DESTINATION)[0]
            if terminal_timeout:
                source_heartbeat.clear()
                async with asyncio.timeout(14):
                    while not any(
                        event.HasField("activity_task_timed_out_event_attributes")
                        and event.activity_task_timed_out_event_attributes.scheduled_event_id == source_observation.receipt.scheduled_event_id
                        for event in history_for(pg, self.workflow_run)
                    ):
                        await asyncio.sleep(0.1)
            try:
                await deliver_source_stop(factory, backend, event_id)
            except TimeoutError:
                events = history_for(pg, self.workflow_run)
                stop_events = [event.event_type for event in events if event.HasField("activity_task_cancel_requested_event_attributes")
                               or event.HasField("activity_task_canceled_event_attributes")]
                stop_authorizations = w.count("platform.platform_auth_events", "action=%s", "AUTHORIZE_HANDOFF_SOURCE_STOP")
                pytest.fail(f"Native stop did not settle. Stop events: {stop_events}. Authorized stop checks: {stop_authorizations}.")
            assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", self.source.worker_run_id) == [("CANCELLED",)]
            assert await consultation_observer.observe(source_observation, window_id=uuid4(), minimum_remaining_seconds=1) is False
            assert w.rows("""
                SELECT causation_id FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.cancelled'
            """, self.source.worker_run_id) == [(event_id,)]
            submit_successor_result.set()
            receipt = await asyncio.wait_for(result_outcome, 20)
            if isinstance(receipt, Exception):
                raise receipt
            assert w.rows("""
                SELECT w.status,w.result_ref->>'id',r.id
                FROM agents.worker_runs w JOIN agents.worker_results r ON r.worker_run_id=w.id WHERE w.id=%s
            """, successor.worker_run_id) == [("REVIEW_PENDING", str(receipt.worker_result_id), receipt.worker_result_id)]
            assert w.count(
                "audit.outbox_events", "aggregate_id=%s AND event_type='worker_run.result_submitted'", successor.worker_run_id,
            ) == 1

            async with asyncio.timeout(5):
                while True:
                    events = history_for(pg, self.workflow_run)
                    worker_schedule = next(
                        event.event_id for event in events if event.HasField("activity_task_scheduled_event_attributes")
                        and event.activity_task_scheduled_event_attributes.activity_id == f"worker-run-{successor.worker_run_id}"
                    )
                    completions = [
                        event.activity_task_completed_event_attributes for event in events
                        if event.HasField("activity_task_completed_event_attributes")
                        and event.activity_task_completed_event_attributes.scheduled_event_id == worker_schedule
                    ]
                    if completions:
                        break
                    await asyncio.sleep(0.05)
            completed, = completions
            started, = [
                event.activity_task_started_event_attributes for event in events
                if event.HasField("activity_task_started_event_attributes")
                and event.event_id == completed.started_event_id
                and event.activity_task_started_event_attributes.scheduled_event_id == worker_schedule
            ]
            assert w.rows("""
                SELECT native_start_request_id FROM platform.worker_activity_receipts
                WHERE assignment_id=%s AND workflow_run_id=%s AND scheduled_event_id=%s AND attempt=%s
            """, successor.assignment_id, self.workflow_run, worker_schedule, started.attempt) == [(UUID(started.request_id),)]
            assert await worker.data_converter.decode(completed.result.payloads) == [{
                "worker_run_id": str(receipt.worker_run_id), "worker_result_id": str(receipt.worker_result_id),
            }]
            scheduled = [event for event in events if event.HasField("activity_task_scheduled_event_attributes")]
            by_activity_id = {event.activity_task_scheduled_event_attributes.activity_id: event.event_id for event in scheduled}
            assert len(by_activity_id) == len(scheduled)
            assert f"manager-active-handoff/{wake_id}/{self.source.worker_run_id}" in by_activity_id
            source_event = by_activity_id[f"worker-run-{self.source.worker_run_id}"]
            outcome_field = "activity_task_timed_out_event_attributes" if terminal_timeout else "activity_task_canceled_event_attributes"
            stopped, = [getattr(event, outcome_field) for event in events if event.HasField(outcome_field)
                        and getattr(event, outcome_field).scheduled_event_id == source_event]
            assert stopped.scheduled_event_id == source_event
            await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(WorkflowHistory(workflow_id_for(successor.operation_id), events))

            submitted, = w.rows("""
                SELECT event_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
            """, successor.worker_run_id)[0]
            result_policy = SyntheticPolicy()
            result_policy.revalidate = AsyncMock(wraps=result_policy.revalidate)
            consumer = PlanWorkerResultConsumer(
                factory, result_policy, contracts, outputs, namespace=self.namespace, timeout_seconds=5, max_page_size=4,
            )
            result_policy.mode = "revoked"
            with pytest.raises(ProblemError) as denied:
                await consumer.project_submission(submitted, organization_id=ORG_A, project_id=PRJ_A)
            assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
            result_policy.revalidate.assert_awaited_once()
            assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", successor.worker_run_id) == [("REVIEW_PENDING",)]
            result_policy.mode = "allow"
            projected = await consumer.project_submission(submitted, organization_id=ORG_A, project_id=PRJ_A)
            assert projected is not None
            assert (projected.worker_run_id, projected.status) == (successor.worker_run_id, "REVIEW_PENDING")
            assert await consumer.project_submission(submitted, organization_id=ORG_A, project_id=PRJ_A) == projected
            assert w.rows("""
                SELECT causation_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.review_requested'
            """, successor.worker_run_id) == [(submitted,)]
            await read_successor_review(factory, self.assignment, self.workflow_run, successor, receipt)
            await complete_with_independent_qa(successor, receipt, submitted)

    async def complete_with_independent_qa(successor, receipt, submitted):
        env = probe.qa_env
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            successor_run = await WorkerRunRepository(uow.session).get(successor.worker_run_id)
        assert successor_run is not None
        task_id = successor_run.task_id
        # The first-start transaction retired every other prepared, never-started candidate of this Task and revoked its grants.
        retired = [row[0] for row in w.rows("""
            SELECT id FROM agents.worker_runs
            WHERE task_id=%s AND id<>%s AND started_at IS NULL AND started_with_readiness_evaluation_id IS NULL AND status='CANCELLED'
        """, task_id, successor.worker_run_id)]
        assert retired and probe.protected_run not in retired
        assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", probe.protected_run) == [("CREATED",)]
        assert w.rows("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=ANY(%s) AND revoked_at IS NULL", retired) == [(0,)]
        assert w.rows("""
            SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_HANDOFF_CANDIDATE_RETIRED' AND object_id=ANY(%s)
        """, retired) == [(len(retired),)]
        assert set(probe.stuck_candidates) <= set(retired)
        assert w.rows("SELECT count(*) FROM agents.worker_runs WHERE task_id=%s AND status IN ('PREPARING','WAITING_FOR_GATE','BLOCKED','QUEUED')",
                      task_id) == [(0,)]
        # The successor owes the same independent QA: the Manager Activity records its readiness decision through the real
        # Platform control. The HANDOFF Definition/Context is bound only now, because the child Context exists since the transfer.
        probe.readiness_input_control._handoff = HandoffReadinessInputConfig(  # noqa: SLF001
            successor_run.worker_definition_version_id, successor_run.context_package_version_id, timedelta(minutes=5),
        )
        qa_definition = str(env.qa.qa_definition_version_id)
        try:
            async with asyncio.timeout(60):
                while not w.rows("""
                    SELECT 1 FROM governance.plan_worker_readiness_decisions
                    WHERE decision->>'workerDefinitionVersionId'=%s AND decision->>'taskId'=%s
                """, qa_definition, str(successor_run.task_id)):
                    await asyncio.sleep(0.2)
        except TimeoutError:
            raise AssertionError(f"QA readiness was not recorded: gateway_calls={readiness_gateway.chat.await_count} ") from None
        assert readiness_gateway.chat.await_count >= 1

        # The successor QA input is opened only for the exact started HANDOFF child of this Plan item, Manager and stopped source.
        source_run, = w.rows("SELECT parent_worker_run_id FROM agents.worker_coordination_executions WHERE child_worker_run_id=%s",
                             successor_run.id)[0]
        item_id = w.rows("SELECT item_id FROM work.plan_item_tasks WHERE task_id=%s", successor_run.task_id)[0][0]
        control_under_test = probe.readiness_input_control

        async def opened(*, item=item_id, assignment=None):
            async with tenant_uow(env.engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                found = await control_under_test._handoff_successor(  # noqa: SLF001
                    uow.session, {"item": item, "assignment": assignment or probe.assignment}, ORG_A, PRJ_A, successor_run.operation_id,
                )
            return None if found is None else found.id

        assert await opened() == successor_run.id
        assert await opened(item=uuid4()) is None
        assert await opened(assignment=uuid4()) is None
        configured = control_under_test._handoff  # noqa: SLF001
        for wrong in (
            HandoffReadinessInputConfig(uuid4(), successor_run.context_package_version_id, timedelta(minutes=5)),
            HandoffReadinessInputConfig(successor_run.worker_definition_version_id, uuid4(), timedelta(minutes=5)),
        ):
            control_under_test._handoff = wrong  # noqa: SLF001
            assert await opened() is None
        control_under_test._handoff = configured  # noqa: SLF001
        with pg.connect() as connection:
            connection.execute("SET session_replication_role=replica")
            connection.execute("UPDATE agents.worker_runs SET status='RUNNING',finished_at=NULL WHERE id=%s", (source_run,))
        try:
            assert await opened() is None
        finally:
            with pg.connect() as connection:
                connection.execute("SET session_replication_role=replica")
                connection.execute("UPDATE agents.worker_runs SET status='CANCELLED',finished_at=clock_timestamp() WHERE id=%s", (source_run,))
        assert await opened() == successor_run.id
        await _check_ambiguous_handoff_qa(
            pg, env.engine, control_under_test, item_id, probe.assignment, successor_run, source_run, retired[0],
        )
        qa_fixture_checked.set()
        async with asyncio.timeout(90):
            qa_receipt = await qa_outcome
        if isinstance(qa_receipt, Exception):
            raise qa_receipt
        qa_dispatch = probe.qa_dispatch
        qa_reason, qa_status = w.rows("SELECT derivation_reason,status FROM agents.worker_runs WHERE id=%s", qa_dispatch.worker_run_id)[0]
        assert (qa_reason, qa_status) == ("INDEPENDENT_REVIEW", "RESULT_SUBMITTED")
        source_run, source_grant = w.rows("""
            SELECT e.parent_worker_run_id, r.source_grant_id FROM agents.worker_coordination_executions e
            JOIN agents.worker_coordination_requests r ON (r.source_worker_run_id,r.id)=(e.parent_worker_run_id,e.coordination_request_id)
            WHERE e.child_worker_run_id=%s
        """, successor.worker_run_id)[0]
        revoked_at, = w.rows("SELECT revoked_at FROM execution.worker_run_grants WHERE id=%s", source_grant)[0]
        source_finished, = w.rows("SELECT finished_at FROM agents.worker_runs WHERE id=%s", source_run)[0]
        sibling, = retired[:1]
        sibling_finished, = w.rows("SELECT finished_at FROM agents.worker_runs WHERE id=%s", sibling)[0]
        cases = {
            "sibling_unstarted_candidate": (
                "UPDATE agents.worker_runs SET status='PREPARING', finished_at=NULL WHERE id=%s", sibling,
                "UPDATE agents.worker_runs SET status='CANCELLED', finished_at=%s WHERE id=%s", (sibling_finished, sibling)),
            "source_grant_live": (
                "UPDATE execution.worker_run_grants SET revoked_at=NULL WHERE id=%s", source_grant,
                "UPDATE execution.worker_run_grants SET revoked_at=%s WHERE id=%s", (revoked_at, source_grant)),
            "sibling_started_then_cancelled": (
                "UPDATE agents.worker_runs SET started_at=clock_timestamp(), started_with_readiness_evaluation_id=("
                "SELECT started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s) WHERE id=%s",
                (successor.worker_run_id, sibling),
                "UPDATE agents.worker_runs SET started_at=NULL, started_with_readiness_evaluation_id=NULL WHERE id=%s", (sibling,)),
            "successor_is_derived": (
                "UPDATE agents.worker_runs SET derived_from_worker_run_id=%s, derivation_reason='INDEPENDENT_REVIEW' WHERE id=%s",
                (source_run, successor.worker_run_id),
                "UPDATE agents.worker_runs SET derived_from_worker_run_id=NULL, derivation_reason=NULL WHERE id=%s", (successor.worker_run_id,)),
            "source_not_cancelled": (
                "UPDATE agents.worker_runs SET status='RUNNING', finished_at=NULL WHERE id=%s", source_run,
                "UPDATE agents.worker_runs SET status='CANCELLED', finished_at=%s WHERE id=%s", (source_finished, source_run)),
        }

        @contextlib.contextmanager
        def broken(name):
            # Test-only direct fact edit; session_replication_role skips immutability triggers, not the guard under test.
            break_sql, target, restore_sql, restore_args = cases[name]
            with pg.connect() as connection:
                connection.execute("SET session_replication_role=replica")
                connection.execute(break_sql, target if isinstance(target, tuple) else (target,))
            try:
                yield
            finally:
                with pg.connect() as connection:
                    connection.execute("SET session_replication_role=replica")
                    connection.execute(restore_sql, restore_args)

        def assert_task_open(name):
            assert w.rows("SELECT status FROM work.tasks WHERE id=%s", task_id) == [("READY",)], name
            assert w.rows("SELECT count(*) FROM work.task_events WHERE task_id=%s AND event_type='task.completed'", task_id) == [(0,)], name

        reference = BoundWorkflowCall(
            OperationRef(str(qa_dispatch.operation_id), str(ORG_A), str(PRJ_A)),
            str(probe.assignment), workflow_id_for(qa_dispatch.operation_id), str(probe.workflow_run),
        )
        # A submitted QA Result is hidden until the Backend has projected its independent review.
        with pytest.raises(PlatformWorkerReviewPending):
            await control.read_worker_result_review(
                reference, qa_dispatch.worker_run_id, qa_receipt.worker_result_id, max_bytes=100_000,
            )
        # The real Manager Activities review the QA result and then the author's result; nothing is consumed yet.
        await process_worker_review_page(env.factory, ORG_A, PRJ_A, namespace=env.namespace, after=None, page_size=4, timeout_seconds=6)
        assert w.rows("""
            SELECT reviewer_result_id,readiness_evaluation_id FROM governance.worker_review_findings WHERE reviewer_worker_run_id=%s
        """, qa_dispatch.worker_run_id) == [(qa_receipt.worker_result_id, qa_dispatch.readiness_evaluation_id)]
        try:
            async with asyncio.timeout(120):
                while not (w.rows("SELECT 1 FROM governance.manager_worker_result_decisions WHERE worker_run_id=%s", successor.worker_run_id)
                           and w.rows("SELECT 1 FROM agents.worker_runs WHERE id=%s AND status='COMPLETED'", qa_dispatch.worker_run_id)):
                    await asyncio.sleep(0.5)
        except TimeoutError:
            qa_status = w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", qa_dispatch.worker_run_id)
            asked = [str(call.args[0].request_id) for call in review_gateway.chat.await_args_list[-12:]]
            actions = w.rows("SELECT allowed_actions FROM platform.operation_execution_assignments WHERE operation_id=%s", successor.operation_id)
            events = history_for(pg, probe.workflow_run)
            scheduled = {
                event.event_id: (role, kind)
                for event in events if event.HasField("activity_task_scheduled_event_attributes")
                for role, run_id in (("qa", qa_dispatch.worker_run_id), ("author", successor.worker_run_id))
                for kind in ("worker-run", "manager-review", "manager-receipt", "manager-qa-recovery")
                if (activity_id := event.activity_task_scheduled_event_attributes.activity_id) == f"{kind}-{run_id}"
                or activity_id.startswith(f"{kind}/{run_id}/")
            }
            phases = [
                (event.event_id, name) for event in events if (name := event.WhichOneof("attributes")) is not None
                and (event.event_id in scheduled or getattr(getattr(event, name), "scheduled_event_id", None) in scheduled
                     or name == "workflow_task_failed_event_attributes")
            ]
            raise AssertionError(
                f"Manager review was not recorded: gateway_calls={review_gateway.chat.await_count} gateway_recent={asked} "
                f"qa={qa_dispatch.worker_run_id} qa_status={qa_status} actions={actions} "
                f"review_checks={dict(review_checks)} scheduled={sorted(scheduled.items())[-12:]} history={phases[-24:]}",
            ) from None
        decision_id, = w.rows("SELECT id FROM governance.manager_worker_result_decisions WHERE worker_run_id=%s", successor.worker_run_id)[0]
        assert review_gateway.chat.await_count == 2, review_gateway.chat.await_count
        assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", qa_dispatch.worker_run_id) == [("COMPLETED",)]
        [(qa_decision_id, qa_review_id)] = w.rows("""
            SELECT id, review_id FROM governance.manager_qa_result_decisions
            WHERE assignment_id=%s AND workflow_run_id=%s AND worker_run_id=%s AND worker_result_id=%s
        """, probe.assignment, probe.workflow_run, qa_dispatch.worker_run_id, qa_receipt.worker_result_id)
        # Wait for the committed opinion above so this extra HTTP read cannot race its second Policy binding check.
        qa_snapshot = await control.read_worker_result_review(
            reference, qa_dispatch.worker_run_id, qa_receipt.worker_result_id, max_bytes=100_000,
        )
        assert (qa_snapshot.qa_run_decision_id, qa_snapshot.qa_run_review_id) == (qa_decision_id, qa_review_id)
        assert_task_open("before_consumption")
        # A live candidate keeps the Task open although the successor's Run completes.
        with broken("sibling_unstarted_candidate"):
            with contextlib.suppress(ProblemError):
                await env.execution._consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
            assert_task_open("sibling_unstarted_candidate")
        for name in ("source_grant_live", "source_not_cancelled", "sibling_started_then_cancelled", "successor_is_derived"):
            with broken(name):
                with contextlib.suppress(ProblemError):
                    await env.execution._consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
                assert_task_open(name)
        # The protected derived Run still blocks completion; once it is cancelled (never started) the Task may close.
        with contextlib.suppress(ProblemError):
            await env.execution._consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
        assert_task_open("protected_derived_run")
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            protected = await runs.get(probe.protected_run)
            assert protected is not None
            await runs.transition(protected, "CANCELLED", EventSpec(
                "worker_run.cancelled", 1, "SYSTEM", uuid4(), (DOMAIN_DESTINATION,),
                {"cancellationOutcome": "CANCELLED", "sideEffectRefs": []}, from_status="CREATED", to_status="CANCELLED",
            ))
        fold_conflicts = ("competing_successor", "incoming_handoff", "outgoing_handoff")
        fold_params = {"operation": successor_run.operation_id, "task": task_id}

        async def assert_operation_open(session, case):
            assert await session.scalar(text("SELECT status FROM operations.operations WHERE id=:operation"), fold_params) == "RUNNING", case
            assert not await session.scalar(text("""
                SELECT EXISTS(SELECT 1 FROM operations.operation_events WHERE operation_id=:operation AND event_type='operation.succeeded')
            """), fold_params), case

        async def verify_operation_completion(session, **binding):
            assert await session.scalar(text("SELECT status FROM work.tasks WHERE id=:task"), fold_params) == "COMPLETED"
            for broken_binding in ({"assignment_id": uuid4()}, {"task_event_id": uuid4()}):
                await complete_plan_operation(session, **(binding | broken_binding))
                await assert_operation_open(session, broken_binding)
            for case in fold_conflicts:
                async with session.begin_nested() as fixture:
                    await session.execute(text("RESET ROLE"))
                    await _seed_fold_conflict(session, case, successor.worker_run_id, source_run, sibling)
                    await session.execute(text("SET LOCAL ROLE ai_res_api"))
                    await complete_plan_operation(session, **binding)
                    await assert_operation_open(session, case)
                    await fixture.rollback()
            await complete_plan_operation(session, **binding)

        async with _handoff_fixture_engine(pg, env.engine) as fixture_engine, fixture_engine.connect() as connection:
            await connection.begin()
            consumer = copy(env.execution._consumer)
            consumer._factory = async_sessionmaker(connection, expire_on_commit=False, autobegin=False, join_transaction_mode="create_savepoint")
            for case in fold_conflicts:
                async with connection.begin_nested() as fixture:
                    await _seed_fold_conflict(connection, case, successor.worker_run_id, source_run, sibling)
                    await connection.execute(text("SET LOCAL ROLE ai_res_api"))
                    outcome = await consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
                    assert outcome is not None and outcome.status == "COMPLETED", case
                    await connection.execute(text("""
                        SELECT set_config('app.organization_id',:org,true),set_config('app.project_id',:project,true)
                    """), {"org": str(ORG_A), "project": str(PRJ_A)})
                    assert await connection.scalar(text("SELECT status FROM work.tasks WHERE id=:task"), fold_params) == "READY", case
                    assert not await connection.scalar(text("""
                        SELECT EXISTS(SELECT 1 FROM work.task_events WHERE task_id=:task AND event_type='task.completed')
                    """), fold_params), case
                    await assert_operation_open(connection, case)
                    await fixture.rollback()
            await connection.execute(text("SET LOCAL ROLE ai_res_api"))
            with monkeypatch.context() as scoped:
                scoped.setattr("ai_res.application.plan_worker_result_consumer.complete_plan_operation", verify_operation_completion)
                outcome = await consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
            assert outcome is not None and outcome.status == "COMPLETED"
            assert await connection.scalar(
                text("SELECT status FROM operations.operations WHERE id=:operation"), fold_params,
            ) == "SUCCEEDED"
            await connection.rollback()
        consumed = await env.execution._consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)
        assert consumed.status == "COMPLETED"
        assert w.rows("SELECT status FROM work.tasks WHERE id=%s", task_id) == [("COMPLETED",)]
        assert w.rows("SELECT count(*) FROM work.task_events WHERE task_id=%s AND event_type='task.completed'", task_id) == [(1,)]
        assert w.rows("SELECT count(*) FROM audit.audit_events WHERE action='PLAN_TASK_COMPLETED' AND object_id=%s", task_id) == [(1,)]
        # The only Task of the Plan is closed by the successor, so the Operation succeeds from that exact task.completed event.
        assert w.rows("SELECT status FROM operations.operations WHERE id=%s", successor_run.operation_id) == [("SUCCEEDED",)]
        succeeded = w.rows("""
            SELECT event.event_id,task.event_type FROM operations.operation_events event
            JOIN work.task_events task ON task.event_id=event.causation_id
            WHERE event.operation_id=%s AND event.event_type='operation.succeeded'
        """, successor_run.operation_id)
        assert [row[1] for row in succeeded] == ["task.completed"]
        assert w.rows("SELECT count(*) FROM audit.outbox_events WHERE event_id=%s", succeeded[0][0]) == [(1,)]
        assert w.rows("SELECT count(*) FROM audit.audit_events WHERE action='PLAN_OPERATION_SUCCEEDED' AND object_id=%s",
                      successor_run.operation_id) == [(1,)]
        # Reconsumption is idempotent and creates no second completion.
        assert (await env.execution._consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A)).status == "COMPLETED"
        assert w.rows("SELECT count(*) FROM work.task_events WHERE task_id=%s AND event_type='task.completed'", task_id) == [(1,)]
        assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", source_run) == [("CANCELLED",)]
        assert w.rows("SELECT status FROM agents.worker_runs WHERE id=%s", successor.worker_run_id) == [("COMPLETED",)]

    async def read_successor_review(factory, assignment, workflow_run, successor, receipt):
        signing_key = Ed25519PrivateKey.generate()
        ttl = timedelta(seconds=20)
        limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
        policy = ReviewPolicy()
        review = ManagerWorkerReviewControl(factory, policy, timeout_seconds=2, max_projection_bytes=32768)
        manager_control = PlatformOperationControl(
            create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(), worker_review=review,
        )
        app = create_platform_v2_app(
            manager_control, PlatformCredentialVerifier([signing_key.public_key()], limits), max_body_bytes=4096, body_timeout_seconds=2,
        )
        reference = BoundWorkflowCall(
            OperationRef(str(successor.operation_id), str(ORG_A), str(PRJ_A)),
            str(assignment), workflow_id_for(successor.operation_id), str(workflow_run),
        )
        async with serve_https(app) as endpoint:
            client = PlatformControlClient(endpoint, ca_file=ca, issuer=PlatformCredentialIssuer(signing_key, limits), ttl=ttl, timeout_seconds=4)
            try:
                with pytest.raises(PlatformWorkerReviewPending):
                    await client.read_worker_result_review(reference, successor.worker_run_id, uuid4(), max_bytes=32768)
                with pytest.raises(PlatformWorkerReviewPending):
                    await client.read_worker_result_review(
                        replace(reference, workflow_run_id=str(uuid4())), successor.worker_run_id, receipt.worker_result_id, max_bytes=32768,
                    )
                policy.mode = "revoked"
                with pytest.raises(PlatformWorkerReviewPending):
                    await client.read_worker_result_review(reference, successor.worker_run_id, receipt.worker_result_id, max_bytes=32768)
                policy.mode = "allow"
                snapshot = await client.read_worker_result_review(
                    reference, successor.worker_run_id, receipt.worker_result_id, max_bytes=32768,
                )
                assert snapshot.review_input.source_result.summary == "Synthetic governed result"
                assert snapshot.review_input.verification_plan.independent_qa_required
                plan_hash, = w.rows("""
                    SELECT encode(plan_hash,'hex') FROM governance.worker_verification_plans WHERE source_worker_run_id=%s
                """, successor.worker_run_id)[0]
                assert snapshot.review_input.verification_plan.verification_plan_hash == plan_hash
                assert snapshot.qa_review_id is None
            finally:
                await client.aclose()

    async def deliver_source_stop(factory, backend, event_id):
        credentials = Ed25519PrivateKey.generate()
        ttl = timedelta(seconds=20)
        limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
        contract = EventContract.from_file(contract_path)
        control = AssignedDeliveryControl(factory, backend, contract)
        app = create_assigned_delivery_app(
            control, PlatformCredentialVerifier([], limits, delivery_keys=[credentials.public_key()]), max_body_bytes=4096, timeout_seconds=3,
        )
        async with serve_https(app) as endpoint:
            delivery = AssignedDeliveryClient(
                endpoint, ca_file=ca, issuer=AssignedDeliveryCredentialIssuer(credentials, limits), ttl=ttl, timeout_seconds=4, owner="handoff-native",
            )
            dispatcher = Dispatcher(
                create_session_factory(engine_for("ai_res_outbox_dispatcher")), delivery, contract,
                DispatcherConfig(owner="handoff-native", batch_size=1, backoff_base_seconds=0.2,
                                 backoff_cap_seconds=1, max_attempts=24, destinations=(HANDOFF_CANCEL_DESTINATION,), assigned_namespace=backend.namespace),
            )
            try:
                async with asyncio.timeout(15):
                    while w.rows("""
                        SELECT status FROM audit.outbox_events WHERE event_id=%s AND destination=%s
                    """, event_id, HANDOFF_CANCEL_DESTINATION) != [("PUBLISHED",)]:
                        await dispatcher.run_once()
                        await asyncio.sleep(0.1)
            finally:
                await delivery.aclose()

    @asynccontextmanager
    async def serve_https(app):
        with socket.socket() as listener:
            listener.bind((socket.gethostbyname(host), 0))
            endpoint = f"https://{host}:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(app, ssl_certfile=str(cert), ssl_keyfile=str(key), log_config=None, access_log=False, ws="none"))
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(5):
                    while not server.started:
                        await asyncio.sleep(0.05)
                yield endpoint
            finally:
                server.should_exit = True
                await asyncio.wait_for(serving, 5)

    probe = Probe()

    def bind_manager_readiness(env):
        """Replace the unbound proxies with the real controls once the Plan, Definitions and Contexts exist."""
        semantic = env.decision["semanticPolicyVersion"]

        class InputPolicy:
            async def authorize(self, assigned):
                return PlanReadinessInputGrant(assigned, utc_now() + timedelta(seconds=10), "p1", True)

            async def revalidate(self, session, grant):
                return True

        class DecisionPolicy:
            async def authorize(self, binding):
                return PlanWorkerDecisionGrant(binding, "p1", semantic, utc_now() + timedelta(seconds=10))

            async def revalidate(self, session, grant):
                return True

        config = ManagerReadinessInputConfig(
            env.gate.acceptance_policy.bindings[0], UUID(env.decision["workerDefinitionVersionId"]),
            UUID(env.decision["contextPackageVersionId"]), semantic, 4096,
        )
        probe.readiness_input_control = ManagerReadinessInputControl(
            env.factory, InputPolicy(), config, timeout_seconds=2, verification=env.qa,
            handoff=None,
        )
        deferred_readiness[1].bind(probe.readiness_input_control)
        deferred_readiness[0].bind(ManagerReadinessControl(env.factory, DecisionPolicy(), timeout_seconds=2))
        deferred_readiness[2].bind(ObservedReviewControl(env.factory, ReviewPolicy(), timeout_seconds=2, max_projection_bytes=100_000))
    readiness_gateway = AsyncMock(spec=LLMGatewayPort)

    async def readiness_reply(request):
        snapshot = json.loads(request.messages[1].content)
        return LLMResponse(
            identity=ModelIdentity(request.model_profile_id, "manager-readiness-test", 1, "fixture", "fixture-model", "v1"),
            output=canonical_json({"outcome": "READY", "evidenceRefs": [snapshot["evidence"][0]["versionId"]]}),
            finish_reason=FinishReason.STOP, usage=Usage(4, 8), latency_ms=1,
        )

    readiness_gateway.chat.side_effect = readiness_reply

    async def readiness_route(call, snapshot):
        # Fixture route: the Gateway above is a test double, so no model, budget or egress decision (OD-21) is taken here.
        return ManagerReadinessModelRoute(probe.qa_env.qa.model_profile_id, "native-handoff-readiness", "INTERNAL", LLMLimits(100, 10), 4096)

    review_gateway = AsyncMock(spec=LLMGatewayPort)
    review_snapshots = {}

    async def build_review_input(call, snapshot):
        # Fixture route: the Gateway is a test double, so no model, budget or egress decision (OD-21) is taken here.
        review_snapshots[str(call.decision_id)] = snapshot
        return ManagerWorkerReviewReasoningInput(
            str(call.decision_id), probe.qa_env.qa.model_profile_id, "native-handoff-review", "INTERNAL", LLMLimits(100, 10),
            snapshot, call.decision_id, 100_000, 4096,
        )

    async def review_reply(request):
        snapshot = review_snapshots[request.request_id]
        return LLMResponse(
            identity=ModelIdentity(request.model_profile_id, "manager-review-test", 1, "fixture", "fixture-model", "v1"),
            output=canonical_json({
                "outcome": "ACCEPT_FOR_ORCHESTRATION", "evidenceRefs": [str(snapshot.review_input.evidence_refs[0].version_id)],
                "rationale": "The cited evidence satisfies the acceptance criteria.", "reasonCodes": ["ACCEPTANCE_CRITERIA_SATISFIED"],
            }),
            finish_reason=FinishReason.STOP, usage=Usage(5, 8), latency_ms=1,
        )

    async def build_qa_review_input(call, snapshot):
        # The activity requires a distinct explicit QA authority; the fixture reuses the same route.
        return await build_review_input(call, snapshot)

    review_gateway.chat.side_effect = review_reply
    manager_poller = assigned_manager_worker(
        manager, PreparedPlanPlatform(control, None), None, build_id="ai-res-manager-probe-1",
        readiness=ManagerReadinessConfig(ManagerReadinessReasoning(readiness_gateway), readiness_route, 4096),
        review_reasoning=ManagerWorkerReviewReasoning(review_gateway), build_review_input=build_review_input,
        review_max_bytes=100_000, build_qa_review_input=build_qa_review_input,
    )
    worker_poller = worker_runtime_worker(
        worker, probe, build_id=ASSIGNED_WORKER_BUILD_ID, max_heartbeat_throttle_interval=MODEL_HEARTBEAT_INTERVAL,
    )
    async with AsyncExitStack() as pollers, asyncio.timeout(300):
        probe.qa_env = await qa_setup(
            pg, engine_for, poll=1, budget_version="b1", start_plan=probe.start_plan, namespace=probe.namespace, model_call=True,
        )
        bind_manager_readiness(probe.qa_env)
        async with probe.qa_env.execution.running():
            await exercise_handoff_reservation(pg, engine_for, "expired_deadline", monkeypatch, native=probe, qa_env=probe.qa_env, wrong_task_cases=False)
