"""Bind the allowed Result evidence to the first admitted Worker input.

Revision ID: 8fd827da0083
Revises: fe4982db0082
"""

from alembic import op

revision = "8fd827da0083"
down_revision = "fe4982db0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.worker_result_input_scopes (
            worker_run_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            assignment_id uuid NOT NULL REFERENCES platform.worker_dispatch_assignments(id),
            evaluation_id uuid NOT NULL,
            context_version_id uuid NOT NULL,
            evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence)='array'),
            FOREIGN KEY (organization_id,project_id,worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (worker_run_id,evaluation_id)
                REFERENCES execution.readiness_evaluations(worker_run_id,id)
        );
        ALTER TABLE execution.worker_result_input_scopes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.worker_result_input_scopes FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_result_input_scopes_api ON execution.worker_result_input_scopes TO ai_res_api_group
            USING (organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
               AND project_id=nullif(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_worker_result_input_scopes_owner ON execution.worker_result_input_scopes TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON execution.worker_result_input_scopes TO ai_res_api_group;
        CREATE TRIGGER trg_worker_result_input_scope_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
            ON execution.worker_result_input_scopes FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION execution.check_worker_result_input_scope() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE sealed jsonb;
                resources jsonb;
                expected_items integer;
                count_locked integer;
                total_locked integer;
        BEGIN
            SELECT cv.builder_manifest,g.scope_snapshot->'resources',cv.item_count INTO sealed,resources,expected_items
            FROM agents.worker_runs w
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,e.id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,a.grant_id)
            JOIN context.context_package_versions cv ON (cv.organization_id,cv.project_id,cv.id)=
                 (w.organization_id,w.project_id,w.context_package_version_id)
            WHERE (w.organization_id,w.project_id,w.id)=(NEW.organization_id,NEW.project_id,NEW.worker_run_id)
              AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
              AND a.id=NEW.assignment_id AND e.id=NEW.evaluation_id
              AND w.context_package_version_id=NEW.context_version_id AND e.context_package_version_id=cv.id
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
              AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
              AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp() AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
            FOR NO KEY UPDATE OF w FOR SHARE OF g;
            IF sealed IS NULL OR jsonb_typeof(resources) IS DISTINCT FROM 'array' THEN
                RAISE EXCEPTION 'Result input scope does not match sealed Worker input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF jsonb_array_length(resources)<>expected_items+1
               OR NOT (resources ? ('v1:CONTEXT_PACKAGE_VERSION:' || NEW.context_version_id::text))
               OR EXISTS (
                   SELECT 1 FROM jsonb_array_elements(sealed->'items') item(value)
                   WHERE NOT (resources ? ('v1:' || (item.value->>'kind') || ':' || (item.value->>'versionId')))
               ) OR EXISTS (
                SELECT 1 FROM jsonb_array_elements(NEW.evidence) ref(value)
                WHERE NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(sealed->'items') item(value)
                    CROSS JOIN LATERAL (SELECT jsonb_build_object(
                        'objectType', CASE item.value->>'kind'
                            WHEN 'REQUIREMENT_VERSION' THEN 'RequirementVersion'
                            WHEN 'SOURCE_VERSION' THEN 'SourceVersion'
                            WHEN 'ARTIFACT_VERSION' THEN 'ArtifactVersion' END,
                        'objectId',item.value->'objectId','versionId',item.value->'versionId'
                    ) AS exact_ref) allowed
                    WHERE ref.value=allowed.exact_ref OR
                          ref.value=allowed.exact_ref || jsonb_build_object('checksum',item.value->'contentDigest')
                )
            ) THEN
                RAISE EXCEPTION 'Result input scope does not match sealed Worker input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- Use the same kind and parent order as the Worker input authority.
            PERFORM 1 FROM context.context_package_items i
            JOIN artifacts.artifact_versions v ON (v.id,v.organization_id,v.project_id)=(i.artifact_version_id,i.organization_id,i.project_id)
            JOIN artifacts.artifacts a ON (a.id,a.organization_id,a.project_id)=(v.artifact_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='ARTIFACT_VERSION' AND a.status='ACTIVE' ORDER BY a.id FOR SHARE OF a;
            GET DIAGNOSTICS total_locked = ROW_COUNT;

            PERFORM 1 FROM context.context_package_items i
            JOIN requirements.requirement_versions v ON (v.id,v.organization_id,v.project_id)=
                (i.requirement_version_id,i.organization_id,i.project_id)
            JOIN requirements.requirements r ON (r.id,r.organization_id,r.project_id)=(v.requirement_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='REQUIREMENT_VERSION' AND r.status='ACTIVE' ORDER BY r.id FOR SHARE OF r;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            total_locked := total_locked + count_locked;

            PERFORM 1 FROM context.context_package_items i
            JOIN sources.source_versions v ON (v.id,v.organization_id,v.project_id)=(i.source_version_id,i.organization_id,i.project_id)
            JOIN sources.sources s ON (s.id,s.organization_id,s.project_id)=(v.source_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='SOURCE_VERSION' AND s.status='ACTIVE' ORDER BY s.id FOR SHARE OF s;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            IF total_locked+count_locked<>expected_items THEN
                RAISE EXCEPTION 'Result input scope has an unavailable Context resource'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION execution.check_worker_result_input_scope() FROM PUBLIC;
        CREATE TRIGGER trg_worker_result_input_scope_exact BEFORE INSERT ON execution.worker_result_input_scopes
            FOR EACH ROW EXECUTE FUNCTION execution.check_worker_result_input_scope();

        CREATE FUNCTION execution.require_worker_result_input_start() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id)=(NEW.organization_id,NEW.project_id,NEW.worker_run_id)
                  AND w.started_with_readiness_evaluation_id=NEW.evaluation_id
                  AND w.context_package_version_id=NEW.context_version_id AND w.started_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Result input scope requires the first WorkerRun start in the same transaction'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION execution.require_worker_result_input_start() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_worker_result_input_scope_start AFTER INSERT ON execution.worker_result_input_scopes
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION execution.require_worker_result_input_start();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve admitted Worker evidence.")
