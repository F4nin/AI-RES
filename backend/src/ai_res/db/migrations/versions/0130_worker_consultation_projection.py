"""Resolve one accepted consultation projection through exact Worker attempt authority."""

from alembic import op

revision = "a846d0180130"
down_revision = "d20cafb20129"
branch_labels = None
depends_on = None

_READ = "platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.read_worker_consultation_projection(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, request_ref uuid
        ) RETURNS TABLE (decision_id uuid, projection_sha256 text, projection jsonb, valid_until timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            scope record;
            accepted record;
            selection jsonb;
        BEGIN
            SELECT * INTO scope FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            );
            IF NOT FOUND OR scope.result_id IS NOT NULL THEN RETURN; END IF;

            SELECT review.id, review.decision->'consultationDisclosure' AS disclosure, result.id AS result_id, result.payload,
                   least(source.deadline_at,grant_scope.expires_at,credential_expires) AS source_valid_until
            INTO accepted
            FROM agents.worker_coordination_requests request
            JOIN agents.worker_runs source
              ON (source.organization_id,source.project_id,source.id)=(request.organization_id,request.project_id,request.source_worker_run_id)
            JOIN execution.worker_run_grants grant_scope
              ON (grant_scope.organization_id,grant_scope.project_id,grant_scope.worker_run_id,grant_scope.id)=
                 (source.organization_id,source.project_id,source.id,grant_ref)
            JOIN agents.worker_coordination_executions binding
              ON (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id)=
                 (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            JOIN agents.worker_runs child
              ON (child.organization_id,child.project_id,child.id,child.started_with_readiness_evaluation_id)=
                 (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id)
            JOIN agents.worker_run_events terminal
              ON (terminal.worker_run_id,terminal.aggregate_sequence,terminal.aggregate_version)=
                 (child.id,child.last_event_sequence,child.row_version)
            JOIN governance.manager_worker_result_decisions review
              ON (review.organization_id,review.project_id,review.operation_id,review.worker_run_id,review.id)=
                 (child.organization_id,child.project_id,child.operation_id,child.id,terminal.causation_id)
            JOIN agents.worker_results result
              ON (result.organization_id,result.project_id,result.worker_run_id,result.id)=
                 (review.organization_id,review.project_id,review.worker_run_id,review.worker_result_id)
            WHERE (request.organization_id,request.project_id,request.source_worker_run_id,request.id,request.source_grant_id)=
                  (scope.organization_id,scope.project_id,worker_run_ref,request_ref,grant_ref)
              AND request.request_type='CONSULTATION' AND binding.run_purpose='CONSULTATION'
              AND source.status='RUNNING' AND (source.deadline_at IS NULL OR source.deadline_at>clock_timestamp())
              AND grant_scope.revoked_at IS NULL AND grant_scope.expires_at>clock_timestamp()
              AND jsonb_exists(grant_scope.scope_snapshot->'actions','worker_run.read_consultation_result')
              AND child.status='COMPLETED'
              AND (terminal.event_type,terminal.schema_version,terminal.to_status,terminal.actor_type,terminal.actor_id)=
                  ('worker_run.completed',1,'COMPLETED','MANAGER',review.assignment_id)
              AND terminal.data->>'resultRef'=result.id::text AND child.result_ref->>'id'=result.id::text
              AND result.contract_version=child.output_contract_version
              AND result.payload->>'resultStatus'='COMPLETED'
              AND review.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION'
              AND review.verification_status IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS')
              AND NOT review.human_approval_required AND NOT review.escalation_required
              AND review.decision#>>'{consultationDisclosure,coordinationRequestId}'=request_ref::text
              AND review.decision#>>'{consultationDisclosure,projectionSha256}' ~ '^[0-9a-f]{64}$';
            IF NOT FOUND THEN RETURN; END IF;

            selection := accepted.disclosure;
            IF jsonb_typeof(selection->'findingIds') IS DISTINCT FROM 'array'
               OR jsonb_typeof(selection->'limitationIndexes') IS DISTINCT FROM 'array' THEN RETURN; END IF;

            RETURN QUERY
            WITH selected_findings AS (
                SELECT item, ordinal
                FROM jsonb_array_elements(accepted.payload->'findings') WITH ORDINALITY AS f(item, ordinal)
                WHERE jsonb_exists(selection->'findingIds',item->>'findingId')
            ), selected_limitations AS (
                SELECT item, 0::bigint AS finding_ordinal, ordinal
                FROM jsonb_array_elements(accepted.payload->'limitations') WITH ORDINALITY AS l(item, ordinal)
                WHERE (selection->'limitationIndexes') @> jsonb_build_array(ordinal-1)
                UNION ALL
                SELECT l.item, f.ordinal, l.ordinal FROM selected_findings f,
                LATERAL jsonb_array_elements(coalesce(f.item->'limitations','[]'::jsonb)) WITH ORDINALITY AS l(item, ordinal)
            )
            SELECT accepted.id, selection->>'projectionSha256',
                   jsonb_build_object('coordinationRequestId',request_ref,'workerResultId',accepted.result_id,
                     'findings',coalesce((SELECT jsonb_agg(jsonb_build_object(
                          'findingId',item->'findingId','classification',item->'classification','statement',item->'statement',
                          'evidenceRefs',item->'evidenceRefs') ORDER BY ordinal) FROM selected_findings),'[]'::jsonb),
                     'limitations',coalesce((SELECT jsonb_agg(item ORDER BY finding_ordinal,ordinal)
                          FROM selected_limitations),'[]'::jsonb)),
                   accepted.source_valid_until
            WHERE accepted.source_valid_until>clock_timestamp()
              AND (SELECT count(*) FROM selected_findings)=jsonb_array_length(selection->'findingIds')
              AND (SELECT count(*) FROM selected_limitations WHERE finding_ordinal=0)=jsonb_array_length(selection->'limitationIndexes')
              AND NOT EXISTS (
                  SELECT 1 FROM selected_findings f
                  CROSS JOIN LATERAL jsonb_array_elements(f.item->'evidenceRefs') AS proof(ref)
                  WHERE jsonb_typeof(proof.ref) IS DISTINCT FROM 'object'
                     OR NOT (proof.ref ?& ARRAY['objectType','objectId','versionId'])
                     OR (proof.ref-ARRAY['objectType','objectId','versionId','checksum']) <> '{}'::jsonb
              );
        END
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_READ} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_READ} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a reviewed forward-fix for signed consultation reads.")
