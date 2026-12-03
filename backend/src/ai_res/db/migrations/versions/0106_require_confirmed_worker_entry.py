"""Fence the first projection for new protected Plan v2 Worker assignments.

Revision ID: 5e0d5fea0106
Revises: 9ab4202a0105
"""

from alembic import op

revision = "5e0d5fea0106"
down_revision = "9ab4202a0105"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.require_confirmed_worker_entry() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NEW; END IF;
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id) =
                      (NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
                  AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
                  AND (NEW.status<>'RUNNING' OR NEW.started_at IS NULL
                       OR NEW.workflow_id IS DISTINCT FROM parent.workflow_id
                       OR NEW.workflow_run_id IS DISTINCT FROM parent.workflow_run_id::text
                       OR NOT EXISTS (
                           SELECT 1 FROM execution.worker_result_input_scopes input
                           JOIN platform.worker_dispatch_assignments dispatch ON dispatch.id=input.assignment_id
                           WHERE (input.organization_id,input.project_id,input.worker_run_id,input.evaluation_id) =
                                 (NEW.organization_id,NEW.project_id,NEW.id,NEW.started_with_readiness_evaluation_id)
                             AND dispatch.operation_assignment_id=parent.id
                             AND dispatch.id::text=current_setting('app.worker_start_assignment',true)
                       ))
            ) THEN
                RAISE EXCEPTION 'the protected WorkerRun first entry must commit execution and admitted input'
                    USING ERRCODE='check_violation', CONSTRAINT='worker_confirmed_first_entry';
            END IF;
            RETURN NEW;
        END
        $body$;
        REVOKE ALL ON FUNCTION execution.require_confirmed_worker_entry() FROM PUBLIC;
        CREATE TRIGGER trg_worker_confirmed_first_entry
        BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs
        FOR EACH ROW EXECUTE FUNCTION execution.require_confirmed_worker_entry();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the first-entry fence.")
