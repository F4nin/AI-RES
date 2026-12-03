"""Resolve a prepared HANDOFF by its exact stored wake and source Run."""

from alembic import op

revision = "ab7e21100134"
down_revision = "e2b8c4db0133"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.resolve_active_handoff_dispatch(
            assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid,
            wake_ref uuid, source_ref uuid
        ) RETURNS TABLE(dispatch_id uuid, worker_run_id uuid, evaluation_id uuid, grant_id uuid)
        LANGUAGE sql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT dispatch.id, dispatch.worker_run_id, dispatch.evaluation_id, dispatch.grant_id
            FROM platform.plan_dispatch_wakes wake
            JOIN platform.worker_dispatch_assignments dispatch ON dispatch.id=wake.dispatch_id
            JOIN platform.operation_execution_assignments parent ON parent.id=dispatch.operation_assignment_id
            JOIN agents.worker_coordination_executions binding
              ON (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id,binding.child_grant_id)=
                 (parent.organization_id,parent.project_id,dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)
            WHERE (parent.id,parent.operation_id,parent.workflow_id,parent.workflow_run_id)=
                  (assignment_ref,operation_ref,workflow_ref,workflow_run_ref)
              AND wake.id=wake_ref AND NOT wake.invalidate
              AND binding.run_purpose='HANDOFF' AND binding.parent_worker_run_id=source_ref
              -- Reuse the same current native admission and unissued checks as
              -- wake delivery. The first signal may be handled before its acknowledgement.
              AND platform.plan_dispatch_wake_eligible(dispatch.id,parent.operation_id,parent.workflow_run_id,parent.namespace,false)
        $body$;
        REVOKE ALL ON FUNCTION execution.resolve_active_handoff_dispatch(uuid,uuid,text,uuid,uuid,uuid) FROM PUBLIC;

        CREATE OR REPLACE FUNCTION platform.read_assigned_plan_worker_dispatch(
            plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid
        ) RETURNS TABLE(dispatch_id uuid,worker_run_id uuid,evaluation_id uuid,grant_id uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            WITH selector AS (
                SELECT nullif(current_setting('app.plan_dispatch_wake_id',true),'')::uuid AS wake_id,
                       nullif(current_setting('app.plan_dispatch_source_run_id',true),'')::uuid AS source_id
            )
            SELECT selected.id,selected.worker_run_id,selected.evaluation_id,selected.grant_id
            FROM platform.operation_execution_assignments parent
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id) =
                (parent.operation_id,parent.organization_id,parent.project_id)
            CROSS JOIN selector
            LEFT JOIN LATERAL (
                (SELECT a.id,a.worker_run_id,a.evaluation_id,a.grant_id
                FROM platform.worker_dispatch_assignments a
                WHERE selector.wake_id IS NULL AND selector.source_id IS NULL
                  AND a.operation_assignment_id=parent.id
                  AND NOT EXISTS (
                      SELECT 1 FROM platform.worker_activity_receipts issued WHERE issued.assignment_id=a.id
                  )
                  AND platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,a.worker_run_id,
                      a.evaluation_id,a.grant_id,parent.namespace,'worker-run-'||a.worker_run_id::text)
                ORDER BY a.worker_run_id,a.id
                LIMIT 1)
                UNION ALL
                SELECT exact.dispatch_id,exact.worker_run_id,exact.evaluation_id,exact.grant_id
                FROM execution.resolve_active_handoff_dispatch(
                    parent.id,o.id,parent.workflow_id,parent.workflow_run_id,selector.wake_id,selector.source_id
                ) exact
                WHERE selector.wake_id IS NOT NULL AND selector.source_id IS NOT NULL
            ) selected ON true
            WHERE parent.id=plan_assignment_ref AND parent.operation_id=operation_ref AND parent.workflow_id=workflow_ref
              AND parent.workflow_run_id=workflow_run_ref AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
              AND o.operation_type='PLAN_EXECUTION' AND o.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the active HANDOFF dispatch fence.")
