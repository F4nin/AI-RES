"""Bind each new rework attempt to the prior accepted rework decision.

Revision ID: 329fe6ba0093
Revises: 91f29b6e0092
"""

from alembic import op

revision = "329fe6ba0093"
down_revision = "91f29b6e0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_runs
            ADD COLUMN rework_source_event_id uuid,
            ADD CONSTRAINT ck_worker_run_rework_source_event CHECK (rework_source_event_id IS NULL
                OR (derivation_reason='REWORK' AND derived_from_worker_run_id IS NOT NULL) IS TRUE);
        CREATE TRIGGER trg_worker_run_rework_source_immutable BEFORE UPDATE OF rework_source_event_id ON agents.worker_runs
            FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('rework_source_event_id');

        CREATE FUNCTION agents.bind_worker_rework_source() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            NEW.rework_source_event_id := NULL;
            IF NEW.derivation_reason IS DISTINCT FROM 'REWORK' THEN
                RETURN NEW;
            END IF;
            IF NEW.status<>'CREATED' OR NEW.started_at IS NOT NULL OR NEW.result_ref IS NOT NULL
                OR NEW.latest_readiness_evaluation_id IS NOT NULL OR NEW.started_with_readiness_evaluation_id IS NOT NULL
                OR NEW.workflow_id IS NOT NULL OR NEW.workflow_run_id IS NOT NULL OR NEW.execution_envelope_ref IS NOT NULL THEN
                RAISE EXCEPTION 'rework requires a fresh WorkerRun and its own readiness'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- A terminal source Operation requires a new root. Serialize this check with its transition.
            PERFORM 1 FROM operations.operations operation
            WHERE (operation.organization_id,operation.project_id)=(NEW.organization_id,NEW.project_id)
              AND operation.id IN (NEW.operation_id, (SELECT source.operation_id FROM agents.worker_runs source
                  WHERE (source.organization_id,source.project_id,source.id)=
                        (NEW.organization_id,NEW.project_id,NEW.derived_from_worker_run_id)))
            ORDER BY operation.id FOR SHARE;
            SELECT decision.event_id INTO NEW.rework_source_event_id
            FROM agents.worker_runs source_run
            JOIN operations.operations source_operation ON (source_operation.organization_id,source_operation.project_id,source_operation.id)=
                (source_run.organization_id,source_run.project_id,source_run.operation_id)
            JOIN operations.operations target_operation ON (target_operation.organization_id,target_operation.project_id,target_operation.id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id)
            JOIN agents.worker_run_events decision ON (decision.worker_run_id,decision.aggregate_sequence,decision.aggregate_version)=
                (source_run.id,source_run.last_event_sequence,source_run.row_version)
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (source_run.organization_id,source_run.project_id,source_run.id,source_run.output_contract_version)
            JOIN work.tasks target_task ON (target_task.organization_id,target_task.project_id,target_task.operation_id,target_task.id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.task_id)
            WHERE (source_run.organization_id,source_run.project_id,source_run.id)=
                  (NEW.organization_id,NEW.project_id,NEW.derived_from_worker_run_id)
              AND source_run.status='REWORK_REQUIRED' AND source_run.id<>NEW.id
              AND source_run.finished_at IS NOT NULL AND source_run.started_at IS NOT NULL
              AND source_run.started_with_readiness_evaluation_id IS NOT NULL
              AND source_run.result_ref->>'id'=result.id::text
              AND ((target_task.id,target_task.operation_id)=(source_run.task_id,source_run.operation_id)
                OR target_task.derived_from_task_id=source_run.task_id)
              AND (source_operation.status NOT IN ('SUCCEEDED','PARTIALLY_SUCCEEDED','FAILED','CANCELLED')
                OR (target_operation.id<>source_operation.id AND target_operation.parent_operation_id IS NULL))
              AND (decision.event_type,decision.schema_version,decision.to_status)=('worker_run.rework_required',1,'REWORK_REQUIRED')
              AND (decision.source,decision.subject)=('urn:aires:worker-runs','worker-runs/' || source_run.id::text)
              AND decision.from_status IN ('REVIEW_PENDING','QA_PENDING')
              AND decision.actor_type IN ('SYSTEM','USER','MANAGER','SERVICE')
              AND decision.data->'derivedRunRequired'='true'::jsonb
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
              );
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework requires the exact source decision, result and task lineage'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.bind_worker_rework_source() FROM PUBLIC;
        CREATE TRIGGER trg_worker_run_bind_rework_source BEFORE INSERT ON agents.worker_runs
            FOR EACH ROW WHEN (NEW.derivation_reason='REWORK' OR NEW.rework_source_event_id IS NOT NULL)
            EXECUTE FUNCTION agents.bind_worker_rework_source();

        CREATE FUNCTION agents.audit_worker_rework_lineage() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            derivation agents.worker_run_events%ROWTYPE;
            occurred text;
            expected_actor jsonb;
            expected_envelope jsonb;
        BEGIN
            SELECT event.* INTO derivation FROM agents.worker_run_events event
            WHERE event.worker_run_id=NEW.id AND event.aggregate_sequence=2
              AND (event.event_type,event.schema_version,event.causation_id)=('worker_run.derived',1,NEW.rework_source_event_id)
              AND (event.source,event.subject)=('urn:aires:worker-runs','worker-runs/' || NEW.id::text)
              AND event.actor_type IN ('SYSTEM','USER','MANAGER','SERVICE')
              AND event.from_status IS NULL AND event.to_status IS NULL AND event.reason_code IS NULL
              AND event.data=jsonb_build_object('sourceWorkerRunId',NEW.derived_from_worker_run_id,
                  'derivedWorkerRunId',NEW.id,'derivationReason','REWORK')
              AND EXISTS (SELECT 1 FROM agents.worker_run_events created WHERE created.worker_run_id=NEW.id
                  AND (created.aggregate_sequence,created.event_type,created.schema_version)=(1,'worker_run.created',1));
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework requires its exact created and derived history'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            occurred := to_char(derivation.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            expected_actor := jsonb_strip_nulls(jsonb_build_object('type',derivation.actor_type,'id',derivation.actor_id));
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',derivation.event_id,'source',derivation.source,'type','com.aires.worker_run.derived.v1',
                'subject',derivation.subject,'time',occurred,'datacontenttype','application/json',
                'dataschema','urn:aires:schemas:com.aires.worker_run.derived.v1','data',jsonb_build_object(
                    'eventId',derivation.event_id,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',NEW.id,
                    'aggregateSequence',2,'aggregateVersion',derivation.aggregate_version,'organizationId',NEW.organization_id,
                    'projectId',NEW.project_id,'occurredAt',occurred,'actor',expected_actor,'correlationId',derivation.correlation_id,
                    'operationId',NEW.operation_id,'causationId',NEW.rework_source_event_id,'details',derivation.data));
            IF NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.event_id,queued.aggregate_sequence,queued.event_type,queued.schema_version)=
                    (derivation.event_id,2,'worker_run.derived',1)
                  AND queued.envelope=expected_envelope
            ) OR NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                JOIN agents.worker_run_events created ON created.event_id=queued.event_id AND created.worker_run_id=NEW.id
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.aggregate_sequence,queued.event_type,queued.schema_version)=(1,'worker_run.created',1)
                  AND created.aggregate_sequence=1 AND created.correlation_id=derivation.correlation_id
                  AND created.data @> jsonb_build_object('taskId',NEW.task_id,'workerDefinitionVersionId',NEW.worker_definition_version_id,
                      'derivedFromWorkerRunId',NEW.derived_from_worker_run_id,'derivationReason','REWORK','attemptNumber',NEW.attempt_number)
                  AND queued.envelope#>'{data,details}'=created.data
                  AND queued.envelope#>>'{data,correlationId}'=created.correlation_id::text
                  AND queued.envelope#>>'{data,aggregateVersion}'=created.aggregate_version::text
                  AND (queued.envelope#>>'{data,causationId}') IS NOT DISTINCT FROM created.causation_id::text
                  AND queued.envelope#>'{data,actor}'=jsonb_strip_nulls(jsonb_build_object('type',created.actor_type,'id',created.actor_id))
            ) THEN
                RAISE EXCEPTION 'rework requires exact project Outbox events'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,clock_timestamp(),derivation.actor_type,derivation.actor_id,
                'WORKER_RUN_REWORK_CREATED','WORKER_RUN',NEW.id,'SUCCEEDED',derivation.correlation_id,
                jsonb_build_object('sourceWorkerRunId',NEW.derived_from_worker_run_id,'sourceEventId',NEW.rework_source_event_id));
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION agents.audit_worker_rework_lineage() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_worker_run_require_rework_history AFTER INSERT ON agents.worker_runs
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.rework_source_event_id IS NOT NULL)
            EXECUTE FUNCTION agents.audit_worker_rework_lineage();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve WorkerRun rework lineage and audit history.")
