"""Record the exact native Worker Activity issued before delivering a task token.

Revision ID: e5f9bd840c72
Revises: c8e72a0619bd
"""
from alembic import op

revision = "e5f9bd840c72"
down_revision = "c8e72a0619bd"
branch_labels = None
depends_on = None

_REGISTER = "platform.register_worker_activity(uuid,uuid,uuid,uuid,uuid,uuid,text,text,bytea,bigint,integer)"
_CHECK = "platform.check_worker_activity_reply(uuid,uuid,text,text,bytea,bigint,integer,text,uuid)"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.platform_auth_events
            DROP CONSTRAINT ck_platform_auth_reason,
            ADD CONSTRAINT ck_platform_auth_reason CHECK ((
                (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
                OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                    'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                    'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY'))
                OR (action='AUTHORIZE_ASSIGNED_DELIVERY' AND reason IN ('AUTHORIZED','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED'))
            ) IS TRUE);
        ALTER POLICY p_platform_auth_events_insert ON platform.platform_auth_events WITH CHECK ((
            (reason IN ('INVALID_CREDENTIAL','EXPIRED_OR_REPLAY','ASSIGNMENT_DENIED','INVALID_REQUEST') AND action IS NULL)
            OR (reason='AUTHORIZED' AND action IN ('AUTHORIZE_START','REGISTER_TASK','CHECK_TASK',
                'AUTHORIZE_RECONCILIATION_DESCRIBE','AUTHORIZE_BOUND_STATUS','AUTHORIZE_BOUND_CANCEL',
                'AUTHORIZE_WORKER_SCHEDULE','REGISTER_WORKER_ACTIVITY','CHECK_WORKER_ACTIVITY_REPLY'))
        ) IS TRUE);
        CREATE TABLE platform.worker_activity_receipts (
            token_digest bytea PRIMARY KEY CHECK (octet_length(token_digest)=32),
            assignment_id uuid NOT NULL REFERENCES platform.worker_dispatch_assignments(id),
            workflow_run_id uuid NOT NULL,
            namespace text NOT NULL,
            activity_id text NOT NULL,
            scheduled_event_id bigint NOT NULL CHECK (scheduled_event_id>0),
            attempt integer NOT NULL CHECK (attempt>0),
            issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (assignment_id,attempt)
        );
        ALTER TABLE platform.worker_activity_receipts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE platform.worker_activity_receipts FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_worker_activity_receipts_owner ON platform.worker_activity_receipts TO ai_res_owner
        USING (coalesce(current_setting('app.migration_mode',true),'')='on')
        WITH CHECK (coalesce(current_setting('app.migration_mode',true),'')='on');
        CREATE TRIGGER trg_worker_activity_receipt_immutable BEFORE UPDATE OR DELETE ON platform.worker_activity_receipts
        FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
    """)
    op.execute("""
        CREATE FUNCTION platform.register_worker_activity(
            assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid,
            evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text,
            digest bytea, event_ref bigint, attempt_ref integer
        ) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            last_issued platform.worker_activity_receipts%ROWTYPE;
        BEGIN
            IF octet_length(digest) IS DISTINCT FROM 32 OR event_ref IS NULL OR event_ref<=0
               OR attempt_ref IS NULL OR attempt_ref<=0 THEN
                RETURN false;
            END IF;
            PERFORM 1 FROM platform.worker_dispatch_assignments WHERE id=assignment_ref FOR UPDATE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            SELECT * INTO last_issued FROM platform.worker_activity_receipts
            WHERE assignment_id=assignment_ref ORDER BY attempt DESC LIMIT 1;
            IF last_issued.token_digest IS NOT NULL THEN
                IF last_issued.scheduled_event_id<>event_ref OR last_issued.attempt>attempt_ref THEN
                    RETURN false;
                END IF;
            END IF;
            IF NOT platform.matches_worker_dispatch(
                assignment_ref,operation_ref,workflow_run_ref,worker_run_ref,evaluation_ref,grant_ref,namespace_ref,activity_ref
            ) AND NOT (last_issued.token_digest IS NOT NULL AND EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=parent.operation_id
                    AND w.organization_id=parent.organization_id AND w.project_id=parent.project_id
                JOIN operations.operations o ON o.id=w.operation_id AND o.organization_id=w.organization_id AND o.project_id=w.project_id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                WHERE a.id=assignment_ref AND o.id=operation_ref AND w.id=worker_run_ref
                  AND parent.workflow_run_id=workflow_run_ref AND parent.namespace=namespace_ref
                  AND last_issued.workflow_run_id=workflow_run_ref AND last_issued.namespace=namespace_ref
                  AND last_issued.activity_id=activity_ref AND parent.revoked_at IS NULL AND o.status='RUNNING'
                  AND a.evaluation_id=evaluation_ref AND a.grant_id=grant_ref
                  AND w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED')
                  AND w.started_with_readiness_evaluation_id=evaluation_ref
                  AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
            )) THEN
                RETURN false;
            END IF;
            IF last_issued.attempt=attempt_ref THEN
                RETURN last_issued.token_digest=digest;
            END IF;
            INSERT INTO platform.worker_activity_receipts(
                token_digest,assignment_id,workflow_run_id,namespace,activity_id,scheduled_event_id,attempt
            ) VALUES (digest,assignment_ref,workflow_run_ref,namespace_ref,activity_ref,event_ref,attempt_ref)
            ON CONFLICT DO NOTHING;
            RETURN FOUND;
        END
        $body$;

        CREATE FUNCTION platform.check_worker_activity_reply(
            operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text,
            digest bytea, event_ref bigint, attempt_ref integer, outcome text, worker_result_ref uuid
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_activity_receipts r
                JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=parent.operation_id
                    AND w.organization_id=parent.organization_id AND w.project_id=parent.project_id
                WHERE r.token_digest=digest AND r.workflow_run_id=workflow_run_ref
                  AND r.namespace=namespace_ref AND r.activity_id=activity_ref AND r.scheduled_event_id=event_ref
                  AND r.attempt=attempt_ref AND parent.operation_id=operation_ref
                  AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                                  WHERE newer.assignment_id=r.assignment_id AND newer.attempt>r.attempt)
                  AND (
                    (outcome IN ('FAILED','CANCELLED') AND worker_result_ref IS NULL)
                    OR (outcome='COMPLETED'
                      AND w.status IN ('RUNNING','RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING','COMPLETED')
                      AND w.started_with_readiness_evaluation_id=a.evaluation_id
                      AND EXISTS (SELECT 1 FROM agents.worker_results result
                                  WHERE result.id=worker_result_ref AND result.worker_run_id=w.id
                                    AND result.organization_id=w.organization_id AND result.project_id=w.project_id))
                  )
            )
        $body$;
    """)
    for signature in (_REGISTER, _CHECK):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO ai_res_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve Worker Activity issuance evidence.")
