"""Serialize changes to WorkerDefinition lifecycle with admission of that version.

Revision ID: 4d51e6c9839a
Revises: 79b50ac16e4d
"""
from alembic import op

revision = "4d51e6c9839a"
down_revision = "79b50ac16e4d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION agents.lock_worker_definition_lifecycle() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_definition_lifecycle:' || OLD.id::text, 0));
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.lock_worker_definition_lifecycle() FROM PUBLIC;
        CREATE TRIGGER trg_worker_definition_versions_lifecycle_lock
        BEFORE UPDATE OF status ON agents.worker_definition_versions FOR EACH ROW
        WHEN (OLD.status IS DISTINCT FROM NEW.status)
        EXECUTE FUNCTION agents.lock_worker_definition_lifecycle();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain WorkerDefinition admission serialization.")
