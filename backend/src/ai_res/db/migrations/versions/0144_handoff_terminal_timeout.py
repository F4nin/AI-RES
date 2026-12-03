"""Verify terminal timeout of the already cancelled exact HANDOFF source."""

from alembic import op

revision = "ac312dc00144"
down_revision = "ac312dc00143"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $migration$
        DECLARE definition text := pg_get_functiondef(
                    'platform.matches_handoff_source_stop(uuid,uuid,text,uuid,uuid,uuid,bigint,integer,bytea)'::regprocedure
                );
                receipt_fields text := $old$r.scheduled_event_id,r.attempt,r.token_digest$old$;
                boundary text := $old$AND source_grant.revoked_at IS NOT NULL$old$;
                ended text := chr(10) || '            )' || chr(10);
        BEGIN
            IF length(definition)-length(replace(definition,receipt_fields,''))<>length(receipt_fields)
               OR length(definition)-length(replace(definition,boundary,''))<>length(boundary)
               OR length(definition)-length(replace(definition,'SELECT EXISTS (',''))<>length('SELECT EXISTS (')
               OR length(definition)-length(replace(definition,ended,''))<>length(ended) THEN
                RAISE EXCEPTION 'Unexpected HANDOFF source stop definition';
            END IF;
            definition := replace(definition,receipt_fields,
                $new$r.scheduled_event_id,r.attempt,r.token_digest,r.native_start_request_id,r.native_start_stamp$new$);
            definition := replace(definition,'SELECT EXISTS (','WITH proof AS MATERIALIZED (SELECT EXISTS (');
            definition := replace(definition,ended,$new$
            ) AS allowed)
            SELECT CASE WHEN allowed AND NULLIF(current_setting('app.handoff_timeout_attempt',true),'') IS NOT NULL
                   THEN set_config('app.handoff_timeout_verified','true',true)='true'
                   ELSE allowed END FROM proof;
$new$);
            EXECUTE replace(definition,boundary,$new$AND source_grant.revoked_at IS NOT NULL
                  AND (
                    (NULLIF(current_setting('app.handoff_timeout_attempt',true),'') IS NULL
                     AND NULLIF(current_setting('app.handoff_timeout_start_request_id',true),'') IS NULL)
                    OR (
                      (issued.attempt::text,issued.native_start_request_id::text)=
                          (NULLIF(current_setting('app.handoff_timeout_attempt',true),''),
                           NULLIF(current_setting('app.handoff_timeout_start_request_id',true),''))
                      AND issued.native_start_stamp IS NOT NULL
                      AND (scheduled_ref,cancellation_ref,source_ref,dispatch_ref)=
                          (issued.scheduled_event_id,cancelled.event_id,source.id,origin.id)
                      AND attempt_ref IS NULL AND digest_ref IS NULL
                      AND source.status='CANCEL_REQUESTED' AND source.result_ref IS NULL
                      AND source_grant.scope_snapshot->'tools'='[]'::jsonb
                      AND NOT EXISTS (SELECT 1 FROM agents.worker_results result WHERE result.worker_run_id=source.id)
                      AND NOT EXISTS (SELECT 1 FROM execution.worker_run_grants grant_row
                          WHERE grant_row.worker_run_id=source.id AND grant_row.revoked_at IS NULL)
                      AND NOT EXISTS (
                          SELECT 1 FROM execution.worker_budget_reservations hold
                          LEFT JOIN execution.worker_budget_settlements done ON done.reservation_id=hold.id
                          WHERE hold.worker_run_id=source.id AND done.reservation_id IS NULL
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM execution.product_model_budget_reservations hold
                          LEFT JOIN execution.product_model_budget_settlements done ON done.reservation_id=hold.id
                          WHERE hold.worker_run_id=source.id AND done.reservation_id IS NULL
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM platform.model_admission_calls call
                          WHERE call.request_ref=origin.id::text AND call.status='IN_FLIGHT'
                      )
                    )
                  )$new$);
        END
        $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix for committed HANDOFF timeout observations.")
