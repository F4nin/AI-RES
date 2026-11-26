"""New authority revisions preserve existing assignments and role boundaries."""

from uuid import uuid4

import pytest
from alembic.script import ScriptDirectory
from psycopg import errors

from ai_res.orchestration.contracts import workflow_id_for

from .conftest import alembic_config, run_audit
from .test_operations_work_schema import new_op

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("previous", ["17b6e2080118", "5bfa264c0122"])
def test_upgrade_preserves_existing_assignments_without_granting_result_actions(empty_db, upgrade, previous):
    upgrade(previous)
    org, project, assignment, workflow_run = (uuid4() for _ in range(4))
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Earlier organization')", (org,))
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Earlier project','GREENFIELD')", (project, org))
        operation = new_op(connection, org, project)
        connection.execute("""
            INSERT INTO platform.operation_execution_assignments(id,organization_id,project_id,operation_id,workflow_id,
                workflow_type,namespace,task_queue,workflow_contract_version,input_digest,correlation_id,allowed_actions,
                start_admitted,workflow_run_id)
            VALUES (%s,%s,%s,%s,%s,'PlanExecutionWorkflow','earlier','ai-res-manager',2,%s,%s,
                ARRAY['operation.acknowledge_start'],true,%s)
        """, (assignment, org, project, operation, workflow_id_for(operation), b"p" * 32, uuid4(), workflow_run))
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT version_num FROM platform.alembic_version").fetchone() == (
            ScriptDirectory.from_config(alembic_config()).get_current_head(),
        )
        assert connection.execute("""
            SELECT allowed_actions,input_digest,workflow_run_id FROM platform.operation_execution_assignments WHERE id=%s
        """, (assignment,)).fetchone() == (["operation.acknowledge_start"], b"p" * 32, workflow_run)
        for audit in ("postflight.sql", "grants_audit.sql", "rls_coverage.sql"):
            assert run_audit(connection, audit) == []
        for table in ("governance.manager_worker_result_decisions", "governance.worker_verification_plans"):
            assert connection.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass", (table,)).fetchone() == (True, True)
            for role in ("ai_res_platform_api", "ai_res_worker_platform_api", "ai_res_worker_runtime", "ai_res_manager_runtime"):
                # Provisioning intentionally has no DB roles for Runtime. Check
                # only existing roles; absence itself supplies no credentials.
                if connection.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone() is not None:
                    assert connection.execute("SELECT has_table_privilege(%s,%s,'SELECT')", (role, table)).fetchone() == (False,)
        with pytest.raises(errors.CheckViolation, match="ck_operation_assignment_actions"):
            connection.execute("""
                UPDATE platform.operation_execution_assignments SET workflow_contract_version=1,
                    allowed_actions=ARRAY['manager.read_worker_result_receipt'] WHERE id=%s
            """, (assignment,))
