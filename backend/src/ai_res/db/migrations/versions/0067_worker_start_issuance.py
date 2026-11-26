"""Require current native issuance for a Plan v2 WorkerRun's first start.

Revision ID: a91c5ef7063d
Revises: 2d1ab378afe6
"""
from alembic import op

revision = "a91c5ef7063d"
down_revision = "2d1ab378afe6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.require_worker_start_issuance() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            dispatch_id uuid;
            grant_id uuid;
            issued platform.worker_activity_receipts%ROWTYPE;
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NEW; END IF;
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id) =
                      (NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
            ) THEN RETURN NEW; END IF;

            dispatch_id := nullif(current_setting('app.worker_start_assignment',true),'')::uuid;
            -- Serialize with registration of a new attempt and with revocation.
            SELECT a.grant_id INTO grant_id
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=a.worker_run_id AND l.evaluation_id=a.evaluation_id
            WHERE a.id=dispatch_id AND a.worker_run_id=NEW.id AND a.evaluation_id=NEW.started_with_readiness_evaluation_id
              AND (parent.organization_id,parent.project_id,parent.operation_id) =
                  (NEW.organization_id,NEW.project_id,NEW.operation_id)
              AND (g.organization_id,g.project_id)=(NEW.organization_id,NEW.project_id)
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              -- The deferred lease constraint also fences grant expiry and the Run deadline.
              AND l.expires_at<=g.expires_at AND (NEW.deadline_at IS NULL OR l.expires_at<=NEW.deadline_at)
            FOR UPDATE OF a FOR SHARE OF parent,g;
            IF FOUND THEN
                -- Read again after acquiring the dispatch lock, including attempts committed while we waited.
                SELECT * INTO issued FROM platform.worker_activity_receipts
                WHERE assignment_id=dispatch_id ORDER BY attempt DESC LIMIT 1;
                IF FOUND AND encode(issued.token_digest,'hex')=current_setting('app.worker_start_token_digest',true)
                   AND platform.matches_worker_dispatch(
                       dispatch_id,NEW.operation_id,issued.workflow_run_id,NEW.id,NEW.started_with_readiness_evaluation_id,
                       grant_id,issued.namespace,issued.activity_id
                   ) THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'the WorkerRun has no current Worker Activity issuance for this transaction'
                USING ERRCODE='check_violation', CONSTRAINT='worker_start_native_receipt';
        END
        $body$;
        REVOKE ALL ON FUNCTION execution.require_worker_start_issuance() FROM PUBLIC;
        CREATE TRIGGER trg_worker_start_issuance
        BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs
        FOR EACH ROW EXECUTE FUNCTION execution.require_worker_start_issuance();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the native Worker first-start fence.")
