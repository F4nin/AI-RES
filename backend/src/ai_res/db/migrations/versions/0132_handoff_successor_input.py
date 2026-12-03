"""Resume a confirmed HANDOFF with the successor's own Worker authority."""

from alembic import op

revision = "bb3fd0660132"
down_revision = "f4d6f0510131"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.matches_handoff_transfer(
            assignment_ref uuid, org_ref uuid, project_ref uuid, child_ref uuid, evaluation_ref uuid, grant_ref uuid
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_executions b
                JOIN agents.worker_coordination_requests request
                  ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                     (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
                JOIN agents.worker_coordination_manager_decisions decision
                  ON (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,decision.id)=
                     (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id,b.manager_decision_id)
                JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                    (b.organization_id,b.project_id,b.parent_worker_run_id)
                JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                    (b.organization_id,b.project_id,b.child_worker_run_id)
                JOIN execution.worker_run_grants source_grant ON
                    (source_grant.organization_id,source_grant.project_id,source_grant.worker_run_id,source_grant.id)=
                    (source.organization_id,source.project_id,source.id,request.source_grant_id)
                JOIN platform.worker_dispatch_assignments dispatch ON
                    (dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)=
                    (child.id,b.child_evaluation_id,b.child_grant_id)
                JOIN platform.operation_execution_assignments parent
                  ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
                     (child.organization_id,child.project_id,child.operation_id,dispatch.operation_assignment_id)
                JOIN agents.worker_run_events cancelled ON cancelled.worker_run_id=source.id
                    AND cancelled.event_type='worker_run.cancel_requested' AND cancelled.reason_code='HANDOFF_SUCCESSOR_STARTED'
                    AND (cancelled.from_status,cancelled.to_status)=('RUNNING','CANCEL_REQUESTED')
                    AND cancelled.data->>'requestedBy'=parent.id::text
                    AND cancelled.data->>'cancelReasonCode'='HANDOFF_SUCCESSOR_STARTED'
                JOIN agents.worker_run_events started ON (started.event_id,started.worker_run_id)=(cancelled.causation_id,child.id)
                    AND started.event_type='worker_run.started' AND (started.from_status,started.to_status)=('WAITING_FOR_GATE','RUNNING')
                    AND started.correlation_id=cancelled.correlation_id
                    AND (started.data->>'workflowId',started.data->>'workflowRunId')=(parent.workflow_id,parent.workflow_run_id::text)
                    AND started.data->>'startedWithReadinessEvaluationId'=b.child_evaluation_id::text
                WHERE (dispatch.id,b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)=
                      (assignment_ref,org_ref,project_ref,child_ref,evaluation_ref,grant_ref)
                  AND (b.run_purpose,request.request_type,decision.outcome)=('HANDOFF','HANDOFF','APPROVE')
                  AND (b.handoff_disposition_ref,decision.handoff_disposition_ref,decision.manager_id)=(decision.id,decision.id,parent.id)
                  AND (source.operation_id,source.task_id)=(child.operation_id,child.task_id)
                  AND (child.workflow_id,child.workflow_run_id)=(parent.workflow_id,parent.workflow_run_id::text)
                  AND child.status IN ('RUNNING','RESULT_SUBMITTED') AND child.started_with_readiness_evaluation_id=evaluation_ref
                  AND source_grant.revoked_at IS NOT NULL
            )
        $body$;
        REVOKE ALL ON FUNCTION execution.matches_handoff_transfer(uuid,uuid,uuid,uuid,uuid,uuid) FROM PUBLIC;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.lock_coordination_input_source(
            assignment_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $body$
        DECLARE
            source record;
        BEGIN
            SELECT source_run.id AS run_id,source_run.operation_id,source_run.task_id,
                   source_run.worker_definition_version_id,r.source_grant_id,m.manager_id
            INTO source
            FROM platform.worker_dispatch_assignments a
            JOIN agents.worker_coordination_executions b ON (b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)=
                (a.worker_run_id,a.evaluation_id,a.grant_id)
            JOIN agents.worker_coordination_requests r
              ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                 (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
            JOIN agents.worker_coordination_manager_decisions m ON m.id=b.manager_decision_id
            JOIN agents.worker_runs source_run ON source_run.id=b.parent_worker_run_id
            WHERE (a.id,a.worker_run_id,a.evaluation_id,a.grant_id)=(assignment_ref,worker_run_ref,evaluation_ref,grant_ref)
              AND b.run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK');
            IF NOT FOUND THEN RETURN true; END IF;

            -- Some budget/read callers already hold child locks. Refuse
            -- contention without waiting in the inverse cross-Operation order.
            PERFORM 1 FROM platform.operation_execution_assignments p WHERE p.id=source.manager_id FOR SHARE NOWAIT;
            IF NOT FOUND THEN RETURN false; END IF;
            PERFORM 1 FROM operations.operations o WHERE o.id=source.operation_id FOR SHARE NOWAIT;
            IF NOT FOUND THEN RETURN false; END IF;
            IF NOT pg_try_advisory_xact_lock_shared(
                hashtextextended('ai_res.worker_definition_lifecycle:'||source.worker_definition_version_id::text,0)
            ) THEN RETURN false; END IF;
            PERFORM 1 FROM agents.worker_runs w
            JOIN work.tasks t ON (t.id,t.organization_id,t.project_id,t.operation_id)=(w.task_id,w.organization_id,w.project_id,w.operation_id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,source.source_grant_id)
            WHERE (w.id,w.operation_id,w.task_id,w.worker_definition_version_id)=
                (source.run_id,source.operation_id,source.task_id,source.worker_definition_version_id)
            FOR SHARE OF w,t,g NOWAIT;
            RETURN FOUND;
        EXCEPTION WHEN lock_not_available THEN
            RETURN false;
        END $body$;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.read_admitted_worker_input(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (envelope jsonb, result_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            binding record;
            context_ref uuid;
        BEGIN
            SELECT current_scope.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN; END IF;
            IF NOT execution.lock_coordination_input_source(assignment_ref,worker_run_ref,evaluation_ref,grant_ref)
            THEN RETURN; END IF;

            SELECT facts.context_version_id INTO context_ref FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            ) facts;
            IF NOT FOUND OR credential_expires<=clock_timestamp() THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.worker_envelope,binding.result_id
            FROM execution.worker_result_input_scopes admitted
            WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                   admitted.assignment_id,admitted.context_version_id)=
                  (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,assignment_ref,context_ref)
              AND admitted.worker_envelope IS NOT NULL AND admitted.qa_review_id IS NULL
              AND (
                (admitted.worker_envelope->>'runPurpose'='PRIMARY' AND execution.matches_primary_worker_lineage(
                    admitted.organization_id,admitted.project_id,admitted.worker_run_id,
                    (admitted.worker_envelope->>'parentWorkerRunId')::uuid)
                )
                OR EXISTS (
                    SELECT 1 FROM agents.worker_coordination_executions b
                    JOIN platform.worker_dispatch_assignments a ON (a.id,a.worker_run_id,a.evaluation_id,a.grant_id)=
                        (assignment_ref,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)
                    JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                    WHERE (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)=
                          (admitted.organization_id,admitted.project_id,worker_run_ref,evaluation_ref,grant_ref)
                      AND (b.run_purpose,b.parent_worker_run_id::text,b.coordination_request_id::text)=
                          (admitted.worker_envelope->>'runPurpose',admitted.worker_envelope->>'parentWorkerRunId',
                           admitted.worker_envelope->>'coordinationRequestId')
                      AND CASE WHEN b.run_purpose='HANDOFF' THEN execution.matches_handoff_transfer(
                          a.id,b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id
                      ) ELSE execution.matches_coordination_dispatch_scope(
                          b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_lease_id,
                          b.child_grant_id,b.child_grant_scope_hash,p.namespace
                      ) END
                )
              );
        END $body$;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION platform.read_worker_primary_delivery(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, profile_ref uuid,
            profile_version_ref integer, output_limit integer, call_timeout double precision
        ) RETURNS TABLE (envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text,
                         budget_profile_version text, grant_scope_hash text, valid_until timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            admitted record;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN RETURN; END IF;
            SELECT input.* INTO admitted FROM platform.read_admitted_worker_input(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) input;
            IF NOT FOUND OR NOT (admitted.envelope->>'runPurpose' IN ('PRIMARY','CONSULTATION','DELEGATED_SUBTASK','HANDOFF')) IS TRUE
            THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.envelope,admitted.result_id,g.scope_snapshot->>'modelProfileId',
                g.scope_snapshot->>'classification',g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                encode(g.scope_hash,'hex'),least(g.expires_at,w.deadline_at,p.deprecated_at,coordination.valid_until)
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,grant_ref)
            -- The second pass reads the live profile without locking it, as in the QA reader.
            LEFT JOIN platform.model_profiles p ON (p.id,p.profile_version)=(profile_ref,profile_version_ref)
              AND p.id::text=g.scope_snapshot->>'modelProfileId'
            LEFT JOIN agents.worker_coordination_executions b
              ON (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id,b.child_grant_scope_hash)=
                 (w.organization_id,w.project_id,w.id,evaluation_ref,g.id,g.scope_hash)
            LEFT JOIN agents.worker_coordination_requests request
              ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                 (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
            LEFT JOIN agents.worker_runs source ON source.id=b.parent_worker_run_id
            LEFT JOIN execution.worker_run_grants source_grant ON source_grant.id=request.source_grant_id
            CROSS JOIN LATERAL (SELECT CASE WHEN b.run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK')
                THEN least(b.policy_expires_at,source.deadline_at,source_grant.expires_at) END AS valid_until) coordination
            WHERE (w.id,w.operation_id,w.started_with_readiness_evaluation_id)=(worker_run_ref,operation_ref,evaluation_ref)
              AND (admitted.envelope->>'runPurpose' IN ('PRIMARY','HANDOFF') OR (
                  b.child_worker_run_id IS NOT NULL
                  AND coordination.valid_until>clock_timestamp()
                  AND execution.matches_coordination_dispatch_scope(
                      b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_lease_id,
                      b.child_grant_id,b.child_grant_scope_hash,(
                          SELECT parent.namespace FROM platform.worker_dispatch_assignments dispatch
                          JOIN platform.operation_execution_assignments parent ON parent.id=dispatch.operation_assignment_id
                          WHERE dispatch.id=assignment_ref
                      )
                  )
              ))

              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND credential_expires>clock_timestamp()
              AND (
                (profile_ref IS NULL AND profile_version_ref IS NULL AND output_limit IS NULL AND call_timeout IS NULL)
                OR (
                    p.status='APPROVED' AND p.approved_at<=clock_timestamp()
                    AND p.egress=g.scope_snapshot->>'egressPolicy' AND (g.scope_snapshot->>'classification')=ANY(p.data_classifications)
                    AND 'CHAT'=ANY(p.capabilities) AND output_limit BETWEEN 1 AND p.max_output_tokens
                    AND call_timeout>0 AND call_timeout<'Infinity'::double precision AND call_timeout<=p.timeout_seconds
                    AND call_timeout<=extract(epoch FROM (least(g.expires_at,w.deadline_at,credential_expires,p.deprecated_at,
                                                 coordination.valid_until)-clock_timestamp()))
                )
              );
        END $body$;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.read_assigned_worker_budget_input(
            purpose text, assignment_ref uuid, operation_ref uuid, worker_run_ref uuid,
            evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (envelope jsonb, valid_until timestamptz, grant_scope_hash text,
                         model_profile_ref text, classification text, egress_policy text, budget_profile_version text)
        LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $body$
        BEGIN
            IF purpose='INDEPENDENT_QA' THEN
                RETURN QUERY SELECT input.envelope,input.valid_until,input.grant_scope_hash,
                    input.model_profile_ref,input.classification,input.egress_policy,input.budget_profile_version
                FROM platform.read_worker_qa_delivery(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) input;
            ELSIF purpose IN ('PRIMARY','CONSULTATION','DELEGATED_SUBTASK','HANDOFF') THEN
                RETURN QUERY SELECT input.envelope,input.valid_until,input.grant_scope_hash,
                    input.model_profile_ref,input.classification,input.egress_policy,input.budget_profile_version
                FROM platform.read_worker_primary_delivery(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,NULL,NULL,NULL,NULL
                ) input
                WHERE input.envelope->>'runPurpose'=purpose AND input.envelope->'allowedTools'='[]'::jsonb;
            END IF;
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve assigned HANDOFF successor authority.")
