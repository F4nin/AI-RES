"""Fence the combined model budget by the exact live QA Activity and profile.

Revision ID: 14d5a26e0100
Revises: 731ae6b80099
"""
from alembic import op

revision = "14d5a26e0100"
down_revision = "731ae6b80099"
branch_labels = None
depends_on = None

_RESERVE = "execution.reserve_assigned_worker_model_budget(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,uuid,bigint,numeric)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.reserve_assigned_worker_model_budget(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            binding record;
            current_input record;
            profile_ref uuid := (quote->>'profileId')::uuid;
            profile_version_ref integer := (quote->>'profileVersion')::integer;
            output_tokens integer := (quote->>'maxOutputTokens')::integer;
            call_timeout double precision := (quote->>'timeoutSeconds')::double precision;
            quoted_expiry timestamptz := (quote->>'expiresAt')::timestamptz;
            valid_until timestamptz;
            outcome text;
        BEGIN
            IF NOT (requested_tokens>=output_tokens AND output_tokens>0 AND call_timeout>0
                AND call_timeout<'Infinity'::double precision AND requested_cost>=0 AND requested_cost<'Infinity'::numeric
                AND quoted_expiry>clock_timestamp() AND credential_expires>clock_timestamp()) IS TRUE
            THEN RETURN 'DENIED'; END IF;

            -- Observed writers take the lifecycle advisory lock from their profile-row trigger.
            -- Immutable profiles use a row lock; never acquire an observed row lock after the advisory lock.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            PERFORM 1 FROM platform.model_profiles p WHERE p.id=profile_ref AND p.identity_mode='IMMUTABLE' FOR SHARE OF p;

            SELECT locked.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) locked;
            IF NOT FOUND OR binding.result_id IS NOT NULL
              OR current_setting('app.organization_id',true) IS DISTINCT FROM binding.organization_id::text
              OR current_setting('app.project_id',true) IS DISTINCT FROM binding.project_id::text
              OR quote->>'correlationId' IS DISTINCT FROM binding.correlation_id::text
            THEN RETURN 'DENIED'; END IF;

            -- Uses the same ordered worker/resource locks as signed input delivery.
            SELECT admitted.envelope,admitted.valid_until,admitted.grant_scope_hash,admitted.model_profile_ref,admitted.classification,
                   admitted.egress_policy,admitted.budget_profile_version INTO current_input
            FROM platform.read_worker_qa_delivery(assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires) admitted;
            IF NOT FOUND OR current_input.envelope IS DISTINCT FROM quote->'envelope'
                         OR (current_input.grant_scope_hash,current_input.model_profile_ref,current_input.classification,
                             current_input.egress_policy,current_input.budget_profile_version) IS DISTINCT FROM
                            (quote->>'grantScopeHash',profile_ref::text,quote->>'classification',quote->>'egress',quote->>'budgetProfileVersion')
            THEN RETURN 'DENIED'; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
                WHERE w.id=worker_run_ref AND w.status='RUNNING' AND e.id=evaluation_ref AND e.policy_engine_version=quote->>'policyVersion'
            ) THEN RETURN 'DENIED'; END IF;

            SELECT least(credential_expires,quoted_expiry,current_input.valid_until,p.deprecated_at) INTO valid_until
            FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref) AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
              AND p.egress=current_input.egress_policy AND current_input.classification=ANY(p.data_classifications)
              AND 'CHAT'=ANY(p.capabilities) AND requested_tokens<=p.context_window_tokens
              AND output_tokens<=p.max_output_tokens AND call_timeout<=p.timeout_seconds
              AND p.cost_currency='USD'
              AND (p.cost_input_per_million,p.cost_output_per_million)=( (quote->>'inputRate')::numeric,(quote->>'outputRate')::numeric )
              AND requested_cost=((requested_tokens-output_tokens)*p.cost_input_per_million
                                   + output_tokens*p.cost_output_per_million)/1000000;
            IF NOT FOUND OR clock_timestamp()+make_interval(secs=>call_timeout)>valid_until THEN RETURN 'DENIED'; END IF;

            outcome := execution.reserve_product_model_budget(
                operation_ref,NULL,NULL,worker_run_ref,grant_ref,reservation_ref,requested_tokens,requested_cost
            );
            -- The existing combined reserve can wait on the shared monthly budget lock. A denial after inserts must roll back.
            IF outcome='RESERVED' AND (clock_timestamp()+make_interval(secs=>call_timeout)>valid_until OR NOT EXISTS (
                SELECT 1 FROM platform.model_profiles p WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref)
                  AND p.status='APPROVED' AND (p.deprecated_at IS NULL OR clock_timestamp()+make_interval(secs=>call_timeout)<=p.deprecated_at)
            )) THEN RAISE EXCEPTION 'Worker model budget authority expired' USING ERRCODE='check_violation'; END IF;
            RETURN outcome;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_RESERVE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_RESERVE} TO ai_res_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for assigned Worker model budget authorization.")
