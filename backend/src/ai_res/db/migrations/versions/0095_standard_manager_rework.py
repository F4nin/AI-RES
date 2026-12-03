"""Persist a separate Manager Review for authorized LOW-risk STANDARD rework.

Revision ID: 739ec0da0095
Revises: 45bd2eca0094
"""

from alembic import op

revision = "739ec0da0095"
down_revision = "45bd2eca0094"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE governance.worker_manager_rework_reviews (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            source_result_id uuid NOT NULL,
            context_package_version_id uuid NOT NULL,
            verification_id uuid NOT NULL REFERENCES governance.worker_result_verifications(id),
            manager_id uuid NOT NULL,
            reason_codes jsonb NOT NULL CHECK (jsonb_typeof(reason_codes)='array'),
            correlation_id uuid NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (source_worker_run_id,source_result_id)
                REFERENCES agents.worker_results(worker_run_id,id)
        );
        ALTER TABLE governance.worker_manager_rework_reviews ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.worker_manager_rework_reviews FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_manager_rework_reviews_api ON governance.worker_manager_rework_reviews TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_worker_manager_rework_reviews_owner ON governance.worker_manager_rework_reviews TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON governance.worker_manager_rework_reviews TO ai_res_api_group;
        CREATE TRIGGER trg_worker_manager_rework_reviews_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
            ON governance.worker_manager_rework_reviews FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION governance.lock_worker_review_source() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM agents.worker_runs run
            WHERE (run.organization_id,run.project_id,run.id)=(NEW.organization_id,NEW.project_id,NEW.source_worker_run_id)
            FOR NO KEY UPDATE;
            IF TG_RELID='governance.worker_result_verifications'::regclass THEN
                NEW.recorded_at := clock_timestamp();
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.lock_worker_review_source() FROM PUBLIC;
        CREATE TRIGGER trg_worker_review_lock_source BEFORE INSERT ON governance.worker_result_reviews
            FOR EACH ROW EXECUTE FUNCTION governance.lock_worker_review_source();
        CREATE TRIGGER trg_worker_result_verifications_lock_source BEFORE INSERT ON governance.worker_result_verifications
            FOR EACH ROW EXECUTE FUNCTION governance.lock_worker_review_source();
    """)
    op.execute("""
        CREATE FUNCTION governance.standard_worker_rework_evidenced(
            org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, context_ref uuid, verification_ref uuid, observed_at timestamptz
        ) RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT EXISTS (
                SELECT 1 FROM governance.worker_result_verifications assessment
                JOIN context.context_package_versions context ON (context.organization_id,context.project_id,context.id)=
                    (org_ref,project_ref,context_ref)
                WHERE (assessment.organization_id,assessment.project_id,assessment.source_worker_run_id,assessment.source_result_id,assessment.id)=
                    (org_ref,project_ref,run_ref,result_ref,verification_ref)
                  AND assessment.recorded_at<=observed_at AND assessment.verification_mode='STANDARD' AND assessment.risk_tier='LOW'
                  AND assessment.review_id IS NULL AND assessment.qa_outcome IS NULL
                  AND assessment.verification_status='UNVERIFIED' AND NOT assessment.human_approval_required AND NOT assessment.escalation_required
                  AND assessment.evidence_snapshot #> '{intent}' @> jsonb_build_object(
                      'sourceResultId',result_ref,'verificationMode','STANDARD','riskTier','LOW','reviewId',NULL,
                      'independentQaRequired',false,'materialDisagreement',false,'reservedAuthority',false,
                      'managerVerification',jsonb_build_object('passed',false),'adjudication',NULL)
                  AND CASE WHEN jsonb_typeof(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}')='array'
                      AND context.builder_manifest->>'builderVersion'='explicit-refs-v1'
                      AND jsonb_typeof(context.builder_manifest->'items')='array' THEN
                      jsonb_array_length(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}')>0
                      AND NOT EXISTS (
                          SELECT 1 FROM jsonb_array_elements(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}') ref(value)
                          WHERE jsonb_typeof(ref.value)<>'string' OR NOT EXISTS (
                              SELECT 1 FROM jsonb_array_elements(context.builder_manifest->'items') item(value)
                              WHERE item.value->>'versionId'=lower(ref.value#>>'{}')
                          )
                      ) ELSE false END
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_reviews qa
                      WHERE (qa.organization_id,qa.project_id,qa.source_worker_run_id,qa.source_result_id)=(org_ref,project_ref,run_ref,result_ref)
                        AND qa.requested_at<=observed_at
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_verifications newer
                      WHERE (newer.organization_id,newer.project_id,newer.source_worker_run_id,newer.source_result_id)=
                            (org_ref,project_ref,run_ref,result_ref)
                        AND newer.recorded_at<=observed_at
                        AND (newer.recorded_at,newer.id)>(assessment.recorded_at,assessment.id)
                  )
            );
        $body$;
        REVOKE ALL ON FUNCTION governance.standard_worker_rework_evidenced(uuid,uuid,uuid,uuid,uuid,uuid,timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION governance.standard_worker_rework_evidenced(uuid,uuid,uuid,uuid,uuid,uuid,timestamptz) TO ai_res_api_group;

        CREATE FUNCTION governance.lock_current_manager_review_context(org_ref uuid, project_ref uuid, context_ref uuid)
        RETURNS boolean LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            manifest jsonb;
            manifest_refs jsonb;
            stored_refs jsonb;
            expected_items integer;
            total_locked integer;
            count_locked integer;
        BEGIN
            SELECT version.builder_manifest,version.item_count INTO manifest,expected_items FROM context.context_package_versions version
            WHERE (version.organization_id,version.project_id,version.id)=(org_ref,project_ref,context_ref)
              AND version.builder_manifest @> jsonb_build_object('builderVersion','explicit-refs-v1','schemaVersion','1.0',
                  'organizationId',org_ref,'projectId',project_ref)
              AND jsonb_typeof(version.builder_manifest->'items')='array';
            IF NOT FOUND OR expected_items<1 THEN RETURN false; END IF;

            SELECT jsonb_agg(jsonb_build_array(kind,ref) ORDER BY kind,ref) INTO manifest_refs
            FROM (SELECT node->>'kind' AS kind,node->>'versionId' AS ref FROM jsonb_array_elements(manifest->'items') node) entries
            HAVING count(*)=expected_items AND count(DISTINCT (kind,ref))=expected_items;
            SELECT jsonb_agg(jsonb_build_array(kind,ref) ORDER BY kind,ref) INTO stored_refs
            FROM (SELECT item_kind AS kind,coalesce(artifact_version_id,requirement_version_id,source_version_id)::text AS ref
                FROM context.context_package_items
                WHERE (organization_id,project_id,context_package_version_id)=(org_ref,project_ref,context_ref)
                  AND inclusion_role='PRIMARY' AND locator IS NULL AND provenance='{}'::jsonb) entries;
            IF manifest_refs IS NULL OR manifest_refs IS DISTINCT FROM stored_refs THEN RETURN false; END IF;

            -- Use the same root lock order as Worker input admission and context verification.
            PERFORM 1 FROM context.context_package_items item
            JOIN artifacts.artifact_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.artifact_version_id)
            JOIN artifacts.artifacts root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.artifact_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='ARTIFACT_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS total_locked = ROW_COUNT;

            PERFORM 1 FROM context.context_package_items item
            JOIN requirements.requirement_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.requirement_version_id)
            JOIN requirements.requirements root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.requirement_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='REQUIREMENT_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            total_locked := total_locked+count_locked;

            PERFORM 1 FROM context.context_package_items item
            JOIN sources.source_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.source_version_id)
            JOIN sources.sources root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.source_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='SOURCE_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            RETURN total_locked+count_locked=expected_items;
        END $body$;
        REVOKE ALL ON FUNCTION governance.lock_current_manager_review_context(uuid,uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION governance.lock_current_manager_review_context(uuid,uuid,uuid) TO ai_res_api_group;

        CREATE FUNCTION governance.guard_worker_manager_rework_review() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM agents.worker_runs run
            WHERE (run.organization_id,run.project_id,run.id,run.context_package_version_id)=
                  (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.context_package_version_id)
              AND run.result_ref->>'id'=NEW.source_result_id::text AND run.status='REVIEW_PENDING'
              AND run.started_with_readiness_evaluation_id IS NOT NULL
            FOR NO KEY UPDATE;
            IF NOT FOUND OR current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'Manager Review requires the exact WorkerRun in review'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.recorded_at := clock_timestamp();
            IF NOT governance.standard_worker_rework_evidenced(
                NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_result_id,
                NEW.context_package_version_id,NEW.verification_id,NEW.recorded_at
            ) OR NOT governance.lock_current_manager_review_context(NEW.organization_id,NEW.project_id,NEW.context_package_version_id)
              OR (CASE WHEN jsonb_typeof(NEW.reason_codes)='array' THEN jsonb_array_length(NEW.reason_codes)>0
                AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.reason_codes) AS reason(code)
                    WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$') ELSE false END) IS NOT TRUE THEN
                RAISE EXCEPTION 'Manager Review requires current LOW-risk STANDARD evidence and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.guard_worker_manager_rework_review() FROM PUBLIC;
        CREATE TRIGGER trg_worker_manager_rework_review_scope BEFORE INSERT ON governance.worker_manager_rework_reviews
            FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_manager_rework_review();

        CREATE FUNCTION governance.audit_worker_manager_rework_review() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,object_type,object_id,
                result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,NEW.recorded_at,'MANAGER',NEW.manager_id,
                'WORKER_MANAGER_REWORK_REVIEW_RECORDED','WORKER_RESULT_REVIEW',NEW.id,'SUCCEEDED',NEW.correlation_id,
                jsonb_build_object('sourceWorkerRunId',NEW.source_worker_run_id,'workerResultId',NEW.source_result_id,
                    'verificationId',NEW.verification_id));
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION governance.audit_worker_manager_rework_review() FROM PUBLIC;
        CREATE TRIGGER trg_worker_manager_rework_review_audit AFTER INSERT ON governance.worker_manager_rework_reviews
            FOR EACH ROW EXECUTE FUNCTION governance.audit_worker_manager_rework_review();
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION agents.worker_rework_review_ref(
            org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamptz, details jsonb
        ) RETURNS uuid
        LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            WITH review_id AS (
                SELECT CASE WHEN lower(details->>'reviewId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                    THEN (details->>'reviewId')::uuid END AS id
                WHERE details->'derivedRunRequired'='true'::jsonb
                  AND CASE WHEN jsonb_typeof(details->'reworkReasonCodes')='array' THEN
                      jsonb_array_length(details->'reworkReasonCodes')>0 AND NOT EXISTS (
                          SELECT 1 FROM jsonb_array_elements(details->'reworkReasonCodes') AS gap(code)
                          WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$'
                      ) ELSE false END
            )
            SELECT review.id FROM governance.worker_result_reviews review JOIN review_id ON review_id.id=review.id
            JOIN governance.worker_review_findings finding ON
                (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                (review.organization_id,review.project_id,review.id,review.reviewer_worker_run_id)
            WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                (org_ref,project_ref,run_ref,result_ref)
              AND finding.recorded_at<=decided_at
            UNION
            SELECT review.id FROM governance.worker_manager_rework_reviews review JOIN review_id ON review_id.id=review.id
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id,run.context_package_version_id)=
                (review.organization_id,review.project_id,review.source_worker_run_id,review.context_package_version_id)
            JOIN agents.worker_run_events event ON (event.worker_run_id,event.aggregate_sequence,event.aggregate_version)=
                (run.id,run.last_event_sequence,run.row_version)
            WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                (org_ref,project_ref,run_ref,worker_rework_review_ref.result_ref)
              AND run.status='REWORK_REQUIRED' AND review.recorded_at<=decided_at
              AND (event.event_type,event.schema_version,event.from_status,event.to_status)=
                  ('worker_run.rework_required',1,'REVIEW_PENDING','REWORK_REQUIRED')
              AND (event.actor_type,event.actor_id,event.occurred_at,event.data)=('MANAGER',review.manager_id,decided_at,details)
              AND details->'reworkReasonCodes'=review.reason_codes
              AND governance.standard_worker_rework_evidenced(
                  org_ref,project_ref,run_ref,worker_rework_review_ref.result_ref,review.context_package_version_id,review.verification_id,decided_at
              );
        $body$;

        CREATE FUNCTION agents.require_current_standard_rework_evidence() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM governance.worker_manager_rework_reviews review
                JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id)=
                    (review.organization_id,review.project_id,review.source_worker_run_id)
                WHERE run.id=NEW.worker_run_id AND run.result_ref->>'id'=review.source_result_id::text
                  AND review.id::text=lower(NEW.data->>'reviewId')
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_reviews qa
                      JOIN governance.worker_review_findings finding ON
                          (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                          (qa.organization_id,qa.project_id,qa.id,qa.reviewer_worker_run_id)
                      WHERE (qa.organization_id,qa.project_id,qa.source_worker_run_id,qa.source_result_id,qa.id)=
                          (review.organization_id,review.project_id,run.id,review.source_result_id,review.id)
                        AND finding.recorded_at<=NEW.occurred_at
                  )
                  AND CASE WHEN current_setting('transaction_isolation')='read committed'
                    AND governance.standard_worker_rework_evidenced(review.organization_id,review.project_id,run.id,review.source_result_id,
                        review.context_package_version_id,review.verification_id,clock_timestamp())
                    THEN NOT governance.lock_current_manager_review_context(review.organization_id,review.project_id,review.context_package_version_id)
                    ELSE true END
            ) THEN
                RAISE EXCEPTION 'rework decision requires current LOW-risk STANDARD Manager Review evidence'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION agents.require_current_standard_rework_evidence() FROM PUBLIC;
        CREATE TRIGGER trg_worker_run_event_standard_rework_current AFTER INSERT ON agents.worker_run_events
            FOR EACH ROW WHEN (NEW.event_type='worker_run.rework_required')
            EXECUTE FUNCTION agents.require_current_standard_rework_evidence();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve immutable Manager Reviews.")
