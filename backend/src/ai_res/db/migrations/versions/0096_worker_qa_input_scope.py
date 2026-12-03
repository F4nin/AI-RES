"""Bind protected independent QA admission to its persisted Review.

Revision ID: 6ab2f09c0096
Revises: 739ec0da0095
"""

from alembic import op

revision = "6ab2f09c0096"
down_revision = "739ec0da0095"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE execution.worker_result_input_scopes
            ADD COLUMN qa_review_id uuid,
            ADD CONSTRAINT fk_worker_result_input_scope_qa_review
                FOREIGN KEY (organization_id,project_id,qa_review_id,worker_run_id)
                REFERENCES governance.worker_result_reviews(organization_id,project_id,id,reviewer_worker_run_id);

        CREATE FUNCTION execution.check_worker_qa_input_scope() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            -- The preceding evidence trigger holds the reviewer Run lock. Review assignment takes the same lock.
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id,w.context_package_version_id)=
                      (NEW.organization_id,NEW.project_id,NEW.worker_run_id,NEW.context_version_id)
                  AND CASE WHEN w.derivation_reason='INDEPENDENT_REVIEW' THEN
                      NEW.evidence<>'[]'::jsonb AND EXISTS (
                          SELECT 1 FROM governance.worker_result_reviews review
                          JOIN agents.worker_runs author ON (author.organization_id,author.project_id,author.id)=
                              (review.organization_id,review.project_id,review.source_worker_run_id)
                          JOIN agents.worker_definition_versions version ON version.id=w.worker_definition_version_id
                          JOIN agents.worker_definitions definition ON definition.id=version.worker_definition_id
                          WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id,review.id,review.source_worker_run_id)=
                              (w.organization_id,w.project_id,w.id,NEW.qa_review_id,w.derived_from_worker_run_id)
                            AND definition.worker_role='QUALITY_ASSURANCE'
                            AND author.context_package_version_id<>w.context_package_version_id
                      ) ELSE NEW.qa_review_id IS NULL END
            ) THEN
                RAISE EXCEPTION 'Independent QA input requires the exact assigned Review and admitted evidence'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- The manifest used by 0083 and the locked physical references must describe the same QA evidence.
            IF NEW.qa_review_id IS NOT NULL AND (
                NOT governance.lock_current_manager_review_context(NEW.organization_id,NEW.project_id,NEW.context_version_id)
                OR EXISTS (
                    SELECT 1 FROM jsonb_array_elements(NEW.evidence) evidence(ref)
                    WHERE NOT EXISTS (
                        SELECT 1 FROM context.context_package_items item
                        LEFT JOIN requirements.requirement_versions requirement ON (requirement.organization_id,requirement.project_id,requirement.id)=
                            (item.organization_id,item.project_id,item.requirement_version_id)
                        LEFT JOIN artifacts.artifact_versions artifact ON (artifact.organization_id,artifact.project_id,artifact.id)=
                            (item.organization_id,item.project_id,item.artifact_version_id)
                        LEFT JOIN sources.source_versions source ON (source.organization_id,source.project_id,source.id)=
                            (item.organization_id,item.project_id,item.source_version_id)
                        WHERE (item.organization_id,item.project_id,item.context_package_version_id)=
                            (NEW.organization_id,NEW.project_id,NEW.context_version_id)
                          AND CASE item.item_kind
                              WHEN 'REQUIREMENT_VERSION' THEN evidence.ref->>'objectType'='RequirementVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(requirement.requirement_id::text,requirement.id::text)
                              WHEN 'ARTIFACT_VERSION' THEN evidence.ref->>'objectType'='ArtifactVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(artifact.artifact_id::text,artifact.id::text)
                                AND (evidence.ref->>'checksum' IS NULL OR evidence.ref->>'checksum'=encode(artifact.content_checksum,'hex'))
                              WHEN 'SOURCE_VERSION' THEN evidence.ref->>'objectType'='SourceVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(source.source_id::text,source.id::text)
                                AND (evidence.ref->>'checksum' IS NULL OR evidence.ref->>'checksum'=encode(source.checksum_sha256,'hex'))
                              ELSE false END
                    )
                )
            ) THEN
                RAISE EXCEPTION 'Independent QA evidence does not match the admitted Context versions'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION execution.check_worker_qa_input_scope() FROM PUBLIC;
        CREATE TRIGGER trg_worker_result_input_scope_qa BEFORE INSERT ON execution.worker_result_input_scopes
            FOR EACH ROW EXECUTE FUNCTION execution.check_worker_qa_input_scope();

        CREATE FUNCTION execution.require_worker_qa_input_start() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id)=(NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
            ) AND NOT EXISTS (
                SELECT 1 FROM execution.worker_result_input_scopes admitted
                WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,admitted.context_version_id)=
                    (NEW.organization_id,NEW.project_id,NEW.id,NEW.started_with_readiness_evaluation_id,NEW.context_package_version_id)
                  AND admitted.assignment_id=nullif(current_setting('app.worker_start_assignment',true),'')::uuid
                  AND admitted.qa_review_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Independent QA start requires its exact admitted Review scope'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION execution.require_worker_qa_input_start() FROM PUBLIC;
        CREATE TRIGGER trg_worker_start_qa_input
            BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs
            FOR EACH ROW WHEN (NEW.derivation_reason='INDEPENDENT_REVIEW' AND NEW.started_with_readiness_evaluation_id IS NOT NULL)
            EXECUTE FUNCTION execution.require_worker_qa_input_start();
    """)
    # Match the exact existing resolver body and retain its OID, owner, ACL and security configuration.
    op.execute("""
        DO $migration$
        DECLARE
            original text := pg_get_functiondef('platform.resolve_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)'::regprocedure);
            marker text := $marker$AND (result.id IS NOT NULL OR w.status<>'RESULT_SUBMITTED')$marker$;
            fence text := $fence$AND (w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' OR EXISTS (
                  SELECT 1 FROM execution.worker_result_input_scopes admitted
                  WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                         admitted.context_version_id,admitted.assignment_id)=
                        (w.organization_id,w.project_id,w.id,e.id,w.context_package_version_id,a.id)
                    AND admitted.qa_review_id IS NOT NULL
              ))$fence$;
        BEGIN
            IF length(original)-length(replace(original,marker,''))<>length(marker) THEN
                RAISE EXCEPTION 'Unexpected Worker input resume resolver';
            END IF;
            EXECUTE replace(original,marker,marker || chr(10) || '              ' || fence);
        END $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve admitted QA Review identity.")
