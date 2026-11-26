"""Durable, tenant-bound wake authorizations under the actual Backend roles."""

import asyncio
import json
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.api.platform_auth_control import register_native_auth_control
from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.application.native_auth_control import NativeAuthControl
from ai_res.application.plan_dispatch_wake import _deliver_page, publish_plan_dispatch_wake
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.db.session import create_session_factory
from ai_res.modules.iam.platform_credentials import (
    AuthControlAction,
    AuthControlCredentialIssuer,
    AuthControlRequest,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
)
from ai_res.worker_contracts import WorkerContracts

from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, world  # noqa: F401
from .test_worker_qa_input import SCHEMA, _assigned_qa, _register_native_qa_attempt

pytestmark = pytest.mark.postgres


async def test_signed_plan_dispatch_wake_requires_exact_staged_event_and_live_authority(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    platform = create_session_factory(engine_for("ai_res_platform_api"))
    contracts = WorkerContracts.from_file(SCHEMA)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=None)
    dispatch = assigned.dispatch
    recorded = []

    class Waker:
        namespace = "fixture"

        async def signal(self, operation_id, workflow_run_id, wake):
            # The record is already committed on a different connection.
            with world.connect() as connection:
                assert connection.execute("SELECT dispatch_id FROM platform.plan_dispatch_wakes WHERE id=%s", (wake.event_id,)).fetchone()
            recorded.append((operation_id, workflow_run_id, wake))
            if len(recorded) == 1:
                raise TimeoutError("fixture lost the accepted signal reply")

    waker = Waker()

    async def publish(*, dispatch_id=dispatch.assignment_id, org=ORG_A, project=PRJ_A, invalidate=False):
        return await publish_plan_dispatch_wake(
            factory, waker, organization_id=org, project_id=project, dispatch_id=dispatch_id, invalidate=invalidate,
        )

    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    key = Ed25519PrivateKey.generate()
    signing = AuthControlCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([], limits, auth_control_keys=[key.public_key()])
    audit = PlatformOperationControl(platform, failure_codes=frozenset())
    app = create_platform_v2_app(audit, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(app, NativeAuthControl(platform, audit), audit, verifier, max_bytes=4096, timeout_seconds=2)

    assert not await publish(org=ORG_B, project=PRJ_B)
    assert not await publish(invalidate=True)
    assert await _deliver_page(factory, waker, ORG_A, PRJ_A, None, 1) is None
    with world.connect() as connection:
        assert connection.execute("SELECT delivered_at FROM platform.plan_dispatch_wakes").fetchall() == [(None,)]
    assert await _deliver_page(factory, waker, ORG_A, PRJ_A, None, 1) is None
    assert recorded[0] == recorded[1]
    assert await publish() and len(recorded) == 2
    operation, workflow_run, ready = recorded[0]
    assert (operation, workflow_run) == (dispatch.operation_id, assigned.workflow_run)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        base = {"operationId": str(operation), "workflowRunId": str(workflow_run), "namespace": "fixture"}

        def signed(wake, **fields):
            value = base | {"eventId": wake.event_id, "invalidatedAssignmentId": wake.invalidated_assignment_id} | fields
            wire = AuthControlRequest(AuthControlAction.AUTHORIZE_PLAN_DISPATCH_WAKE, json.dumps(value).encode())
            authorization = signing.issue(wire, ttl=ttl)
            return wire.path, wire.body, {"Authorization": f"Bearer {authorization}"}

        async def post(request):
            path, body, headers = request
            return await client.post(path, content=body, headers=headers)

        request = signed(ready)
        assert (await post(request)).status_code == 204
        assert (await post(request)).status_code == 401
        assert (await post(signed(ready, workflowRunId=str(uuid4())))).status_code == 403
        assert (await post(signed(ready, eventId=str(uuid4())))).status_code == 403
        assert (await post(signed(ready, invalidatedAssignmentId=str(dispatch.assignment_id)))).status_code == 403
        with world.connect() as connection:
            connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (dispatch.run_grant_id,))
        assert (await post(signed(ready))).status_code == 403
        assert await publish(invalidate=True)
        assert await publish(invalidate=True)
        assert len(recorded) == 3
        stale = recorded[2][2]
        assert stale.event_id != ready.event_id and stale.invalidated_assignment_id == str(dispatch.assignment_id)
        assert (await post(signed(stale))).status_code == 204
        assert (await post(signed(stale, invalidatedAssignmentId=""))).status_code == 403

        with world.connect() as connection:
            connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE operation_id=%s", (operation,))
        assert not await publish(invalidate=True)
        assert (await post(signed(stale))).status_code == 403


@pytest.mark.parametrize("cause", ["issued_then_revoked", "task_changed", "definition_deprecated"])
async def test_plan_wake_requires_irreversible_staleness_and_excludes_issuance(world, engine_for, cause):  # noqa: F811
    api = engine_for("ai_res_api")
    assigned = await _assigned_qa(world, api, WorkerContracts.from_file(SCHEMA), visible_result_reason=None)
    run = assigned.dispatch.worker_run_id
    if cause == "issued_then_revoked":
        _register_native_qa_attempt(world, assigned, b"f" * 32, 1)
    with world.connect() as connection:
        if cause == "issued_then_revoked":
            connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (assigned.dispatch.run_grant_id,))
        elif cause == "task_changed":
            connection.execute("UPDATE work.tasks SET row_version=row_version+1 WHERE id=(SELECT task_id FROM agents.worker_runs WHERE id=%s)", (run,))
        else:
            connection.execute("""
                UPDATE agents.worker_definition_versions SET status='DEPRECATED'
                WHERE id=(SELECT worker_definition_version_id FROM agents.worker_runs WHERE id=%s)
            """, (run,))

    signals = []

    class Waker:
        namespace = "fixture"

        async def signal(self, *args):
            signals.append(args)

    dispatched = await publish_plan_dispatch_wake(
        create_session_factory(api), Waker(), organization_id=ORG_A, project_id=PRJ_A,
        dispatch_id=assigned.dispatch.assignment_id, invalidate=True,
    )
    assert dispatched is (cause != "issued_then_revoked")
    assert bool(signals) is dispatched


async def test_plan_wake_waits_for_a_concurrent_issuance_and_skips_it(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    assigned = await _assigned_qa(world, api, WorkerContracts.from_file(SCHEMA), visible_result_reason=None)
    dispatch = assigned.dispatch

    class Waker:
        namespace = "fixture"

        async def signal(self, *args):
            pytest.fail("The newly issued Activity must not receive a ready wake")

    with world.connect("ai_res_platform_api", autocommit=False) as native:
        assert native.execute("""
            SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'fixture',%s,%s,20,1)
        """, (dispatch.assignment_id, dispatch.operation_id, assigned.workflow_run, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, f"worker-run-{dispatch.worker_run_id}", b"p" * 32)).fetchone() == (True,)
        pending = asyncio.create_task(publish_plan_dispatch_wake(
            create_session_factory(api), Waker(), organization_id=ORG_A, project_id=PRJ_A,
            dispatch_id=dispatch.assignment_id, invalidate=False,
        ))
        try:
            async with asyncio.timeout(10):
                while True:
                    with world.connect() as observer:
                        waiting = observer.execute("""
                            SELECT EXISTS (
                                SELECT 1 FROM pg_stat_activity WHERE datname=current_database()
                                  AND wait_event_type='Lock' AND query LIKE '%%platform.stage_plan_dispatch_wake(%%'
                            )
                        """).fetchone() == (True,)
                    if waiting:
                        break
                    await asyncio.sleep(0.02)
        finally:
            native.commit()
        assert not await asyncio.wait_for(pending, timeout=5)
