"""Record Manager and Policy decisions in the existing coordination event stream.

Revision ID: 2e7a50cd0090
Revises: d39b9c8f0089
"""

from alembic import op

revision = "2e7a50cd0090"
down_revision = "d39b9c8f0089"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION agents.assign_worker_coordination_decision_event() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            SELECT CASE WHEN r.requested_event_id IS NOT NULL THEN gen_random_uuid() END
            INTO NEW.decision_event_id
            FROM agents.worker_coordination_requests r
            WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.request_id);
            IF NEW.decision_event_id IS NOT NULL THEN
                NEW.decided_at := clock_timestamp();
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.assign_worker_coordination_decision_event() FROM PUBLIC;

        CREATE FUNCTION audit.worker_coordination_decision_outbox() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            emit_event boolean := TG_RELID<>'audit.outbox_events'::regclass;
            fact_event_id uuid;
            org_id uuid := NEW.organization_id;
            prj_id uuid := NEW.project_id;
            fact record;
            decided_utc timestamp;
            expected_envelope jsonb;
            correlation uuid;
            actor_type text;
            actor_id uuid;
            audit_action text;
            decision_outcome text;
        BEGIN
            IF emit_event THEN
                SELECT r.correlation_id INTO STRICT correlation FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=(org_id,prj_id,NEW.source_worker_run_id,NEW.request_id);
                IF TG_RELID='agents.worker_coordination_manager_decisions'::regclass THEN
                    actor_type := 'MANAGER';
                    actor_id := NEW.manager_id;
                    audit_action := 'WORKER_COORDINATION_MANAGER_DECIDED';
                    decision_outcome := NEW.outcome;
                ELSE
                    actor_type := 'SERVICE';
                    audit_action := 'WORKER_COORDINATION_POLICY_DECIDED';
                    decision_outcome := NEW.effect;
                END IF;
                INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),org_id,prj_id,clock_timestamp(),actor_type,actor_id,audit_action,
                    'WORKER_COORDINATION_REQUEST',NEW.request_id,'SUCCEEDED',correlation,
                    jsonb_build_object('sourceWorkerRunId',NEW.source_worker_run_id,'decision',decision_outcome));
                fact_event_id := NEW.decision_event_id;
                IF fact_event_id IS NULL THEN
                    RETURN NULL; -- Requests from before 0088 have no event stream.
                END IF;
            ELSE
                IF NEW.event_type <> 'worker.coordination.decision_recorded' THEN
                    RAISE EXCEPTION 'Unsupported coordination Outbox event type'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
                fact_event_id := NEW.event_id;
            END IF;

            -- Sequence is determined by immutable records. Outbox retention has no bearing on it.
            SELECT decisions.*,r.requested_event_id,r.correlation_id INTO STRICT fact
            FROM (
                SELECT m.source_worker_run_id,m.request_id,m.outcome AS manager_outcome,'PENDING' AS policy_outcome,
                       m.decided_at,m.decision_traceparent,2 AS sequence
                FROM agents.worker_coordination_manager_decisions m
                WHERE (m.organization_id,m.project_id,m.decision_event_id)=(org_id,prj_id,fact_event_id)
                UNION ALL
                SELECT p.source_worker_run_id,p.request_id,m.outcome,p.effect,p.decided_at,p.decision_traceparent,
                       CASE WHEN m.decision_event_id IS NULL THEN 2 ELSE 3 END
                FROM agents.worker_coordination_policy_decisions p
                JOIN agents.worker_coordination_manager_decisions m
                  ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id,m.id,m.outcome)=
                     (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id,p.manager_decision_id,p.manager_outcome)
                WHERE (p.organization_id,p.project_id,p.decision_event_id)=(org_id,prj_id,fact_event_id)
            ) decisions
            JOIN agents.worker_coordination_requests r ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                (org_id,prj_id,decisions.source_worker_run_id,decisions.request_id)
            WHERE r.requested_event_id IS NOT NULL;

            decided_utc := fact.decided_at AT TIME ZONE 'UTC';
            IF (decided_utc>=timestamp '0001-01-01' AND decided_utc<timestamp '10000-01-01') IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination decision time is outside the event range'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',fact_event_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.decision_recorded.v1',
                'subject','worker-coordination-requests/' || fact.requested_event_id::text,
                'time',to_char(decided_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.decision_recorded.v1',
                'correlationid',fact.correlation_id,'data',jsonb_build_object(
                    'projectId',prj_id,'coordinationRequestId',fact.request_id,'managerDecision',fact.manager_outcome,
                    'policyDecision',fact.policy_outcome,'aggregateVersion',fact.sequence
                )
            );
            IF fact.decision_traceparent IS NOT NULL THEN
                expected_envelope := expected_envelope || jsonb_build_object('traceparent',fact.decision_traceparent);
            END IF;

            IF emit_event THEN
                INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),org_id,prj_id,fact_event_id,'aires.project.events','WORKER_COORDINATION_REQUEST',
                    fact.requested_event_id,fact.sequence,'worker.coordination.decision_recorded',1,expected_envelope);
            ELSIF (NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.schema_version,NEW.envelope) IS DISTINCT FROM
                ('aires.project.events',fact.requested_event_id,fact.sequence,1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its decision'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        EXCEPTION WHEN no_data_found OR too_many_rows THEN
            RAISE EXCEPTION 'Coordination Outbox has no unique matching decision in its tenant'
                USING ERRCODE='integrity_constraint_violation';
        END $body$;
        REVOKE ALL ON FUNCTION audit.worker_coordination_decision_outbox() FROM PUBLIC;

        -- 0089 explicitly flushes this named check after publishing a request under the owner role.
        DROP TRIGGER trg_outbox_coordination_requested ON audit.outbox_events;
        CREATE CONSTRAINT TRIGGER trg_outbox_coordination_requested AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type='WORKER_COORDINATION_REQUEST'
                AND NEW.event_type='worker.coordination.requested')
            EXECUTE FUNCTION audit.worker_coordination_requested_outbox();
        -- Cover every remaining coordination type; the generic event guard excludes this aggregate.
        CREATE CONSTRAINT TRIGGER trg_outbox_coordination_decision AFTER INSERT ON audit.outbox_events
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.aggregate_type='WORKER_COORDINATION_REQUEST'
                AND NEW.event_type<>'worker.coordination.requested')
            EXECUTE FUNCTION audit.worker_coordination_decision_outbox();
    """)
    for table in ("worker_coordination_manager_decisions", "worker_coordination_policy_decisions"):
        op.execute(f"""
            ALTER TABLE agents.{table} ADD COLUMN decision_event_id uuid UNIQUE;
            ALTER TABLE agents.{table} ADD COLUMN decision_traceparent text
                CHECK (decision_traceparent ~ '^00-[0-9a-f]{{32}}-[0-9a-f]{{16}}-[0-9a-f]{{2}}$'
                    AND split_part(decision_traceparent,'-',2)<>repeat('0',32)
                    AND split_part(decision_traceparent,'-',3)<>repeat('0',16));
            CREATE TRIGGER trg_coordination_decision_assign_event BEFORE INSERT ON agents.{table}
                FOR EACH ROW EXECUTE FUNCTION agents.assign_worker_coordination_decision_event();
            CREATE TRIGGER trg_coordination_decision_outbox AFTER INSERT ON agents.{table}
                FOR EACH ROW EXECUTE FUNCTION audit.worker_coordination_decision_outbox();
        """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker coordination decisions and Outbox evidence.")
