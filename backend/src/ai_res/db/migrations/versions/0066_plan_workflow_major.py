"""Accept the immutable Plan Workflow major 2 alongside existing assignments.

Revision ID: 2d1ab378afe6
Revises: f6b8d07a3e31
"""
from alembic import op

revision = "2d1ab378afe6"
down_revision = "f6b8d07a3e31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.operation_execution_assignments
        ADD CONSTRAINT ck_operation_assignment_workflow_major CHECK (
            (workflow_type, workflow_contract_version) IN (
                ('ManagerIntakeWorkflow', 1), ('PlanExecutionWorkflow', 1), ('PlanExecutionWorkflow', 2)
            )
        )
    """)
    # Describe accepts the supported table pairs. Worker scheduling is Plan v2 only.
    # CREATE OR REPLACE preserves the functions' owners and native-only EXECUTE.
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.matches_bound_execution_status(oid uuid, rid uuid, ns text)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $f$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments a
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
                WHERE a.operation_id=oid AND a.workflow_run_id=rid AND a.namespace=ns AND a.revoked_at IS NULL
                  AND a.task_queue='ai-res-manager'
                  AND (o.operation_type,a.workflow_type) IN (
                      ('MANAGER_MESSAGE','ManagerIntakeWorkflow'),('PLAN_EXECUTION','PlanExecutionWorkflow')
                  )
                  AND o.status IN ('ACCEPTED','QUEUED','RUNNING','WAITING_FOR_HUMAN','WAITING_FOR_DEPENDENCY','RETRYING','CANCEL_REQUESTED')
            )
        $f$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.matches_worker_dispatch(
            assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid,
            evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN operations.operations o ON o.id=parent.operation_id AND o.organization_id=parent.organization_id
                    AND o.project_id=parent.project_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=o.id AND w.organization_id=o.organization_id
                    AND w.project_id=o.project_id
                JOIN work.tasks task ON task.id=w.task_id AND task.operation_id=o.id
                JOIN agents.worker_definition_versions def ON def.id=w.worker_definition_version_id
                JOIN execution.readiness_evaluations e ON e.id=a.evaluation_id AND e.worker_run_id=w.id
                JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=w.id AND l.evaluation_id=e.id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                    AND g.organization_id=w.organization_id AND g.project_id=w.project_id
                WHERE a.id=assignment_ref AND o.id=operation_ref AND w.id=worker_run_ref AND e.id=evaluation_ref AND g.id=grant_ref
                  AND parent.workflow_id='operation-'||o.id::text AND parent.workflow_run_id=workflow_run_ref
                  AND parent.namespace=namespace_ref AND parent.workflow_type='PlanExecutionWorkflow'
                  AND parent.task_queue='ai-res-manager' AND parent.workflow_contract_version=2
                  AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND activity_ref='worker-run-'||w.id::text AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
                  AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
                  AND w.latest_readiness_evaluation_id=e.id AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND task.row_version=e.task_version AND task.status IN ('READY','SCHEDULED','IN_PROGRESS')
                  AND def.status='ACTIVE' AND w.input_contract_version=def.input_contract_version
                  AND w.output_contract_version=def.output_contract_version AND w.output_contract_version=e.output_contract_version
                  AND e.context_package_version_id=w.context_package_version_id AND e.worker_definition_version_id=def.id
                  AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
                  AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
                  AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                  WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
            )
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve versioned Workflow assignments.")
