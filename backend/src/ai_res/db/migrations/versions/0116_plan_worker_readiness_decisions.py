"""Store exact append-only Manager readiness decisions for assigned Plan v2."""

from alembic import op

revision = "db69ac7e0116"
down_revision = "d752a8e30115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.operation_execution_assignments
        DROP CONSTRAINT ck_operation_assignment_actions,
        ADD CONSTRAINT ck_operation_assignment_actions CHECK (
            cardinality(allowed_actions)>0 AND array_position(allowed_actions,NULL) IS NULL
            AND CASE workflow_type
                WHEN 'ManagerIntakeWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'manager.read_input','manager.record_draft']::text[]
                WHEN 'PlanExecutionWorkflow' THEN allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation',
                    'plan.materialize_tasks','plan.read_worker_dispatch','manager.read_coordination_request',
                    'manager.record_coordination_decision','plan.record_worker_readiness']::text[]
                    AND (workflow_contract_version=2 OR NOT (allowed_actions && ARRAY[
                        'plan.read_worker_dispatch','manager.read_coordination_request','manager.record_coordination_decision',
                        'plan.record_worker_readiness']::text[]))
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        );

        CREATE TABLE governance.plan_worker_readiness_decisions (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            id uuid NOT NULL,
            operation_id uuid NOT NULL,
            assignment_id uuid NOT NULL REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT,
            workflow_run_id uuid NOT NULL,
            plan_item_id uuid NOT NULL,
            ordinal bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            decision jsonb NOT NULL,
            policy_version text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (organization_id,project_id,id),
            FOREIGN KEY (organization_id,project_id,operation_id)
                REFERENCES operations.operations(organization_id,project_id,id) ON DELETE RESTRICT,
            CHECK ((jsonb_typeof(decision)='object'
                AND decision->>'decisionId'=id::text AND decision->>'planItemId'=plan_item_id::text
                AND decision->>'outcome' IN ('READY','NEEDS_CLARIFICATION','NOT_READY')) IS TRUE)
        );
        CREATE INDEX ix_plan_worker_readiness_latest ON governance.plan_worker_readiness_decisions
            (organization_id,project_id,assignment_id,workflow_run_id,plan_item_id,ordinal DESC);
        ALTER TABLE governance.plan_worker_readiness_decisions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.plan_worker_readiness_decisions FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_tenant_api ON governance.plan_worker_readiness_decisions FOR ALL TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
               AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
               AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_owner_migration ON governance.plan_worker_readiness_decisions FOR ALL TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT,INSERT ON governance.plan_worker_readiness_decisions TO ai_res_api_group;
        CREATE FUNCTION governance.check_plan_worker_readiness_assignment() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM platform.operation_execution_assignments assignment
            WHERE (assignment.organization_id,assignment.project_id,assignment.operation_id,assignment.id,assignment.workflow_run_id)=
                  (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.assignment_id,NEW.workflow_run_id)
              AND assignment.workflow_type='PlanExecutionWorkflow' AND assignment.workflow_contract_version=2
              AND assignment.start_admitted AND assignment.revoked_at IS NULL
              AND 'plan.record_worker_readiness'=ANY(assignment.allowed_actions)
            FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Manager readiness requires its exact Plan v2 assignment'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.check_plan_worker_readiness_assignment() FROM PUBLIC;
        CREATE TRIGGER trg_plan_worker_readiness_assignment BEFORE INSERT ON governance.plan_worker_readiness_decisions
            FOR EACH ROW EXECUTE FUNCTION governance.check_plan_worker_readiness_assignment();
        CREATE TRIGGER trg_plan_worker_readiness_immutable BEFORE UPDATE OR DELETE ON governance.plan_worker_readiness_decisions
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_plan_worker_readiness_no_truncate BEFORE TRUNCATE ON governance.plan_worker_readiness_decisions
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Manager readiness decisions.")
