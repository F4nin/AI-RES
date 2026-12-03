"""Distinguish prepared observed calls from calls that may have been sent.

Revision ID: 731ae6b80099
Revises: 5c44e7810098
"""
from alembic import op

revision = "731ae6b80099"
down_revision = "5c44e7810098"
branch_labels = None
depends_on = None

_TRANSITION = "platform.transition_observed_model_dispatch(uuid,uuid,integer,integer,bigint,text,bytea,boolean,uuid)"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE platform.model_admission_calls ADD COLUMN dispatch_phase text NOT NULL DEFAULT 'LEGACY';
        ALTER TABLE platform.model_admission_calls
            DROP CONSTRAINT ck_mcall_status, DROP CONSTRAINT ck_mcall_final,
            ADD CONSTRAINT ck_mcall_status CHECK (status IN ('IN_FLIGHT','VALIDATED','BLOCKED','NOT_DISPATCHED')),
            ADD CONSTRAINT ck_mcall_dispatch_phase CHECK (
                dispatch_phase IN ('LEGACY','PREPARED','CLAIMED')
                AND (status<>'NOT_DISPATCHED' OR dispatch_phase='PREPARED')
                AND (dispatch_phase<>'PREPARED' OR status IN ('IN_FLIGHT','NOT_DISPATCHED'))
            ),
            ADD CONSTRAINT ck_mcall_final CHECK (
                (status='IN_FLIGHT' AND finalized_at IS NULL AND observed_sha256 IS NULL)
                OR (status='VALIDATED' AND finalized_at IS NOT NULL AND observed_sha256 IS NOT NULL)
                OR (status='BLOCKED' AND finalized_at IS NOT NULL)
                OR (status='NOT_DISPATCHED' AND finalized_at IS NOT NULL AND observed_sha256 IS NULL)
            );
        GRANT INSERT(dispatch_phase) ON platform.model_admission_calls TO ai_res_api_group;

        ALTER TABLE platform.model_admission_audit
            DROP CONSTRAINT ck_maa_type, DROP CONSTRAINT ck_maa_reason, DROP CONSTRAINT ck_maa_event_reason,
            ADD CONSTRAINT ck_maa_type CHECK (event_type IN ('BEGIN','VALIDATED','BLOCKED','DISPATCH_CLAIMED','NOT_DISPATCHED')),
            ADD CONSTRAINT ck_maa_reason CHECK (reason_code IN (
                'RESERVED','MATCH','IDENTITY_MISMATCH','MALFORMED_OBSERVATION','DISPATCH_CLAIMED','PREFLIGHT_REFUSED'
            )),
            ADD CONSTRAINT ck_maa_event_reason CHECK (
                (event_type='BEGIN' AND reason_code='RESERVED') OR (event_type='VALIDATED' AND reason_code='MATCH')
                OR (event_type='BLOCKED' AND reason_code IN ('IDENTITY_MISMATCH','MALFORMED_OBSERVATION'))
                OR (event_type='DISPATCH_CLAIMED' AND reason_code='DISPATCH_CLAIMED')
                OR (event_type='NOT_DISPATCHED' AND reason_code='PREFLIGHT_REFUSED')
            );

        CREATE OR REPLACE FUNCTION platform.guard_model_admission_call() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF TG_OP='INSERT' THEN
                IF NEW.status<>'IN_FLIGHT' OR NEW.finalized_at IS NOT NULL OR NEW.observed_sha256 IS NOT NULL
                    OR NEW.dispatch_phase NOT IN ('LEGACY','PREPARED') THEN
                    RAISE EXCEPTION 'admission call starts unresolved' USING ERRCODE='integrity_constraint_violation';
                END IF;
            ELSIF OLD.status<>'IN_FLIGHT' OR
              (to_jsonb(NEW)-'status'-'observed_sha256'-'finalized_at'-'dispatch_phase') IS DISTINCT FROM
              (to_jsonb(OLD)-'status'-'observed_sha256'-'finalized_at'-'dispatch_phase') THEN
                RAISE EXCEPTION 'admission call binding and terminal evidence are immutable' USING ERRCODE='integrity_constraint_violation';
            ELSIF OLD.dispatch_phase='PREPARED' THEN
                IF current_user<>'ai_res_owner' OR NOT (
                    (NEW.dispatch_phase='CLAIMED' AND NEW.status='IN_FLIGHT')
                    OR (NEW.dispatch_phase='PREPARED' AND NEW.status='NOT_DISPATCHED')
                ) THEN
                    RAISE EXCEPTION 'prepared admission requires its dispatch command' USING ERRCODE='integrity_constraint_violation';
                END IF;
            ELSIF NEW.dispatch_phase<>OLD.dispatch_phase OR NEW.status NOT IN ('VALIDATED','BLOCKED') THEN
                RAISE EXCEPTION 'admission cannot change its dispatch phase' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;

        CREATE FUNCTION platform.guard_model_dispatch_audit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        DECLARE
            receipt record;
        BEGIN
            SELECT c.status,c.dispatch_phase INTO receipt FROM platform.model_admission_calls c
            WHERE (c.profile_id,c.id)=(NEW.profile_id,NEW.call_id);
            IF NEW.event_type IN ('DISPATCH_CLAIMED','NOT_DISPATCHED') THEN
                IF current_user<>'ai_res_owner' OR NOT FOUND OR NOT (
                    (NEW.event_type='DISPATCH_CLAIMED' AND (receipt.status,receipt.dispatch_phase)=('IN_FLIGHT','CLAIMED'))
                    OR (NEW.event_type='NOT_DISPATCHED' AND receipt.status='NOT_DISPATCHED')
                ) THEN RAISE EXCEPTION 'dispatch audit requires its owning command' USING ERRCODE='insufficient_privilege'; END IF;
            ELSIF FOUND AND receipt.dispatch_phase<>'LEGACY' AND NEW.event_type<>receipt.status THEN
                RAISE EXCEPTION 'dispatch audit does not match its receipt' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $body$;
        REVOKE ALL ON FUNCTION platform.guard_model_dispatch_audit() FROM PUBLIC;
        CREATE TRIGGER trg_model_dispatch_audit BEFORE INSERT ON platform.model_admission_audit
            FOR EACH ROW WHEN (NEW.event_type<>'BEGIN') EXECUTE FUNCTION platform.guard_model_dispatch_audit();

        CREATE FUNCTION platform.require_model_dispatch_audit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $body$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM platform.model_admission_audit a WHERE (a.profile_id,a.call_id)=(NEW.profile_id,NEW.id)
                  AND a.event_type=CASE WHEN NEW.status='IN_FLIGHT' THEN 'DISPATCH_CLAIMED' ELSE NEW.status END
            ) THEN
                RAISE EXCEPTION 'dispatch transition requires matching audit' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $body$;
        REVOKE ALL ON FUNCTION platform.require_model_dispatch_audit() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER trg_require_model_dispatch_audit AFTER UPDATE ON platform.model_admission_calls
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.dispatch_phase<>'LEGACY')
            EXECUTE FUNCTION platform.require_model_dispatch_audit();

        CREATE FUNCTION platform.transition_observed_model_dispatch(
            profile_ref uuid, call_ref uuid, profile_version_ref integer, generation_ref integer,
            sequence_ref bigint, request_ref_value text, expectation_digest bytea, claim boolean, audit_ref uuid
        ) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
        DECLARE
            current_control record;
            receipt record;
        BEGIN
            IF current_setting('app.model_profile_id',true) IS DISTINCT FROM profile_ref::text
               OR claim IS NULL OR audit_ref IS NULL OR current_setting('transaction_isolation')<>'read committed'
               OR current_setting('session_replication_role')<>'origin' OR NOT EXISTS (
                   SELECT 1 FROM pg_trigger t WHERE t.tgrelid='platform.model_profiles'::regclass
                     AND t.tgname='trg_model_profiles_lifecycle_fence' AND NOT t.tgisinternal AND t.tgenabled IN ('O','A')
                     AND t.tgtype=19 AND t.tgnargs=0 AND t.tgattr=''::int2vector AND t.tgqual IS NULL
                     AND t.tgfoid=to_regprocedure('platform.fence_model_profile_lifecycle()')
               ) THEN RETURN false; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            SELECT c.current_generation,c.blocked INTO current_control
            FROM platform.model_admission_controls c WHERE c.profile_id=profile_ref FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;

            SELECT c.status,c.dispatch_phase INTO receipt FROM platform.model_admission_calls c
            JOIN platform.model_admission_versions v ON (v.profile_id,v.generation,v.expectation_sha256)=
                (c.profile_id,c.generation,c.expected_sha256)
            WHERE (c.profile_id,c.id,v.profile_version,c.generation,c.call_sequence,c.request_ref,c.expected_sha256)=
                (profile_ref,call_ref,profile_version_ref,generation_ref,sequence_ref,request_ref_value,expectation_digest)
            FOR NO KEY UPDATE OF c;
            IF NOT FOUND OR receipt.dispatch_phase<>'PREPARED' THEN RETURN false; END IF;
            IF NOT claim AND receipt.status='NOT_DISPATCHED' THEN RETURN true; END IF;
            IF receipt.status<>'IN_FLIGHT' THEN RETURN false; END IF;

            IF claim THEN
                IF current_control.current_generation<>generation_ref OR current_control.blocked OR NOT EXISTS (
                    SELECT 1 FROM platform.model_profiles p WHERE p.id=profile_ref AND p.profile_version=profile_version_ref
                      AND p.identity_mode='FLASH_OBSERVED' AND p.provider='deepseek' AND p.provider_model_id='deepseek-flash'
                      AND p.pinned_model_version IS NULL AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
                      AND (p.deprecated_at IS NULL OR p.deprecated_at>clock_timestamp())
                ) THEN RETURN false; END IF;
                UPDATE platform.model_admission_calls SET dispatch_phase='CLAIMED' WHERE id=call_ref;
            ELSE
                UPDATE platform.model_admission_calls SET status='NOT_DISPATCHED',finalized_at=clock_timestamp() WHERE id=call_ref;
            END IF;
            INSERT INTO platform.model_admission_audit(id,profile_id,call_id,event_type,reason_code,writer_role)
            VALUES (audit_ref,profile_ref,call_ref,CASE WHEN claim THEN 'DISPATCH_CLAIMED' ELSE 'NOT_DISPATCHED' END,
                    CASE WHEN claim THEN 'DISPATCH_CLAIMED' ELSE 'PREFLIGHT_REFUSED' END,session_user);
            RETURN true;
        END $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_TRANSITION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_TRANSITION} TO ai_res_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve observed dispatch evidence.")
