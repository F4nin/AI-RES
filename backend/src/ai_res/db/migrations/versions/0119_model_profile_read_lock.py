"""Serialize PRIMARY model checks without granting profile UPDATE to Backend."""

from alembic import op

revision = "28c7f3190119"
down_revision = "17b6e2080118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.lock_model_profile_for_read(profile_ref uuid)
        RETURNS void LANGUAGE plpgsql VOLATILE STRICT SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        BEGIN
            -- Observed writers lock their row before the trigger takes the
            -- exclusive advisory fence. Never lock an observed row here.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            PERFORM 1 FROM platform.model_profiles p
                WHERE p.id=profile_ref AND p.identity_mode='IMMUTABLE' FOR SHARE OF p;
        END $body$;
        REVOKE ALL ON FUNCTION platform.lock_model_profile_for_read(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION platform.lock_model_profile_for_read(uuid) TO ai_res_api_group;
    """)


def downgrade() -> None:
    raise NotImplementedError("Removing model lifecycle serialization requires a reviewed forward-fix.")
