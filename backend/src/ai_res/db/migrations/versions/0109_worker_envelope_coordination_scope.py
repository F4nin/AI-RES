"""Bind replayable ordinary input to the exact stored coordination lineage."""

from alembic import op

revision = "4e0b660b0109"
down_revision = "09d209db0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION execution.check_worker_envelope_coordination() RETURNS trigger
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
                   AND NEW.worker_envelope->>'parentWorkerRunId' IS NULL
                   AND NEW.worker_envelope->>'coordinationRequestId' IS NULL THEN RETURN NEW; END IF;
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
        REVOKE ALL ON FUNCTION execution.check_worker_envelope_coordination() FROM PUBLIC;
        CREATE TRIGGER trg_worker_result_input_scope_coordination_envelope
        BEFORE INSERT ON execution.worker_result_input_scopes FOR EACH ROW
        WHEN (NEW.worker_envelope IS NOT NULL) EXECUTE FUNCTION execution.check_worker_envelope_coordination();
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the Worker envelope coordination fence.")
