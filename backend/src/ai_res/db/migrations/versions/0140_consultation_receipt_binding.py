"""Return native start metadata through the existing consultation authorization."""

from alembic import op

revision = "ac312dc00140"
down_revision = "ac312dc00139"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Preserve the identity, grants, projection shape and wire digest of the only
    # Worker consultation function. The application consumes a transaction-local
    # value that is cleared at entry and produced only for an accepted projection.
    op.execute("""
        DO $migration$
        DECLARE definition text := pg_get_functiondef(
                    'platform.read_worker_consultation_projection(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,uuid)'::regprocedure
                );
                start_boundary text := $old$selection jsonb;
        BEGIN$old$;
                end_boundary text := $old$              );
        END$old$;
        BEGIN
            IF length(definition)-length(replace(definition,start_boundary,''))<>length(start_boundary)
               OR length(definition)-length(replace(definition,end_boundary,''))<>length(end_boundary) THEN
                RAISE EXCEPTION 'Unexpected Worker consultation projection definition';
            END IF;
            definition := replace(definition,start_boundary,$new$selection jsonb;
            native_receipt text;
        BEGIN
            PERFORM set_config('app.worker_consultation_native_receipt','',true);$new$);
            definition := replace(definition,end_boundary,$new$              );

            IF FOUND THEN
                SELECT jsonb_build_object(
                    'namespace',receipt.namespace,'workflow_run_id',receipt.workflow_run_id,
                    'scheduled_event_id',receipt.scheduled_event_id,'attempt',receipt.attempt,
                    'start_request_id',receipt.native_start_request_id,'stamp',receipt.native_start_stamp
                )::text INTO native_receipt
                FROM platform.worker_activity_receipts receipt
                WHERE receipt.assignment_id=assignment_ref AND receipt.token_digest=digest
                  AND receipt.native_start_request_id IS NOT NULL AND receipt.native_start_stamp IS NOT NULL;
                IF native_receipt IS NOT NULL THEN
                    PERFORM set_config('app.worker_consultation_native_receipt',native_receipt,true);
                END IF;
            END IF;
        END$new$);
            EXECUTE definition;
        END
        $migration$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve exact CONSULTATION authorization.")
