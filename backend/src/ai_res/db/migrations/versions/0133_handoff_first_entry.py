"""Require exact HANDOFF authorization and an atomic transfer at first entry."""

from alembic import op

revision = "e2b8c4db0133"
down_revision = "bb3fd0660132"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.matches_coordination_dispatch_scope(
            org_ref uuid, project_ref uuid, child_ref uuid, evaluation_ref uuid, lease_ref uuid, grant_ref uuid, scope_hash_ref bytea, namespace_ref text
        ) RETURNS boolean LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions m
                WHERE (m.organization_id,m.project_id,m.approved_child_run_id)=(org_ref,project_ref,child_ref)
            ) OR EXISTS (
                SELECT 1
                FROM agents.worker_coordination_executions b
                JOIN agents.worker_coordination_requests request
                  ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                     (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
                JOIN agents.worker_coordination_manager_decisions m
                  ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id,m.id)=
                     (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id,b.manager_decision_id)
                JOIN execution.readiness_evaluations child_gate ON (child_gate.worker_run_id,child_gate.id)=
                    (b.child_worker_run_id,b.child_evaluation_id)
                JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                    (b.organization_id,b.project_id,b.child_worker_run_id)
                JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                    (b.organization_id,b.project_id,b.parent_worker_run_id)
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=
                    (source.organization_id,source.project_id,source.operation_id)
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                    (source.organization_id,source.project_id,source.operation_id,source.task_id)
                JOIN agents.worker_definition_versions def ON def.id=source.worker_definition_version_id
                JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=
                    (source.id,source.started_with_readiness_evaluation_id)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (source.organization_id,source.project_id,source.id,request.source_grant_id)
                JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id,p.id)=
                    (source.organization_id,source.project_id,source.operation_id,m.manager_id)
                JOIN platform.worker_dispatch_assignments d ON (d.operation_assignment_id,d.worker_run_id,d.evaluation_id,d.grant_id)=
                    (p.id,source.id,gate.id,g.id)
                WHERE (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_lease_id,
                       b.child_grant_id,b.child_grant_scope_hash)=(org_ref,project_ref,child_ref,evaluation_ref,lease_ref,grant_ref,scope_hash_ref)
                  AND (b.run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK') OR (
                      b.run_purpose='HANDOFF' AND request.request_type='HANDOFF' AND m.outcome='APPROVE'
                      AND (b.handoff_disposition_ref,m.handoff_disposition_ref)=(m.id,m.id)
                      AND (child.operation_id,child.task_id)=(source.operation_id,source.task_id)
                      AND child.attempt_number>source.attempt_number AND child.context_package_version_id<>source.context_package_version_id
                      AND child_gate.ready_snapshot#>>'{snapshot,handoff_decision_id}'=m.id::text
                      AND p.allowed_actions @> ARRAY[
                          'manager.record_coordination_decision','plan.read_worker_readiness_input','plan.record_worker_readiness']
                      AND NOT EXISTS (
                          SELECT 1 FROM agents.worker_coordination_manager_decisions later
                          JOIN agents.worker_coordination_requests other_request
                            ON (other_request.organization_id,other_request.project_id,other_request.source_worker_run_id,other_request.id)=
                               (later.organization_id,later.project_id,later.source_worker_run_id,later.request_id)
                          WHERE (later.organization_id,later.project_id,later.source_worker_run_id)=
                                (m.organization_id,m.project_id,m.source_worker_run_id)
                            AND later.id<>m.id AND later.decided_at>=m.decided_at AND later.id=later.handoff_disposition_ref
                            AND later.outcome='APPROVE' AND other_request.request_type='HANDOFF'
                      )
                  ))
                  AND child_gate.ready_snapshot#>>'{snapshot,coordination_run_purpose}'=b.run_purpose
                  AND child_gate.ready_snapshot#>>'{snapshot,runtime_readiness_hash}' ~ '^[0-9a-f]{64}$'
                  AND o.status='RUNNING' AND source.status='RUNNING' AND source.started_at IS NOT NULL
                  AND g.revoked_at IS NULL AND g.scope_snapshot->'actions' ? 'worker_run.store_notice'
                  AND least(g.expires_at,source.deadline_at,b.policy_expires_at)>clock_timestamp()
                  AND task.status IN ('READY','SCHEDULED','IN_PROGRESS') AND gate.task_version=task.row_version
                  AND def.status='ACTIVE' AND (def.input_contract_version,def.output_contract_version)=
                      (source.input_contract_version,source.output_contract_version)
                  AND (gate.id,gate.context_package_version_id,gate.worker_definition_version_id,gate.output_contract_version)=
                      (source.latest_readiness_evaluation_id,source.context_package_version_id,def.id,source.output_contract_version)
                  AND (gate.policy_engine_version,gate.grant_snapshot_ref->>'id',gate.grant_snapshot_ref->>'scopeHash')=
                      (g.policy_version,g.id::text,encode(g.scope_hash,'hex'))
                  AND gate.evaluation_status='COMPLETED' AND gate.gate_outcome='READY'
                  AND p.workflow_id='operation-'||o.id::text AND (source.workflow_id,source.workflow_run_id)=
                      (p.workflow_id,p.workflow_run_id::text)
                  AND p.namespace=namespace_ref AND p.workflow_type='PlanExecutionWorkflow'
                  AND p.workflow_contract_version=2 AND p.task_queue='ai-res-manager'
                  AND p.start_admitted AND p.revoked_at IS NULL AND 'manager.record_coordination_decision'=ANY(p.allowed_actions)
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                  WHERE newer.worker_run_id=source.id AND newer.evaluation_number>gate.evaluation_number)
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events stale
                                  WHERE stale.evaluation_id=gate.id AND stale.event_type='readiness_evaluation.stale')
            )
        $body$;

        CREATE FUNCTION execution.require_handoff_transfer_on_start() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        BEGIN
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NULL; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions m
                JOIN agents.worker_coordination_requests r
                  ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                     (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
                WHERE (m.organization_id,m.project_id,m.approved_child_run_id)=(NEW.organization_id,NEW.project_id,NEW.id)
                  AND r.request_type='HANDOFF'
                  AND m.outcome='APPROVE' AND m.handoff_disposition_ref=m.id
            ) THEN RETURN NULL; END IF;

            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_executions b
                JOIN platform.worker_dispatch_assignments dispatch
                  ON (dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)=
                     (b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)
                JOIN platform.operation_execution_assignments parent ON parent.id=dispatch.operation_assignment_id
                JOIN agents.worker_coordination_requests request
                  ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                     (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
                JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                    (b.organization_id,b.project_id,b.parent_worker_run_id)
                JOIN platform.worker_dispatch_assignments origin
                  ON (origin.operation_assignment_id,origin.worker_run_id,origin.evaluation_id,origin.grant_id)=
                     (parent.id,source.id,source.started_with_readiness_evaluation_id,request.source_grant_id)
                JOIN agents.worker_run_events started ON started.worker_run_id=b.child_worker_run_id
                    AND started.event_type='worker_run.started'
                    AND started.data->>'startedWithReadinessEvaluationId'=b.child_evaluation_id::text
                JOIN agents.worker_run_events cancelled ON cancelled.worker_run_id=b.parent_worker_run_id
                    AND cancelled.causation_id=started.event_id AND cancelled.event_type='worker_run.cancel_requested'
                    AND cancelled.reason_code='HANDOFF_SUCCESSOR_STARTED'
                JOIN audit.outbox_events delivery ON (delivery.organization_id,delivery.project_id,delivery.event_id,
                    delivery.aggregate_type,delivery.aggregate_id,delivery.destination)=
                    (b.organization_id,b.project_id,cancelled.event_id,'WORKER_RUN',b.parent_worker_run_id,'orchestration.worker-handoff-cancel')
                WHERE (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id)=
                      (NEW.organization_id,NEW.project_id,NEW.id,NEW.started_with_readiness_evaluation_id)
                  AND delivery.envelope#>>'{data,operationId}'=NEW.operation_id::text
                  AND delivery.status='PENDING'
                  AND (delivery.envelope#>>'{data,causationId}',delivery.envelope#>>'{data,reasonCode}',
                       delivery.envelope#>>'{data,details,cancelReasonCode}')=
                      (started.event_id::text,cancelled.reason_code,cancelled.reason_code)
                  AND delivery.envelope#>'{data,transition}'=jsonb_build_object('from',cancelled.from_status,'to',cancelled.to_status)
                  AND delivery.envelope#>'{data,refs}'=jsonb_build_array(
                      jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',parent.id,
                                         'versionId',parent.workflow_run_id),
                      jsonb_build_object('resourceType','WORKER_DISPATCH_ASSIGNMENT','resourceId',origin.id)
                  )
                  AND execution.matches_handoff_transfer(dispatch.id,b.organization_id,b.project_id,b.child_worker_run_id,
                                                        b.child_evaluation_id,b.child_grant_id)
            ) THEN
                RAISE EXCEPTION 'HANDOFF first start requires its committed transfer and source cancellation command'
                    USING ERRCODE='check_violation', CONSTRAINT='worker_handoff_atomic_transfer';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION execution.require_handoff_transfer_on_start() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_worker_handoff_atomic_transfer
        AFTER INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.started_with_readiness_evaluation_id IS NOT NULL)
        EXECUTE FUNCTION execution.require_handoff_transfer_on_start();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the first-entry HANDOFF fence.")
