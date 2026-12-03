"""Allow explicitly assigned Plan v2 input projections under NCP-32A."""

from alembic import op

revision = "c13097fe0127"
down_revision = "b02f86ed0126"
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
                WHEN 'PlanExecutionWorkflow' THEN (
                    allowed_actions <@ ARRAY[
                        'operation.acknowledge_start','operation.record_failure',
                        'operation.confirm_cancellation','plan.materialize_tasks']::text[]
                    OR (workflow_contract_version=2 AND allowed_actions <@ ARRAY[
                        'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                        'plan.materialize_tasks','plan.read_worker_dispatch','plan.record_worker_readiness',
                        'plan.read_worker_readiness_input','manager.read_coordination_request',
                        'manager.record_coordination_decision','manager.read_coordination_event',
                        'manager.read_worker_result_review','manager.record_worker_result_review',
                        'manager.read_worker_result_receipt','manager.record_qa_result_review']::text[])
                )
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        )
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve assigned permissions with a reviewed forward-fix.")
