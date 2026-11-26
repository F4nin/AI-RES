"""Atomically admit an exact DOC-088 Notice and its S24 proposal.

Revision ID: d39b9c8f0089
Revises: 4bf03c1d0088
"""

from alembic import op

revision = "d39b9c8f0089"
down_revision = "4bf03c1d0088"
branch_labels = None
depends_on = None

_STORE = ("platform.store_worker_coordination_notice(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,text,text,text,uuid,"
          "integer,integer,interval,text,timestamptz)")


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_notices ADD COLUMN coordination_request_id uuid;
        ALTER TABLE agents.worker_notices
            DROP CONSTRAINT worker_notices_notice_type_check,
            ADD CONSTRAINT ck_worker_notices_coordination_type CHECK (
                (coordination_request_id IS NULL AND notice_type IN (
                    'MISSING_INFORMATION','CONFLICT_DETECTED','BLOCKER','RISK_DETECTED','CLARIFICATION_REQUEST',
                    'SCOPE_CHANGE_PROPOSAL','TOOL_UNAVAILABLE'))
                OR (coordination_request_id IS NOT NULL AND notice_type IN (
                    'CONSULTATION_REQUEST','DELEGATED_SUBTASK_PROPOSAL','HANDOFF_PROPOSAL'))
            ),
            ADD CONSTRAINT uq_worker_notices_coordination_request UNIQUE (worker_run_id,coordination_request_id),
            ADD CONSTRAINT fk_worker_notices_coordination_request
                FOREIGN KEY (organization_id,project_id,worker_run_id,coordination_request_id)
                REFERENCES agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id);

        CREATE FUNCTION platform.store_worker_coordination_notice(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, key_digests jsonb, active_key text,
            notice_text text, proposal_text text, audit_ref uuid,
            max_depth integer, max_outstanding integer, max_request_age interval, trusted_traceparent text, server_received_at timestamptz
        ) RETURNS TABLE (outcome text,notice_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            binding record;
            facts record;
            prior record;
            notice jsonb;
            proposal jsonb;
            submitted_notice_id uuid;
            submitted_notice_type text;
            proposal_id uuid;
            proposal_type text;
            proposal_key text;
            notice_digest bytea;
            proposal_digest bytea;
            linked_proposal boolean;
            requested_at timestamptz;
        BEGIN
            IF (max_depth>0 AND max_outstanding>0 AND max_request_age>interval '0'
                AND isfinite(server_received_at) AND server_received_at<=clock_timestamp()
                AND jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{1,32}$' AND key_digests ? active_key
                AND (trusted_traceparent IS NULL OR (
                    trusted_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'
                    AND split_part(trusted_traceparent,'-',2)<>repeat('0',32)
                    AND split_part(trusted_traceparent,'-',3)<>repeat('0',16)
                ))) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digests)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{1,32}$' OR CASE
                    WHEN jsonb_typeof(entry.digests)='object' THEN
                        (entry.digests-ARRAY['keyHash','bodyHash'])<>'{}'::jsonb
                        OR jsonb_typeof(entry.digests->'keyHash') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(entry.digests->'bodyHash') IS DISTINCT FROM 'string'
                        OR entry.digests->>'keyHash' !~ '^[0-9a-f]{64}$'
                        OR entry.digests->>'bodyHash' !~ '^[0-9a-f]{64}$'
                    ELSE true END
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT active.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) active;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            PERFORM 1 FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            );
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT w.status,w.task_id,t.epic_id,w.output_contract_version,admitted.evidence INTO facts
            FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,evaluation_ref,w.context_package_version_id,assignment_ref)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=
                (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
              AND w.started_with_readiness_evaluation_id=evaluation_ref AND jsonb_typeof(admitted.evidence)='array';
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            notice := notice_text::jsonb;
            proposal := proposal_text::jsonb;
            IF jsonb_typeof(notice) IS DISTINCT FROM 'object' OR jsonb_typeof(proposal) IS DISTINCT FROM 'object' THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            submitted_notice_type := notice->>'noticeType';
            proposal_type := CASE submitted_notice_type
                WHEN 'CONSULTATION_REQUEST' THEN 'CONSULTATION'
                WHEN 'DELEGATED_SUBTASK_PROPOSAL' THEN 'DELEGATED_SUBTASK'
                WHEN 'HANDOFF_PROPOSAL' THEN 'HANDOFF'
            END;
            IF ((notice-ARRAY['contractVersion','workerRunId','noticeId','noticeType','severity','message',
                    'evidenceRefs','proposedNextAction','createdAt','coordinationRequest'])='{}'::jsonb
                AND notice->>'contractVersion'='1.1' AND notice->>'contractVersion'=facts.output_contract_version
                AND lower(notice->>'workerRunId')=worker_run_ref::text
                AND lower(notice->>'noticeId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                AND notice->>'severity' IN ('INFO','LOW','MEDIUM','HIGH','CRITICAL')
                AND jsonb_typeof(notice->'message')='string' AND jsonb_typeof(notice->'createdAt')='string'
                AND (NOT notice ? 'proposedNextAction' OR jsonb_typeof(notice->'proposedNextAction') IN ('null','string'))
                AND jsonb_typeof(coalesce(notice->'evidenceRefs','[]'::jsonb))='array'
                AND notice->'coordinationRequest'=proposal AND proposal->>'requestType'=proposal_type
                AND (proposal-ARRAY['contractVersion','coordinationRequestId','sourceWorkerRunId','taskId','projectId','epicId','requestType',
                    'purpose','rationale','targetCapability','inputRefs','expectedOutputSchema','acceptanceCriteria','proposedDependency',
                    'requestedAt','correlationId','idempotencyKey'])='{}'::jsonb
                AND proposal->>'contractVersion'=notice->>'contractVersion'
                AND (lower(proposal->>'sourceWorkerRunId'),lower(proposal->>'taskId'),lower(proposal->>'projectId'),lower(proposal->>'epicId'))=
                    (worker_run_ref::text,facts.task_id::text,binding.project_id::text,facts.epic_id::text)
                AND (NOT proposal ? 'correlationId' OR lower(proposal->>'correlationId')=binding.correlation_id::text)
                AND lower(proposal->>'coordinationRequestId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                AND jsonb_typeof(proposal->'idempotencyKey')='string' AND length(proposal->>'idempotencyKey') BETWEEN 16 AND 128
                AND jsonb_typeof(proposal->'purpose')='string' AND length(proposal->>'purpose') BETWEEN 1 AND 2000
                AND jsonb_typeof(proposal->'rationale')='string' AND length(proposal->>'rationale') BETWEEN 1 AND 4000
                AND proposal->>'targetCapability' IN ('ELICITATION','RESEARCH','BUSINESS_ANALYSIS','REQUIREMENTS','SYSTEM_ANALYSIS',
                    'API_INTEGRATION','MODELING_DIAGRAM_VALIDATION','QUALITY_ASSURANCE','TRACEABILITY_CHANGE')
                AND jsonb_typeof(proposal->'inputRefs')='array'
                AND jsonb_typeof(proposal->'expectedOutputSchema')='object'
                AND jsonb_typeof(proposal->'acceptanceCriteria')='array'
                AND proposal->>'requestedAt' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$'
                AND pg_input_is_valid(proposal->>'requestedAt','timestamptz')) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF jsonb_array_length(proposal->'inputRefs')>100 OR jsonb_array_length(proposal->'acceptanceCriteria') NOT BETWEEN 1 AND 50
                OR EXISTS (
                    SELECT 1 FROM (
                        SELECT jsonb_array_elements(coalesce(notice->'evidenceRefs','[]'::jsonb)) AS ref
                        UNION ALL SELECT jsonb_array_elements(proposal->'inputRefs')
                    ) supplied WHERE NOT EXISTS (
                        SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                    )
                ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            submitted_notice_id := (notice->>'noticeId')::uuid;
            proposal_id := (proposal->>'coordinationRequestId')::uuid;
            proposal_key := proposal->>'idempotencyKey';
            requested_at := (proposal->>'requestedAt')::timestamptz;
            IF requested_at>server_received_at THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            notice_digest := sha256(convert_to(notice_text,'UTF8'));
            proposal_digest := sha256(convert_to(proposal_text,'UTF8'));

            SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash,n.coordination_request_id INTO prior
            FROM execution.worker_notice_submission_receipts r
            JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
            WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.notice_id)=
                (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id);
            IF NOT FOUND THEN
                SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash,n.coordination_request_id INTO prior
                FROM jsonb_each(key_digests) AS accepted(key_id,digests)
                JOIN execution.worker_notice_submission_receipts r ON
                    (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.key_id,r.key_hash)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,
                     accepted.key_id,decode(accepted.digests->>'keyHash','hex'))
                JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
                LIMIT 1;
            END IF;
            IF prior.notice_id IS NOT NULL THEN
                SELECT EXISTS (
                    SELECT 1 FROM agents.worker_coordination_requests r
                    WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id,r.idempotency_key,r.source_grant_id,r.request_hash)=
                        (binding.organization_id,binding.project_id,worker_run_ref,proposal_id,proposal_key,grant_ref,proposal_digest)
                      AND r.request_payload=proposal AND r.requested_event_id IS NOT NULL
                ) INTO linked_proposal;
                IF platform.matches_worker_notice_action(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
                IF (prior.notice_id,prior.key_hash,prior.body_hash,prior.payload_hash,prior.coordination_request_id) IS DISTINCT FROM
                    (submitted_notice_id,decode(key_digests#>>ARRAY[prior.key_id,'keyHash'],'hex'),
                     decode(key_digests#>>ARRAY[prior.key_id,'bodyHash'],'hex'),notice_digest,proposal_id)
                    OR NOT linked_proposal THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,submitted_notice_id;
                END IF;
                RETURN;
            END IF;

            IF EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(binding.organization_id,binding.project_id,worker_run_ref)
                  AND (r.id=proposal_id OR r.idempotency_key=proposal_key)
            ) THEN
                IF platform.matches_worker_notice_action(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
                RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid; RETURN;
            END IF;
            IF facts.status<>'RUNNING' OR binding.result_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM execution.worker_notice_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref)
                  AND NOT key_digests ? r.key_id
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            -- The source Run lock serializes limits and semantic repeats with ordinary S24 submissions.
            IF EXISTS (
                WITH RECURSIVE lineage(id,parent,depth) AS (
                    SELECT w.id,coalesce(e.parent_worker_run_id,w.derived_from_worker_run_id),0 FROM agents.worker_runs w
                    LEFT JOIN agents.worker_coordination_executions e ON e.child_worker_run_id=w.id
                    WHERE (w.id,w.organization_id,w.project_id)=(worker_run_ref,binding.organization_id,binding.project_id)
                    UNION ALL
                    SELECT w.id,coalesce(e.parent_worker_run_id,w.derived_from_worker_run_id),l.depth+1 FROM lineage l
                    JOIN agents.worker_runs w ON (w.id,w.organization_id,w.project_id)=(l.parent,binding.organization_id,binding.project_id)
                    LEFT JOIN agents.worker_coordination_executions e ON e.child_worker_run_id=w.id
                    WHERE l.depth<max_depth
                ) CYCLE id SET repeated USING ancestry_path
                SELECT 1 FROM lineage WHERE repeated OR depth>=max_depth
            ) OR (
                SELECT count(*) FROM agents.worker_coordination_requests r
                LEFT JOIN agents.worker_coordination_manager_decisions m
                    ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                LEFT JOIN agents.worker_coordination_policy_decisions p
                    ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(binding.organization_id,binding.project_id,worker_run_ref)
                  AND m.outcome IS DISTINCT FROM 'REJECT' AND p.effect IS DISTINCT FROM 'DENY'
            )>=max_outstanding OR EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id,r.request_type)=
                    (binding.organization_id,binding.project_id,worker_run_ref,grant_ref,proposal_type)
                  AND regexp_replace(r.request_payload->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')=
                      regexp_replace(proposal->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')
                  AND r.request_payload->'targetCapability'=proposal->'targetCapability'
                  AND r.request_payload->'expectedOutputSchema'=proposal->'expectedOutputSchema'
                  AND r.request_payload->'acceptanceCriteria'=proposal->'acceptanceCriteria'
                  AND r.request_payload->'proposedDependency' IS NOT DISTINCT FROM proposal->'proposedDependency'
                  AND jsonb_typeof(r.request_payload->'inputRefs')='array'
                  AND ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(CASE
                      WHEN jsonb_typeof(r.request_payload->'inputRefs')='array' THEN r.request_payload->'inputRefs' ELSE '[]'::jsonb END) ORDER BY value)=
                      ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(proposal->'inputRefs') ORDER BY value)
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            IF clock_timestamp()-server_received_at>=max_request_age OR platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            INSERT INTO agents.worker_coordination_requests (organization_id,project_id,source_worker_run_id,id,task_id,epic_id,source_grant_id,
                request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id,requested_traceparent)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,proposal_id,facts.task_id,facts.epic_id,grant_ref,
                    proposal_type,proposal,proposal_digest,proposal_key,requested_at,server_received_at,binding.correlation_id,trusted_traceparent);
            INSERT INTO agents.worker_notices (organization_id,project_id,worker_run_id,id,evaluation_id,contract_version,
                notice_type,payload,payload_hash,coordination_request_id)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,submitted_notice_id,evaluation_ref,facts.output_contract_version,
                    submitted_notice_type,notice,notice_digest,proposal_id);
            INSERT INTO execution.worker_notice_submission_receipts (organization_id,project_id,worker_run_id,evaluation_id,notice_id,
                key_id,key_hash,body_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id,
                    active_key,decode(key_digests#>>ARRAY[active_key,'keyHash'],'hex'),decode(key_digests#>>ARRAY[active_key,'bodyHash'],'hex'));
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_NOTICE_RECORDED','WORKER_NOTICE',submitted_notice_id,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref,'coordinationRequestId',proposal_id));
            -- PostgreSQL checks the invoker constraint under the active role; retain the owner role for this check.
            SET CONSTRAINTS audit.trg_outbox_coordination_requested IMMEDIATE;
            RETURN QUERY SELECT 'STORED'::text,submitted_notice_id;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_STORE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_STORE} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve admitted coordination notices and their references.")
