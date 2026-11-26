"""Track ReadinessEvaluation events independently of immutable evaluations.

Revision ID: e1b7ac9d0342
Revises: 95ce548ce5b0
"""
# ruff: noqa: E501, S608 -- static migration SQL with frozen identifiers
from alembic import op

revision = "e1b7ac9d0342"
down_revision = "95ce548ce5b0"
branch_labels = None
depends_on = None

OUTBOX_FUNCTION = """
CREATE OR REPLACE FUNCTION audit.assert_outbox_matches_event() RETURNS trigger LANGUAGE plpgsql AS $f$
DECLARE found boolean; op_id uuid; domain boolean := false; expected_source text; expected_subject text;
BEGIN  -- deferred to COMMIT: an outbox row without its event (or for another aggregate/sequence) is an orphan and rolls the whole transaction back
  IF NEW.aggregate_type = 'OPERATION' THEN
    SELECT EXISTS (SELECT 1 FROM operations.operation_events e WHERE e.event_id = NEW.event_id AND e.operation_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    op_id := NEW.aggregate_id;
    expected_source := 'urn:aires:operations'; expected_subject := 'operations/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'WORKER_RUN' THEN
    SELECT EXISTS (SELECT 1 FROM agents.worker_run_events e WHERE e.event_id = NEW.event_id AND e.worker_run_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    SELECT r.operation_id INTO op_id FROM agents.worker_runs r WHERE r.id = NEW.aggregate_id;
    expected_source := 'urn:aires:worker-runs'; expected_subject := 'worker-runs/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'READINESS_EVALUATION' THEN
    SELECT w.operation_id, EXISTS (
        SELECT 1 FROM execution.readiness_evaluation_events e
        WHERE e.event_id = NEW.event_id AND e.evaluation_id = ev.id AND e.aggregate_sequence = NEW.aggregate_sequence
          AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version
          AND e.data = NEW.envelope #> '{data,details}'
      ) INTO op_id, found
    FROM execution.readiness_evaluations ev JOIN agents.worker_runs w ON w.id = ev.worker_run_id
    WHERE ev.id = NEW.aggregate_id AND w.organization_id = NEW.organization_id AND w.project_id = NEW.project_id
      AND NEW.envelope #>> '{data,details,workerRunId}' = w.id::text
      AND NEW.envelope #>> '{data,details,taskId}' = w.task_id::text
      AND NEW.envelope #>> '{data,details,evaluationNumber}' = ev.evaluation_number::text;
    found := coalesce(found, false);
    expected_source := 'urn:aires:readiness-evaluations';
    expected_subject := 'readiness-evaluations/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'PROJECT' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM project.project_events e WHERE e.event_id = NEW.event_id AND e.project_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    expected_source := 'urn:aires:projects'; expected_subject := 'projects/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'EPIC' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM work.epic_events e WHERE e.event_id = NEW.event_id AND e.epic_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    expected_source := 'urn:aires:epics'; expected_subject := 'epics/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'REQUIREMENT' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM requirements.requirement_events e WHERE e.event_id = NEW.event_id AND e.requirement_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    expected_source := 'urn:aires:requirements'; expected_subject := 'requirements/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'MANAGER_INTERACTION' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM work.manager_interaction_events e WHERE e.event_id = NEW.event_id AND e.interaction_id = NEW.aggregate_id
                    AND e.aggregate_sequence = NEW.aggregate_sequence AND e.event_type = NEW.event_type AND e.schema_version = NEW.schema_version) INTO found;
    expected_source := 'urn:aires:manager-interactions'; expected_subject := 'manager-interactions/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'PLAN_VERSION' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM work.plan_version_events e WHERE e.event_id=NEW.event_id AND e.plan_version_id=NEW.aggregate_id
                    AND e.aggregate_sequence=NEW.aggregate_sequence AND e.event_type=NEW.event_type AND e.schema_version=NEW.schema_version) INTO found;
    expected_source := 'urn:aires:plan-versions'; expected_subject := 'plan-versions/' || NEW.aggregate_id::text;
  ELSIF NEW.aggregate_type = 'TASK' THEN
    domain := true;
    SELECT EXISTS (SELECT 1 FROM work.task_events e WHERE e.event_id=NEW.event_id AND e.task_id=NEW.aggregate_id
                    AND e.aggregate_sequence=NEW.aggregate_sequence AND e.event_type=NEW.event_type AND e.schema_version=NEW.schema_version) INTO found;
    expected_source := 'urn:aires:tasks'; expected_subject := 'tasks/' || NEW.aggregate_id::text;
  ELSE
    RAISE EXCEPTION 'outbox row % has aggregate_type % without an event-table mapping: extend audit.assert_outbox_matches_event in the revision that adds it', NEW.id, NEW.aggregate_type
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NOT found THEN
    RAISE EXCEPTION 'outbox row % does not describe an event of its aggregate (event %, % %, sequence %)', NEW.id, NEW.event_id, NEW.aggregate_type, NEW.aggregate_id, NEW.aggregate_sequence
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  -- the envelope is routed on by consumers and SSE: it must describe exactly this row's event and tenant (a forged envelope would be accepted otherwise)
  IF NEW.envelope ->> 'id' IS DISTINCT FROM NEW.event_id::text
     OR NEW.envelope ->> 'type' IS DISTINCT FROM (CASE WHEN domain THEN 'aires.' ELSE 'com.aires.' END) || NEW.event_type || '.v' || NEW.schema_version
     OR NEW.envelope #>> '{data,eventId}' IS DISTINCT FROM NEW.event_id::text
     OR NEW.envelope #>> '{data,organizationId}' IS DISTINCT FROM NEW.organization_id::text
     OR NEW.envelope #>> '{data,projectId}' IS DISTINCT FROM NEW.project_id::text
     OR NEW.envelope #>> '{data,aggregateType}' IS DISTINCT FROM NEW.aggregate_type
     OR NEW.envelope #>> '{data,aggregateId}' IS DISTINCT FROM NEW.aggregate_id::text
     OR NEW.envelope #>> '{data,aggregateSequence}' IS DISTINCT FROM NEW.aggregate_sequence::text
     OR NEW.envelope #>> '{data,operationId}' IS DISTINCT FROM op_id::text   -- NULL for the domain family: such an envelope carries no operationId
     OR NEW.envelope ->> 'subject' IS DISTINCT FROM expected_subject
     OR NEW.envelope ->> 'source' IS DISTINCT FROM expected_source
     OR NEW.envelope ->> 'dataschema' IS DISTINCT FROM 'urn:aires:schemas:' || (CASE WHEN domain THEN 'aires.' ELSE 'com.aires.' END) || NEW.event_type || '.v' || NEW.schema_version THEN
    RAISE EXCEPTION 'outbox row % has an envelope that does not match its event/tenant columns', NEW.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NULL;
END $f$;
"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE execution.readiness_event_streams (
            id uuid PRIMARY KEY REFERENCES execution.readiness_evaluations(id) ON DELETE RESTRICT,
            last_event_sequence bigint NOT NULL DEFAULT 0 CHECK (last_event_sequence >= 0),
            row_version bigint NOT NULL DEFAULT 1 CHECK (row_version > 0)
        );
        CREATE TABLE execution.readiness_evaluation_events (
            event_id uuid PRIMARY KEY,
            evaluation_id uuid NOT NULL REFERENCES execution.readiness_event_streams(id) ON DELETE RESTRICT,
            aggregate_sequence bigint NOT NULL CHECK (aggregate_sequence > 0),
            aggregate_version bigint NOT NULL CHECK (aggregate_version > 0),
            event_type text NOT NULL CHECK (event_type IN (
                'readiness_evaluation.requested', 'readiness_evaluation.completed', 'readiness_evaluation.blocked',
                'readiness_evaluation.stale', 'readiness_evaluation.evaluator_error'
            )),
            schema_version integer NOT NULL CHECK (schema_version = 1),
            source text NOT NULL,
            subject text NOT NULL,
            occurred_at timestamptz NOT NULL,
            correlation_id uuid NOT NULL,
            causation_id uuid,
            actor_type text NOT NULL CHECK (actor_type IN ('USER','MANAGER','SERVICE','SYSTEM')),
            actor_id uuid,
            reason_code text,
            from_status text,
            to_status text,
            data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
            UNIQUE (evaluation_id, aggregate_sequence),
            UNIQUE (evaluation_id, event_type)
        );
        CREATE TRIGGER trg_readiness_event_streams_keep_id BEFORE UPDATE ON execution.readiness_event_streams
        FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id');
        CREATE TRIGGER trg_readiness_evaluation_events_immutable BEFORE UPDATE OR DELETE ON execution.readiness_evaluation_events
        FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE CONSTRAINT TRIGGER trg_readiness_evaluation_events_sequence AFTER INSERT ON execution.readiness_evaluation_events
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous(
            'evaluation_id','execution.readiness_event_streams','execution.readiness_evaluation_events','evaluation_id');
        CREATE CONSTRAINT TRIGGER trg_readiness_event_streams_sequence
        AFTER INSERT OR UPDATE OF last_event_sequence ON execution.readiness_event_streams
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous(
            'id','execution.readiness_event_streams','execution.readiness_evaluation_events','evaluation_id');
        CREATE FUNCTION execution.guard_readiness_error_outcome() RETURNS trigger LANGUAGE plpgsql AS $f$
        BEGIN
            IF NEW.evaluation_status = 'EVALUATOR_ERROR' AND NEW.gate_outcome IS NOT NULL THEN
                RAISE EXCEPTION 'an evaluator error must have an absent outcome' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $f$;
        CREATE TRIGGER trg_readiness_error_outcome BEFORE INSERT ON execution.readiness_evaluations
        FOR EACH ROW EXECUTE FUNCTION execution.guard_readiness_error_outcome();
        GRANT UPDATE (row_version,last_event_sequence) ON execution.readiness_event_streams TO ai_res_api_group;
        INSERT INTO audit.aggregate_types(code) VALUES ('READINESS_EVALUATION');
    """)
    for name, identifier in (("readiness_event_streams", "id"), ("readiness_evaluation_events", "evaluation_id")):
        op.execute(f"ALTER TABLE execution.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE execution.{name} FORCE ROW LEVEL SECURITY")
        predicate = f"EXISTS (SELECT 1 FROM execution.readiness_evaluations ev WHERE ev.id=execution.{name}.{identifier})"
        op.execute(f"""
            CREATE POLICY p_{name}_tenant ON execution.{name} TO ai_res_api_group
            USING ({predicate}) WITH CHECK ({predicate});
            CREATE POLICY p_{name}_migration ON execution.{name} TO ai_res_owner
            USING (COALESCE(current_setting('app.migration_mode',true),'')='on')
            WITH CHECK (COALESCE(current_setting('app.migration_mode',true),'')='on');
            GRANT SELECT, INSERT ON execution.{name} TO ai_res_api_group;
        """)
    op.execute(OUTBOX_FUNCTION)


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to preserve immutable readiness evaluation events.")
