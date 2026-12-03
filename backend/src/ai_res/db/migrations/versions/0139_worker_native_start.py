"""Bind the accepted Temporal start to the immutable Worker issuance receipt."""

from alembic import op

revision = "ac312dc00139"
down_revision = "ac312dc00138"
branch_labels = None
depends_on = None

_BINDING = "uuid,uuid,uuid,uuid,uuid,uuid,text,text,bytea,bigint,integer"
_DECLARATION = "last_issued platform.worker_activity_receipts%ROWTYPE;"
_NATIVE_DECLARATION = """last_issued platform.worker_activity_receipts%ROWTYPE;
            start_request uuid := NULLIF(current_setting('app.worker_native_start_request_id',true),'')::uuid;
            start_stamp integer := NULLIF(current_setting('app.worker_native_start_stamp',true),'')::integer;"""
_VALIDATION = "IF octet_length(digest) IS DISTINCT FROM 32"
_NATIVE_VALIDATION = """IF (start_request IS NULL)<>(start_stamp IS NULL) OR start_stamp<0 THEN
                RETURN false;
            END IF;
            IF octet_length(digest) IS DISTINCT FROM 32"""
_RETRY = "RETURN last_issued.token_digest=digest;"
_NATIVE_RETRY = """IF last_issued.token_digest IS DISTINCT FROM digest THEN
                    RETURN false;
                END IF;
                IF start_request IS NOT NULL THEN
                    IF (last_issued.native_start_request_id,last_issued.native_start_stamp)
                       IS DISTINCT FROM (start_request,start_stamp) THEN
                        RETURN false;
                    END IF;
                    PERFORM set_config('app.worker_native_start_verified','true',true);
                END IF;
                RETURN true;"""
_INSERT = """token_digest,assignment_id,workflow_run_id,namespace,activity_id,scheduled_event_id,attempt
            ) VALUES (digest,assignment_ref,workflow_run_ref,namespace_ref,activity_ref,event_ref,attempt_ref)
            ON CONFLICT DO NOTHING;
            RETURN FOUND;"""
_NATIVE_INSERT = """token_digest,assignment_id,workflow_run_id,namespace,activity_id,scheduled_event_id,attempt,
                native_start_request_id,native_start_stamp
            ) VALUES (digest,assignment_ref,workflow_run_ref,namespace_ref,activity_ref,event_ref,attempt_ref,start_request,start_stamp)
            ON CONFLICT DO NOTHING;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            IF start_request IS NOT NULL THEN
                PERFORM set_config('app.worker_native_start_verified','true',true);
            END IF;
            RETURN true;"""


def _replace_registration(*, forward: bool) -> None:
    substitutions = (
        (_DECLARATION, _NATIVE_DECLARATION), (_VALIDATION, _NATIVE_VALIDATION),
        (_RETRY, _NATIVE_RETRY), (_INSERT, _NATIVE_INSERT),
    )
    pairs = ",".join(
        f"($marker${old}$marker$, $marker${new}$marker$)"
        for old, new in (substitutions if forward else tuple((target, source) for source, target in substitutions))
    )
    # Every substitution is a fixed migration literal.
    op.execute(f"""
        DO $migration$
        DECLARE definition text := pg_get_functiondef('platform.register_worker_activity({_BINDING})'::regprocedure);
                replacement record;
        BEGIN
            FOR replacement IN SELECT * FROM (VALUES {pairs}) AS changes(old, new) LOOP
                IF length(definition)-length(replace(definition,replacement.old,''))<>length(replacement.old) THEN
                    RAISE EXCEPTION 'Unexpected Worker registration definition';
                END IF;
                definition := replace(definition,replacement.old,replacement.new);
            END LOOP;
            EXECUTE definition;
        END
        $migration$;
    """)  # noqa: S608


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.worker_activity_receipts ADD COLUMN native_start_request_id uuid,
            ADD COLUMN native_start_stamp integer,
            ADD CONSTRAINT ck_worker_native_start_pair CHECK (
                (native_start_request_id IS NULL AND native_start_stamp IS NULL)
                OR (native_start_request_id IS NOT NULL AND native_start_stamp IS NOT NULL AND native_start_stamp>=0)
            );
    """)
    _replace_registration(forward=True)


def downgrade() -> None:
    op.execute("""
        LOCK TABLE platform.worker_activity_receipts IN ACCESS EXCLUSIVE MODE;
        DO $migration$ BEGIN
            PERFORM set_config('app.migration_mode','on',true);
            IF EXISTS (SELECT 1 FROM platform.worker_activity_receipts WHERE native_start_request_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade requires preservation of native Worker start receipts';
            END IF;
        END $migration$;
    """)
    _replace_registration(forward=False)
    op.execute("""
        ALTER TABLE platform.worker_activity_receipts DROP CONSTRAINT ck_worker_native_start_pair,
            DROP COLUMN native_start_request_id, DROP COLUMN native_start_stamp;
    """)
