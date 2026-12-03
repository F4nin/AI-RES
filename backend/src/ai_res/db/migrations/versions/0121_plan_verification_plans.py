"""Immutable pre-run mandatory-QA obligations, separate from actual Reviews."""

from alembic import op

revision = "4ae9153b0121"
down_revision = "39d8042a0120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE governance.worker_verification_plans (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL UNIQUE,
            source_task_id uuid NOT NULL,
            source_context_version_id uuid NOT NULL,
            qa_definition_version_id uuid NOT NULL REFERENCES agents.worker_definition_versions(id) ON DELETE RESTRICT,
            qa_context_version_id uuid NOT NULL,
            model_profile_id uuid NOT NULL REFERENCES platform.model_profiles(id) ON DELETE RESTRICT,
            acceptance_policy_hash bytea NOT NULL CHECK (octet_length(acceptance_policy_hash)=32),
            criteria_hash bytea NOT NULL CHECK (octet_length(criteria_hash)=32),
            verification_mode text NOT NULL CHECK (verification_mode IN ('ELEVATED','CRITICAL')),
            risk_tier text NOT NULL CHECK (risk_tier='UNKNOWN'),
            independent_qa_required boolean NOT NULL CHECK (independent_qa_required),
            configuration jsonb NOT NULL CHECK (jsonb_typeof(configuration)='object'),
            plan_hash bytea NOT NULL CHECK (octet_length(plan_hash)=32),
            correlation_id uuid NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (source_context_version_id<>qa_context_version_id),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,source_task_id)
                REFERENCES work.tasks(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,source_context_version_id)
                REFERENCES context.context_package_versions(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,qa_context_version_id)
                REFERENCES context.context_package_versions(organization_id,project_id,id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_worker_verification_plans_project ON governance.worker_verification_plans(organization_id,project_id);
        ALTER TABLE governance.worker_verification_plans ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.worker_verification_plans FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_verification_plans_api ON governance.worker_verification_plans TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_worker_verification_plans_owner ON governance.worker_verification_plans TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT,INSERT ON governance.worker_verification_plans TO ai_res_api_group;
        CREATE TRIGGER trg_worker_verification_plans_immutable BEFORE UPDATE OR DELETE ON governance.worker_verification_plans
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_worker_verification_plans_no_truncate BEFORE TRUNCATE ON governance.worker_verification_plans
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION governance.guard_worker_verification_plan() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id,w.task_id,w.context_package_version_id)=
                      (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_task_id,NEW.source_context_version_id)
                  AND w.status IN ('CREATED','PREPARING','WAITING_FOR_GATE','BLOCKED')
                  AND w.started_with_readiness_evaluation_id IS NULL
                  AND NOT EXISTS (SELECT 1 FROM agents.worker_results r WHERE r.worker_run_id=w.id)
                FOR SHARE OF w
            ) THEN
                RAISE EXCEPTION 'Verification plan requires its exact unstarted source' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_verification_plan() FROM PUBLIC;
        CREATE TRIGGER trg_worker_verification_plans_source BEFORE INSERT ON governance.worker_verification_plans
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_verification_plan();
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve verification obligations; use a reviewed forward-fix.")
