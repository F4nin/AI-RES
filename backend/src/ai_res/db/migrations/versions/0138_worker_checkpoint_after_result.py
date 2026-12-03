"""Scope post-result Worker checkpoint writes to their exact current attempt."""

from alembic import op

revision = "ac312dc00138"
down_revision = "ac312dc00137"
branch_labels = None
depends_on = None

_BINDING = "uuid,uuid,uuid,uuid,uuid,bytea,timestamptz"


def upgrade() -> None:
    # Derive the action-aware versions from the live definitions, including
    # the QA admission guard from 0096. The original callers keep their SQL.
    op.execute("""
        DO $migration$
        DECLARE
            spec record;
            definition text;
            replaced text;
            old_status text := $old$w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED')$old$;
            checkpoint_status text := $new$(
                  w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED')
                  OR (w.status IN ('VALIDATING','REVIEW_PENDING')
                      AND action_ref IN ('worker_run.checkpoint_write','worker_run.checkpoint_pending_writes'))
              )
              AND (w.status IN ('STARTING','RUNNING')
                   OR action_ref IN ('worker_run.checkpoint_read','worker_run.checkpoint_list')
                   OR (result.id IS NOT NULL AND w.result_ref->>'id'=result.id::text))
              AND action_ref IN ('worker_run.checkpoint_read','worker_run.checkpoint_list',
                                 'worker_run.checkpoint_write','worker_run.checkpoint_pending_writes')
              AND g.scope_snapshot->'actions' ? action_ref$new$;
        BEGIN
            FOR spec IN SELECT * FROM (VALUES
                ('resolve_worker_input_resume', '', 'credential_expires timestamp with time zone)', '', '', 1),
                ('lock_worker_input_resume', '', 'credential_expires timestamp with time zone)',
                 'digest,credential_expires', 'digest,credential_expires,action_ref', 2),
                ('resolve_worker_input_policy_facts', ',boolean', 'first_input boolean)',
                 'credential_expires))' || chr(10) || '                  ELSE false',
                 'credential_expires,action_ref))' || chr(10) || '                  ELSE false', 1),
                ('lock_worker_input_resources', ',boolean', 'first_input boolean)',
                 'digest,credential_expires,first_input', 'digest,credential_expires,first_input,action_ref', 2)
            ) AS specs(name, types, last_argument, old_marker, new_marker, expected) LOOP
                definition := pg_get_functiondef(
                    ('platform.' || spec.name || '(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz' || spec.types || ')')::regprocedure
                );
                replaced := replace(definition, spec.last_argument, rtrim(spec.last_argument, ')') || ', action_ref text)');
                IF replaced=definition THEN RAISE EXCEPTION 'Unexpected signature for %', spec.name; END IF;
                definition := replaced;
                IF spec.name='resolve_worker_input_resume' THEN
                    replaced := replace(definition, old_status, '');
                    IF length(definition)-length(replaced)<>length(old_status) THEN
                        RAISE EXCEPTION 'Unexpected Worker resume status predicate';
                    END IF;
                    definition := replace(definition, old_status, checkpoint_status);
                ELSE
                    replaced := replace(definition, spec.old_marker, '');
                    IF length(definition)-length(replaced)<>length(spec.old_marker)*spec.expected THEN
                        RAISE EXCEPTION 'Unexpected Worker checkpoint binding call in %', spec.name;
                    END IF;
                    definition := replace(definition, spec.old_marker, spec.new_marker);
                    IF spec.name='resolve_worker_input_policy_facts' THEN
                        definition := replace(definition, 'WHEN true THEN EXISTS', 'WHEN true THEN action_ref IS NULL AND EXISTS');
                    END IF;
                END IF;
                EXECUTE definition;
            END LOOP;
        END
        $migration$;
    """)
    for name in ("resolve_worker_input_resume", "lock_worker_input_resume",
                 "resolve_worker_input_policy_facts", "lock_worker_input_resources"):
        args = _BINDING if name.endswith("_resume") else _BINDING + ",boolean"
        signature = f"platform.{name}({args},text)"
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_worker_platform_api_group")

    op.execute("""
        CREATE OR REPLACE FUNCTION platform.matches_worker_checkpoint_action(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, action_ref text
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,action_ref
                )
            )
        $body$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve checkpoint authorization.")
