"""A derived QA Run also rechecks the newest signed Manager readiness tuple."""

from datetime import timedelta
from uuid import uuid4

import pytest

from ai_res.application.readiness_dispatch import issue_dispatch_lease
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts

from .test_repositories import ORG_A, PRJ_A, _insert_plan_readiness_decision, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import _assigned_qa
from .test_worker_result_service import SCHEMA

pytestmark = pytest.mark.postgres


async def test_qa_lease_rechecks_newer_manager_denial(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    assigned = await _assigned_qa(world, api, WorkerContracts.from_file(SCHEMA), visible_result_reason=None)
    with world.connect() as connection:
        assignment, decision = connection.execute("""
            SELECT assignment_id,decision FROM governance.plan_worker_readiness_decisions WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (assigned.snapshot.operation_id,)).fetchone()
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await _insert_plan_readiness_decision(
            uow.session, assigned.snapshot.operation_id, assignment, assigned.workflow_run, assigned.snapshot.task.plan_item_id,
            decision | {"decisionId": str(uuid4()), "outcome": "NOT_READY"},
        )
    with pytest.raises(ProblemError) as error:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await issue_dispatch_lease(
                uow.session, assigned.lease.evaluation_id, snapshot=assigned.snapshot, checks=assigned.checks,
                manager=assigned.manager, output_contracts=assigned.outputs, lifetime=timedelta(minutes=2),
                authority_expires_at=assigned.expiry,
            )
    assert error.value.code is ErrorCode.VERSION_CONFLICT
