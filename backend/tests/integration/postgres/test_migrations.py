"""PERSIST-001 (upgrade from empty), PERSIST-004 (autocommit_block / CONCURRENTLY), PERSIST-020-style lock safety, allowlist (DBM-002)."""
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from psycopg import errors
from psycopg.types.json import Jsonb

from ai_res.db.base import DOMAIN_SCHEMAS
from ai_res.orchestration.contracts import EXECUTION_ASSIGNMENT_REF, START_DESTINATION, workflow_id_for

from .conftest import BACKEND, Pg, alembic_config, run_audit
from .test_agents_execution_schema import new_eval, new_run, start
from .test_audit_platform_schema import outbox_sql
from .test_operations_work_schema import event_sql, new_epic, new_op, new_task

pytestmark = pytest.mark.postgres


def test_persist_001_upgrade_from_empty_reaches_head(empty_db: Pg, upgrade):
    upgrade()  # a REAL `alembic upgrade head` from an empty database: the audits below must not run on a template clone (CI-01, ADR-118)
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    with empty_db.connect() as c:
        assert c.execute("SELECT version_num FROM platform.alembic_version").fetchall() == [(head,)]
        schemas = {r[0] for r in c.execute("SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg\\_%' AND nspname <> 'information_schema'")}
        assert set(DOMAIN_SCHEMAS) <= schemas
        owners = c.execute(
            "SELECT nspname, pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = ANY(%s)", [list(DOMAIN_SCHEMAS)]
        ).fetchall()
        assert {o for _, o in owners} == {"ai_res_owner"} and len(owners) == 18
        assert run_audit(c, "postflight.sql") == []
        assert run_audit(c, "grants_audit.sql") == []
        assert run_audit(c, "rls_coverage.sql") == []


def test_g02_upgrade_preserves_project_from_previous_head(empty_db: Pg, upgrade):
    upgrade("c97e3bf386f1")
    with empty_db.connect() as c:
        organization = c.execute("INSERT INTO organization.organizations(id,name) VALUES (gen_random_uuid(),'Prior organization') RETURNING id").fetchone()[0]
        project = c.execute(
            "INSERT INTO project.projects(id,organization_id,name,project_type) "
            "VALUES (gen_random_uuid(),%s,'Prior project','GREENFIELD') RETURNING id", (organization,),
        ).fetchone()[0]

    upgrade()
    with empty_db.connect() as c:
        assert c.execute("SELECT organization_id,name FROM project.projects WHERE id=%s", (project,)).fetchone() == (organization, "Prior project")
        assert c.execute("SELECT version_num FROM platform.alembic_version").fetchone() == (
            ScriptDirectory.from_config(alembic_config()).get_current_head(),
        )
        assert run_audit(c, "grants_audit.sql") == []


@pytest.mark.parametrize("previous", ["0fb56c040117", "7d1c486e0124"])
def test_task_lifecycle_upgrade_preserves_materialized_task_history(empty_db: Pg, upgrade, previous):
    upgrade(previous)
    org, project, event = uuid4(), uuid4(), uuid4()
    with empty_db.connect() as connection, connection.transaction():
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", (org,))
        connection.execute(
            "INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", (project, org),
        )
        task = new_task(connection, org, project, new_op(connection, org, project), new_epic(connection, org, project))
        connection.execute("UPDATE work.tasks SET last_event_sequence=1,row_version=2 WHERE id=%s", (task,))
        connection.execute("""
            INSERT INTO work.task_events(event_id,task_id,aggregate_sequence,aggregate_version,event_type,schema_version,
                source,subject,occurred_at,correlation_id,actor_type,data)
            VALUES (%s,%s,1,2,'task.created',1,'urn:aires:tasks',%s,now(),%s,'MANAGER','{}')
        """, (event, task, f"tasks/{task}", uuid4()))
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT status,row_version FROM work.tasks WHERE id=%s", (task,)).fetchone() == ("PROPOSED", 2)
        assert connection.execute(
            "SELECT event_id,aggregate_sequence,event_type FROM work.task_events WHERE task_id=%s", (task,),
        ).fetchall() == [(event, 1, "task.created")]


def test_g03_upgrade_preserves_prior_readiness_evidence(empty_db: Pg, upgrade):
    upgrade("95ce548ce5b0")
    org, project = uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project)
        epic = new_epic(connection, org, project)
        task = new_task(connection, org, project, operation, epic)
        run = new_run(connection, org, project, operation, task)
        evaluation = new_eval(connection, run, status="EVALUATOR_ERROR", outcome=None, without_time=True)
        historical = new_eval(connection, run, number=2, status="EVALUATOR_ERROR", outcome="READY", without_time=True)
        started = new_run(connection, org, project, operation, task)
        started_with = new_eval(connection, started)
        start(connection, started, started_with)

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(
            "SELECT worker_run_id,evaluation_status,gate_outcome,evaluated_at FROM execution.readiness_evaluations WHERE id=%s", [evaluation],
        ).fetchone() == (run, "EVALUATOR_ERROR", None, None)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluation_events").fetchone() == (0,)
        assert connection.execute("SELECT worker_run_id,evaluation_id FROM execution.legacy_worker_run_starts").fetchall() == [(started, started_with)]
        assert connection.execute(
            "SELECT gate_outcome,ready_snapshot FROM execution.readiness_evaluations WHERE id=%s", [historical],
        ).fetchone() == ("READY", None)
        assert connection.execute(
            "SELECT evaluation_status,gate_outcome,ready_snapshot FROM execution.readiness_evaluations WHERE id=%s", [started_with],
        ).fetchone() == ("COMPLETED", "READY", None)
        with pytest.raises(errors.CheckViolation):
            new_eval(connection, run, number=3, status="EVALUATOR_ERROR", outcome="READY", without_time=True)
        assert run_audit(connection, "postflight.sql") == []


@pytest.mark.parametrize("previous", ["fe4982db0082", "9dd5214c0086", "c9216f4b0087", "4bf03c1d0088"])
def test_g03_result_submission_upgrade_preserves_legacy_result(empty_db: Pg, upgrade, previous):
    upgrade(previous)
    org, project, result_id = uuid4(), uuid4(), uuid4()
    payload = {"summary": "Previously stored result"}
    prior_notices = []
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        run = new_run(connection, org, project, operation, task)
        evaluation = new_eval(connection, run)
        start(connection, run, evaluation)
        connection.execute("""
            INSERT INTO agents.worker_results(id,organization_id,project_id,worker_run_id,contract_version,payload,payload_hash)
            VALUES (%s,%s,%s,%s,'out-1',%s,%s)
        """, [result_id, org, project, run, Jsonb(payload), bytes(32)])
        if previous == "4bf03c1d0088":
            notice_id = uuid4()
            notice = {"message": "Earlier notice"}
            connection.execute("""
                INSERT INTO agents.worker_notices(organization_id,project_id,worker_run_id,id,evaluation_id,contract_version,
                    notice_type,payload,payload_hash) VALUES (%s,%s,%s,%s,%s,'1.1','BLOCKER',%s,%s)
            """, [org, project, run, notice_id, evaluation, Jsonb(notice), bytes(32)])
            prior_notices.append((notice_id, notice, None))

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT id,payload FROM agents.worker_results WHERE worker_run_id=%s", [run]).fetchone() == (result_id, payload)
        assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.worker_result_submission_receipts").fetchone() == (0,)
        assert connection.execute("SELECT id,payload,coordination_request_id FROM agents.worker_notices").fetchall() == prior_notices
        assert connection.execute("SELECT count(*) FROM execution.worker_notice_submission_receipts").fetchone() == (0,)
        assert connection.execute("""
            SELECT has_function_privilege(
                'ai_res_worker_platform_api','platform.append_worker_result_submitted(uuid,uuid,uuid,uuid,uuid)','EXECUTE'
            )
        """).fetchone() == (False,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_coordination_upgrade_keeps_legacy_request_and_decisions(empty_db: Pg, upgrade):
    upgrade("c9216f4b0087")
    org, project, request_id = uuid4(), uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        epic = new_epic(connection, org, project)
        task = new_task(connection, org, project, operation, epic)
        prior, new, another = [new_run(connection, org, project, operation, task) for _ in range(3)]
        grant_scope = Jsonb({"resources": [], "actions": ["worker_run.store_notice"], "tools": [], "modelProfileId": str(uuid4()),
                             "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "b1"})
        grants = {run: uuid4() for run in (prior, new, another)}
        for run, grant in grants.items():
            connection.execute("""
                INSERT INTO execution.worker_run_grants(id,organization_id,project_id,worker_run_id,policy_version,scope_snapshot,scope_hash,expires_at)
                SELECT %s,%s,%s,%s,'p1',scope,sha256(convert_to(scope::text,'UTF8')),now()+interval '1 hour' FROM (SELECT %s::jsonb AS scope) fixture
            """, [grant, org, project, run, grant_scope])

    def proposal(run):
        return (org, project, run, request_id, task, epic, grants[run], Jsonb({
            "projectId": str(project), "sourceWorkerRunId": str(run), "coordinationRequestId": str(request_id), "taskId": str(task),
            "epicId": str(epic), "requestType": "CONSULTATION", "targetCapability": "SYSTEM_ANALYSIS",
        }), bytes(32), str(request_id), uuid4())

    with empty_db.connect() as connection:
        connection.execute("""
            INSERT INTO agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id,task_id,epic_id,
                source_grant_id,request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'CONSULTATION',%s,%s,%s,now(),now(),%s)
        """, proposal(prior))
    upgrade("d39b9c8f0089")
    forged_event_id = uuid4()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT source_worker_run_id,id,requested_event_id FROM agents.worker_coordination_requests").fetchall() == [
            (prior, request_id, None),
        ]
        assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE aggregate_type='WORKER_COORDINATION_REQUEST'").fetchone() == (0,)
        expected = set()
        for run in (new, another):
            event_id = connection.execute("""
                INSERT INTO agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id,task_id,epic_id,
                    source_grant_id,request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id,requested_event_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'CONSULTATION',%s,%s,%s,now(),now(),%s,%s) RETURNING requested_event_id
            """, (*proposal(run), forged_event_id)).fetchone()[0]
            assert event_id not in (None, request_id, forged_event_id)
            expected.add((event_id, str(request_id), str(run)))
        assert len({row[0] for row in expected}) == 2
        assert set(connection.execute("""
            SELECT event_id,envelope#>>'{data,coordinationRequestId}',envelope#>>'{data,sourceWorkerRunId}' FROM audit.outbox_events
            WHERE aggregate_type='WORKER_COORDINATION_REQUEST'
        """).fetchall()) == expected
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE action='WORKER_COORDINATION_REQUESTED' AND object_id=%s
        """, [request_id]).fetchone() == (2,)
        managers = {run: uuid4() for run in (prior, new, another)}
        for run in (prior, new):
            connection.execute("""
                INSERT INTO agents.worker_coordination_manager_decisions
                    (organization_id,project_id,source_worker_run_id,request_id,id,manager_id,outcome,rationale)
                VALUES (%s,%s,%s,%s,%s,%s,'APPROVE','Existing Manager decision')
            """, [org, project, run, request_id, managers[run], uuid4()])

    upgrade()
    with empty_db.connect() as connection:
        assert set(connection.execute("""
            SELECT source_worker_run_id,id,decision_event_id FROM agents.worker_coordination_manager_decisions
        """).fetchall()) == {(run, managers[run], None) for run in (prior, new)}
        assert connection.execute("""
            SELECT count(*) FROM audit.outbox_events WHERE event_type='worker.coordination.decision_recorded'
        """).fetchone() == (0,)
        manager_event_id, timestamp_assigned = connection.execute("""
            INSERT INTO agents.worker_coordination_manager_decisions
                (organization_id,project_id,source_worker_run_id,request_id,id,manager_id,outcome,rationale,decision_event_id,decided_at)
            VALUES (%s,%s,%s,%s,%s,%s,'APPROVE','New Manager decision',%s,'2000-01-01')
            RETURNING decision_event_id,decided_at>=statement_timestamp()
        """, [org, project, another, request_id, managers[another], uuid4(), forged_event_id]).fetchone()
        assert manager_event_id not in (None, forged_event_id, managers[another])
        assert timestamp_assigned
        published_ids = {}
        for run in (prior, new, another):
            published_ids[run], = connection.execute("""
                INSERT INTO agents.worker_coordination_policy_decisions
                    (organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,manager_outcome,effect,policy_version,reason_code)
                VALUES (%s,%s,%s,%s,%s,%s,'APPROVE','DENY','fixture','FIXTURE') RETURNING decision_event_id
            """, [org, project, run, request_id, uuid4(), managers[run]]).fetchone()
        assert published_ids[prior] is None
        streams = {run: event for run, event in connection.execute("""
            SELECT source_worker_run_id,requested_event_id FROM agents.worker_coordination_requests
        """)}
        assert set(connection.execute("""
            SELECT event_id,aggregate_id,aggregate_sequence,envelope#>>'{data,policyDecision}'
            FROM audit.outbox_events WHERE event_type='worker.coordination.decision_recorded'
        """).fetchall()) == {
            (published_ids[new], streams[new], 2, "DENY"),
            (manager_event_id, streams[another], 2, "PENDING"),
            (published_ids[another], streams[another], 3, "DENY"),
        }
        assert set(connection.execute("""
            SELECT details->>'sourceWorkerRunId',action FROM audit.audit_events
            WHERE action IN ('WORKER_COORDINATION_MANAGER_DECIDED','WORKER_COORDINATION_POLICY_DECIDED')
        """).fetchall()) == {(str(run), "WORKER_COORDINATION_POLICY_DECIDED") for run in (prior, new, another)} | {
            (str(another), "WORKER_COORDINATION_MANAGER_DECIDED"),
        }
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_start_fences_preserve_existing_work(empty_db: Pg, upgrade):
    upgrade("b2f041da785e")
    org, project = uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        started = new_run(connection, org, project, operation, task)
        evaluation = new_eval(connection, started)
        start(connection, started, evaluation)
        connection.execute("""
            UPDATE operations.operations SET status='CANCEL_REQUESTED',cancel_requested_at=now(),row_version=row_version+1 WHERE id=%s
        """, [operation])

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(
            "SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s", [started],
        ).fetchone() == ("STARTING", evaluation)
        with pytest.raises(errors.IntegrityConstraintViolation, match="cannot create a WorkerRun during cancellation"):
            new_run(connection, org, project, operation, task)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_completion_upgrade_preserves_prior_terminal_history(empty_db: Pg, upgrade):
    upgrade("2e7a50cd0090")
    org, project, event_id, correlation = (uuid4() for _ in range(4))
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        run = new_run(connection, org, project, operation, task)
        start(connection, run, new_eval(connection, run))
        with connection.transaction():
            version, = connection.execute("""
                UPDATE agents.worker_runs SET status='COMPLETED',finished_at=clock_timestamp(),
                    last_event_sequence=1,row_version=row_version+1 WHERE id=%s RETURNING row_version
            """, [run]).fetchone()
            connection.execute("""
                INSERT INTO agents.worker_run_events(event_id,worker_run_id,aggregate_sequence,aggregate_version,event_type,schema_version,
                    source,subject,occurred_at,correlation_id,actor_type,from_status,to_status,data)
                VALUES (%s,%s,1,%s,'worker_run.completed',1,'urn:aires:worker-runs',%s,clock_timestamp(),
                    %s,'MANAGER','REVIEW_PENDING','COMPLETED','{}')
            """, [event_id, run, version, f"worker-runs/{run}", correlation])
        prior = connection.execute("""
            SELECT worker_run_id,aggregate_version,occurred_at,correlation_id,data FROM agents.worker_run_events WHERE event_id=%s
        """, [event_id]).fetchone()

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("""
            SELECT worker_run_id,aggregate_version,occurred_at,correlation_id,data,coordination_completion_event_id
            FROM agents.worker_run_events WHERE event_id=%s
        """, [event_id]).fetchone() == (*prior, None)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [run]).fetchone() == ("COMPLETED",)
        assert connection.execute("""
            SELECT count(*) FROM audit.outbox_events WHERE event_type='worker.coordination.completed'
        """).fetchone() == (0,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_quota_upgrade_preserves_protected_notice_authority(empty_db: Pg, upgrade):
    upgrade("6a531deb0091")
    signature = ("platform.store_worker_coordination_notice(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,"
                 "jsonb,text,text,text,uuid,integer,integer,interval,text,timestamptz)")
    configuration = "SELECT oid,proowner,prosecdef,proacl,proconfig,provolatile FROM pg_proc WHERE oid=%s::regprocedure"
    with empty_db.connect() as connection:
        before = connection.execute(configuration, [signature]).fetchone()
        assert before is not None

    upgrade()
    counter = "agents.count_outstanding_worker_coordination(uuid,uuid,uuid,uuid)"
    with empty_db.connect() as connection:
        assert connection.execute(configuration, [signature]).fetchone() == before
        assert connection.execute("""
            SELECT has_function_privilege('ai_res_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE'),
                   (SELECT prosecdef FROM pg_proc WHERE oid=%s::regprocedure)
        """, [counter] * 4).fetchone() == (True, False, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_rework_upgrade_preserves_prior_derivation_without_inventing_evidence(empty_db: Pg, upgrade):
    upgrade("91f29b6e0092")
    org, project = uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        source = new_run(connection, org, project, operation, task)
        legacy = new_run(connection, org, project, operation, task, derived=source, reason="REWORK")
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("""
            SELECT derived_from_worker_run_id,derivation_reason,rework_source_event_id FROM agents.worker_runs WHERE id=%s
        """, [legacy]).fetchone() == (source, "REWORK", None)
        assert connection.execute("""
            UPDATE agents.worker_runs SET deadline_at=clock_timestamp()+interval '1 hour',row_version=row_version+1
            WHERE id=%s RETURNING rework_source_event_id
        """, [legacy]).fetchone() == (None,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_REWORK_CREATED'").fetchone() == (0,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_rework_decision_upgrade_preserves_prior_terminal_history(empty_db: Pg, upgrade):
    upgrade("329fe6ba0093")
    org, project, event_id, correlation = (uuid4() for _ in range(4))
    configuration = "SELECT oid,proowner,proacl,prosecdef,proconfig FROM pg_proc WHERE oid='agents.bind_worker_rework_source()'::regprocedure"
    with empty_db.connect() as connection:
        previous_authority = connection.execute(configuration).fetchone()
        assert previous_authority is not None
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        run = new_run(connection, org, project, operation, task)
        start(connection, run, new_eval(connection, run))
        with connection.transaction():
            version, occurred = connection.execute("""
                UPDATE agents.worker_runs SET status='REWORK_REQUIRED',finished_at=clock_timestamp(),
                    last_event_sequence=1,row_version=row_version+1 WHERE id=%s RETURNING row_version,finished_at
            """, [run]).fetchone()
            connection.execute("""
                INSERT INTO agents.worker_run_events(event_id,worker_run_id,aggregate_sequence,aggregate_version,event_type,schema_version,
                    source,subject,occurred_at,correlation_id,actor_type,from_status,to_status,data)
                VALUES (%s,%s,1,%s,'worker_run.rework_required',1,'urn:aires:worker-runs',%s,%s,%s,'MANAGER','REVIEW_PENDING','REWORK_REQUIRED','{}')
            """, [event_id, run, version, f"worker-runs/{run}", occurred, correlation])

    upgrade()
    helper = "agents.worker_rework_review_ref(uuid,uuid,uuid,uuid,timestamptz,jsonb)"
    with empty_db.connect() as connection:
        assert connection.execute(configuration).fetchone() == previous_authority
        assert connection.execute("""
            SELECT status,finished_at FROM agents.worker_runs WHERE id=%s
        """, [run]).fetchone() == ("REWORK_REQUIRED", occurred)
        assert connection.execute("""
            SELECT worker_run_id,occurred_at,correlation_id,data FROM agents.worker_run_events WHERE event_id=%s
        """, [event_id]).fetchone() == (run, occurred, correlation, {})
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_REWORK_REQUIRED'
        """).fetchone() == (0,)
        assert connection.execute("""
            SELECT has_function_privilege('ai_res_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',%s,'EXECUTE')
        """, [helper] * 3).fetchone() == (True, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_standard_rework_upgrade_preserves_verification_without_creating_review(empty_db: Pg, upgrade):
    upgrade("45bd2eca0094")
    org, project, result, verification = (uuid4() for _ in range(4))
    signature = "agents.worker_rework_review_ref(uuid,uuid,uuid,uuid,timestamptz,jsonb)"
    function_authority = "SELECT oid,proowner,proacl,prosecdef,proconfig,provolatile FROM pg_proc WHERE oid=%s::regprocedure"
    with empty_db.connect() as connection:
        authority = connection.execute(function_authority, [signature]).fetchone()
        assert authority is not None
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        operation = new_op(connection, org, project, status="RUNNING")
        task = new_task(connection, org, project, operation, new_epic(connection, org, project))
        run = new_run(connection, org, project, operation, task)
        start(connection, run, new_eval(connection, run))
        connection.execute("""
            INSERT INTO agents.worker_results(id,organization_id,project_id,worker_run_id,contract_version,payload,payload_hash)
            VALUES (%s,%s,%s,%s,'out-1','{}',%s)
        """, [result, org, project, run, bytes(32)])
        recorded_at, = connection.execute("""
            INSERT INTO governance.worker_result_verifications (
                id,organization_id,project_id,source_worker_run_id,source_result_id,verification_mode,risk_tier,verification_status,
                human_approval_required,escalation_required,input_hash,evidence_snapshot
            ) VALUES (%s,%s,%s,%s,%s,'STANDARD','LOW','UNVERIFIED',false,false,%s,'{}') RETURNING recorded_at
        """, [verification, org, project, run, result, bytes(32)]).fetchone()
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(function_authority, [signature]).fetchone() == authority
        assert connection.execute("""
            SELECT source_result_id,recorded_at,evidence_snapshot FROM governance.worker_result_verifications WHERE id=%s
        """, [verification]).fetchone() == (result, recorded_at, {})
        assert connection.execute("SELECT count(*) FROM governance.worker_manager_rework_reviews").fetchone() == (0,)
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_api','governance.worker_manager_rework_reviews','SELECT,INSERT'),
                   has_table_privilege('ai_res_worker_platform_api','governance.worker_manager_rework_reviews','SELECT,INSERT'),
                   has_table_privilege('ai_res_platform_api','governance.worker_manager_rework_reviews','SELECT,INSERT')
        """).fetchone() == (True, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_upgrade_backfills_only_the_exact_assigned_outbox_route(empty_db: Pg, upgrade):
    upgrade("4dd4da8ee5c2")
    org, project, assignment, invalid_assignment = (uuid4() for _ in range(4))
    with empty_db.connect(autocommit=False) as c:
        c.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", (org,))
        c.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", (project, org))
        exact = new_op(c, org, project, op_type="MANAGER_MESSAGE")
        forged = new_op(c, org, project, op_type="MANAGER_MESSAGE")
        invalid = new_op(c, org, project, op_type="MANAGER_MESSAGE")
        for operation, target, namespace in ((exact, assignment, "blue"), (invalid, invalid_assignment, "Invalid_History")):
            c.execute("""
                INSERT INTO platform.operation_execution_assignments(id,organization_id,project_id,operation_id,workflow_id,workflow_type,
                    namespace,task_queue,workflow_contract_version,input_digest,correlation_id,allowed_actions)
                VALUES (%s,%s,%s,%s,%s,'ManagerIntakeWorkflow',%s,'ai-res-manager',1,%s,%s,ARRAY['operation.acknowledge_start'])
            """, (target, org, project, operation, workflow_id_for(operation), namespace, b"h" * 32, uuid4()))
        statement = outbox_sql(dest=START_DESTINATION).replace(
            "'aggregateSequence', p.seq)", "'aggregateSequence', p.seq, 'refs', %s::jsonb)",
        )
        for operation, target in ((exact, assignment), (forged, assignment), (invalid, invalid_assignment)):
            refs = Jsonb([{"resourceType": EXECUTION_ASSIGNMENT_REF, "resourceId": str(target)}])
            event = uuid4()
            c.execute("UPDATE operations.operations SET last_event_sequence=1,row_version=row_version+1 WHERE id=%s", (operation,))
            c.execute(event_sql(1), (event, operation, uuid4()))
            c.execute(statement, (refs, uuid4(), org, project, event, operation, 1))
        c.execute("UPDATE audit.outbox_events SET status='QUARANTINED',attempt_count=4,last_error_code='PUBLISH_FAILED' WHERE aggregate_id=%s", (exact,))

    upgrade()
    with empty_db.connect() as c:
        rows = c.execute("""
            SELECT aggregate_id,dispatch_assignment_id,dispatch_namespace,status,attempt_count,last_error_code FROM audit.outbox_events
        """).fetchall()
        assert set(rows) == {
            (exact, assignment, "blue", "QUARANTINED", 4, "PUBLISH_FAILED"),
            (forged, None, None, "QUARANTINED", 0, "OUTBOX_ROUTE_UNRESOLVED"),
            (invalid, None, None, "QUARANTINED", 0, "OUTBOX_ROUTE_UNRESOLVED"),
        }
        assert run_audit(c, "grants_audit.sql") == []
    with empty_db.connect("ai_res_api", autocommit=False) as c:
        c.execute("SELECT set_config('app.organization_id',%s,true),set_config('app.project_id',%s,true)", (str(org), str(project)))
        assert c.execute("SELECT replay_count FROM audit.inspect_assigned_start_replay(%s)", (exact,)).fetchall() == [(0,)]
        assert c.execute("SELECT replay_count FROM audit.inspect_assigned_start_replay(%s)", (invalid,)).fetchall() == []
        event = c.execute("SELECT event_id FROM operations.operation_events WHERE operation_id=%s", (invalid,)).fetchone()[0]
        with pytest.raises(errors.CheckViolation, match="ck_outbox_assigned_route_resolved"):
            c.execute(statement, (refs, uuid4(), org, project, event, invalid, 1))
        c.rollback()
    with empty_db.connect("ai_res_outbox_dispatcher") as c, pytest.raises(errors.InsufficientPrivilege):
        c.execute("UPDATE audit.outbox_events SET dispatch_namespace='red' WHERE aggregate_id=%s", (exact,))


def test_g03_coordination_upgrade_preserves_issued_manager_actions(empty_db: Pg, upgrade):
    upgrade("70e337af0110")
    org, project = uuid4(), uuid4()
    plan_actions = ["operation.acknowledge_start", "plan.materialize_tasks", "plan.read_worker_dispatch"]
    coordination = ["manager.read_coordination_request", "manager.record_coordination_decision"]

    def insert_assignment(connection, workflow: str, major: int, actions: list[str]):
        operation_type = "PLAN_EXECUTION" if workflow == "PlanExecutionWorkflow" else "MANAGER_MESSAGE"
        operation = new_op(connection, org, project, op_type=operation_type)
        assignment = uuid4()
        connection.execute("""
            INSERT INTO platform.operation_execution_assignments(
                id,organization_id,project_id,operation_id,workflow_id,workflow_type,namespace,task_queue,
                workflow_contract_version,input_digest,correlation_id,allowed_actions
            ) VALUES (%s,%s,%s,%s,%s,%s,'fixture','ai-res-manager',%s,%s,%s,%s::text[])
        """, (assignment, org, project, operation, workflow_id_for(operation), workflow, major, bytes(32), uuid4(), actions))
        return assignment

    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        previous = insert_assignment(connection, "PlanExecutionWorkflow", 2, plan_actions)
        for action in coordination:
            with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
                insert_assignment(connection, "PlanExecutionWorkflow", 2, plan_actions + [action])

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(
            "SELECT allowed_actions FROM platform.operation_execution_assignments WHERE id=%s", (previous,),
        ).fetchone() == (plan_actions,)
        insert_assignment(connection, "PlanExecutionWorkflow", 2, plan_actions + coordination)
        for workflow in ("PlanExecutionWorkflow", "ManagerIntakeWorkflow"):
            for action in coordination:
                with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
                    insert_assignment(connection, workflow, 1, ["operation.acknowledge_start", action])
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_plan_wake_upgrade_preserves_native_audit_and_creates_no_authority(empty_db: Pg, upgrade):
    upgrade("fc20a1240111")
    event, correlation = uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("""
            INSERT INTO platform.platform_auth_events(id,correlation_id,reason,action)
            VALUES (%s,%s,'AUTHORIZED','CHECK_TASK')
        """, (event, correlation))
        assert connection.execute("SELECT to_regclass('platform.plan_dispatch_wakes')").fetchone() == (None,)
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("""
            SELECT correlation_id,reason,action FROM platform.platform_auth_events WHERE id=%s
        """, (event,)).fetchone() == (correlation, "AUTHORIZED", "CHECK_TASK")
        assert connection.execute("SELECT count(*) FROM platform.plan_dispatch_wakes").fetchone() == (0,)
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_api','platform.plan_dispatch_wakes','SELECT,INSERT,UPDATE'),
                   has_table_privilege('ai_res_platform_api','platform.plan_dispatch_wakes','SELECT,INSERT,UPDATE'),
                   has_function_privilege('ai_res_platform_api','platform.stage_plan_dispatch_wake(uuid,boolean)','EXECUTE'),
                   has_function_privilege('ai_res_api','platform.matches_plan_dispatch_wake(uuid,uuid,uuid,text,uuid)','EXECUTE')
        """).fetchone() == (False, False, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_primary_delivery_upgrade_adds_only_scoped_reader(empty_db: Pg, upgrade):
    signature = "platform.read_worker_primary_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid,integer,integer,double precision)"
    upgrade("5b31d2ab0112")
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)", [signature]).fetchone() == (None,)
        qa_signature = signature.replace("read_worker_primary_delivery", "read_worker_qa_model_delivery")
        prior_qa = connection.execute("SELECT pg_get_functiondef(%s::regprocedure)", [qa_signature]).fetchone()
    upgrade("bc8fad210113")
    with empty_db.connect() as connection:
        assert connection.execute("SELECT pg_get_functiondef(%s::regprocedure)", [qa_signature]).fetchone() == prior_qa
        assert connection.execute(
            "SELECT has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE')", [signature],
        ).fetchone() == (True,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_primary_budget_upgrade_preserves_budget_entrypoints(empty_db: Pg, upgrade):
    args = "(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,uuid,bigint,numeric)"
    entries = [f"execution.{name}{args}" for name in ("reserve_assigned_worker_model_budget", "matches_assigned_worker_model_dispatch")]
    helper = "execution.read_assigned_worker_budget_input(text,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
    upgrade("bc8fad210113")
    with empty_db.connect() as connection:
        definitions = [connection.execute("SELECT pg_get_functiondef(%s::regprocedure)", [entry]).fetchone() for entry in entries]
    upgrade("7dde04ca0114")
    with empty_db.connect() as connection:
        assert [connection.execute("SELECT pg_get_functiondef(%s::regprocedure)", [entry]).fetchone() for entry in entries] == definitions
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, [helper]).fetchall() == []
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_g03_primary_rework_upgrade_keeps_worker_permissions(empty_db: Pg, upgrade):
    lineage = "execution.matches_primary_worker_lineage(uuid,uuid,uuid,uuid)"
    upgrade("7dde04ca0114")
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)", [lineage]).fetchone() == (None,)
    upgrade("d752a8e30115")
    with empty_db.connect() as connection:
        assert connection.execute(
            "SELECT has_function_privilege('ai_res_api',%s,'EXECUTE'), "
            "has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE'), "
            "has_function_privilege('ai_res_platform_api',%s,'EXECUTE')",
            [lineage] * 3,
        ).fetchone() == (True, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_upgrade_is_idempotent_at_head(migrated: Pg):
    command.upgrade(alembic_config(), "head")
    with migrated.connect() as c:
        assert c.execute("SELECT count(*) FROM platform.alembic_version").fetchone() == (1,)


@pytest.mark.parametrize(("previous", "action"), [
    ("382befc90d62", "CHECK_TASK"),
    ("13f3c5d9b7a2", "AUTHORIZE_RECONCILIATION_DESCRIBE"),
    ("7dcb4f29a2e1", "AUTHORIZE_BOUND_STATUS"),
    ("a47ca6b2015f", "AUTHORIZE_BOUND_STATUS"),
    ("a8cbf2106367", "AUTHORIZE_BOUND_CANCEL"),
    ("e5f9bd840c72", "REGISTER_WORKER_ACTIVITY"),
    ("a91c5ef7063d", "AUTHORIZE_WORKER_SCHEDULE"),
    ("8d7c6b59fa20", "REGISTER_WORKER_ACTIVITY"),
    ("4e8bc21f760a", "CHECK_WORKER_ACTIVITY_REPLY"),
    ("cf42ad86be19", "CHECK_WORKER_ACTIVITY_REPLY"),
    ("5ce321db8a97", "CHECK_WORKER_ACTIVITY_REPLY"),
    ("02c842bcbb41", "CHECK_WORKER_ACTIVITY_REPLY"),
])
def test_native_reconciliation_upgrade_preserves_existing_audit(empty_db: Pg, upgrade, previous, action):
    upgrade(previous)
    with empty_db.connect("ai_res_platform_api") as connection:
        connection.execute("""
            INSERT INTO platform.platform_auth_events(id,correlation_id,reason,action)
            VALUES (gen_random_uuid(),gen_random_uuid(),'AUTHORIZED',%s)
        """, (action,))
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT reason,action FROM platform.platform_auth_events").fetchall() == [("AUTHORIZED", action)]
        assert run_audit(connection, "grants_audit.sql") == []


@pytest.mark.parametrize("previous", ["f6b8d07a3e31", "2d1ab378afe6", "1c9d30840104"])
def test_plan_major_upgrade_preserves_v1_assignment_and_rejects_unsupported_pairs(empty_db: Pg, upgrade, previous):
    upgrade(previous)
    org, project, run = uuid4(), uuid4(), uuid4()
    insert = """
        INSERT INTO platform.operation_execution_assignments(id,organization_id,project_id,operation_id,workflow_id,
            workflow_type,namespace,task_queue,workflow_contract_version,input_digest,correlation_id,allowed_actions,
            start_admitted,workflow_run_id)
        VALUES (%s,%s,%s,%s,%s,%s,'blue','ai-res-manager',%s,%s,%s,ARRAY['operation.acknowledge_start'],true,%s)
    """
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", [org])
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')", [project, org])
        plan = new_op(connection, org, project)
        manager = new_op(connection, org, project, op_type="MANAGER_MESSAGE")
        assignments = [
            (uuid4(), org, project, plan, workflow_id_for(plan), "PlanExecutionWorkflow", 1, b"p" * 32, uuid4(), run),
            (uuid4(), org, project, manager, workflow_id_for(manager), "ManagerIntakeWorkflow", 1, b"m" * 32, uuid4(), uuid4()),
        ]
        for assignment in assignments:
            connection.execute(insert, assignment)

    upgrade()
    with empty_db.connect() as connection:
        for assignment_id, _, _, _, _, _, major, digest, _, workflow_run in assignments:
            assert connection.execute("""
                SELECT workflow_contract_version,input_digest,workflow_run_id FROM platform.operation_execution_assignments WHERE id=%s
            """, [assignment_id]).fetchone() == (major, digest, workflow_run)
        for operation_type, workflow_type, major in (
            ("MANAGER_MESSAGE", "ManagerIntakeWorkflow", 2), ("PLAN_EXECUTION", "PlanExecutionWorkflow", 3),
        ):
            operation = new_op(connection, org, project, op_type=operation_type)
            with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_workflow_major"):
                connection.execute(insert, (uuid4(), org, project, operation, workflow_id_for(operation), workflow_type,
                                            major, b"q" * 32, uuid4(), uuid4()))
        v1 = new_op(connection, org, project)
        with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
            connection.execute(
                insert.replace("ARRAY['operation.acknowledge_start']", "ARRAY['plan.read_worker_dispatch']"),
                (uuid4(), org, project, v1, workflow_id_for(v1), "PlanExecutionWorkflow", 1, b"w" * 32, uuid4(), uuid4()),
            )
        assert run_audit(connection, "grants_audit.sql") == []
        assert connection.execute("""
            SELECT t.tgenabled, pg_get_userbyid(p.proowner),
                   has_function_privilege('ai_res_api',p.oid,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',p.oid,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',p.oid,'EXECUTE')
            FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
            WHERE t.tgrelid='agents.worker_runs'::regclass AND t.tgname='trg_worker_start_issuance'
        """).fetchone() == ("O", "ai_res_owner", False, False, False)
    with empty_db.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.matches_bound_execution_status(%s,%s,'blue')", (plan, run)).fetchone() == (True,)


def test_assigned_read_inputs_upgrade_requires_explicit_plan_v2_authority(empty_db: Pg, upgrade):
    upgrade("b02f86ed0126")
    org, project = uuid4(), uuid4()
    new_actions = ["plan.read_worker_readiness_input", "manager.read_coordination_event"]
    old_actions = ["operation.acknowledge_start", "plan.record_worker_readiness", "manager.read_coordination_request"]

    def assign(connection, *, kind="PlanExecutionWorkflow", major=2, actions):
        operation_type = "PLAN_EXECUTION" if kind == "PlanExecutionWorkflow" else "MANAGER_MESSAGE"
        operation = new_op(connection, org, project, op_type=operation_type)
        assignment, workflow, run = uuid4(), workflow_id_for(operation), uuid4()
        connection.execute("""
            INSERT INTO platform.operation_execution_assignments(id,organization_id,project_id,operation_id,workflow_id,
                workflow_type,namespace,task_queue,workflow_contract_version,input_digest,correlation_id,allowed_actions,
                start_admitted,workflow_run_id)
            VALUES (%s,%s,%s,%s,%s,%s,'blue','ai-res-manager',%s,%s,%s,%s,true,%s)
        """, (assignment, org, project, operation, workflow, kind, major, b"a" * 32, uuid4(), actions, run))
        return assignment, operation, workflow, run

    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", (org,))
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')",
                           (project, org))
        old = assign(connection, actions=old_actions)

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT allowed_actions FROM platform.operation_execution_assignments WHERE id=%s", (old[0],)).fetchone() == (
            old_actions,
        )
        allowed = assign(connection, actions=old_actions + new_actions)
        for action in new_actions:
            with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
                assign(connection, major=1, actions=[action])
            with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
                assign(connection, kind="ManagerIntakeWorkflow", major=1, actions=[action])
        assert run_audit(connection, "grants_audit.sql") == []

    with empty_db.connect("ai_res_platform_api") as connection:
        resolve = "SELECT organization_id,project_id FROM platform.resolve_operation_assignment(%s,%s,%s,%s,%s)"
        for action in new_actions:
            assert connection.execute(resolve, (*old, action)).fetchone() is None
            assert connection.execute(resolve, (*allowed, action)).fetchone() == (org, project)
            assert connection.execute(resolve, (*allowed[:3], uuid4(), action)).fetchone() is None


def test_coordination_dispatch_upgrade_keeps_existing_native_authority_shape(empty_db: Pg, upgrade):
    upgrade("c13097fe0127")
    match = "platform.matches_worker_dispatch(uuid,uuid,uuid,uuid,uuid,uuid,text,text)"
    scope = "execution.matches_coordination_dispatch_scope(uuid,uuid,uuid,uuid,uuid,uuid,bytea,text)"
    with empty_db.connect() as connection:
        native_oid, = connection.execute("SELECT to_regprocedure(%s)::oid", (match,)).fetchone()
        assert native_oid is not None
        assert connection.execute("SELECT to_regprocedure(%s)", (scope,)).fetchone() == (None,)

    upgrade()

    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)::oid", (match,)).fetchone() == (native_oid,)
        assert connection.execute("""
            SELECT pg_get_userbyid(proowner),prosecdef,
                   has_function_privilege('ai_res_api',oid,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',oid,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',oid,'EXECUTE')
            FROM pg_proc WHERE oid=to_regprocedure(%s)
        """, (scope,)).fetchone() == ("ai_res_owner", False, False, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []
    with empty_db.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT has_function_privilege(current_user,%s,'EXECUTE')", (match,)).fetchone() == (True,)


def test_consultation_read_upgrade_grants_only_one_exact_worker_function(empty_db: Pg, upgrade):
    signature = "platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)"
    upgrade("d20cafb20129")
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)", (signature,)).fetchone() == (None,)
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_platform_api','ai_res_worker_platform_api','ai_res_api','ai_res_outbox_dispatcher']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (signature,)).fetchall() == [("ai_res_worker_platform_api",)]
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_handoff_binding_upgrade_preserves_coordination_access(empty_db: Pg, upgrade):
    upgrade("a846d0180130")

    def access_snapshot(connection):
        access = connection.execute("""
            SELECT role, privilege, has_table_privilege(role,'agents.worker_coordination_executions',privilege)
            FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api','ai_res_outbox_dispatcher']) role
            CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) privilege ORDER BY role,privilege
        """).fetchall()
        protections = connection.execute("""
            SELECT relrowsecurity,relforcerowsecurity FROM pg_class
            WHERE oid='agents.worker_coordination_executions'::regclass
        """).fetchone()
        return access, protections

    with empty_db.connect() as connection:
        before = access_snapshot(connection)
    assert before[1] == (True, True)

    upgrade()
    with empty_db.connect() as connection:
        assert access_snapshot(connection) == before
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_handoff_successor_upgrade_adds_no_runtime_privilege(empty_db: Pg, upgrade):
    upgrade("f4d6f0510131")
    proof = "execution.matches_handoff_transfer(uuid,uuid,uuid,uuid,uuid,uuid)"
    delivery = "platform.read_worker_primary_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid,int,int,double precision)"
    with empty_db.connect() as connection:
        delivery_oid, = connection.execute("SELECT to_regprocedure(%s)::oid", (delivery,)).fetchone()
        assert delivery_oid is not None

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)::oid", (delivery,)).fetchone() == (delivery_oid,)
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api','ai_res_outbox_dispatcher']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (proof,)).fetchall() == []
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_handoff_first_entry_upgrade_keeps_receipt_route_and_defers_transfer(empty_db: Pg, upgrade):
    upgrade("bb3fd0660132")
    match = "platform.matches_worker_dispatch(uuid,uuid,uuid,uuid,uuid,uuid,text,text)"
    with empty_db.connect() as connection:
        oid, = connection.execute("SELECT to_regprocedure(%s)::oid", (match,)).fetchone()
        assert oid is not None

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)::oid", (match,)).fetchone() == (oid,)
        assert connection.execute("""
            SELECT tgdeferrable,tginitdeferred,prosecdef,has_function_privilege('ai_res_api',p.oid,'EXECUTE'),
                   has_function_privilege('ai_res_platform_api',p.oid,'EXECUTE'),
                   has_function_privilege('ai_res_worker_platform_api',p.oid,'EXECUTE')
            FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
            WHERE t.tgrelid='agents.worker_runs'::regclass AND t.tgname='trg_worker_handoff_atomic_transfer'
        """).fetchone() == (True, True, True, False, False, False)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_active_handoff_dispatch_upgrade_reuses_existing_worker_dispatch_grant(empty_db: Pg, upgrade):
    upgrade("e2b8c4db0133")
    entry = "platform.read_assigned_plan_worker_dispatch(uuid,uuid,text,uuid)"
    selector = "execution.resolve_active_handoff_dispatch(uuid,uuid,text,uuid,uuid,uuid)"
    with empty_db.connect() as connection:
        oid, = connection.execute("SELECT to_regprocedure(%s)::oid", (entry,)).fetchone()
        assert oid is not None

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)::oid", (entry,)).fetchone() == (oid,)
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api','ai_res_outbox_dispatcher']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (selector,)).fetchall() == []
        assert connection.execute("SELECT has_function_privilege('ai_res_platform_api',%s,'EXECUTE')", (entry,)).fetchone() == (True,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_active_handoff_wake_witness_upgrade_preserves_grants(empty_db: Pg, upgrade):
    upgrade("ab7e21100134")
    entrypoint = "platform.matches_plan_dispatch_wake(uuid,uuid,uuid,text,uuid)"
    identity = "SELECT oid, proacl, proowner FROM pg_proc WHERE oid=to_regprocedure(%s)"
    with empty_db.connect() as connection:
        before = connection.execute(identity, (entrypoint,)).fetchone()
        assert before is not None

    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(identity, (entrypoint,)).fetchone() == before
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_handoff_stop_authority_upgrade_grants_only_platform_execute(empty_db: Pg, upgrade):
    upgrade("bf432ab20135")
    signature = "platform.matches_handoff_source_stop(uuid,uuid,text,uuid,uuid,uuid,bigint,integer,bytea)"
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_regprocedure(%s)", (signature,)).fetchone() == (None,)
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_platform_api','ai_res_worker_platform_api','ai_res_api','ai_res_outbox_dispatcher']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (signature,)).fetchall() == [("ai_res_platform_api",)]
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_handoff_outbox_route_upgrade_reuses_lease_function_and_grants(empty_db: Pg, upgrade):
    upgrade("ac312dc00136")
    signature = "audit.authorize_assigned_delivery(uuid,text,integer,integer,text,uuid,timestamptz,uuid)"
    identity = "SELECT oid,proacl,proowner FROM pg_proc WHERE oid=to_regprocedure(%s)"
    with empty_db.connect() as connection:
        previous = connection.execute(identity, (signature,)).fetchone()
        assert previous is not None
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(identity, (signature,)).fetchone() == previous
        assert connection.execute("""
            SELECT role, signature
            FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_outbox_dispatcher','ai_res_worker_platform_api']) role
            CROSS JOIN unnest(ARRAY['audit.set_handoff_outbox_route()','audit.requeue_handoff_with_stop_proof()',
                                   'audit.handoff_stop_observed(uuid,uuid)']) signature
            WHERE has_function_privilege(role,signature,'EXECUTE')
        """).fetchall() == []
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_checkpoint_finalization_upgrade_preserves_general_resume_functions(empty_db: Pg, upgrade):
    upgrade("ac312dc00137")
    base = "uuid,uuid,uuid,uuid,uuid,bytea,timestamptz"
    signatures = [
        f"platform.resolve_worker_input_resume({base})", f"platform.lock_worker_input_resume({base})",
        f"platform.resolve_worker_input_policy_facts({base},boolean)", f"platform.lock_worker_input_resources({base},boolean)",
    ]
    query = "SELECT oid,pg_get_functiondef(oid),proacl,proowner FROM pg_proc WHERE oid=to_regprocedure(%s)"
    missing_run = uuid4()

    def audit_unknown_checkpoint(connection):
        with connection.transaction():
            connection.execute("SET LOCAL ROLE ai_res_checkpointer_group")
            connection.execute("SELECT set_config('app.checkpoint_worker_run_id',%s,true)", (str(missing_run),))
            return connection.execute("""
                SELECT langgraph.audit_worker_checkpoint(%s,%s,%s,%s,%s,%s,%s,clock_timestamp()+interval '30 seconds',
                    'worker_run.checkpoint_read','p1',NULL)
            """, (uuid4(), uuid4(), uuid4(), missing_run, uuid4(), uuid4(), bytes(32))).fetchone()

    with empty_db.connect() as connection:
        before = [connection.execute(query, (signature,)).fetchone() for signature in signatures]
        connection.execute("CREATE SCHEMA langgraph AUTHORIZATION ai_res_owner")
        provision = BACKEND.parent / "infra/config/postgres/worker_checkpoints.sql"
        connection.execute(provision.read_text())
        assert audit_unknown_checkpoint(connection) == (False,)
    upgrade()
    with empty_db.connect() as connection:
        assert audit_unknown_checkpoint(connection) == (False,)
        assert all(before)
        assert [connection.execute(query, (signature,)).fetchone() for signature in signatures] == before
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_native_start_receipt_upgrade_preserves_platform_role_and_rls(empty_db: Pg, upgrade):
    upgrade("ac312dc00138")
    signature = "platform.register_worker_activity(uuid,uuid,uuid,uuid,uuid,uuid,text,text,bytea,bigint,integer)"
    access = "SELECT oid,proacl,proowner,prosecdef FROM pg_proc WHERE oid=to_regprocedure(%s)"
    with empty_db.connect() as connection:
        before = connection.execute(access, (signature,)).fetchone()
        assert before is not None
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(access, (signature,)).fetchone() == before
        columns = connection.execute("""
            SELECT column_name,is_nullable FROM information_schema.columns
            WHERE table_schema='platform' AND table_name='worker_activity_receipts' AND column_name LIKE 'native_start_%'
            ORDER BY column_name
        """).fetchall()
        assert columns == [("native_start_request_id", "YES"), ("native_start_stamp", "YES")]
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_consultation_receipt_binding_preserves_projection_authority(empty_db: Pg, upgrade):
    upgrade("ac312dc00139")
    signature = "platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)"
    access = "SELECT oid,proacl,proowner,prosecdef,pg_get_function_result(oid) FROM pg_proc WHERE oid=to_regprocedure(%s)"
    with empty_db.connect() as connection:
        before = connection.execute(access, (signature,)).fetchone()
        assert before is not None
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(access, (signature,)).fetchone() == before
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_worker_authority_has_no_native_or_worker_table_grants(migrated: Pg):
    with migrated.connect() as connection:
        rows = connection.execute("""
            SELECT role,table_name,privilege
            FROM unnest(ARRAY['ai_res_platform_api','ai_res_worker_platform_api','ai_res_api']) role
            CROSS JOIN unnest(ARRAY['platform.worker_activity_receipts','platform.worker_dispatch_assignments',
                'execution.worker_run_grants','agents.worker_notices','execution.worker_notice_submission_receipts']) table_name
            CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) privilege
            WHERE has_table_privilege(role,table_name,privilege)
               OR (privilege<>'DELETE' AND has_any_column_privilege(role,table_name,privilege))
            ORDER BY 1,2,3
        """).fetchall()
        assert rows == [
            ("ai_res_api", "execution.worker_run_grants", "INSERT"),
            ("ai_res_api", "execution.worker_run_grants", "SELECT"),
            ("ai_res_api", "execution.worker_run_grants", "UPDATE"),
            ("ai_res_api", "platform.worker_dispatch_assignments", "INSERT"),
            ("ai_res_api", "platform.worker_dispatch_assignments", "SELECT"),
        ]
        heartbeat = "platform.check_worker_activity_heartbeat(uuid,uuid,text,text,bytea,bigint,integer)"
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_platform_api','ai_res_worker_platform_api','ai_res_api']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, [heartbeat]).fetchall() == [("ai_res_platform_api",)]
        worker_input = ("resolve_worker_input_attempt", "resolve_worker_input_resume", "lock_worker_input_resume",
                        "lock_worker_input_first", "read_admitted_worker_qa_input", "read_worker_qa_delivery")
        signatures = [f"platform.{name}(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)" for name in worker_input]
        signatures.append("platform.resolve_worker_input_policy_facts(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,boolean)")
        signatures.append("platform.lock_worker_input_resources(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,boolean)")
        signatures.append("platform.read_worker_primary_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid,integer,integer,double precision)")
        signatures.append("platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)")
        signatures.append("platform.matches_worker_notice_action(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)")
        signatures.append("platform.store_worker_notice_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,text,text,uuid)")
        signatures.append("platform.store_worker_coordination_notice(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,text,text,text,uuid,integer,integer,interval,text,timestamptz)")
        for signature in signatures:
            assert connection.execute("""
                SELECT role FROM unnest(ARRAY['ai_res_platform_api','ai_res_worker_platform_api','ai_res_api','ai_res_outbox_dispatcher']) role
                WHERE has_function_privilege(role,%s,'EXECUTE')
            """, [signature]).fetchall() == [("ai_res_worker_platform_api",)]


def test_downgrade_of_security_baseline_is_refused(migrated: Pg):
    with pytest.raises(NotImplementedError, match="(?i)forward-fix"):
        command.downgrade(alembic_config(), "base")
    with migrated.connect() as c:
        assert c.execute("SELECT count(*) FROM platform.alembic_version").fetchone() == (1,)


def test_preflight_is_clean_on_a_provisioned_server(empty_db: Pg):
    with empty_db.connect("ai_res_migrator") as c:
        assert run_audit(c, "preflight.sql") == []


def test_preflight_fires_on_privileged_connection_and_held_migration_lock(empty_db: Pg):
    with empty_db.connect() as su:  # connected as the bootstrap superuser: must be reported
        assert "connected_as_privileged" in {k for k, _ in run_audit(su, "preflight.sql")}
    holder = empty_db.connect("ai_res_migrator")
    try:
        holder.execute("SELECT pg_advisory_lock(hashtextextended('ai_res.alembic.migrations', 0))")
        with empty_db.connect("ai_res_migrator") as c:
            assert "migration_in_progress" in {k for k, _ in run_audit(c, "preflight.sql")}
    finally:
        holder.close()
    with empty_db.connect("ai_res_migrator") as c:  # lock released with the session -> clean again (positive control)
        assert run_audit(c, "preflight.sql") == []


def test_migrator_is_not_superuser_and_superuser_is_refused(empty_db: Pg, migrate_env, tmp_path, monkeypatch):
    pw = tmp_path / "su"
    pw.write_text(empty_db.superuser_pw)
    migrate_env(AI_RES_DB_USER="postgres", AI_RES_DB_PASSWORD_FILE=str(pw))
    with pytest.raises(RuntimeError, match="SUPERUSER"):
        command.upgrade(alembic_config(), "head")
    with empty_db.connect() as c:
        assert c.execute("SELECT to_regclass('platform.alembic_version')").fetchone() == (None,)


@pytest.mark.parametrize("sabotage, expected", [
    ("ALTER ROLE ai_res_api BYPASSRLS", "forbidden attributes"),
    ("ALTER ROLE ai_res_outbox_dispatcher CREATEROLE", "forbidden attributes"),
    ("GRANT ai_res_owner TO ai_res_api", "must not be members of ai_res_owner"),
    ("ALTER ROLE ai_res_event_consumer RESET search_path", "search_path"),
    ("ALTER ROLE ai_res_api_group LOGIN", "group roles must be NOLOGIN"),
])
def test_revision_fails_fast_on_weak_role_provisioning(empty_db: Pg, upgrade, sabotage: str, expected: str):
    with empty_db.connect() as c:
        c.execute(sabotage.encode())
    with pytest.raises(Exception, match=expected):
        upgrade()
    with empty_db.connect() as c:  # nothing half-applied: transactional DDL rolled the schemas back
        assert c.execute("SELECT count(*) FROM pg_namespace WHERE nspname IN ('iam','operations')").fetchone() == (0,)
        assert c.execute("SELECT to_regclass('platform.alembic_version')").fetchone() == (None,)


def test_provisioning_corrects_drift_on_rerun(empty_db: Pg):
    with empty_db.connect() as c:
        c.execute("ALTER ROLE ai_res_api CREATEDB BYPASSRLS")
        c.execute("GRANT ai_res_owner TO ai_res_outbox_dispatcher")
        c.execute("GRANT pg_read_all_data TO ai_res_auditor")
        c.execute("GRANT ai_res_api_group TO ai_res_backup")
        c.execute("ALTER ROLE ai_res_api SET work_mem = '1GB'")
        c.execute("ALTER ROLE ai_res_api IN DATABASE ai_res_db SET search_path = public")
        c.execute("ALTER ROLE ai_res_api SET app.organization_id = '00000000-0000-0000-0000-000000000001'")
        c.execute("GRANT ai_res_api_group TO ai_res_api WITH ADMIN OPTION")
        c.execute("GRANT ai_res_owner TO ai_res_migrator WITH ADMIN OPTION")
        c.execute("GRANT CONNECT ON DATABASE ai_res_db TO ai_res_backup")
        c.execute("ALTER DATABASE ai_res_db OWNER TO postgres")
    empty_db.provision()
    with empty_db.connect() as c:
        assert c.execute("SELECT rolcreatedb, rolbypassrls FROM pg_roles WHERE rolname='ai_res_api'").fetchone() == (False, False)
        assert c.execute("SELECT pg_has_role('ai_res_outbox_dispatcher','ai_res_owner','MEMBER')").fetchone() == (False,)
        assert c.execute("SELECT pg_has_role('ai_res_auditor','pg_read_all_data','MEMBER'), pg_has_role('ai_res_backup','ai_res_api_group','MEMBER')"
                         ).fetchone() == (False, False)
        assert c.execute("SELECT count(*) FROM pg_db_role_setting s JOIN pg_roles r ON r.oid=s.setrole WHERE r.rolname='ai_res_api' "
                         "AND EXISTS (SELECT 1 FROM unnest(s.setconfig) x WHERE x LIKE 'work_mem=%' OR x LIKE 'app.%')").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM pg_db_role_setting s JOIN pg_roles r ON r.oid=s.setrole WHERE r.rolname='ai_res_api' "
                         "AND s.setdatabase <> 0").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM pg_auth_members WHERE admin_option").fetchone() == (0,)
        assert c.execute("SELECT has_database_privilege('ai_res_backup', 'ai_res_db', 'CONNECT'), pg_get_userbyid(datdba) "
                         "FROM pg_database WHERE datname='ai_res_db'").fetchone() == (False, "ai_res_owner")


def test_concurrent_migrator_fails_fast_instead_of_waiting_forever(empty_db: Pg, upgrade):
    holder = empty_db.connect("ai_res_migrator", dbname="ai_res_db")
    try:
        holder.execute("SELECT pg_advisory_lock(hashtextextended('ai_res.alembic.migrations', 0))")
        with pytest.raises(Exception, match="lock timeout|canceling statement"):
            upgrade()
    finally:
        holder.close()
    with empty_db.connect() as c:
        assert c.execute("SELECT count(*) FROM pg_namespace WHERE nspname = 'iam'").fetchone() == (0,)  # nothing applied (PERSIST-020 shape)


def _scratch_scripts(tmp_path: Path, extra_revision: str | None = None) -> Path:
    dst = tmp_path / "scratch_migrations"
    shutil.copytree(BACKEND / "src/ai_res/db/migrations", dst, ignore=shutil.ignore_patterns("__pycache__"))
    if extra_revision is not None:
        head = ScriptDirectory.from_config(alembic_config()).get_current_head()
        (dst / "versions" / "9000_test_only_concurrent_index.py").write_text(extra_revision.replace("__HEAD__", str(head)))
    return dst


SYNTHETIC = '''"""TEST-ONLY revision (ADR-011): proves autocommit_block + CREATE INDEX CONCURRENTLY under SET ROLE ai_res_owner. Never shipped."""
from alembic import op

revision = "ffff00000002"
down_revision = "__HEAD__"  # replaced by the real head of the shipped chain
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE work.s04_probe (id uuid PRIMARY KEY, organization_id uuid NOT NULL)")
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY ix_s04_probe_organization_id ON work.s04_probe (organization_id)")


def downgrade() -> None:
    op.execute("DROP TABLE work.s04_probe")
'''


MODE_ON = '''"""TEST-ONLY revision: switches the owner migration flag on and leaves it on."""
from alembic import op

revision = "ffff00000003"
down_revision = "__HEAD__"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE work.mm_probe (v text)")
    op.execute("SELECT set_config('app.migration_mode', 'on', true)")


def downgrade() -> None:
    op.execute("DROP TABLE work.mm_probe")
'''
MODE_READ = '''"""TEST-ONLY revision: records the flag a LATER revision of the same upgrade observes."""
from alembic import op

revision = "ffff00000004"
down_revision = "ffff00000003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO work.mm_probe SELECT coalesce(current_setting('app.migration_mode', true), 'unset')")


def downgrade() -> None:
    pass
'''


def test_migration_mode_does_not_leak_into_the_next_revision(empty_db: Pg, migrate_env, tmp_path):
    """All revisions of one upgrade share a transaction: a flag switched on by one revision must be off again for the next (verification pass, LOW)."""
    scripts = _scratch_scripts(tmp_path, MODE_ON.replace("ffff00000002", "ffff00000003"))
    (scripts / "versions" / "9001_test_only_mode_read.py").write_text(MODE_READ)
    command.upgrade(alembic_config(scripts), "head")
    with empty_db.connect() as c:
        assert c.execute("SELECT v FROM work.mm_probe").fetchall() == [("off",)]


def test_persist_004_concurrent_index_runs_in_autocommit_block(empty_db: Pg, migrate_env, tmp_path):
    cfg = alembic_config(_scratch_scripts(tmp_path, SYNTHETIC))
    command.upgrade(cfg, "head")
    with empty_db.connect() as c:
        assert c.execute("SELECT indisvalid FROM pg_index WHERE indexrelid = 'work.ix_s04_probe_organization_id'::regclass").fetchone() == (True,)
        assert c.execute("SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid = 'work.s04_probe'::regclass").fetchone() == ("ai_res_owner",)
        # a table with organization_id and no RLS must be reported by the coverage check (DBM-017)
        assert ("rls_not_enabled_and_forced", "work.s04_probe") in run_audit(c, "rls_coverage.sql")
    import io
    buf = io.StringIO()
    cfg.output_buffer = buf
    command.upgrade(cfg, "d4c18a7e5b92:head", sql=True)
    assert "CREATE INDEX CONCURRENTLY" in buf.getvalue() and "COMMIT" in buf.getvalue()


def test_alembic_does_not_see_or_touch_foreign_schemas(empty_db: Pg, migrate_env, tmp_path):
    with empty_db.connect() as c:  # created by a superuser before migration, like provisioning does for langgraph (ADR-036)
        c.execute("CREATE SCHEMA langgraph")
        c.execute("CREATE TABLE langgraph.checkpoints (thread_id text PRIMARY KEY)")
        c.execute("CREATE SCHEMA temporal")
        c.execute("CREATE TABLE temporal.schema_version (v int)")
        c.execute("CREATE TABLE public.foreign_table (v int)")
    scratch = _scratch_scripts(tmp_path)
    cfg = alembic_config(scratch)
    command.upgrade(cfg, "head")
    command.revision(cfg, message="autogen probe", autogenerate=True, rev_id="ffff00000003")
    generated = next((scratch / "versions").glob("ffff00000003*.py")).read_text()
    for forbidden in ("langgraph", "temporal", "'checkpoints'", "foreign_table", "alembic_version"):
        assert forbidden not in generated, f"autogenerate saw {forbidden}"
    with empty_db.connect() as c:
        assert c.execute("SELECT count(*) FROM langgraph.checkpoints").fetchone() == (0,)
        assert c.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='langgraph'").fetchone() == ("postgres",)
        with pytest.raises(errors.UndefinedTable):
            c.execute("SELECT 1 FROM platform.foreign_table")
