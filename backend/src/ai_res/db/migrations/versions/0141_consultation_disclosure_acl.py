"""Require a revocable security-owner decision for each exact consultation disclosure."""

from alembic import op

revision = "ac312dc00141"
down_revision = "ac312dc00140"
branch_labels = None
depends_on = None

_WRITE = "platform.set_consultation_disclosure(uuid,uuid,uuid,bytea,text,uuid,uuid,uuid,uuid,text,timestamptz,jsonb,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE platform.consultation_disclosure_operators (
            database_login name NOT NULL,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            user_id uuid NOT NULL,
            PRIMARY KEY (database_login,organization_id,project_id,user_id),
            FOREIGN KEY (organization_id,project_id) REFERENCES project.projects(organization_id,id),
            FOREIGN KEY (organization_id,user_id) REFERENCES iam.users(organization_id,id)
        );
        CREATE TABLE execution.consultation_disclosure_grants (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            source_grant_id uuid NOT NULL,
            coordination_request_id uuid NOT NULL,
            review_decision_id uuid NOT NULL,
            projection_sha256 text NOT NULL CHECK (projection_sha256 ~ '^[0-9a-f]{64}$'),
            evidence_refs jsonb NOT NULL CHECK (jsonb_typeof(evidence_refs)='array'),
            expires_at timestamptz NOT NULL,
            approved_by uuid NOT NULL,
            issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            revoked_at timestamptz,
            CHECK (expires_at>issued_at AND (revoked_at IS NULL OR revoked_at>=issued_at)),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id,coordination_request_id)
                REFERENCES agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id),
            FOREIGN KEY (source_worker_run_id,source_grant_id) REFERENCES execution.worker_run_grants(worker_run_id,id),
            FOREIGN KEY (organization_id,project_id,review_decision_id)
                REFERENCES governance.manager_worker_result_decisions(organization_id,project_id,id),
            FOREIGN KEY (organization_id,approved_by) REFERENCES iam.users(organization_id,id)
        );
        CREATE UNIQUE INDEX uq_live_consultation_disclosure
            ON execution.consultation_disclosure_grants
                (organization_id,project_id,source_worker_run_id,source_grant_id,coordination_request_id,review_decision_id,projection_sha256)
            WHERE revoked_at IS NULL;
    """)
    for table in ("platform.consultation_disclosure_operators", "execution.consultation_disclosure_grants"):
        op.execute(f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_owner ON {table} TO ai_res_owner
                USING (coalesce(current_setting('app.migration_mode',true),'')='on')
                WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
            REVOKE ALL ON TABLE {table} FROM PUBLIC;
        """)
    op.execute("""
        CREATE FUNCTION platform.set_consultation_disclosure(
            org_ref uuid, project_ref uuid, user_ref uuid, bearer_digest bytea, session_proof text, source_ref uuid, grant_ref uuid,
            request_ref uuid, review_ref uuid, projection_hash text, expiry timestamptz, allowed_refs jsonb, acl_ref uuid
        ) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            prior execution.consultation_disclosure_grants%ROWTYPE;
            action_name text;
            verified_session uuid;
        BEGIN
            IF current_setting('transaction_isolation')<>'read committed' OR request_ref IS NULL OR acl_ref IS NULL
               OR projection_hash IS NULL OR projection_hash !~ '^[0-9a-f]{64}$'
               OR octet_length(bearer_digest) IS DISTINCT FROM 32
               OR session_proof IS NULL OR session_proof !~ '^[A-Za-z0-9_-]{43}$' THEN
                RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege';
            END IF;

            PERFORM 1 FROM platform.consultation_disclosure_operators operator
                WHERE (operator.database_login,operator.organization_id,operator.project_id,operator.user_id)=
                      (session_user,org_ref,project_ref,user_ref) FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;
            PERFORM 1 FROM iam.users u JOIN organization.memberships m
                ON (m.organization_id,m.user_id)=(u.organization_id,u.id)
                WHERE (u.organization_id,u.id)=(org_ref,user_ref) AND u.status='ACTIVE' AND m.status='ACTIVE' FOR SHARE OF u,m;
            IF NOT FOUND THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;
            PERFORM 1 FROM iam.mfa_factors f WHERE (f.organization_id,f.user_id,f.status)=(org_ref,user_ref,'ACTIVE')
                ORDER BY f.id FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;
            SELECT s.id INTO verified_session FROM iam.sessions s
                WHERE (s.organization_id,s.user_id,s.csrf_digest)=(org_ref,user_ref,sha256(convert_to(session_proof,'UTF8')))
                  AND s.session_digest=bearer_digest AND s.revoked_at IS NULL AND s.mfa_verified_at IS NOT NULL
                  AND least(s.idle_expires_at,s.absolute_expires_at)>clock_timestamp() ORDER BY s.id LIMIT 1 FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;

            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.consultation_disclosure:'||acl_ref::text,0));
            PERFORM pg_advisory_xact_lock(hashtextextended(
                'ai_res.consultation_disclosure_scope:'||org_ref::text||project_ref::text||source_ref::text||grant_ref::text
                ||request_ref::text||review_ref::text||projection_hash,0));
            SELECT * INTO prior FROM execution.consultation_disclosure_grants a WHERE a.id=acl_ref FOR UPDATE;
            IF NOT EXISTS (
                SELECT 1 FROM iam.sessions s WHERE s.id=verified_session AND least(s.idle_expires_at,s.absolute_expires_at)>clock_timestamp()
            ) THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;

            IF prior.id IS NOT NULL AND
                (prior.organization_id,prior.project_id,prior.source_worker_run_id,prior.source_grant_id,
                 prior.coordination_request_id,prior.review_decision_id,prior.projection_sha256) IS DISTINCT FROM
                (org_ref,project_ref,source_ref,grant_ref,request_ref,review_ref,projection_hash) THEN
                RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege';
            END IF;
            IF expiry IS NULL AND allowed_refs IS NULL THEN
                IF prior.id IS NULL THEN
                    RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege';
                END IF;
                IF prior.revoked_at IS NOT NULL THEN RETURN acl_ref; END IF;
                UPDATE execution.consultation_disclosure_grants SET revoked_at=clock_timestamp() WHERE id=acl_ref;
                action_name := 'CONSULTATION_DISCLOSURE_REVOKED';
            ELSE
                IF expiry IS NULL OR jsonb_typeof(allowed_refs) IS DISTINCT FROM 'array' OR octet_length(allowed_refs::text)>65536 THEN
                    RAISE EXCEPTION 'invalid consultation scope' USING ERRCODE='check_violation';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM jsonb_array_elements(allowed_refs) evidence(ref)
                    WHERE jsonb_typeof(ref) IS DISTINCT FROM 'object'
                       OR ((ref ?& ARRAY['objectType','objectId','versionId'])
                           AND (ref-ARRAY['objectType','objectId','versionId','checksum'])='{}'::jsonb
                           AND ref->>'objectType' IN ('SourceVersion','RequirementVersion','ArtifactVersion')
                           AND ref->>'objectId' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                           AND ref->>'versionId' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                           AND (NOT ref ? 'checksum' OR (
                               jsonb_typeof(ref->'checksum')='string' AND ref->>'checksum' ~ '^[0-9a-f]{64}$'
                           ))) IS NOT TRUE
                ) OR jsonb_array_length(allowed_refs) <> (SELECT count(DISTINCT ref) FROM jsonb_array_elements(allowed_refs) evidence(ref)) THEN
                    RAISE EXCEPTION 'invalid consultation evidence scope' USING ERRCODE='check_violation';
                END IF;
                IF prior.id IS NOT NULL THEN
                    IF prior.revoked_at IS NULL AND (prior.approved_by,prior.expires_at,prior.evidence_refs)=(user_ref,expiry,allowed_refs)
                        THEN RETURN acl_ref; END IF;
                    RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM agents.worker_coordination_requests r
                    JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                        (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
                    JOIN agents.worker_coordination_executions b
                      ON (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)=
                         (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                    JOIN governance.manager_worker_result_decisions d ON (d.organization_id,d.project_id,d.worker_run_id)=
                        (b.organization_id,b.project_id,b.child_worker_run_id)
                    WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id,r.id,d.id)=
                        (org_ref,project_ref,source_ref,grant_ref,request_ref,review_ref)
                      AND r.request_type='CONSULTATION' AND b.run_purpose='CONSULTATION'
                      AND d.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION'
                      AND d.decision#>>'{consultationDisclosure,coordinationRequestId}'=request_ref::text
                      AND d.decision#>>'{consultationDisclosure,projectionSha256}'=projection_hash
                      AND g.revoked_at IS NULL AND expiry<=g.expires_at AND expiry>clock_timestamp()
                ) THEN RAISE EXCEPTION 'consultation authority unavailable' USING ERRCODE='insufficient_privilege'; END IF;
                INSERT INTO execution.consultation_disclosure_grants (
                    id,organization_id,project_id,source_worker_run_id,source_grant_id,coordination_request_id,review_decision_id,
                    projection_sha256,evidence_refs,expires_at,approved_by
                ) VALUES (acl_ref,org_ref,project_ref,source_ref,grant_ref,request_ref,review_ref,projection_hash,allowed_refs,expiry,user_ref);
                action_name := 'CONSULTATION_DISCLOSURE_GRANTED';
            END IF;
            INSERT INTO audit.audit_events (
                id,organization_id,project_id,occurred_at,actor_type,actor_id,action,object_type,object_id,result,correlation_id
            ) VALUES (gen_random_uuid(),org_ref,project_ref,clock_timestamp(),'USER',user_ref,action_name,
                      'CONSULTATION_DISCLOSURE',acl_ref,'SUCCEEDED',acl_ref);
            RETURN acl_ref;
        END
        $body$;
    """)
    op.execute(f"""
        REVOKE ALL ON FUNCTION {_WRITE} FROM PUBLIC;
        GRANT USAGE ON SCHEMA platform TO ai_res_consultation_operator;
        GRANT EXECUTE ON FUNCTION {_WRITE} TO ai_res_consultation_operator;
    """)
    _protect_projection()


def _protect_projection() -> None:
    # Preserve the reviewed EXECUTE surface and native receipt. Filter the recorded
    # selection and its exact refs before either a projection or a receipt leaves SQL.
    op.execute("""
        DO $migration$
        DECLARE definition text := pg_get_functiondef(
            'platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)'::regprocedure);
            marker text := $old$            RETURN QUERY
            WITH selected_findings$old$;
            result_marker text := $old$                   accepted.source_valid_until
            WHERE accepted.source_valid_until>clock_timestamp()$old$;
            evidence_marker text := $old$                     OR (proof.ref-ARRAY['objectType','objectId','versionId','checksum']) <> '{}'::jsonb$old$;
        BEGIN
            IF length(definition)-length(replace(definition,marker,''))<>length(marker)
               OR length(definition)-length(replace(definition,result_marker,''))<>length(result_marker)
               OR length(definition)-length(replace(definition,evidence_marker,''))<>length(evidence_marker) THEN
                RAISE EXCEPTION 'Unexpected consultation projection';
            END IF;
            definition := replace(definition,'native_receipt text;', 'native_receipt text; acl record;');
            definition := replace(definition,
                $old$PERFORM set_config('app.worker_consultation_native_receipt','',true);$old$,
                $new$PERFORM set_config('app.worker_consultation_native_receipt','',true);
            PERFORM set_config('app.worker_consultation_disclosure_id','',true);$new$);
            definition := replace(definition,
                $old$PERFORM set_config('app.worker_consultation_native_receipt',native_receipt,true);$old$,
                $new$PERFORM set_config('app.worker_consultation_native_receipt',native_receipt,true);
                    PERFORM set_config('app.worker_consultation_disclosure_id',acl.id::text,true);$new$);
            definition := replace(definition,marker,$new$
            SELECT a.id,a.evidence_refs,a.expires_at INTO acl
            FROM execution.consultation_disclosure_grants a
            WHERE (a.organization_id,a.project_id,a.source_worker_run_id,a.source_grant_id,a.coordination_request_id,
                   a.review_decision_id,a.projection_sha256)=
                  (scope.organization_id,scope.project_id,worker_run_ref,grant_ref,request_ref,
                   accepted.id,selection->>'projectionSha256')
              AND a.revoked_at IS NULL AND a.expires_at>clock_timestamp()
            FOR SHARE OF a;
            IF NOT FOUND THEN RETURN; END IF;

            RETURN QUERY
            WITH selected_findings$new$);
            definition := replace(definition,result_marker,$new$                   least(accepted.source_valid_until,acl.expires_at)
            WHERE least(accepted.source_valid_until,acl.expires_at)>clock_timestamp()$new$);
            definition := replace(definition,evidence_marker,evidence_marker||$new$
                     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(acl.evidence_refs) allowed(ref) WHERE allowed.ref=proof.ref)$new$);
            EXECUTE definition;
        END
        $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a reviewed forward-fix for consultation policy.")
