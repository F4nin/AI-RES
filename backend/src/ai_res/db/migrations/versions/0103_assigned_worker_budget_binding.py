"""Bind paired model reservations to the admitted request and Activity.

Revision ID: 6fba13c90103
Revises: ccf82de30102
"""
from alembic import op

revision = "6fba13c90103"
down_revision = "ccf82de30102"
branch_labels = None
depends_on = None

_ARGS = "(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,uuid,bigint,numeric)"


def upgrade() -> None:
    # Preserve the 0100/0101 authority and lock order behind the same Backend entry points.
    for name in ("reserve_assigned_worker_model_budget", "matches_assigned_worker_model_dispatch"):
        old = f"execution.{name}{_ARGS}"
        helper = f"execution.{name}_scope{_ARGS}"
        op.execute(f"ALTER FUNCTION {old} RENAME TO {name}_scope")
        op.execute(f"REVOKE ALL ON FUNCTION {helper} FROM ai_res_api_group")
        op.execute(f"ALTER FUNCTION {helper} SECURITY INVOKER")

    op.execute("""
        CREATE TABLE execution.assigned_worker_model_hold_bindings (
            reservation_id uuid PRIMARY KEY REFERENCES execution.product_model_budget_reservations(id) ON DELETE RESTRICT,
            binding_hash bytea NOT NULL CHECK (octet_length(binding_hash)=32)
        );
        ALTER TABLE execution.assigned_worker_model_hold_bindings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE execution.assigned_worker_model_hold_bindings FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_assigned_worker_model_hold_bindings_owner ON execution.assigned_worker_model_hold_bindings TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        CREATE TRIGGER trg_assigned_worker_model_hold_bindings_immutable
            BEFORE UPDATE OR DELETE ON execution.assigned_worker_model_hold_bindings
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_assigned_worker_model_hold_bindings_no_truncate
            BEFORE TRUNCATE ON execution.assigned_worker_model_hold_bindings
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION execution.assigned_worker_model_hold_hash(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb
        ) RETURNS bytea LANGUAGE sql STABLE STRICT SET search_path=pg_catalog AS $body$
            SELECT sha256(convert_to(jsonb_build_array(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,encode(digest,'hex'),
                extract(epoch FROM credential_expires),quote
            )::text,'UTF8'))
        $body$;
        REVOKE ALL ON FUNCTION execution.assigned_worker_model_hold_hash(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb) FROM PUBLIC;

        CREATE FUNCTION execution.reserve_assigned_worker_model_budget(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            outcome text;
        BEGIN
            IF (quote->>'requestDigest' ~ '^[0-9a-f]{64}$') IS NOT TRUE THEN RETURN 'DENIED'; END IF;
            outcome := execution.reserve_assigned_worker_model_budget_scope(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,
                quote,reservation_ref,requested_tokens,requested_cost
            );
            IF outcome='RESERVED' THEN
                INSERT INTO execution.assigned_worker_model_hold_bindings(reservation_id,binding_hash)
                VALUES (reservation_ref,execution.assigned_worker_model_hold_hash(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,quote
                ));
            END IF;
            RETURN outcome;
        END $body$;

        CREATE FUNCTION execution.matches_assigned_worker_model_dispatch(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid,
            digest bytea, credential_expires timestamptz, quote jsonb, reservation_ref uuid,
            requested_tokens bigint, requested_cost numeric
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM execution.assigned_worker_model_hold_bindings b
                WHERE b.reservation_id=reservation_ref AND b.binding_hash=execution.assigned_worker_model_hold_hash(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,quote
                )
            ) THEN RETURN false; END IF;

            RETURN execution.matches_assigned_worker_model_dispatch_scope(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,
                quote,reservation_ref,requested_tokens,requested_cost
            );
        END $body$;
    """)
    for name in ("reserve_assigned_worker_model_budget", "matches_assigned_worker_model_dispatch"):
        entry = f"execution.{name}{_ARGS}"
        op.execute(f"REVOKE ALL ON FUNCTION {entry} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {entry} TO ai_res_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for assigned Worker model reserve binding.")
