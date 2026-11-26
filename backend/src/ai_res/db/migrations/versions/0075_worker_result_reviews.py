"""Persist exact independent reviews, findings, and first author disclosure.

Revision ID: a4907bc12d65
Revises: 8e134a0dc95f
"""

from alembic import op

revision = "a4907bc12d65"
down_revision = "8e134a0dc95f"
branch_labels = None
depends_on = None

_TABLES = ("worker_result_reviews", "worker_review_findings", "worker_review_disclosures")
_TENANT = """
    organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
    AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid
"""
_MIGRATION = "coalesce(current_setting('app.migration_mode',true),'')='on'"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_results ADD CONSTRAINT uq_worker_results_run_and_id UNIQUE (worker_run_id,id);
        CREATE TABLE governance.worker_result_reviews (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            source_result_id uuid NOT NULL,
            reviewer_worker_run_id uuid NOT NULL UNIQUE,
            visible_result_reason text CHECK (length(btrim(visible_result_reason)) BETWEEN 1 AND 1000),
            requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (source_worker_run_id<>reviewer_worker_run_id),
            UNIQUE (organization_id,project_id,id,reviewer_worker_run_id),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,reviewer_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (source_worker_run_id,source_result_id)
                REFERENCES agents.worker_results(worker_run_id,id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_worker_result_reviews_source_result ON governance.worker_result_reviews (source_result_id);

        CREATE FUNCTION governance.guard_worker_review_schedule() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM agents.worker_runs reviewer
            JOIN agents.worker_definition_versions dv ON dv.id=reviewer.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (reviewer.derived_from_worker_run_id,reviewer.organization_id,reviewer.project_id)
            JOIN agents.worker_results result ON (result.id,result.worker_run_id,result.organization_id,result.project_id)=
                (NEW.source_result_id,source.id,source.organization_id,source.project_id)
            WHERE (reviewer.id,reviewer.organization_id,reviewer.project_id,source.id)=
                (NEW.reviewer_worker_run_id,NEW.organization_id,NEW.project_id,NEW.source_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND reviewer.derivation_reason='INDEPENDENT_REVIEW'
              AND reviewer.context_package_version_id<>source.context_package_version_id
              AND reviewer.started_at IS NULL AND reviewer.started_with_readiness_evaluation_id IS NULL
              AND reviewer.status IN ('CREATED','PREPARING','WAITING_FOR_GATE','QUEUED')
            FOR NO KEY UPDATE OF reviewer;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'A QA review must be bound before the reviewer starts and must match its exact author result'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.requested_at := clock_timestamp();
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_review_schedule() FROM PUBLIC;
        CREATE TRIGGER trg_worker_review_prestart BEFORE INSERT ON governance.worker_result_reviews
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_schedule();

        CREATE TABLE governance.worker_review_findings (
            review_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            reviewer_worker_run_id uuid NOT NULL,
            reviewer_result_id uuid NOT NULL,
            readiness_evaluation_id uuid NOT NULL,
            outcome text NOT NULL CHECK (outcome IN ('PASS','FAIL','NEEDS_CLARIFICATION','UNABLE_TO_VERIFY')),
            evidence_refs uuid[] NOT NULL CHECK (cardinality(evidence_refs)>0 AND array_position(evidence_refs,NULL) IS NULL),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            FOREIGN KEY (organization_id,project_id,review_id,reviewer_worker_run_id)
                REFERENCES governance.worker_result_reviews(organization_id,project_id,id,reviewer_worker_run_id) ON DELETE RESTRICT,
            FOREIGN KEY (reviewer_worker_run_id,reviewer_result_id)
                REFERENCES agents.worker_results(worker_run_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (reviewer_worker_run_id,readiness_evaluation_id)
                REFERENCES execution.readiness_evaluations(worker_run_id,id) ON DELETE RESTRICT
        );

        CREATE TABLE governance.worker_review_disclosures (
            review_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            reviewer_worker_run_id uuid NOT NULL,
            disclosed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            FOREIGN KEY (organization_id,project_id,review_id,reviewer_worker_run_id)
                REFERENCES governance.worker_result_reviews(organization_id,project_id,id,reviewer_worker_run_id) ON DELETE RESTRICT
        );

        CREATE FUNCTION governance.guard_worker_review_finding() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE first_disclosure timestamptz;
        BEGIN
            PERFORM 1 FROM governance.worker_result_reviews review
            JOIN agents.worker_runs r ON (r.id,r.organization_id,r.project_id)=
                (review.reviewer_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (review.source_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=r.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN agents.worker_results result ON result.worker_run_id=r.id AND result.id=NEW.reviewer_result_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(r.id,r.started_with_readiness_evaluation_id)
            WHERE (review.id,review.organization_id,review.project_id,r.id)=
                (NEW.review_id,NEW.organization_id,NEW.project_id,NEW.reviewer_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND r.derivation_reason='INDEPENDENT_REVIEW'
              AND r.derived_from_worker_run_id=source.id AND r.context_package_version_id<>source.context_package_version_id
              AND r.started_at IS NOT NULL AND e.id=NEW.readiness_evaluation_id
              AND r.status IN ('RUNNING','RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING','COMPLETED')
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')
              AND result.contract_version=r.output_contract_version AND result.payload->>'resultStatus'='COMPLETED'
              AND result.payload->>'outcome'=NEW.outcome
              AND ARRAY(SELECT DISTINCT lower(value#>>'{}') FROM
                    jsonb_path_query(result.payload,'$.findings[*].evidenceRefs[*].versionId') AS version_ref(value) ORDER BY 1)
                  =ARRAY(SELECT DISTINCT ref::text FROM unnest(NEW.evidence_refs) AS added(ref) ORDER BY 1)
              AND NOT EXISTS (
                    SELECT 1 FROM jsonb_path_query(result.payload,'$.findings[*].evidenceRefs[*]') AS evidence(ref)
                    WHERE NOT EXISTS (
                        SELECT 1 FROM context.context_package_versions cp
                        CROSS JOIN LATERAL jsonb_array_elements(cp.builder_manifest->'items') AS manifest(item)
                        WHERE (cp.organization_id,cp.project_id,cp.id)=(r.organization_id,r.project_id,r.context_package_version_id)
                          AND lower(ref->>'objectId')=item->>'objectId' AND lower(ref->>'versionId')=item->>'versionId'
                          AND item->>'kind'=CASE ref->>'objectType' WHEN 'RequirementVersion' THEN 'REQUIREMENT_VERSION'
                              WHEN 'SourceVersion' THEN 'SOURCE_VERSION' WHEN 'ArtifactVersion' THEN 'ARTIFACT_VERSION' END
                          AND (ref->>'checksum' IS NULL OR lower(ref->>'checksum')=item->>'contentDigest')
                          AND ref->>'fragmentId' IS NULL AND ref->>'locator' IS NULL AND ref->>'quote' IS NULL
                    )
              )
            FOR NO KEY UPDATE OF r;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Review finding must match the assigned QA result and its own started Gate'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT disclosed_at INTO first_disclosure FROM governance.worker_review_disclosures WHERE review_id=NEW.review_id;
            NEW.recorded_at := greatest(clock_timestamp(), first_disclosure + interval '1 microsecond');
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_review_finding() FROM PUBLIC;
        CREATE TRIGGER trg_worker_review_started_gate BEFORE INSERT ON governance.worker_review_findings
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_finding();

        CREATE FUNCTION governance.guard_worker_review_disclosure() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            finding_time timestamptz;
            allowed_reason text;
        BEGIN
            -- Serialize with both finding submission and repeated disclosure.
            SELECT review.visible_result_reason INTO allowed_reason
            FROM governance.worker_result_reviews review
            JOIN agents.worker_runs r ON (r.id,r.organization_id,r.project_id)=
                (review.reviewer_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (review.source_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=r.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(r.id,r.started_with_readiness_evaluation_id)
            WHERE (review.id,review.organization_id,review.project_id,r.id)=
                (NEW.review_id,NEW.organization_id,NEW.project_id,NEW.reviewer_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND r.derivation_reason='INDEPENDENT_REVIEW'
              AND r.derived_from_worker_run_id=source.id AND r.context_package_version_id<>source.context_package_version_id
              AND r.started_at IS NOT NULL AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')
              AND r.status IN ('RUNNING','RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING','COMPLETED')
            FOR NO KEY UPDATE OF r;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Review scope is unavailable' USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT recorded_at INTO finding_time FROM governance.worker_review_findings WHERE review_id=NEW.review_id;
            IF finding_time IS NULL AND allowed_reason IS NULL THEN
                RAISE EXCEPTION 'Independent findings are required before author disclosure'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.disclosed_at := greatest(clock_timestamp(), finding_time + interval '1 microsecond');
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_review_disclosure() FROM PUBLIC;
        CREATE TRIGGER trg_worker_review_blind_first BEFORE INSERT ON governance.worker_review_disclosures
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_disclosure();
    """)
    for table in _TABLES:
        op.execute(f"""
            ALTER TABLE governance.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE governance.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{table}_api ON governance.{table} TO ai_res_api_group
                USING ({_TENANT}) WITH CHECK ({_TENANT});
            CREATE POLICY p_{table}_owner ON governance.{table} TO ai_res_owner
                USING ({_MIGRATION}) WITH CHECK ({_MIGRATION});
            GRANT SELECT, INSERT ON governance.{table} TO ai_res_api_group;
            CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON governance.{table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve independent reviews and evidence.")
