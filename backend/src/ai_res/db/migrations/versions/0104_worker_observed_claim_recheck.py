"""Recheck the live observed claim before the final assigned Worker dispatch fence.

Revision ID: 1c9d30840104
Revises: 6fba13c90103
"""
from alembic import op

revision = "1c9d30840104"
down_revision = "6fba13c90103"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION execution.matches_assigned_worker_model_dispatch(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            profile_ref uuid := (quote->>'profileId')::uuid;
            profile_version_ref integer := (quote->>'profileVersion')::integer;
            mode text;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR NOT EXISTS (
                SELECT 1 FROM execution.assigned_worker_model_hold_bindings b
                WHERE b.reservation_id=reservation_ref AND b.binding_hash=execution.assigned_worker_model_hold_hash(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,quote
                )
            ) THEN RETURN false; END IF;

            -- Admission writers take the exclusive lifecycle lock. Take the shared lock
            -- before reading the actual persisted profile mode, then keep it through the scope check.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            SELECT p.identity_mode INTO mode FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref);
            IF NOT FOUND THEN RETURN false; END IF;
            IF mode='FLASH_OBSERVED' AND NOT EXISTS (
                SELECT 1
                FROM platform.model_admission_controls control
                JOIN platform.model_admission_calls receipt
                  ON (receipt.profile_id,receipt.generation,receipt.call_sequence)=
                     (control.profile_id,control.current_generation,control.call_sequence)
                JOIN platform.model_admission_versions version
                  ON (version.profile_id,version.generation,version.expectation_sha256)=
                     (receipt.profile_id,receipt.generation,receipt.expected_sha256)
                WHERE control.profile_id=profile_ref AND NOT control.blocked
                  AND version.profile_version=profile_version_ref AND receipt.request_ref=assignment_ref::text
                  AND (receipt.status,receipt.dispatch_phase)=('IN_FLIGHT','CLAIMED')
            ) THEN RETURN false; END IF;

            -- Retains the Worker/ledger lock order and checks the deadline after all other checks.
            RETURN execution.matches_assigned_worker_model_dispatch_scope(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,
                quote,reservation_ref,requested_tokens,requested_cost
            );
        END $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for the observed Worker dispatch fence.")
