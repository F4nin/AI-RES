"""Allow the canonical TaskStartedEvent and TaskCompletedEvent in Backend Task history."""

from alembic import op

revision = "a01e95dc0125"
down_revision = "7d1c486e0124"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE work.task_events
            DROP CONSTRAINT task_events_event_type_check,
            ADD CONSTRAINT task_events_event_type_check
                CHECK (event_type IN ('task.created','task.state.changed','task.ready','task.started','task.completed'))
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Task event history.")
