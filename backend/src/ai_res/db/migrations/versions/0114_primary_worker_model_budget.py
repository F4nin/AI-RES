"""Bind assigned Worker model budgets to the exact saved QA or PRIMARY input."""

from alembic import op

revision = "7dde04ca0114"
down_revision = "bc8fad210113"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.read_assigned_worker_budget_input(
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
            ELSIF purpose='PRIMARY' THEN
                RETURN QUERY SELECT input.envelope,input.valid_until,input.grant_scope_hash,
                    input.model_profile_ref,input.classification,input.egress_policy,input.budget_profile_version
                FROM platform.read_worker_primary_delivery(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,NULL,NULL,NULL,NULL
                ) input
                WHERE input.envelope->'allowedTools'='[]'::jsonb;
            END IF;
        END $body$;
        REVOKE ALL ON FUNCTION execution.read_assigned_worker_budget_input(text,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz) FROM PUBLIC;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.reserve_assigned_worker_model_budget_scope(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY INVOKER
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
            FROM execution.read_assigned_worker_budget_input(
                quote->'envelope'->>'runPurpose',assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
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
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.matches_assigned_worker_model_dispatch_scope(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY INVOKER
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
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR NOT (requested_tokens>=output_tokens AND output_tokens>0 AND call_timeout>0
                AND call_timeout<'Infinity'::double precision AND requested_cost>=0 AND requested_cost<'Infinity'::numeric
                AND quoted_expiry>clock_timestamp() AND credential_expires>clock_timestamp()) IS TRUE
            THEN RETURN false; END IF;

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
            THEN RETURN false; END IF;

            -- Uses the same ordered worker/resource locks as signed input delivery.
            SELECT admitted.envelope,admitted.valid_until,admitted.grant_scope_hash,admitted.model_profile_ref,admitted.classification,
                   admitted.egress_policy,admitted.budget_profile_version INTO current_input
            FROM execution.read_assigned_worker_budget_input(
                quote->'envelope'->>'runPurpose',assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
            IF NOT FOUND OR current_input.envelope IS DISTINCT FROM quote->'envelope'
                         OR (current_input.grant_scope_hash,current_input.model_profile_ref,current_input.classification,
                             current_input.egress_policy,current_input.budget_profile_version) IS DISTINCT FROM
                            (quote->>'grantScopeHash',profile_ref::text,quote->>'classification',quote->>'egress',quote->>'budgetProfileVersion')
            THEN RETURN false; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
                WHERE w.id=worker_run_ref AND w.status='RUNNING' AND e.id=evaluation_ref AND e.policy_engine_version=quote->>'policyVersion'
            ) THEN RETURN false; END IF;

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
            IF NOT FOUND OR clock_timestamp()+make_interval(secs=>call_timeout)>valid_until THEN RETURN false; END IF;

            -- Settlement takes the Run ledger lock before the product ledger lock. The open-pair check only needs the Run lock.
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
            IF NOT EXISTS (
                SELECT 1
                FROM execution.product_model_budget_reservations product
                JOIN execution.worker_budget_reservations worker
                  ON (worker.id,worker.organization_id,worker.project_id,worker.worker_run_id,worker.reserved_tokens,worker.reserved_cost)=
                     (product.worker_budget_reservation_id,product.organization_id,product.project_id,
                      product.worker_run_id,product.reserved_tokens,product.reserved_cost)
                JOIN execution.worker_run_budgets budget
                  ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                     (worker.organization_id,worker.project_id,worker.worker_run_id)
                WHERE (product.id,product.worker_budget_reservation_id,product.organization_id,product.project_id,product.operation_id,
                       product.worker_run_id,product.worker_grant_id,product.reserved_tokens,product.reserved_cost,budget.grant_id)=
                      (reservation_ref,reservation_ref,binding.organization_id,binding.project_id,operation_ref,
                       worker_run_ref,grant_ref,requested_tokens,requested_cost,grant_ref)
                  AND worker.product_controlled
                  AND NOT EXISTS (SELECT 1 FROM execution.product_model_budget_settlements s WHERE s.reservation_id=product.id)
                  AND NOT EXISTS (SELECT 1 FROM execution.worker_budget_settlements s WHERE s.reservation_id=worker.id)
            ) THEN RETURN false; END IF;
            RETURN clock_timestamp()+make_interval(secs=>call_timeout)<=valid_until;
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for assigned Worker model budget authorization.")
