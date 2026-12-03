"""Allow and persist exact assigned QA Result decisions under NCP-33."""

from alembic import op

revision = "b02f86ed0126"
down_revision = "a01e95dc0125"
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
                    'manager.record_coordination_decision','plan.record_worker_readiness',
                    'manager.read_worker_result_review','manager.record_worker_result_review','manager.read_worker_result_receipt','manager.record_qa_result_review']::text[]
                    AND (workflow_contract_version=2 OR NOT (allowed_actions && ARRAY[
                        'plan.read_worker_dispatch','manager.read_coordination_request','manager.record_coordination_decision',
                        'plan.record_worker_readiness','manager.read_worker_result_review','manager.record_worker_result_review','manager.read_worker_result_receipt','manager.record_qa_result_review']::text[]))
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        );
        CREATE TABLE governance.manager_qa_result_decisions (
            id uuid NOT NULL,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            operation_id uuid NOT NULL,
            assignment_id uuid NOT NULL REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT,
            workflow_run_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            worker_result_id uuid NOT NULL,
            review_id uuid NOT NULL REFERENCES governance.worker_result_reviews(id) ON DELETE RESTRICT,
            readiness_evaluation_id uuid NOT NULL,
            context_package_version_id uuid NOT NULL,
            expected_worker_run_version bigint NOT NULL CHECK (expected_worker_run_version>0),
            command_hash bytea NOT NULL CHECK (octet_length(command_hash)=32),
            decision jsonb NOT NULL CHECK ((jsonb_typeof(decision)='object' AND decision->>'decisionId'=id::text
                AND decision->>'outcome' IN ('ACCEPT_FOR_ORCHESTRATION','REQUIRE_REWORK','ESCALATE')) IS TRUE),
            PRIMARY KEY (organization_id,project_id,id),
            UNIQUE (organization_id,project_id,worker_run_id),
            FOREIGN KEY (organization_id,project_id,operation_id) REFERENCES operations.operations(organization_id,project_id,id),
            FOREIGN KEY (organization_id,project_id,worker_run_id) REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (worker_run_id,worker_result_id) REFERENCES agents.worker_results(worker_run_id,id),
            FOREIGN KEY (worker_run_id,readiness_evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id,id),
            FOREIGN KEY (organization_id,project_id,context_package_version_id)
                REFERENCES context.context_package_versions(organization_id,project_id,id)
        );
        ALTER TABLE governance.manager_qa_result_decisions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.manager_qa_result_decisions FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_manager_qa_result_decisions_api ON governance.manager_qa_result_decisions TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_manager_qa_result_decisions_owner ON governance.manager_qa_result_decisions TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT,INSERT ON governance.manager_qa_result_decisions TO ai_res_api_group;
        CREATE TRIGGER trg_manager_qa_result_decisions_immutable BEFORE UPDATE OR DELETE ON governance.manager_qa_result_decisions
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_manager_qa_result_decisions_no_truncate BEFORE TRUNCATE ON governance.manager_qa_result_decisions
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION governance.check_manager_qa_result_decision() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM platform.operation_execution_assignments p
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.operation_id,run.id)=
                (p.organization_id,p.project_id,p.operation_id,NEW.worker_run_id)
            JOIN platform.worker_dispatch_assignments dispatch ON (dispatch.operation_assignment_id,dispatch.worker_run_id,dispatch.evaluation_id)=
                (p.id,run.id,NEW.readiness_evaluation_id)
            JOIN governance.worker_review_findings finding ON (finding.organization_id,finding.project_id,finding.review_id,
                finding.reviewer_worker_run_id,finding.reviewer_result_id,finding.readiness_evaluation_id)=
                (p.organization_id,p.project_id,NEW.review_id,run.id,NEW.worker_result_id,NEW.readiness_evaluation_id)
            WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.workflow_run_id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.assignment_id,NEW.workflow_run_id)
              AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
              AND p.start_admitted AND p.revoked_at IS NULL AND 'manager.record_qa_result_review'=ANY(p.allowed_actions)
              AND run.status='REVIEW_PENDING' AND run.derivation_reason='INDEPENDENT_REVIEW'
              AND (run.started_with_readiness_evaluation_id,run.context_package_version_id,run.row_version)=
                    (NEW.readiness_evaluation_id,NEW.context_package_version_id,NEW.expected_worker_run_version)
              AND run.result_ref->>'id'=NEW.worker_result_id::text
            FOR SHARE OF p,run;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QA result decision must match its exact assignment and finding'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.check_manager_qa_result_decision() FROM PUBLIC;
        CREATE TRIGGER trg_manager_qa_result_decisions_binding BEFORE INSERT ON governance.manager_qa_result_decisions
            FOR EACH ROW EXECUTE FUNCTION governance.check_manager_qa_result_decision();
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve assigned permissions with a reviewed forward-fix.")
