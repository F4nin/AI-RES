"""Fence the signed Worker model command using existing scoped SQL privileges."""

from alembic import op

revision = "ac312dc00143"
down_revision = "ac312dc00142"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $migration$
        DECLARE definition text;
                old_check text := $old$AND action_ref IN ('worker_run.checkpoint_read','worker_run.checkpoint_list',
                                 'worker_run.checkpoint_write','worker_run.checkpoint_pending_writes')$old$;
        BEGIN
            definition := pg_get_functiondef(
                'platform.resolve_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text)'::regprocedure
            );
            IF length(definition)-length(replace(definition,old_check,''))<>length(old_check) THEN
                RAISE EXCEPTION 'Unexpected Worker scoped resume predicate';
            END IF;
            EXECUTE replace(definition,old_check,$new$AND (
                  action_ref IN ('worker_run.checkpoint_read','worker_run.checkpoint_list',
                                 'worker_run.checkpoint_write','worker_run.checkpoint_pending_writes')
                  OR (action_ref='worker_run.call_model' AND w.status='RUNNING' AND result.id IS NULL
                      AND w.result_ref IS NULL AND o.cancel_requested_at IS NULL
                      AND g.scope_snapshot->'tools'='[]'::jsonb
                      AND r.native_start_request_id IS NOT NULL AND r.native_start_stamp IS NOT NULL)
              )$new$);
        END
        $migration$;
    """)
    op.execute("""
        DO $migration$
        DECLARE definition text;
                start_boundary text := $old$definition_ref uuid;
        BEGIN$old$;
                end_boundary text := $old$            ) refreshed;
        END$old$;
        BEGIN
            definition := pg_get_functiondef(
                'platform.lock_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text)'::regprocedure
            );
            IF length(definition)-length(replace(definition,start_boundary,''))<>length(start_boundary)
               OR length(definition)-length(replace(definition,end_boundary,''))<>length(end_boundary) THEN
                RAISE EXCEPTION 'Unexpected Worker scoped resume definition';
            END IF;
            definition := replace(definition,start_boundary,$new$definition_ref uuid;
            native_receipt text;
        BEGIN
            IF action_ref='worker_run.call_model' THEN
                PERFORM set_config('app.worker_model_native_receipt','',true);
            END IF;$new$);
            EXECUTE replace(definition,end_boundary,$new$            ) refreshed;
            IF FOUND AND action_ref='worker_run.call_model' THEN
                SELECT jsonb_build_object(
                    'namespace',receipt.namespace,'workflow_run_id',receipt.workflow_run_id,
                    'scheduled_event_id',receipt.scheduled_event_id,'attempt',receipt.attempt,
                    'start_request_id',receipt.native_start_request_id,'stamp',receipt.native_start_stamp
                )::text INTO native_receipt
                FROM platform.worker_activity_receipts receipt
                WHERE receipt.assignment_id=assignment_ref AND receipt.token_digest=digest;
                IF native_receipt IS NOT NULL THEN
                    PERFORM set_config('app.worker_model_native_receipt',native_receipt,true);
                END IF;
            END IF;
        END$new$);
        END
        $migration$;
    """)
    op.execute("""
        DO $migration$
        DECLARE definition text;
                name text;
                old_lock text := $old$grant_ref,digest,credential_expires
            ) locked;$old$;
                reserve_boundary text := $old$            outcome := execution.reserve_product_model_budget($old$;
        BEGIN
            FOREACH name IN ARRAY ARRAY['reserve_assigned_worker_model_budget_scope','matches_assigned_worker_model_dispatch_scope'] LOOP
                definition := pg_get_functiondef(
                    ('execution.' || name || '(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,uuid,bigint,numeric)')::regprocedure
                );
                IF length(definition)-length(replace(definition,old_lock,''))<>length(old_lock) THEN
                    RAISE EXCEPTION 'Unexpected assigned Worker model budget lock in %',name;
                END IF;
                -- The scoped call requires its action at both reserve and dispatch.
                -- Existing internal callers retain the original input resume boundary.
                definition := replace(definition,old_lock,$new$grant_ref,digest,credential_expires
            ) locked;
            IF quote ? 'command' THEN
                SELECT locked.* INTO binding FROM platform.lock_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,
                    quote->>'command'
                ) locked WHERE quote->>'command'='worker_run.call_model';
            END IF;$new$);
                IF name='reserve_assigned_worker_model_budget_scope' THEN
                    IF length(definition)-length(replace(definition,reserve_boundary,''))<>length(reserve_boundary) THEN
                        RAISE EXCEPTION 'Unexpected assigned Worker model reserve definition';
                    END IF;
                    definition := replace(definition,reserve_boundary,$new$            -- The locked Run serializes signed callers. A provider attempt that
            -- could have dispatched retains its budget record across restarts.
            IF quote->>'command'='worker_run.call_model' AND EXISTS (
                SELECT 1 FROM execution.product_model_budget_reservations hold
                LEFT JOIN execution.product_model_budget_settlements done ON done.reservation_id=hold.id
                WHERE (hold.organization_id,hold.project_id,hold.operation_id,hold.worker_run_id)=
                      (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
                  AND done.released IS DISTINCT FROM true
            ) THEN RETURN 'DENIED'; END IF;
            outcome := execution.reserve_product_model_budget($new$);
                END IF;
                EXECUTE definition;
            END LOOP;
        END
        $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for signed Worker model call authorization.")
