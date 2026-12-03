"""Bind the existing native wake authorization to an active HANDOFF lookup result."""

from alembic import op

revision = "bf432ab20135"
down_revision = "ab7e21100134"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.matches_plan_dispatch_wake(
            event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            WITH handoff AS (
                SELECT nullif(current_setting('app.plan_wake_expected_dispatch_id',true),'')::uuid AS dispatch_id,
                       nullif(current_setting('app.plan_wake_source_run_id',true),'')::uuid AS source_id
            )
            SELECT CASE WHEN EXISTS (
                SELECT 1 FROM platform.plan_dispatch_wakes wake
                JOIN platform.worker_dispatch_assignments dispatch ON dispatch.id=wake.dispatch_id
                JOIN platform.operation_execution_assignments parent ON parent.id=dispatch.operation_assignment_id
                WHERE wake.id=event_ref
                  AND invalidated_ref IS NOT DISTINCT FROM (CASE WHEN wake.invalidate THEN wake.dispatch_id ELSE NULL END)
                  AND platform.plan_dispatch_wake_eligible(wake.dispatch_id,operation_ref,workflow_run_ref,namespace_ref,wake.invalidate)
                  AND ((handoff.dispatch_id IS NULL AND handoff.source_id IS NULL) OR (
                    NOT wake.invalidate AND handoff.dispatch_id=wake.dispatch_id AND EXISTS (
                      SELECT 1 FROM execution.resolve_active_handoff_dispatch(
                        parent.id,operation_ref,parent.workflow_id,workflow_run_ref,event_ref,handoff.source_id
                      ) exact WHERE exact.dispatch_id=handoff.dispatch_id
                    )
                  ))
            ) THEN CASE WHEN handoff.dispatch_id IS NULL THEN true
                   ELSE set_config('app.plan_wake_verified_dispatch_id',handoff.dispatch_id::text,true)=handoff.dispatch_id::text END
            ELSE false END FROM handoff
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the exact native HANDOFF wake witness.")
