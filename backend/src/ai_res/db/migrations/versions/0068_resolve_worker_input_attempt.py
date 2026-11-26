"""Resolve exact Worker input issuance without domain grants.

Revision ID: 8d7c6b59fa20
Revises: a91c5ef7063d
"""
from alembic import op

revision = "8d7c6b59fa20"
down_revision = "a91c5ef7063d"
branch_labels = None
depends_on = None

_RESOLVE = "platform.resolve_worker_input_attempt(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.resolve_worker_input_attempt(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (organization_id uuid, project_id uuid, correlation_id uuid, lease_id uuid, lease_expires_at timestamptz)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT parent.organization_id,parent.project_id,parent.correlation_id,l.id,l.expires_at
            FROM platform.worker_activity_receipts r
            JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=a.worker_run_id AND l.evaluation_id=a.evaluation_id
            JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.organization_id=parent.organization_id
                AND w.project_id=parent.project_id
            WHERE octet_length(digest)=32 AND credential_expires>clock_timestamp()
              AND r.token_digest=digest AND a.id=assignment_ref AND a.worker_run_id=worker_run_ref
              AND a.evaluation_id=evaluation_ref AND a.grant_id=grant_ref AND parent.operation_id=operation_ref
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              AND l.expires_at<=g.expires_at AND (w.deadline_at IS NULL OR l.expires_at<=w.deadline_at)
              AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                              WHERE newer.assignment_id=a.id AND newer.attempt>r.attempt)
              AND platform.matches_worker_dispatch(
                  a.id,operation_ref,r.workflow_run_id,worker_run_ref,evaluation_ref,grant_ref,r.namespace,r.activity_id
              )
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_RESOLVE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_RESOLVE} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain Worker input authorization.")
