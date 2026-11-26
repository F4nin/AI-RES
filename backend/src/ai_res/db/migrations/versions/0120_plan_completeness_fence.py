"""Fence registered Unknown/Conflict scans, including an empty result set."""

from alembic import op

revision = "39d8042a0120"
down_revision = "28c7f3190119"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION decisions.fence_plan_completeness() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $body$
        DECLARE scopes text[] := ARRAY[]::text[]; scope_ref text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                scopes := array_append(scopes,OLD.organization_id::text || ':' || OLD.project_id::text);
            END IF;
            IF TG_OP <> 'DELETE' THEN
                scopes := array_append(scopes,NEW.organization_id::text || ':' || NEW.project_id::text);
            END IF;
            -- Deterministic OLD/NEW ordering also protects any future reviewed
            -- scope move; current tenant IDs remain immutable under 0009.
            FOR scope_ref IN SELECT DISTINCT unnest(scopes) ORDER BY 1 LOOP
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.plan_completeness:' || scope_ref,0));
            END LOOP;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION decisions.fence_plan_completeness() FROM PUBLIC;
        CREATE TRIGGER trg_unknowns_plan_completeness BEFORE INSERT OR UPDATE OR DELETE ON decisions.unknowns
            FOR EACH ROW EXECUTE FUNCTION decisions.fence_plan_completeness();
        CREATE TRIGGER trg_conflicts_plan_completeness BEFORE INSERT OR UPDATE OR DELETE ON decisions.conflicts
            FOR EACH ROW EXECUTE FUNCTION decisions.fence_plan_completeness();
    """)


def downgrade() -> None:
    raise NotImplementedError("Removing completeness serialization requires a reviewed forward-fix.")
