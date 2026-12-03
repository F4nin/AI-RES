"""Allow the dedicated Worker Backend role to consume a verified ar2 nonce.

Revision ID: a8cbf2106367
Revises: 4d51e6c9839a
"""
from alembic import op

revision = "a8cbf2106367"
down_revision = "4d51e6c9839a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.platform_request_nonces
            DROP CONSTRAINT ck_platform_nonce_issuer,
            ADD CONSTRAINT ck_platform_nonce_issuer CHECK (
                issuer IN ('MANAGER_RUNTIME','TEMPORAL_AUTH_CONTROL','OUTBOX_DISPATCHER','WORKER_RUNTIME')
            );
        CREATE POLICY p_platform_nonces_worker_insert ON platform.platform_request_nonces FOR INSERT TO ai_res_owner
            WITH CHECK (issuer='WORKER_RUNTIME' AND expires_at>clock_timestamp());

        CREATE FUNCTION platform.consume_worker_platform_nonce(request_nonce uuid, credential_expires timestamptz)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $body$
        BEGIN
            INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at)
            SELECT 'WORKER_RUNTIME', request_nonce, credential_expires
            WHERE request_nonce IS NOT NULL AND credential_expires>clock_timestamp()
            ON CONFLICT DO NOTHING;
            RETURN FOUND AND credential_expires>clock_timestamp();
        END;
        $body$;

        REVOKE ALL ON FUNCTION platform.consume_worker_platform_nonce(uuid,timestamptz) FROM PUBLIC;
        GRANT USAGE ON SCHEMA platform TO ai_res_worker_platform_api_group;
        GRANT EXECUTE ON FUNCTION platform.consume_worker_platform_nonce(uuid,timestamptz) TO ai_res_worker_platform_api_group;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve consumed Worker credentials.")
