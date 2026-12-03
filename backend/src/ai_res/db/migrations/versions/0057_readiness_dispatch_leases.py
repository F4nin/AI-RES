"""Version-bound pre-start readiness leases.

Revision ID: 8d14fc0e62a3
Revises: e1b7ac9d0342
"""
from alembic import op

revision = "8d14fc0e62a3"
down_revision = "e1b7ac9d0342"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.readiness_dispatch_leases (
            id uuid PRIMARY KEY,
            worker_run_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            snapshot_hash bytea NOT NULL CHECK (octet_length(snapshot_hash) = 32),
            issued_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL CHECK (expires_at > issued_at),
            UNIQUE (worker_run_id, evaluation_id),
            FOREIGN KEY (worker_run_id, evaluation_id)
                REFERENCES execution.readiness_evaluations(worker_run_id,id) ON DELETE RESTRICT
        );
        ALTER TABLE execution.readiness_dispatch_leases ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.readiness_dispatch_leases FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_readiness_dispatch_leases_tenant ON execution.readiness_dispatch_leases TO ai_res_api_group
        USING (EXISTS (SELECT 1 FROM execution.readiness_evaluations ev
                      WHERE ev.id = evaluation_id AND ev.worker_run_id = readiness_dispatch_leases.worker_run_id))
        WITH CHECK (EXISTS (SELECT 1 FROM execution.readiness_evaluations ev
                            WHERE ev.id = evaluation_id AND ev.worker_run_id = readiness_dispatch_leases.worker_run_id));
        CREATE POLICY p_readiness_dispatch_leases_migration ON execution.readiness_dispatch_leases TO ai_res_owner
        USING (COALESCE(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (COALESCE(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON execution.readiness_dispatch_leases TO ai_res_api_group;
        CREATE TRIGGER trg_readiness_dispatch_leases_immutable BEFORE UPDATE OR DELETE ON execution.readiness_dispatch_leases
        FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve readiness lease evidence.")
