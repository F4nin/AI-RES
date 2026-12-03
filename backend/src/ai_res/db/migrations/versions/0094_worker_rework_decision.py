"""Commit an evidenced Manager rework decision with history, Outbox and audit.

Revision ID: 45bd2eca0094
Revises: 329fe6ba0093
"""

from alembic import op

revision = "45bd2eca0094"
down_revision = "329fe6ba0093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION agents.worker_rework_review_ref(
            org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamptz, details jsonb
        ) RETURNS uuid
        LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT review.id FROM governance.worker_result_reviews review
            JOIN governance.worker_review_findings finding ON
                (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                (review.organization_id,review.project_id,review.id,review.reviewer_worker_run_id)
            WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                (org_ref,project_ref,run_ref,result_ref)
              AND review.id::text=lower(details->>'reviewId')
              AND finding.recorded_at<=decided_at
              AND details->'derivedRunRequired'='true'::jsonb
              AND CASE WHEN jsonb_typeof(details->'reworkReasonCodes')='array' THEN
                  jsonb_array_length(details->'reworkReasonCodes')>0 AND NOT EXISTS (
                      SELECT 1 FROM jsonb_array_elements(details->'reworkReasonCodes') AS gap(code)
                      WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$'
                  ) ELSE false END;
        $body$;
        REVOKE ALL ON FUNCTION agents.worker_rework_review_ref(uuid,uuid,uuid,uuid,timestamptz,jsonb) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION agents.worker_rework_review_ref(uuid,uuid,uuid,uuid,timestamptz,jsonb) TO ai_res_api_group;
    """)
    # Keep the 0093 transition history and Task/Operation checks, sharing only their evidence predicate.
    op.execute("""
        DO $migration$
        DECLARE
            original text := pg_get_functiondef('agents.bind_worker_rework_source()'::regprocedure);
            previous text := $previous$decision.data->'derivedRunRequired'='true'::jsonb
              AND CASE WHEN jsonb_typeof(decision.data->'reworkReasonCodes')='array' THEN
                  jsonb_array_length(decision.data->'reworkReasonCodes')>0 AND NOT EXISTS (
                      SELECT 1 FROM jsonb_array_elements(decision.data->'reworkReasonCodes') AS gap(code)
                      WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$'
                  ) ELSE false END
              AND EXISTS (
                  SELECT 1 FROM governance.worker_result_reviews review
                  JOIN governance.worker_review_findings finding ON
                    (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                    (review.organization_id,review.project_id,review.id,review.reviewer_worker_run_id)
                  WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                        (source_run.organization_id,source_run.project_id,source_run.id,result.id)
                    AND review.id::text=lower(decision.data->>'reviewId')
                    AND finding.recorded_at<=decision.occurred_at
              )$previous$;
            replacement text := $replacement$agents.worker_rework_review_ref(
                  source_run.organization_id,source_run.project_id,source_run.id,result.id,decision.occurred_at,decision.data
              ) IS NOT NULL$replacement$;
        BEGIN
            IF length(original)-length(replace(original,previous,''))<>length(previous) THEN
                RAISE EXCEPTION 'Unexpected WorkerRun rework evidence predicate';
            END IF;
            EXECUTE replace(original,previous,replacement);
        END $migration$;
    """)
    op.execute("""
        CREATE FUNCTION agents.require_rework_decision_projection() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            source record;
        BEGIN
            SELECT run.organization_id,run.project_id,result.id AS result_id INTO source
            FROM agents.worker_runs run
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (run.organization_id,run.project_id,run.id,run.output_contract_version)
            WHERE run.id=NEW.worker_run_id AND run.status='REWORK_REQUIRED'
              AND (run.last_event_sequence,run.row_version)=(NEW.aggregate_sequence,NEW.aggregate_version)
              AND run.result_ref->>'id'=result.id::text;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework decision requires its terminal projection'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NEW.occurred_at>clock_timestamp() OR agents.worker_rework_review_ref(
                source.organization_id,source.project_id,NEW.worker_run_id,source.result_id,NEW.occurred_at,NEW.data
            ) IS NULL THEN
                RAISE EXCEPTION 'rework decision requires already recorded Review findings and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION agents.require_rework_decision_projection() FROM PUBLIC;
        CREATE TRIGGER trg_worker_run_event_rework_projection AFTER INSERT ON agents.worker_run_events
            FOR EACH ROW WHEN (NEW.event_type='worker_run.rework_required')
            EXECUTE FUNCTION agents.require_rework_decision_projection();

        CREATE FUNCTION agents.audit_worker_rework_decision() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            decision agents.worker_run_events%ROWTYPE;
            source_result_id uuid;
            review_id uuid;
            occurred text;
            expected_envelope jsonb;
        BEGIN
            IF TG_OP='INSERT' THEN
                RAISE EXCEPTION 'rework decision requires an existing run in review'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF OLD.status NOT IN ('REVIEW_PENDING','QA_PENDING')
                OR NEW.result_ref IS DISTINCT FROM OLD.result_ref
                OR OLD.started_at IS NULL OR NEW.started_at IS DISTINCT FROM OLD.started_at OR NEW.finished_at<OLD.started_at
                OR NEW.started_with_readiness_evaluation_id IS NULL
                OR (NEW.last_event_sequence,NEW.row_version)<>(OLD.last_event_sequence+1,OLD.row_version+1) THEN
                RAISE EXCEPTION 'rework decision requires an exact transition from review and the original result'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            SELECT event.* INTO decision FROM agents.worker_run_events event
            WHERE event.worker_run_id=NEW.id
              AND (event.aggregate_sequence,event.aggregate_version)=(NEW.last_event_sequence,NEW.row_version)
              AND (event.event_type,event.schema_version,event.from_status,event.to_status)=
                  ('worker_run.rework_required',1,OLD.status,'REWORK_REQUIRED')
              AND (event.source,event.subject)=('urn:aires:worker-runs','worker-runs/' || NEW.id::text)
              AND event.actor_type='MANAGER' AND event.actor_id IS NOT NULL
              AND event.occurred_at=NEW.finished_at AND event.occurred_at<=clock_timestamp()
              AND (event.occurred_at AT TIME ZONE 'UTC')>=timestamp '0001-01-01'
              AND (event.occurred_at AT TIME ZONE 'UTC')<timestamp '10000-01-01'
              AND event.data-ARRAY['reviewId','reworkReasonCodes','derivedRunRequired']='{}'::jsonb;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework decision requires canonical Manager history'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT result.id INTO source_result_id FROM agents.worker_results result
            WHERE (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                  (NEW.organization_id,NEW.project_id,NEW.id,NEW.output_contract_version)
              AND NEW.result_ref->>'id'=result.id::text;
            review_id := agents.worker_rework_review_ref(
                NEW.organization_id,NEW.project_id,NEW.id,source_result_id,decision.occurred_at,decision.data
            );
            IF review_id IS NULL THEN
                RAISE EXCEPTION 'rework decision requires exact recorded Review findings and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            occurred := to_char(decision.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',decision.event_id,'source',decision.source,'type','com.aires.worker_run.rework_required.v1',
                'subject',decision.subject,'time',occurred,'datacontenttype','application/json',
                'dataschema','urn:aires:schemas:com.aires.worker_run.rework_required.v1','data',jsonb_build_object(
                    'eventId',decision.event_id,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',NEW.id,
                    'aggregateSequence',decision.aggregate_sequence,'aggregateVersion',decision.aggregate_version,'organizationId',NEW.organization_id,
                    'projectId',NEW.project_id,'operationId',NEW.operation_id,'occurredAt',occurred,
                    'actor',jsonb_build_object('type',decision.actor_type,'id',decision.actor_id),'correlationId',decision.correlation_id,
                    'transition',jsonb_build_object('from',decision.from_status,'to',decision.to_status),'details',decision.data
                ) || jsonb_strip_nulls(jsonb_build_object('reasonCode',decision.reason_code,'causationId',decision.causation_id))
            );
            IF NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.event_id,queued.aggregate_sequence,queued.event_type,queued.schema_version)=
                    (decision.event_id,decision.aggregate_sequence,decision.event_type,1)
                  AND queued.envelope=expected_envelope
            ) THEN
                RAISE EXCEPTION 'rework decision requires its exact project Outbox event'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,clock_timestamp(),decision.actor_type,decision.actor_id,
                'WORKER_RUN_REWORK_REQUIRED','WORKER_RUN',NEW.id,'SUCCEEDED',decision.correlation_id,
                jsonb_build_object('workerResultId',source_result_id,'reviewId',review_id,'decisionEventId',decision.event_id));
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION agents.audit_worker_rework_decision() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_worker_run_verify_rework_decision AFTER INSERT OR UPDATE OF status ON agents.worker_runs
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.status='REWORK_REQUIRED')
            EXECUTE FUNCTION agents.audit_worker_rework_decision();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain recorded rework decision history.")
