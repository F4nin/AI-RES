"""Serialize the shared OD-21 product Model Gateway cap.

Revision ID: 6d27e8cab079
Revises: 11daacbdcf70
"""

from alembic import op

revision = "6d27e8cab079"
down_revision = "11daacbdcf70"
branch_labels = None
depends_on = None

_RESERVE = "execution.reserve_product_model_budget(uuid,uuid,uuid,uuid,uuid,uuid,bigint,numeric)"
_FINISH = "execution.finish_product_model_budget(uuid,uuid,uuid,uuid,uuid,uuid,bigint,numeric,boolean,bigint,numeric)"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.product_model_budget_reservations (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            operation_id uuid NOT NULL,
            manager_assignment_id uuid REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT,
            manager_workflow_run_id uuid,
            worker_run_id uuid,
            worker_grant_id uuid,
            reserved_tokens bigint NOT NULL CHECK (reserved_tokens>=0),
            reserved_cost numeric NOT NULL CHECK (reserved_cost>=0 AND reserved_cost<'Infinity'::numeric),
            reserved_at timestamptz NOT NULL,
            month_start date GENERATED ALWAYS AS (date_trunc('month',reserved_at AT TIME ZONE 'UTC')::date) STORED,
            CHECK (
                (manager_assignment_id IS NOT NULL AND manager_workflow_run_id IS NOT NULL AND worker_run_id IS NULL AND worker_grant_id IS NULL)
                OR (manager_assignment_id IS NULL AND manager_workflow_run_id IS NULL AND worker_run_id IS NOT NULL AND worker_grant_id IS NOT NULL)
            ),
            FOREIGN KEY (organization_id,project_id,operation_id)
                REFERENCES operations.operations(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (organization_id,project_id,worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (worker_run_id,worker_grant_id)
                REFERENCES execution.worker_run_grants(worker_run_id,id) ON DELETE RESTRICT
        );
        CREATE TABLE execution.product_model_budget_settlements (
            reservation_id uuid PRIMARY KEY REFERENCES execution.product_model_budget_reservations(id) ON DELETE RESTRICT,
            released boolean NOT NULL,
            actual_tokens bigint NOT NULL CHECK (actual_tokens>=0),
            actual_cost numeric NOT NULL CHECK (actual_cost>=0 AND actual_cost<'Infinity'::numeric),
            settled_at timestamptz NOT NULL,
            month_start date GENERATED ALWAYS AS (date_trunc('month',settled_at AT TIME ZONE 'UTC')::date) STORED,
            CHECK (NOT released OR (actual_tokens=0 AND actual_cost=0))
        );
    """)
    for table in ("product_model_budget_reservations", "product_model_budget_settlements"):
        op.execute(f"""
            ALTER TABLE execution.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE execution.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{table}_owner ON execution.{table} TO ai_res_owner
                USING (coalesce(current_setting('app.migration_mode',true),'')='on')
                WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
            CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON execution.{table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        """)
    op.execute("""
        CREATE FUNCTION execution.reserve_product_model_budget(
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

                SELECT least(w.deadline_at,g.expires_at) INTO authority_expires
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
            INSERT INTO execution.product_model_budget_reservations (
                id,organization_id,project_id,operation_id,manager_assignment_id,manager_workflow_run_id,
                worker_run_id,worker_grant_id,reserved_tokens,reserved_cost,reserved_at
            ) VALUES (reservation_ref,tenant_org,tenant_project,operation_ref,assignment_ref,workflow_run_ref,
                      worker_run_ref,grant_ref,requested_tokens,requested_cost,admission_time);
            RETURN 'RESERVED';
        END
        $body$;

        CREATE FUNCTION execution.finish_product_model_budget(
            operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid,
            reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean,
            final_tokens bigint, final_cost numeric
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            tenant_org uuid := nullif(current_setting('app.organization_id',true),'')::uuid;
            tenant_project uuid := nullif(current_setting('app.project_id',true),'')::uuid;
            charged numeric;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR was_released IS NULL
               OR final_tokens IS NULL OR final_tokens<0
               OR (final_cost IS NOT NULL AND NOT (final_cost>=0 AND final_cost<'Infinity'::numeric))
               OR (was_released AND (final_tokens<>0 OR final_cost IS DISTINCT FROM 0::numeric)) THEN
                RETURN false;
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0));

            -- A revoked scope cannot reserve again, but its exact financial facts may still settle.
            SELECT coalesce(final_cost,r.reserved_cost) INTO charged
            FROM execution.product_model_budget_reservations r
            WHERE (r.id,r.organization_id,r.project_id,r.operation_id,r.reserved_tokens,r.reserved_cost)=
                (reservation_ref,tenant_org,tenant_project,operation_ref,expected_tokens,expected_cost)
              AND (r.manager_assignment_id,r.manager_workflow_run_id,r.worker_run_id,r.worker_grant_id)
                  IS NOT DISTINCT FROM (assignment_ref,workflow_run_ref,worker_run_ref,grant_ref);
            IF NOT FOUND THEN RETURN false; END IF;
            INSERT INTO execution.product_model_budget_settlements(reservation_id,released,actual_tokens,actual_cost,settled_at)
            VALUES (reservation_ref,was_released,final_tokens,charged,clock_timestamp())
            ON CONFLICT (reservation_id) DO NOTHING;
            RETURN EXISTS (
                SELECT 1 FROM execution.product_model_budget_settlements s
                WHERE (s.reservation_id,s.released,s.actual_tokens,s.actual_cost)=(reservation_ref,was_released,final_tokens,charged)
            );
        END
        $body$;
    """)
    for signature in (_RESERVE, _FINISH):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve open product budget reservations.")
