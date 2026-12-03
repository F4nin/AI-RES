"""Persist the exact HANDOFF Policy decision while keeping Worker start closed."""

from alembic import op

revision = "f4d6f0510131"
down_revision = "a846d0180130"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agents.worker_coordination_executions
            DROP CONSTRAINT worker_coordination_executions_run_purpose_check,
            DROP CONSTRAINT worker_coordination_executions_handoff_disposition_ref_check,
            ADD CONSTRAINT worker_coordination_executions_run_purpose_check
                CHECK (run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK','HANDOFF')),
            ADD CONSTRAINT worker_coordination_executions_handoff_disposition_ref_check
                CHECK (
                    (run_purpose='HANDOFF' AND handoff_disposition_ref IS NOT NULL AND handoff_disposition_ref=manager_decision_id)
                    OR (run_purpose<>'HANDOFF' AND handoff_disposition_ref IS NULL)
                );
        CREATE OR REPLACE FUNCTION agents.guard_coordination_execution_facts() RETURNS trigger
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
                   (NEW.run_purpose='DELEGATED_SUBTASK' AND m.outcome='CONVERT_TO_TASK' AND ct.id<>st.id) OR
                   (NEW.run_purpose='HANDOFF' AND m.outcome='APPROVE' AND NEW.handoff_disposition_ref=m.handoff_disposition_ref
                       AND parent.operation_id=child.operation_id AND ct.id=st.id AND child.attempt_number>parent.attempt_number
                       AND child.status='WAITING_FOR_GATE'
                       AND ce.ready_snapshot#>>'{snapshot,coordination_run_purpose}'='HANDOFF'
                       AND ce.ready_snapshot#>>'{snapshot,handoff_decision_id}'=m.id::text
                       AND ce.ready_snapshot#>>'{snapshot,runtime_readiness_hash}' ~ '^[0-9a-f]{64}$'
                       AND EXISTS (
                           SELECT 1 FROM platform.operation_execution_assignments assignment
                           JOIN platform.worker_dispatch_assignments dispatch ON
                               (dispatch.operation_assignment_id,dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)=
                               (assignment.id,parent.id,se.id,sg.id)
                           WHERE (assignment.organization_id,assignment.project_id,assignment.operation_id,assignment.id)=
                                 (parent.organization_id,parent.project_id,parent.operation_id,m.manager_id)
                             AND (parent.workflow_id,parent.workflow_run_id)=
                                 (assignment.workflow_id,assignment.workflow_run_id::text)
                             AND assignment.workflow_id='operation-'||parent.operation_id::text
                             AND (assignment.workflow_type,assignment.workflow_contract_version,assignment.task_queue)=
                                 ('PlanExecutionWorkflow',2,'ai-res-manager')
                             AND assignment.start_admitted AND assignment.revoked_at IS NULL
                             AND assignment.allowed_actions @> ARRAY[
                                 'manager.record_coordination_decision','plan.read_worker_readiness_input','plan.record_worker_readiness']
                           FOR SHARE OF assignment NOWAIT
                       )
                       AND NOT EXISTS (
                           SELECT 1 FROM agents.worker_coordination_manager_decisions later
                           JOIN agents.worker_coordination_requests other
                             ON (other.organization_id,other.project_id,other.source_worker_run_id,other.id)=
                                (later.organization_id,later.project_id,later.source_worker_run_id,later.request_id)
                           WHERE (later.organization_id,later.project_id,later.source_worker_run_id)=
                                 (m.organization_id,m.project_id,m.source_worker_run_id)
                             AND later.id<>m.id AND later.decided_at>=m.decided_at
                             AND later.handoff_disposition_ref=later.id AND later.outcome='APPROVE' AND other.request_type='HANDOFF'
                       )))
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

        CREATE OR REPLACE FUNCTION execution.matches_coordination_dispatch_scope(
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
                  AND b.run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK')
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


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve approved HANDOFF execution evidence.")
