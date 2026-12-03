"""Authorize an empty Worker heartbeat against the exact live issued attempt.

Revision ID: f6b8d07a3e31
Revises: e5f9bd840c72
"""
from alembic import op

revision = "f6b8d07a3e31"
down_revision = "e5f9bd840c72"
branch_labels = None
depends_on = None

_CHECK = "platform.check_worker_activity_heartbeat(uuid,uuid,text,text,bytea,bigint,integer)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.check_worker_activity_heartbeat(
            operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text,
            digest bytea, event_ref bigint, attempt_ref integer
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_activity_receipts r
                JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=parent.operation_id
                    AND w.organization_id=parent.organization_id AND w.project_id=parent.project_id
                JOIN operations.operations o ON o.id=w.operation_id AND o.organization_id=w.organization_id AND o.project_id=w.project_id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                WHERE r.token_digest=digest AND r.workflow_run_id=workflow_run_ref
                  AND r.namespace=namespace_ref AND r.activity_id=activity_ref AND r.scheduled_event_id=event_ref
                  AND r.attempt=attempt_ref AND o.id=operation_ref AND parent.revoked_at IS NULL
                  AND o.status IN ('RUNNING','CANCEL_REQUESTED')
                  AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                                  WHERE newer.assignment_id=r.assignment_id AND newer.attempt>r.attempt)
                  AND (
                    (w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED','CANCEL_REQUESTED')
                        AND w.started_with_readiness_evaluation_id=a.evaluation_id)
                    OR platform.matches_worker_dispatch(
                        a.id,o.id,r.workflow_run_id,w.id,a.evaluation_id,g.id,r.namespace,r.activity_id
                    )
                  )
            )
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_CHECK} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_CHECK} TO ai_res_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for Worker Activity authorization.")
