"""Authorize the native stop of the exact issued HANDOFF source."""

from alembic import op

revision = "ac312dc00136"
down_revision = "bf432ab20135"
branch_labels = None
depends_on = None

_STOP = "platform.matches_handoff_source_stop(uuid,uuid,text,uuid,uuid,uuid,bigint,integer,bytea)"
_ACTIONS = """'AUTHORIZE_START','REGISTER_TASK','CHECK_TASK','AUTHORIZE_RECONCILIATION_DESCRIBE',
    'AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL','AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY',
    'CHECK_WORKER_ACTIVITY_REPLY','AUTHORIZE_PLAN_DISPATCH_WAKE','AUTHORIZE_PLAN_COORDINATION_NOTICE','AUTHORIZE_HANDOFF_SOURCE_STOP'"""
_AUDIT = f"""
    (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
    OR (reason='AUTHORIZED' AND action IN ({_ACTIONS}))
"""


def upgrade() -> None:
    op.execute(f"""
        ALTER TABLE platform.platform_auth_events DROP CONSTRAINT ck_platform_auth_reason,
            ADD CONSTRAINT ck_platform_auth_reason CHECK ((
                {_AUDIT}
                OR (action='AUTHORIZE_ASSIGNED_DELIVERY' AND reason IN ('AUTHORIZED','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED'))
            ) IS TRUE);
        ALTER POLICY p_platform_auth_events_insert ON platform.platform_auth_events WITH CHECK (({_AUDIT}) IS TRUE);
    """)
    op.execute("""
        CREATE FUNCTION platform.matches_handoff_source_stop(
            operation_ref uuid, workflow_run_ref uuid, namespace_ref text,
            cancellation_ref uuid, source_ref uuid, dispatch_ref uuid,
            scheduled_ref bigint, attempt_ref integer, digest_ref bytea
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1
                FROM platform.operation_execution_assignments parent
                JOIN platform.worker_dispatch_assignments origin ON origin.operation_assignment_id=parent.id
                JOIN agents.worker_runs source
                  ON (source.organization_id,source.project_id,source.operation_id,source.id)=
                     (parent.organization_id,parent.project_id,parent.operation_id,origin.worker_run_id)
                JOIN agents.worker_coordination_executions binding
                  ON (binding.organization_id,binding.project_id,binding.parent_worker_run_id)=
                     (source.organization_id,source.project_id,source.id)
                JOIN agents.worker_coordination_requests request
                  ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id,request.source_grant_id)=
                     (source.organization_id,source.project_id,source.id,binding.coordination_request_id,origin.grant_id)
                JOIN agents.worker_coordination_manager_decisions decision
                  ON (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,decision.id)=
                     (source.organization_id,source.project_id,source.id,request.id,binding.manager_decision_id)
                JOIN agents.worker_runs child
                  ON (child.organization_id,child.project_id,child.operation_id,child.task_id,child.id)=
                     (source.organization_id,source.project_id,source.operation_id,source.task_id,binding.child_worker_run_id)
                JOIN execution.worker_run_grants source_grant
                  ON (source_grant.organization_id,source_grant.project_id,source_grant.worker_run_id,source_grant.id)=
                     (source.organization_id,source.project_id,source.id,origin.grant_id)
                JOIN agents.worker_run_events cancelled ON cancelled.worker_run_id=source.id
                  AND cancelled.event_type='worker_run.cancel_requested' AND cancelled.schema_version=1
                  AND cancelled.actor_type='SYSTEM' AND cancelled.reason_code='HANDOFF_SUCCESSOR_STARTED'
                  AND (cancelled.from_status,cancelled.to_status)=('RUNNING','CANCEL_REQUESTED')
                JOIN agents.worker_run_events started
                  ON (started.worker_run_id,started.event_id,started.correlation_id)=(child.id,cancelled.causation_id,cancelled.correlation_id)
                  AND (started.event_type,started.from_status,started.to_status)=('worker_run.started','WAITING_FOR_GATE','RUNNING')
                JOIN audit.outbox_events delivery
                  ON (delivery.organization_id,delivery.project_id,delivery.event_id,delivery.aggregate_type,
                      delivery.aggregate_id,delivery.aggregate_sequence,delivery.destination)=
                     (source.organization_id,source.project_id,cancelled.event_id,'WORKER_RUN',
                      source.id,cancelled.aggregate_sequence,'orchestration.worker-handoff-cancel')
                JOIN LATERAL (
                    SELECT r.workflow_run_id,r.namespace,r.activity_id,r.scheduled_event_id,r.attempt,r.token_digest
                    FROM platform.worker_activity_receipts r WHERE r.assignment_id=origin.id
                    ORDER BY r.attempt DESC LIMIT 1
                ) issued ON (issued.workflow_run_id,issued.namespace,issued.activity_id)=
                    (parent.workflow_run_id,parent.namespace,'worker-run-'||source.id::text)
                WHERE (parent.operation_id,parent.workflow_run_id,parent.namespace)=(operation_ref,workflow_run_ref,namespace_ref)
                  AND parent.workflow_id='operation-'||parent.operation_id::text
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
                  AND parent.task_queue='ai-res-manager' AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND (source.workflow_id,source.workflow_run_id,source.started_with_readiness_evaluation_id)=
                      (parent.workflow_id,parent.workflow_run_id::text,origin.evaluation_id)
                  AND (child.workflow_id,child.workflow_run_id,child.started_with_readiness_evaluation_id)=
                      (parent.workflow_id,parent.workflow_run_id::text,binding.child_evaluation_id)
                  AND (binding.run_purpose,request.request_type,decision.outcome)=('HANDOFF','HANDOFF','APPROVE')
                  AND (binding.handoff_disposition_ref,decision.handoff_disposition_ref,decision.manager_id,decision.approved_child_run_id)=
                      (decision.id,decision.id,parent.id,child.id)
                  AND source_grant.revoked_at IS NOT NULL
                  AND (cancelled.data->>'requestedBy',cancelled.data->>'cancelReasonCode')=(parent.id::text,cancelled.reason_code)
                  AND (started.data->>'workflowId',started.data->>'workflowRunId',started.data->>'startedWithReadinessEvaluationId')=
                      (parent.workflow_id,parent.workflow_run_id::text,binding.child_evaluation_id::text)
                  AND (delivery.event_type,delivery.schema_version)=(cancelled.event_type,cancelled.schema_version)
                  AND CASE WHEN scheduled_ref IS NOT NULL AND attempt_ref IS NULL AND digest_ref IS NULL
                      THEN source.status IN ('CANCEL_REQUESTED','CANCELLED','FAILED','TIMED_OUT')
                      ELSE source.status='CANCEL_REQUESTED' AND delivery.status IN ('PENDING','IN_FLIGHT','PUBLISHED')
                  END
                  AND (delivery.envelope#>>'{data,operationId}',delivery.envelope#>>'{data,causationId}',
                       delivery.envelope#>>'{data,reasonCode}',delivery.envelope#>>'{data,details,cancelReasonCode}')=
                      (parent.operation_id::text,started.event_id::text,cancelled.reason_code,cancelled.reason_code)
                  AND delivery.envelope#>'{data,transition}'=jsonb_build_object('from',cancelled.from_status,'to',cancelled.to_status)
                  AND delivery.envelope#>'{data,refs}'=jsonb_build_array(
                      jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',parent.id,
                                         'versionId',parent.workflow_run_id),
                      jsonb_build_object('resourceType','WORKER_DISPATCH_ASSIGNMENT','resourceId',origin.id)
                  )
                  AND (
                    (attempt_ref IS NULL AND digest_ref IS NULL AND
                     (cancelled.event_id,source.id,origin.id)=(cancellation_ref,source_ref,dispatch_ref)
                     AND (scheduled_ref IS NULL OR issued.scheduled_event_id=scheduled_ref))
                    OR (cancellation_ref IS NULL AND dispatch_ref IS NULL AND source.id=source_ref
                        AND (issued.scheduled_event_id,issued.attempt,issued.token_digest)=(scheduled_ref,attempt_ref,digest_ref))
                  )
            )
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_STOP} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_STOP} TO ai_res_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve native HANDOFF stop authorization.")
