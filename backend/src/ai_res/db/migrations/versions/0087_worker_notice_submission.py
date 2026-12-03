"""Persist immutable DOC-088 WorkerNotices under exact started-attempt scope.

Revision ID: c9216f4b0087
Revises: 9dd5214c0086
"""

from alembic import op

revision = "c9216f4b0087"
down_revision = "9dd5214c0086"
branch_labels = None
depends_on = None

_MATCH = "platform.matches_worker_notice_action(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
_STORE = "platform.store_worker_notice_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,text,text,uuid)"
_TABLES = ("agents.worker_notices", "execution.worker_notice_submission_receipts")
_NOTICE_TYPES = """'MISSING_INFORMATION','CONFLICT_DETECTED','BLOCKER','RISK_DETECTED','CLARIFICATION_REQUEST',
                    'SCOPE_CHANGE_PROPOSAL','TOOL_UNAVAILABLE'"""


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE agents.worker_notices (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            contract_version text NOT NULL CHECK (contract_version='1.1'),
            notice_type text NOT NULL CHECK (notice_type IN ({_NOTICE_TYPES})),
            payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
            payload_hash bytea NOT NULL CHECK (octet_length(payload_hash)=32),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (worker_run_id,id),
            UNIQUE (organization_id,project_id,worker_run_id,evaluation_id,id),
            FOREIGN KEY (organization_id,project_id,worker_run_id) REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (worker_run_id,evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id,id)
        );

        CREATE TABLE execution.worker_notice_submission_receipts (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            notice_id uuid NOT NULL,
            key_id text NOT NULL CHECK (key_id ~ '^[A-Za-z0-9._-]{{1,32}}$'),
            key_hash bytea NOT NULL CHECK (octet_length(key_hash)=32),
            body_hash bytea NOT NULL CHECK (octet_length(body_hash)=32),
            PRIMARY KEY (worker_run_id,notice_id),
            UNIQUE (worker_run_id,key_id,key_hash),
            FOREIGN KEY (organization_id,project_id,worker_run_id,evaluation_id,notice_id)
                REFERENCES agents.worker_notices(organization_id,project_id,worker_run_id,evaluation_id,id)
        );
    """)
    for table in _TABLES:
        name = table.split(".")[1]
        op.execute(f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{name}_owner ON {table} TO ai_res_owner
                USING (coalesce(current_setting('app.migration_mode',true),'')='on')
                WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
            CREATE TRIGGER trg_{name}_immutable BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
            CREATE TRIGGER trg_{name}_no_truncate BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();
        """)

    op.execute(f"""
        CREATE FUNCTION platform.matches_worker_notice_action(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) binding
                JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id,w.id)=
                    (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (w.organization_id,w.project_id,w.id,grant_ref)
                WHERE w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED') AND g.scope_snapshot->'actions' ? 'worker_run.store_notice'
            )
        $body$;

        CREATE FUNCTION platform.store_worker_notice_submission(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, key_digests jsonb, active_key text,
            payload_text text, audit_ref uuid
        ) RETURNS TABLE (outcome text,notice_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            binding record;
            facts record;
            prior record;
            payload jsonb;
            payload_digest bytea;
            submitted_notice_id uuid;
            submitted_notice_type text;
        BEGIN
            IF (jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{{1,32}}$' AND key_digests ? active_key) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digests)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{{1,32}}$' OR CASE
                    WHEN jsonb_typeof(entry.digests)='object' THEN
                        (entry.digests-ARRAY['keyHash','bodyHash'])<>'{{}}'::jsonb
                        OR jsonb_typeof(entry.digests->'keyHash') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(entry.digests->'bodyHash') IS DISTINCT FROM 'string'
                        OR entry.digests->>'keyHash' !~ '^[0-9a-f]{{64}}$'
                        OR entry.digests->>'bodyHash' !~ '^[0-9a-f]{{64}}$'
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

            SELECT w.status,w.output_contract_version,admitted.evidence INTO facts
            FROM agents.worker_runs w
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,evaluation_ref,w.context_package_version_id,assignment_ref)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=
                  (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
              AND w.started_with_readiness_evaluation_id=evaluation_ref AND jsonb_typeof(admitted.evidence)='array';
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            payload := payload_text::jsonb;
            IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            submitted_notice_type := payload->>'noticeType';
            -- Coordination proposals require atomic S24 admission in a separate authorized slice.
            IF ((payload-ARRAY['contractVersion','workerRunId','noticeId','noticeType','severity','message',
                    'evidenceRefs','proposedNextAction','createdAt'])='{{}}'::jsonb
                AND payload->>'contractVersion'='1.1' AND payload->>'contractVersion'=facts.output_contract_version
                AND lower(payload->>'workerRunId')=worker_run_ref::text
                AND lower(payload->>'noticeId') ~ '^[0-9a-f]{{8}}(-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}$'
                AND submitted_notice_type IN ({_NOTICE_TYPES})
                AND payload->>'severity' IN ('INFO','LOW','MEDIUM','HIGH','CRITICAL')
                AND jsonb_typeof(payload->'message')='string' AND jsonb_typeof(payload->'createdAt')='string'
                AND (NOT payload ? 'proposedNextAction' OR jsonb_typeof(payload->'proposedNextAction') IN ('string','null'))
                AND jsonb_typeof(coalesce(payload->'evidenceRefs','[]'::jsonb))='array') IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            submitted_notice_id := (payload->>'noticeId')::uuid;
            payload_digest := sha256(convert_to(payload_text,'UTF8'));
            IF EXISTS (
                SELECT 1 FROM jsonb_array_elements(coalesce(payload->'evidenceRefs','[]'::jsonb)) supplied(ref) WHERE NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                )
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash INTO prior
            FROM execution.worker_notice_submission_receipts r
            JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
            WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.notice_id)=
                (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id);
            IF NOT FOUND THEN
                SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash INTO prior
                FROM jsonb_each(key_digests) AS accepted(key_id,digests)
                JOIN execution.worker_notice_submission_receipts r ON
                    (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.key_id,r.key_hash)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,
                     accepted.key_id,decode(accepted.digests->>'keyHash','hex'))
                JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
                LIMIT 1;
            END IF;

            -- The started Run lock serializes inserts across active key rotations and the result transition.
            IF prior.notice_id IS NULL AND (facts.status NOT IN ('STARTING','RUNNING') OR binding.result_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM execution.worker_notice_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref)
                  AND NOT key_digests ? r.key_id
            )) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF prior.notice_id IS NOT NULL THEN
                IF (prior.notice_id,prior.key_hash,prior.body_hash,prior.payload_hash) IS DISTINCT FROM
                    (submitted_notice_id,decode(key_digests#>>ARRAY[prior.key_id,'keyHash'],'hex'),
                     decode(key_digests#>>ARRAY[prior.key_id,'bodyHash'],'hex'),payload_digest) THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,submitted_notice_id;
                END IF;
                RETURN;
            END IF;

            INSERT INTO agents.worker_notices (organization_id,project_id,worker_run_id,id,evaluation_id,contract_version,
                notice_type,payload,payload_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,submitted_notice_id,evaluation_ref,facts.output_contract_version,
                    submitted_notice_type,payload,payload_digest);
            INSERT INTO execution.worker_notice_submission_receipts (organization_id,project_id,worker_run_id,evaluation_id,notice_id,
                key_id,key_hash,body_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id,
                    active_key,decode(key_digests#>>ARRAY[active_key,'keyHash'],'hex'),decode(key_digests#>>ARRAY[active_key,'bodyHash'],'hex'));
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_NOTICE_RECORDED','WORKER_NOTICE',submitted_notice_id,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref));
            RETURN QUERY SELECT 'STORED'::text,submitted_notice_id;
        END $body$;
    """)  # noqa: S608 - static DOC-007 notice types, with runtime values bound as arguments
    for signature in (_MATCH, _STORE):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve immutable WorkerNotice submission receipts.")
