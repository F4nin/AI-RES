"""Bind the protected PRIMARY input and replay to the authorized rework lineage."""

from alembic import op

revision = "d752a8e30115"
down_revision = "7dde04ca0114"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The parent decision and derivation are immutable. Read them without
    # introducing a lock on the parent into the child's first-entry path.
    op.execute("""
        CREATE FUNCTION execution.matches_primary_worker_lineage(
            org_ref uuid, project_ref uuid, child_ref uuid, parent_ref uuid
        ) RETURNS boolean
        LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_runs child
                WHERE (child.organization_id,child.project_id,child.id)=(org_ref,project_ref,child_ref)
                  AND (
                      (parent_ref IS NULL AND child.derived_from_worker_run_id IS NULL
                       AND child.derivation_reason IS NULL AND child.attempt_number=1)
                      OR (child.derivation_reason='REWORK' AND child.derived_from_worker_run_id=parent_ref AND EXISTS (
                          SELECT 1 FROM agents.worker_runs parent
                          JOIN agents.worker_run_events decision
                            ON (decision.worker_run_id,decision.event_id,decision.aggregate_sequence,decision.aggregate_version)=
                               (parent.id,child.rework_source_event_id,parent.last_event_sequence,parent.row_version)
                          JOIN agents.worker_run_events derived
                            ON (derived.worker_run_id,derived.aggregate_sequence,derived.causation_id)=
                               (child.id,2,decision.event_id)
                          JOIN work.tasks task
                            ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                               (child.organization_id,child.project_id,child.operation_id,child.task_id)
                          WHERE (parent.organization_id,parent.project_id,parent.id)=(org_ref,project_ref,parent_ref)
                            AND parent.status='REWORK_REQUIRED'
                            AND (decision.event_type,decision.schema_version,decision.to_status)=
                                ('worker_run.rework_required',1,'REWORK_REQUIRED')
                            AND decision.data->'derivedRunRequired'='true'::jsonb
                            AND (derived.event_type,derived.schema_version)=('worker_run.derived',1)
                            AND derived.data=jsonb_build_object(
                                'sourceWorkerRunId',parent.id,'derivedWorkerRunId',child.id,'derivationReason','REWORK')
                            AND ((task.id,task.operation_id)=(parent.task_id,parent.operation_id)
                                 OR task.derived_from_task_id=parent.task_id)
                      ))
                  )
            );
        $body$;
        REVOKE ALL ON FUNCTION execution.matches_primary_worker_lineage(uuid,uuid,uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION execution.matches_primary_worker_lineage(uuid,uuid,uuid,uuid) TO ai_res_api_group;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.check_worker_envelope_coordination() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            binding agents.worker_coordination_executions%ROWTYPE;
            admitted_grant uuid;
        BEGIN
            SELECT * INTO binding
            FROM agents.worker_coordination_executions
            WHERE (organization_id,project_id,child_worker_run_id) =
                  (NEW.organization_id,NEW.project_id,NEW.worker_run_id);
            IF NOT FOUND THEN
                IF NEW.worker_envelope->>'runPurpose'='PRIMARY'
                   AND NEW.worker_envelope->>'coordinationRequestId' IS NULL
                   AND NEW.worker_envelope->>'reviewId' IS NULL
                   AND execution.matches_primary_worker_lineage(
                       NEW.organization_id,NEW.project_id,NEW.worker_run_id,
                       (NEW.worker_envelope->>'parentWorkerRunId')::uuid
                   ) THEN RETURN NEW; END IF;
            ELSE
                SELECT a.grant_id INTO admitted_grant FROM platform.worker_dispatch_assignments a
                WHERE (a.id,a.worker_run_id,a.evaluation_id)=(NEW.assignment_id,NEW.worker_run_id,NEW.evaluation_id);
                IF (binding.child_evaluation_id,binding.child_grant_id,
                    binding.parent_worker_run_id::text,binding.coordination_request_id::text,binding.run_purpose) =
                   (NEW.evaluation_id,admitted_grant,NEW.worker_envelope->>'parentWorkerRunId',
                    NEW.worker_envelope->>'coordinationRequestId',NEW.worker_envelope->>'runPurpose')
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Worker input envelope does not match stored coordination lineage'
                USING ERRCODE='check_violation';
        END
        $body$;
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
              AND (admitted.worker_envelope->>'runPurpose'<>'PRIMARY' OR execution.matches_primary_worker_lineage(
                    admitted.organization_id,admitted.project_id,admitted.worker_run_id,
                    (admitted.worker_envelope->>'parentWorkerRunId')::uuid));
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve authorized rework input.")
