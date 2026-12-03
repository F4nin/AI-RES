from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from ai_res.application.manager_worker_result_receipt import AssignedWorkerResultReceiptCommand, ManagerWorkerResultReceiptControl
from ai_res.application.readiness_dispatch import (
    DispatchLease,
    PrimaryWorkerInputForAdmission,
    WorkerStartProof,
    start_worker_run,
)
from ai_res.application.reconcile_worker_activity import WorkerTerminalTarget, reconcile_worker_activity
from ai_res.application.worker_terminal_observer import NativeWorkerTerminalObservation, NativeWorkerTerminalOutcome
from ai_res.db.session import create_session_factory
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts

from .test_manager_worker_result_receipt import SyntheticReceiptPolicy
from .test_plan_qa_execution import _setup, _start_signed_qa, _submit
from .test_plan_worker_start_facts import _ready
from .test_repositories import ORG_A, PRJ_A, PRJ_B, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_result_service import SCHEMA

pytestmark = pytest.mark.postgres
_DIGEST = b"z" * 32


async def _started(pg, make_engine):
    engine, run, _, first, source = await _ready(pg, make_engine)
    dispatch = first.dispatch
    facts = await source(first)
    assert facts is not None
    with pg.connect() as connection:
        parent, workflow, correlation, namespace = connection.execute("""
            SELECT id,workflow_run_id,correlation_id,namespace FROM platform.operation_execution_assignments WHERE operation_id=%s
        """, (run.operation_id,)).fetchone()
        lease = DispatchLease(*connection.execute("""
            SELECT id,worker_run_id,evaluation_id,expires_at FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
        """, (dispatch.readiness_evaluation_id,)).fetchone())
        schema = connection.execute("""
            SELECT output_schema_id,output_schema_version,acceptance_schema FROM agents.worker_definition_versions WHERE id=%s
        """, (run.worker_definition_version_id,)).fetchone()
    start = uuid4()
    with pg.connect("ai_res_platform_api") as connection, connection.transaction():
        connection.execute("SELECT set_config('app.worker_native_start_request_id',%s,true)", (str(start),))
        connection.execute("SELECT set_config('app.worker_native_start_stamp','0',true)")
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,1)", (
            dispatch.assignment_id, run.operation_id, workflow, run.id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            namespace, f"worker-run-{run.id}", _DIGEST,
        )).fetchone() == (True,)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await start_worker_run(
            uow.session, lease, snapshot=facts.snapshot, checks=facts.checks, manager=facts.manager,
            output_contracts=WorkerOutputContracts({(schema[0], schema[1]): schema[2]}), lifetime=timedelta(minutes=2),
            authority_expires_at=facts.authority_expires_at, correlation_id=correlation,
            issuance=WorkerStartProof(dispatch.assignment_id, _DIGEST),
            worker_input=PrimaryWorkerInputForAdmission(dispatch, WorkerContracts.from_file(SCHEMA)),
        )
    return (create_session_factory(engine), WorkerTerminalTarget(run.operation_id, parent, workflow, run.id, dispatch.assignment_id),
            start, dispatch.readiness_evaluation_id)


@pytest.mark.parametrize("mode", ["failed", "timed_out", "early_timeout", "explicit_deadline", "open_reserve", "revoked", "newer", "result"])
async def test_terminal_reconciliation_rechecks_exact_native_facts_and_effects(world, engine_for, mode):  # noqa: F811
    factory, target, start, gate = await _started(world, engine_for)
    observed_at = utc_now() - timedelta(seconds=1)
    if mode == "explicit_deadline":
        deadline = observed_at + timedelta(milliseconds=10)
        with world.connect() as connection:
            connection.execute("UPDATE agents.worker_runs SET deadline_at=%s,row_version=row_version+1 WHERE id=%s", (deadline, target.worker_run_id))

    class Observer:
        calls = 0

        async def observe(self, request):
            self.calls += 1
            assert (request.dispatch.assignment_id, request.attempt, request.scheduled_event_id, request.start_request_id) == (
                target.worker_dispatch_id, 1, 20, start,
            )
            # This separate UoW must proceed while the observer is in progress.
            if mode == "open_reserve":
                with world.connect() as connection:
                    connection.execute("""
                        INSERT INTO execution.worker_budget_reservations(id,organization_id,project_id,worker_run_id,reserved_tokens,reserved_cost)
                        VALUES (%s,%s,%s,%s,10,0)
                    """, (uuid4(), ORG_A, PRJ_A, target.worker_run_id))
            elif mode == "revoked":
                with world.connect() as connection:
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s",
                                       (target.manager_assignment_id,))
            elif mode == "newer":
                with world.connect() as connection:
                    connection.execute("""
                        INSERT INTO platform.worker_activity_receipts(token_digest,assignment_id,workflow_run_id,namespace,
                            activity_id,scheduled_event_id,attempt,native_start_request_id,native_start_stamp)
                        VALUES (%s,%s,%s,%s,%s,20,2,%s,0)
                    """, (b"x" * 32, target.worker_dispatch_id, target.workflow_run_id, request.namespace,
                          f"worker-run-{target.worker_run_id}", uuid4()))
            elif mode == "result":
                with world.connect() as connection:
                    connection.execute("""
                        INSERT INTO agents.worker_results(id,organization_id,project_id,worker_run_id,contract_version,payload,payload_hash)
                        SELECT %s,w.organization_id,w.project_id,w.id,w.output_contract_version,'{}'::jsonb,sha256('{}'::bytea)
                        FROM agents.worker_runs w WHERE w.id=%s
                    """, (uuid4(), target.worker_run_id))
            result = (
                NativeWorkerTerminalOutcome.TIMED_OUT if mode in {"timed_out", "early_timeout", "explicit_deadline"}
                else NativeWorkerTerminalOutcome.FAILED
            )
            activity_deadline = observed_at + timedelta(milliseconds=10 if mode == "early_timeout" else -10)
            return NativeWorkerTerminalObservation(result, 21, 22, int(observed_at.timestamp() * 1000), int(activity_deadline.timestamp() * 1000))

    observer = Observer()
    assert not await reconcile_worker_activity(factory, observer, target, organization_id=ORG_A, project_id=PRJ_B)
    assert observer.calls == 0
    changed = mode in {"failed", "timed_out"}
    outcome = mode.upper() if changed else "RUNNING"
    assert await reconcile_worker_activity(factory, observer, target, organization_id=ORG_A, project_id=PRJ_A) == changed
    if changed:
        assert not await reconcile_worker_activity(factory, observer, target, organization_id=ORG_A, project_id=PRJ_A)
    if changed:
        policy = SyntheticReceiptPolicy()
        receipt = ManagerWorkerResultReceiptControl(factory, policy, timeout_seconds=3)
        command = AssignedWorkerResultReceiptCommand(
            target.operation_id, workflow_id_for(target.operation_id), target.workflow_run_id,
            PlatformAction.READ_WORKER_RESULT_RECEIPT, target.worker_run_id, target.worker_dispatch_id, gate,
        )
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, target.manager_assignment_id, uuid4(), utc_now() + timedelta(seconds=30))
        tenant = OperationRef(str(target.operation_id), str(ORG_A), str(PRJ_A))
        expected = {"operationId": str(target.operation_id), "workerRunId": str(target.worker_run_id)}
        assert await receipt.execute(credential, command, tenant) == expected | {"status": "WAITING"}
        opted_in = replace(command, include_terminal=True)
        assert await receipt.execute(credential, opted_in, tenant) == expected | {"status": "TERMINAL"}
        policy.mode = "revoked"
        with pytest.raises(ProblemError) as denied:
            await receipt.execute(credential, opted_in, tenant)
        assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert observer.calls == 1
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (target.worker_run_id,)).fetchone() == (outcome,)
        events = connection.execute("""
            SELECT e.event_id,e.to_status,o.event_id,a.action,o.envelope->'data'->'details'
            FROM agents.worker_run_events e
            JOIN audit.outbox_events o ON o.event_id=e.event_id
            JOIN audit.audit_events a ON a.object_id=e.worker_run_id AND a.details->>'workerRunEventId'=e.event_id::text
            WHERE e.worker_run_id=%s AND e.reason_code='WORKER_ACTIVITY_RECONCILED'
        """, (target.worker_run_id,)).fetchall()
        if changed:
            (eid, status, outbox_id, action, details), = events
            assert (status, outbox_id, action) == (outcome, eid, "WORKER_ACTIVITY_RECONCILED")
            if mode == "timed_out":
                assert details["reconciliationOutcome"] == "TIMED_OUT" and details["deadlineAt"]
            else:
                assert details["problemRef"] == {"code": details["failureCode"]} and details["retryPermitted"] is False
        else:
            assert events == []
        signature = 'platform.lock_worker_terminal_facts(uuid,uuid,uuid,uuid,uuid,uuid,uuid)'
        assert connection.execute("""
            SELECT has_function_privilege('ai_res_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE')
        """, (signature, signature, signature)).fetchone() == (True, False, False)

async def test_exact_qa_timeout_records_only_the_worker_run_outcome(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    async with env.execution.running():
        author_result, event = await _submit(world, env)
        prepared = await env.execution.process_submission(event)
        dispatch = prepared.dispatch
        assert dispatch is not None
        start = uuid4()
        await _start_signed_qa(world, env, dispatch, native_start=start)
        target = WorkerTerminalTarget(dispatch.operation_id, env.parent, env.workflow, dispatch.worker_run_id, dispatch.assignment_id)

        class Observer:
            async def observe(self, request):
                assert request.start_request_id == start and request.dispatch == dispatch
                past = int((utc_now() - timedelta(seconds=1)).timestamp() * 1000)
                return NativeWorkerTerminalObservation(NativeWorkerTerminalOutcome.TIMED_OUT, 41, 42, past, past)

        assert await reconcile_worker_activity(env.factory, Observer(), target, organization_id=ORG_A, project_id=PRJ_A)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (dispatch.worker_run_id,)).fetchone() == ("TIMED_OUT",)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (env.run.id,)).fetchone() == ("REVIEW_PENDING",)
        assert connection.execute("SELECT count(*) FROM governance.worker_review_findings WHERE reviewer_worker_run_id=%s",
                                  (dispatch.worker_run_id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_result_id=%s AND reviewer_worker_run_id=%s",
                                  (author_result, dispatch.worker_run_id)).fetchone() == (1,)
