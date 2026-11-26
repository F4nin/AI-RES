"""Fence QA input metadata by the exact current Model Registry profile.

Revision ID: ccf82de30102
Revises: b36c43a70101
"""
from alembic import op

revision = "ccf82de30102"
down_revision = "b36c43a70101"
branch_labels = None
depends_on = None

_READER = "platform.read_worker_qa_model_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid,integer,integer,double precision)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.read_worker_qa_model_delivery(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, profile_ref uuid,
            profile_version_ref integer, output_limit integer, call_timeout double precision
        ) RETURNS TABLE (envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text,
                         budget_profile_version text, grant_scope_hash text, valid_until timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            admitted record;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN RETURN; END IF;
            SELECT delivery.* INTO admitted FROM platform.read_worker_qa_delivery(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) delivery;
            IF NOT FOUND OR admitted.model_profile_ref IS DISTINCT FROM profile_ref::text THEN RETURN; END IF;

            -- Read current model facts while the input authority locks are held. This MVCC read
            -- takes no profile-row lock, preserving the model-before-Worker lock order for budget calls.
            RETURN QUERY SELECT admitted.envelope,admitted.result_id,admitted.model_profile_ref,
                admitted.classification,admitted.egress_policy,admitted.budget_profile_version,admitted.grant_scope_hash,
                least(admitted.valid_until,p.deprecated_at)
            FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref)
              AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
              AND p.egress=admitted.egress_policy AND admitted.classification=ANY(p.data_classifications)
              AND 'CHAT'=ANY(p.capabilities) AND output_limit BETWEEN 1 AND p.max_output_tokens
              AND call_timeout>0 AND call_timeout<'Infinity'::double precision AND call_timeout<=p.timeout_seconds
              AND call_timeout<=extract(epoch FROM (least(admitted.valid_until,credential_expires,p.deprecated_at)-clock_timestamp()));
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_READER} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_READER} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for QA input model authorization.")
