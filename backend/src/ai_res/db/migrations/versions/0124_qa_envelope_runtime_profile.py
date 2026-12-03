"""Bind configured QA envelopes to the immutable Runtime profile without rewriting old input.

Legacy definitions without a Runtime profile retain their exact JSON shape.
"""

from alembic import op

revision = "7d1c486e0124"
down_revision = "6c0b375d0123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.check_worker_qa_envelope() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            expected jsonb;
        BEGIN
            -- The input scope triggers have already locked the reviewer Run and validated Context evidence.
            SELECT jsonb_build_object(
                'contractVersion',w.input_contract_version,'workerRunId',w.id,
                'organizationId',w.organization_id,'projectId',w.project_id,'epicId',t.epic_id,'taskId',t.id,
                'workerDefinitionId',definition.id,'workerRole',definition.worker_role,
                'contextPackageVersionId',context_version.id,'contextChecksum',encode(context_version.content_digest,'hex'),
                'planVersionId',pv.id,
                'goal','Independently evaluate the approved acceptance criteria against the assigned evidence.',
                'scope','{}'::jsonb,'inputRefs',evidence.refs,
                'expectedOutputSchema',jsonb_build_object('schemaId',d.output_schema_id,'schemaVersion',d.output_schema_version),
                'acceptanceCriteria',criteria.entries,'allowedTools','[]'::jsonb,'correlationId',parent.correlation_id,
                'attempt',w.attempt_number,'idempotencyKey','qa-input:' || a.id::text,
                'runPurpose','INDEPENDENT_QA','parentWorkerRunId',review.source_worker_run_id,'reviewId',review.id
            ) || CASE WHEN d.runtime_profile_version IS NULL THEN '{}'::jsonb
                ELSE jsonb_build_object('runtimeProfileVersion',d.runtime_profile_version) END INTO expected
            FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=(w.id,w.latest_readiness_evaluation_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN agents.worker_definitions definition ON definition.id=d.worker_definition_id
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id,a.id)=(w.id,gate.id,NEW.assignment_id)
            JOIN platform.operation_execution_assignments parent ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
                (w.organization_id,w.project_id,w.operation_id,a.operation_assignment_id)
            JOIN governance.worker_result_reviews review ON (review.organization_id,review.project_id,review.reviewer_worker_run_id,
                                                            review.source_worker_run_id,review.id)=
                (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id,NEW.qa_review_id)
            JOIN context.context_package_versions context_version ON (context_version.organization_id,context_version.project_id,context_version.id)=
                (w.organization_id,w.project_id,w.context_package_version_id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id,execution.plan_version_id)=
                (w.organization_id,w.project_id,w.operation_id,gate.plan_version_id)
            JOIN work.plan_versions pv ON (pv.organization_id,pv.project_id,pv.id)=
                (execution.organization_id,execution.project_id,execution.plan_version_id)
            JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.epic_id,plan.id)=
                (w.organization_id,w.project_id,t.epic_id,pv.plan_id)
            JOIN governance.plan_version_decisions decision ON (decision.organization_id,decision.project_id,decision.plan_version_id,
                                                                decision.id,decision.content_hash)=
                (execution.organization_id,execution.project_id,pv.id,execution.decision_id,pv.content_hash)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (execution.organization_id,execution.project_id,execution.operation_id,t.id)
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(plan_item.value)->0->'acceptance_criteria' AS descriptions
                FROM jsonb_array_elements(pv.snapshot->'items') AS plan_item(value)
                WHERE plan_item.value->>'id'=item.item_id::text
                HAVING count(*)=1
            ) approved_item
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object('criterionId',item.item_id::text || ':' || criterion.ordinality::text,
                           'description',criterion.value,'verificationMethod','INDEPENDENT_QA') ORDER BY criterion.ordinality) AS entries
                FROM jsonb_array_elements(approved_item.descriptions) WITH ORDINALITY AS criterion(value,ordinality)
                HAVING count(*)>0 AND bool_and(jsonb_typeof(criterion.value)='string' AND criterion.value#>>'{}' ~ '[^[:space:]]')
            ) criteria
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object(
                    'objectType',CASE ref.value->>'kind' WHEN 'ARTIFACT_VERSION' THEN 'ArtifactVersion'
                        WHEN 'REQUIREMENT_VERSION' THEN 'RequirementVersion' WHEN 'SOURCE_VERSION' THEN 'SourceVersion' END,
                    'objectId',ref.value->'objectId','versionId',ref.value->'versionId','checksum',ref.value->'contentDigest'
                ) ORDER BY (ref.value->>'kind') COLLATE "C", (ref.value->>'versionId') COLLATE "C") AS refs
                FROM jsonb_array_elements(context_version.builder_manifest->'items') AS ref(value)
            ) evidence
            WHERE (w.organization_id,w.project_id,w.id,w.context_package_version_id,gate.id)=
                (NEW.organization_id,NEW.project_id,NEW.worker_run_id,NEW.context_version_id,NEW.evaluation_id)
              AND w.derivation_reason='INDEPENDENT_REVIEW' AND definition.worker_role='QUALITY_ASSURANCE'
              AND review.visible_result_reason IS NULL
              AND (gate.task_version,gate.context_package_version_id,gate.worker_definition_version_id)=
                  (t.row_version,context_version.id,d.id)
              AND gate.evaluation_status='COMPLETED' AND gate.gate_outcome='READY'
              AND gate.ready_snapshot#>>'{snapshot,task,plan_item_id}'=item.item_id::text
              AND gate.ready_snapshot#>>'{snapshot,task,plan_hash}'=encode(pv.content_hash,'hex')
              AND gate.ready_snapshot#>>'{snapshot,task,context_manifest_hash}'=encode(context_version.content_digest,'hex')
              AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
              AND decision.decision='APPROVE' AND item.item_id=ANY(decision.approved_items)
              AND evidence.refs=NEW.evidence;

            IF expected IS NULL OR NEW.qa_envelope IS DISTINCT FROM expected THEN
                RAISE EXCEPTION 'QA envelope must match the approved blind-first input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION execution.check_worker_qa_envelope() FROM PUBLIC;
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve admitted immutable envelopes with a reviewed forward-fix.")
