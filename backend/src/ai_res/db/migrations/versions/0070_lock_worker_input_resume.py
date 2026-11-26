"""Revalidate Worker resume under locks in the transaction that reads input.

Revision ID: cf42ad86be19
Revises: 4e8bc21f760a
"""
from alembic import op

revision = "cf42ad86be19"
down_revision = "4e8bc21f760a"
branch_labels = None
depends_on = None

_LOCK = "platform.lock_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.lock_worker_input_resume(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz
        ) RETURNS TABLE (organization_id uuid, project_id uuid, correlation_id uuid, result_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            scope record;
            definition_ref uuid;
        BEGIN
            -- A transaction-wide snapshot could miss a Result committed while waiting for the Run lock.
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker input locking requires read committed isolation' USING ERRCODE='feature_not_supported';
            END IF;
            SELECT current_scope.organization_id,current_scope.project_id INTO scope
            FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN; END IF;

            -- Match cancellation's parent-before-Operation lock order.
            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            WHERE a.id=assignment_ref AND (parent.operation_id,parent.organization_id,parent.project_id)=
                (operation_ref,scope.organization_id,scope.project_id)
            FOR SHARE OF parent;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM operations.operations o
            WHERE (o.id,o.organization_id,o.project_id)=(operation_ref,scope.organization_id,scope.project_id)
              AND o.status='RUNNING'
            FOR SHARE OF o;
            IF NOT FOUND THEN RETURN; END IF;

            SELECT w.worker_definition_version_id INTO definition_ref FROM agents.worker_runs w
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id);
            IF NOT FOUND THEN RETURN; END IF;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || definition_ref::text, 0));

            -- Result and evaluation inserts both take this Run lock before inserting.
            PERFORM 1 FROM agents.worker_runs w
            JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=
                (w.task_id,w.operation_id,w.organization_id,w.project_id)
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id)
            FOR NO KEY UPDATE OF w FOR SHARE OF t;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            WHERE a.id=assignment_ref AND a.worker_run_id=worker_run_ref AND a.evaluation_id=evaluation_ref AND g.id=grant_ref
              AND (g.organization_id,g.project_id)=(scope.organization_id,scope.project_id)
            FOR SHARE OF a,g;
            IF NOT FOUND THEN RETURN; END IF;

            -- A fresh statement sees newer attempts, revocation and any Result committed before the locks.
            RETURN QUERY SELECT refreshed.* FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) refreshed;
        END
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_LOCK} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_LOCK} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain Worker resume locking.")
