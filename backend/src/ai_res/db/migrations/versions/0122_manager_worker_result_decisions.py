"""Persist assigned Manager review decisions under owner-approved NCP-30."""

from alembic import op

revision = "5bfa264c0122"
down_revision = "4ae9153b0121"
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
                    'manager.read_worker_result_review','manager.record_worker_result_review']::text[]
                    AND (workflow_contract_version=2 OR NOT (allowed_actions && ARRAY[
                        'plan.read_worker_dispatch','manager.read_coordination_request','manager.record_coordination_decision',
                        'plan.record_worker_readiness','manager.read_worker_result_review','manager.record_worker_result_review']::text[]))
                ELSE allowed_actions <@ ARRAY[
                    'operation.acknowledge_start','operation.record_failure','operation.confirm_cancellation']::text[]
            END
        );

        CREATE TABLE governance.manager_worker_result_decisions (
            id uuid NOT NULL,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            operation_id uuid NOT NULL,
            assignment_id uuid NOT NULL REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT,
            workflow_run_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            worker_result_id uuid NOT NULL,
            context_package_version_id uuid NOT NULL,
            qa_review_id uuid REFERENCES governance.worker_result_reviews(id) ON DELETE RESTRICT,
            expected_worker_run_version bigint NOT NULL CHECK (expected_worker_run_version>0),
            input_hash bytea NOT NULL CHECK (octet_length(input_hash)=32),
            decision jsonb NOT NULL CHECK (jsonb_typeof(decision)='object'),
            command_hash bytea NOT NULL CHECK (octet_length(command_hash)=32),
            verification_id uuid NOT NULL REFERENCES governance.worker_result_verifications(id) ON DELETE RESTRICT,
            verification_status text NOT NULL CHECK (verification_status IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS','DISPUTED','UNVERIFIED')),
            qa_outcome text CHECK (qa_outcome IN ('PASS','FAIL','NEEDS_CLARIFICATION','UNABLE_TO_VERIFY')),
            human_approval_required boolean NOT NULL,
            escalation_required boolean NOT NULL,
            policy_version text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT pk_manager_worker_result_decisions PRIMARY KEY (organization_id,project_id,id),
            CONSTRAINT uq_manager_worker_result_decision_input UNIQUE (organization_id,project_id,worker_run_id,input_hash),
            FOREIGN KEY (organization_id,project_id,operation_id) REFERENCES operations.operations(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,worker_run_id) REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (worker_run_id,worker_result_id) REFERENCES agents.worker_results(worker_run_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,context_package_version_id)
                REFERENCES context.context_package_versions(organization_id,project_id,id) ON DELETE RESTRICT,
            CHECK ((decision->>'decisionId'=id::text AND decision->>'outcome' IN
                ('ACCEPT_FOR_ORCHESTRATION','REQUIRE_REWORK','ESCALATE')) IS TRUE)
        );
        CREATE INDEX ix_manager_worker_result_decisions_operation ON governance.manager_worker_result_decisions(operation_id,recorded_at,id);
        CREATE INDEX ix_manager_worker_result_decisions_assignment ON governance.manager_worker_result_decisions(assignment_id);
        CREATE INDEX ix_manager_worker_result_decisions_verification ON governance.manager_worker_result_decisions(verification_id);
        ALTER TABLE governance.manager_worker_result_decisions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE governance.manager_worker_result_decisions FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_manager_worker_result_decisions_api ON governance.manager_worker_result_decisions TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid)
            WITH CHECK (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
                AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_manager_worker_result_decisions_owner ON governance.manager_worker_result_decisions TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT,INSERT ON governance.manager_worker_result_decisions TO ai_res_api_group;
        CREATE TRIGGER trg_manager_worker_result_decisions_immutable BEFORE UPDATE OR DELETE ON governance.manager_worker_result_decisions
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_manager_worker_result_decisions_no_truncate BEFORE TRUNCATE ON governance.manager_worker_result_decisions
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION governance.check_manager_worker_result_decision() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $body$
        BEGIN
            PERFORM 1 FROM platform.operation_execution_assignments p
            JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id,w.id)=
                (p.organization_id,p.project_id,p.operation_id,NEW.worker_run_id)
            JOIN governance.worker_result_verifications v ON (v.organization_id,v.project_id,v.source_worker_run_id,v.source_result_id,v.id)=
                (w.organization_id,w.project_id,w.id,NEW.worker_result_id,NEW.verification_id)
            WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.workflow_run_id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.assignment_id,NEW.workflow_run_id)
              AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
              AND p.start_admitted AND p.revoked_at IS NULL
              AND 'manager.record_worker_result_review'=ANY(p.allowed_actions)
              AND w.context_package_version_id=NEW.context_package_version_id
              AND w.row_version=NEW.expected_worker_run_version
              AND ROW(v.review_id,v.verification_status,v.qa_outcome,v.human_approval_required,v.escalation_required)
                  IS NOT DISTINCT FROM ROW(NEW.qa_review_id,NEW.verification_status,NEW.qa_outcome,NEW.human_approval_required,NEW.escalation_required)
            FOR SHARE OF p,w;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Manager result review must match its exact assignment and verification'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION governance.check_manager_worker_result_decision() FROM PUBLIC;
        CREATE TRIGGER trg_manager_worker_result_decisions_binding BEFORE INSERT ON governance.manager_worker_result_decisions
            FOR EACH ROW EXECUTE FUNCTION governance.check_manager_worker_result_decision();
    """)


def downgrade() -> None:
    raise NotImplementedError("Preserve Manager review history with a reviewed forward-fix.")
