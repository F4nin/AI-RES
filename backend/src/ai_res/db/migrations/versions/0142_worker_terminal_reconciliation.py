"""Permit the tenant Backend to lock and read exact native Worker terminal facts."""

from alembic import op

revision = "ac312dc00142"
down_revision = "ac312dc00141"
branch_labels = None
depends_on = None

_SIGNATURE = "platform.lock_worker_terminal_facts(uuid,uuid,uuid,uuid,uuid,uuid,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.lock_worker_terminal_facts(
            org_ref uuid, project_ref uuid, operation_ref uuid, parent_ref uuid,
            workflow_run_ref uuid, worker_run_ref uuid, dispatch_ref uuid
        ) RETURNS TABLE (
            namespace text, scheduled_event_id bigint, attempt integer, start_request_id uuid,
            evaluation_id uuid, grant_id uuid, correlation_id uuid, row_version bigint,
            deadline_at timestamptz, effects_settled boolean
        )
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            bound record;
            model_profile uuid;
        BEGIN
            IF session_user<>'ai_res_api' OR current_setting('transaction_isolation')<>'read committed'
                OR org_ref IS NULL OR project_ref IS NULL
                OR current_setting('app.organization_id',true) IS DISTINCT FROM org_ref::text
                OR current_setting('app.project_id',true) IS DISTINCT FROM project_ref::text THEN
                RETURN;
            END IF;

            SELECT (g.scope_snapshot->>'modelProfileId')::uuid INTO model_profile
            FROM platform.worker_dispatch_assignments a
            JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(a.worker_run_id,a.grant_id)
            WHERE (g.organization_id,g.project_id,a.worker_run_id,a.id,a.operation_assignment_id)=
                  (org_ref,project_ref,worker_run_ref,dispatch_ref,parent_ref);
            IF NOT FOUND THEN RETURN; END IF;

            -- Observed model admission and the final model dispatch fence use this lock first.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || model_profile::text,0));

            PERFORM 1 FROM platform.operation_execution_assignments p
            WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.workflow_run_id)=
                  (org_ref,project_ref,operation_ref,parent_ref,workflow_run_ref)
              AND p.workflow_id='operation-'||operation_ref::text
              AND (p.workflow_type,p.workflow_contract_version,p.task_queue)=('PlanExecutionWorkflow',2,'ai-res-manager')
              AND p.start_admitted AND p.revoked_at IS NULL
            FOR SHARE OF p;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM operations.operations o
            WHERE (o.organization_id,o.project_id,o.id)=(org_ref,project_ref,operation_ref)
              AND o.operation_type='PLAN_EXECUTION' AND o.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
              AND o.cancel_requested_at IS NULL
            FOR SHARE OF o;
            IF NOT FOUND THEN RETURN; END IF;

            -- Worker Result submission, model budget reserves and new dispatches take this Run lock.
            PERFORM 1 FROM agents.worker_runs w
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(org_ref,project_ref,operation_ref,worker_run_ref)
              AND w.status='RUNNING' AND w.result_ref IS NULL AND w.finished_at IS NULL
              AND (w.workflow_id,w.workflow_run_id)=('operation-'||operation_ref::text,workflow_run_ref::text)
            FOR NO KEY UPDATE OF w;
            IF NOT FOUND THEN RETURN; END IF;

            -- Native issuance takes an exclusive lock on the dispatch.
            SELECT d.created_at,p.namespace,p.correlation_id,w.row_version,w.deadline_at,d.evaluation_id,d.grant_id,
                   g.scope_snapshot
            INTO bound
            FROM platform.worker_dispatch_assignments d
            JOIN platform.operation_execution_assignments p ON p.id=d.operation_assignment_id
            JOIN agents.worker_runs w ON w.id=d.worker_run_id
            JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,d.grant_id)
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,d.evaluation_id)
            WHERE (d.id,d.worker_run_id,d.operation_assignment_id,d.evaluation_id)=
                  (dispatch_ref,worker_run_ref,parent_ref,w.started_with_readiness_evaluation_id)
              AND (e.evaluation_status,e.gate_outcome)=('COMPLETED','READY')
              AND e.context_package_version_id=w.context_package_version_id
              AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND (g.organization_id,g.project_id)=(org_ref,project_ref)
              AND g.revoked_at IS NULL AND g.scope_snapshot->>'modelProfileId'=model_profile::text
            FOR SHARE OF d,g;
            IF NOT FOUND THEN RETURN; END IF;

            IF EXISTS (SELECT 1 FROM agents.worker_results r WHERE r.worker_run_id=worker_run_ref)
                OR EXISTS (
                    SELECT 1 FROM platform.worker_dispatch_assignments newer
                    WHERE newer.worker_run_id=worker_run_ref AND newer.id<>dispatch_ref AND newer.created_at>=bound.created_at
                ) THEN RETURN; END IF;

            RETURN QUERY SELECT bound.namespace,r.scheduled_event_id,r.attempt,r.native_start_request_id,
                bound.evaluation_id,bound.grant_id,bound.correlation_id,bound.row_version,bound.deadline_at,
                bound.scope_snapshot->'tools'='[]'::jsonb
                AND NOT EXISTS (
                    SELECT 1 FROM execution.worker_budget_reservations hold
                    LEFT JOIN execution.worker_budget_settlements done ON done.reservation_id=hold.id
                    WHERE hold.worker_run_id=worker_run_ref AND done.reservation_id IS NULL
                )
                AND NOT EXISTS (
                    SELECT 1 FROM execution.product_model_budget_reservations hold
                    LEFT JOIN execution.product_model_budget_settlements done ON done.reservation_id=hold.id
                    WHERE hold.worker_run_id=worker_run_ref AND done.reservation_id IS NULL
                )
                AND NOT EXISTS (
                    SELECT 1 FROM platform.model_admission_calls call
                    JOIN platform.worker_dispatch_assignments a ON call.request_ref=a.id::text
                    WHERE a.worker_run_id=worker_run_ref AND call.profile_id=model_profile AND call.status='IN_FLIGHT'
                )
                AND NOT EXISTS (
                    SELECT 1 FROM agents.worker_coordination_requests request
                    WHERE request.source_worker_run_id=worker_run_ref
                )
                AND NOT EXISTS (
                    SELECT 1 FROM agents.worker_coordination_executions link
                    WHERE link.child_worker_run_id=worker_run_ref
                )
            FROM (
                SELECT receipt.* FROM platform.worker_activity_receipts receipt
                WHERE receipt.assignment_id=dispatch_ref ORDER BY receipt.attempt DESC LIMIT 1
            ) r
            WHERE (r.namespace,r.workflow_run_id,r.activity_id)=(bound.namespace,workflow_run_ref,'worker-run-'||worker_run_ref::text)
              AND r.native_start_request_id IS NOT NULL AND r.native_start_stamp IS NOT NULL;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_SIGNATURE} TO ai_res_api")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {_SIGNATURE}")
