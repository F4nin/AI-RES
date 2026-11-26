"""Count outstanding coordination consistently in Backend and DOC-088.

Revision ID: 91f29b6e0092
Revises: 6a531deb0091
"""

from alembic import op

revision = "91f29b6e0092"
down_revision = "6a531deb0091"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION agents.count_outstanding_worker_coordination(
            org_ref uuid, project_ref uuid, source_run_ref uuid, excluded_request_ref uuid
        ) RETURNS bigint
        LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $body$
            SELECT count(*) FROM agents.worker_coordination_requests r
            LEFT JOIN agents.worker_coordination_manager_decisions m
                ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
            LEFT JOIN agents.worker_coordination_policy_decisions p
                ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
            WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(org_ref,project_ref,source_run_ref)
              AND r.id IS DISTINCT FROM excluded_request_ref
              AND m.outcome IS DISTINCT FROM 'REJECT' AND p.effect IS DISTINCT FROM 'DENY'
              AND NOT EXISTS (
                  SELECT 1 FROM agents.worker_coordination_executions binding
                  JOIN agents.worker_runs child
                    ON (child.organization_id,child.project_id,child.id,child.started_with_readiness_evaluation_id)=
                       (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id)
                  JOIN agents.worker_run_events accepted
                    ON (accepted.worker_run_id,accepted.aggregate_sequence,accepted.aggregate_version)=
                       (child.id,child.last_event_sequence,child.row_version)
                  JOIN agents.worker_results result
                    ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                       (child.organization_id,child.project_id,child.id,child.output_contract_version)
                  WHERE (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id)=
                        (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                    AND child.status='COMPLETED' AND binding.policy_effect='ALLOW'
                    AND (accepted.event_type,accepted.schema_version,accepted.to_status)=('worker_run.completed',1,'COMPLETED')
                    -- A 0091 marker also exists on valid PARTIAL; only a confirmed successful result releases the slot.
                    AND accepted.coordination_completion_event_id IS NOT NULL
                    AND (child.result_ref->>'id',accepted.data->>'resultRef',result.payload->>'resultStatus')=
                        (result.id::text,result.id::text,'COMPLETED')
              );
        $body$;
        REVOKE ALL ON FUNCTION agents.count_outstanding_worker_coordination(uuid,uuid,uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION agents.count_outstanding_worker_coordination(uuid,uuid,uuid,uuid) TO ai_res_api_group;
    """)
    # Replace only the reviewed count expression. The 0089 protected entry keeps its signature,
    # exact grants, locking and intake checks. A missing or changed count expression aborts the migration.
    op.execute("""
        DO $migration$
        DECLARE
            target regprocedure := ('platform.store_worker_coordination_notice(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,'
                'jsonb,text,text,text,uuid,integer,integer,interval,text,timestamptz)')::regprocedure;
            original text := pg_get_functiondef(target);
            previous_block text := $previous$(
                SELECT count(*) FROM agents.worker_coordination_requests r
                LEFT JOIN agents.worker_coordination_manager_decisions m
                    ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                LEFT JOIN agents.worker_coordination_policy_decisions p
                    ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(binding.organization_id,binding.project_id,worker_run_ref)
                  AND m.outcome IS DISTINCT FROM 'REJECT' AND p.effect IS DISTINCT FROM 'DENY'
            )>=max_outstanding$previous$;
            replacement text := $updated$agents.count_outstanding_worker_coordination(
                binding.organization_id,binding.project_id,worker_run_ref,NULL
            )>=max_outstanding$updated$;
            updated text := replace(original,previous_block,replacement);
            before_configuration record;
            after_configuration record;
        BEGIN
            IF original IS NULL OR strpos(original,replacement)>0
                OR length(original)-length(replace(original,previous_block,''))<>length(previous_block) THEN
                RAISE EXCEPTION 'Unexpected coordination Notice quota definition';
            END IF;
            SELECT proowner,proacl,prosecdef,proconfig,provolatile INTO STRICT before_configuration FROM pg_proc WHERE oid=target;
            EXECUTE updated;
            SELECT proowner,proacl,prosecdef,proconfig,provolatile INTO STRICT after_configuration FROM pg_proc WHERE oid=target;
            IF before_configuration IS DISTINCT FROM after_configuration THEN
                RAISE EXCEPTION 'Coordination Notice authority changed during quota migration';
            END IF;
        END $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the shared coordination quota semantics.")
