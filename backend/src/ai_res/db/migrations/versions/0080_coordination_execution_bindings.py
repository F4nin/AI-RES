"""Bind an exact policy-approved coordination request to one prepared WorkerRun.

Revision ID: 87c21d540080
Revises: 6d27e8cab079
"""

from alembic import op

revision = "87c21d540080"
down_revision = "6d27e8cab079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_coordination_requests ADD CONSTRAINT uq_coordination_request_execution_purpose
            UNIQUE (organization_id,project_id,source_worker_run_id,id,request_type);
        ALTER TABLE agents.worker_coordination_manager_decisions
            ADD COLUMN approved_child_run_id uuid,
            ADD COLUMN handoff_disposition_ref uuid,
            ADD CONSTRAINT fk_coordination_manager_approved_child
                FOREIGN KEY (organization_id,project_id,approved_child_run_id)
                    REFERENCES agents.worker_runs(organization_id,project_id,id),
            ADD CONSTRAINT uq_coordination_manager_execution_child
                UNIQUE (organization_id,project_id,source_worker_run_id,request_id,id,approved_child_run_id);
        ALTER TABLE agents.worker_coordination_policy_decisions ADD CONSTRAINT uq_coordination_execution_policy
            UNIQUE (organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,effect);
        ALTER TABLE execution.readiness_dispatch_leases ADD CONSTRAINT uq_coordination_exact_dispatch_lease
            UNIQUE (worker_run_id,evaluation_id,id);

        CREATE TABLE agents.worker_coordination_executions (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            parent_worker_run_id uuid NOT NULL,
            coordination_request_id uuid NOT NULL,
            run_purpose text NOT NULL CHECK (run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK')),
            child_worker_run_id uuid NOT NULL UNIQUE,
            child_evaluation_id uuid NOT NULL,
            child_lease_id uuid NOT NULL,
            child_grant_id uuid NOT NULL,
            child_grant_scope_hash bytea NOT NULL CHECK (octet_length(child_grant_scope_hash)=32),
            manager_decision_id uuid NOT NULL,
            policy_decision_id uuid NOT NULL,
            policy_effect text NOT NULL DEFAULT 'ALLOW' CHECK (policy_effect='ALLOW'),
            policy_authority_id uuid NOT NULL UNIQUE,
            authorized_actions text[] NOT NULL CHECK (cardinality(authorized_actions)>0 AND array_position(authorized_actions,NULL) IS NULL),
            authorized_resources text[] NOT NULL CHECK (cardinality(authorized_resources)>0 AND array_position(authorized_resources,NULL) IS NULL),
            policy_expires_at timestamptz NOT NULL,
            handoff_disposition_ref uuid,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (organization_id,project_id,parent_worker_run_id,coordination_request_id),
            CHECK (parent_worker_run_id<>child_worker_run_id),
            CHECK (policy_authority_id<>manager_decision_id AND policy_authority_id<>policy_decision_id),
            CHECK (policy_expires_at>recorded_at),
            CHECK (handoff_disposition_ref IS NULL),
            FOREIGN KEY (organization_id,project_id,parent_worker_run_id,coordination_request_id,run_purpose)
                REFERENCES agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id,request_type),
            FOREIGN KEY (organization_id,project_id,parent_worker_run_id,coordination_request_id,manager_decision_id,child_worker_run_id)
                REFERENCES agents.worker_coordination_manager_decisions
                    (organization_id,project_id,source_worker_run_id,request_id,id,approved_child_run_id),
            FOREIGN KEY (organization_id,project_id,parent_worker_run_id,coordination_request_id,policy_decision_id,manager_decision_id,policy_effect)
                REFERENCES agents.worker_coordination_policy_decisions
                    (organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,effect),
            FOREIGN KEY (organization_id,project_id,child_worker_run_id)
                REFERENCES execution.worker_run_budgets(organization_id,project_id,worker_run_id),
            FOREIGN KEY (child_worker_run_id,child_grant_id) REFERENCES execution.worker_run_grants(worker_run_id,id),
            FOREIGN KEY (child_worker_run_id,child_evaluation_id,child_lease_id)
                REFERENCES execution.readiness_dispatch_leases(worker_run_id,evaluation_id,id)
        );
        COMMENT ON COLUMN agents.worker_coordination_executions.policy_authority_id IS
            'Provenance asserted by the trusted application Policy adapter. PostgreSQL verifies scope and live execution facts.';

        ALTER TABLE agents.worker_coordination_executions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agents.worker_coordination_executions FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_coordination_executions_api ON agents.worker_coordination_executions TO ai_res_api_group
            USING (organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
               AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid);
        CREATE POLICY p_worker_coordination_executions_owner ON agents.worker_coordination_executions TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        GRANT SELECT, INSERT ON agents.worker_coordination_executions TO ai_res_api_group;
        CREATE TRIGGER trg_worker_coordination_executions_immutable BEFORE UPDATE OR DELETE ON agents.worker_coordination_executions
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION agents.guard_coordination_execution_facts() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE authority_deadline timestamptz;
        BEGIN
            PERFORM 1 FROM operations.operations o
            WHERE (o.organization_id,o.project_id)=(NEW.organization_id,NEW.project_id)
              AND o.id IN (SELECT w.operation_id FROM agents.worker_runs w
                           WHERE w.id IN (NEW.parent_worker_run_id,NEW.child_worker_run_id))
            ORDER BY o.id FOR SHARE OF o;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || w.worker_definition_version_id::text,0))
            FROM agents.worker_runs w
            WHERE (w.organization_id,w.project_id)=(NEW.organization_id,NEW.project_id)
              AND w.id IN (NEW.parent_worker_run_id,NEW.child_worker_run_id)
            ORDER BY w.worker_definition_version_id;
            PERFORM 1 FROM agents.worker_runs w
            WHERE (w.id,w.organization_id,w.project_id)=(NEW.parent_worker_run_id,NEW.organization_id,NEW.project_id)
            FOR NO KEY UPDATE OF w;
            PERFORM 1 FROM agents.worker_runs w
            WHERE (w.id,w.organization_id,w.project_id)=(NEW.child_worker_run_id,NEW.organization_id,NEW.project_id)
            FOR NO KEY UPDATE OF w;

            SELECT least(sg.expires_at,cg.expires_at,parent.deadline_at,child.deadline_at,lease.expires_at)
            INTO authority_deadline
            FROM agents.worker_coordination_requests request
            JOIN agents.worker_coordination_manager_decisions m ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            JOIN agents.worker_coordination_policy_decisions p ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            JOIN agents.worker_runs parent ON (parent.id,parent.organization_id,parent.project_id)=
                (request.source_worker_run_id,request.organization_id,request.project_id)
            JOIN agents.worker_runs child ON (child.id,child.organization_id,child.project_id)=
                (NEW.child_worker_run_id,request.organization_id,request.project_id)
            JOIN operations.operations so ON (so.id,so.organization_id,so.project_id)=(parent.operation_id,parent.organization_id,parent.project_id)
            JOIN operations.operations co ON (co.id,co.organization_id,co.project_id)=(child.operation_id,child.organization_id,child.project_id)
            JOIN work.tasks st ON (st.id,st.operation_id,st.organization_id,st.project_id)=
                (parent.task_id,parent.operation_id,parent.organization_id,parent.project_id)
            JOIN work.tasks ct ON (ct.id,ct.operation_id,ct.organization_id,ct.project_id)=
                (child.task_id,child.operation_id,child.organization_id,child.project_id)
            JOIN agents.worker_definition_versions sd ON sd.id=parent.worker_definition_version_id
            JOIN agents.worker_definition_versions cd ON cd.id=child.worker_definition_version_id
            JOIN execution.worker_run_grants sg ON (sg.worker_run_id,sg.id)=(parent.id,request.source_grant_id)
            JOIN execution.worker_run_grants cg ON (cg.worker_run_id,cg.id)=(child.id,NEW.child_grant_id)
            JOIN execution.readiness_evaluations se ON (se.worker_run_id,se.id)=(parent.id,parent.started_with_readiness_evaluation_id)
            JOIN execution.readiness_evaluations ce ON (ce.worker_run_id,ce.id)=(child.id,NEW.child_evaluation_id)
            JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id,lease.id,lease.snapshot_hash)=
                (child.id,ce.id,NEW.child_lease_id,ce.snapshot_hash)
            JOIN execution.worker_run_budgets sb ON (sb.worker_run_id,sb.grant_id,sb.budget_profile_version)=(parent.id,sg.id,se.budget_profile_version)
            JOIN execution.worker_run_budgets cb ON (cb.worker_run_id,cb.grant_id,cb.budget_profile_version)=(child.id,cg.id,ce.budget_profile_version)
            WHERE (request.organization_id,request.project_id,request.source_worker_run_id,request.id,request.request_type)=
                  (NEW.organization_id,NEW.project_id,NEW.parent_worker_run_id,NEW.coordination_request_id,NEW.run_purpose)
              AND (m.id,m.approved_child_run_id,p.id,p.manager_decision_id,p.effect,p.policy_version)=
                  (NEW.manager_decision_id,child.id,NEW.policy_decision_id,m.id,'ALLOW',cg.policy_version)
              AND ((NEW.run_purpose='CONSULTATION' AND m.outcome='APPROVE') OR
                   (NEW.run_purpose='DELEGATED_SUBTASK' AND m.outcome='CONVERT_TO_TASK' AND ct.id<>st.id))
              AND so.status='RUNNING' AND co.status='RUNNING'
              AND parent.status='RUNNING' AND parent.started_at IS NOT NULL AND parent.latest_readiness_evaluation_id=se.id
              AND child.status IN ('WAITING_FOR_GATE','QUEUED') AND child.started_at IS NULL
              AND child.started_with_readiness_evaluation_id IS NULL AND child.latest_readiness_evaluation_id=ce.id
              AND child.derived_from_worker_run_id IS NULL AND child.deadline_at IS NOT NULL
              AND (st.id,st.epic_id,ct.epic_id)=(request.task_id,request.epic_id,request.epic_id)
              AND st.status IN ('READY','SCHEDULED','IN_PROGRESS') AND ct.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND child.context_package_version_id<>parent.context_package_version_id
              AND sd.status='ACTIVE' AND cd.status='ACTIVE'
              AND (sd.input_contract_version,sd.output_contract_version)=(parent.input_contract_version,parent.output_contract_version)
              AND (cd.input_contract_version,cd.output_contract_version)=(child.input_contract_version,child.output_contract_version)
              AND (cd.output_schema_id,cd.output_schema_version)=
                  (request.request_payload#>>'{expectedOutputSchema,schemaId}',request.request_payload#>>'{expectedOutputSchema,schemaVersion}')
              AND (se.task_version,se.context_package_version_id,se.worker_definition_version_id,se.output_contract_version)=
                  (st.row_version,parent.context_package_version_id,sd.id,parent.output_contract_version)
              AND (ce.task_version,ce.context_package_version_id,ce.worker_definition_version_id,ce.output_contract_version)=
                  (ct.row_version,child.context_package_version_id,cd.id,child.output_contract_version)
              AND se.evaluation_status='COMPLETED' AND se.gate_outcome='READY'
              AND ce.evaluation_status='COMPLETED' AND ce.gate_outcome='READY' AND ce.output_contract_hash IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM execution.readiness_evaluations newer
                  WHERE (newer.worker_run_id=parent.id AND newer.evaluation_number>se.evaluation_number)
                     OR (newer.worker_run_id=child.id AND newer.evaluation_number>ce.evaluation_number)
              )
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events stale
                              WHERE stale.evaluation_id IN (se.id,ce.id) AND stale.event_type='readiness_evaluation.stale')
              AND (se.policy_engine_version,se.grant_snapshot_ref->>'id',se.grant_snapshot_ref->>'scopeHash')=
                  (sg.policy_version,sg.id::text,encode(sg.scope_hash,'hex'))
              AND (ce.policy_engine_version,ce.grant_snapshot_ref->>'id',ce.grant_snapshot_ref->>'scopeHash')=
                  (cg.policy_version,cg.id::text,encode(cg.scope_hash,'hex'))
              AND sg.revoked_at IS NULL AND cg.revoked_at IS NULL AND sg.scope_snapshot->'actions' ? 'worker_run.store_notice'
              AND cg.scope_hash=NEW.child_grant_scope_hash
              AND cb.max_total_tokens>0 AND cb.max_cost IS NOT NULL AND cb.currency IS NOT NULL
              AND NEW.authorized_actions=ARRAY(
                  SELECT DISTINCT value COLLATE "C" FROM jsonb_array_elements_text(cg.scope_snapshot->'actions') approved(value)
                  ORDER BY value COLLATE "C")
              AND NEW.authorized_resources=ARRAY(
                  SELECT DISTINCT value COLLATE "C" FROM jsonb_array_elements_text(cg.scope_snapshot->'resources') approved(value)
                  ORDER BY value COLLATE "C")
            FOR SHARE OF st,ct,sg,cg;

            NEW.recorded_at := clock_timestamp();
            IF authority_deadline IS NULL OR NEW.policy_expires_at>authority_deadline OR NEW.policy_expires_at<=NEW.recorded_at THEN
                RAISE EXCEPTION 'Coordination execution does not match current Worker, Gate and grant authority'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION agents.guard_coordination_execution_facts() FROM PUBLIC;
        CREATE TRIGGER trg_coordination_execution_facts BEFORE INSERT ON agents.worker_coordination_executions
            FOR EACH ROW EXECUTE FUNCTION agents.guard_coordination_execution_facts();

        CREATE FUNCTION agents.require_coordination_execution_for_allow() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_executions binding
                WHERE (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id,
                       binding.policy_decision_id)=(NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.request_id,NEW.id)
            ) THEN
                RAISE EXCEPTION 'A coordination ALLOW requires an exact execution binding'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION agents.require_coordination_execution_for_allow() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_coordination_allow_requires_execution
            AFTER INSERT ON agents.worker_coordination_policy_decisions DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW WHEN (NEW.effect='ALLOW') EXECUTE FUNCTION agents.require_coordination_execution_for_allow();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve approved coordination execution evidence.")
