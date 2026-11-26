"""Preserve the admitted ordinary Worker envelope and fence its exact replay."""

from alembic import op

revision = "09d209db0108"
down_revision = "c956132c0107"
branch_labels = None
depends_on = None

_READER = "platform.read_admitted_worker_input(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE execution.worker_result_input_scopes ADD COLUMN worker_envelope jsonb;
        ALTER TABLE execution.worker_result_input_scopes ADD CONSTRAINT ck_worker_admitted_envelope CHECK (
            worker_envelope IS NULL OR (
                qa_envelope IS NULL AND qa_review_id IS NULL
                AND jsonb_typeof(worker_envelope)='object'
                AND worker_envelope->>'workerRunId'=worker_run_id::text
                AND worker_envelope->>'organizationId'=organization_id::text
                AND worker_envelope->>'projectId'=project_id::text
                AND worker_envelope->>'contextPackageVersionId'=context_version_id::text
                AND worker_envelope->>'runPurpose' IN ('PRIMARY','CONSULTATION','DELEGATED_SUBTASK','HANDOFF')
                AND coalesce(worker_envelope->'inputRefs','[]'::jsonb)=evidence
            ) IS TRUE
        );

        CREATE FUNCTION platform.read_admitted_worker_input(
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
              AND admitted.worker_envelope IS NOT NULL AND admitted.qa_review_id IS NULL;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_READER} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_READER} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve the admitted Worker envelope.")
