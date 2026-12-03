"""Select only prepared assignments whose Activity has not been issued."""

from alembic import op

revision = "70e337af0110"
down_revision = "4e0b660b0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.read_assigned_plan_worker_dispatch(
            plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid
        ) RETURNS TABLE(dispatch_id uuid,worker_run_id uuid,evaluation_id uuid,grant_id uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT selected.id,selected.worker_run_id,selected.evaluation_id,selected.grant_id
            FROM platform.operation_execution_assignments parent
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id) =
                (parent.operation_id,parent.organization_id,parent.project_id)
            LEFT JOIN LATERAL (
                SELECT a.id,a.worker_run_id,a.evaluation_id,a.grant_id
                FROM platform.worker_dispatch_assignments a
                WHERE a.operation_assignment_id=parent.id
                  AND NOT EXISTS (
                      SELECT 1 FROM platform.worker_activity_receipts issued WHERE issued.assignment_id=a.id
                  )
                  AND platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,a.worker_run_id,
                      a.evaluation_id,a.grant_id,parent.namespace,'worker-run-'||a.worker_run_id::text)
                ORDER BY a.worker_run_id,a.id
                LIMIT 1
            ) selected ON true
            WHERE parent.id=plan_assignment_ref AND parent.operation_id=operation_ref AND parent.workflow_id=workflow_ref
              AND parent.workflow_run_id=workflow_run_ref AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
              AND o.operation_type='PLAN_EXECUTION' AND o.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the versioned Plan dispatch read.")
