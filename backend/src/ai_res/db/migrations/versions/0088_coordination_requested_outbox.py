"""Publish metadata for each newly persisted Worker coordination proposal.

Revision ID: 4bf03c1d0088
Revises: c9216f4b0087
"""

from alembic import op

revision = "4bf03c1d0088"
down_revision = "c9216f4b0087"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- Preserve legacy rows without inventing a requested event for them.
        ALTER TABLE agents.worker_coordination_requests ADD COLUMN requested_event_id uuid;
        ALTER TABLE agents.worker_coordination_requests ADD COLUMN requested_traceparent text
            CHECK (requested_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'
                AND split_part(requested_traceparent,'-',2)<>repeat('0',32)
                AND split_part(requested_traceparent,'-',3)<>repeat('0',16));
        ALTER TABLE agents.worker_coordination_requests ADD CONSTRAINT uq_worker_coordination_requested_event
            UNIQUE (requested_event_id);
        INSERT INTO audit.aggregate_types(code) VALUES ('WORKER_COORDINATION_REQUEST');

        CREATE FUNCTION agents.assign_worker_coordination_requested_event() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            -- The proposal's client ID is Run-scoped; the persisted event identity is server-assigned.
            NEW.requested_event_id := gen_random_uuid();
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.assign_worker_coordination_requested_event() FROM PUBLIC;
        CREATE TRIGGER trg_worker_coordination_requests_assign_event BEFORE INSERT ON agents.worker_coordination_requests
            FOR EACH ROW EXECUTE FUNCTION agents.assign_worker_coordination_requested_event();

        CREATE FUNCTION audit.worker_coordination_requested_outbox() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            request agents.worker_coordination_requests%ROWTYPE;
            emit_event boolean := TG_RELID='agents.worker_coordination_requests'::regclass;
            capability text;
            received_utc timestamp;
            expected_envelope jsonb;
        BEGIN
            IF emit_event THEN
                request := NEW;
            ELSE
                -- The immutable proposal row is the history of this particular event.
                SELECT r.* INTO request FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.requested_event_id)=(NEW.organization_id,NEW.project_id,NEW.event_id);
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Coordination Outbox has no matching request in its tenant'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
            END IF;

            capability := request.request_payload->>'targetCapability';
            received_utc := request.received_at AT TIME ZONE 'UTC';
            IF (request.requested_event_id IS NOT NULL AND request.status='REQUESTED'
                AND received_utc>=timestamp '0001-01-01' AND received_utc<timestamp '10000-01-01'
                AND capability IN ('ELICITATION','RESEARCH','BUSINESS_ANALYSIS','REQUIREMENTS','SYSTEM_ANALYSIS','API_INTEGRATION',
                                   'MODELING_DIAGRAM_VALIDATION','QUALITY_ASSURANCE','TRACEABILITY_CHANGE')
                AND (lower(request.request_payload->>'projectId'),lower(request.request_payload->>'epicId'),
                     lower(request.request_payload->>'taskId'),lower(request.request_payload->>'coordinationRequestId'),
                     lower(request.request_payload->>'sourceWorkerRunId'),request.request_payload->>'requestType')=
                    (request.project_id::text,request.epic_id::text,request.task_id::text,request.id::text,
                     request.source_worker_run_id::text,request.request_type)) IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination event metadata does not match its request'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs source_run
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                    (source_run.organization_id,source_run.project_id,source_run.operation_id,source_run.task_id)
                WHERE (source_run.organization_id,source_run.project_id,source_run.id,source_run.task_id,task.epic_id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id,request.task_id,request.epic_id)
            ) THEN
                RAISE EXCEPTION 'Coordination event source Run, Task and Epic are outside its exact scope'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',request.requested_event_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.requested.v1','subject','worker-coordination-requests/' || request.requested_event_id::text,
                'time',to_char(received_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.requested.v1',
                'correlationid',request.correlation_id,'data',jsonb_build_object(
                    'projectId',request.project_id,'epicId',request.epic_id,'taskId',request.task_id,'coordinationRequestId',request.id,
                    'sourceWorkerRunId',request.source_worker_run_id,'requestType',request.request_type,'targetCapability',capability,'aggregateVersion',1
                )
            );
            IF request.requested_traceparent IS NOT NULL THEN
                expected_envelope := expected_envelope || jsonb_build_object('traceparent',request.requested_traceparent);
            END IF;

            IF emit_event THEN
                INSERT INTO audit.outbox_events (id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),request.organization_id,request.project_id,request.requested_event_id,'aires.project.events',
                    'WORKER_COORDINATION_REQUEST',request.requested_event_id,1,'worker.coordination.requested',1,expected_envelope);
                INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),request.organization_id,request.project_id,clock_timestamp(),'WORKER_RUN',request.source_worker_run_id,
                    'WORKER_COORDINATION_REQUESTED','WORKER_COORDINATION_REQUEST',request.id,'SUCCEEDED',request.correlation_id,
                    jsonb_build_object('sourceWorkerRunId',request.source_worker_run_id,'decision',NULL));
            ELSIF (NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.event_type,NEW.schema_version,NEW.envelope) IS DISTINCT FROM
                ('aires.project.events',request.requested_event_id,1,'worker.coordination.requested',1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its request'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION audit.worker_coordination_requested_outbox() FROM PUBLIC;

        -- Keep the original trigger name for commands that explicitly flush its deferred check.
        DROP TRIGGER trg_outbox_events_matches_event ON audit.outbox_events;
        CREATE CONSTRAINT TRIGGER trg_outbox_events_matches_event AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type<>'WORKER_COORDINATION_REQUEST')
            EXECUTE FUNCTION audit.assert_outbox_matches_event();
        CREATE CONSTRAINT TRIGGER trg_outbox_coordination_requested AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type='WORKER_COORDINATION_REQUEST')
            EXECUTE FUNCTION audit.worker_coordination_requested_outbox();
        CREATE TRIGGER trg_worker_coordination_requests_outbox AFTER INSERT ON agents.worker_coordination_requests
            FOR EACH ROW EXECUTE FUNCTION audit.worker_coordination_requested_outbox();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker coordination events and Outbox evidence.")
