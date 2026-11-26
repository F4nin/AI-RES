"""Project the exact current QA grant alongside the admitted input.

Revision ID: 5c44e7810098
Revises: c9a3277b0097
"""
from alembic import op

revision = "5c44e7810098"
down_revision = "c9a3277b0097"
branch_labels = None
depends_on = None

_READER = "platform.read_worker_qa_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.read_worker_qa_delivery(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text,
                         budget_profile_version text, grant_scope_hash text, valid_until timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            input record;
        BEGIN
            -- The existing reader acquires the Run, exact receipt/grant and resource locks before revealing the input.
            SELECT admitted.* INTO input FROM platform.read_admitted_worker_qa_input(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
            IF NOT FOUND THEN RETURN; END IF;

            RETURN QUERY SELECT input.envelope,input.result_id,g.scope_snapshot->>'modelProfileId',
                g.scope_snapshot->>'classification',g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                encode(g.scope_hash,'hex'),least(g.expires_at,w.deadline_at)
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,grant_ref)
            WHERE (w.id,w.operation_id,w.started_with_readiness_evaluation_id)=(worker_run_ref,operation_ref,evaluation_ref)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND credential_expires>clock_timestamp();
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_READER} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_READER} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for the QA delivery authorization boundary.")
