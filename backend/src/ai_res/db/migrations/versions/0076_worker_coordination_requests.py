"""Persist Worker coordination proposals and independent decision records.

Revision ID: 5bf21c38d076
Revises: a4907bc12d65
"""

from alembic import op

revision = "5bf21c38d076"
down_revision = "a4907bc12d65"
branch_labels = None
depends_on = None

_TABLES = ("worker_coordination_requests", "worker_coordination_manager_decisions", "worker_coordination_policy_decisions")
_TENANT = """
    organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
    AND project_id=NULLIF(current_setting('app.project_id',true),'')::uuid
"""
_MIGRATION = "coalesce(current_setting('app.migration_mode',true),'')='on'"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agents.worker_coordination_requests (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            id uuid NOT NULL,
            task_id uuid NOT NULL,
            epic_id uuid NOT NULL,
            source_grant_id uuid NOT NULL,
            request_type text NOT NULL CHECK (request_type IN ('CONSULTATION','DELEGATED_SUBTASK','HANDOFF')),
            status text NOT NULL DEFAULT 'REQUESTED' CHECK (status='REQUESTED'),
            request_payload jsonb NOT NULL CHECK (jsonb_typeof(request_payload)='object'),
            request_hash bytea NOT NULL CHECK (octet_length(request_hash)=32),
            idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 16 AND 128),
            requested_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL CHECK (received_at>=requested_at),
            correlation_id uuid NOT NULL,
            PRIMARY KEY (organization_id,project_id,source_worker_run_id,id),
            UNIQUE (organization_id,project_id,source_worker_run_id,idempotency_key),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id)
                REFERENCES agents.worker_runs(organization_id,project_id,id),
            FOREIGN KEY (organization_id,project_id,task_id) REFERENCES work.tasks(organization_id,project_id,id),
            FOREIGN KEY (organization_id,project_id,epic_id) REFERENCES work.epics(organization_id,project_id,id),
            FOREIGN KEY (source_worker_run_id,source_grant_id) REFERENCES execution.worker_run_grants(worker_run_id,id)
        );

        CREATE TABLE agents.worker_coordination_manager_decisions (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            request_id uuid NOT NULL,
            id uuid NOT NULL UNIQUE,
            manager_id uuid NOT NULL,
            outcome text NOT NULL CHECK (outcome IN ('APPROVE','REJECT','NEEDS_CLARIFICATION','CONVERT_TO_TASK')),
            rationale text NOT NULL CHECK (length(btrim(rationale)) BETWEEN 1 AND 4000),
            decided_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (organization_id,project_id,source_worker_run_id,request_id),
            UNIQUE (organization_id,project_id,source_worker_run_id,request_id,id,outcome),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id,request_id)
                REFERENCES agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id)
        );

        CREATE TABLE agents.worker_coordination_policy_decisions (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_worker_run_id uuid NOT NULL,
            request_id uuid NOT NULL,
            id uuid NOT NULL UNIQUE,
            manager_decision_id uuid NOT NULL CHECK (manager_decision_id<>id),
            manager_outcome text NOT NULL CHECK (manager_outcome IN ('APPROVE','CONVERT_TO_TASK')),
            effect text NOT NULL CHECK (effect IN ('ALLOW','DENY')),
            policy_version text NOT NULL CHECK (length(btrim(policy_version)) BETWEEN 1 AND 128),
            reason_code text NOT NULL CHECK (length(btrim(reason_code)) BETWEEN 1 AND 128),
            decided_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (organization_id,project_id,source_worker_run_id,request_id),
            FOREIGN KEY (organization_id,project_id,source_worker_run_id,request_id,manager_decision_id,manager_outcome)
                REFERENCES agents.worker_coordination_manager_decisions
                    (organization_id,project_id,source_worker_run_id,request_id,id,outcome)
        );
    """)
    for table in _TABLES:
        op.execute(f"""
            ALTER TABLE agents.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE agents.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{table}_api ON agents.{table} TO ai_res_api_group
                USING ({_TENANT}) WITH CHECK ({_TENANT});
            CREATE POLICY p_{table}_owner ON agents.{table} TO ai_res_owner
                USING ({_MIGRATION}) WITH CHECK ({_MIGRATION});
            GRANT SELECT, INSERT ON agents.{table} TO ai_res_api_group;
            CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON agents.{table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve coordination proposals and decisions.")
