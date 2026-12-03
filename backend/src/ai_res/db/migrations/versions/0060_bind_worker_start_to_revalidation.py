"""Require the Backend's transaction-local admission for the first WorkerRun start.

Revision ID: 79b50ac16e4d
Revises: f9033aa72c1e
"""
from alembic import op

revision = "79b50ac16e4d"
down_revision = "f9033aa72c1e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.require_current_dispatch_lease() RETURNS trigger LANGUAGE plpgsql AS $body$
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NULL; END IF;
            IF TG_OP = 'UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NULL; END IF;
            IF NOT EXISTS (
                   SELECT 1 FROM execution.readiness_dispatch_leases l
                   JOIN execution.readiness_evaluations e ON e.id=l.evaluation_id AND e.worker_run_id=l.worker_run_id
                   WHERE l.worker_run_id=NEW.id AND l.evaluation_id=NEW.started_with_readiness_evaluation_id
                     AND l.id::text=current_setting('app.revalidated_worker_dispatch_lease', true)
                     AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp() AND e.output_contract_hash IS NOT NULL
               ) THEN
                RAISE EXCEPTION 'the WorkerRun has no current readiness dispatch lease for this transaction'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the WorkerRun admission fence.")
