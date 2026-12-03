"""Resolve only the exact facts needed for Worker input Policy.

Revision ID: b4f127c093e6
Revises: 5ce321db8a97
"""
from alembic import op

revision = "b4f127c093e6"
down_revision = "5ce321db8a97"
branch_labels = None
depends_on = None

_FACTS = "platform.resolve_worker_input_policy_facts(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,boolean)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.resolve_worker_input_policy_facts(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, first_input boolean
        ) RETURNS TABLE (task_id uuid, definition_version_id uuid, context_version_id uuid, grant_scope_hash text, policy_version text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT w.task_id,w.worker_definition_version_id,w.context_package_version_id,encode(g.scope_hash,'hex'),g.policy_version
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.worker_run_id,g.organization_id,g.project_id)=(w.id,w.organization_id,w.project_id)
            WHERE w.id=worker_run_ref AND w.operation_id=operation_ref AND g.id=grant_ref
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
              AND CASE first_input
                  WHEN true THEN EXISTS (SELECT 1 FROM platform.resolve_worker_input_attempt(
                      assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires))
                  WHEN false THEN EXISTS (SELECT 1 FROM platform.resolve_worker_input_resume(
                      assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires))
                  ELSE false
              END
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_FACTS} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_FACTS} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain Worker input Policy authorization.")
