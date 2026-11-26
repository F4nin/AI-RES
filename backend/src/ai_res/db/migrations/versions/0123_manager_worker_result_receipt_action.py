"""Allow exact assigned Result receipt recovery under owner-approved NCP-31."""

from alembic import op

revision = "6c0b375d0123"
down_revision = "5bfa264c0122"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.operation_execution_assignments
        DROP CONSTRAINT ck_operation_assignment_actions,
        ADD CONSTRAINT ck_operation_assignment_actions CHECK (
            cardinality(allowed_actions)>0 AND array_position(allowed_actions,NULL) IS NULL
            AND CASE workflow_type
                WHEN 'ManagerIntakeWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'manager.read_input','manager.record_draft']::text[]
                WHEN 'PlanExecutionWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'plan.materialize_tasks','plan.read_worker_dispatch','manager.read_coordination_request',
                    'manager.record_coordination_decision','plan.record_worker_readiness',
                    'manager.read_worker_result_review','manager.record_worker_result_review','manager.read_worker_result_receipt']::text[]
                    AND (workflow_contract_version=2 OR NOT (allowed_actions && ARRAY[
                        'plan.read_worker_dispatch','manager.read_coordination_request','manager.record_coordination_decision',
                        'plan.record_worker_readiness','manager.read_worker_result_review','manager.record_worker_result_review','manager.read_worker_result_receipt']::text[]))
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        );
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve assigned permissions with a reviewed forward-fix.")
