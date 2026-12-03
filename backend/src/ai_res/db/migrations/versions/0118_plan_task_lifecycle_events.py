"""Enable canonical Task approval and readiness events."""

from alembic import op

revision = "17b6e2080118"
down_revision = "0fb56c040117"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE work.task_events
            DROP CONSTRAINT task_events_event_type_check,
            ADD CONSTRAINT task_events_event_type_check CHECK (event_type IN ('task.created','task.state.changed','task.ready'))
    """)
    op.execute("""
        ALTER POLICY p_task_events_platform ON work.task_events WITH CHECK (
            event_type='task.created'
            AND current_setting('app.platform_action',true)='plan.materialize_tasks'
            AND EXISTS (SELECT 1 FROM work.tasks t
                WHERE t.id=task_id AND t.operation_id=NULLIF(current_setting('app.platform_operation_id',true),'')::uuid)
        )
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Task event history.")
