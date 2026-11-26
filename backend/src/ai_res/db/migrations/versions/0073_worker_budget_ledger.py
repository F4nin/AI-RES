"""Persist WorkerRun budget limits, reservations and their final outcomes.

Revision ID: 02c842bcbb41
Revises: b4f127c093e6
"""

from alembic import op

revision = "02c842bcbb41"
down_revision = "b4f127c093e6"
branch_labels = None
depends_on = None

_TABLES = ("worker_run_budgets", "worker_budget_reservations", "worker_budget_settlements")
_TENANT = """
    organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
    AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid
"""
_MIGRATION = "coalesce(current_setting('app.migration_mode',true),'')='on'"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.worker_run_budgets (
            worker_run_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            grant_id uuid NOT NULL,
            budget_profile_version text NOT NULL CHECK (btrim(budget_profile_version)<>''),
            max_total_tokens bigint CHECK (max_total_tokens>=0),
            max_cost numeric CHECK (max_cost>=0 AND max_cost<'Infinity'::numeric),
            currency text CHECK (btrim(currency)<>''),
            established_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (max_total_tokens IS NOT NULL OR max_cost IS NOT NULL),
            CHECK ((max_cost IS NULL)=(currency IS NULL)),
            UNIQUE (organization_id,project_id,worker_run_id),
            FOREIGN KEY (organization_id,project_id,worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id) ON DELETE RESTRICT,
            FOREIGN KEY (worker_run_id,grant_id)
                REFERENCES execution.worker_run_grants(worker_run_id,id) ON DELETE RESTRICT
        );
        CREATE TABLE execution.worker_budget_reservations (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            reserved_tokens bigint NOT NULL CHECK (reserved_tokens>=0),
            reserved_cost numeric NOT NULL CHECK (reserved_cost>=0 AND reserved_cost<'Infinity'::numeric),
            reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (organization_id,project_id,worker_run_id,id),
            FOREIGN KEY (organization_id,project_id,worker_run_id)
                REFERENCES execution.worker_run_budgets(organization_id,project_id,worker_run_id) ON DELETE RESTRICT
        );
        CREATE TABLE execution.worker_budget_settlements (
            reservation_id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            worker_run_id uuid NOT NULL,
            released boolean NOT NULL,
            actual_tokens bigint NOT NULL CHECK (actual_tokens>=0),
            actual_cost numeric NOT NULL CHECK (actual_cost>=0 AND actual_cost<'Infinity'::numeric),
            settled_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (NOT released OR (actual_tokens=0 AND actual_cost=0)),
            FOREIGN KEY (organization_id,project_id,worker_run_id,reservation_id)
                REFERENCES execution.worker_budget_reservations(organization_id,project_id,worker_run_id,id) ON DELETE RESTRICT
        );
    """)
    for table in _TABLES:
        op.execute(f"""
            ALTER TABLE execution.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE execution.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{table}_api ON execution.{table} TO ai_res_api_group
                USING ({_TENANT}) WITH CHECK ({_TENANT});
            CREATE POLICY p_{table}_owner ON execution.{table} TO ai_res_owner
                USING ({_MIGRATION}) WITH CHECK ({_MIGRATION});
            GRANT SELECT, INSERT ON execution.{table} TO ai_res_api_group;
            CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON execution.{table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve committed Worker budget reservations and usage.")
