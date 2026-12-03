# ruff: noqa: E501, S608  -- fixed literal SQL in test fixtures
"""S05 slice E: repositories + Unit of Work under the real runtime roles (api, outbox dispatcher, event consumer).

Covers the stage-level negative tests: projection+event+outbox atomicity, stale CAS, forged ids, parallel sequence allocation through the repository,
rework after a terminal Operation (new Operation + Task + WorkerRun), Gate refusal, dispatcher ordering/lease/quarantine, inbox dedupe, idempotency races.
"""
import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from psycopg.errors import LockNotAvailable
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_res.application.plan_dispatch_wake import _deliver_page
from ai_res.application.plan_execution import create_approved_task, prepare_plan_execution
from ai_res.application.readiness import record_current_evaluation
from ai_res.application.readiness_dispatch import WorkerStartProof, issue_dispatch_lease, start_worker_run
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_dispatch import (
    WorkerGrantScope,
    authorize_worker_grant,
    prepare_worker_dispatch,
    record_plan_worker_dispatch,
    record_worker_grant,
)
from ai_res.application.worker_input_policy import worker_context_resources
from ai_res.application.worker_result_input_scope import PrimaryWorkerInputForAdmission, WorkerInputForAdmission
from ai_res.application.worker_rework import materialize_rework_run
from ai_res.db.cas import canonical_json
from ai_res.db.engine import create_runtime_engine
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.llm.budget import Budget
from ai_res.llm.errors import BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.events.aggregate_events import EventSpec, append_event
from ai_res.modules.events.contract import EventContract
from ai_res.modules.events.envelope import DOMAIN_DESTINATION, EventRef, build_envelope
from ai_res.modules.events.inbox_repository import Delivery, InboxRepository
from ai_res.modules.events.outbox_repository import OutboxRepository
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.idempotency.repository import IdempotencyOutcome, IdempotencyRepository
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OPERATION_KIND, NewOperation, OperationRepository, OperationRow
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import GateEventScope, NewCheck, NewEvaluation, ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment, SemanticOutcome, TaskRevision
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_runs.repository import WORKER_RUN_KIND, NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import CONTRACT_VERSION, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.clock import utc_now
from ai_res.platform.concurrency import AggregateVersionConflict
from ai_res.platform.config import load_settings
from ai_res.platform.ports import Effect, PolicyDecision, Principal
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts
from tests.unit.test_worker_contracts import SCHEMA
from tests.unit.test_worker_contracts import envelope as sample_worker_envelope

from .conftest import Pg, seed_worker_definition_version

pytestmark = pytest.mark.postgres
ORG_A, ORG_B, PRJ_A, PRJ_B = uuid4(), uuid4(), uuid4(), uuid4()
H = b"\x07" * 32


def spec(etype: str = "operation.accepted", dests: tuple[str, ...] = ("internal",), **kw: Any) -> EventSpec:
    kw.setdefault("schema_version", 1)
    kw.setdefault("actor_type", "SYSTEM")
    return EventSpec(event_type=etype, correlation_id=uuid4(), destinations=dests, **kw)


def new_operation(org: UUID = ORG_A, prj: UUID = PRJ_A, **kw: Any) -> NewOperation:
    return NewOperation(id=uuid4(), organization_id=org, project_id=prj, operation_type="PLAN_EXECUTION", initiator_type="USER", idempotency_scope="scope",
                        request_fingerprint=H, completion_policy_version="wip-1", completion_policy_snapshot={"mode": "all"}, correlation_id=uuid4(), **kw)


@pytest.fixture
def world(migrated: Pg) -> Pg:
    with migrated.connect() as c:
        for org in (ORG_A, ORG_B):
            c.execute("INSERT INTO organization.organizations (id, name) VALUES (%s, 'o')", [org])
        for prj, org in ((PRJ_A, ORG_A), (PRJ_B, ORG_B)):
            c.execute("INSERT INTO project.projects (id, organization_id, name, project_type) VALUES (%s,%s,'p','GREENFIELD')", [prj, org])
        seed_worker_definition_version(c, vid=WDV, acceptance_schema={"type": "object"})
    return migrated


@pytest.fixture
async def engine_for(world: Pg, tmp_path: Path) -> AsyncIterator[Callable[[str], AsyncEngine]]:
    created: list[AsyncEngine] = []

    def make(role: str) -> AsyncEngine:
        pw = tmp_path / f"{role}_pw"
        pw.write_text(world.passwords[role])
        settings = load_settings({"AI_RES_ENVIRONMENT": "test", "AI_RES_DB_HOST": world.host, "AI_RES_DB_PORT": str(world.port), "AI_RES_DB_USER": role,
                                  "AI_RES_DB_PASSWORD_FILE": str(pw), "AI_RES_DB_SSLMODE": "disable", "AI_RES_DB_APPLICATION_NAME": f"test-{role}", "AI_RES_DB_POOL_SIZE": "12"})
        eng = create_runtime_engine(settings)
        created.append(eng)
        return eng

    yield make
    for eng in created:
        await eng.dispose()


def tenant_uow(engine: AsyncEngine) -> UnitOfWork:
    return UnitOfWork(create_session_factory(engine))


NEXT_LEGAL = {"ACCEPTED": "QUEUED", "QUEUED": "RUNNING", "RUNNING": "RETRYING", "RETRYING": "RUNNING"}


async def count(world: Pg, sql: str, *args: Any) -> int:
    with world.connect() as c:
        return int(c.execute(sql, list(args)).fetchone()[0])  # type: ignore[index]


async def test_operation_create_and_transition_write_projection_events_and_outbox_together(world: Pg, engine_for):
    api = engine_for("ai_res_api")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        row, first = await repo.create(new_operation(), spec(dests=("internal", "audit-sink")))
        assert (row.status, row.row_version, row.last_event_sequence, first.aggregate_sequence) == ("ACCEPTED", 2, 1, 1)
        second = await repo.transition(row, "FAILED", spec("operation.failed", from_status="ACCEPTED", to_status="FAILED"))
        assert (second.aggregate_sequence, second.row_version) == (2, 3)
    with world.connect() as c:
        assert c.execute("SELECT status, last_event_sequence, row_version, completed_at IS NOT NULL FROM operations.operations WHERE id=%s", [row.id]).fetchone() == ("FAILED", 2, 3, True)
        assert [r[0] for r in c.execute("SELECT aggregate_sequence FROM operations.operation_events WHERE operation_id=%s ORDER BY 1", [row.id])] == [1, 2]
        out = c.execute("SELECT destination, aggregate_sequence, envelope FROM audit.outbox_events WHERE aggregate_id=%s ORDER BY aggregate_sequence, destination", [row.id]).fetchall()
    assert [(d, s) for d, s, _ in out] == [("audit-sink", 1), ("internal", 1), ("internal", 2)]
    env = out[-1][2]
    # AsyncAPI v1.6 canonical message: exactly the nine CloudEvents attributes, everything else inside `data` (G-56 option A)
    assert set(env) == {"specversion", "id", "source", "type", "subject", "time", "datacontenttype", "dataschema", "data"}
    assert env["specversion"] == "1.0" and env["type"] == "com.aires.operation.failed.v1" and env["id"] == str(second.event_id)
    assert env["source"] == "urn:aires:operations" and env["subject"] == f"operations/{row.id}" and env["dataschema"].endswith("com.aires.operation.failed.v1")
    data = env["data"]
    assert (data["aggregateType"], data["aggregateSequence"], data["aggregateVersion"], data["operationId"], data["aggregateId"]) == ("OPERATION", 2, 3, str(row.id), str(row.id))
    assert (data["organizationId"], data["projectId"], data["eventId"], data["transition"]) == (str(ORG_A), str(PRJ_A), str(second.event_id), {"from": "ACCEPTED", "to": "FAILED"})
    assert "eventType" not in data and data["actor"] == {"type": "SYSTEM"}


async def test_failure_after_the_writes_rolls_back_projection_event_and_outbox(world: Pg, engine_for):
    op = new_operation()
    with pytest.raises(RuntimeError, match="boom"):
        async with tenant_uow(engine_for("ai_res_api")) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await OperationRepository(uow.session).create(op, spec())
            raise RuntimeError("boom")  # e.g. the Temporal start request failing is NOT inside the UoW, but any later step may fail
    assert [await count(world, f"SELECT count(*) FROM {t} WHERE {c} = %s", op.id) for t, c in
            (("operations.operations", "id"), ("operations.operation_events", "operation_id"), ("audit.outbox_events", "aggregate_id"))] == [0, 0, 0]


async def test_stale_version_missing_and_foreign_ids_never_write_and_do_not_leak(world: Pg, engine_for):
    api = engine_for("ai_res_api")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        foreign_row, _ = await OperationRepository(uow.session).create(new_operation(ORG_B, PRJ_B), spec())
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        mine, _ = await repo.create(new_operation(), spec())
        await repo.transition(mine, "QUEUED", spec("operation.started"))
        with pytest.raises(AggregateVersionConflict):  # `mine` is stale now
            await repo.transition(mine, "QUEUED", spec("operation.queued"))
    forged = OperationRow(foreign_row.id, ORG_A, PRJ_A, "PLAN_EXECUTION", "ACCEPTED", foreign_row.row_version, 0, None)
    missing = OperationRow(uuid4(), ORG_A, PRJ_A, "PLAN_EXECUTION", "ACCEPTED", 1, 0, None)
    problems = []
    for row in (forged, missing):  # another tenant's operation looks exactly like a missing one
        with pytest.raises(ProblemError) as exc:
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await OperationRepository(uow.session).transition(row, "QUEUED", spec("operation.started"))
        problems.append((exc.value.code, str(exc.value)))
    assert problems[0] == problems[1] and problems[0][0] == ErrorCode.RESOURCE_NOT_FOUND
    assert await count(world, "SELECT last_event_sequence FROM operations.operations WHERE id=%s", foreign_row.id) == 1  # untouched
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assert await OperationRepository(uow.session).get(foreign_row.id) is None


async def test_creating_in_a_foreign_scope_is_refused_by_rls(world: Pg, engine_for):
    with pytest.raises(DBAPIError):
        async with tenant_uow(engine_for("ai_res_api")) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await OperationRepository(uow.session).create(new_operation(ORG_B, PRJ_B), spec())


async def test_event_payload_destinations_and_columns_are_validated_before_any_sql(world: Pg, engine_for):
    async with tenant_uow(engine_for("ai_res_api")) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        row, _ = await repo.create(new_operation(), spec())
        for bad in (spec(data={"nested": {"api_token": "x"}}), spec(data={"items": [{"password": "x"}]}), spec(dests=()), spec(dests=("a", "a")), spec(dests=("",)),
                    spec("operation.nonsense"), spec("worker_run.started"), spec(schema_version=2), spec(actor_type="WORKER_RUN"), spec(actor_type="")):
            with pytest.raises(ValueError):
                await repo.transition(row, "QUEUED", bad)
        with pytest.raises(ValueError, match="not updatable"):
            await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id, expected_version=row.row_version,
                               spec=spec(), changes={"organization_id": ORG_B})
        with pytest.raises(ValueError, match="not updatable"):  # an injection-shaped column name is data, not SQL
            await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id, expected_version=row.row_version,
                               spec=spec(), changes={"status = 'X', row_version": 1})
        assert (await repo.get(row.id)).row_version == row.row_version  # type: ignore[union-attr]


async def test_persist_012_parallel_transitions_through_the_repository_have_no_gap_or_duplicate(world: Pg, engine_for):
    api = engine_for("ai_res_api")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        row, _ = await OperationRepository(uow.session).create(new_operation(), spec())

    async def worker() -> int:
        done = 0
        while done < 4:
            try:
                async with tenant_uow(api) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    repo = OperationRepository(uow.session)
                    cur = await repo.get(row.id)
                    assert cur is not None
                    await repo.transition(cur, NEXT_LEGAL[cur.status], spec("operation.progress_updated"))  # ACCEPTED->QUEUED->RUNNING->RETRYING->RUNNING...
                done += 1
            except AggregateVersionConflict:
                await asyncio.sleep(0)  # lost the CAS race: reload and retry the whole use case
        return done

    assert sum(await asyncio.gather(*(worker() for _ in range(6)))) == 24
    with world.connect() as c:
        assert [r[0] for r in c.execute("SELECT aggregate_sequence FROM operations.operation_events WHERE operation_id=%s ORDER BY 1", [row.id])] == list(range(1, 26))
        assert c.execute("SELECT last_event_sequence, row_version FROM operations.operations WHERE id=%s", [row.id]).fetchone() == (25, 26)


# an evaluation is computed for the run's own versions (the start guard rejects a stale one), so runs and evaluations share these
WDV, CPV = uuid4(), uuid4()


def evaluation(run_id: UUID, outcome: str = "READY", number: int = 1) -> NewEvaluation:
    return NewEvaluation(worker_run_id=run_id, evaluation_number=number, evaluation_status="COMPLETED", gate_outcome=outcome, snapshot_hash=H, task_version=1,
                         worker_definition_version_id=WDV, context_package_version_id=CPV, ruleset_version="r1", policy_engine_version="p1",
                         grant_snapshot_ref={}, tool_allowlist_snapshot=[], output_contract_version="out-1", budget_profile_version="b1", dependency_snapshot={},
                         evaluator_version="e1", evaluated_at=utc_now())


async def seed_dispatch_evidence(
    session, ev: NewEvaluation, checks: list[NewCheck], *, output_hash: bytes = H, expires_at: datetime | None = None,
) -> UUID:
    """Fixture for tests whose scope starts after dispatch admission."""
    eid = await ReadinessRepository(session).record(replace(ev, output_contract_hash=output_hash), checks)
    lease_id = uuid4()
    await session.execute(text(
        "INSERT INTO execution.readiness_dispatch_leases(id,worker_run_id,evaluation_id,snapshot_hash,issued_at,expires_at) "
        "VALUES (:id,:run,:ev,:hash,now(),coalesce(:expiry,now()+interval '1 hour'))"),
        {"id": lease_id, "run": ev.worker_run_id, "ev": eid, "hash": ev.snapshot_hash, "expiry": expires_at})
    await session.execute(text("SELECT set_config('app.revalidated_worker_dispatch_lease', :lease, true)"), {"lease": str(lease_id)})
    return eid


async def _source_rework_decision(world, api):
    from .test_worker_result_service import started_run, store_worker_result, valid_result
    from .test_worker_reviews import qa_review_for_rework

    source = await started_run(api)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), source, valid_result(source))
        runs = WorkerRunRepository(uow.session)
        await runs.transition(source, "RESULT_SUBMITTED", spec("worker_run.result_submitted"), result_ref={"id": str(result)})
        for status, event_type in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
            current = await runs.get(source.id)
            assert current is not None
            await runs.transition(current, status, spec(event_type))
        current = await runs.get(source.id)
        assert current is not None
        review = await qa_review_for_rework(world, uow.session, current, result, with_findings=True, context_number=2)
        decision = await runs.transition(current, "REWORK_REQUIRED", spec(
            "worker_run.rework_required", actor_type="MANAGER", actor_id=uuid4(), from_status="REVIEW_PENDING", to_status="REWORK_REQUIRED",
            data={"reviewId": str(review), "derivedRunRequired": True, "reworkReasonCodes": ["MISSING_ACCEPTANCE_EVIDENCE"]},
        ))
    return source, decision.event_id, result


async def _insert_plan_readiness_decision(session, operation, assignment, workflow_run, item, decision, *, policy="p1"):
    await session.execute(text("""
        INSERT INTO governance.plan_worker_readiness_decisions(organization_id,project_id,id,operation_id,assignment_id,
            workflow_run_id,plan_item_id,decision,policy_version)
        VALUES (:org,:project,:id,:operation,:assignment,:workflow,:item,CAST(:decision AS jsonb),:policy)
    """), {"org": ORG_A, "project": PRJ_A, "id": UUID(decision["decisionId"]), "operation": operation, "assignment": assignment,
           "workflow": workflow_run, "item": item, "decision": canonical_json(decision), "policy": policy})


async def _record_plan_wait_fixture(session, operation_id, assignment, *, other_wait):
    correlation = await session.scalar(text("""
        SELECT correlation_id FROM platform.operation_execution_assignments WHERE id=:assignment
    """), {"assignment": assignment})
    operations = OperationRepository(session)

    async def wait(reason):
        operation = await operations.get(operation_id)
        await operations.transition(operation, "WAITING_FOR_DEPENDENCY", EventSpec(
            "operation.waiting_for_dependency", 1, "MANAGER", correlation, (DOMAIN_DESTINATION,),
            reason_code=reason, from_status="RUNNING", to_status="WAITING_FOR_DEPENDENCY",
        ))

    await wait("PLAN_TASKS_MATERIALIZED")
    if other_wait:
        operation = await operations.get(operation_id)
        await operations.transition(operation, "RUNNING", spec(
            "operation.resumed", from_status="WAITING_FOR_DEPENDENCY", to_status="RUNNING",
        ))
        await wait("EXTERNAL_DEPENDENCY")


async def _assert_plan_resume(pg, engine_for, operation, assignment, workflow_run, evaluation, dispatch):
    with pg.connect() as connection:
        status, = connection.execute("SELECT status FROM operations.operations WHERE id=%s", (operation,)).fetchone()
        events = connection.execute("""
            SELECT envelope FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='operation.resumed'
        """, (operation,)).fetchall()
        audits, = connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='PLAN_EXECUTION_RESUMED'
        """, (operation,)).fetchone()
        if dispatch is None:
            assert (status, events, audits) == ("WAITING_FOR_DEPENDENCY", [], 0)
            return
        assert status == "RUNNING" and audits == 1
        [(envelope,)] = events
        cause, correlation = connection.execute("""
            SELECT event_id,correlation_id FROM execution.readiness_evaluation_events
            WHERE evaluation_id=%s AND event_type='readiness_evaluation.completed'
        """, (evaluation,)).fetchone()
        assert envelope["data"]["causationId"] == str(cause)
        assert envelope["data"]["correlationId"] == str(correlation)
        assert envelope["data"]["transition"] == {"from": "WAITING_FOR_DEPENDENCY", "to": "RUNNING"}
        assert envelope["data"]["details"] == {"resumeReason": "WORKER_DISPATCH_READY", "resumedBy": "API"}
    EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml").check(envelope)
    await _assert_plan_dispatch_http(engine_for, operation, assignment, workflow_run, dispatch)


async def _assert_waiting_plan_budget(pg, factory, ledger, scope, assignment, limit, monkeypatch):
    with pytest.raises(BudgetNotEstablished):
        await ledger.establish(limit)
    with pytest.raises(BudgetNotEstablished):
        await ledger.establish(limit, waiting_plan_assignment_id=uuid4())
    for denied in (
        replace(scope, budget_profile_version="different-budget"),
        replace(scope, grant_id=uuid4()),
        replace(scope, organization_id=ORG_B, project_id=PRJ_B),
    ):
        with pytest.raises(BudgetNotEstablished):
            await PostgresWorkerBudgetLedger(factory, denied).establish(limit, waiting_plan_assignment_id=assignment)

    async def unavailable_audit(*_args):
        raise RuntimeError("fixture budget audit unavailable")

    with monkeypatch.context() as fails:
        fails.setattr(SqlAuditWriter, "write", unavailable_audit)
        with pytest.raises(RuntimeError, match="fixture budget audit unavailable"):
            await ledger.establish(limit, waiting_plan_assignment_id=assignment)
    assert await count(pg, "SELECT count(*) FROM execution.worker_run_budgets WHERE worker_run_id=%s", scope.worker_run_id) == 0

    await asyncio.gather(*(ledger.establish(limit, waiting_plan_assignment_id=assignment) for _ in range(2)))
    with pytest.raises(BudgetUnenforceable):
        await ledger.establish(replace(limit, max_total_tokens=6000), waiting_plan_assignment_id=assignment)
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(scope.key, tokens=1, cost=Decimal("0.01"), currency="USD")
    assert await count(pg, "SELECT count(*) FROM execution.worker_budget_reservations WHERE worker_run_id=%s", scope.worker_run_id) == 0
    assert await count(pg, "SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_RUN_BUDGET_ESTABLISHED'", scope.worker_run_id) == 1


@pytest.mark.parametrize(("outcome", "terminal", "invalid_input", "workflow_major"), [
    ("READY", "completed", None, None), ("BLOCKED", "blocked", None, None), (None, "evaluator_error", None, None),
    ("READY", "completed", "context", None), ("READY", "completed", "plan", None), ("READY", "completed", "task", None),
    ("READY", "completed", "dependency", None), ("READY", "completed", None, CONTRACT_VERSION),
    ("READY", "completed", None, PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", None, PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "manager_not_ready", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "resume_ready", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_blocked", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_dependency_pending", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_dependency_missing", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_dependency_na", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_missing_policy", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_task_drift", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_worker_retired", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_worker_wire_mismatch", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_worker_empty_schema", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_context_scope", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_context_evidence", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_source_archive", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_context_acl_missing", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_revoked", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_expired", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_wrong_policy", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_wrong_ref", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_no_read_action", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_grant_extra_resource", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "resume_budget_missing", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_budget_wrong_profile", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_budget_other_grant", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_retry_ready", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_retry_blocked", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("BLOCKED", "blocked", "resume_retry_grant_revoked", PLAN_WORKFLOW_CONTRACT_VERSION),
    (None, "evaluator_error", "resume_error", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "resume_other_wait", PLAN_WORKFLOW_CONTRACT_VERSION),
    (None, "evaluator_error", None, PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_revoked", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_expired", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_id", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_hash", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_snapshot", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_unbound", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_policy", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "grant_action", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "budget_missing", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "budget_profile", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "semantic_evidence", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "newer_manager_decision", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "missing_signed_manager", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "legacy_gate", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "http_first", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "http_rework", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "primary_missing_methods", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "primary_invalid_method", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "primary_wrong_criterion", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "primary_task_drift", PLAN_WORKFLOW_CONTRACT_VERSION),
    ("READY", "completed", "primary_grant_tools", PLAN_WORKFLOW_CONTRACT_VERSION),
])
async def test_readiness_evaluation_and_canonical_events_commit_together(
    world: Pg, engine_for, monkeypatch, outcome, terminal, invalid_input, workflow_major,
):
    api = engine_for("ai_res_api")
    native = workflow_major == PLAN_WORKFLOW_CONTRACT_VERSION
    resumes_plan = invalid_input is not None and invalid_input.startswith("resume_")
    http_first = invalid_input in {"http_first", "http_rework"}
    rework = await _source_rework_decision(world, api) if invalid_input == "http_rework" else None
    primary_failure = invalid_input is not None and invalid_input.startswith("primary_")
    primary_model_id = None
    workflow_run = uuid4()
    definition_id = WDV
    reviewer, requirement, requirement_version = uuid4(), uuid4(), uuid4()
    with world.connect() as connection, connection.transaction():
        if invalid_input == "resume_worker_empty_schema":
            definition_id = seed_worker_definition_version(connection, version="wd-empty-acceptance")
        if native and (invalid_input is None or http_first) and outcome == "READY":
            from .test_model_registry import add_profile, approve

            primary_model_id = add_profile(
                connection, key="primary-input-replay", egress="LOCAL",
                cost_currency="USD", cost_input_per_million=1, cost_output_per_million=2,
            )
            approve(connection, primary_model_id)
        connection.execute(
            "INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name) VALUES (%s,%s,%s,%s,'Reviewer')",
            [reviewer, ORG_A, f"{reviewer}@example.test", f"{reviewer}@example.test"],
        )
        connection.execute(
            "INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number) VALUES (%s,%s,%s,1,1)",
            [requirement, ORG_A, PRJ_A],
        )
        connection.execute(
            "INSERT INTO requirements.requirement_versions(id,organization_id,project_id,requirement_id,version_number,requirement_type,statement,author_type) "
            "VALUES (%s,%s,%s,%s,1,'FR','Test evidence','USER')",
            [requirement_version, ORG_A, PRJ_A, requirement],
        )
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        tasks = TaskRepository(uow.session)
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "epic", "ACTIVE"))
        predecessor, item = uuid4(), uuid4()
        plans = PlanVersionRepository(uow.session)
        plan_spec = PlanSnapshot(
            goal="Analyse evidence", scope="Use the approved task evidence.", entries=(predecessor,), items=(
                PlanItemSpec(id=predecessor, title="Prepare", task_type="ANALYSIS", acceptance_criteria=("evidence",)),
                PlanItemSpec(id=item, title="Analyse", description="Compare the pinned versions.", task_type="ANALYSIS",
                             predecessors=(predecessor,), acceptance_criteria=("result",)),
            ),
        )
        plan_version, plan_hash = await plans.propose(ORG_A, PRJ_A, epic, plan_spec)
        approval = await plans.decide(
            ORG_A, PRJ_A, plan_version, plan_hash,
            Principal(user_id=str(reviewer), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + timedelta(minutes=2)),
            PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version="test"),
            decision="APPROVE", approved=frozenset({predecessor, item}), comment=None,
        )
        if workflow_major is not None:
            register = OperationAssignments.register

            async def register_legacy_plan(worker_assignments, operation_id, *, actions, **kwargs):
                return await register(
                    worker_assignments, operation_id, actions=actions - {PlatformAction.RECORD_WORKER_READINESS}, **kwargs,
                )

            with monkeypatch.context() as legacy:
                if native and not resumes_plan and invalid_input not in {None, "manager_not_ready", "http_first", "newer_manager_decision", "missing_signed_manager"}:
                    legacy.setattr(OperationAssignments, "register", register_legacy_plan)
                operation_id = await prepare_plan_execution(
                    uow.session, ORG_A, PRJ_A, plan_version, approval, uuid4(),
                    dispatch_namespace="gate-fixture", workflow_contract_version=workflow_major,
                )
            assignment = await uow.session.scalar(text("""
                UPDATE platform.operation_execution_assignments SET start_admitted=true
                WHERE operation_id=:operation RETURNING id
            """), {"operation": operation_id})
            assert await OperationAssignments(uow.session).bind_run(assignment, operation_id, workflow_run)
        else:
            operation_id = await prepare_plan_execution(uow.session, ORG_A, PRJ_A, plan_version, approval, uuid4())
        ops = OperationRepository(uow.session)
        op = await ops.get(operation_id)
        assert op is not None
        await ops.transition(op, "QUEUED", spec("operation.queued"))
        queued = await ops.get(op.id)
        assert queued is not None
        await ops.transition(queued, "RUNNING", spec("operation.started"))
        predecessor_task = await tasks.get_task(await create_approved_task(uow.session, op.id, predecessor))
        assert predecessor_task is not None
        if invalid_input not in {"dependency", "resume_dependency_pending", "resume_retry_ready", "resume_retry_blocked"}:
            await tasks.update_task(predecessor_task.id, predecessor_task.row_version, status="COMPLETED")
        if rework is None:
            task = await tasks.get_task(await create_approved_task(uow.session, op.id, item))
        else:
            source, _, _ = rework
            task = await tasks.create_task(NewTask(
                ORG_A, PRJ_A, op.id, epic, "ANALYSIS", "Analyse", "PROPOSED", "MANAGER",
                description="Compare the pinned versions.", acceptance_criteria=("result",), derived_from_task_id=source.task_id,
            ))
            await tasks.add_dependency(ORG_A, PRJ_A, task.id, predecessor_task.id)
            await uow.session.execute(text("""
                INSERT INTO work.plan_item_tasks(organization_id,project_id,operation_id,item_id,task_id)
                VALUES (:org,:project,:operation,:item,:task)
            """), {"org": ORG_A, "project": PRJ_A, "operation": op.id, "item": item, "task": task.id})
        assert task is not None
        if invalid_input != "task":
            changes = {"title": "Change after approval"} if invalid_input in {"primary_task_drift", "resume_task_drift"} else {}
            await tasks.update_task(task.id, task.row_version, status="READY", **changes)
            task = await tasks.get_task(task.id)
            assert task is not None
        metadata = await RequirementVersionMetadataReader(uow.session).resolve(requirement_version, ORG_A, PRJ_A)
        manifest = ContextManifest(ORG_A, PRJ_A, (
            ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, requirement_version), metadata.object_id,
                        metadata.version_number, metadata.content_digest),
        ))
        contexts = ContextRepository(uow.session)
        if invalid_input == "resume_context_scope":
            bound = {"package": uuid4(), "version": uuid4(), "item": uuid4(), "org": ORG_A, "project": PRJ_A,
                     "task": predecessor_task.id, "digest": bytes.fromhex(manifest.content_hash),
                     "manifest": canonical_json(manifest.to_dict()), "requirement": requirement_version}
            await uow.session.execute(text("""
                INSERT INTO context.context_packages(id,organization_id,project_id,task_id,name,current_version_id,last_version_number)
                VALUES (:package,:org,:project,:task,'Different Task context',:version,1)
            """), bound)
            await uow.session.execute(text("""
                INSERT INTO context.context_package_versions(id,organization_id,project_id,context_package_id,version_number,
                    item_count,content_digest,builder_manifest)
                VALUES (:version,:org,:project,:package,1,1,:digest,CAST(:manifest AS jsonb))
            """), bound)
            await uow.session.execute(text("""
                INSERT INTO context.context_package_items(id,organization_id,project_id,context_package_version_id,item_kind,
                    requirement_version_id,inclusion_role)
                VALUES (:item,:org,:project,:version,'REQUIREMENT_VERSION',:requirement,'PRIMARY')
            """), bound)
            context = await contexts.load(ORG_A, PRJ_A, bound["version"])
        else:
            context = await contexts.save(manifest, reviewer, package_id=None, expected_version=None)
        runs = WorkerRunRepository(uow.session)
        input_contract = "1.0" if invalid_input == "resume_worker_wire_mismatch" else "1.1"
        candidate = NewWorkerRun(ORG_A, PRJ_A, op.id, task.id, definition_id, context.version_id, input_contract, "1.1")
        if rework is None:
            run, _ = await runs.create(candidate, spec("worker_run.created"))
        else:
            source, decision, _ = rework
            candidate = replace(candidate, derived_from_worker_run_id=source.id, derivation_reason="REWORK")
            run = await runs.get(await materialize_rework_run(uow.session, decision_event_id=decision, candidate=candidate))
            assert run is not None
        await runs.transition(run, "PREPARING", spec("worker_run.preparation_started"))
        preparing = await runs.get(run.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        scope = GateEventScope(organization_id=ORG_A, project_id=PRJ_A, operation_id=op.id, task_id=task.id, correlation_id=uuid4())
    if invalid_input == "resume_dependency_missing":
        # Simulate incomplete historical materialization under the fixture owner.
        with world.connect() as connection:
            connection.execute("DELETE FROM work.task_dependencies WHERE task_id=%s", (task.id,))
    digest = H.hex()
    output_contracts = WorkerOutputContracts({("test.output", "1"): {"type": "object"}})
    output_hash = output_contracts.fingerprint(OutputContractRef(definition_id, "1.1", "test.output", "1"))
    assert output_hash is not None
    manager_id = uuid4()
    snapshot = GateSnapshot(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=op.id, worker_run_id=run.id,
        task=TaskRevision(task_id=task.id, task_version=task.row_version, plan_version_id=plan_version, plan_item_id=item,
                          plan_hash=H.hex() if invalid_input == "plan" else plan_hash.hex(),
                          context_package_version_id=context.version_id,
                          context_manifest_hash=H.hex() if invalid_input == "context" else context.content_hash),
        definition_version_id=definition_id, policy_engine_version="p1", ruleset_hash=digest, grant_set_hash=digest, tool_registry_hash=digest,
        tool_allowlist_hash=digest, output_contract_hash=output_hash.hex(), budget_profile_hash=digest, dependency_hash=digest, runtime_profile_hash=digest,
        manager_assessment_id=manager_id, semantic_policy_version="mvp-1",
    )
    manager = ManagerAssessment(id=manager_id, organization_id=ORG_A, project_id=PRJ_A, worker_run_id=run.id, task=snapshot.task,
                                policy_version="mvp-1", outcome=SemanticOutcome.READY,
                                evidence_refs=(uuid4() if invalid_input in {"semantic_evidence", "resume_context_evidence"} else requirement_version,))
    requested = utc_now()
    ev = replace(evaluation(run.id, outcome or "READY"), output_contract_version="1.1", task_version=task.row_version,
                 plan_version_id=plan_version, context_package_version_id=context.version_id, worker_definition_version_id=definition_id)
    expiry = utc_now() + (timedelta(seconds=4) if invalid_input == "grant_expired" else timedelta(minutes=2))
    if native:
        class FixturePolicy:
            async def decide(self, request):
                assert request.resource_id == str(run.id)
                version = "p2" if invalid_input in {"grant_policy", "resume_grant_wrong_policy"} else "p1"
                return PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version=version)

        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            waiting = await WorkerRunRepository(uow.session).get(run.id)
        assert waiting is not None
        resources = worker_context_resources(context)
        if invalid_input == "resume_grant_extra_resource":
            resources = (*resources, f"v1:REQUIREMENT_VERSION:{uuid4()}")
        grant_scope = WorkerGrantScope.model_validate({
            "actions": ["worker_run.store_result" if invalid_input in {"grant_action", "resume_grant_no_read_action"} else "worker_run.read_input"],
            "resources": resources, "tools": ["fixture.tool"] if invalid_input == "primary_grant_tools" else [],
            "modelProfileId": str(primary_model_id or uuid4()),
            "classification": "INTERNAL", "egressPolicy": "LOCAL" if primary_model_id is not None else "fixture", "budgetProfileVersion": "b1",
        })
        authorized = await authorize_worker_grant(FixturePolicy(), waiting, grant_scope, expires_at=expiry, timeout_seconds=1)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            grant = await record_worker_grant(uow.session, authorized, correlation_id=scope.correlation_id)
            if resumes_plan:
                await _record_plan_wait_fixture(uow.session, op.id, assignment, other_wait=invalid_input == "resume_other_wait")
        budget_scope = WorkerBudgetScope(ORG_A, PRJ_A, op.id, run.id, grant.id, "b1")
        ledger = PostgresWorkerBudgetLedger(create_session_factory(api), budget_scope)
        limit = Budget(max_total_tokens=5000, max_cost=Decimal(1), currency="USD")
        if invalid_input not in {"budget_missing", "resume_budget_missing", "resume_grant_no_read_action"}:
            if not resumes_plan:
                await ledger.establish(limit)
            elif invalid_input == "resume_other_wait":
                with pytest.raises(BudgetNotEstablished):
                    await ledger.establish(limit, waiting_plan_assignment_id=assignment)
            elif invalid_input == "resume_ready":
                await _assert_waiting_plan_budget(world, create_session_factory(api), ledger, budget_scope, assignment, limit, monkeypatch)
            else:
                await ledger.establish(limit, waiting_plan_assignment_id=assignment)
        if invalid_input == "resume_budget_other_grant":
            other_scope = grant_scope.model_copy(update={"actions": (*grant_scope.actions, "worker_run.store_result")})
            other_authority = await authorize_worker_grant(FixturePolicy(), waiting, other_scope, expires_at=expiry, timeout_seconds=1)
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                grant = await record_worker_grant(uow.session, other_authority, correlation_id=scope.correlation_id)
            assert grant.id != budget_scope.grant_id
        if invalid_input in {"budget_profile", "resume_budget_wrong_profile"}:
            ev = replace(ev, budget_profile_version="other-profile")
        grant_ref = grant.snapshot_ref()
        if invalid_input == "grant_id":
            grant_ref["id"] = str(uuid4())
        if invalid_input in {"grant_hash", "resume_grant_wrong_ref"}:
            grant_ref["scopeHash"] = digest
        ev = replace(ev, grant_snapshot_ref=grant_ref)
        reference = grant.reference()
        if invalid_input == "grant_snapshot":
            reference = replace(reference, id=uuid4())
        snapshot = replace(snapshot, grant_set_hash=grant.scope_hash, worker_grant=None if invalid_input == "grant_unbound" else reference)
    if invalid_input in {"resume_worker_retired", "resume_source_archive", "resume_grant_revoked", "resume_grant_expired"}:
        with world.connect() as connection:
            if invalid_input == "resume_worker_retired":
                connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (WDV,))
            elif invalid_input == "resume_grant_revoked":
                connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (grant.id,))
            elif invalid_input == "resume_grant_expired":
                connection.execute("""
                    UPDATE execution.worker_run_grants SET issued_at=clock_timestamp()-interval '2 minutes',
                        expires_at=clock_timestamp()-interval '1 minute' WHERE id=%s
                """, (grant.id,))
            else:
                connection.execute("""
                    UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s
                """, (requirement,))
    if outcome is None:
        ev = replace(ev, evaluation_status="EVALUATOR_ERROR", gate_outcome=None, evaluated_at=None)
    local_vetoes = {
        "resume_dependency_pending": (CheckCode.DEPENDENCIES, "TASK_PREDECESSORS_INCOMPLETE"),
        "resume_dependency_missing": (CheckCode.DEPENDENCIES, "TASK_PREDECESSORS_INCOMPLETE"),
        "resume_task_drift": (CheckCode.TASK, "TASK_DIFFERS_FROM_APPROVED_PLAN"),
        "resume_worker_retired": (CheckCode.WORKER, "WORKER_DEFINITION_UNAVAILABLE"),
        "resume_worker_wire_mismatch": (CheckCode.WORKER, "WORKER_DEFINITION_UNAVAILABLE"),
        "resume_worker_empty_schema": (CheckCode.OUTPUT, "WORKER_ACCEPTANCE_SCHEMA_UNAVAILABLE"),
        "resume_context_scope": (CheckCode.CONTEXT, "CONTEXT_SCOPE_CHANGED"),
        "resume_context_evidence": (CheckCode.CONTEXT, "CONTEXT_EVIDENCE_MISMATCH"),
        "resume_source_archive": (CheckCode.SOURCES, "CONTEXT_SOURCES_UNAVAILABLE"),
        "resume_grant_revoked": (CheckCode.GRANT, "WORKER_GRANT_UNAVAILABLE"),
        "resume_grant_expired": (CheckCode.GRANT, "WORKER_GRANT_UNAVAILABLE"),
        "resume_grant_wrong_policy": (CheckCode.GRANT, "WORKER_GRANT_UNAVAILABLE"),
        "resume_grant_wrong_ref": (CheckCode.GRANT, "WORKER_GRANT_UNAVAILABLE"),
        "resume_grant_no_read_action": (CheckCode.GRANT, "WORKER_GRANT_UNAVAILABLE"),
        "resume_grant_extra_resource": (CheckCode.GRANT, "WORKER_GRANT_RESOURCES_MISMATCH"),
        "resume_budget_wrong_profile": (CheckCode.BUDGET, "WORKER_BUDGET_BINDING_MISMATCH"),
        "resume_budget_other_grant": (CheckCode.BUDGET, "WORKER_BUDGET_BINDING_MISMATCH"),
        "resume_retry_ready": (CheckCode.DEPENDENCIES, "TASK_PREDECESSORS_INCOMPLETE"),
        "resume_retry_blocked": (CheckCode.DEPENDENCIES, "TASK_PREDECESSORS_INCOMPLETE"),
    }
    blocked_check = local_vetoes[invalid_input][0] if invalid_input in local_vetoes else (
        CheckCode.DEPENDENCIES if invalid_input in {"resume_dependency_pending", "resume_dependency_missing", "resume_dependency_na"}
        else CheckCode.SEMANTIC_ASSESSMENT if invalid_input == "manager_not_ready"
        else CheckCode.GRANT if invalid_input == "resume_missing_policy"
        else CheckCode.CONTEXT if invalid_input == "resume_context_acl_missing" else CheckCode.TASK
    )
    checks = [] if outcome is None else [
        NewCheck(code.value, "FAIL" if outcome == "BLOCKED" and code is blocked_check else "PASS", "INFO") for code in CheckCode
    ]
    deterministic = [check for check in checks if check.check_code != CheckCode.SEMANTIC_ASSESSMENT]
    if invalid_input in local_vetoes:
        deterministic = [replace(check, result=Verdict.PASS) if check.check_code == blocked_check else check for check in deterministic]
    if invalid_input == "resume_dependency_na":
        deterministic = [replace(check, result=Verdict.NOT_APPLICABLE) if check.check_code == blocked_check else check for check in deterministic]
    if invalid_input in {"resume_missing_policy", "resume_context_acl_missing"}:
        deterministic = [check for check in deterministic if check.check_code != blocked_check]
    if invalid_input == "resume_ready":
        deterministic = [check for check in deterministic if check.check_code not in {CheckCode.PLAN, CheckCode.DEPENDENCIES}]
    if native and invalid_input != "primary_missing_methods":
        criterion = uuid4() if invalid_input == "primary_wrong_criterion" else item
        method = "UNKNOWN_METHOD" if invalid_input == "primary_invalid_method" else "MANAGER_REVIEW"
        deterministic = [
            replace(check, details={"verificationMethods": {f"{criterion}:1": method}}) if check.check_code == CheckCode.OUTPUT else check
            for check in deterministic
        ]
    with pytest.raises(ProblemError):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await ReadinessRepository(uow.session).record_with_events(ev, checks, scope=replace(scope, task_id=uuid4()), requested_at=requested)
    assert await count(world, "SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", run.id) == 0
    prepared = None
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        if native and (resumes_plan or invalid_input in {None, "manager_not_ready"}):
            async def produce(parent_id, contracts, evaluated=ev, *, assessment_id=None):
                return await record_plan_worker_dispatch(
                    uow.session, operation_assignment_id=parent_id, evaluation=evaluated, checks=deterministic,
                    snapshot=replace(snapshot, manager_assessment_id=assessment_id), output_contracts=contracts, lifetime=timedelta(minutes=3),
                    authority_expires_at=expiry, correlation_id=scope.correlation_id, requested_at=requested,
                )

            with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                await produce(uuid4(), output_contracts)
            expected = "STATE_TRANSITION_NOT_ALLOWED" if invalid_input == "resume_other_wait" else "VERSION_CONFLICT"
            with pytest.raises(ProblemError, match=expected):
                await produce(assignment, output_contracts)
            decision = {
                "decisionId": str(manager.id), "taskId": str(task.id), "taskVersion": task.row_version,
                "planVersionId": str(plan_version), "planItemId": str(item), "planHash": plan_hash.hex(),
                "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash,
                "workerDefinitionVersionId": str(definition_id), "semanticPolicyVersion": manager.policy_version,
                "outcome": "READY", "evidenceRefs": [str(ref) for ref in manager.evidence_refs],
            }
            if outcome == "READY" and invalid_input != "resume_other_wait":
                await _insert_plan_readiness_decision(uow.session, op.id, assignment, workflow_run, item, decision | {
                    "decisionId": str(uuid4()), "taskVersion": task.row_version - 1,
                })
                with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                    await produce(assignment, output_contracts)
                await _insert_plan_readiness_decision(uow.session, op.id, assignment, workflow_run, item, decision | {
                    "decisionId": str(uuid4()),
                }, policy="stale")
                with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                    await produce(assignment, output_contracts)
            await _insert_plan_readiness_decision(uow.session, op.id, assignment, workflow_run, item, decision)
            if invalid_input == "resume_budget_missing":
                with pytest.raises(ProblemError, match="VERSION_CONFLICT") as pending_budget:
                    await produce(assignment, output_contracts)
                assert pending_budget.value.detail == "The Worker budget has not been established."
                assert (await uow.session.execute(text("""
                    SELECT status,latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=:run
                """), {"run": run.id})).one() == ("WAITING_FOR_GATE", None)
                assert await uow.session.scalar(
                    text("SELECT status FROM operations.operations WHERE id=:op"), {"op": op.id},
                ) == "WAITING_FOR_DEPENDENCY"
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=:run
                """), {"run": run.id}) == 0
                await asyncio.wait_for(ledger.establish(limit, waiting_plan_assignment_id=assignment), timeout=5)
            if invalid_input == "resume_other_wait":
                with pytest.raises(ProblemError, match="STATE_TRANSITION_NOT_ALLOWED"):
                    await produce(assignment, output_contracts)
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=:run
                """), {"run": run.id}) == 0
                assert await uow.session.scalar(text("SELECT status FROM operations.operations WHERE id=:op"), {"op": op.id}) == "WAITING_FOR_DEPENDENCY"
                return
            if invalid_input == "manager_not_ready":
                await _insert_plan_readiness_decision(uow.session, op.id, assignment, workflow_run, item, decision | {
                    "decisionId": str(uuid4()), "outcome": "NOT_READY",
                })
                with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                    await produce(assignment, output_contracts, assessment_id=manager.id)
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=:run
                """), {"run": run.id}) == 0
            if outcome == "READY":
                async with uow.session.begin_nested() as stale_plan:
                    unrelated = PlanItemSpec(id=uuid4(), title="Separate branch", task_type="ANALYSIS")
                    await PlanVersionRepository(uow.session).propose(
                        ORG_A, PRJ_A, epic, plan_spec.model_copy(update={
                            "entries": (*plan_spec.entries, unrelated.id), "items": (*plan_spec.items, unrelated),
                        }),
                    )
                    with pytest.raises(ProblemError, match="VERSION_CONFLICT") as stale:
                        await produce(assignment, output_contracts)
                    assert stale.value.detail == "The WorkerRun requires a new readiness evaluation."
                    await stale_plan.rollback()
                with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                    await produce(assignment, WorkerOutputContracts({("test.output", "1"): {"type": "string"}}))
                if resumes_plan:
                    write_audit = SqlAuditWriter.write

                    async def fail_resume_audit(writer, record):
                        if record.action == "PLAN_EXECUTION_RESUMED":
                            raise RuntimeError("fixture resume audit unavailable")
                        await write_audit(writer, record)

                    with monkeypatch.context() as audit_failure:
                        audit_failure.setattr(SqlAuditWriter, "write", fail_resume_audit)
                        with pytest.raises(RuntimeError, match="fixture resume audit unavailable"):
                            await produce(assignment, output_contracts)
                for table in ("readiness_evaluations", "readiness_dispatch_leases"):
                    assert await uow.session.scalar(
                        text(f"SELECT count(*) FROM execution.{table} WHERE worker_run_id=:run"), {"run": run.id},
                    ) == 0
                assert await uow.session.scalar(text("""
                    SELECT latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=:run
                """), {"run": run.id}) is None
                if resumes_plan:
                    assert await uow.session.scalar(text("SELECT status FROM operations.operations WHERE id=:op"), {"op": op.id}) == "WAITING_FOR_DEPENDENCY"
                    assert await uow.session.scalar(text("""
                        SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=:run
                    """), {"run": run.id}) == 0
            evaluation_id, prepared = await produce(assignment, output_contracts)
            if outcome == "READY":
                assert prepared is not None and prepared.readiness_evaluation_id == evaluation_id
                with pytest.raises(ProblemError, match="AGGREGATE_VERSION_CONFLICT"):
                    await produce(assignment, output_contracts)
                with pytest.raises(ProblemError, match="AGGREGATE_VERSION_CONFLICT"):
                    await produce(assignment, output_contracts, replace(ev, evaluation_number=2))
            else:
                assert prepared is None
                expected_reasons = {
                    **{case: reason for case, (_, reason) in local_vetoes.items()},
                    "resume_dependency_na": "MANDATORY_PLAN_CHECK",
                    "resume_missing_policy": None,
                    "resume_context_acl_missing": None,
                }
                if invalid_input in expected_reasons:
                    assert (await uow.session.execute(text("""
                        SELECT result,reason_code FROM execution.readiness_check_results
                        WHERE readiness_evaluation_id=:evaluation AND check_code=:code
                    """), {"evaluation": evaluation_id, "code": blocked_check})).one() == (
                        "FAIL", expected_reasons[invalid_input],
                    )
                    assert await uow.session.scalar(text("""
                        SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=:run
                    """), {"run": run.id}) == 0
                if invalid_input == "manager_not_ready":
                    semantic = (await uow.session.execute(text("""
                        SELECT result FROM execution.readiness_check_results
                        WHERE readiness_evaluation_id=:evaluation AND check_code='SEMANTIC_ASSESSMENT'
                    """), {"evaluation": evaluation_id})).scalar_one()
                    assert semantic == "FAIL"
                    assert await uow.session.scalar(text("""
                        SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=:run
                    """), {"run": run.id}) == 0
        else:
            with monkeypatch.context() as legacy:
                if invalid_input == "legacy_gate":
                    record = ReadinessRepository.record

                    async def record_without_snapshot(repository, evaluation, checks, *, ready_snapshot=None):
                        assert ready_snapshot == snapshot
                        return await record(repository, evaluation, checks)

                    legacy.setattr(ReadinessRepository, "record", record_without_snapshot)
                evaluation_id = await record_current_evaluation(uow.session, ev, deterministic, snapshot=snapshot, manager=manager,
                                                                correlation_id=scope.correlation_id, requested_at=requested)
        recorded = await ReadinessRepository(uow.session).load_ready_gate(run.id, evaluation_id)
        if outcome == "READY" and invalid_input != "legacy_gate":
            assert recorded is not None and recorded.snapshot == snapshot and recorded.manager == manager
        else:
            assert recorded is None
    if outcome == "READY" and native and invalid_input is None:
        assert prepared is not None
        await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run, prepared)
        wakes = []

        class Waker:
            namespace = "gate-fixture"

            async def signal(self, operation_id, workflow_run_id, wake):
                wakes.append((operation_id, workflow_run_id, wake))

        factory = create_session_factory(api)
        waker = Waker()
        assert await _deliver_page(factory, waker, ORG_B, PRJ_B, None, 1) is None
        assert wakes == []
        assert await _deliver_page(factory, waker, ORG_A, PRJ_A, None, 1) is None
        [(awakened_operation, awakened_workflow, wake)] = wakes
        assert (awakened_operation, awakened_workflow, wake.invalidated_assignment_id) == (op.id, workflow_run, "")
        assert await _deliver_page(factory, waker, ORG_A, PRJ_A, None, 1) is None
        assert len(wakes) == 1
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_B, PRJ_B)
            assert await ReadinessRepository(uow.session).load_ready_gate(run.id, evaluation_id) is None
    if resumes_plan:
        await _assert_plan_resume(world, engine_for, op.id, assignment, workflow_run, evaluation_id, prepared)
        if prepared is not None:
            with pytest.raises(BudgetNotEstablished):
                await ledger.reserve(budget_scope.key, tokens=1, cost=Decimal("0.01"), currency="USD")
    contract_path = Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"
    validator = EventContract.from_file(contract_path)
    with world.connect() as connection:
        rows = connection.execute(
            "SELECT event_type, envelope FROM audit.outbox_events WHERE aggregate_id=%s ORDER BY aggregate_sequence", [evaluation_id],
        ).fetchall()
        linked = connection.execute("SELECT latest_readiness_evaluation_id, status FROM agents.worker_runs WHERE id=%s", [run.id]).fetchone()
    assert linked == (evaluation_id, "BLOCKED" if outcome == "BLOCKED" else "WAITING_FOR_GATE")
    assert [name for name, _ in rows] == ["readiness_evaluation.requested", f"readiness_evaluation.{terminal}"]
    for _, envelope in rows:
        validator.check(envelope)
        assert envelope["data"]["details"]["workerRunId"] == str(run.id)
    if invalid_input in {"resume_retry_ready", "resume_retry_blocked", "resume_retry_grant_revoked"}:
        recovered = invalid_input == "resume_retry_ready"
        if recovered:
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await TaskRepository(uow.session).update_task(predecessor_task.id, predecessor_task.row_version, status="COMPLETED")
        retry_requested = utc_now()
        retry_evaluation = replace(ev, evaluation_number=2, evaluated_at=utc_now())

        async def retry(previous_id, revision, contracts=output_contracts):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                return await record_plan_worker_dispatch(
                    uow.session, operation_assignment_id=assignment, evaluation=retry_evaluation, checks=deterministic,
                    snapshot=revision, output_contracts=contracts, lifetime=timedelta(minutes=3),
                    authority_expires_at=expiry, correlation_id=scope.correlation_id, requested_at=retry_requested,
                    previous_blocked_evaluation_id=previous_id,
                )

        with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
            await retry(uuid4(), snapshot)
        with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
            await retry(evaluation_id, replace(snapshot, output_contract_hash=H.hex()))
        if invalid_input == "resume_retry_grant_revoked":
            with world.connect() as connection:
                connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (grant.id,))
            with pytest.raises(ProblemError, match="VERSION_CONFLICT") as denied:
                await retry(evaluation_id, snapshot)
            assert denied.value.detail == "The blocked WorkerRun's grant or budget is unavailable."
            assert await count(world, "SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", run.id) == 1
            await _assert_plan_resume(world, engine_for, op.id, assignment, workflow_run, evaluation_id, None)
            return
        if recovered:
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                wrong_grant = retry_evaluation.grant_snapshot_ref | {"id": str(uuid4())}
                with pytest.raises(ProblemError, match="VERSION_CONFLICT") as changed_grant:
                    await record_current_evaluation(
                        uow.session, replace(retry_evaluation, grant_snapshot_ref=wrong_grant), deterministic,
                        snapshot=snapshot, manager=manager, correlation_id=scope.correlation_id,
                        requested_at=retry_requested, previous_blocked_evaluation_id=evaluation_id,
                    )
                assert changed_grant.value.detail == "The blocked WorkerRun requires its existing grant."
            with pytest.raises(ProblemError, match="VERSION_CONFLICT") as stale_contract:
                await retry(evaluation_id, snapshot, WorkerOutputContracts({("test.output", "1"): {"type": "string"}}))
            assert stale_contract.value.detail == "The Worker output contract changed."
        assert await count(world, "SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", run.id) == 1
        assert await count(world, """
            SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND from_status='BLOCKED'
        """, run.id) == 0

        attempts = await asyncio.gather(retry(evaluation_id, snapshot), retry(evaluation_id, snapshot), return_exceptions=True)
        [success] = [attempt for attempt in attempts if isinstance(attempt, tuple)]
        [stale] = [attempt for attempt in attempts if isinstance(attempt, ProblemError)]
        assert stale.code is ErrorCode.VERSION_CONFLICT
        retried, dispatch = success
        assert retried != evaluation_id and (dispatch is not None) is recovered
        await _assert_plan_resume(world, engine_for, op.id, assignment, workflow_run, retried, dispatch)
        with world.connect() as connection:
            history = connection.execute("""
                SELECT id,evaluation_number,gate_outcome FROM execution.readiness_evaluations
                WHERE worker_run_id=%s ORDER BY evaluation_number
            """, (run.id,)).fetchall()
            assert history == [(evaluation_id, 1, "BLOCKED"), (retried, 2, "READY" if recovered else "BLOCKED")]
            events = connection.execute("""
                SELECT e.event_id,e.event_type,e.causation_id,e.from_status,e.to_status,o.envelope
                FROM agents.worker_run_events e JOIN audit.outbox_events o ON o.event_id=e.event_id
                WHERE e.worker_run_id=%s ORDER BY e.aggregate_sequence DESC LIMIT 3
            """, (run.id,)).fetchall()
        [completion, request, previous] = events
        assert request[1:5] == ("worker_run.gate_evaluation_requested", previous[0], "BLOCKED", "WAITING_FOR_GATE")
        assert request[5]["data"]["details"]["readinessEvaluationId"] == str(retried)
        assert completion[1:3] == ("worker_run.gate_evaluation_completed", request[0])
        validator.check(request[5])
        validator.check(completion[5])
        assert await count(world, "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", run.id) == int(recovered)
    if resumes_plan:
        return
    if outcome == "READY":
        with pytest.raises(IntegrityError, match="first entry must commit execution" if native else "no current readiness dispatch lease"):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                runs = WorkerRunRepository(uow.session)
                current_run = await runs.get(run.id)
                assert current_run is not None
                await runs.start(current_run, evaluation_id, spec("worker_run.started"))
        live = [CheckResult(CheckCode(check.check_code), Verdict(check.result)) for check in deterministic]
        if invalid_input in {"grant_expired", "grant_revoked"}:
            reader_pid = asyncio.get_running_loop().create_future()

            async def check_lease_after_wait():
                async with tenant_uow(api) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    await uow.session.execute(text("SET LOCAL lock_timeout='8s'"))
                    reader_pid.set_result(await uow.session.scalar(text("SELECT pg_backend_pid()")))
                    with pytest.raises(ProblemError) as denied:
                        await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                                   output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry)
                    assert denied.value.code is ErrorCode.VERSION_CONFLICT

            async with asyncio.timeout(10), asyncio.TaskGroup() as concurrent, tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                writer_pid = await uow.session.scalar(text("SELECT pg_backend_pid()"))
                if invalid_input == "grant_revoked":
                    await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:grant"),
                                              {"grant": grant.id})
                else:
                    await uow.session.execute(text("SELECT id FROM execution.worker_run_grants WHERE id=:grant FOR UPDATE"), {"grant": grant.id})
                concurrent.create_task(check_lease_after_wait())
                pid = await reader_pid
                with world.connect() as observer:
                    while not observer.execute("SELECT %s=ANY(pg_blocking_pids(%s))", (writer_pid, pid)).fetchone()[0]:
                        await asyncio.sleep(0.01)
                if invalid_input == "grant_expired":
                    await asyncio.sleep(max((expiry - utc_now()).total_seconds(), 0) + 0.05)
        if invalid_input in {"http_first", "newer_manager_decision"}:
            decisions = [(manager.id, "READY")]
            if invalid_input == "newer_manager_decision":
                decisions.append((uuid4(), "NOT_READY"))
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                for decision_id, decision_outcome in decisions:
                    decision = {
                        "decisionId": str(decision_id), "taskId": str(task.id), "taskVersion": task.row_version,
                        "planVersionId": str(plan_version), "planItemId": str(item), "planHash": plan_hash.hex(),
                        "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash,
                        "workerDefinitionVersionId": str(WDV), "semanticPolicyVersion": manager.policy_version,
                        "outcome": decision_outcome, "evidenceRefs": [str(requirement_version)],
                    }
                    await _insert_plan_readiness_decision(uow.session, op.id, assignment, workflow_run, item, decision)
        if invalid_input is not None and not primary_failure and not http_first:
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                with pytest.raises(ProblemError) as denied:
                    await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                               output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry)
                assert denied.value.code is ErrorCode.VERSION_CONFLICT
            assert await count(world, "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", run.id) == 0
            return
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            policy_expiry = expiry + timedelta(minutes=1) if native else expiry
            if native:
                # TOOLS may be legitimately inapplicable. It must match what the
                # recorded Gate actually evaluated, even when both verdicts yield READY.
                changed_tools = [
                    replace(check, verdict=Verdict.NOT_APPLICABLE) if check.code is CheckCode.TOOLS else check for check in live
                ]
                with pytest.raises(ProblemError) as changed_gate:
                    await issue_dispatch_lease(
                        uow.session, evaluation_id, snapshot=snapshot, checks=changed_tools, manager=manager,
                        output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=policy_expiry,
                    )
                assert changed_gate.value.code is ErrorCode.VERSION_CONFLICT
                assert await uow.session.scalar(text(
                    "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE evaluation_id=:evaluation",
                ), {"evaluation": evaluation_id}) == (1 if prepared else 0)
            lease = await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                               output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=policy_expiry)
            assert lease.evaluation_id == evaluation_id and lease.expires_at == expiry
            if native:
                with world.connect() as connection:
                    connection.execute("SET lock_timeout='100ms'")
                    with pytest.raises(LockNotAvailable):
                        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (grant.id,))
            assert await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                              output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry) == lease
            with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(seconds=1), authority_expires_at=expiry)
            revoked = [replace(item, verdict=Verdict.FAIL) if item.code == CheckCode.GRANT else item for item in live]
            with pytest.raises(ProblemError, match="STATE_TRANSITION_NOT_ALLOWED"):
                await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=revoked, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry)
        with pytest.raises(IntegrityError, match="first entry must commit execution" if native else "no current readiness dispatch lease"):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                runs = WorkerRunRepository(uow.session)
                current_run = await runs.get(run.id)
                assert current_run is not None
                await runs.start(current_run, evaluation_id, spec("worker_run.started"))
        requested = utc_now()
        refreshed = replace(snapshot, ruleset_hash="a" * 64)
        replacement = replace(ev, evaluation_number=2, snapshot_hash=b"\x01" * 32, evaluated_at=requested)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            repo = ReadinessRepository(uow.session)
            with pytest.raises(ProblemError, match="AGGREGATE_VERSION_CONFLICT"):
                await repo.record_with_events(ev, checks, scope=scope, requested_at=ev.evaluated_at)
            with pytest.raises(ValueError, match="persisted checks"):
                await repo.record_with_events(replacement, checks[:-1], scope=scope, requested_at=requested)
            next_id = await record_current_evaluation(uow.session, replacement, deterministic,
                                                      snapshot=refreshed, manager=manager,
                                                      correlation_id=scope.correlation_id, requested_at=requested, stale_evaluation_id=evaluation_id)
        with world.connect() as connection:
            stale = connection.execute("SELECT envelope FROM audit.outbox_events WHERE aggregate_id=%s AND aggregate_sequence=3", [evaluation_id]).fetchone()[0]
            stored = connection.execute("SELECT gate_outcome FROM execution.readiness_evaluations WHERE id=%s", [evaluation_id]).fetchone()[0]
        validator.check(stale)
        assert stale["data"]["details"]["supersededBy"] == str(next_id) and stored == "READY"
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            assert await ReadinessRepository(uow.session).load_ready_gate(run.id, evaluation_id) is None
            with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                await issue_dispatch_lease(uow.session, evaluation_id, snapshot=snapshot, checks=live, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry)
            lease = await issue_dispatch_lease(uow.session, next_id, snapshot=refreshed, checks=live, manager=manager,
                                               output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            if native:
                with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
                    await start_worker_run(uow.session, lease, snapshot=refreshed, checks=changed_tools, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                           correlation_id=scope.correlation_id)
            with pytest.raises(ProblemError, match="STATE_TRANSITION_NOT_ALLOWED"):
                await start_worker_run(uow.session, lease, snapshot=refreshed, checks=revoked, manager=manager,
                                       output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                       correlation_id=scope.correlation_id)
        assert await count(world, "SELECT count(*) FROM agents.worker_runs WHERE id=%s AND started_at IS NOT NULL", run.id) == 0
        assert await count(world, "SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_RUN_START_ADMITTED'", run.id) == 0
        assert await count(world, "SELECT count(*) FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.started'", run.id) == 0
        issuance = None
        worker_input = None
        primary_input = None
        if native:
            await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run)
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                with pytest.raises(ProblemError, match="ACCESS_DENIED"):
                    await start_worker_run(uow.session, lease, snapshot=refreshed, checks=live, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                           correlation_id=scope.correlation_id)
                dispatch = await prepare_worker_dispatch(
                    uow.session, operation_assignment_id=assignment, operation_id=op.id, lease=lease, grant_id=grant.id,
                )
                definition_id, workflow_correlation_id = (await uow.session.execute(text("""
                    SELECT d.worker_definition_id,p.correlation_id
                    FROM agents.worker_definition_versions d CROSS JOIN platform.operation_execution_assignments p
                    WHERE d.id=:definition AND p.id=:assignment
                """), {"definition": WDV, "assignment": assignment})).one()
                evidence = {
                    "objectType": "RequirementVersion", "objectId": str(requirement), "versionId": str(requirement_version),
                    "checksum": metadata.content_digest,
                }
                worker_input = WorkerInputForAdmission(dispatch, WorkerContracts.from_file(SCHEMA), sample_worker_envelope() | {
                    "organizationId": str(ORG_A), "projectId": str(PRJ_A), "workerRunId": str(run.id),
                    "epicId": str(epic), "taskId": str(task.id), "workerDefinitionId": str(definition_id),
                    "contextPackageVersionId": str(context.version_id), "contextChecksum": context.content_hash,
                    "planVersionId": str(plan_version), "correlationId": str(workflow_correlation_id),
                    "expectedOutputSchema": {"schemaId": "test.output", "schemaVersion": "1"}, "inputRefs": [evidence],
                    **({"parentWorkerRunId": str(rework[0].id)} if rework is not None else {}),
                })
                primary_input = PrimaryWorkerInputForAdmission(dispatch, worker_input.contracts)
            await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run, dispatch)
            issuance = WorkerStartProof(dispatch.assignment_id, b"r" * 32)
            newer = WorkerStartProof(dispatch.assignment_id, b"s" * 32)
            register = "SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            binding = (dispatch.assignment_id, op.id, workflow_run, run.id, next_id, grant.id, "gate-fixture", f"worker-run-{run.id}")
            with world.connect("ai_res_platform_api", autocommit=False) as connection:
                assert connection.execute(register, (*binding, issuance.token_digest, 5, 1)).fetchone() == (True,)
                connection.commit()
                await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run)
                assert connection.execute(register, (*binding, newer.token_digest, 5, 2)).fetchone() == (True,)
                await_started = asyncio.get_running_loop().create_future()

                async def reject_superseded_start():
                    async with tenant_uow(api) as uow:
                        await uow.with_tenant(ORG_A, PRJ_A)
                        await_started.set_result(await uow.session.scalar(text("SELECT pg_backend_pid()")))
                        with pytest.raises(ProblemError, match="ACCESS_DENIED"):
                            await start_worker_run(uow.session, lease, snapshot=refreshed, checks=live, manager=manager,
                                                   output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                                   correlation_id=scope.correlation_id, issuance=issuance, worker_input=worker_input)

                async with asyncio.timeout(10), asyncio.TaskGroup() as concurrent:
                    concurrent.create_task(reject_superseded_start())
                    pid = await await_started
                    with world.connect() as observer:
                        while not observer.execute(
                            "SELECT %s=ANY(pg_blocking_pids(%s))", (connection.info.backend_pid, pid),
                        ).fetchone()[0]:
                            await asyncio.sleep(0.01)
                    connection.commit()
            assert await count(world, "SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", run.id) == 0
            issuance = newer
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)

            async def start(admission=primary_input):
                await start_worker_run(uow.session, lease, snapshot=refreshed, checks=live, manager=manager,
                                       output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                       correlation_id=scope.correlation_id, issuance=issuance, worker_input=admission)

            if native:
                assert worker_input is not None and worker_input.envelope is not None
                assert primary_input is not None
                if primary_failure:
                    code = "VALIDATION_ERROR" if invalid_input == "primary_invalid_method" else "ACCESS_DENIED"
                    with pytest.raises(ProblemError, match=code):
                        await start()
                    assert await count(world, "SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", run.id) == 0
                    assert await count(world, "SELECT count(*) FROM agents.worker_runs WHERE id=%s AND status='WAITING_FOR_GATE'", run.id) == 1
                    return
                if rework is not None:
                    for parent in (None, str(uuid4())):
                        wrong_lineage = replace(worker_input, envelope=dict(worker_input.envelope) | {"parentWorkerRunId": parent})
                        with pytest.raises(IntegrityError, match="stored coordination lineage"):
                            await start(wrong_lineage)
                unbound = replace(worker_input, envelope=dict(worker_input.envelope) | {
                    "runPurpose": "CONSULTATION", "parentWorkerRunId": str(uuid4()), "coordinationRequestId": str(uuid4()),
                })
                with pytest.raises(ProblemError, match="ACCESS_DENIED"):
                    await start_worker_run(
                        uow.session, lease, snapshot=refreshed, checks=live, manager=manager, output_contracts=output_contracts,
                        lifetime=timedelta(minutes=3), authority_expires_at=expiry, correlation_id=scope.correlation_id,
                        issuance=issuance, worker_input=unbound,
                    )

                async def try_unconfirmed(repo, row, evaluation_id, event, **_):
                    await repo.start(row, evaluation_id, replace(event, to_status="STARTING"))

                async def fail_start_audit(*_):
                    raise RuntimeError("synthetic start audit failure")

                with monkeypatch.context() as patch:
                    patch.setattr(WorkerRunRepository, "confirm_first_execution", try_unconfirmed)
                    with pytest.raises(ProblemError, match="ACCESS_DENIED"):
                        await start()
                with monkeypatch.context() as patch:
                    patch.setattr(SqlAuditWriter, "write", fail_start_audit)
                    with pytest.raises(RuntimeError, match="synthetic start audit failure"):
                        await start()
                pending = await WorkerRunRepository(uow.session).get(run.id)
                assert pending is not None and pending.status == "WAITING_FOR_GATE" and pending.started_with_readiness_evaluation_id is None
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=:run
                """), {"run": run.id}) == 0
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=:run AND event_type='worker_run.started'
                """), {"run": run.id}) == 0
            if not http_first:
                await start()
                with pytest.raises(ProblemError, match="STATE_TRANSITION_NOT_ALLOWED") as duplicate_start:
                    await start_worker_run(uow.session, lease, snapshot=refreshed, checks=live, manager=manager,
                                           output_contracts=output_contracts, lifetime=timedelta(minutes=3), authority_expires_at=expiry,
                                           correlation_id=scope.correlation_id)
                assert duplicate_start.value.detail == "Start one WorkerRun per transaction."
                if native:
                    with world.connect("ai_res_platform_api") as connection:
                        connection.execute("SET lock_timeout='100ms'")
                        with pytest.raises(LockNotAvailable):
                            connection.execute(register, (*binding, b"t" * 32, 5, 3))
                    with world.connect() as connection:
                        connection.execute("SET lock_timeout='100ms'")
                        with pytest.raises(LockNotAvailable):
                            connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (grant.id,))
                # The registry role can retire a definition, but only outside a
                # concurrent admission UoW for that same definition.
                with world.connect() as connection:
                    connection.execute("SET lock_timeout='100ms'")
                    with pytest.raises(LockNotAvailable):
                        connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", [WDV])

        if http_first:
            assert issuance is not None and primary_model_id is not None
            await _assert_first_primary_http(
                world, api, engine_for, dispatch, issuance.token_digest, primary_model_id,
                refreshed, tuple(live), manager, expiry, output_contracts,
            )
        with world.connect() as connection:
            started = connection.execute("SELECT started_with_readiness_evaluation_id, status FROM agents.worker_runs WHERE id=%s", [run.id]).fetchone()
            event = connection.execute("SELECT envelope FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.started'", [run.id]).fetchone()
        assert started == (next_id, "RUNNING" if native else "STARTING")
        assert await count(world, "SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", run.id) == int(native)
        assert event is not None
        if native:
            with world.connect() as connection:
                admitted, = connection.execute("""
                    SELECT worker_envelope FROM execution.worker_result_input_scopes WHERE worker_run_id=%s
                """, [run.id]).fetchone()
            assert admitted["runPurpose"] == "PRIMARY"
            if rework is None:
                assert "parentWorkerRunId" not in admitted
            else:
                source, _, source_result = rework
                assert admitted["parentWorkerRunId"] == str(source.id)
                assert str(source_result) not in canonical_json(admitted)
                assert not {"reviewId", "coordinationRequestId"} & admitted.keys()
                assert next_id != source.started_with_readiness_evaluation_id
            assert admitted["goal"] == "Analyse"
            assert admitted["scope"] == {"included": ["Compare the pinned versions."]}
            assert "constraints" not in admitted
            assert admitted["inputRefs"] == [evidence]
            assert admitted["allowedTools"] == []
            assert admitted["acceptanceCriteria"] == [
                {"criterionId": f"{item}:1", "description": "result", "verificationMethod": "MANAGER_REVIEW"},
            ]
            with world.connect("ai_res_worker_platform_api") as connection:
                read = "SELECT envelope,result_id FROM platform.read_admitted_worker_input(%s,%s,%s,%s,%s,%s,%s)"
                args = (dispatch.assignment_id, op.id, run.id, next_id, grant.id)
                assert connection.execute(read, (*args, issuance.token_digest, expiry)).fetchone() == (admitted, None)
                assert connection.execute(read, (*args, b"r" * 32, expiry)).fetchone() is None
            assert primary_model_id is not None
            if not http_first or rework is not None:
                await _assert_signed_primary_http(world, api, engine_for, dispatch, issuance.token_digest, admitted, primary_model_id)
            assert await count(
                world, "SELECT count(*) FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.started'", run.id,
            ) == 1
            assert event[0]["data"]["transition"] == {"from": "WAITING_FOR_GATE", "to": "RUNNING"}
            assert event[0]["data"]["details"] == {
                "startedWithReadinessEvaluationId": str(next_id),
                "workflowId": f"operation-{op.id}",
                "workflowRunId": str(workflow_run),
                "workerDefinitionVersionId": str(WDV),
            }
            assert await count(
                world, "SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.started'", run.id,
            ) == 1
            await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run)
        elif workflow_major is not None:
            await _assert_plan_dispatch_http(engine_for, op.id, assignment, workflow_run, legacy=True)
        assert await count(world, "SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_RUN_START_ADMITTED'", run.id) == 1
        validator.check(event[0])
        with world.connect() as connection:
            assert connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", [WDV]).rowcount == 1


async def _assert_first_primary_http(world, api, engine_for, dispatch, digest, model_id, snapshot, checks, manager, expiry, outputs):
    import httpx

    from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
    from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
    from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartFacts
    from ai_res.application.worker_qa_input_delivery import QAInputModelRoute, RegisteredQAInputAdmission, WorkerInputDelivery
    from ai_res.llm.registry import Egress
    from ai_res.modules.model_registry.repository import load_model_registry

    from .test_worker_qa_input import _qa_input_request, _signed_worker_input

    worker_factory = create_session_factory(engine_for("ai_res_worker_platform_api"))
    authority, issuer, ttl = _signed_worker_input(api, worker_factory)
    broker = WorkerCheckpointBroker(worker_factory, worker_factory, authority, max_bytes=4096, max_page_size=4)
    contracts = WorkerContracts.from_file(SCHEMA)
    request = _qa_input_request(dispatch)
    calls = 0
    concurrent = False
    ready = asyncio.Event()
    stale_facts = True
    model_mode = "deny"
    refresh_mode = "current"
    arrivals = 0

    async def load_registry():
        async with tenant_uow(api) as uow:
            return await load_model_registry(uow.session)

    route = QAInputModelRoute(model_id, 1, "INTERNAL", Egress.LOCAL, "b1", "FIXTURE", 128, 2.0)
    registered = RegisteredQAInputAdmission(route, load_registry)

    async def admit(facts):
        nonlocal refresh_mode
        if model_mode == "deny":
            return None
        if model_mode == "unavailable":
            raise ConnectionError("Synthetic model registry outage.")
        model_admission = await registered(facts)
        if model_mode == "stale":
            assert model_admission is not None
            return replace(model_admission, profile=replace(model_admission.profile, profile_version=2))
        refresh_mode = model_mode
        return model_admission

    async def source(first):
        nonlocal calls, arrivals
        assert first.dispatch == dispatch
        calls += 1
        if refresh_mode == "revoked-during-admission":
            denied_checks = tuple(replace(check, verdict=Verdict.FAIL) if check.code is CheckCode.TOOLS else check for check in checks)
            return WorkerStartFacts(snapshot, denied_checks, manager, expiry)
        if refresh_mode == "changed-during-admission":
            changed_checks = tuple(
                replace(check, verdict=Verdict.PASS if check.verdict is Verdict.NOT_APPLICABLE else Verdict.NOT_APPLICABLE)
                if check.code is CheckCode.TOOLS else check for check in checks
            )
            return WorkerStartFacts(snapshot, changed_checks, manager, expiry)
        if refresh_mode == "shortened-during-admission":
            return WorkerStartFacts(snapshot, checks, manager, first.lease.expires_at - timedelta(microseconds=1))
        if refresh_mode == "outage-during-admission":
            raise ConnectionError("Synthetic readiness evidence outage.")
        if stale_facts:
            return WorkerStartFacts(replace(snapshot, policy_engine_version="stale"), checks, manager, expiry)
        if concurrent:
            arrivals += 1
            if arrivals == 2:
                ready.set()
            await ready.wait()
        return WorkerStartFacts(snapshot, checks, manager, expiry)

    domain_start = WorkerInputStart(create_session_factory(api), contracts, outputs, source, lease_lifetime=timedelta(minutes=3))

    async def read(client, proof=digest):
        credential = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=proof)
        return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {credential}"})

    def app(starter):
        return create_worker_checkpoint_app(
            broker, max_body_bytes=4096, body_timeout_seconds=2,
            qa_input_delivery=WorkerInputDelivery(authority, contracts, primary_admission=admit, first_start=starter, timeout_seconds=5),
        )

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(None)), base_url="https://worker.test") as client:
        assert (await read(client)).status_code == 404
        assert calls == 0
    repeatable = WorkerInputStart(
        create_session_factory(api.execution_options(isolation_level="REPEATABLE READ")), contracts, outputs, source,
        lease_lifetime=timedelta(minutes=3),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(domain_start)), base_url="https://worker.test") as client:
        assert (await read(client, b"r" * 32)).status_code == 404
        assert calls == 0
        assert (await read(client)).status_code == 404
        stale_facts = False
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(repeatable)), base_url="https://worker.test") as other:
            assert (await read(other)).status_code == 503
        for denied_mode, status in (
            ("deny", 404), ("stale", 404), ("unavailable", 503),
            ("revoked-during-admission", 404), ("changed-during-admission", 404),
            ("shortened-during-admission", 404), ("outage-during-admission", 503),
        ):
            refresh_mode = "current"
            model_mode = denied_mode
            assert (await read(client)).status_code == status
            assert await count(world, "SELECT count(*) FROM agents.worker_runs WHERE id=%s AND started_at IS NOT NULL", dispatch.worker_run_id) == 0
            assert await count(world, "SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", dispatch.worker_run_id) == 0
            assert await count(world, "SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.started'", dispatch.worker_run_id) == 0
        refresh_mode = "current"
        model_mode = "allow"
        concurrent = True
        a, b = await asyncio.gather(read(client), read(client))
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.json() == b.json() and a.json()["envelope"]["runPurpose"] == "PRIMARY"
        assert a.headers["cache-control"] == b.headers["cache-control"] == "no-store"
        first_start_reads = calls
        refresh_mode = "outage-during-admission"
        assert (await read(client)).json() == a.json()
        assert calls == first_start_reads


async def _assert_signed_primary_http(world, api, engine_for, dispatch, digest, envelope, model_id):
    import httpx

    from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
    from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
    from ai_res.application.worker_qa_input_delivery import QAInputModelAdmission, WorkerInputDelivery
    from ai_res.llm.registry import Egress
    from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
    from tests.unit.test_llm_gateway import profile

    from .test_assigned_worker_model_budget import assert_primary_model_budget
    from .test_worker_qa_input import _qa_input_request, _signed_worker_input
    from .test_worker_result_service import store_worker_result, valid_result

    factory = create_session_factory(engine_for("ai_res_worker_platform_api"))
    authority, issuer, ttl = _signed_worker_input(api, factory)
    broker = WorkerCheckpointBroker(factory, factory, authority, max_bytes=4096, max_page_size=4)
    contracts = WorkerContracts.from_file(SCHEMA)
    model = profile(id=model_id, egress=Egress.LOCAL, approved_at=utc_now() - timedelta(days=1))
    request = _qa_input_request(dispatch)
    resolution_calls = 0
    deprecate_during_resolution = False

    async def resolve(facts):
        nonlocal resolution_calls
        resolution_calls += 1
        assert facts.grant.model_profile_ref == str(model_id)
        assert facts.envelope_sha256 == hashlib.sha256(canonical_json(envelope).encode()).hexdigest()
        if deprecate_during_resolution:
            with world.connect() as connection:
                connection.execute(
                    "UPDATE platform.model_profiles SET status='DEPRECATED', deprecated_at=clock_timestamp() WHERE id=%s", [model_id],
                )
        return QAInputModelAdmission(
            facts.grant_scope_hash, facts.envelope_sha256, model, "FIXTURE", "INTERNAL", "LOCAL", "b1",
            128, 2.0, min(facts.credential_expires_at, facts.grant.valid_until),
        )

    async def reject_qa(_facts):
        pytest.fail("The primary envelope must never use the QA admission policy")

    def app(*, primary):
        return create_worker_checkpoint_app(
            broker, max_body_bytes=4096, body_timeout_seconds=2,
            qa_input_delivery=WorkerInputDelivery(authority, contracts, admission=reject_qa, primary_admission=primary, timeout_seconds=2),
        )

    async def read(client, attempt_digest=digest):
        credential = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=attempt_digest)
        return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {credential}"})

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(primary=None)), base_url="https://worker.test") as client:
        assert (await read(client)).status_code == 404
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(primary=resolve)), base_url="https://worker.test") as client:
        assert (await read(client, b"r" * 32)).status_code == 404
        assert resolution_calls == 0
        response = await read(client)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        result = WorkerRuntimeInput.model_validate(response.json())
        assert result.envelope == envelope and result.model_profile_id == model_id and result.source_excerpts == ()
        assert result.budget_scope == f"worker-run:{dispatch.worker_run_id}:{dispatch.run_grant_id}"
        assert result.existing_result_id is None
        await assert_primary_model_budget(world, api, authority, issuer, ttl, request, dispatch, digest, envelope, model_id)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            run = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
            assert run is not None
            result_id = await store_worker_result(
                uow.session, contracts, run, valid_result(run, workerRole=envelope["workerRole"], findings=[]),
            )
        replay = await read(client)
        assert replay.status_code == 200
        assert WorkerRuntimeInput.model_validate(replay.json()).existing_result_id == result_id
        deprecate_during_resolution = True
        denied = await read(client)
        assert denied.status_code == 404 and "envelope" not in denied.json()
        assert resolution_calls == 3


async def _assert_plan_dispatch_http(engine_for, operation, assignment, workflow_run, dispatch=None, *, legacy=False):
    import httpx
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from ai_res.api.platform_v2 import create_platform_v2_app
    from ai_res.application.platform_control import PlatformOperationControl
    from ai_res.modules.iam.platform_credentials import (
        PlatformAction,
        PlatformCredentialIssuer,
        PlatformCredentialLimits,
        PlatformCredentialVerifier,
        PlatformRequest,
    )

    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([key.public_key()], limits)
    control = PlatformOperationControl(create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset())
    app = create_platform_v2_app(control, verifier, max_body_bytes=4096, body_timeout_seconds=2)

    def signed(operation_id, run_id, assignment_id):
        body = canonical_json({"workflowId": f"operation-{operation_id}", "workflowRunId": str(run_id)}).encode()
        command = PlatformRequest(PlatformAction.READ_WORKER_DISPATCH, operation_id, body)
        token = issuer.issue(command, assignment_id=assignment_id, ttl=ttl)
        return command.path, {"Authorization": f"Bearer {token}"}, body

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def post(call):
            path, headers, body = call
            return await client.post(path, headers=headers, content=body)

        request = signed(operation, workflow_run, assignment)
        response = await post(request)
        if legacy:
            assert response.status_code == 404
            return
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        base = {"operationId": str(operation)}
        if dispatch is None:
            assert response.json() == base | {"status": "WAITING", "reason": "NO_READY_ASSIGNMENT"}
            return
        assert response.json() == base | {
            "status": "READY", "workerRunId": str(dispatch.worker_run_id), "assignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        }
        assert (await post(request)).status_code == 401
        assert (await post(signed(operation, workflow_run, assignment))).json() == response.json()
        for args in ((operation, uuid4(), assignment), (uuid4(), workflow_run, assignment), (operation, workflow_run, uuid4())):
            assert (await post(signed(*args))).status_code == 404


@pytest.mark.parametrize("source_disposition", [
    "COMPLETED", "REWORK_REQUIRED", "MISSING_GAPS", "WRONG_REVIEW", "NO_FINDINGS", "NO_REVIEW", "LATE_FINDINGS",
    "WORKER_DECISION", "FUTURE_DECISION", "AUDIT_FAILURE",
])
async def test_gate_start_result_and_rework_after_a_terminal_operation(world: Pg, engine_for, source_disposition):
    from .test_worker_reviews import qa_review_for_rework

    api = engine_for("ai_res_api")
    if source_disposition == "AUDIT_FAILURE":
        with world.connect() as connection:
            connection.execute("""
                ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_rework_decision_audit
                    CHECK (action<>'WORKER_RUN_REWORK_REQUIRED')
            """)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        ops, tasks, runs, ready = OperationRepository(uow.session), TaskRepository(uow.session), WorkerRunRepository(uow.session), ReadinessRepository(uow.session)
        op1, _ = await ops.create(new_operation(), spec())
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "epic", "ACTIVE"))
        task1 = await tasks.create_task(NewTask(ORG_A, PRJ_A, op1.id, epic, "ANALYSIS", "analyse", "PROPOSED", "MANAGER", acceptance_criteria=("a", "b")))
        run1, _ = await runs.create(NewWorkerRun(ORG_A, PRJ_A, op1.id, task1.id, WDV, CPV, "in-1", "out-1"), spec("worker_run.created"))
        blocked = await ready.record(evaluation(run1.id, "BLOCKED", 1), [NewCheck("POLICY_OK", "FAIL", "HIGH", reason_code="POLICY_DENIED")])
        good = await seed_dispatch_evidence(uow.session, evaluation(run1.id, "READY", 2),
                                            [NewCheck("TASK_ACTIVE", "PASS", "INFO"), NewCheck("POLICY_OK", "PASS", "INFO")])
        run1 = await runs.get(run1.id)  # type: ignore[assignment]
    with pytest.raises(IntegrityError):  # the Gate outcome is BLOCKED: the run cannot start with it
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await WorkerRunRepository(uow.session).start(run1, blocked, spec("worker_run.started"))
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease', id::text, true)
            FROM execution.readiness_dispatch_leases WHERE worker_run_id=:run AND evaluation_id=:evaluation
        """), {"run": run1.id, "evaluation": good})
        await runs.start(run1, good, spec("worker_run.started"))
        await uow.session.execute(text("SET CONSTRAINTS agents.trg_worker_runs_starting_requires_lease IMMEDIATE"))
        run1 = await runs.get(run1.id)  # type: ignore[assignment]
        assert run1.started_with_readiness_evaluation_id == good and run1.status == "STARTING"
        await runs.transition(run1, "RUNNING", spec("worker_run.resumed"))
        run1 = await runs.get(run1.id)  # type: ignore[assignment]
        result_id = await runs._store_validated_result(run1, "out-1", {"summary": "findings"})
        await runs.transition(run1, "RESULT_SUBMITTED", spec("worker_run.result_submitted"), result_ref={"id": str(result_id)})
        for status, event_type in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
            before_review = await runs.get(run1.id)
            assert before_review is not None
            await runs.transition(before_review, status, spec(event_type))
        review_pending = await runs.get(run1.id)
        assert review_pending is not None
        if source_disposition == "COMPLETED":
            terminal = await runs.transition(review_pending, "COMPLETED", spec(
                "worker_run.completed", from_status="REVIEW_PENDING", to_status="COMPLETED",
            ))
        else:
            decided_before_findings = utc_now() - timedelta(seconds=1) if source_disposition == "LATE_FINDINGS" else None
            if source_disposition == "FUTURE_DECISION":
                decided_before_findings = utc_now() + timedelta(minutes=1)
            evidence: dict[str, Any] = {
                "reworkReasonCodes": [] if source_disposition == "MISSING_GAPS" else ["MISSING_ACCEPTANCE_EVIDENCE"],
                "derivedRunRequired": True,
            }
            if source_disposition == "WRONG_REVIEW":
                evidence["reviewId"] = str(uuid4())
            elif source_disposition != "NO_REVIEW":
                review_id = await qa_review_for_rework(world, uow.session, review_pending, result_id, with_findings=source_disposition != "NO_FINDINGS")
                evidence["reviewId"] = str(review_id)
            decision = spec(
                "worker_run.rework_required", actor_type="WORKER" if source_disposition == "WORKER_DECISION" else "MANAGER",
                actor_id=uuid4(), from_status="REVIEW_PENDING", to_status="REWORK_REQUIRED",
                data=evidence, occurred_at=decided_before_findings,
            )
            if source_disposition != "REWORK_REQUIRED":
                error = "fixture_no_rework_decision_audit" if source_disposition == "AUDIT_FAILURE" else "rework decision requires"
                with pytest.raises(IntegrityError, match=error):
                    async with uow.session.begin_nested():
                        await runs.transition(review_pending, "REWORK_REQUIRED", decision)
                        await uow.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                assert await runs.get(run1.id) == review_pending
                assert await uow.session.scalar(text("""
                    SELECT count(*) FROM agents.worker_run_events
                    WHERE worker_run_id=:run AND event_type='worker_run.rework_required'
                """), {"run": run1.id}) == 0
                return
            with pytest.raises(ProblemError) as unsupported_refs:
                await runs.transition(review_pending, "REWORK_REQUIRED", replace(decision, refs=(EventRef("Review", review_id),)))
            assert unsupported_refs.value.code is ErrorCode.VALIDATION_ERROR
            assert await runs.get(run1.id) == review_pending
            for raw_case, failure in (
                ("NO_HISTORY", "rework decision requires canonical Manager history"),
                ("ORPHAN_EVENT", "rework decision requires its terminal projection"),
                ("FUTURE_EVENT", "rework decision requires already recorded"),
                ("REWRITTEN_START", "rework decision requires an exact transition"),
                ("NO_OUTBOX", "rework decision requires its exact project Outbox event"),
                ("FORGED_OUTBOX", "rework decision requires its exact project Outbox event"),
            ):
                with pytest.raises(IntegrityError, match=failure):
                    async with uow.session.begin_nested():
                        occurred = await uow.session.scalar(text("SELECT clock_timestamp()"))
                        assert isinstance(occurred, datetime)
                        if raw_case == "NO_HISTORY":
                            await uow.session.execute(text("""
                                UPDATE agents.worker_runs SET status='REWORK_REQUIRED',finished_at=:finished_at,
                                    last_event_sequence=last_event_sequence+1,row_version=row_version+1 WHERE id=:run
                            """), {"finished_at": occurred, "run": run1.id})
                        else:
                            if raw_case == "FUTURE_EVENT":
                                occurred += timedelta(minutes=1)
                            updated = None if raw_case == "ORPHAN_EVENT" else {"status": "REWORK_REQUIRED", "finished_at": occurred}
                            if raw_case == "REWRITTEN_START":
                                assert updated is not None
                                updated["started_at"] = occurred + timedelta(seconds=1)
                            raw_event = await append_event(
                                uow.session, WORKER_RUN_KIND, aggregate_id=run1.id, organization_id=ORG_A, project_id=PRJ_A,
                                operation_id=op1.id, expected_version=review_pending.row_version,
                                spec=replace(decision, occurred_at=occurred), changes=updated,
                            )
                            if raw_case == "FORGED_OUTBOX":
                                forged = build_envelope(
                                    aggregate_type="WORKER_RUN", aggregate_id=run1.id, event_id=raw_event.event_id,
                                    sequence=raw_event.aggregate_sequence, version=raw_event.row_version, occurred_at=occurred,
                                    organization_id=ORG_A, project_id=PRJ_A, operation_id=op1.id, event_type=decision.event_type, schema_version=1,
                                    actor_type=decision.actor_type, actor_id=decision.actor_id, correlation_id=decision.correlation_id,
                                    causation_id=None, reason_code=None, from_status=decision.from_status, to_status=decision.to_status,
                                    details=evidence | {"reworkReasonCodes": ["FORGED_REASON"]}, refs=(),
                                )
                                await uow.session.execute(text("""
                                    INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                                        aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                                    VALUES (:id,:org,:project,:event,:destination,'WORKER_RUN',:run,:seq,'worker_run.rework_required',1,CAST(:envelope AS jsonb))
                                """), {"id": uuid4(), "org": ORG_A, "project": PRJ_A, "event": raw_event.event_id, "destination": DOMAIN_DESTINATION,
                                       "run": run1.id, "seq": raw_event.aggregate_sequence, "envelope": canonical_json(forged)})
                        await uow.session.execute(text("SET CONSTRAINTS agents.trg_worker_run_verify_rework_decision IMMEDIATE"))
                assert await runs.get(run1.id) == review_pending
            terminal = await runs.transition(review_pending, "REWORK_REQUIRED", decision)
            with pytest.raises(AggregateVersionConflict):
                await runs.transition(review_pending, "REWORK_REQUIRED", decision)
        for step in ("QUEUED", "RUNNING", "SUCCEEDED"):  # the legal path to a terminal Operation (State Machine v1.2)
            op1 = await OperationRepository(uow.session).get(op1.id)  # type: ignore[assignment]
            await OperationRepository(uow.session).transition(op1, step, spec(f"operation.{ {'QUEUED': 'queued', 'RUNNING': 'started', 'SUCCEEDED': 'succeeded'}[step] }"))
    with world.connect() as c:
        stored = c.execute("SELECT payload_hash, contract_version FROM agents.worker_results WHERE id=%s", [result_id]).fetchone()
        if source_disposition == "REWORK_REQUIRED":
            recorded = c.execute("""
                SELECT run.finished_at,event.occurred_at,event.actor_id,audit.actor_id,audit.details,queued.envelope
                FROM agents.worker_runs run
                JOIN agents.worker_run_events event ON event.worker_run_id=run.id AND event.event_id=%s
                JOIN audit.outbox_events queued ON queued.event_id=event.event_id AND queued.destination=%s
                JOIN audit.audit_events audit ON audit.object_id=run.id AND audit.action='WORKER_RUN_REWORK_REQUIRED'
                WHERE run.id=%s
            """, [terminal.event_id, DOMAIN_DESTINATION, run1.id]).fetchall()
            (finished_at, occurred_at, history_actor, audit_actor, metadata, envelope), = recorded
            assert finished_at == occurred_at and history_actor == audit_actor == decision.actor_id
            assert metadata == {"workerResultId": str(result_id), "reviewId": str(review_id), "decisionEventId": str(terminal.event_id)}
            validator = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
            validator.check(envelope)
    assert stored[0] == hashlib.sha256(b'{"summary":"findings"}').digest()  # type: ignore[index]

    for attempt in ("task", "run"):  # nothing new can be attached to a terminal Operation
        with pytest.raises(IntegrityError):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                if attempt == "task":
                    await TaskRepository(uow.session).create_task(NewTask(ORG_A, PRJ_A, op1.id, epic, "ANALYSIS", "late", "PROPOSED", "MANAGER"))
                else:
                    await WorkerRunRepository(uow.session).create(NewWorkerRun(ORG_A, PRJ_A, op1.id, task1.id, WDV, CPV, "in-1", "out-1"), spec("worker_run.created"))

    async with tenant_uow(api) as uow:  # ADR-034: rework = new root Operation + new Task (derived_from_task_id) + new WorkerRun (derived_from_worker_run_id)
        await uow.with_tenant(ORG_A, PRJ_A)
        op2, _ = await OperationRepository(uow.session).create(new_operation(), spec())
        task2 = await TaskRepository(uow.session).create_task(NewTask(ORG_A, PRJ_A, op2.id, epic, "ANALYSIS", "rework", "PROPOSED", "MANAGER", derived_from_task_id=task1.id))
        new_run = NewWorkerRun(
            ORG_A, PRJ_A, op2.id, task2.id, WDV, CPV, "in-1", "out-1",
            derived_from_worker_run_id=run1.id, derivation_reason="REWORK", attempt_number=2,
        )
        runs = WorkerRunRepository(uow.session)
        if source_disposition != "REWORK_REQUIRED":
            with pytest.raises(IntegrityError, match="rework requires the exact source"):
                async with uow.session.begin_nested():
                    await runs.create(new_run, spec("worker_run.created"))
            return
        unrelated_task = await TaskRepository(uow.session).create_task(
            NewTask(ORG_A, PRJ_A, op2.id, epic, "ANALYSIS", "unrelated", "PROPOSED", "MANAGER"),
        )
        with pytest.raises(IntegrityError, match="rework requires the exact source"):
            async with uow.session.begin_nested():
                await runs.create(replace(new_run, task_id=unrelated_task.id), spec("worker_run.created"))
        child_operation, _ = await OperationRepository(uow.session).create(new_operation(parent_operation_id=op1.id), spec())
        child_task = await TaskRepository(uow.session).create_task(
            NewTask(ORG_A, PRJ_A, child_operation.id, epic, "ANALYSIS", "child rework", "PROPOSED", "MANAGER", derived_from_task_id=task1.id),
        )
        with pytest.raises(IntegrityError, match="rework requires the exact source"):
            async with uow.session.begin_nested():
                await runs.create(replace(new_run, operation_id=child_operation.id, task_id=child_task.id), spec("worker_run.created"))
        run2_id = await materialize_rework_run(uow.session, decision_event_id=terminal.event_id, candidate=new_run)
        assert await materialize_rework_run(uow.session, decision_event_id=terminal.event_id, candidate=new_run) == run2_id
        run2 = await runs.get(run2_id)
        assert run2 is not None
        assert run2.status == "CREATED" and run2.started_with_readiness_evaluation_id is None
        with pytest.raises(AggregateVersionConflict):  # a stale task row cannot be overwritten
            await TaskRepository(uow.session).update_task(task2.id, task2.row_version + 7, title="x")
        assert await TaskRepository(uow.session).update_task(task2.id, task2.row_version, title="rework v2") == task2.row_version + 1
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        match = text("SELECT execution.matches_primary_worker_lineage(:org,:project,:child,:parent)")
        scope = {"org": ORG_A, "project": PRJ_A, "child": run2.id}
        assert await uow.session.scalar(match, scope | {"parent": run1.id})
        assert not await uow.session.scalar(match, scope | {"parent": None})
        assert not await uow.session.scalar(match, scope | {"parent": uuid4()})
        assert not await uow.session.scalar(match, scope | {"parent": run2.id})
        assert not await uow.session.scalar(match, scope | {"parent": run1.id, "child": run1.id})
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert not await uow.session.scalar(match, scope | {"parent": run1.id})
    with world.connect() as c:
        assert c.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", [run2.id]).fetchone() == (0,)  # the old result was neither moved nor reused
        assert c.execute("SELECT status FROM operations.operations WHERE id=%s", [op1.id]).fetchone() == ("SUCCEEDED",)
        assert c.execute("SELECT rework_source_event_id FROM agents.worker_runs WHERE id=%s", [run2.id]).fetchone() == (terminal.event_id,)
        history = c.execute("""
            SELECT event_id,event_type,causation_id,data FROM agents.worker_run_events WHERE worker_run_id=%s ORDER BY aggregate_sequence
        """, [run2.id]).fetchall()
        assert [row[1] for row in history] == ["worker_run.created", "worker_run.derived"]
        assert history[0][2] == terminal.event_id
        assert history[1][2:] == (terminal.event_id, {
            "sourceWorkerRunId": str(run1.id), "derivedWorkerRunId": str(run2.id), "derivationReason": "REWORK",
        })
        published = c.execute("""
            SELECT event_id,envelope FROM audit.outbox_events WHERE aggregate_id=%s AND destination=%s ORDER BY aggregate_sequence
        """, [run2.id, DOMAIN_DESTINATION]).fetchall()
        assert [row[0] for row in published] == [row[0] for row in history]
        validator = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
        for _, envelope in published:
            validator.check(envelope)
        assert c.execute("""
            SELECT details FROM audit.audit_events WHERE object_id=%s AND action='WORKER_RUN_REWORK_CREATED'
        """, [run2.id]).fetchall() == [({"sourceWorkerRunId": str(run1.id), "sourceEventId": str(terminal.event_id)},)]

    with pytest.raises(IntegrityError):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await WorkerRunRepository(uow.session).start(run2, good, spec("worker_run.started"))
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        new_gate = await seed_dispatch_evidence(uow.session, evaluation(run2.id), [NewCheck("TASK_ACTIVE", "PASS", "INFO")])
        assert new_gate != good
        await runs.start(run2, new_gate, spec("worker_run.started"))
        new_started = await runs.get(run2.id)
        assert new_started is not None and new_started.started_with_readiness_evaluation_id == new_gate
        own_result = await runs._store_validated_result(new_started, "out-1", {"summary": "reworked findings"})
    assert own_result != result_id
    for raw_case, failure in (
        ("NO_HISTORY", "rework requires its exact created and derived history"),
        ("NO_OUTBOX", "rework requires exact project Outbox events"),
        ("FORGED_CREATED", "rework requires exact project Outbox events"),
    ):
        raw_run = uuid4()
        with pytest.raises(IntegrityError, match=failure):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await uow.session.execute(text("""
                    INSERT INTO agents.worker_runs(id,organization_id,project_id,operation_id,task_id,worker_definition_version_id,
                        status,derived_from_worker_run_id,derivation_reason,context_package_version_id,input_contract_version,
                        output_contract_version,attempt_number)
                    VALUES (:id,:org,:project,:operation,:task,:definition,'CREATED',:source,'REWORK',:context,'in-1','out-1',3)
                """), {"id": raw_run, "org": ORG_A, "project": PRJ_A, "operation": op2.id, "task": task2.id,
                       "definition": WDV, "source": run1.id, "context": CPV})
                if raw_case != "NO_HISTORY":
                    occurred = utc_now()
                    created_data = {
                        "taskId": str(task2.id), "workerDefinitionVersionId": str(WDV),
                        "derivedFromWorkerRunId": str(run1.id), "derivationReason": "REWORK", "attemptNumber": 3,
                    }
                    raw_created = spec("worker_run.created", occurred_at=occurred, data=created_data)
                    appended = await append_event(
                        uow.session, WORKER_RUN_KIND, aggregate_id=raw_run, organization_id=ORG_A, project_id=PRJ_A,
                        operation_id=op2.id, expected_version=1, spec=raw_created,
                    )
                    await append_event(
                        uow.session, WORKER_RUN_KIND, aggregate_id=raw_run, organization_id=ORG_A, project_id=PRJ_A,
                        operation_id=op2.id, expected_version=appended.row_version,
                        spec=EventSpec("worker_run.derived", 1, "SYSTEM", raw_created.correlation_id, (DOMAIN_DESTINATION,), {
                            "sourceWorkerRunId": str(run1.id), "derivedWorkerRunId": str(raw_run), "derivationReason": "REWORK",
                        }, causation_id=terminal.event_id),
                    )
                    if raw_case == "FORGED_CREATED":
                        forged = build_envelope(
                            aggregate_type="WORKER_RUN", aggregate_id=raw_run, event_id=appended.event_id, sequence=1, version=appended.row_version,
                            occurred_at=occurred, organization_id=ORG_A, project_id=PRJ_A, operation_id=op2.id, event_type="worker_run.created",
                            schema_version=1, actor_type="SYSTEM", actor_id=None, correlation_id=raw_created.correlation_id, causation_id=None,
                            reason_code=None, from_status=None, to_status=None, details=created_data | {"derivedFromWorkerRunId": str(uuid4())}, refs=(),
                        )
                        await uow.session.execute(text("""
                            INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                                aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                            VALUES (:id,:org,:project,:event,:destination,'WORKER_RUN',:run,1,'worker_run.created',1,CAST(:envelope AS jsonb))
                        """), {"id": uuid4(), "org": ORG_A, "project": PRJ_A, "event": appended.event_id, "destination": DOMAIN_DESTINATION,
                               "run": raw_run, "envelope": canonical_json(forged)})
        with world.connect() as c:
            assert c.execute("SELECT count(*) FROM agents.worker_runs WHERE id=%s", [raw_run]).fetchone() == (0,)

    with world.connect() as c:
        c.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_rework_audit CHECK (action<>'WORKER_RUN_REWORK_CREATED') NOT VALID")
    try:
        with pytest.raises(IntegrityError, match="fixture_no_rework_audit"):
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                rejected, _ = await WorkerRunRepository(uow.session).create(replace(new_run, attempt_number=3), spec("worker_run.created"))
        with world.connect() as c:
            assert c.execute("SELECT count(*) FROM agents.worker_runs WHERE id=%s", [rejected.id]).fetchone() == (0,)
            assert c.execute("SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s", [rejected.id]).fetchone() == (0,)
            assert c.execute("SELECT count(*) FROM audit.outbox_events WHERE aggregate_id=%s", [rejected.id]).fetchone() == (0,)
            assert c.execute("SELECT payload FROM agents.worker_results WHERE id=%s", [result_id]).fetchone() == ({"summary": "findings"},)
    finally:
        with world.connect() as c:
            c.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_rework_audit")


async def test_dispatcher_claims_in_aggregate_order_leases_expire_and_quarantine_blocks_successors(world: Pg, engine_for):
    api, disp = engine_for("ai_res_api"), engine_for("ai_res_outbox_dispatcher")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        row, _ = await repo.create(new_operation(), spec())
        await repo.transition(row, "QUEUED", spec("operation.started"))
        other, _ = await repo.create(new_operation(), spec())

    async def claim(owner: str, limit: int = 10, lease: float = 30, max_attempts: int = 5) -> list[Any]:
        async with tenant_uow(disp) as uow:  # no tenant context: the dispatcher serves every tenant
            return await OutboxRepository(uow.session).claim(owner, limit, lease, max_attempts)

    first = await claim("d1")
    assert sorted((r.aggregate_sequence, r.aggregate_id == row.id) for r in first) == [(1, False), (1, True)]  # sequence 2 waits behind sequence 1
    assert await claim("d2") == []  # still leased by d1
    async with tenant_uow(disp) as uow:
        o = OutboxRepository(uow.session)
        seq1 = next(r for r in first if r.aggregate_id == row.id)
        assert not await o.mark_published(seq1.id, "someone-else", seq1.attempt_count)  # only the lease owner may publish
        assert not await o.mark_published(seq1.id, "d1", seq1.attempt_count + 1)  # the right owner with a token of another lease does not count
        assert await o.mark_published(seq1.id, "d1", seq1.attempt_count)
    nxt = await claim("d1")
    assert [(r.aggregate_id == row.id, r.aggregate_sequence) for r in nxt] == [(True, 2)]
    async with tenant_uow(disp) as uow:  # permanent failure of seq 2 -> quarantine; nothing after it may overtake (here: nothing else), and it is not re-claimed
        assert await OutboxRepository(uow.session).mark_failed(nxt[0].id, "d1", nxt[0].attempt_count, "SCHEMA_REJECTED", None, 5)
    assert await claim("d1") == []  # quarantined seq 2 is never re-claimed; `other` is still leased by d1
    other_row = next(r for r in first if r.aggregate_id == other.id)
    async with tenant_uow(disp) as uow:  # transient failure: back to PENDING in the future -> not claimable yet
        assert await OutboxRepository(uow.session).mark_failed(other_row.id, "d1", other_row.attempt_count, "TIMEOUT", utc_now() + timedelta(hours=1), 5)
    assert await claim("d1") == []
    with world.connect() as c:
        c.execute("UPDATE audit.outbox_events SET available_at = now() - interval '1 second' WHERE id = %s", [other_row.id])
    again = await claim("d3")
    assert [(r.id, r.attempt_count) for r in again] == [(other_row.id, 2)]
    with world.connect() as c:  # d3's lease expires (set explicitly: no wall-clock sleeping): another dispatcher reclaims it and d3 learns it lost ownership
        c.execute("UPDATE audit.outbox_events SET lease_until = now() - interval '1 second' WHERE id = %s", [other_row.id])
    reclaimed = await claim("d4")
    assert [r.id for r in reclaimed] == [other_row.id]
    async with tenant_uow(disp) as uow:
        assert not await OutboxRepository(uow.session).mark_published(other_row.id, "d3", again[0].attempt_count)
        assert await OutboxRepository(uow.session).mark_published(other_row.id, "d4", reclaimed[0].attempt_count)


async def test_concurrent_dispatchers_never_claim_the_same_row(world: Pg, engine_for):
    api, disp = engine_for("ai_res_api"), engine_for("ai_res_outbox_dispatcher")
    for _ in range(6):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await OperationRepository(uow.session).create(new_operation(), spec())

    async def claim(owner: str) -> set[UUID]:
        async with tenant_uow(disp) as uow:
            return {r.id for r in await OutboxRepository(uow.session).claim(owner, 3, 30, 5)}

    a, b = await asyncio.gather(claim("d1"), claim("d2"))
    assert not (a & b)  # never the same row twice
    rest = await claim("d3")  # a recheck under SKIP LOCKED may legitimately return fewer rows than the limit
    rest |= await claim("d3")
    assert len(a | b | rest) == 6  # every row was claimed exactly once across the three claims


async def test_inbox_dedupes_reports_anomalies_and_a_crash_before_commit_leaves_no_trace(world: Pg, engine_for):
    consumer, ev, agg = engine_for("ai_res_event_consumer"), uuid4(), uuid4()
    with pytest.raises(RuntimeError):
        async with tenant_uow(consumer) as uow:
            assert await InboxRepository(uow.session).receive("c1", ev, "OPERATION", agg, 1, H) is Delivery.FIRST
            raise RuntimeError("crash before commit")  # PERSIST-016 mechanics: the delivery was never recorded
    async with tenant_uow(consumer) as uow:
        inbox = InboxRepository(uow.session)
        assert await inbox.receive("c1", ev, "OPERATION", agg, 1, H) is Delivery.FIRST
        assert await inbox.receive("c1", ev, "OPERATION", agg, 1, H) is Delivery.STUCK  # received, still PROCESSING
        assert await inbox.receive("c2", ev, "OPERATION", agg, 1, H) is Delivery.FIRST  # per-consumer
    async with tenant_uow(consumer) as uow:
        inbox = InboxRepository(uow.session)
        assert await inbox.mark_processed("c1", ev) is True
        assert await inbox.receive("c1", ev, "OPERATION", agg, 1, H) is Delivery.DUPLICATE  # duplicate after processing = successful no-op
        assert await inbox.mark_processed("c1", ev) is False  # second completion is visible, not silent
        assert await inbox.quarantine("c1", ev, "TOO_LATE") is False  # PROCESSED is final
        assert await inbox.mark_processed("c1", uuid4()) is False  # unknown event
        assert await inbox.quarantine("c2", ev, "BAD_PAYLOAD") is True
    with pytest.raises(ProblemError) as differs:  # same event id, different content: an anomaly, not a duplicate
        async with tenant_uow(consumer) as uow:
            await InboxRepository(uow.session).receive("c1", ev, "OPERATION", agg, 1, b"\x08" * 32)
    with pytest.raises(ProblemError) as moved:
        async with tenant_uow(consumer) as uow:
            await InboxRepository(uow.session).receive("c1", ev, "OPERATION", agg, 2, H)
    assert differs.value.code == moved.value.code == ErrorCode.VALIDATION_ERROR
    with world.connect() as c:
        assert sorted(c.execute("SELECT consumer_name, status FROM audit.inbox_messages").fetchall()) == [("c1", "PROCESSED"), ("c2", "QUARANTINED")]
    with pytest.raises(DBAPIError):  # error codes are short codes, never free text such as str(exception)
        async with tenant_uow(consumer) as uow:
            free_text_event = uuid4()
            await InboxRepository(uow.session).receive("c3", free_text_event, "OPERATION", agg, 1, H)
            await InboxRepository(uow.session).quarantine("c3", free_text_event, "postgresql://u:p@h/db failed")


async def test_poison_outbox_row_is_quarantined_after_max_attempts_and_blocks_its_successors(world: Pg, engine_for):
    api, disp = engine_for("ai_res_api"), engine_for("ai_res_outbox_dispatcher")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        row, _ = await repo.create(new_operation(), spec())
        await repo.transition(row, "QUEUED", spec("operation.started"))  # sequence 2 waits behind sequence 1

    async def claim() -> list[Any]:
        async with tenant_uow(disp) as uow:
            return await OutboxRepository(uow.session).claim("d1", 10, 30, 2)

    for attempt in (1, 2):
        got = await claim()
        assert [(r.aggregate_sequence, r.attempt_count) for r in got] == [(1, attempt)]
        with world.connect() as c:
            c.execute("UPDATE audit.outbox_events SET lease_until = now() - interval '1 second' WHERE aggregate_id = %s AND aggregate_sequence = 1", [row.id])  # dispatcher crashed
    assert await claim() == []  # third claim: attempt cap reached -> quarantined, and sequence 2 stays blocked (no overtaking, no silent skip)
    with world.connect() as c:
        assert c.execute("SELECT aggregate_sequence, status, last_error_code FROM audit.outbox_events WHERE aggregate_id = %s ORDER BY 1", [row.id]).fetchall() == [
            (1, "QUARANTINED", "LEASE_EXPIRED_MAX_ATTEMPTS"), (2, "PENDING", None)]


async def test_transition_spec_must_describe_the_real_change_and_results_reject_secrets(world: Pg, engine_for):
    async with tenant_uow(engine_for("ai_res_api")) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        repo = OperationRepository(uow.session)
        row, _ = await repo.create(new_operation(), spec())
        for bad_spec, changes in ((spec(from_status="RUNNING"), {}), (spec(to_status="FAILED"), {}), (spec(), {"status": "SUCCEEDED"})):
            with pytest.raises(ValueError):
                await repo.transition(row, "QUEUED", bad_spec, **changes)
        with pytest.raises(ValueError, match="sensitive"):
            await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id, expected_version=row.row_version,
                               spec=spec(data={"detail": {"password": "x"}}))
        for bad in (spec(reason_code="free text, with a stack trace"), spec(refs=(EventRef("bad type!", uuid4()),)), spec(reason_code="lower_case")):
            with pytest.raises(ValueError):  # reason codes are machine codes, reference types are names: neither is a channel for free text
                await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id,
                                   expected_version=row.row_version, spec=bad)
        assert (await repo.get(row.id)).row_version == row.row_version  # type: ignore[union-attr]
        with pytest.raises(ValueError, match="naive"):
            await repo.transition(row, "QUEUED", spec(occurred_at=datetime(2026, 1, 1)))  # noqa: DTZ001 - the point of the test


async def test_persist_013_014_idempotency_replay_reuse_and_race(world: Pg, engine_for):
    api, key, fp = engine_for("ai_res_api"), b"\x0a" * 32, b"\x0b" * 32
    scope, exp = uuid4(), utc_now() + timedelta(days=1)

    async def begin(fingerprint: bytes = fp) -> Any:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await IdempotencyRepository(uow.session).begin(ORG_A, PRJ_A, "PROJECT", scope, key, "k1", fingerprint, exp)

    results = await asyncio.gather(*(begin() for _ in range(10)))  # 10 concurrent first requests with the same key
    assert [r.outcome for r in results].count(IdempotencyOutcome.NEW) == 1
    assert {r.outcome for r in results} <= {IdempotencyOutcome.NEW, IdempotencyOutcome.IN_PROGRESS}
    new = next(r for r in results if r.outcome == IdempotencyOutcome.NEW)
    assert await count(world, "SELECT count(*) FROM platform.idempotency_records WHERE scope_id=%s", scope) == 1
    with pytest.raises(ProblemError) as exc:  # PERSIST-014: same key, different request
        await begin(b"\x0c" * 32)
    assert exc.value.code == ErrorCode.IDEMPOTENCY_KEY_REUSED
    resource = uuid4()
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await IdempotencyRepository(uow.session).complete(new.id, "COMPLETED", "OPERATION", resource, 202, {"operationId": str(resource)})
        with pytest.raises(ProblemError) as again:  # a finished record cannot be completed again
            await IdempotencyRepository(uow.session).complete(new.id, "COMPLETED", "OPERATION", resource, 202, None)
        assert again.value.code == ErrorCode.AGGREGATE_VERSION_CONFLICT
    replay = await begin()
    assert (replay.outcome, replay.resource_id, replay.response_status, replay.response_body_ref) == (IdempotencyOutcome.REPLAY, resource, 202, {"operationId": str(resource)})


async def test_outbox_fencing_by_attempt_expired_lease_and_bounded_retry(world: Pg, engine_for):
    api, disp = engine_for("ai_res_api"), engine_for("ai_res_outbox_dispatcher")

    async def claim(owner: str, max_attempts: int = 4) -> Any:
        async with tenant_uow(disp) as uow:
            return await OutboxRepository(uow.session).claim(owner, 10, 30, max_attempts)

    async def status(row_id: UUID) -> str:
        with world.connect() as c:
            return str(c.execute("SELECT status FROM audit.outbox_events WHERE id=%s", [row_id]).fetchone()[0])  # type: ignore[index]

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await OperationRepository(uow.session).create(new_operation(), spec())
    (first,) = await claim("d1")
    with world.connect() as c:  # the lease expires, the dispatcher restarts under the SAME name and reclaims: the old handle must not work any more
        c.execute("UPDATE audit.outbox_events SET lease_until = now() - interval '1 second' WHERE id = %s", [first.id])
    async with tenant_uow(disp) as uow:
        assert not await OutboxRepository(uow.session).mark_published(first.id, "d1", first.attempt_count)  # expired and not yet reclaimed
    (second,) = await claim("d1")
    assert second.attempt_count == first.attempt_count + 1
    async with tenant_uow(disp) as uow:  # mark_failed is fenced like mark_published: another owner, or the right owner after the lease ran out, changes nothing
        assert not await OutboxRepository(uow.session).mark_failed(second.id, "d2", second.attempt_count, "TIMEOUT", utc_now(), 4)
    with world.connect() as c:
        c.execute("UPDATE audit.outbox_events SET lease_until = now() - interval '1 second' WHERE id = %s", [second.id])
    async with tenant_uow(disp) as uow:
        assert not await OutboxRepository(uow.session).mark_failed(second.id, "d1", second.attempt_count, "TIMEOUT", utc_now(), 4)
    assert await status(first.id) == "IN_FLIGHT"
    (second,) = await claim("d1")  # the expired lease is reclaimed: a new attempt, a fresh lease
    assert second.attempt_count == first.attempt_count + 2
    async with tenant_uow(disp) as uow:
        assert not await OutboxRepository(uow.session).mark_published(first.id, "d1", first.attempt_count)  # same owner name, stale attempt
        assert not await OutboxRepository(uow.session).mark_failed(first.id, "d1", first.attempt_count, "TIMEOUT", utc_now(), 4)
    assert await status(first.id) == "IN_FLIGHT"
    async with tenant_uow(disp) as uow:  # a transient failure within the budget goes back to PENDING (retry_at already due)
        assert await OutboxRepository(uow.session).mark_failed(second.id, "d1", second.attempt_count, "TIMEOUT", utc_now() - timedelta(seconds=1), 4)
    assert await status(first.id) == "PENDING"
    (third,) = await claim("d1")
    async with tenant_uow(disp) as uow:  # the budget (4 attempts) is spent: a transient error is quarantined instead of retrying forever
        assert await OutboxRepository(uow.session).mark_failed(third.id, "d1", third.attempt_count, "TIMEOUT", utc_now() - timedelta(seconds=1), 4)
    assert third.attempt_count == 4 and await status(first.id) == "QUARANTINED"
    assert await claim("d1") == []
    async with tenant_uow(disp) as uow:
        with pytest.raises(ValueError, match="machine code"):  # the stored error code is never an exception message (server DETAIL can carry digests/envelopes)
            await OutboxRepository(uow.session).mark_failed(third.id, "d1", third.attempt_count, "timeout: Failing row contains (...)", None, 4)


async def test_idempotency_expiry_key_id_and_project_mismatch_are_refused(world: Pg, engine_for):
    api, key, fp = engine_for("ai_res_api"), b"\x1a" * 32, b"\x1b" * 32
    scope = uuid4()

    async def begin(project: UUID | None = PRJ_A, key_id: str = "k1", expires: datetime | None = None) -> Any:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await IdempotencyRepository(uow.session).begin(ORG_A, project, "PROJECT", scope, key, key_id, fp, expires or utc_now() + timedelta(days=1))

    created = await begin()
    assert created.outcome == IdempotencyOutcome.NEW
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ValueError, match="sensitive"):  # the stored response is replayed to later callers: no secret-looking keys
            await IdempotencyRepository(uow.session).complete(created.id, "COMPLETED", "OPERATION", uuid4(), 202, {"token": "x"})
    assert (await begin()).outcome == IdempotencyOutcome.IN_PROGRESS  # control: the same context is a legitimate retry (and the record is still unfinished)
    with pytest.raises(ProblemError) as exc:  # another HMAC key must not replay this record
        await begin(key_id="k2")
    assert exc.value.code == ErrorCode.IDEMPOTENCY_KEY_REUSED
    with pytest.raises(DBAPIError):  # another project than the tenant context: RLS refuses the write first (WITH CHECK); the repository's own project comparison is a second barrier no RLS-visible row can reach
        await begin(project=None)
    scope = uuid4()  # expires_at is immutable (even for the owner): an expired record is created already expired
    assert (await begin(expires=utc_now() - timedelta(seconds=1))).outcome == IdempotencyOutcome.NEW
    with pytest.raises(ProblemError) as expired:  # an expired record is neither replayed nor treated as new (G-58: purge/takeover policy is undecided)
        await begin()
    assert expired.value.code == ErrorCode.IDEMPOTENCY_KEY_REUSED


async def test_stored_payloads_reject_secret_keys_and_empty_updates(world: Pg, engine_for):
    api = engine_for("ai_res_api")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        ops, tasks, runs = OperationRepository(uow.session), TaskRepository(uow.session), WorkerRunRepository(uow.session)
        op, _ = await ops.create(new_operation(), spec())
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "epic", "ACTIVE"))
        task = await tasks.create_task(NewTask(ORG_A, PRJ_A, op.id, epic, "ANALYSIS", "t", "PROPOSED", "MANAGER"))
        run, _ = await runs.create(NewWorkerRun(ORG_A, PRJ_A, op.id, task.id, WDV, CPV, "in-1", "out-1"), spec("worker_run.created"))
        ev = await seed_dispatch_evidence(uow.session, evaluation(run.id, "READY", 1), [NewCheck("TASK_ACTIVE", "PASS", "INFO")])
        await runs.start(run, ev, spec("worker_run.started"))
        started = await runs.get(run.id)
        assert started is not None
        for bad in ({"a": {"api_token": "x"}}, {"items": [{"password": "x"}]}, {"keyDigest": "x"}, {"secretCiphertext": "x"}):
            with pytest.raises(ValueError, match="sensitive"):  # the payload is checked before any SQL
                await runs._store_validated_result(started, "wip-1", bad)
        with pytest.raises(ValueError, match="sensitive"):  # persisted snapshots of the Gate are guarded too
            await ReadinessRepository(uow.session).record(evaluation(run.id, "READY", 2), [NewCheck("OTHER", "PASS", "INFO", details={"authorization": "x"})])
        with pytest.raises(ValueError, match="sensitive"):
            await ops.transition(op, "QUEUED", spec("operation.started"), result_ref={"credentials": "x"})
        with pytest.raises(ValueError, match="at least one change"):  # a bare version bump would invalidate other writers' If-Match for nothing
            await tasks.update_epic(epic, 1)
    with world.connect() as c:
        assert c.execute("SELECT count(*) FROM agents.worker_results").fetchone() == (0,)


async def test_a_reference_to_a_source_version_is_a_legitimate_event_reference(world: Pg, engine_for):
    """verification pass (security MEDIUM): `SourceVersion`/`source_id` name content, they are not content, and must not trip the secret-key guard."""
    async with tenant_uow(engine_for("ai_res_api")) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        row, _ = await OperationRepository(uow.session).create(new_operation(), spec())
        source = uuid4()
        legit = spec(refs=(EventRef("SourceVersion", source, uuid4()),), reason_code="SOURCE_CHANGED", data={"source_id": str(source)})
        appended = await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id,
                                      expected_version=row.row_version, spec=legit)
        assert appended.aggregate_sequence == 2
        with pytest.raises(ValueError, match="sensitive"):  # while a run-together secret key is now caught
            await append_event(uow.session, OPERATION_KIND, aggregate_id=row.id, organization_id=ORG_A, project_id=PRJ_A, operation_id=row.id,
                               expected_version=appended.row_version, spec=spec(data={"accesstoken": "x"}))
