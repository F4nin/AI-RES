"""Append the WorkerRun result-submitted fact with its projection and Outbox.

Revision ID: f92a6e470085
Revises: b81a5c790084
"""

from alembic import op

revision = "f92a6e470085"
down_revision = "b81a5c790084"
branch_labels = None
depends_on = None

_APPEND = "platform.append_worker_result_submitted(uuid,uuid,uuid,uuid,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.append_worker_result_submitted(
            worker_run_ref uuid, worker_result_ref uuid, event_ref uuid, outbox_ref uuid, correlation_ref uuid
        ) RETURNS void LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $body$
        DECLARE
            submitted record;
            occurred timestamptz;
            occurred_json text;
            event_details jsonb;
            event_subject text;
        BEGIN
            IF current_user<>'ai_res_owner' OR current_setting('app.migration_mode',true) IS DISTINCT FROM 'on' THEN
                RAISE EXCEPTION 'WorkerResult event requires the owning Backend command' USING ERRCODE='insufficient_privilege';
            END IF;
            IF NOT ((event_ref<>outbox_ref
                AND (get_byte(uuid_send(event_ref),6) >> 4)=7 AND (get_byte(uuid_send(event_ref),8) & 192)=128
                AND (get_byte(uuid_send(outbox_ref),6) >> 4)=7 AND (get_byte(uuid_send(outbox_ref),8) & 192)=128) IS TRUE) THEN
                RAISE EXCEPTION 'WorkerResult event and Outbox require distinct UUIDv7 references'
                    USING ERRCODE='invalid_parameter_value';
            END IF;

            UPDATE agents.worker_runs w
            SET status='RESULT_SUBMITTED',result_ref=jsonb_build_object('id',worker_result_ref),
                last_event_sequence=w.last_event_sequence+1,row_version=w.row_version+1
            FROM execution.worker_result_submission_receipts receipt
            JOIN agents.worker_results result ON (result.worker_run_id,result.id,result.organization_id,result.project_id)=
                (receipt.worker_run_id,receipt.result_id,receipt.organization_id,receipt.project_id)
            CROSS JOIN operations.operations operation
            WHERE (w.id,w.organization_id,w.project_id,w.started_with_readiness_evaluation_id)=
                (receipt.worker_run_id,receipt.organization_id,receipt.project_id,receipt.evaluation_id)
              AND (operation.id,operation.organization_id,operation.project_id)=
                  (w.operation_id,w.organization_id,w.project_id)
              AND (w.id,result.id,operation.correlation_id)=(worker_run_ref,worker_result_ref,correlation_ref)
              AND operation.status='RUNNING' AND operation.operation_type='PLAN_EXECUTION'
              AND w.status='RUNNING' AND w.result_ref IS NULL AND w.started_at IS NOT NULL
              AND w.latest_readiness_evaluation_id=receipt.evaluation_id
              AND w.output_contract_version=result.contract_version
            RETURNING w.organization_id,w.project_id,w.operation_id,w.last_event_sequence,w.row_version,
                      result.contract_version,result.payload_hash
                INTO submitted;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'WorkerResult cannot be submitted for this Run'
                    USING ERRCODE='integrity_constraint_violation', CONSTRAINT='worker_result_submission_transition';
            END IF;

            occurred := clock_timestamp();
            occurred_json := to_char(occurred AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            event_subject := 'worker-runs/' || worker_run_ref::text;
            event_details := jsonb_build_object(
                'resultRef',worker_result_ref,'outputContractVersion',submitted.contract_version,
                'contentChecksum',encode(submitted.payload_hash,'hex')
            );
            -- The domain fact has no transition envelope; the projection CAS above owns the status change.
            INSERT INTO agents.worker_run_events (
                event_id,worker_run_id,aggregate_sequence,aggregate_version,event_type,schema_version,
                source,subject,occurred_at,correlation_id,actor_type,actor_id,data
            ) VALUES (
                event_ref,worker_run_ref,submitted.last_event_sequence,submitted.row_version,'worker_run.result_submitted',1,
                'urn:aires:worker-runs',event_subject,occurred,correlation_ref,'WORKER',worker_run_ref,event_details
            );
            INSERT INTO audit.outbox_events (
                id,organization_id,project_id,event_id,destination,aggregate_type,aggregate_id,aggregate_sequence,event_type,schema_version,envelope
            ) VALUES (
                outbox_ref,submitted.organization_id,submitted.project_id,event_ref,'aires.project.events','WORKER_RUN',worker_run_ref,
                submitted.last_event_sequence,'worker_run.result_submitted',1,
                jsonb_build_object(
                    'specversion','1.0','id',event_ref,'source','urn:aires:worker-runs','type','com.aires.worker_run.result_submitted.v1',
                    'subject',event_subject,'time',occurred_json,'datacontenttype','application/json',
                    'dataschema','urn:aires:schemas:com.aires.worker_run.result_submitted.v1','data',jsonb_build_object(
                        'eventId',event_ref,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',worker_run_ref,
                        'aggregateSequence',submitted.last_event_sequence,'aggregateVersion',submitted.row_version,
                        'organizationId',submitted.organization_id,'projectId',submitted.project_id,'operationId',submitted.operation_id,
                        'occurredAt',occurred_json,'actor',jsonb_build_object('type','WORKER','id',worker_run_ref),
                        'correlationId',correlation_ref,'details',event_details
                    )
                )
            );

            -- PostgreSQL 16 checks these invoker constraints with the active role.
            SET CONSTRAINTS agents.trg_worker_runs_sequence, agents.trg_worker_run_events_sequence,
                audit.trg_outbox_events_matches_event IMMEDIATE;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_APPEND} FROM PUBLIC")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve WorkerResult event history and Outbox evidence.")
