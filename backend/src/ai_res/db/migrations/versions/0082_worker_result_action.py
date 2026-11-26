"""Fence DOC-088 STORE_RESULT to the exact live, admitted Worker attempt.

Revision ID: fe4982db0082
Revises: e01b386ba081
"""

from alembic import op

revision = "fe4982db0082"
down_revision = "e01b386ba081"
branch_labels = None
depends_on = None

_MATCH = "platform.matches_worker_result_action(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.matches_worker_result_action(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1
                FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) binding
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,grant_ref)
                WHERE g.scope_snapshot->'actions' ? 'worker_run.store_result'
            )
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_MATCH} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_MATCH} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker result action authorization.")
