"""Store the version-bound server-side output schema hash on readiness evidence.

Revision ID: b2f041da785e
Revises: 8d14fc0e62a3
"""
from alembic import op

revision = "b2f041da785e"
down_revision = "8d14fc0e62a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE execution.readiness_evaluations ADD COLUMN output_contract_hash bytea
        CONSTRAINT ck_readiness_output_contract_hash CHECK (octet_length(output_contract_hash) = 32);

        CREATE TABLE execution.legacy_worker_run_starts (
            worker_run_id uuid PRIMARY KEY,
            evaluation_id uuid NOT NULL,
            FOREIGN KEY (worker_run_id,evaluation_id)
                REFERENCES execution.readiness_evaluations(worker_run_id,id) ON DELETE RESTRICT
        );
        SELECT set_config('app.migration_mode','on',true);
        INSERT INTO execution.legacy_worker_run_starts(worker_run_id,evaluation_id)
        SELECT id,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE started_with_readiness_evaluation_id IS NOT NULL;
        SELECT set_config('app.migration_mode','off',true);
        ALTER TABLE execution.legacy_worker_run_starts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.legacy_worker_run_starts FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_legacy_worker_run_starts_tenant ON execution.legacy_worker_run_starts FOR SELECT TO ai_res_api_group
        USING (EXISTS (SELECT 1 FROM execution.readiness_evaluations e
                       WHERE e.worker_run_id=legacy_worker_run_starts.worker_run_id AND e.id=legacy_worker_run_starts.evaluation_id));
        CREATE POLICY p_legacy_worker_run_starts_migration ON execution.legacy_worker_run_starts TO ai_res_owner
        USING (COALESCE(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (COALESCE(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT ON execution.legacy_worker_run_starts TO ai_res_api_group;

        CREATE FUNCTION execution.require_current_dispatch_lease() RETURNS trigger LANGUAGE plpgsql AS $body$
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NULL; END IF;
            IF TG_OP = 'UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NULL; END IF;
            IF NOT EXISTS (
                   SELECT 1 FROM execution.readiness_dispatch_leases l
                   JOIN execution.readiness_evaluations e ON e.id=l.evaluation_id AND e.worker_run_id=l.worker_run_id
                   WHERE l.worker_run_id=NEW.id AND l.evaluation_id=NEW.started_with_readiness_evaluation_id
                     AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp() AND e.output_contract_hash IS NOT NULL
               ) THEN
                RAISE EXCEPTION 'the WorkerRun has no current readiness dispatch lease' USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        CREATE CONSTRAINT TRIGGER trg_worker_runs_starting_requires_lease
        AFTER INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION execution.require_current_dispatch_lease();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve output contract evidence.")
