"""Persist independent assessments of exact WorkerResult versions.

Revision ID: 11daacbdcf70
Revises: 29ef5dbaa077
"""

from alembic import op

revision = "11daacbdcf70"
down_revision = "29ef5dbaa077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE governance.worker_result_reviews ADD CONSTRAINT uq_worker_result_reviews_result_id UNIQUE (source_result_id,id);
        CREATE TABLE governance.worker_result_verifications (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            source_result_id uuid NOT NULL,
            review_id uuid,
            verification_mode text NOT NULL CHECK (verification_mode IN ('STANDARD','ELEVATED','CRITICAL','HUMAN')),
            risk_tier text NOT NULL CHECK (risk_tier IN ('UNKNOWN','LOW','MEDIUM','HIGH','CRITICAL')),
            verification_status text NOT NULL CHECK (verification_status IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS','DISPUTED','UNVERIFIED')),
            qa_outcome text CHECK (qa_outcome IN ('PASS','FAIL','NEEDS_CLARIFICATION','UNABLE_TO_VERIFY')),
            human_approval_required boolean NOT NULL CHECK (human_approval_required=(verification_mode='HUMAN')),
            escalation_required boolean NOT NULL,
            input_hash bytea NOT NULL CHECK (octet_length(input_hash)=32),
            evidence_snapshot jsonb NOT NULL CHECK (jsonb_typeof(evidence_snapshot)='object'),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (review_id IS NOT NULL OR qa_outcome IS NULL),
            CHECK (verification_status NOT IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS') OR (
                NOT human_approval_required AND NOT escalation_required AND (
                    (verification_mode='STANDARD' AND risk_tier IN ('LOW','MEDIUM') AND review_id IS NULL)
                    OR ((review_id IS NOT NULL AND qa_outcome='PASS') IS TRUE)
                )
            )),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (source_worker_run_id,source_result_id)
                REFERENCES agents.worker_results(worker_run_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (source_result_id,review_id)
                REFERENCES governance.worker_result_reviews(source_result_id,id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_worker_result_verifications_source
            ON governance.worker_result_verifications (organization_id,project_id,source_result_id,recorded_at DESC,id DESC);
        ALTER TABLE governance.worker_result_verifications ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.worker_result_verifications FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_result_verifications_api ON governance.worker_result_verifications TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_worker_result_verifications_owner ON governance.worker_result_verifications TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON governance.worker_result_verifications TO ai_res_api_group;
        CREATE TRIGGER trg_worker_result_verifications_immutable BEFORE UPDATE OR DELETE ON governance.worker_result_verifications
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION governance.guard_worker_result_verification() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF NEW.verification_status IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS') AND NOT EXISTS (
                SELECT 1 FROM agents.worker_results result
                WHERE (result.organization_id,result.project_id,result.worker_run_id,result.id)=
                    (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_result_id)
                  AND result.payload->>'resultStatus'='COMPLETED'
            ) THEN
                RAISE EXCEPTION 'Verification requires a completed source result' USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NEW.qa_outcome IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM governance.worker_review_findings f
                WHERE (f.organization_id,f.project_id,f.review_id,f.outcome)=
                    (NEW.organization_id,NEW.project_id,NEW.review_id,NEW.qa_outcome)
            ) THEN
                RAISE EXCEPTION 'Verification must use the recorded independent QA outcome' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_result_verification() FROM PUBLIC;
        CREATE TRIGGER trg_worker_result_verifications_evidence BEFORE INSERT ON governance.worker_result_verifications
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_result_verification();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve verification history and its evidence.")
