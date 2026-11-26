"""Resolve a current issued attempt for an already-started WorkerRun.

Revision ID: 4e8bc21f760a
Revises: 8d7c6b59fa20
"""
from alembic import op

revision = "4e8bc21f760a"
down_revision = "8d7c6b59fa20"
branch_labels = None
depends_on = None

_RESOLVE = "platform.resolve_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.resolve_worker_input_resume(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (organization_id uuid, project_id uuid, correlation_id uuid, result_id uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT w.organization_id,w.project_id,parent.correlation_id,result.id
            FROM platform.worker_activity_receipts r
            JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN agents.worker_runs w ON w.id=a.worker_run_id AND (w.operation_id,w.organization_id,w.project_id)=
                (parent.operation_id,parent.organization_id,parent.project_id)
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id)=(w.operation_id,w.organization_id,w.project_id)
            JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=(w.task_id,o.id,w.organization_id,w.project_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN execution.readiness_evaluations e ON e.worker_run_id=w.id AND e.id=a.evaluation_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=w.id AND l.evaluation_id=e.id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                AND (g.organization_id,g.project_id)=(w.organization_id,w.project_id)
            LEFT JOIN agents.worker_results result ON (result.worker_run_id,result.organization_id,result.project_id)=
                (w.id,w.organization_id,w.project_id)
            WHERE octet_length(digest)=32 AND credential_expires>clock_timestamp()
              AND r.token_digest=digest AND a.id=assignment_ref AND o.id=operation_ref
              AND w.id=worker_run_ref AND e.id=evaluation_ref AND g.id=grant_ref
              AND parent.workflow_id='operation-'||o.id::text AND parent.workflow_run_id=r.workflow_run_id
              AND parent.namespace=r.namespace AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL
              AND r.activity_id='worker-run-'||w.id::text AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
              AND w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED') AND w.started_at IS NOT NULL
              AND w.started_with_readiness_evaluation_id=e.id AND w.latest_readiness_evaluation_id=e.id
              AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
              AND t.row_version=e.task_version AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND d.status='ACTIVE' AND d.input_contract_version=w.input_contract_version
              AND d.output_contract_version=w.output_contract_version AND e.output_contract_version=w.output_contract_version
              AND e.context_package_version_id=w.context_package_version_id AND e.worker_definition_version_id=d.id
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
              AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
              AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
              -- The lease binds the committed admission. Retries cannot use it to start again.
              AND l.snapshot_hash=e.snapshot_hash
              AND (result.id IS NOT NULL OR w.status<>'RESULT_SUBMITTED')
              AND (result.id IS NULL OR result.contract_version=w.output_contract_version)
              AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                              WHERE newer.assignment_id=a.id AND newer.attempt>r.attempt)
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                              WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events invalidated
                              WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale')
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_RESOLVE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_RESOLVE} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain Worker retry authorization.")
