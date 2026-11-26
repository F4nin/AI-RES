"""Authorize and acknowledge delivery of one persisted coordination event to Plan v2."""

from alembic import op

revision = "0fb56c040117"
down_revision = "db69ac7e0116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.platform_auth_events
            DROP CONSTRAINT ck_platform_auth_reason,
            ADD CONSTRAINT ck_platform_auth_reason CHECK ((
                (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
                OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                    'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                    'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY','AUTHORIZE_PLAN_DISPATCH_WAKE',
                    'AUTHORIZE_PLAN_COORDINATION_NOTICE'))
                OR (action='AUTHORIZE_ASSIGNED_DELIVERY' AND reason IN ('AUTHORIZED','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED'))
            ) IS TRUE);
        ALTER POLICY p_platform_auth_events_insert ON platform.platform_auth_events WITH CHECK ((
            (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
            OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY','AUTHORIZE_PLAN_DISPATCH_WAKE',
                    'AUTHORIZE_PLAN_COORDINATION_NOTICE'))
        ) IS TRUE);


        CREATE FUNCTION platform.matches_plan_coordination_notice(
            event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text
        ) RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                JOIN audit.outbox_events event ON (event.organization_id,event.project_id,event.event_id,event.aggregate_id)=
                    (r.organization_id,r.project_id,r.requested_event_id,r.requested_event_id)
                JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id,w.task_id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.task_id)
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
                JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id)=
                    (o.organization_id,o.project_id,o.id)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
                WHERE (r.requested_event_id,o.id,p.workflow_run_id,p.namespace)=(event_ref,operation_ref,workflow_run_ref,namespace_ref)
                  AND (event.destination,event.aggregate_type,event.event_type,event.schema_version,event.aggregate_sequence)=
                      ('aires.project.events','WORKER_COORDINATION_REQUEST','worker.coordination.requested',1,1)
                  AND r.status='REQUESTED' AND w.status='RUNNING' AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
                  AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND p.workflow_id='operation-'||operation_ref::text
                  AND (p.workflow_type,p.workflow_contract_version,p.task_queue)=('PlanExecutionWorkflow',2,'ai-res-manager')
                  AND p.start_admitted AND p.revoked_at IS NULL
                  AND ARRAY['manager.read_coordination_request','manager.record_coordination_decision']::text[] <@ p.allowed_actions
                  AND NOT EXISTS (
                      SELECT 1 FROM agents.worker_coordination_manager_decisions d
                      WHERE (d.organization_id,d.project_id,d.source_worker_run_id,d.request_id)=
                            (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                  )
            );
        $body$;
        REVOKE ALL ON FUNCTION platform.matches_plan_coordination_notice(uuid,uuid,uuid,text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION platform.matches_plan_coordination_notice(uuid,uuid,uuid,text) TO ai_res_platform_api_group;

        CREATE TABLE platform.plan_coordination_deliveries (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            event_id uuid NOT NULL REFERENCES agents.worker_coordination_requests(requested_event_id) ON DELETE RESTRICT,
            assignment_id uuid NOT NULL REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT,
            workflow_run_id uuid NOT NULL,
            acknowledged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (organization_id,project_id,event_id,assignment_id,workflow_run_id)
        );
        ALTER TABLE platform.plan_coordination_deliveries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE platform.plan_coordination_deliveries FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_plan_coordination_delivery_api ON platform.plan_coordination_deliveries TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
               AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
               AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_plan_coordination_delivery_owner ON platform.plan_coordination_deliveries TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT,INSERT ON platform.plan_coordination_deliveries TO ai_res_api_group;
        CREATE FUNCTION platform.check_plan_coordination_delivery_target() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests request
                JOIN agents.worker_runs worker ON (worker.organization_id,worker.project_id,worker.id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id)
                JOIN platform.operation_execution_assignments assignment
                  ON (assignment.organization_id,assignment.project_id,assignment.operation_id)=
                     (worker.organization_id,worker.project_id,worker.operation_id)
                WHERE (request.organization_id,request.project_id,request.requested_event_id,assignment.id,assignment.workflow_run_id)=
                      (NEW.organization_id,NEW.project_id,NEW.event_id,NEW.assignment_id,NEW.workflow_run_id)
                  AND (assignment.workflow_type,assignment.workflow_contract_version)=('PlanExecutionWorkflow',2)
            ) THEN
                RAISE EXCEPTION 'Coordination acknowledgement requires the exact source event and target Run'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION platform.check_plan_coordination_delivery_target() FROM PUBLIC;
        CREATE TRIGGER trg_plan_coordination_delivery_target BEFORE INSERT ON platform.plan_coordination_deliveries
            FOR EACH ROW EXECUTE FUNCTION platform.check_plan_coordination_delivery_target();
        CREATE TRIGGER trg_plan_coordination_delivery_immutable BEFORE UPDATE OR DELETE ON platform.plan_coordination_deliveries
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_plan_coordination_delivery_no_truncate BEFORE TRUNCATE ON platform.plan_coordination_deliveries
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve coordination delivery evidence.")
