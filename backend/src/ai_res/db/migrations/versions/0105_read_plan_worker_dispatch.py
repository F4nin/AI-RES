"""Read a current prepared Worker assignment for the exact active Plan v2."""

from alembic import op

revision = "9ab4202a0105"
down_revision = "1c9d30840104"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.operation_execution_assignments
        DROP CONSTRAINT ck_operation_assignment_actions,
        ADD CONSTRAINT ck_operation_assignment_actions CHECK (
            cardinality(allowed_actions) > 0 AND array_position(allowed_actions,NULL) IS NULL
            AND CASE workflow_type
                WHEN 'ManagerIntakeWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'manager.read_input','manager.record_draft']::text[]
                WHEN 'PlanExecutionWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'plan.materialize_tasks','plan.read_worker_dispatch']::text[]
                    AND (workflow_contract_version=2 OR NOT ('plan.read_worker_dispatch'=ANY(allowed_actions)))
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        )
    """)
    op.execute("""
        CREATE FUNCTION platform.read_assigned_plan_worker_dispatch(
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
                  AND platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,a.worker_run_id,
                      a.evaluation_id,a.grant_id,parent.namespace,'worker-run-'||a.worker_run_id::text)
                ORDER BY a.worker_run_id,a.id
                LIMIT 1
            ) selected ON true
            WHERE parent.id=plan_assignment_ref AND parent.operation_id=operation_ref AND parent.workflow_id=workflow_ref
              AND parent.workflow_run_id=workflow_run_ref AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
              AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
        $body$;
        REVOKE ALL ON FUNCTION platform.read_assigned_plan_worker_dispatch(uuid,uuid,text,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION platform.read_assigned_plan_worker_dispatch(uuid,uuid,text,uuid) TO ai_res_platform_api_group;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve immutable Plan assignment authority.")
