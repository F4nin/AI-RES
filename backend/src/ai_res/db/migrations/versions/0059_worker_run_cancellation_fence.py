"""Reject new WorkerRuns after cancellation under the parent Operation lock.

Revision ID: f9033aa72c1e
Revises: b2f041da785e
"""
from alembic import op

revision = "f9033aa72c1e"
down_revision = "b2f041da785e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION work.require_open_operation() RETURNS trigger LANGUAGE plpgsql AS $body$
        DECLARE st text;
        BEGIN
            IF NEW.operation_id IS NULL THEN RETURN NEW; END IF;
            SELECT status INTO st FROM operations.operations WHERE id=NEW.operation_id FOR SHARE;
            IF st IS NULL OR st IN ('SUCCEEDED','PARTIALLY_SUCCEEDED','FAILED','CANCELLED') THEN
                RAISE EXCEPTION 'task requires an open operation (operation % is %)', NEW.operation_id, coalesce(st, 'not visible')
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF TG_RELID = 'agents.worker_runs'::regclass AND st = 'CANCEL_REQUESTED' THEN
                RAISE EXCEPTION 'cannot create a WorkerRun during cancellation'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the WorkerRun cancellation fence.")
