"""Retain the exact reference-only snapshot of a completed READY evaluation."""

from alembic import op

revision = "9dd5214c0086"
down_revision = "f92a6e470085"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE execution.readiness_evaluations
            ADD COLUMN ready_snapshot jsonb,
            ADD CONSTRAINT ck_readiness_ready_snapshot CHECK (
                ready_snapshot IS NULL OR
                (gate_outcome IS NOT DISTINCT FROM 'READY' AND evaluation_status='COMPLETED' AND jsonb_typeof(ready_snapshot)='object')
            );
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve recorded readiness snapshots.")
