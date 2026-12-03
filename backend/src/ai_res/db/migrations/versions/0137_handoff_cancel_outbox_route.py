"""Route committed HANDOFF cancellations through the existing signed Outbox lease."""

from alembic import op

revision = "ac312dc00137"
down_revision = "ac312dc00136"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE audit.outbox_events
            ADD COLUMN handoff_operation_id uuid,
            ADD COLUMN handoff_assignment_id uuid,
            ADD COLUMN handoff_namespace text,
            ADD COLUMN handoff_proof_requeued boolean NOT NULL DEFAULT false,
            ADD CONSTRAINT ck_outbox_handoff_proof_requeued CHECK (NOT handoff_proof_requeued OR handoff_namespace IS NOT NULL),
            ADD CONSTRAINT ck_outbox_handoff_route CHECK (
                (handoff_operation_id IS NULL AND handoff_assignment_id IS NULL AND handoff_namespace IS NULL)
                OR (
                    handoff_operation_id IS NOT NULL AND handoff_assignment_id IS NOT NULL AND handoff_namespace IS NOT NULL
                    AND dispatch_assignment_id IS NULL AND dispatch_namespace IS NULL
                    AND (destination,aggregate_type,event_type,schema_version)=
                        ('orchestration.worker-handoff-cancel','WORKER_RUN','worker_run.cancel_requested',1)
                    AND COALESCE(envelope#>>'{data,operationId}'=handoff_operation_id::text,false)
                    AND COALESCE((envelope#>'{data,refs}') @> jsonb_build_array(jsonb_build_object(
                        'resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',handoff_assignment_id::text)),false)
                )
            ),
            ADD CONSTRAINT fk_outbox_handoff_route FOREIGN KEY
                (organization_id,project_id,handoff_operation_id,handoff_assignment_id,handoff_namespace)
                REFERENCES platform.operation_execution_assignments(organization_id,project_id,operation_id,id,namespace)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

        CREATE INDEX ix_outbox_handoff_route ON audit.outbox_events(handoff_namespace,created_at,aggregate_sequence)
            WHERE destination='orchestration.worker-handoff-cancel' AND handoff_namespace IS NOT NULL
              AND status IN ('PENDING','IN_FLIGHT');

        CREATE INDEX ix_outbox_handoff_proof_scope ON audit.outbox_events(handoff_assignment_id,event_id)
            WHERE handoff_namespace IS NOT NULL AND NOT handoff_proof_requeued
              AND status IN ('PENDING','IN_FLIGHT','QUARANTINED');

        SELECT set_config('app.migration_mode','on',true);
        UPDATE audit.outbox_events e
        SET handoff_operation_id=p.operation_id,handoff_assignment_id=p.id,handoff_namespace=p.namespace
        FROM platform.operation_execution_assignments p
        JOIN platform.worker_dispatch_assignments d ON d.operation_assignment_id=p.id
        WHERE (e.organization_id,e.project_id,e.aggregate_id)=(p.organization_id,p.project_id,d.worker_run_id)
          AND e.destination='orchestration.worker-handoff-cancel' AND e.status='PENDING'
          AND (e.envelope#>>'{data,operationId}',e.envelope#>'{data,refs}')=(
              p.operation_id::text,jsonb_build_array(
                  jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',p.id,'versionId',p.workflow_run_id),
                  jsonb_build_object('resourceType','WORKER_DISPATCH_ASSIGNMENT','resourceId',d.id)
              )
          )
          AND platform.matches_handoff_source_stop(p.operation_id,p.workflow_run_id,p.namespace,e.event_id,d.worker_run_id,d.id,NULL,NULL,NULL);
        SET CONSTRAINTS audit.fk_outbox_handoff_route IMMEDIATE;
        SELECT set_config('app.migration_mode','off',true);

        CREATE TRIGGER trg_outbox_handoff_route_immutable BEFORE UPDATE ON audit.outbox_events
            FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable(
                'handoff_operation_id','handoff_assignment_id','handoff_namespace'
            );

        CREATE FUNCTION audit.set_handoff_outbox_route() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $f$
        BEGIN
            SELECT p.operation_id,p.id,p.namespace
            INTO NEW.handoff_operation_id,NEW.handoff_assignment_id,NEW.handoff_namespace
            FROM platform.operation_execution_assignments p
            JOIN platform.worker_dispatch_assignments d ON d.operation_assignment_id=p.id
            WHERE (p.organization_id,p.project_id,d.worker_run_id)=(NEW.organization_id,NEW.project_id,NEW.aggregate_id)
              AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
              AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id IS NOT NULL
              AND (NEW.envelope#>>'{data,operationId}',NEW.envelope#>'{data,refs}')=(
                  p.operation_id::text,jsonb_build_array(
                      jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',p.id,'versionId',p.workflow_run_id),
                      jsonb_build_object('resourceType','WORKER_DISPATCH_ASSIGNMENT','resourceId',d.id)
                  )
              );
            IF NOT FOUND THEN
                RAISE EXCEPTION 'invalid HANDOFF cancellation Outbox route' USING ERRCODE='23514';
            END IF;
            NEW.handoff_proof_requeued := false;
            RETURN NEW;
        END $f$;
        REVOKE ALL ON FUNCTION audit.set_handoff_outbox_route() FROM PUBLIC;
        CREATE TRIGGER trg_outbox_handoff_route BEFORE INSERT ON audit.outbox_events
            FOR EACH ROW WHEN (NEW.destination='orchestration.worker-handoff-cancel')
            EXECUTE FUNCTION audit.set_handoff_outbox_route();

        CREATE FUNCTION audit.handoff_stop_observed(cancellation_ref uuid, assignment_ref uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $f$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments p
                JOIN platform.task_issuance_receipts observed
                  ON (observed.operation_id,observed.workflow_run_id,observed.namespace)=
                     (p.operation_id,p.workflow_run_id,p.namespace)
                WHERE p.id=assignment_ref
                  AND (observed.principal,observed.queue,observed.task_kind)=('MANAGER_RUNTIME','ai-res-manager','WORKFLOW')
                  AND observed.token_digest=sha256(convert_to('ai-res/handoff-source-stopped/v1:'||cancellation_ref::text,'UTF8'))
            )
        $f$;
        REVOKE ALL ON FUNCTION audit.handoff_stop_observed(uuid,uuid) FROM PUBLIC;

        CREATE FUNCTION audit.requeue_handoff_with_stop_proof() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $f$
        DECLARE
            route_id uuid;
        BEGIN
            IF TG_TABLE_SCHEMA='platform' THEN
                -- Take the same row lock as quarantine, including for IN_FLIGHT rows.
                -- One trigger then sees both committed facts regardless of arrival order.
                SELECT e.id INTO route_id
                FROM platform.operation_execution_assignments p
                JOIN audit.outbox_events e ON e.handoff_assignment_id=p.id
                WHERE (p.operation_id,p.workflow_run_id,p.namespace)=(NEW.operation_id,NEW.workflow_run_id,NEW.namespace)
                  AND e.handoff_namespace IS NOT NULL AND NOT e.handoff_proof_requeued
                  AND e.status IN ('PENDING','IN_FLIGHT','QUARANTINED')
                  AND NEW.token_digest=sha256(convert_to('ai-res/handoff-source-stopped/v1:'||e.event_id::text,'UTF8'))
                FOR UPDATE OF e;
            ELSIF audit.handoff_stop_observed(NEW.event_id,NEW.handoff_assignment_id) THEN
                route_id := NEW.id;
            END IF;
            UPDATE audit.outbox_events
            SET status='PENDING',attempt_count=0,available_at=clock_timestamp(),
                replay_count=replay_count+1,handoff_proof_requeued=true
            WHERE id=route_id AND status='QUARANTINED' AND NOT handoff_proof_requeued;
            RETURN NULL;
        END $f$;
        REVOKE ALL ON FUNCTION audit.requeue_handoff_with_stop_proof() FROM PUBLIC;
        CREATE TRIGGER trg_handoff_stop_receipt AFTER INSERT ON platform.task_issuance_receipts
            FOR EACH ROW WHEN (NEW.principal='MANAGER_RUNTIME' AND NEW.queue='ai-res-manager' AND NEW.task_kind='WORKFLOW')
            EXECUTE FUNCTION audit.requeue_handoff_with_stop_proof();
        CREATE TRIGGER trg_handoff_stop_quarantine AFTER UPDATE OF status ON audit.outbox_events
            FOR EACH ROW WHEN (OLD.status<>'QUARANTINED' AND NEW.status='QUARANTINED'
                               AND NEW.handoff_namespace IS NOT NULL AND NOT NEW.handoff_proof_requeued)
            EXECUTE FUNCTION audit.requeue_handoff_with_stop_proof();
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION audit.authorize_assigned_delivery(
            row_ref uuid, owner_ref text, attempt integer, generation integer, namespace_ref text,
            request_nonce uuid, credential_expires timestamptz, request_correlation uuid
        ) RETURNS TABLE(decision text, id uuid, event_id uuid, destination text, aggregate_type text,
            aggregate_id uuid, aggregate_sequence bigint, event_type text, schema_version integer, envelope jsonb,
            attempt_count integer, replay_count integer, dispatch_namespace text, lease_until timestamptz)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $f$
        DECLARE
            leased audit.outbox_events%ROWTYPE;
            result text;
        BEGIN
            INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at)
            SELECT 'OUTBOX_DISPATCHER',request_nonce,credential_expires WHERE credential_expires>clock_timestamp()
            ON CONFLICT DO NOTHING;
            IF NOT FOUND OR credential_expires<=clock_timestamp() THEN
                result := 'EXPIRED_OR_REPLAY';
            ELSE
                SELECT e.* INTO leased FROM audit.outbox_events e
                WHERE e.id=row_ref AND e.status='IN_FLIGHT' AND e.lease_owner=owner_ref
                  AND e.attempt_count=attempt AND e.replay_count=generation AND e.lease_until>clock_timestamp()
                  AND (
                      (e.dispatch_namespace=namespace_ref AND e.dispatch_assignment_id IS NOT NULL
                       AND e.destination IN ('orchestration.operation-start','orchestration.operation-cancel'))
                      OR (
                          e.handoff_namespace=namespace_ref AND e.handoff_assignment_id IS NOT NULL
                          AND e.destination='orchestration.worker-handoff-cancel'
                          AND EXISTS (
                              SELECT 1
                              FROM platform.operation_execution_assignments p
                              JOIN platform.worker_dispatch_assignments d ON d.operation_assignment_id=p.id
                              WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.namespace,d.worker_run_id)=
                                  (e.organization_id,e.project_id,e.handoff_operation_id,e.handoff_assignment_id,
                                   e.handoff_namespace,e.aggregate_id)
                              AND (
                                  platform.matches_handoff_source_stop(
                                      p.operation_id,p.workflow_run_id,p.namespace,e.event_id,d.worker_run_id,d.id,NULL,NULL,NULL
                                  )
                                  OR EXISTS (
                                      SELECT 1 FROM agents.worker_run_events settled
                                      JOIN agents.worker_runs source ON source.id=settled.worker_run_id
                                      JOIN agents.worker_run_events requested ON (requested.worker_run_id,requested.event_id)=
                                          (source.id,e.event_id)
                                      WHERE settled.worker_run_id=e.aggregate_id AND settled.causation_id=requested.event_id
                                        AND (source.organization_id,source.project_id,source.operation_id)=
                                            (p.organization_id,p.project_id,p.operation_id)
                                        AND source.status='CANCELLED'
                                        AND (source.workflow_id,source.workflow_run_id,source.started_with_readiness_evaluation_id)=
                                            (p.workflow_id,p.workflow_run_id::text,d.evaluation_id)
                                        AND (requested.event_type,requested.reason_code,requested.from_status,requested.to_status)=
                                            ('worker_run.cancel_requested','HANDOFF_SUCCESSOR_STARTED','RUNNING','CANCEL_REQUESTED')
                                        AND (settled.event_type,settled.from_status,settled.to_status)=
                                            ('worker_run.cancelled','CANCEL_REQUESTED','CANCELLED')
                                        AND (e.envelope#>>'{data,operationId}',e.envelope#>'{data,refs}')=(
                                            p.operation_id::text,jsonb_build_array(
                                                jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',p.id,
                                                                   'versionId',p.workflow_run_id),
                                                jsonb_build_object('resourceType','WORKER_DISPATCH_ASSIGNMENT','resourceId',d.id)
                                            )
                                        )
                                  )
                                  OR (
                                      audit.handoff_stop_observed(e.event_id,p.id) AND EXISTS (
                                          SELECT 1 FROM agents.worker_runs source WHERE source.id=d.worker_run_id
                                            AND (source.organization_id,source.project_id,source.operation_id)=
                                                (p.organization_id,p.project_id,p.operation_id)
                                            AND (source.workflow_id,source.workflow_run_id,source.started_with_readiness_evaluation_id)=
                                                (p.workflow_id,p.workflow_run_id::text,d.evaluation_id)
                                            AND source.status IN ('FAILED','TIMED_OUT')
                                      )
                                  )
                              )
                          )
                      )
                  )
                FOR SHARE OF e;
                result := CASE
                    WHEN credential_expires<=clock_timestamp() THEN 'EXPIRED_OR_REPLAY'
                    WHEN FOUND AND leased.lease_until>clock_timestamp() THEN 'AUTHORIZED'
                    ELSE 'ASSIGNMENT_DENIED'
                END;
            END IF;
            INSERT INTO platform.platform_auth_events(id,correlation_id,reason,action)
            VALUES (gen_random_uuid(),request_correlation,result,'AUTHORIZE_ASSIGNED_DELIVERY');
            IF result <> 'AUTHORIZED' THEN
                leased := NULL;
            ELSIF leased.handoff_assignment_id IS NOT NULL
                  AND audit.handoff_stop_observed(leased.event_id,leased.handoff_assignment_id) THEN
                result := 'CONFIRMED_STOP';
            END IF;
            RETURN QUERY SELECT result,leased.id,leased.event_id,leased.destination,leased.aggregate_type,leased.aggregate_id,
                leased.aggregate_sequence,leased.event_type,leased.schema_version,leased.envelope,leased.attempt_count,
                leased.replay_count,coalesce(leased.dispatch_namespace,leased.handoff_namespace),leased.lease_until;
        END $f$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve undelivered HANDOFF cancellations.")
