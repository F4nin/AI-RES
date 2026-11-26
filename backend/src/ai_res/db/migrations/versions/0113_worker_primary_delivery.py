"""Read the admitted PRIMARY input and its exact model facts under the Worker role."""

from alembic import op

revision = "bc8fad210113"
down_revision = "5b31d2ab0112"
branch_labels = None
depends_on = None

_READER = "platform.read_worker_primary_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid,integer,integer,double precision)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.read_worker_primary_delivery(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, profile_ref uuid,
            profile_version_ref integer, output_limit integer, call_timeout double precision
        ) RETURNS TABLE (envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text,
                         budget_profile_version text, grant_scope_hash text, valid_until timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            admitted record;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN RETURN; END IF;
            SELECT input.* INTO admitted FROM platform.read_admitted_worker_input(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) input;
            IF NOT FOUND OR admitted.envelope->>'runPurpose' IS DISTINCT FROM 'PRIMARY' THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.envelope,admitted.result_id,g.scope_snapshot->>'modelProfileId',
                g.scope_snapshot->>'classification',g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                encode(g.scope_hash,'hex'),least(g.expires_at,w.deadline_at,p.deprecated_at)
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,grant_ref)
            -- The second pass reads the live profile without locking it, as in the QA reader.
            LEFT JOIN platform.model_profiles p ON (p.id,p.profile_version)=(profile_ref,profile_version_ref)
              AND p.id::text=g.scope_snapshot->>'modelProfileId'
            WHERE (w.id,w.operation_id,w.started_with_readiness_evaluation_id)=(worker_run_ref,operation_ref,evaluation_ref)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND credential_expires>clock_timestamp()
              AND (
                (profile_ref IS NULL AND profile_version_ref IS NULL AND output_limit IS NULL AND call_timeout IS NULL)
                OR (
                    p.status='APPROVED' AND p.approved_at<=clock_timestamp()
                    AND p.egress=g.scope_snapshot->>'egressPolicy' AND (g.scope_snapshot->>'classification')=ANY(p.data_classifications)
                    AND 'CHAT'=ANY(p.capabilities) AND output_limit BETWEEN 1 AND p.max_output_tokens
                    AND call_timeout>0 AND call_timeout<'Infinity'::double precision AND call_timeout<=p.timeout_seconds
                    AND call_timeout<=extract(epoch FROM (least(g.expires_at,w.deadline_at,credential_expires,p.deprecated_at)-clock_timestamp()))
                )
              );
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_READER} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_READER} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for primary input model authorization.")
