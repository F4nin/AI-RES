"""Persist Worker Run grants and admit the exact assigned native schedule.

Revision ID: c8e72a0619bd
Revises: a8cbf2106367
"""
from alembic import op

revision = "c8e72a0619bd"
down_revision = "a8cbf2106367"
branch_labels = None
depends_on = None

_MATCH = "platform.matches_worker_dispatch(uuid,uuid,uuid,uuid,uuid,uuid,text,text)"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.worker_run_grants (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            policy_version text NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 128),
            scope_snapshot jsonb NOT NULL CHECK (
                (jsonb_typeof(scope_snapshot)='object'
                    AND jsonb_typeof(scope_snapshot->'resources')='array'
                    AND jsonb_typeof(scope_snapshot->'actions')='array'
                    AND scope_snapshot->'actions'<>'[]'::jsonb
                    AND jsonb_typeof(scope_snapshot->'tools')='array'
                    AND jsonb_typeof(scope_snapshot->'modelProfileId')='string'
                    AND scope_snapshot->>'modelProfileId' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                    AND jsonb_typeof(scope_snapshot->'classification')='string'
                    AND btrim(scope_snapshot->>'classification')<>''
                    AND jsonb_typeof(scope_snapshot->'egressPolicy')='string'
                    AND btrim(scope_snapshot->>'egressPolicy')<>''
                    AND jsonb_typeof(scope_snapshot->'budgetProfileVersion')='string'
                    AND btrim(scope_snapshot->>'budgetProfileVersion')<>'') IS TRUE
            ),
            scope_hash bytea NOT NULL CHECK (scope_hash=sha256(convert_to(scope_snapshot::text, 'UTF8'))),
            issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            expires_at timestamptz NOT NULL CHECK (expires_at>issued_at),
            revoked_at timestamptz CHECK (revoked_at>=issued_at),
            UNIQUE (worker_run_id,id),
            FOREIGN KEY (organization_id,project_id,worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id)
        );

        CREATE TABLE platform.worker_dispatch_assignments (
            id uuid PRIMARY KEY,
            operation_assignment_id uuid NOT NULL REFERENCES platform.operation_execution_assignments(id),
            worker_run_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            grant_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (worker_run_id,evaluation_id),
            FOREIGN KEY (worker_run_id,evaluation_id)
                REFERENCES execution.readiness_dispatch_leases(worker_run_id,evaluation_id),
            FOREIGN KEY (worker_run_id,grant_id)
                REFERENCES execution.worker_run_grants(worker_run_id,id)
        );
        ALTER TABLE execution.worker_run_grants ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.worker_run_grants FORCE ROW LEVEL SECURITY;
        ALTER TABLE platform.worker_dispatch_assignments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE platform.worker_dispatch_assignments FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_run_grants_tenant ON execution.worker_run_grants TO ai_res_api_group
        USING (EXISTS (SELECT 1 FROM agents.worker_runs w
                       WHERE w.id=worker_run_id AND w.organization_id=worker_run_grants.organization_id
                         AND w.project_id=worker_run_grants.project_id));
        CREATE POLICY p_worker_dispatch_assignments_tenant ON platform.worker_dispatch_assignments TO ai_res_api_group
        USING (EXISTS (SELECT 1 FROM agents.worker_runs w JOIN platform.operation_execution_assignments a
                         ON a.operation_id=w.operation_id AND a.organization_id=w.organization_id AND a.project_id=w.project_id
                       WHERE w.id=worker_run_id AND a.id=operation_assignment_id));
        CREATE POLICY p_worker_run_grants_owner ON execution.worker_run_grants TO ai_res_owner
        USING (coalesce(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        CREATE POLICY p_worker_dispatch_assignments_owner ON platform.worker_dispatch_assignments TO ai_res_owner
        USING (coalesce(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON execution.worker_run_grants,platform.worker_dispatch_assignments TO ai_res_api_group;
        GRANT UPDATE(revoked_at) ON execution.worker_run_grants TO ai_res_api_group;
        CREATE TRIGGER trg_worker_run_grant_revocation_final BEFORE UPDATE ON execution.worker_run_grants
        FOR EACH ROW WHEN (OLD.revoked_at IS NOT NULL) EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_worker_dispatch_assignment_immutable BEFORE UPDATE OR DELETE ON platform.worker_dispatch_assignments
        FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
    """)
    op.execute("""
        CREATE FUNCTION platform.matches_worker_dispatch(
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
                  AND parent.task_queue='ai-res-manager' AND parent.workflow_contract_version=1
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
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                  WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
            )
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_MATCH} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_MATCH} TO ai_res_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker dispatch authority evidence.")
