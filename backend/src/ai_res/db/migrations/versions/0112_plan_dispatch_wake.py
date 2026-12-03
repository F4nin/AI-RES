"""Stage an exact Backend wake event for a protected Plan v2 Workflow Run."""

from alembic import op

revision = "5b31d2ab0112"
down_revision = "fc20a1240111"
branch_labels = None
depends_on = None

_STAGE = "platform.stage_plan_dispatch_wake(uuid,boolean)"
_SCAN = "platform.pending_plan_dispatch_wakes(uuid,integer,text)"
_DELIVERED = "platform.record_plan_dispatch_wake_delivered(uuid)"
_MATCH = "platform.matches_plan_dispatch_wake(uuid,uuid,uuid,text,uuid)"
_ELIGIBLE = "platform.plan_dispatch_wake_eligible(uuid,uuid,uuid,text,boolean)"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE platform.plan_dispatch_wakes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            dispatch_id uuid NOT NULL REFERENCES platform.worker_dispatch_assignments(id),
            invalidate boolean NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            delivered_at timestamptz,
            UNIQUE (dispatch_id,invalidate)
        );
        ALTER TABLE platform.plan_dispatch_wakes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE platform.plan_dispatch_wakes FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_plan_dispatch_wakes_owner ON platform.plan_dispatch_wakes TO ai_res_owner
        USING (coalesce(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        CREATE TRIGGER trg_plan_dispatch_wake_no_delete BEFORE DELETE ON platform.plan_dispatch_wakes
        FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_plan_dispatch_wake_no_truncate BEFORE TRUNCATE ON platform.plan_dispatch_wakes
        FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();
        CREATE FUNCTION platform.keep_plan_dispatch_wake_identity() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF OLD.delivered_at IS NOT NULL OR NEW.delivered_at IS NULL
               OR (to_jsonb(NEW)-'delivered_at') IS DISTINCT FROM (to_jsonb(OLD)-'delivered_at') THEN
                RAISE EXCEPTION 'plan dispatch wake identity and delivery acknowledgement are immutable';
            END IF;
            RETURN NEW;
        END
        $body$;
        CREATE TRIGGER trg_plan_dispatch_wake_identity BEFORE UPDATE ON platform.plan_dispatch_wakes
        FOR EACH ROW EXECUTE FUNCTION platform.keep_plan_dispatch_wake_identity();

        ALTER TABLE platform.platform_auth_events
            DROP CONSTRAINT ck_platform_auth_reason,
            ADD CONSTRAINT ck_platform_auth_reason CHECK ((
                (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
                OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                    'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                    'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY','AUTHORIZE_PLAN_DISPATCH_WAKE'))
                OR (action='AUTHORIZE_ASSIGNED_DELIVERY' AND reason IN ('AUTHORIZED','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED'))
            ) IS TRUE);
        ALTER POLICY p_platform_auth_events_insert ON platform.platform_auth_events WITH CHECK ((
            (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
            OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY','AUTHORIZE_PLAN_DISPATCH_WAKE'))
        ) IS TRUE);

        CREATE FUNCTION platform.plan_dispatch_wake_eligible(
            dispatch_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated boolean
        ) RETURNS boolean LANGUAGE sql VOLATILE SET search_path=pg_catalog AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN operations.operations o ON (o.id,o.organization_id,o.project_id) =
                    (parent.operation_id,parent.organization_id,parent.project_id)
                JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
                    (a.worker_run_id,o.id,o.organization_id,o.project_id)
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.id)=(w.organization_id,w.project_id,w.task_id)
                JOIN agents.worker_definition_versions definition ON definition.id=w.worker_definition_version_id
                JOIN execution.readiness_evaluations evaluation ON (evaluation.worker_run_id,evaluation.id)=(w.id,a.evaluation_id)
                JOIN execution.readiness_dispatch_leases l ON (l.worker_run_id,l.evaluation_id)=(w.id,a.evaluation_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,a.grant_id)
                WHERE a.id=dispatch_ref AND o.id=operation_ref AND parent.workflow_run_id=workflow_run_ref
                  AND parent.workflow_id='operation-'||o.id::text AND parent.namespace=namespace_ref
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
                  AND parent.task_queue='ai-res-manager' AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions) AND o.operation_type='PLAN_EXECUTION'
                  AND o.status='RUNNING' AND w.status IN ('WAITING_FOR_GATE','FAILED','TIMED_OUT','CANCELLED')
                  AND w.started_with_readiness_evaluation_id IS NULL
                  AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts r WHERE r.assignment_id=a.id)
                  AND CASE WHEN invalidated THEN
                      w.status IN ('FAILED','TIMED_OUT','CANCELLED')
                      OR g.revoked_at IS NOT NULL OR g.expires_at<=clock_timestamp() OR l.expires_at<=clock_timestamp()
                      OR task.row_version>evaluation.task_version OR definition.status IN ('DEPRECATED','RETIRED')
                      OR EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                 WHERE newer.worker_run_id=w.id AND newer.evaluation_number>evaluation.evaluation_number)
                  ELSE platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,w.id,a.evaluation_id,a.grant_id,
                      parent.namespace,'worker-run-'||w.id::text) END
            )
        $body$;

        CREATE FUNCTION platform.stage_plan_dispatch_wake(dispatch_ref uuid, invalidated boolean)
        RETURNS TABLE(event_id uuid,operation_id uuid,workflow_run_id uuid,namespace text,delivered boolean)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        BEGIN
            SELECT p.operation_id,p.workflow_run_id,p.namespace INTO operation_id,workflow_run_id,namespace
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            WHERE a.id=dispatch_ref AND p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
            FOR UPDATE OF a;
            IF NOT FOUND OR invalidated IS NULL OR NOT platform.plan_dispatch_wake_eligible(
                dispatch_ref,operation_id,workflow_run_id,namespace,invalidated
            ) THEN
                RETURN;
            END IF;

            INSERT INTO platform.plan_dispatch_wakes(dispatch_id,invalidate) VALUES (dispatch_ref,invalidated)
                ON CONFLICT (dispatch_id,invalidate) DO NOTHING;
            SELECT wake.id,wake.delivered_at IS NOT NULL INTO event_id,delivered FROM platform.plan_dispatch_wakes wake
            WHERE wake.dispatch_id=dispatch_ref AND wake.invalidate=invalidated;
            RETURN NEXT;
        END
        $body$;

        CREATE FUNCTION platform.pending_plan_dispatch_wakes(after_ref uuid, page_size integer, namespace_ref text)
        RETURNS TABLE(dispatch_id uuid,invalidate boolean)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT a.id,kind.invalidate FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            CROSS JOIN (VALUES (true),(false)) AS kind(invalidate)
            WHERE p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
              AND p.namespace=namespace_ref AND (after_ref IS NULL OR a.id>after_ref)
              AND NOT EXISTS (SELECT 1 FROM platform.plan_dispatch_wakes wake
                              WHERE wake.dispatch_id=a.id AND wake.invalidate=kind.invalidate AND wake.delivered_at IS NOT NULL)
              AND platform.plan_dispatch_wake_eligible(a.id,p.operation_id,p.workflow_run_id,p.namespace,kind.invalidate)
            ORDER BY a.id,kind.invalidate
            LIMIT greatest(0,coalesce(page_size,0))
        $body$;

        CREATE FUNCTION platform.record_plan_dispatch_wake_delivered(event_ref uuid)
        RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            UPDATE platform.plan_dispatch_wakes wake SET delivered_at=clock_timestamp()
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            WHERE wake.id=event_ref AND wake.dispatch_id=a.id AND wake.delivered_at IS NULL
              AND p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
        $body$;

        CREATE FUNCTION platform.matches_plan_dispatch_wake(
            event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.plan_dispatch_wakes wake
                WHERE wake.id=event_ref
                  AND invalidated_ref IS NOT DISTINCT FROM (CASE WHEN wake.invalidate THEN wake.dispatch_id ELSE NULL END)
                  AND platform.plan_dispatch_wake_eligible(wake.dispatch_id,operation_ref,workflow_run_ref,namespace_ref,wake.invalidate)
            )
        $body$;
    """)
    for signature in (_STAGE, _SCAN, _DELIVERED, _MATCH, _ELIGIBLE, "platform.keep_plan_dispatch_wake_identity()"):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
    for signature in (_STAGE, _SCAN, _DELIVERED):
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_api_group")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_MATCH} TO ai_res_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve staged Plan dispatch wake evidence.")
