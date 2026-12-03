"""Require exact live coordination authority before native Worker issuance."""

from alembic import op

revision = "c9478ae70128"
down_revision = "c13097fe0127"
branch_labels = None
depends_on = None

_FENCE = "execution.matches_coordination_dispatch_scope(uuid,uuid,uuid,uuid,uuid,uuid,bytea,text)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.matches_coordination_dispatch_scope(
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
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_FENCE} FROM PUBLIC")
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.matches_worker_dispatch(
            assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid,
            evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN operations.operations o ON o.id=parent.operation_id AND o.organization_id=parent.organization_id
                    AND o.project_id=parent.project_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=o.id AND w.organization_id=o.organization_id
                    AND w.project_id=o.project_id
                JOIN work.tasks task ON task.id=w.task_id AND task.operation_id=o.id
                JOIN agents.worker_definition_versions def ON def.id=w.worker_definition_version_id
                JOIN execution.readiness_evaluations e ON e.id=a.evaluation_id AND e.worker_run_id=w.id
                JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=w.id AND l.evaluation_id=e.id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                    AND g.organization_id=w.organization_id AND g.project_id=w.project_id
                WHERE a.id=assignment_ref AND o.id=operation_ref AND w.id=worker_run_ref AND e.id=evaluation_ref AND g.id=grant_ref
                  AND parent.workflow_id='operation-'||o.id::text AND parent.workflow_run_id=workflow_run_ref
                  AND parent.namespace=namespace_ref AND parent.workflow_type='PlanExecutionWorkflow'
                  AND parent.task_queue='ai-res-manager' AND parent.workflow_contract_version=2
                  AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND activity_ref='worker-run-'||w.id::text AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
                  AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
                  AND w.latest_readiness_evaluation_id=e.id AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND task.row_version=e.task_version AND task.status IN ('READY','SCHEDULED','IN_PROGRESS')
                  AND def.status='ACTIVE' AND w.input_contract_version=def.input_contract_version
                  AND w.output_contract_version=def.output_contract_version AND w.output_contract_version=e.output_contract_version
                  AND e.context_package_version_id=w.context_package_version_id AND e.worker_definition_version_id=def.id
                  AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
                  AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
                  AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp()
                  AND execution.matches_coordination_dispatch_scope(w.organization_id,w.project_id,w.id,e.id,l.id,g.id,g.scope_hash,namespace_ref)
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                  WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events stale
                                  WHERE stale.evaluation_id=e.id AND stale.event_type='readiness_evaluation.stale')
            )
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve native dispatch authorization.")
