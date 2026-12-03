"""Record the immutable DOC-088 WorkerResult and its exact submission receipt.

Revision ID: b81a5c790084
Revises: 8fd827da0083
"""

from alembic import op

revision = "b81a5c790084"
down_revision = "8fd827da0083"
branch_labels = None
depends_on = None

_RESOLVE = "platform.resolve_worker_result_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
_STORE = "platform.store_worker_result_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,bytea,jsonb,text,text,uuid,uuid,uuid,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.worker_result_submission_receipts (
            worker_run_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            result_id uuid NOT NULL,
            key_id text NOT NULL CHECK (key_id ~ '^[A-Za-z0-9._-]{1,32}$'),
            key_hash bytea NOT NULL CHECK (octet_length(key_hash)=32),
            body_hash bytea NOT NULL CHECK (octet_length(body_hash)=32),
            FOREIGN KEY (organization_id,project_id,worker_run_id) REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (worker_run_id,evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id,id),
            FOREIGN KEY (worker_run_id,result_id) REFERENCES agents.worker_results(worker_run_id,id)
        );
        ALTER TABLE execution.worker_result_submission_receipts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.worker_result_submission_receipts FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_result_submission_receipts_owner ON execution.worker_result_submission_receipts TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        CREATE TRIGGER trg_worker_result_submission_receipts_immutable BEFORE UPDATE OR DELETE ON execution.worker_result_submission_receipts
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION platform.resolve_worker_result_submission(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (task_id uuid, worker_role text, definition_version_id uuid, output_contract_version text,
            output_schema_id text, output_schema_version text, output_contract_hash bytea, evidence jsonb)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT w.task_id,d.worker_role,dv.id,dv.output_contract_version,dv.output_schema_id,dv.output_schema_version,
                   e.output_contract_hash,admitted.evidence
            FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) binding
            JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,binding.organization_id,binding.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=w.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,evaluation_ref)
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,e.id,w.context_package_version_id,assignment_ref)
            WHERE w.output_contract_version=dv.output_contract_version AND e.output_contract_hash IS NOT NULL
              AND jsonb_typeof(admitted.evidence)='array'
              AND platform.matches_worker_result_action(assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires)
        $body$;

        CREATE FUNCTION platform.store_worker_result_submission(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, request_digest bytea, key_digests jsonb, active_key text,
            payload_text text, proposed_result_ref uuid, audit_ref uuid, event_ref uuid, outbox_ref uuid
        ) RETURNS TABLE (outcome text,result_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            binding record;
            facts record;
            prior record;
            payload jsonb;
        BEGIN
            IF (octet_length(request_digest)=32 AND jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{1,32}$' AND key_digests ? active_key) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digest_hex)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{1,32}$' OR jsonb_typeof(entry.digest_hex)<>'string'
                   OR entry.digest_hex#>>'{}' !~ '^[0-9a-f]{64}$'
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT active.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) active;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            PERFORM 1 FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            );
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            SELECT current_scope.* INTO facts FROM platform.resolve_worker_result_submission(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            payload := payload_text::jsonb;
            IF (jsonb_typeof(payload)='object'
                AND (lower(payload->>'workerRunId'),lower(payload->>'taskId'),payload->>'workerRole',payload->>'contractVersion')=
                    (worker_run_ref::text,facts.task_id::text,facts.worker_role,facts.output_contract_version)
                AND jsonb_typeof(payload->'findings')='array' AND jsonb_typeof(payload->'artifactRefs')='array'
                AND payload->'proposedChanges'='[]'::jsonb AND coalesce(payload->'toolExecutionRefs','[]'::jsonb)='[]'::jsonb
                AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT jsonb_path_query(payload,'$.findings[*].evidenceRefs[*]') AS ref
                        UNION ALL SELECT jsonb_array_elements(payload->'artifactRefs')
                    ) supplied WHERE NOT EXISTS (
                        SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                    )
                )) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;

            IF platform.matches_worker_result_action(assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires)
               IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF binding.result_id IS NOT NULL THEN
                SELECT r.key_id,r.key_hash,r.body_hash INTO prior FROM execution.worker_result_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.result_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,binding.result_id);
                IF NOT FOUND OR prior.key_hash IS DISTINCT FROM decode(key_digests->>prior.key_id,'hex') THEN
                    RETURN QUERY SELECT 'ALREADY_STORED'::text,NULL::uuid;
                ELSIF prior.body_hash<>request_digest THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,binding.result_id;
                END IF;
                RETURN;
            END IF;

            INSERT INTO agents.worker_results (id,organization_id,project_id,worker_run_id,contract_version,payload,payload_hash)
            VALUES (proposed_result_ref,binding.organization_id,binding.project_id,worker_run_ref,facts.output_contract_version,
                    payload,sha256(convert_to(payload_text,'UTF8')));
            INSERT INTO execution.worker_result_submission_receipts
                (worker_run_id,organization_id,project_id,evaluation_id,result_id,key_id,key_hash,body_hash)
            VALUES (worker_run_ref,binding.organization_id,binding.project_id,evaluation_ref,proposed_result_ref,
                    active_key,decode(key_digests->>active_key,'hex'),request_digest);
            PERFORM platform.append_worker_result_submitted(worker_run_ref,proposed_result_ref,event_ref,outbox_ref,binding.correlation_id);
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_RESULT_SUBMITTED','WORKER_RESULT',proposed_result_ref,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref));
            RETURN QUERY SELECT 'STORED'::text,proposed_result_ref;
        END $body$;
    """)
    for signature in (_RESOLVE, _STORE):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve immutable WorkerResult submission receipts.")
