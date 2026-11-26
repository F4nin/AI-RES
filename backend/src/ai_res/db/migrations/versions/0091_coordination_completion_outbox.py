"""Publish successful coordination from the exact terminal WorkerRun history.

Revision ID: 6a531deb0091
Revises: 2e7a50cd0090
"""

from alembic import op

revision = "6a531deb0091"
down_revision = "2e7a50cd0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_run_events ADD COLUMN coordination_completion_event_id uuid UNIQUE;
        CREATE FUNCTION agents.assign_coordination_completion_event() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            NEW.coordination_completion_event_id := NULL;
            IF NEW.event_type='worker_run.completed'
                AND EXISTS (SELECT 1 FROM agents.worker_coordination_executions WHERE child_worker_run_id=NEW.worker_run_id) THEN
                NEW.coordination_completion_event_id := gen_random_uuid();
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.assign_coordination_completion_event() FROM PUBLIC;
        CREATE TRIGGER trg_worker_run_coordination_completion_id BEFORE INSERT ON agents.worker_run_events
            FOR EACH ROW WHEN (NEW.event_type='worker_run.completed' OR NEW.coordination_completion_event_id IS NOT NULL)
            EXECUTE FUNCTION agents.assign_coordination_completion_event();

        CREATE FUNCTION audit.worker_coordination_completed_outbox() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            emit_event boolean := TG_RELID='agents.worker_run_events'::regclass;
            completion_id uuid;
            scope_org uuid;
            scope_project uuid;
            fact record;
            completed_utc timestamp;
            expected_envelope jsonb;
        BEGIN
            IF emit_event THEN
                completion_id := NEW.coordination_completion_event_id;
            ELSE
                IF NEW.event_type<>'worker.coordination.completed' THEN
                    RAISE EXCEPTION 'Unsupported coordination Outbox event type'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
                completion_id := NEW.event_id;
                scope_org := NEW.organization_id;
                scope_project := NEW.project_id;
            END IF;

            -- The terminal projection, accepted event, submitted result and admitted child are separate facts.
            -- Only read immutable binding and decision rows while the child update holds its Run lock.
            SELECT request.organization_id,request.project_id,request.id AS request_id,request.requested_event_id,request.correlation_id,
                   completed.event_id AS cause,completed.occurred_at,completed.actor_type,completed.actor_id,
                   child.id AS child_id,result.id AS result_id,result.payload->>'resultStatus' AS result_status,
                   2 + (m.decision_event_id IS NOT NULL)::integer + (p.decision_event_id IS NOT NULL)::integer AS sequence
            INTO fact
            FROM agents.worker_run_events completed
            JOIN agents.worker_runs child ON child.id=completed.worker_run_id
            JOIN agents.worker_coordination_executions binding
              ON (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id)=
                 (child.organization_id,child.project_id,child.id,child.started_with_readiness_evaluation_id)
            JOIN agents.worker_coordination_requests request ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id)
            JOIN agents.worker_coordination_manager_decisions m ON m.id=binding.manager_decision_id
            JOIN agents.worker_coordination_policy_decisions p ON p.id=binding.policy_decision_id
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (child.organization_id,child.project_id,child.id,child.output_contract_version)
            WHERE completed.coordination_completion_event_id=completion_id
              AND (emit_event OR (request.organization_id,request.project_id)=(scope_org,scope_project))
              AND (completed.event_type,completed.schema_version,completed.to_status)=('worker_run.completed',1,'COMPLETED')
              AND (completed.source,completed.subject)=('urn:aires:worker-runs','worker-runs/' || child.id::text)
              AND completed.from_status IN ('REVIEW_PENDING','QA_PENDING','CANCEL_REQUESTED')
              AND completed.actor_type IN ('SYSTEM','MANAGER','SERVICE')
              AND (completed.aggregate_version,completed.aggregate_sequence)=(child.row_version,child.last_event_sequence)
              AND child.status='COMPLETED' AND child.finished_at IS NOT NULL AND child.started_at IS NOT NULL
              AND child.result_ref->>'id'=result.id::text AND completed.data->>'resultRef'=result.id::text
              AND result.payload->>'resultStatus' IN ('COMPLETED','PARTIAL','BLOCKED','FAILED','CANCELLED')
              AND (lower(result.payload->>'workerRunId'),lower(result.payload->>'taskId'),result.payload->>'contractVersion')=
                  (child.id::text,child.task_id::text,result.contract_version)
              AND EXISTS (
                  SELECT 1 FROM agents.worker_run_events submitted
                  WHERE submitted.worker_run_id=child.id AND submitted.aggregate_sequence<completed.aggregate_sequence
                    AND (submitted.event_type,submitted.schema_version,submitted.data->>'resultRef',
                         submitted.data->>'outputContractVersion',submitted.data->>'contentChecksum')=
                        ('worker_run.result_submitted',1,result.id::text,result.contract_version,encode(result.payload_hash,'hex'))
              );
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Coordination Outbox has no matching completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF fact.result_status<>'COMPLETED' THEN
                IF emit_event THEN
                    RETURN NULL; -- Other accepted outcomes need separate coordination semantics.
                END IF;
                RAISE EXCEPTION 'Coordination Outbox requires a successful completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            IF emit_event THEN
                INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),fact.organization_id,fact.project_id,clock_timestamp(),fact.actor_type,fact.actor_id,
                    'WORKER_COORDINATION_COMPLETED','WORKER_COORDINATION_REQUEST',fact.request_id,'SUCCEEDED',fact.correlation_id,
                    jsonb_build_object('resultingWorkerRunId',fact.child_id,'workerResultId',fact.result_id));
            END IF;
            IF fact.requested_event_id IS NULL THEN
                IF emit_event THEN
                    RETURN NULL; -- Preserve old requests without assigning a new stream.
                END IF;
                RAISE EXCEPTION 'Completed coordination request has no event stream'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            completed_utc := fact.occurred_at AT TIME ZONE 'UTC';
            IF (completed_utc>=timestamp '0001-01-01' AND completed_utc<timestamp '10000-01-01') IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination completion time is outside the event range'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',completion_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.completed.v1',
                'subject','worker-coordination-requests/' || fact.requested_event_id::text,
                'time',to_char(completed_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.completed.v1',
                'correlationid',fact.correlation_id,'causationid',fact.cause,
                'data',jsonb_build_object('projectId',fact.project_id,'coordinationRequestId',fact.request_id,
                    'resultingWorkerRunId',fact.child_id,'resultStatus','COMPLETED','aggregateVersion',fact.sequence)
            );
            IF emit_event THEN
                INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),fact.organization_id,fact.project_id,completion_id,'aires.project.events','WORKER_COORDINATION_REQUEST',
                    fact.requested_event_id,fact.sequence,'worker.coordination.completed',1,expected_envelope);
            ELSIF (NEW.organization_id,NEW.project_id,NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.schema_version,NEW.envelope)
                IS DISTINCT FROM (fact.organization_id,fact.project_id,'aires.project.events',fact.requested_event_id,fact.sequence,1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION audit.worker_coordination_completed_outbox() FROM PUBLIC;
        CREATE TRIGGER trg_worker_run_coordination_completed_outbox AFTER INSERT ON agents.worker_run_events
            FOR EACH ROW WHEN (NEW.coordination_completion_event_id IS NOT NULL)
            EXECUTE FUNCTION audit.worker_coordination_completed_outbox();

        DROP TRIGGER trg_outbox_coordination_decision ON audit.outbox_events;
        CREATE CONSTRAINT TRIGGER trg_outbox_coordination_decision AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type='WORKER_COORDINATION_REQUEST'
                AND NEW.event_type='worker.coordination.decision_recorded')
            EXECUTE FUNCTION audit.worker_coordination_decision_outbox();
        -- The two existing guards and this complement cover every coordination Outbox row.
        CREATE CONSTRAINT TRIGGER trg_outbox_coordination_completed AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type='WORKER_COORDINATION_REQUEST'
                AND NEW.event_type NOT IN ('worker.coordination.requested','worker.coordination.decision_recorded'))
            EXECUTE FUNCTION audit.worker_coordination_completed_outbox();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker coordination completion evidence.")
