"""Charge the WorkerRun and product caps in one transaction.

Revision ID: e01b386ba081
Revises: 87c21d540080
"""

from alembic import op

revision = "e01b386ba081"
down_revision = "87c21d540080"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE execution.worker_budget_reservations
            ADD COLUMN product_controlled boolean NOT NULL DEFAULT false;
        ALTER TABLE execution.product_model_budget_reservations
            ADD COLUMN worker_budget_reservation_id uuid,
            ADD CONSTRAINT ck_product_worker_reservation_identity CHECK (
                worker_budget_reservation_id IS NULL OR
                    (worker_run_id IS NOT NULL AND worker_budget_reservation_id=id)
            ),
            ADD CONSTRAINT fk_product_worker_reservation FOREIGN KEY
                (organization_id,project_id,worker_run_id,worker_budget_reservation_id)
                REFERENCES execution.worker_budget_reservations(organization_id,project_id,worker_run_id,id) ON DELETE RESTRICT;
        CREATE INDEX ix_product_budget_legacy_worker
            ON execution.product_model_budget_reservations(worker_run_id,organization_id,project_id)
            WHERE worker_budget_reservation_id IS NULL AND worker_run_id IS NOT NULL;
        CREATE POLICY p_worker_budget_reservations_standalone
            ON execution.worker_budget_reservations AS RESTRICTIVE FOR INSERT TO ai_res_api_group
            WITH CHECK (NOT product_controlled);
        CREATE POLICY p_worker_budget_settlements_standalone
            ON execution.worker_budget_settlements AS RESTRICTIVE FOR INSERT TO ai_res_api_group
            WITH CHECK (EXISTS (
                SELECT 1 FROM execution.worker_budget_reservations r
                WHERE (r.id,r.organization_id,r.project_id,r.worker_run_id)=
                    (worker_budget_settlements.reservation_id,worker_budget_settlements.organization_id,
                     worker_budget_settlements.project_id,worker_budget_settlements.worker_run_id)
                  AND NOT r.product_controlled
            ));
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.reserve_product_model_budget(
            operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid,
            reservation_ref uuid, requested_tokens bigint, requested_cost numeric
        ) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            tenant_org uuid := nullif(current_setting('app.organization_id',true),'')::uuid;
            tenant_project uuid := nullif(current_setting('app.project_id',true),'')::uuid;
            is_manager boolean := assignment_ref IS NOT NULL AND workflow_run_ref IS NOT NULL
                                  AND worker_run_ref IS NULL AND grant_ref IS NULL;
            admission_time timestamptz;
            admission_month date;
            authority_expires timestamptz;
            granted_profile text;
            run_max_tokens bigint;
            run_max_cost numeric;
            run_used_tokens numeric;
            run_used_cost numeric;
            occupied numeric;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed'
               OR requested_tokens IS NULL OR requested_tokens<0 OR requested_cost IS NULL
               OR NOT (requested_cost>=0 AND requested_cost<'Infinity'::numeric) THEN
                RETURN 'INVALID';
            END IF;
            IF tenant_org IS NULL OR tenant_project IS NULL OR reservation_ref IS NULL
               OR (NOT is_manager AND (assignment_ref IS NOT NULL OR workflow_run_ref IS NOT NULL
                   OR worker_run_ref IS NULL OR grant_ref IS NULL)) THEN
                RETURN 'DENIED';
            END IF;

            -- Match cancellation's assignment-before-Operation order.
            IF is_manager THEN
                PERFORM 1 FROM platform.operation_execution_assignments a
                WHERE (a.id,a.operation_id,a.organization_id,a.project_id,a.workflow_run_id)=
                    (assignment_ref,operation_ref,tenant_org,tenant_project,workflow_run_ref)
                  AND a.workflow_type='ManagerIntakeWorkflow' AND a.workflow_contract_version=1 AND a.task_queue='ai-res-manager'
                  AND a.workflow_id='operation-'||operation_ref::text AND a.start_admitted AND a.revoked_at IS NULL
                FOR SHARE OF a;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;
            END IF;
            PERFORM 1 FROM operations.operations o
            WHERE (o.id,o.organization_id,o.project_id)=(operation_ref,tenant_org,tenant_project)
              AND o.status='RUNNING' AND (NOT is_manager OR o.operation_type='MANAGER_MESSAGE')
            FOR SHARE OF o;
            IF NOT FOUND THEN RETURN 'DENIED'; END IF;

            IF NOT is_manager THEN
                PERFORM 1 FROM agents.worker_runs w
                WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=(worker_run_ref,operation_ref,tenant_org,tenant_project)
                  AND w.status='RUNNING' AND w.started_at IS NOT NULL AND w.started_with_readiness_evaluation_id IS NOT NULL
                FOR SHARE OF w;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                SELECT least(w.deadline_at,g.expires_at),e.budget_profile_version INTO authority_expires,granted_profile
                FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.organization_id,g.project_id)=(w.id,w.organization_id,w.project_id)
                JOIN execution.readiness_evaluations e ON (e.id,e.worker_run_id)=(w.started_with_readiness_evaluation_id,w.id)
                WHERE w.id=worker_run_ref AND g.id=grant_ref AND g.revoked_at IS NULL
                  AND w.latest_readiness_evaluation_id=e.id AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
                  AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
                  AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                  AND e.budget_profile_version=g.scope_snapshot->>'budgetProfileVersion'
                  AND NOT EXISTS (
                      SELECT 1 FROM execution.readiness_evaluations newer
                      WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number
                  ) AND NOT EXISTS (
                      SELECT 1 FROM execution.readiness_evaluation_events invalidated
                      WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale'
                  )
                FOR SHARE OF g;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                -- Keep the original Run ledger's lock key, before the product lock.
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
                SELECT b.max_total_tokens,b.max_cost INTO run_max_tokens,run_max_cost
                FROM execution.worker_run_budgets b
                WHERE (b.worker_run_id,b.organization_id,b.project_id,b.grant_id,b.budget_profile_version)=
                    (worker_run_ref,tenant_org,tenant_project,grant_ref,granted_profile)
                  AND (b.max_cost IS NULL OR b.currency='USD');
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                SELECT coalesce(sum(usage.tokens),0),coalesce(sum(usage.cost),0) INTO run_used_tokens,run_used_cost
                FROM (
                    SELECT coalesce(s.actual_tokens,r.reserved_tokens) AS tokens,coalesce(s.actual_cost,r.reserved_cost) AS cost
                    FROM execution.worker_budget_reservations r
                    LEFT JOIN execution.worker_budget_settlements s ON s.reservation_id=r.id
                    WHERE (r.worker_run_id,r.organization_id,r.project_id)=(worker_run_ref,tenant_org,tenant_project)
                    UNION ALL
                    -- Prices or pending holds from 0079 had no corresponding Run row.
                    SELECT coalesce(s.actual_tokens,r.reserved_tokens),coalesce(s.actual_cost,r.reserved_cost)
                    FROM execution.product_model_budget_reservations r
                    LEFT JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
                    WHERE (r.worker_run_id,r.organization_id,r.project_id)=(worker_run_ref,tenant_org,tenant_project)
                      AND r.worker_budget_reservation_id IS NULL
                ) usage;
                IF (run_max_tokens IS NOT NULL AND run_used_tokens+requested_tokens>run_max_tokens)
                   OR (run_max_cost IS NOT NULL AND run_used_cost+requested_cost>run_max_cost) THEN
                    RETURN 'EXHAUSTED';
                END IF;
            END IF;

            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0));
            admission_time := clock_timestamp();
            IF authority_expires IS NOT NULL AND authority_expires<=admission_time THEN RETURN 'DENIED'; END IF;
            admission_month := date_trunc('month',admission_time AT TIME ZONE 'UTC')::date;
            -- Unknown charges keep their hold across midnight and month rollover.
            -- A late positive settlement counts in both implicated UTC periods.
            SELECT coalesce(sum(CASE WHEN s.reservation_id IS NULL THEN r.reserved_cost ELSE s.actual_cost END),0)
                INTO occupied
            FROM execution.product_model_budget_reservations r
            LEFT JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
            WHERE s.reservation_id IS NULL OR r.month_start=admission_month OR s.month_start=admission_month;
            IF occupied+requested_cost>50 THEN RETURN 'EXHAUSTED'; END IF;

            IF NOT is_manager THEN
                INSERT INTO execution.worker_budget_reservations(
                    id,organization_id,project_id,worker_run_id,reserved_tokens,reserved_cost,reserved_at,product_controlled
                ) VALUES (reservation_ref,tenant_org,tenant_project,worker_run_ref,requested_tokens,requested_cost,admission_time,true);
            END IF;
            INSERT INTO execution.product_model_budget_reservations (
                id,organization_id,project_id,operation_id,manager_assignment_id,manager_workflow_run_id,
                worker_run_id,worker_grant_id,reserved_tokens,reserved_cost,reserved_at,worker_budget_reservation_id
            ) VALUES (reservation_ref,tenant_org,tenant_project,operation_ref,assignment_ref,workflow_run_ref,
                      worker_run_ref,grant_ref,requested_tokens,requested_cost,admission_time,
                      CASE WHEN is_manager THEN NULL ELSE reservation_ref END);
            RETURN 'RESERVED';
        END
        $body$;

        CREATE OR REPLACE FUNCTION execution.finish_product_model_budget(
            operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid,
            reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean,
            final_tokens bigint, final_cost numeric
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            tenant_org uuid := nullif(current_setting('app.organization_id',true),'')::uuid;
            tenant_project uuid := nullif(current_setting('app.project_id',true),'')::uuid;
            charged numeric;
            paired_reservation uuid;
            outcome_time timestamptz;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR was_released IS NULL
               OR final_tokens IS NULL OR final_tokens<0
               OR (final_cost IS NOT NULL AND NOT (final_cost>=0 AND final_cost<'Infinity'::numeric))
               OR (was_released AND (final_tokens<>0 OR final_cost IS DISTINCT FROM 0::numeric)) THEN
                RETURN false;
            END IF;
            IF worker_run_ref IS NOT NULL THEN
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0));

            -- A revoked scope cannot reserve again, but its exact financial facts may still settle.
            SELECT coalesce(final_cost,r.reserved_cost),r.worker_budget_reservation_id INTO charged,paired_reservation
            FROM execution.product_model_budget_reservations r
            WHERE (r.id,r.organization_id,r.project_id,r.operation_id,r.reserved_tokens,r.reserved_cost)=
                (reservation_ref,tenant_org,tenant_project,operation_ref,expected_tokens,expected_cost)
              AND (r.manager_assignment_id,r.manager_workflow_run_id,r.worker_run_id,r.worker_grant_id)
                  IS NOT DISTINCT FROM (assignment_ref,workflow_run_ref,worker_run_ref,grant_ref);
            IF NOT FOUND THEN RETURN false; END IF;

            -- Check both outcomes before any write. A caller cannot commit half a
            -- settlement by ignoring a returned false from this command.
            IF EXISTS (
                SELECT 1 FROM execution.product_model_budget_settlements s
                WHERE s.reservation_id=reservation_ref
                  AND (s.released,s.actual_tokens,s.actual_cost) IS DISTINCT FROM (was_released,final_tokens,charged)
            ) THEN RETURN false; END IF;
            IF paired_reservation IS NOT NULL THEN
                PERFORM 1 FROM execution.worker_budget_reservations r
                JOIN execution.worker_run_budgets b USING (organization_id,project_id,worker_run_id)
                WHERE (r.id,r.organization_id,r.project_id,r.worker_run_id,r.reserved_tokens,r.reserved_cost,b.grant_id)=
                    (paired_reservation,tenant_org,tenant_project,worker_run_ref,expected_tokens,expected_cost,grant_ref)
                  AND r.product_controlled;
                IF NOT FOUND OR EXISTS (
                    SELECT 1 FROM execution.worker_budget_settlements s
                    WHERE s.reservation_id=paired_reservation
                      AND (s.released,s.actual_tokens,s.actual_cost) IS DISTINCT FROM (was_released,final_tokens,charged)
                ) THEN RETURN false; END IF;
            END IF;

            outcome_time := clock_timestamp();
            INSERT INTO execution.product_model_budget_settlements(reservation_id,released,actual_tokens,actual_cost,settled_at)
            VALUES (reservation_ref,was_released,final_tokens,charged,outcome_time)
            ON CONFLICT (reservation_id) DO NOTHING;
            IF paired_reservation IS NOT NULL THEN
                INSERT INTO execution.worker_budget_settlements(
                    reservation_id,organization_id,project_id,worker_run_id,released,actual_tokens,actual_cost,settled_at
                ) VALUES (paired_reservation,tenant_org,tenant_project,worker_run_ref,was_released,final_tokens,charged,outcome_time)
                ON CONFLICT (reservation_id) DO NOTHING;
            END IF;
            RETURN true;
        END
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve paired model budget reservations.")
