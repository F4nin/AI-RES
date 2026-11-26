-- AI RES design snapshot of ai_res_db at Alembic head (S04). Regenerate: make db-snapshot. Do not edit by hand.

-- CATALOG
-- ROLE ai_res_api LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_api_group NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_auditor LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_auditor_group NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_backup LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_checkpointer_group NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_consumer_group NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_event_consumer LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_model_admission_operator NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_outbox_dispatcher LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_outbox_group NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_platform_api LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_platform_api_group NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- ROLE ai_res_worker_platform_api LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS SET idle_in_transaction_session_timeout=30s, lock_timeout=2s, search_path=pg_catalog, statement_timeout=15s
-- ROLE ai_res_worker_platform_api_group NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
-- GRANT ai_res_api_group TO ai_res_api INHERIT=t SET=f
-- GRANT ai_res_auditor_group TO ai_res_auditor INHERIT=t SET=f
-- GRANT ai_res_consumer_group TO ai_res_event_consumer INHERIT=t SET=f
-- GRANT ai_res_outbox_group TO ai_res_outbox_dispatcher INHERIT=t SET=f
-- GRANT ai_res_owner TO ai_res_migrator INHERIT=f SET=t
-- GRANT ai_res_platform_api_group TO ai_res_platform_api INHERIT=t SET=f
-- GRANT ai_res_worker_platform_api_group TO ai_res_worker_platform_api INHERIT=t SET=f
-- DATABASE ACL ai_res_api=c/ai_res_owner,ai_res_auditor=c/ai_res_owner,ai_res_event_consumer=c/ai_res_owner,ai_res_migrator=c/ai_res_owner,ai_res_outbox_dispatcher=c/ai_res_owner,ai_res_owner=CTc/ai_res_owner,ai_res_platform_api=c/ai_res_owner,ai_res_worker_platform_api=c/ai_res_owner
-- PARAMETER ACL app.migration_mode ai_res_owner=s/postgres,postgres=sA/postgres

-- SCHEMA
SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

CREATE SCHEMA agents;

ALTER SCHEMA agents OWNER TO ai_res_owner;

CREATE SCHEMA artifacts;

ALTER SCHEMA artifacts OWNER TO ai_res_owner;

CREATE SCHEMA audit;

ALTER SCHEMA audit OWNER TO ai_res_owner;

CREATE SCHEMA context;

ALTER SCHEMA context OWNER TO ai_res_owner;

CREATE SCHEMA decisions;

ALTER SCHEMA decisions OWNER TO ai_res_owner;

CREATE SCHEMA execution;

ALTER SCHEMA execution OWNER TO ai_res_owner;

CREATE SCHEMA governance;

ALTER SCHEMA governance OWNER TO ai_res_owner;

CREATE SCHEMA iam;

ALTER SCHEMA iam OWNER TO ai_res_owner;

CREATE SCHEMA integrations;

ALTER SCHEMA integrations OWNER TO ai_res_owner;

CREATE SCHEMA knowledge;

ALTER SCHEMA knowledge OWNER TO ai_res_owner;

CREATE SCHEMA operations;

ALTER SCHEMA operations OWNER TO ai_res_owner;

CREATE SCHEMA organization;

ALTER SCHEMA organization OWNER TO ai_res_owner;

CREATE SCHEMA platform;

ALTER SCHEMA platform OWNER TO ai_res_owner;

CREATE SCHEMA project;

ALTER SCHEMA project OWNER TO ai_res_owner;

CREATE SCHEMA requirements;

ALTER SCHEMA requirements OWNER TO ai_res_owner;

CREATE SCHEMA sources;

ALTER SCHEMA sources OWNER TO ai_res_owner;

CREATE SCHEMA traceability;

ALTER SCHEMA traceability OWNER TO ai_res_owner;

CREATE SCHEMA work;

ALTER SCHEMA work OWNER TO ai_res_owner;

CREATE FUNCTION agents.assert_worker_run_started_ready() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE r record;
BEGIN  -- deferred to COMMIT: re-checks the start evaluation in its FINAL state, so inserting the evaluation after the run (same transaction) cannot bypass the Gate
  IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NULL; END IF;
  SELECT e.evaluation_number AS num, e.evaluation_status, e.gate_outcome, e.context_package_version_id AS cpv, e.worker_definition_version_id AS wdv, e.output_contract_version AS ocv
    INTO r FROM execution.readiness_evaluations e WHERE e.id = NEW.started_with_readiness_evaluation_id AND e.worker_run_id = NEW.id;
  IF NOT FOUND THEN RETURN NULL; END IF;  -- the composite FK reports absent or foreign evaluations
  IF r.evaluation_status <> 'COMPLETED' OR r.gate_outcome NOT IN ('READY', 'READY_WITH_LIMITATIONS') THEN
    RAISE EXCEPTION 'a WorkerRun may start only with a COMPLETED READY/READY_WITH_LIMITATIONS evaluation (got % / %)', r.evaluation_status, coalesce(r.gate_outcome, 'NULL')
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF r.cpv <> NEW.context_package_version_id OR r.wdv <> NEW.worker_definition_version_id OR r.ocv <> NEW.output_contract_version THEN
    RAISE EXCEPTION 'the start evaluation was computed for other ContextPackageVersion/WorkerDefinitionVersion/output contract than the run uses (stale evaluation)'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF EXISTS (SELECT 1 FROM execution.readiness_evaluations n WHERE n.worker_run_id = NEW.id AND n.evaluation_number > r.num) THEN
    RAISE EXCEPTION 'the start evaluation (number %) is not the latest of the run: a newer evaluation exists, so this one is stale', r.num  -- committed concurrently or inserted later in this transaction
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION agents.assert_worker_run_started_ready() OWNER TO ai_res_owner;

CREATE FUNCTION agents.assign_coordination_completion_event() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            NEW.coordination_completion_event_id := NULL;
            IF NEW.event_type='worker_run.completed'
                AND EXISTS (SELECT 1 FROM agents.worker_coordination_executions WHERE child_worker_run_id=NEW.worker_run_id) THEN
                NEW.coordination_completion_event_id := gen_random_uuid();
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.assign_coordination_completion_event() OWNER TO ai_res_owner;

CREATE FUNCTION agents.assign_worker_coordination_decision_event() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            SELECT CASE WHEN r.requested_event_id IS NOT NULL THEN gen_random_uuid() END
            INTO NEW.decision_event_id
            FROM agents.worker_coordination_requests r
            WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.request_id);
            IF NEW.decision_event_id IS NOT NULL THEN
                NEW.decided_at := clock_timestamp();
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.assign_worker_coordination_decision_event() OWNER TO ai_res_owner;

CREATE FUNCTION agents.assign_worker_coordination_requested_event() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            -- The proposal's client ID is Run-scoped; the persisted event identity is server-assigned.
            NEW.requested_event_id := gen_random_uuid();
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.assign_worker_coordination_requested_event() OWNER TO ai_res_owner;

CREATE FUNCTION agents.audit_worker_rework_decision() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            decision agents.worker_run_events%ROWTYPE;
            source_result_id uuid;
            review_id uuid;
            occurred text;
            expected_envelope jsonb;
        BEGIN
            IF TG_OP='INSERT' THEN
                RAISE EXCEPTION 'rework decision requires an existing run in review'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF OLD.status NOT IN ('REVIEW_PENDING','QA_PENDING')
                OR NEW.result_ref IS DISTINCT FROM OLD.result_ref
                OR OLD.started_at IS NULL OR NEW.started_at IS DISTINCT FROM OLD.started_at OR NEW.finished_at<OLD.started_at
                OR NEW.started_with_readiness_evaluation_id IS NULL
                OR (NEW.last_event_sequence,NEW.row_version)<>(OLD.last_event_sequence+1,OLD.row_version+1) THEN
                RAISE EXCEPTION 'rework decision requires an exact transition from review and the original result'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            SELECT event.* INTO decision FROM agents.worker_run_events event
            WHERE event.worker_run_id=NEW.id
              AND (event.aggregate_sequence,event.aggregate_version)=(NEW.last_event_sequence,NEW.row_version)
              AND (event.event_type,event.schema_version,event.from_status,event.to_status)=
                  ('worker_run.rework_required',1,OLD.status,'REWORK_REQUIRED')
              AND (event.source,event.subject)=('urn:aires:worker-runs','worker-runs/' || NEW.id::text)
              AND event.actor_type='MANAGER' AND event.actor_id IS NOT NULL
              AND event.occurred_at=NEW.finished_at AND event.occurred_at<=clock_timestamp()
              AND (event.occurred_at AT TIME ZONE 'UTC')>=timestamp '0001-01-01'
              AND (event.occurred_at AT TIME ZONE 'UTC')<timestamp '10000-01-01'
              AND event.data-ARRAY['reviewId','reworkReasonCodes','derivedRunRequired']='{}'::jsonb;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework decision requires canonical Manager history'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT result.id INTO source_result_id FROM agents.worker_results result
            WHERE (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                  (NEW.organization_id,NEW.project_id,NEW.id,NEW.output_contract_version)
              AND NEW.result_ref->>'id'=result.id::text;
            review_id := agents.worker_rework_review_ref(
                NEW.organization_id,NEW.project_id,NEW.id,source_result_id,decision.occurred_at,decision.data
            );
            IF review_id IS NULL THEN
                RAISE EXCEPTION 'rework decision requires exact recorded Review findings and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            occurred := to_char(decision.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',decision.event_id,'source',decision.source,'type','com.aires.worker_run.rework_required.v1',
                'subject',decision.subject,'time',occurred,'datacontenttype','application/json',
                'dataschema','urn:aires:schemas:com.aires.worker_run.rework_required.v1','data',jsonb_build_object(
                    'eventId',decision.event_id,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',NEW.id,
                    'aggregateSequence',decision.aggregate_sequence,'aggregateVersion',decision.aggregate_version,'organizationId',NEW.organization_id,
                    'projectId',NEW.project_id,'operationId',NEW.operation_id,'occurredAt',occurred,
                    'actor',jsonb_build_object('type',decision.actor_type,'id',decision.actor_id),'correlationId',decision.correlation_id,
                    'transition',jsonb_build_object('from',decision.from_status,'to',decision.to_status),'details',decision.data
                ) || jsonb_strip_nulls(jsonb_build_object('reasonCode',decision.reason_code,'causationId',decision.causation_id))
            );
            IF NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.event_id,queued.aggregate_sequence,queued.event_type,queued.schema_version)=
                    (decision.event_id,decision.aggregate_sequence,decision.event_type,1)
                  AND queued.envelope=expected_envelope
            ) THEN
                RAISE EXCEPTION 'rework decision requires its exact project Outbox event'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,clock_timestamp(),decision.actor_type,decision.actor_id,
                'WORKER_RUN_REWORK_REQUIRED','WORKER_RUN',NEW.id,'SUCCEEDED',decision.correlation_id,
                jsonb_build_object('workerResultId',source_result_id,'reviewId',review_id,'decisionEventId',decision.event_id));
            RETURN NULL;
        END $$;

ALTER FUNCTION agents.audit_worker_rework_decision() OWNER TO ai_res_owner;

CREATE FUNCTION agents.audit_worker_rework_lineage() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            derivation agents.worker_run_events%ROWTYPE;
            occurred text;
            expected_actor jsonb;
            expected_envelope jsonb;
        BEGIN
            SELECT event.* INTO derivation FROM agents.worker_run_events event
            WHERE event.worker_run_id=NEW.id AND event.aggregate_sequence=2
              AND (event.event_type,event.schema_version,event.causation_id)=('worker_run.derived',1,NEW.rework_source_event_id)
              AND (event.source,event.subject)=('urn:aires:worker-runs','worker-runs/' || NEW.id::text)
              AND event.actor_type IN ('SYSTEM','USER','MANAGER','SERVICE')
              AND event.from_status IS NULL AND event.to_status IS NULL AND event.reason_code IS NULL
              AND event.data=jsonb_build_object('sourceWorkerRunId',NEW.derived_from_worker_run_id,
                  'derivedWorkerRunId',NEW.id,'derivationReason','REWORK')
              AND EXISTS (SELECT 1 FROM agents.worker_run_events created WHERE created.worker_run_id=NEW.id
                  AND (created.aggregate_sequence,created.event_type,created.schema_version)=(1,'worker_run.created',1));
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework requires its exact created and derived history'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            occurred := to_char(derivation.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            expected_actor := jsonb_strip_nulls(jsonb_build_object('type',derivation.actor_type,'id',derivation.actor_id));
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',derivation.event_id,'source',derivation.source,'type','com.aires.worker_run.derived.v1',
                'subject',derivation.subject,'time',occurred,'datacontenttype','application/json',
                'dataschema','urn:aires:schemas:com.aires.worker_run.derived.v1','data',jsonb_build_object(
                    'eventId',derivation.event_id,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',NEW.id,
                    'aggregateSequence',2,'aggregateVersion',derivation.aggregate_version,'organizationId',NEW.organization_id,
                    'projectId',NEW.project_id,'occurredAt',occurred,'actor',expected_actor,'correlationId',derivation.correlation_id,
                    'operationId',NEW.operation_id,'causationId',NEW.rework_source_event_id,'details',derivation.data));
            IF NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.event_id,queued.aggregate_sequence,queued.event_type,queued.schema_version)=
                    (derivation.event_id,2,'worker_run.derived',1)
                  AND queued.envelope=expected_envelope
            ) OR NOT EXISTS (
                SELECT 1 FROM audit.outbox_events queued
                JOIN agents.worker_run_events created ON created.event_id=queued.event_id AND created.worker_run_id=NEW.id
                WHERE (queued.organization_id,queued.project_id,queued.aggregate_type,queued.aggregate_id,queued.destination)=
                    (NEW.organization_id,NEW.project_id,'WORKER_RUN',NEW.id,'aires.project.events')
                  AND (queued.aggregate_sequence,queued.event_type,queued.schema_version)=(1,'worker_run.created',1)
                  AND created.aggregate_sequence=1 AND created.correlation_id=derivation.correlation_id
                  AND created.data @> jsonb_build_object('taskId',NEW.task_id,'workerDefinitionVersionId',NEW.worker_definition_version_id,
                      'derivedFromWorkerRunId',NEW.derived_from_worker_run_id,'derivationReason','REWORK','attemptNumber',NEW.attempt_number)
                  AND queued.envelope#>'{data,details}'=created.data
                  AND queued.envelope#>>'{data,correlationId}'=created.correlation_id::text
                  AND queued.envelope#>>'{data,aggregateVersion}'=created.aggregate_version::text
                  AND (queued.envelope#>>'{data,causationId}') IS NOT DISTINCT FROM created.causation_id::text
                  AND queued.envelope#>'{data,actor}'=jsonb_strip_nulls(jsonb_build_object('type',created.actor_type,'id',created.actor_id))
            ) THEN
                RAISE EXCEPTION 'rework requires exact project Outbox events'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,clock_timestamp(),derivation.actor_type,derivation.actor_id,
                'WORKER_RUN_REWORK_CREATED','WORKER_RUN',NEW.id,'SUCCEEDED',derivation.correlation_id,
                jsonb_build_object('sourceWorkerRunId',NEW.derived_from_worker_run_id,'sourceEventId',NEW.rework_source_event_id));
            RETURN NULL;
        END $$;

ALTER FUNCTION agents.audit_worker_rework_lineage() OWNER TO ai_res_owner;

CREATE FUNCTION agents.bind_worker_rework_source() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            NEW.rework_source_event_id := NULL;
            IF NEW.derivation_reason IS DISTINCT FROM 'REWORK' THEN
                RETURN NEW;
            END IF;
            IF NEW.status<>'CREATED' OR NEW.started_at IS NOT NULL OR NEW.result_ref IS NOT NULL
                OR NEW.latest_readiness_evaluation_id IS NOT NULL OR NEW.started_with_readiness_evaluation_id IS NOT NULL
                OR NEW.workflow_id IS NOT NULL OR NEW.workflow_run_id IS NOT NULL OR NEW.execution_envelope_ref IS NOT NULL THEN
                RAISE EXCEPTION 'rework requires a fresh WorkerRun and its own readiness'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- A terminal source Operation requires a new root. Serialize this check with its transition.
            PERFORM 1 FROM operations.operations operation
            WHERE (operation.organization_id,operation.project_id)=(NEW.organization_id,NEW.project_id)
              AND operation.id IN (NEW.operation_id, (SELECT source.operation_id FROM agents.worker_runs source
                  WHERE (source.organization_id,source.project_id,source.id)=
                        (NEW.organization_id,NEW.project_id,NEW.derived_from_worker_run_id)))
            ORDER BY operation.id FOR SHARE;
            SELECT decision.event_id INTO NEW.rework_source_event_id
            FROM agents.worker_runs source_run
            JOIN operations.operations source_operation ON (source_operation.organization_id,source_operation.project_id,source_operation.id)=
                (source_run.organization_id,source_run.project_id,source_run.operation_id)
            JOIN operations.operations target_operation ON (target_operation.organization_id,target_operation.project_id,target_operation.id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id)
            JOIN agents.worker_run_events decision ON (decision.worker_run_id,decision.aggregate_sequence,decision.aggregate_version)=
                (source_run.id,source_run.last_event_sequence,source_run.row_version)
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (source_run.organization_id,source_run.project_id,source_run.id,source_run.output_contract_version)
            JOIN work.tasks target_task ON (target_task.organization_id,target_task.project_id,target_task.operation_id,target_task.id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.task_id)
            WHERE (source_run.organization_id,source_run.project_id,source_run.id)=
                  (NEW.organization_id,NEW.project_id,NEW.derived_from_worker_run_id)
              AND source_run.status='REWORK_REQUIRED' AND source_run.id<>NEW.id
              AND source_run.finished_at IS NOT NULL AND source_run.started_at IS NOT NULL
              AND source_run.started_with_readiness_evaluation_id IS NOT NULL
              AND source_run.result_ref->>'id'=result.id::text
              AND ((target_task.id,target_task.operation_id)=(source_run.task_id,source_run.operation_id)
                OR target_task.derived_from_task_id=source_run.task_id)
              AND (source_operation.status NOT IN ('SUCCEEDED','PARTIALLY_SUCCEEDED','FAILED','CANCELLED')
                OR (target_operation.id<>source_operation.id AND target_operation.parent_operation_id IS NULL))
              AND (decision.event_type,decision.schema_version,decision.to_status)=('worker_run.rework_required',1,'REWORK_REQUIRED')
              AND (decision.source,decision.subject)=('urn:aires:worker-runs','worker-runs/' || source_run.id::text)
              AND decision.from_status IN ('REVIEW_PENDING','QA_PENDING')
              AND decision.actor_type IN ('SYSTEM','USER','MANAGER','SERVICE')
              AND agents.worker_rework_review_ref(
                  source_run.organization_id,source_run.project_id,source_run.id,result.id,decision.occurred_at,decision.data
              ) IS NOT NULL;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework requires the exact source decision, result and task lineage'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.bind_worker_rework_source() OWNER TO ai_res_owner;

CREATE FUNCTION agents.count_outstanding_worker_coordination(org_ref uuid, project_ref uuid, source_run_ref uuid, excluded_request_ref uuid) RETURNS bigint
    LANGUAGE sql STABLE
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT count(*) FROM agents.worker_coordination_requests r
            LEFT JOIN agents.worker_coordination_manager_decisions m
                ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
            LEFT JOIN agents.worker_coordination_policy_decisions p
                ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=(r.organization_id,r.project_id,r.source_worker_run_id,r.id)
            WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(org_ref,project_ref,source_run_ref)
              AND r.id IS DISTINCT FROM excluded_request_ref
              AND m.outcome IS DISTINCT FROM 'REJECT' AND p.effect IS DISTINCT FROM 'DENY'
              AND NOT EXISTS (
                  SELECT 1 FROM agents.worker_coordination_executions binding
                  JOIN agents.worker_runs child
                    ON (child.organization_id,child.project_id,child.id,child.started_with_readiness_evaluation_id)=
                       (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id)
                  JOIN agents.worker_run_events accepted
                    ON (accepted.worker_run_id,accepted.aggregate_sequence,accepted.aggregate_version)=
                       (child.id,child.last_event_sequence,child.row_version)
                  JOIN agents.worker_results result
                    ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                       (child.organization_id,child.project_id,child.id,child.output_contract_version)
                  WHERE (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id)=
                        (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                    AND child.status='COMPLETED' AND binding.policy_effect='ALLOW'
                    AND (accepted.event_type,accepted.schema_version,accepted.to_status)=('worker_run.completed',1,'COMPLETED')
                    -- A 0091 marker also exists on valid PARTIAL; only a confirmed successful result releases the slot.
                    AND accepted.coordination_completion_event_id IS NOT NULL
                    AND (child.result_ref->>'id',accepted.data->>'resultRef',result.payload->>'resultStatus')=
                        (result.id::text,result.id::text,'COMPLETED')
              );
        $$;

ALTER FUNCTION agents.count_outstanding_worker_coordination(org_ref uuid, project_ref uuid, source_run_ref uuid, excluded_request_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION agents.guard_coordination_execution_facts() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE authority_deadline timestamptz;
        BEGIN
            PERFORM 1 FROM operations.operations o
            WHERE (o.organization_id,o.project_id)=(NEW.organization_id,NEW.project_id)
              AND o.id IN (SELECT w.operation_id FROM agents.worker_runs w
                           WHERE w.id IN (NEW.parent_worker_run_id,NEW.child_worker_run_id))
            ORDER BY o.id FOR SHARE OF o;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || w.worker_definition_version_id::text,0))
            FROM agents.worker_runs w
            WHERE (w.organization_id,w.project_id)=(NEW.organization_id,NEW.project_id)
              AND w.id IN (NEW.parent_worker_run_id,NEW.child_worker_run_id)
            ORDER BY w.worker_definition_version_id;
            PERFORM 1 FROM agents.worker_runs w
            WHERE (w.id,w.organization_id,w.project_id)=(NEW.parent_worker_run_id,NEW.organization_id,NEW.project_id)
            FOR NO KEY UPDATE OF w;
            PERFORM 1 FROM agents.worker_runs w
            WHERE (w.id,w.organization_id,w.project_id)=(NEW.child_worker_run_id,NEW.organization_id,NEW.project_id)
            FOR NO KEY UPDATE OF w;

            SELECT least(sg.expires_at,cg.expires_at,parent.deadline_at,child.deadline_at,lease.expires_at)
            INTO authority_deadline
            FROM agents.worker_coordination_requests request
            JOIN agents.worker_coordination_manager_decisions m ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            JOIN agents.worker_coordination_policy_decisions p ON (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id)=
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            JOIN agents.worker_runs parent ON (parent.id,parent.organization_id,parent.project_id)=
                (request.source_worker_run_id,request.organization_id,request.project_id)
            JOIN agents.worker_runs child ON (child.id,child.organization_id,child.project_id)=
                (NEW.child_worker_run_id,request.organization_id,request.project_id)
            JOIN operations.operations so ON (so.id,so.organization_id,so.project_id)=(parent.operation_id,parent.organization_id,parent.project_id)
            JOIN operations.operations co ON (co.id,co.organization_id,co.project_id)=(child.operation_id,child.organization_id,child.project_id)
            JOIN work.tasks st ON (st.id,st.operation_id,st.organization_id,st.project_id)=
                (parent.task_id,parent.operation_id,parent.organization_id,parent.project_id)
            JOIN work.tasks ct ON (ct.id,ct.operation_id,ct.organization_id,ct.project_id)=
                (child.task_id,child.operation_id,child.organization_id,child.project_id)
            JOIN agents.worker_definition_versions sd ON sd.id=parent.worker_definition_version_id
            JOIN agents.worker_definition_versions cd ON cd.id=child.worker_definition_version_id
            JOIN execution.worker_run_grants sg ON (sg.worker_run_id,sg.id)=(parent.id,request.source_grant_id)
            JOIN execution.worker_run_grants cg ON (cg.worker_run_id,cg.id)=(child.id,NEW.child_grant_id)
            JOIN execution.readiness_evaluations se ON (se.worker_run_id,se.id)=(parent.id,parent.started_with_readiness_evaluation_id)
            JOIN execution.readiness_evaluations ce ON (ce.worker_run_id,ce.id)=(child.id,NEW.child_evaluation_id)
            JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id,lease.id,lease.snapshot_hash)=
                (child.id,ce.id,NEW.child_lease_id,ce.snapshot_hash)
            JOIN execution.worker_run_budgets sb ON (sb.worker_run_id,sb.grant_id,sb.budget_profile_version)=(parent.id,sg.id,se.budget_profile_version)
            JOIN execution.worker_run_budgets cb ON (cb.worker_run_id,cb.grant_id,cb.budget_profile_version)=(child.id,cg.id,ce.budget_profile_version)
            WHERE (request.organization_id,request.project_id,request.source_worker_run_id,request.id,request.request_type)=
                  (NEW.organization_id,NEW.project_id,NEW.parent_worker_run_id,NEW.coordination_request_id,NEW.run_purpose)
              AND (m.id,m.approved_child_run_id,p.id,p.manager_decision_id,p.effect,p.policy_version)=
                  (NEW.manager_decision_id,child.id,NEW.policy_decision_id,m.id,'ALLOW',cg.policy_version)
              AND ((NEW.run_purpose='CONSULTATION' AND m.outcome='APPROVE') OR
                   (NEW.run_purpose='DELEGATED_SUBTASK' AND m.outcome='CONVERT_TO_TASK' AND ct.id<>st.id))
              AND so.status='RUNNING' AND co.status='RUNNING'
              AND parent.status='RUNNING' AND parent.started_at IS NOT NULL AND parent.latest_readiness_evaluation_id=se.id
              AND child.status IN ('WAITING_FOR_GATE','QUEUED') AND child.started_at IS NULL
              AND child.started_with_readiness_evaluation_id IS NULL AND child.latest_readiness_evaluation_id=ce.id
              AND child.derived_from_worker_run_id IS NULL AND child.deadline_at IS NOT NULL
              AND (st.id,st.epic_id,ct.epic_id)=(request.task_id,request.epic_id,request.epic_id)
              AND st.status IN ('READY','SCHEDULED','IN_PROGRESS') AND ct.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND child.context_package_version_id<>parent.context_package_version_id
              AND sd.status='ACTIVE' AND cd.status='ACTIVE'
              AND (sd.input_contract_version,sd.output_contract_version)=(parent.input_contract_version,parent.output_contract_version)
              AND (cd.input_contract_version,cd.output_contract_version)=(child.input_contract_version,child.output_contract_version)
              AND (cd.output_schema_id,cd.output_schema_version)=
                  (request.request_payload#>>'{expectedOutputSchema,schemaId}',request.request_payload#>>'{expectedOutputSchema,schemaVersion}')
              AND (se.task_version,se.context_package_version_id,se.worker_definition_version_id,se.output_contract_version)=
                  (st.row_version,parent.context_package_version_id,sd.id,parent.output_contract_version)
              AND (ce.task_version,ce.context_package_version_id,ce.worker_definition_version_id,ce.output_contract_version)=
                  (ct.row_version,child.context_package_version_id,cd.id,child.output_contract_version)
              AND se.evaluation_status='COMPLETED' AND se.gate_outcome='READY'
              AND ce.evaluation_status='COMPLETED' AND ce.gate_outcome='READY' AND ce.output_contract_hash IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM execution.readiness_evaluations newer
                  WHERE (newer.worker_run_id=parent.id AND newer.evaluation_number>se.evaluation_number)
                     OR (newer.worker_run_id=child.id AND newer.evaluation_number>ce.evaluation_number)
              )
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events stale
                              WHERE stale.evaluation_id IN (se.id,ce.id) AND stale.event_type='readiness_evaluation.stale')
              AND (se.policy_engine_version,se.grant_snapshot_ref->>'id',se.grant_snapshot_ref->>'scopeHash')=
                  (sg.policy_version,sg.id::text,encode(sg.scope_hash,'hex'))
              AND (ce.policy_engine_version,ce.grant_snapshot_ref->>'id',ce.grant_snapshot_ref->>'scopeHash')=
                  (cg.policy_version,cg.id::text,encode(cg.scope_hash,'hex'))
              AND sg.revoked_at IS NULL AND cg.revoked_at IS NULL AND sg.scope_snapshot->'actions' ? 'worker_run.store_notice'
              AND cg.scope_hash=NEW.child_grant_scope_hash
              AND cb.max_total_tokens>0 AND cb.max_cost IS NOT NULL AND cb.currency IS NOT NULL
              AND NEW.authorized_actions=ARRAY(
                  SELECT DISTINCT value COLLATE "C" FROM jsonb_array_elements_text(cg.scope_snapshot->'actions') approved(value)
                  ORDER BY value COLLATE "C")
              AND NEW.authorized_resources=ARRAY(
                  SELECT DISTINCT value COLLATE "C" FROM jsonb_array_elements_text(cg.scope_snapshot->'resources') approved(value)
                  ORDER BY value COLLATE "C")
            FOR SHARE OF st,ct,sg,cg;

            NEW.recorded_at := clock_timestamp();
            IF authority_deadline IS NULL OR NEW.policy_expires_at>authority_deadline OR NEW.policy_expires_at<=NEW.recorded_at THEN
                RAISE EXCEPTION 'Coordination execution does not match current Worker, Gate and grant authority'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.guard_coordination_execution_facts() OWNER TO ai_res_owner;

CREATE FUNCTION agents.guard_worker_definition() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- the nine roles are fixed (BASELINED): a definition row is neither renamed nor removed
  RAISE EXCEPTION 'worker definition % is immutable', OLD.id USING ERRCODE = 'integrity_constraint_violation';
END $$;

ALTER FUNCTION agents.guard_worker_definition() OWNER TO ai_res_owner;

CREATE FUNCTION agents.guard_worker_definition_version() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE rank_old int; rank_new int;
BEGIN  -- a version is a snapshot of a capability: it is born ACTIVE, only its status moves, and only forward; a row that a run may reference is never deleted
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'ACTIVE' THEN
      RAISE EXCEPTION 'a worker definition version is created ACTIVE (got %)', NEW.status USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'worker definition version % is never deleted (retire it instead)', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF (NEW.id, NEW.worker_definition_id, NEW.version, NEW.input_contract_version, NEW.output_contract_version, NEW.output_schema_id, NEW.output_schema_version,
      NEW.acceptance_schema, NEW.runtime_profile_version, NEW.created_at)
     IS DISTINCT FROM
     (OLD.id, OLD.worker_definition_id, OLD.version, OLD.input_contract_version, OLD.output_contract_version, OLD.output_schema_id, OLD.output_schema_version,
      OLD.acceptance_schema, OLD.runtime_profile_version, OLD.created_at) THEN
    RAISE EXCEPTION 'worker definition version % is immutable except for its status (publish a new version)', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  rank_old := array_position(ARRAY['ACTIVE','DEPRECATED','RETIRED'], OLD.status);
  rank_new := array_position(ARRAY['ACTIVE','DEPRECATED','RETIRED'], NEW.status);
  IF rank_new < rank_old THEN
    RAISE EXCEPTION 'worker definition version % status may not go back from % to %', OLD.id, OLD.status, NEW.status USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION agents.guard_worker_definition_version() OWNER TO ai_res_owner;

CREATE FUNCTION agents.guard_worker_run_start() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE st text; outcome text; num integer;
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL
     AND NEW.started_with_readiness_evaluation_id IS DISTINCT FROM OLD.started_with_readiness_evaluation_id THEN
    RAISE EXCEPTION 'started_with_readiness_evaluation_id of a started WorkerRun is immutable' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.started_with_readiness_evaluation_id IS NOT NULL AND (TG_OP = 'INSERT' OR OLD.started_with_readiness_evaluation_id IS NULL) THEN
    IF TG_OP = 'UPDATE' THEN  -- serialises with execution.lock_run_for_evaluation(): a concurrent evaluation insert commits (or we do) before the check below, which then reads it
      PERFORM 1 FROM agents.worker_runs WHERE id = NEW.id FOR NO KEY UPDATE;
    END IF;
    SELECT evaluation_status, gate_outcome, evaluation_number INTO st, outcome, num FROM execution.readiness_evaluations
     WHERE id = NEW.started_with_readiness_evaluation_id AND worker_run_id = NEW.id;
    IF NOT FOUND THEN RETURN NEW; END IF;  -- absent or another run's evaluation: the deferred composite FK rejects it at COMMIT
    IF st <> 'COMPLETED' OR outcome NOT IN ('READY', 'READY_WITH_LIMITATIONS') THEN
      RAISE EXCEPTION 'a WorkerRun may start only with a COMPLETED READY/READY_WITH_LIMITATIONS evaluation (got % / %)', st, coalesce(outcome, 'NULL')
        USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM execution.readiness_evaluations n WHERE n.worker_run_id = NEW.id AND n.evaluation_number > num) THEN
      RAISE EXCEPTION 'the start evaluation (number %) is not the latest of the run: a newer evaluation exists, so this one is stale', num
        USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION agents.guard_worker_run_start() OWNER TO ai_res_owner;

CREATE FUNCTION agents.lock_worker_definition_lifecycle() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_definition_lifecycle:' || OLD.id::text, 0));
            RETURN NEW;
        END $$;

ALTER FUNCTION agents.lock_worker_definition_lifecycle() OWNER TO ai_res_owner;

CREATE FUNCTION agents.require_coordination_execution_for_allow() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_executions binding
                WHERE (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id,
                       binding.policy_decision_id)=(NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.request_id,NEW.id)
            ) THEN
                RAISE EXCEPTION 'A coordination ALLOW requires an exact execution binding'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION agents.require_coordination_execution_for_allow() OWNER TO ai_res_owner;

CREATE FUNCTION agents.require_current_standard_rework_evidence() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM governance.worker_manager_rework_reviews review
                JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id)=
                    (review.organization_id,review.project_id,review.source_worker_run_id)
                WHERE run.id=NEW.worker_run_id AND run.result_ref->>'id'=review.source_result_id::text
                  AND review.id::text=lower(NEW.data->>'reviewId')
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_reviews qa
                      JOIN governance.worker_review_findings finding ON
                          (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                          (qa.organization_id,qa.project_id,qa.id,qa.reviewer_worker_run_id)
                      WHERE (qa.organization_id,qa.project_id,qa.source_worker_run_id,qa.source_result_id,qa.id)=
                          (review.organization_id,review.project_id,run.id,review.source_result_id,review.id)
                        AND finding.recorded_at<=NEW.occurred_at
                  )
                  AND CASE WHEN current_setting('transaction_isolation')='read committed'
                    AND governance.standard_worker_rework_evidenced(review.organization_id,review.project_id,run.id,review.source_result_id,
                        review.context_package_version_id,review.verification_id,clock_timestamp())
                    THEN NOT governance.lock_current_manager_review_context(review.organization_id,review.project_id,review.context_package_version_id)
                    ELSE true END
            ) THEN
                RAISE EXCEPTION 'rework decision requires current LOW-risk STANDARD Manager Review evidence'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION agents.require_current_standard_rework_evidence() OWNER TO ai_res_owner;

CREATE FUNCTION agents.require_rework_decision_projection() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            source record;
        BEGIN
            SELECT run.organization_id,run.project_id,result.id AS result_id INTO source
            FROM agents.worker_runs run
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (run.organization_id,run.project_id,run.id,run.output_contract_version)
            WHERE run.id=NEW.worker_run_id AND run.status='REWORK_REQUIRED'
              AND (run.last_event_sequence,run.row_version)=(NEW.aggregate_sequence,NEW.aggregate_version)
              AND run.result_ref->>'id'=result.id::text;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'rework decision requires its terminal projection'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NEW.occurred_at>clock_timestamp() OR agents.worker_rework_review_ref(
                source.organization_id,source.project_id,NEW.worker_run_id,source.result_id,NEW.occurred_at,NEW.data
            ) IS NULL THEN
                RAISE EXCEPTION 'rework decision requires already recorded Review findings and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION agents.require_rework_decision_projection() OWNER TO ai_res_owner;

CREATE FUNCTION agents.require_started_open_run() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE started uuid; st text;
BEGIN  -- a WorkerResult exists only for a run that passed the Readiness Gate and is not terminal (results are immutable: a bad row could never be corrected)
  SELECT started_with_readiness_evaluation_id, status INTO started, st FROM agents.worker_runs WHERE id = NEW.worker_run_id FOR NO KEY UPDATE;  -- waits for a concurrent status UPDATE or a twin insert (FOR SHARE then deadlocked on the unique index)
  IF NOT FOUND THEN RETURN NEW; END IF;  -- absent or invisible run: the composite FK reports it
  IF started IS NULL THEN
    RAISE EXCEPTION 'WorkerRun % has not started with a ReadinessEvaluation: no result can be stored', NEW.worker_run_id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF st IN ('COMPLETED','REWORK_REQUIRED','REJECTED','UNVERIFIED','FAILED','TIMED_OUT','CANCELLED') THEN
    RAISE EXCEPTION 'WorkerRun % is terminal (%): no result can be stored', NEW.worker_run_id, st USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION agents.require_started_open_run() OWNER TO ai_res_owner;

CREATE FUNCTION agents.worker_rework_review_ref(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamp with time zone, details jsonb) RETURNS uuid
    LANGUAGE sql STABLE
    SET search_path TO 'pg_catalog'
    AS $_$
            WITH review_id AS (
                SELECT CASE WHEN lower(details->>'reviewId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                    THEN (details->>'reviewId')::uuid END AS id
                WHERE details->'derivedRunRequired'='true'::jsonb
                  AND CASE WHEN jsonb_typeof(details->'reworkReasonCodes')='array' THEN
                      jsonb_array_length(details->'reworkReasonCodes')>0 AND NOT EXISTS (
                          SELECT 1 FROM jsonb_array_elements(details->'reworkReasonCodes') AS gap(code)
                          WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$'
                      ) ELSE false END
            )
            SELECT review.id FROM governance.worker_result_reviews review JOIN review_id ON review_id.id=review.id
            JOIN governance.worker_review_findings finding ON
                (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id)=
                (review.organization_id,review.project_id,review.id,review.reviewer_worker_run_id)
            WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                (org_ref,project_ref,run_ref,result_ref)
              AND finding.recorded_at<=decided_at
            UNION
            SELECT review.id FROM governance.worker_manager_rework_reviews review JOIN review_id ON review_id.id=review.id
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id,run.context_package_version_id)=
                (review.organization_id,review.project_id,review.source_worker_run_id,review.context_package_version_id)
            JOIN agents.worker_run_events event ON (event.worker_run_id,event.aggregate_sequence,event.aggregate_version)=
                (run.id,run.last_event_sequence,run.row_version)
            WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=
                (org_ref,project_ref,run_ref,worker_rework_review_ref.result_ref)
              AND run.status='REWORK_REQUIRED' AND review.recorded_at<=decided_at
              AND (event.event_type,event.schema_version,event.from_status,event.to_status)=
                  ('worker_run.rework_required',1,'REVIEW_PENDING','REWORK_REQUIRED')
              AND (event.actor_type,event.actor_id,event.occurred_at,event.data)=('MANAGER',review.manager_id,decided_at,details)
              AND details->'reworkReasonCodes'=review.reason_codes
              AND governance.standard_worker_rework_evidenced(
                  org_ref,project_ref,run_ref,worker_rework_review_ref.result_ref,review.context_package_version_id,review.verification_id,decided_at
              );
        $_$;

ALTER FUNCTION agents.worker_rework_review_ref(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamp with time zone, details jsonb) OWNER TO ai_res_owner;

CREATE FUNCTION artifacts.guard_publication_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE s text;
BEGIN  -- only an APPROVED (or already PUBLISHED, another channel) version can be published; publication never changes content
  SELECT status INTO s FROM artifacts.artifact_versions WHERE id = NEW.artifact_version_id;
  IF s IS NULL OR s NOT IN ('APPROVED','PUBLISHED') THEN
    RAISE EXCEPTION 'artifact version % is % and cannot be published', NEW.artifact_version_id, coalesce(s, 'missing') USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION artifacts.guard_publication_insert() OWNER TO ai_res_owner;

CREATE FUNCTION audit.approve_assigned_start_replay(operation_ref uuid, event_ref uuid, expected_count integer, actor_ref uuid, session_ref uuid, request_ref uuid, audit_ref uuid) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            org uuid := NULLIF(current_setting('app.organization_id',true),'')::uuid;
            prj uuid := NULLIF(current_setting('app.project_id',true),'')::uuid;
            assignment_ref uuid;
        BEGIN
            PERFORM 1 FROM organization.memberships m
            WHERE (m.organization_id,m.user_id)=(org,actor_ref) FOR SHARE;
            IF EXISTS (
                SELECT 1 FROM organization.memberships m
                WHERE (m.organization_id,m.user_id)=(org,actor_ref) AND m.status<>'ACTIVE'
            ) THEN
                RETURN false;
            END IF;
            PERFORM 1 FROM iam.users u
            WHERE (u.organization_id,u.id)=(org,actor_ref) AND u.status='ACTIVE' FOR SHARE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM project.project_memberships m
                WHERE m.organization_id=org AND m.project_id=prj AND m.user_id=actor_ref
                  AND m.role_code='PROJECT_ADMIN' AND m.status='ACTIVE'
                FOR SHARE
            ) THEN
                RETURN false;
            END IF;
            PERFORM 1 FROM iam.sessions s
            WHERE (s.organization_id,s.user_id,s.id)=(org,actor_ref,session_ref)
              AND s.revoked_at IS NULL AND s.mfa_verified_at IS NOT NULL
              AND s.idle_expires_at>clock_timestamp() AND s.absolute_expires_at>clock_timestamp() FOR SHARE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            SELECT a.id INTO assignment_ref FROM platform.operation_execution_assignments a
            WHERE (a.organization_id,a.project_id,a.operation_id)=(org,prj,operation_ref)
              AND a.revoked_at IS NULL FOR SHARE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            PERFORM 1 FROM operations.operations o
            WHERE (o.organization_id,o.project_id,o.id)=(org,prj,operation_ref)
            FOR SHARE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            PERFORM 1 FROM audit.outbox_events e
            WHERE (e.organization_id,e.project_id,e.aggregate_id)=(org,prj,operation_ref)
              AND e.event_id=event_ref AND e.destination='orchestration.operation-start'
              AND e.status='QUARANTINED' AND e.replay_count=expected_count
            FOR UPDATE;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            UPDATE audit.outbox_events e
            SET status='PENDING', available_at=now(), attempt_count=0, replay_count=e.replay_count+1
            FROM audit.inspect_assigned_start_replay(operation_ref) visible
            WHERE (e.organization_id,e.project_id,e.aggregate_id)=(org,prj,operation_ref)
              AND e.event_id=event_ref AND e.event_id=visible.event_id
              AND e.destination='orchestration.operation-start' AND e.status='QUARANTINED'
              AND e.replay_count=expected_count AND e.replay_count=visible.replay_count
              AND EXISTS (
                SELECT 1 FROM iam.sessions s WHERE s.id=session_ref
                  AND s.idle_expires_at>clock_timestamp() AND s.absolute_expires_at>clock_timestamp()
              );
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO audit.audit_events(
                id,organization_id,project_id,occurred_at,actor_type,actor_id,action,object_type,object_id,result,correlation_id,details
            ) VALUES (
                audit_ref,org,prj,clock_timestamp(),'USER',actor_ref,'OPERATION_START_REPLAY_APPROVED','OPERATION',
                operation_ref,'SUCCEEDED',request_ref,
                jsonb_build_object('eventId',event_ref,'assignmentId',assignment_ref,'replayCount',expected_count+1)
            );
            RETURN true;
        END $$;

ALTER FUNCTION audit.approve_assigned_start_replay(operation_ref uuid, event_ref uuid, expected_count integer, actor_ref uuid, session_ref uuid, request_ref uuid, audit_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION audit.assert_checkpoint_advances() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- a consumer checkpoint only moves forward: a regression would let an old event be applied again
  IF NEW.last_sequence <= OLD.last_sequence THEN
    RAISE EXCEPTION 'inbox checkpoint of % for % % must advance (% -> %)', OLD.consumer_name, OLD.aggregate_type, OLD.aggregate_id, OLD.last_sequence, NEW.last_sequence
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION audit.assert_checkpoint_advances() OWNER TO ai_res_owner;

CREATE FUNCTION audit.assert_outbox_matches_event() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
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
END $$;

ALTER FUNCTION audit.assert_outbox_matches_event() OWNER TO ai_res_owner;

CREATE FUNCTION audit.assert_replay_count_step() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- replay_count is a counter of controlled replays: it moves by exactly one, and only together with QUARANTINED -> PENDING
  IF NEW.replay_count IS DISTINCT FROM OLD.replay_count
     AND NOT (NEW.replay_count = OLD.replay_count + 1 AND OLD.status = 'QUARANTINED' AND NEW.status = 'PENDING') THEN
    RAISE EXCEPTION 'outbox row % replay_count may only grow by one when a quarantined row is replayed', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION audit.assert_replay_count_step() OWNER TO ai_res_owner;

CREATE FUNCTION audit.authorize_assigned_delivery(row_ref uuid, owner_ref text, attempt integer, generation integer, namespace_ref text, request_nonce uuid, credential_expires timestamp with time zone, request_correlation uuid) RETURNS TABLE(decision text, id uuid, event_id uuid, destination text, aggregate_type text, aggregate_id uuid, aggregate_sequence bigint, event_type text, schema_version integer, envelope jsonb, attempt_count integer, replay_count integer, dispatch_namespace text, lease_until timestamp with time zone)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            leased audit.outbox_events%ROWTYPE;
            result text;
        BEGIN
            INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at)
            SELECT 'OUTBOX_DISPATCHER',request_nonce,credential_expires WHERE credential_expires>clock_timestamp()
            ON CONFLICT DO NOTHING;
            IF NOT FOUND OR credential_expires<=clock_timestamp() THEN
                result := 'EXPIRED_OR_REPLAY';
            ELSE
                SELECT e.* INTO leased FROM audit.outbox_events e
                WHERE e.id=row_ref AND e.status='IN_FLIGHT' AND e.lease_owner=owner_ref
                  AND e.attempt_count=attempt AND e.replay_count=generation AND e.dispatch_namespace=namespace_ref
                  AND e.dispatch_assignment_id IS NOT NULL AND e.lease_until>clock_timestamp()
                  AND e.destination IN ('orchestration.operation-start','orchestration.operation-cancel')
                FOR SHARE OF e;
                result := CASE
                    WHEN credential_expires<=clock_timestamp() THEN 'EXPIRED_OR_REPLAY'
                    WHEN FOUND AND leased.lease_until>clock_timestamp() THEN 'AUTHORIZED'
                    ELSE 'ASSIGNMENT_DENIED'
                END;
            END IF;
            INSERT INTO platform.platform_auth_events(id,correlation_id,reason,action)
            VALUES (gen_random_uuid(),request_correlation,result,'AUTHORIZE_ASSIGNED_DELIVERY');
            IF result <> 'AUTHORIZED' THEN leased := NULL; END IF;
            RETURN QUERY SELECT result,leased.id,leased.event_id,leased.destination,leased.aggregate_type,leased.aggregate_id,
                leased.aggregate_sequence,leased.event_type,leased.schema_version,leased.envelope,leased.attempt_count,
                leased.replay_count,leased.dispatch_namespace,leased.lease_until;
        END $$;

ALTER FUNCTION audit.authorize_assigned_delivery(row_ref uuid, owner_ref text, attempt integer, generation integer, namespace_ref text, request_nonce uuid, credential_expires timestamp with time zone, request_correlation uuid) OWNER TO ai_res_owner;

CREATE FUNCTION audit.guard_assigned_start_quarantine() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF current_user <> 'ai_res_owner' AND OLD.status='QUARANTINED'
              AND OLD.destination='orchestration.operation-start'
              AND (OLD.envelope #> '{data,refs}') @> '[{"resourceType":"OPERATION_EXECUTION_ASSIGNMENT"}]'::jsonb
            THEN
                RAISE EXCEPTION 'assigned Start requires audited replay approval' USING ERRCODE='insufficient_privilege';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION audit.guard_assigned_start_quarantine() OWNER TO ai_res_owner;

CREATE FUNCTION audit.inspect_assigned_start_replay(operation_ref uuid) RETURNS TABLE(event_id uuid, replay_count integer)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT e.event_id,e.replay_count
            FROM audit.outbox_events e
            JOIN platform.operation_execution_assignments a
              ON (a.organization_id,a.project_id,a.operation_id,a.id,a.namespace)
                =(e.organization_id,e.project_id,e.aggregate_id,e.dispatch_assignment_id,e.dispatch_namespace)
            JOIN operations.operations o
              ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
            WHERE e.aggregate_id=operation_ref AND e.aggregate_type='OPERATION' AND e.aggregate_sequence=1
              AND e.event_type='operation.accepted' AND e.destination='orchestration.operation-start'
              AND e.status='QUARANTINED' AND a.revoked_at IS NULL
              AND (o.status='ACCEPTED' OR a.workflow_run_id IS NOT NULL)
              AND e.organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
              AND e.project_id=NULLIF(current_setting('app.project_id',true),'')::uuid
        $$;

ALTER FUNCTION audit.inspect_assigned_start_replay(operation_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION audit.worker_coordination_completed_outbox() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            emit_event boolean := TG_RELID='agents.worker_run_events'::regclass;
            completion_id uuid;
            scope_org uuid;
            scope_project uuid;
            fact record;
            completed_utc timestamp;
            expected_envelope jsonb;
        BEGIN
            IF emit_event THEN
                completion_id := NEW.coordination_completion_event_id;
            ELSE
                IF NEW.event_type<>'worker.coordination.completed' THEN
                    RAISE EXCEPTION 'Unsupported coordination Outbox event type'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
                completion_id := NEW.event_id;
                scope_org := NEW.organization_id;
                scope_project := NEW.project_id;
            END IF;

            -- The terminal projection, accepted event, submitted result and admitted child are separate facts.
            -- Only read immutable binding and decision rows while the child update holds its Run lock.
            SELECT request.organization_id,request.project_id,request.id AS request_id,request.requested_event_id,request.correlation_id,
                   completed.event_id AS cause,completed.occurred_at,completed.actor_type,completed.actor_id,
                   child.id AS child_id,result.id AS result_id,result.payload->>'resultStatus' AS result_status,
                   2 + (m.decision_event_id IS NOT NULL)::integer + (p.decision_event_id IS NOT NULL)::integer AS sequence
            INTO fact
            FROM agents.worker_run_events completed
            JOIN agents.worker_runs child ON child.id=completed.worker_run_id
            JOIN agents.worker_coordination_executions binding
              ON (binding.organization_id,binding.project_id,binding.child_worker_run_id,binding.child_evaluation_id)=
                 (child.organization_id,child.project_id,child.id,child.started_with_readiness_evaluation_id)
            JOIN agents.worker_coordination_requests request ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id)
            JOIN agents.worker_coordination_manager_decisions m ON m.id=binding.manager_decision_id
            JOIN agents.worker_coordination_policy_decisions p ON p.id=binding.policy_decision_id
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.contract_version)=
                (child.organization_id,child.project_id,child.id,child.output_contract_version)
            WHERE completed.coordination_completion_event_id=completion_id
              AND (emit_event OR (request.organization_id,request.project_id)=(scope_org,scope_project))
              AND (completed.event_type,completed.schema_version,completed.to_status)=('worker_run.completed',1,'COMPLETED')
              AND (completed.source,completed.subject)=('urn:aires:worker-runs','worker-runs/' || child.id::text)
              AND completed.from_status IN ('REVIEW_PENDING','QA_PENDING','CANCEL_REQUESTED')
              AND completed.actor_type IN ('SYSTEM','MANAGER','SERVICE')
              AND (completed.aggregate_version,completed.aggregate_sequence)=(child.row_version,child.last_event_sequence)
              AND child.status='COMPLETED' AND child.finished_at IS NOT NULL AND child.started_at IS NOT NULL
              AND child.result_ref->>'id'=result.id::text AND completed.data->>'resultRef'=result.id::text
              AND result.payload->>'resultStatus' IN ('COMPLETED','PARTIAL','BLOCKED','FAILED','CANCELLED')
              AND (lower(result.payload->>'workerRunId'),lower(result.payload->>'taskId'),result.payload->>'contractVersion')=
                  (child.id::text,child.task_id::text,result.contract_version)
              AND EXISTS (
                  SELECT 1 FROM agents.worker_run_events submitted
                  WHERE submitted.worker_run_id=child.id AND submitted.aggregate_sequence<completed.aggregate_sequence
                    AND (submitted.event_type,submitted.schema_version,submitted.data->>'resultRef',
                         submitted.data->>'outputContractVersion',submitted.data->>'contentChecksum')=
                        ('worker_run.result_submitted',1,result.id::text,result.contract_version,encode(result.payload_hash,'hex'))
              );
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Coordination Outbox has no matching completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF fact.result_status<>'COMPLETED' THEN
                IF emit_event THEN
                    RETURN NULL; -- Other accepted outcomes need separate coordination semantics.
                END IF;
                RAISE EXCEPTION 'Coordination Outbox requires a successful completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            IF emit_event THEN
                INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),fact.organization_id,fact.project_id,clock_timestamp(),fact.actor_type,fact.actor_id,
                    'WORKER_COORDINATION_COMPLETED','WORKER_COORDINATION_REQUEST',fact.request_id,'SUCCEEDED',fact.correlation_id,
                    jsonb_build_object('resultingWorkerRunId',fact.child_id,'workerResultId',fact.result_id));
            END IF;
            IF fact.requested_event_id IS NULL THEN
                IF emit_event THEN
                    RETURN NULL; -- Preserve old requests without assigning a new stream.
                END IF;
                RAISE EXCEPTION 'Completed coordination request has no event stream'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            completed_utc := fact.occurred_at AT TIME ZONE 'UTC';
            IF (completed_utc>=timestamp '0001-01-01' AND completed_utc<timestamp '10000-01-01') IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination completion time is outside the event range'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',completion_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.completed.v1',
                'subject','worker-coordination-requests/' || fact.requested_event_id::text,
                'time',to_char(completed_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.completed.v1',
                'correlationid',fact.correlation_id,'causationid',fact.cause,
                'data',jsonb_build_object('projectId',fact.project_id,'coordinationRequestId',fact.request_id,
                    'resultingWorkerRunId',fact.child_id,'resultStatus','COMPLETED','aggregateVersion',fact.sequence)
            );
            IF emit_event THEN
                INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),fact.organization_id,fact.project_id,completion_id,'aires.project.events','WORKER_COORDINATION_REQUEST',
                    fact.requested_event_id,fact.sequence,'worker.coordination.completed',1,expected_envelope);
            ELSIF (NEW.organization_id,NEW.project_id,NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.schema_version,NEW.envelope)
                IS DISTINCT FROM (fact.organization_id,fact.project_id,'aires.project.events',fact.requested_event_id,fact.sequence,1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its completed execution'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION audit.worker_coordination_completed_outbox() OWNER TO ai_res_owner;

CREATE FUNCTION audit.worker_coordination_decision_outbox() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            emit_event boolean := TG_RELID<>'audit.outbox_events'::regclass;
            fact_event_id uuid;
            org_id uuid := NEW.organization_id;
            prj_id uuid := NEW.project_id;
            fact record;
            decided_utc timestamp;
            expected_envelope jsonb;
            correlation uuid;
            actor_type text;
            actor_id uuid;
            audit_action text;
            decision_outcome text;
        BEGIN
            IF emit_event THEN
                SELECT r.correlation_id INTO STRICT correlation FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=(org_id,prj_id,NEW.source_worker_run_id,NEW.request_id);
                IF TG_RELID='agents.worker_coordination_manager_decisions'::regclass THEN
                    actor_type := 'MANAGER';
                    actor_id := NEW.manager_id;
                    audit_action := 'WORKER_COORDINATION_MANAGER_DECIDED';
                    decision_outcome := NEW.outcome;
                ELSE
                    actor_type := 'SERVICE';
                    audit_action := 'WORKER_COORDINATION_POLICY_DECIDED';
                    decision_outcome := NEW.effect;
                END IF;
                INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),org_id,prj_id,clock_timestamp(),actor_type,actor_id,audit_action,
                    'WORKER_COORDINATION_REQUEST',NEW.request_id,'SUCCEEDED',correlation,
                    jsonb_build_object('sourceWorkerRunId',NEW.source_worker_run_id,'decision',decision_outcome));
                fact_event_id := NEW.decision_event_id;
                IF fact_event_id IS NULL THEN
                    RETURN NULL; -- Requests from before 0088 have no event stream.
                END IF;
            ELSE
                IF NEW.event_type <> 'worker.coordination.decision_recorded' THEN
                    RAISE EXCEPTION 'Unsupported coordination Outbox event type'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
                fact_event_id := NEW.event_id;
            END IF;

            -- Sequence is determined by immutable records. Outbox retention has no bearing on it.
            SELECT decisions.*,r.requested_event_id,r.correlation_id INTO STRICT fact
            FROM (
                SELECT m.source_worker_run_id,m.request_id,m.outcome AS manager_outcome,'PENDING' AS policy_outcome,
                       m.decided_at,m.decision_traceparent,2 AS sequence
                FROM agents.worker_coordination_manager_decisions m
                WHERE (m.organization_id,m.project_id,m.decision_event_id)=(org_id,prj_id,fact_event_id)
                UNION ALL
                SELECT p.source_worker_run_id,p.request_id,m.outcome,p.effect,p.decided_at,p.decision_traceparent,
                       CASE WHEN m.decision_event_id IS NULL THEN 2 ELSE 3 END
                FROM agents.worker_coordination_policy_decisions p
                JOIN agents.worker_coordination_manager_decisions m
                  ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id,m.id,m.outcome)=
                     (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id,p.manager_decision_id,p.manager_outcome)
                WHERE (p.organization_id,p.project_id,p.decision_event_id)=(org_id,prj_id,fact_event_id)
            ) decisions
            JOIN agents.worker_coordination_requests r ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                (org_id,prj_id,decisions.source_worker_run_id,decisions.request_id)
            WHERE r.requested_event_id IS NOT NULL;

            decided_utc := fact.decided_at AT TIME ZONE 'UTC';
            IF (decided_utc>=timestamp '0001-01-01' AND decided_utc<timestamp '10000-01-01') IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination decision time is outside the event range'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',fact_event_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.decision_recorded.v1',
                'subject','worker-coordination-requests/' || fact.requested_event_id::text,
                'time',to_char(decided_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.decision_recorded.v1',
                'correlationid',fact.correlation_id,'data',jsonb_build_object(
                    'projectId',prj_id,'coordinationRequestId',fact.request_id,'managerDecision',fact.manager_outcome,
                    'policyDecision',fact.policy_outcome,'aggregateVersion',fact.sequence
                )
            );
            IF fact.decision_traceparent IS NOT NULL THEN
                expected_envelope := expected_envelope || jsonb_build_object('traceparent',fact.decision_traceparent);
            END IF;

            IF emit_event THEN
                INSERT INTO audit.outbox_events(id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),org_id,prj_id,fact_event_id,'aires.project.events','WORKER_COORDINATION_REQUEST',
                    fact.requested_event_id,fact.sequence,'worker.coordination.decision_recorded',1,expected_envelope);
            ELSIF (NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.schema_version,NEW.envelope) IS DISTINCT FROM
                ('aires.project.events',fact.requested_event_id,fact.sequence,1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its decision'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        EXCEPTION WHEN no_data_found OR too_many_rows THEN
            RAISE EXCEPTION 'Coordination Outbox has no unique matching decision in its tenant'
                USING ERRCODE='integrity_constraint_violation';
        END $$;

ALTER FUNCTION audit.worker_coordination_decision_outbox() OWNER TO ai_res_owner;

CREATE FUNCTION audit.worker_coordination_requested_outbox() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            request agents.worker_coordination_requests%ROWTYPE;
            emit_event boolean := TG_RELID='agents.worker_coordination_requests'::regclass;
            capability text;
            received_utc timestamp;
            expected_envelope jsonb;
        BEGIN
            IF emit_event THEN
                request := NEW;
            ELSE
                -- The immutable proposal row is the history of this particular event.
                SELECT r.* INTO request FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.requested_event_id)=(NEW.organization_id,NEW.project_id,NEW.event_id);
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Coordination Outbox has no matching request in its tenant'
                        USING ERRCODE='integrity_constraint_violation';
                END IF;
            END IF;

            capability := request.request_payload->>'targetCapability';
            received_utc := request.received_at AT TIME ZONE 'UTC';
            IF (request.requested_event_id IS NOT NULL AND request.status='REQUESTED'
                AND received_utc>=timestamp '0001-01-01' AND received_utc<timestamp '10000-01-01'
                AND capability IN ('ELICITATION','RESEARCH','BUSINESS_ANALYSIS','REQUIREMENTS','SYSTEM_ANALYSIS','API_INTEGRATION',
                                   'MODELING_DIAGRAM_VALIDATION','QUALITY_ASSURANCE','TRACEABILITY_CHANGE')
                AND (lower(request.request_payload->>'projectId'),lower(request.request_payload->>'epicId'),
                     lower(request.request_payload->>'taskId'),lower(request.request_payload->>'coordinationRequestId'),
                     lower(request.request_payload->>'sourceWorkerRunId'),request.request_payload->>'requestType')=
                    (request.project_id::text,request.epic_id::text,request.task_id::text,request.id::text,
                     request.source_worker_run_id::text,request.request_type)) IS NOT TRUE THEN
                RAISE EXCEPTION 'Coordination event metadata does not match its request'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs source_run
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                    (source_run.organization_id,source_run.project_id,source_run.operation_id,source_run.task_id)
                WHERE (source_run.organization_id,source_run.project_id,source_run.id,source_run.task_id,task.epic_id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id,request.task_id,request.epic_id)
            ) THEN
                RAISE EXCEPTION 'Coordination event source Run, Task and Epic are outside its exact scope'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            expected_envelope := jsonb_build_object(
                'specversion','1.0','id',request.requested_event_id,'source','urn:aires:worker-coordination-requests',
                'type','aires.worker.coordination.requested.v1','subject','worker-coordination-requests/' || request.requested_event_id::text,
                'time',to_char(received_utc,'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'datacontenttype','application/json','dataschema','urn:aires:schemas:aires.worker.coordination.requested.v1',
                'correlationid',request.correlation_id,'data',jsonb_build_object(
                    'projectId',request.project_id,'epicId',request.epic_id,'taskId',request.task_id,'coordinationRequestId',request.id,
                    'sourceWorkerRunId',request.source_worker_run_id,'requestType',request.request_type,'targetCapability',capability,'aggregateVersion',1
                )
            );
            IF request.requested_traceparent IS NOT NULL THEN
                expected_envelope := expected_envelope || jsonb_build_object('traceparent',request.requested_traceparent);
            END IF;

            IF emit_event THEN
                INSERT INTO audit.outbox_events (id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (gen_random_uuid(),request.organization_id,request.project_id,request.requested_event_id,'aires.project.events',
                    'WORKER_COORDINATION_REQUEST',request.requested_event_id,1,'worker.coordination.requested',1,expected_envelope);
                INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                    object_type,object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),request.organization_id,request.project_id,clock_timestamp(),'WORKER_RUN',request.source_worker_run_id,
                    'WORKER_COORDINATION_REQUESTED','WORKER_COORDINATION_REQUEST',request.id,'SUCCEEDED',request.correlation_id,
                    jsonb_build_object('sourceWorkerRunId',request.source_worker_run_id,'decision',NULL));
            ELSIF (NEW.destination,NEW.aggregate_id,NEW.aggregate_sequence,NEW.event_type,NEW.schema_version,NEW.envelope) IS DISTINCT FROM
                ('aires.project.events',request.requested_event_id,1,'worker.coordination.requested',1,expected_envelope) THEN
                RAISE EXCEPTION 'Coordination Outbox metadata does not match its request'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION audit.worker_coordination_requested_outbox() OWNER TO ai_res_owner;

CREATE FUNCTION context.assert_package_version_complete() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE n int; expected int; vid uuid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
BEGIN  -- deferred: exactly item_count items (a partially written context snapshot rolls back)
  SELECT item_count INTO expected FROM context.context_package_versions WHERE id = vid;
  IF expected IS NULL THEN RETURN NULL; END IF;
  SELECT count(*) INTO n FROM context.context_package_items WHERE context_package_version_id = vid;
  IF n <> expected THEN RAISE EXCEPTION 'context package version % declares % items but holds %', vid, expected, n USING ERRCODE = 'integrity_constraint_violation'; END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION context.assert_package_version_complete() OWNER TO ai_res_owner;

CREATE FUNCTION context.guard_item_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE creator xid8;
BEGIN
  SELECT creation_transaction_id INTO creator FROM context.context_package_versions WHERE id = NEW.context_package_version_id;
  IF creator IS NULL OR creator <> pg_current_xact_id() THEN
    RAISE EXCEPTION 'context package version is sealed' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.rule_version_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM governance.rule_versions r WHERE r.id = NEW.rule_version_id AND r.status = 'APPROVED') THEN
    RAISE EXCEPTION 'rule version is not approved or visible' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION context.guard_item_insert() OWNER TO ai_res_owner;

CREATE FUNCTION context.stamp_creation_transaction() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  NEW.creation_transaction_id := pg_current_xact_id();
  RETURN NEW;
END $$;

ALTER FUNCTION context.stamp_creation_transaction() OWNER TO ai_res_owner;

CREATE FUNCTION decisions.fence_plan_completeness() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE scopes text[] := ARRAY[]::text[]; scope_ref text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                scopes := array_append(scopes,OLD.organization_id::text || ':' || OLD.project_id::text);
            END IF;
            IF TG_OP <> 'DELETE' THEN
                scopes := array_append(scopes,NEW.organization_id::text || ':' || NEW.project_id::text);
            END IF;
            -- Deterministic OLD/NEW ordering also protects any future reviewed
            -- scope move; current tenant IDs remain immutable under 0009.
            FOR scope_ref IN SELECT DISTINCT unnest(scopes) ORDER BY 1 LOOP
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.plan_completeness:' || scope_ref,0));
            END LOOP;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION decisions.fence_plan_completeness() OWNER TO ai_res_owner;

CREATE FUNCTION execution.assigned_worker_model_hold_hash(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb) RETURNS bytea
    LANGUAGE sql STABLE STRICT
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT sha256(convert_to(jsonb_build_array(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,encode(digest,'hex'),
                extract(epoch FROM credential_expires),quote
            )::text,'UTF8'))
        $$;

ALTER FUNCTION execution.assigned_worker_model_hold_hash(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb) OWNER TO ai_res_owner;

CREATE FUNCTION execution.check_worker_envelope_coordination() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            binding agents.worker_coordination_executions%ROWTYPE;
            admitted_grant uuid;
        BEGIN
            SELECT * INTO binding
            FROM agents.worker_coordination_executions
            WHERE (organization_id,project_id,child_worker_run_id) =
                  (NEW.organization_id,NEW.project_id,NEW.worker_run_id);
            IF NOT FOUND THEN
                IF NEW.worker_envelope->>'runPurpose'='PRIMARY'
                   AND NEW.worker_envelope->>'coordinationRequestId' IS NULL
                   AND NEW.worker_envelope->>'reviewId' IS NULL
                   AND execution.matches_primary_worker_lineage(
                       NEW.organization_id,NEW.project_id,NEW.worker_run_id,
                       (NEW.worker_envelope->>'parentWorkerRunId')::uuid
                   ) THEN RETURN NEW; END IF;
            ELSE
                SELECT a.grant_id INTO admitted_grant FROM platform.worker_dispatch_assignments a
                WHERE (a.id,a.worker_run_id,a.evaluation_id)=(NEW.assignment_id,NEW.worker_run_id,NEW.evaluation_id);
                IF (binding.child_evaluation_id,binding.child_grant_id,
                    binding.parent_worker_run_id::text,binding.coordination_request_id::text,binding.run_purpose) =
                   (NEW.evaluation_id,admitted_grant,NEW.worker_envelope->>'parentWorkerRunId',
                    NEW.worker_envelope->>'coordinationRequestId',NEW.worker_envelope->>'runPurpose')
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Worker input envelope does not match stored coordination lineage'
                USING ERRCODE='check_violation';
        END
        $$;

ALTER FUNCTION execution.check_worker_envelope_coordination() OWNER TO ai_res_owner;

CREATE FUNCTION execution.check_worker_qa_envelope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            expected jsonb;
        BEGIN
            -- The input scope triggers have already locked the reviewer Run and validated Context evidence.
            SELECT jsonb_build_object(
                'contractVersion',w.input_contract_version,'workerRunId',w.id,
                'organizationId',w.organization_id,'projectId',w.project_id,'epicId',t.epic_id,'taskId',t.id,
                'workerDefinitionId',definition.id,'workerRole',definition.worker_role,
                'contextPackageVersionId',context_version.id,'contextChecksum',encode(context_version.content_digest,'hex'),
                'planVersionId',pv.id,
                'goal','Independently evaluate the approved acceptance criteria against the assigned evidence.',
                'scope','{}'::jsonb,'inputRefs',evidence.refs,
                'expectedOutputSchema',jsonb_build_object('schemaId',d.output_schema_id,'schemaVersion',d.output_schema_version),
                'acceptanceCriteria',criteria.entries,'allowedTools','[]'::jsonb,'correlationId',parent.correlation_id,
                'attempt',w.attempt_number,'idempotencyKey','qa-input:' || a.id::text,
                'runPurpose','INDEPENDENT_QA','parentWorkerRunId',review.source_worker_run_id,'reviewId',review.id
            ) || CASE WHEN d.runtime_profile_version IS NULL THEN '{}'::jsonb
                ELSE jsonb_build_object('runtimeProfileVersion',d.runtime_profile_version) END INTO expected
            FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=(w.id,w.latest_readiness_evaluation_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN agents.worker_definitions definition ON definition.id=d.worker_definition_id
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id,a.id)=(w.id,gate.id,NEW.assignment_id)
            JOIN platform.operation_execution_assignments parent ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
                (w.organization_id,w.project_id,w.operation_id,a.operation_assignment_id)
            JOIN governance.worker_result_reviews review ON (review.organization_id,review.project_id,review.reviewer_worker_run_id,
                                                            review.source_worker_run_id,review.id)=
                (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id,NEW.qa_review_id)
            JOIN context.context_package_versions context_version ON (context_version.organization_id,context_version.project_id,context_version.id)=
                (w.organization_id,w.project_id,w.context_package_version_id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id,execution.plan_version_id)=
                (w.organization_id,w.project_id,w.operation_id,gate.plan_version_id)
            JOIN work.plan_versions pv ON (pv.organization_id,pv.project_id,pv.id)=
                (execution.organization_id,execution.project_id,execution.plan_version_id)
            JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.epic_id,plan.id)=
                (w.organization_id,w.project_id,t.epic_id,pv.plan_id)
            JOIN governance.plan_version_decisions decision ON (decision.organization_id,decision.project_id,decision.plan_version_id,
                                                                decision.id,decision.content_hash)=
                (execution.organization_id,execution.project_id,pv.id,execution.decision_id,pv.content_hash)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (execution.organization_id,execution.project_id,execution.operation_id,t.id)
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(plan_item.value)->0->'acceptance_criteria' AS descriptions
                FROM jsonb_array_elements(pv.snapshot->'items') AS plan_item(value)
                WHERE plan_item.value->>'id'=item.item_id::text
                HAVING count(*)=1
            ) approved_item
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object('criterionId',item.item_id::text || ':' || criterion.ordinality::text,
                           'description',criterion.value,'verificationMethod','INDEPENDENT_QA') ORDER BY criterion.ordinality) AS entries
                FROM jsonb_array_elements(approved_item.descriptions) WITH ORDINALITY AS criterion(value,ordinality)
                HAVING count(*)>0 AND bool_and(jsonb_typeof(criterion.value)='string' AND criterion.value#>>'{}' ~ '[^[:space:]]')
            ) criteria
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object(
                    'objectType',CASE ref.value->>'kind' WHEN 'ARTIFACT_VERSION' THEN 'ArtifactVersion'
                        WHEN 'REQUIREMENT_VERSION' THEN 'RequirementVersion' WHEN 'SOURCE_VERSION' THEN 'SourceVersion' END,
                    'objectId',ref.value->'objectId','versionId',ref.value->'versionId','checksum',ref.value->'contentDigest'
                ) ORDER BY (ref.value->>'kind') COLLATE "C", (ref.value->>'versionId') COLLATE "C") AS refs
                FROM jsonb_array_elements(context_version.builder_manifest->'items') AS ref(value)
            ) evidence
            WHERE (w.organization_id,w.project_id,w.id,w.context_package_version_id,gate.id)=
                (NEW.organization_id,NEW.project_id,NEW.worker_run_id,NEW.context_version_id,NEW.evaluation_id)
              AND w.derivation_reason='INDEPENDENT_REVIEW' AND definition.worker_role='QUALITY_ASSURANCE'
              AND review.visible_result_reason IS NULL
              AND (gate.task_version,gate.context_package_version_id,gate.worker_definition_version_id)=
                  (t.row_version,context_version.id,d.id)
              AND gate.evaluation_status='COMPLETED' AND gate.gate_outcome='READY'
              AND gate.ready_snapshot#>>'{snapshot,task,plan_item_id}'=item.item_id::text
              AND gate.ready_snapshot#>>'{snapshot,task,plan_hash}'=encode(pv.content_hash,'hex')
              AND gate.ready_snapshot#>>'{snapshot,task,context_manifest_hash}'=encode(context_version.content_digest,'hex')
              AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
              AND decision.decision='APPROVE' AND item.item_id=ANY(decision.approved_items)
              AND evidence.refs=NEW.evidence;

            IF expected IS NULL OR NEW.qa_envelope IS DISTINCT FROM expected THEN
                RAISE EXCEPTION 'QA envelope must match the approved blind-first input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION execution.check_worker_qa_envelope() OWNER TO ai_res_owner;

CREATE FUNCTION execution.check_worker_qa_input_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            -- The preceding evidence trigger holds the reviewer Run lock. Review assignment takes the same lock.
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id,w.context_package_version_id)=
                      (NEW.organization_id,NEW.project_id,NEW.worker_run_id,NEW.context_version_id)
                  AND CASE WHEN w.derivation_reason='INDEPENDENT_REVIEW' THEN
                      NEW.evidence<>'[]'::jsonb AND EXISTS (
                          SELECT 1 FROM governance.worker_result_reviews review
                          JOIN agents.worker_runs author ON (author.organization_id,author.project_id,author.id)=
                              (review.organization_id,review.project_id,review.source_worker_run_id)
                          JOIN agents.worker_definition_versions version ON version.id=w.worker_definition_version_id
                          JOIN agents.worker_definitions definition ON definition.id=version.worker_definition_id
                          WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id,review.id,review.source_worker_run_id)=
                              (w.organization_id,w.project_id,w.id,NEW.qa_review_id,w.derived_from_worker_run_id)
                            AND definition.worker_role='QUALITY_ASSURANCE'
                            AND author.context_package_version_id<>w.context_package_version_id
                      ) ELSE NEW.qa_review_id IS NULL END
            ) THEN
                RAISE EXCEPTION 'Independent QA input requires the exact assigned Review and admitted evidence'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- The manifest used by 0083 and the locked physical references must describe the same QA evidence.
            IF NEW.qa_review_id IS NOT NULL AND (
                NOT governance.lock_current_manager_review_context(NEW.organization_id,NEW.project_id,NEW.context_version_id)
                OR EXISTS (
                    SELECT 1 FROM jsonb_array_elements(NEW.evidence) evidence(ref)
                    WHERE NOT EXISTS (
                        SELECT 1 FROM context.context_package_items item
                        LEFT JOIN requirements.requirement_versions requirement ON (requirement.organization_id,requirement.project_id,requirement.id)=
                            (item.organization_id,item.project_id,item.requirement_version_id)
                        LEFT JOIN artifacts.artifact_versions artifact ON (artifact.organization_id,artifact.project_id,artifact.id)=
                            (item.organization_id,item.project_id,item.artifact_version_id)
                        LEFT JOIN sources.source_versions source ON (source.organization_id,source.project_id,source.id)=
                            (item.organization_id,item.project_id,item.source_version_id)
                        WHERE (item.organization_id,item.project_id,item.context_package_version_id)=
                            (NEW.organization_id,NEW.project_id,NEW.context_version_id)
                          AND CASE item.item_kind
                              WHEN 'REQUIREMENT_VERSION' THEN evidence.ref->>'objectType'='RequirementVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(requirement.requirement_id::text,requirement.id::text)
                              WHEN 'ARTIFACT_VERSION' THEN evidence.ref->>'objectType'='ArtifactVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(artifact.artifact_id::text,artifact.id::text)
                                AND (evidence.ref->>'checksum' IS NULL OR evidence.ref->>'checksum'=encode(artifact.content_checksum,'hex'))
                              WHEN 'SOURCE_VERSION' THEN evidence.ref->>'objectType'='SourceVersion'
                                AND (evidence.ref->>'objectId',evidence.ref->>'versionId')=(source.source_id::text,source.id::text)
                                AND (evidence.ref->>'checksum' IS NULL OR evidence.ref->>'checksum'=encode(source.checksum_sha256,'hex'))
                              ELSE false END
                    )
                )
            ) THEN
                RAISE EXCEPTION 'Independent QA evidence does not match the admitted Context versions'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION execution.check_worker_qa_input_scope() OWNER TO ai_res_owner;

CREATE FUNCTION execution.check_worker_result_input_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE sealed jsonb;
                resources jsonb;
                expected_items integer;
                count_locked integer;
                total_locked integer;
        BEGIN
            SELECT cv.builder_manifest,g.scope_snapshot->'resources',cv.item_count INTO sealed,resources,expected_items
            FROM agents.worker_runs w
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,e.id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,a.grant_id)
            JOIN context.context_package_versions cv ON (cv.organization_id,cv.project_id,cv.id)=
                 (w.organization_id,w.project_id,w.context_package_version_id)
            WHERE (w.organization_id,w.project_id,w.id)=(NEW.organization_id,NEW.project_id,NEW.worker_run_id)
              AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
              AND a.id=NEW.assignment_id AND e.id=NEW.evaluation_id
              AND w.context_package_version_id=NEW.context_version_id AND e.context_package_version_id=cv.id
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
              AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
              AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp() AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
            FOR NO KEY UPDATE OF w FOR SHARE OF g;
            IF sealed IS NULL OR jsonb_typeof(resources) IS DISTINCT FROM 'array' THEN
                RAISE EXCEPTION 'Result input scope does not match sealed Worker input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF jsonb_array_length(resources)<>expected_items+1
               OR NOT (resources ? ('v1:CONTEXT_PACKAGE_VERSION:' || NEW.context_version_id::text))
               OR EXISTS (
                   SELECT 1 FROM jsonb_array_elements(sealed->'items') item(value)
                   WHERE NOT (resources ? ('v1:' || (item.value->>'kind') || ':' || (item.value->>'versionId')))
               ) OR EXISTS (
                SELECT 1 FROM jsonb_array_elements(NEW.evidence) ref(value)
                WHERE NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(sealed->'items') item(value)
                    CROSS JOIN LATERAL (SELECT jsonb_build_object(
                        'objectType', CASE item.value->>'kind'
                            WHEN 'REQUIREMENT_VERSION' THEN 'RequirementVersion'
                            WHEN 'SOURCE_VERSION' THEN 'SourceVersion'
                            WHEN 'ARTIFACT_VERSION' THEN 'ArtifactVersion' END,
                        'objectId',item.value->'objectId','versionId',item.value->'versionId'
                    ) AS exact_ref) allowed
                    WHERE ref.value=allowed.exact_ref OR
                          ref.value=allowed.exact_ref || jsonb_build_object('checksum',item.value->'contentDigest')
                )
            ) THEN
                RAISE EXCEPTION 'Result input scope does not match sealed Worker input'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;

            -- Use the same kind and parent order as the Worker input authority.
            PERFORM 1 FROM context.context_package_items i
            JOIN artifacts.artifact_versions v ON (v.id,v.organization_id,v.project_id)=(i.artifact_version_id,i.organization_id,i.project_id)
            JOIN artifacts.artifacts a ON (a.id,a.organization_id,a.project_id)=(v.artifact_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='ARTIFACT_VERSION' AND a.status='ACTIVE' ORDER BY a.id FOR SHARE OF a;
            GET DIAGNOSTICS total_locked = ROW_COUNT;

            PERFORM 1 FROM context.context_package_items i
            JOIN requirements.requirement_versions v ON (v.id,v.organization_id,v.project_id)=
                (i.requirement_version_id,i.organization_id,i.project_id)
            JOIN requirements.requirements r ON (r.id,r.organization_id,r.project_id)=(v.requirement_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='REQUIREMENT_VERSION' AND r.status='ACTIVE' ORDER BY r.id FOR SHARE OF r;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            total_locked := total_locked + count_locked;

            PERFORM 1 FROM context.context_package_items i
            JOIN sources.source_versions v ON (v.id,v.organization_id,v.project_id)=(i.source_version_id,i.organization_id,i.project_id)
            JOIN sources.sources s ON (s.id,s.organization_id,s.project_id)=(v.source_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=(NEW.context_version_id,NEW.organization_id,NEW.project_id)
              AND i.item_kind='SOURCE_VERSION' AND s.status='ACTIVE' ORDER BY s.id FOR SHARE OF s;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            IF total_locked+count_locked<>expected_items THEN
                RAISE EXCEPTION 'Result input scope has an unavailable Context resource'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION execution.check_worker_result_input_scope() OWNER TO ai_res_owner;

CREATE FUNCTION execution.finish_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean, final_tokens bigint, final_cost numeric) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            tenant_org uuid := nullif(current_setting('app.organization_id',true),'')::uuid;
            tenant_project uuid := nullif(current_setting('app.project_id',true),'')::uuid;
            charged numeric;
            paired_reservation uuid;
            outcome_time timestamptz;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR was_released IS NULL
               OR final_tokens IS NULL OR final_tokens<0
               OR (final_cost IS NOT NULL AND NOT (final_cost>=0 AND final_cost<'Infinity'::numeric))
               OR (was_released AND (final_tokens<>0 OR final_cost IS DISTINCT FROM 0::numeric)) THEN
                RETURN false;
            END IF;
            IF worker_run_ref IS NOT NULL THEN
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0));

            -- A revoked scope cannot reserve again, but its exact financial facts may still settle.
            SELECT coalesce(final_cost,r.reserved_cost),r.worker_budget_reservation_id INTO charged,paired_reservation
            FROM execution.product_model_budget_reservations r
            WHERE (r.id,r.organization_id,r.project_id,r.operation_id,r.reserved_tokens,r.reserved_cost)=
                (reservation_ref,tenant_org,tenant_project,operation_ref,expected_tokens,expected_cost)
              AND (r.manager_assignment_id,r.manager_workflow_run_id,r.worker_run_id,r.worker_grant_id)
                  IS NOT DISTINCT FROM (assignment_ref,workflow_run_ref,worker_run_ref,grant_ref);
            IF NOT FOUND THEN RETURN false; END IF;

            -- Check both outcomes before any write. A caller cannot commit half a
            -- settlement by ignoring a returned false from this command.
            IF EXISTS (
                SELECT 1 FROM execution.product_model_budget_settlements s
                WHERE s.reservation_id=reservation_ref
                  AND (s.released,s.actual_tokens,s.actual_cost) IS DISTINCT FROM (was_released,final_tokens,charged)
            ) THEN RETURN false; END IF;
            IF paired_reservation IS NOT NULL THEN
                PERFORM 1 FROM execution.worker_budget_reservations r
                JOIN execution.worker_run_budgets b USING (organization_id,project_id,worker_run_id)
                WHERE (r.id,r.organization_id,r.project_id,r.worker_run_id,r.reserved_tokens,r.reserved_cost,b.grant_id)=
                    (paired_reservation,tenant_org,tenant_project,worker_run_ref,expected_tokens,expected_cost,grant_ref)
                  AND r.product_controlled;
                IF NOT FOUND OR EXISTS (
                    SELECT 1 FROM execution.worker_budget_settlements s
                    WHERE s.reservation_id=paired_reservation
                      AND (s.released,s.actual_tokens,s.actual_cost) IS DISTINCT FROM (was_released,final_tokens,charged)
                ) THEN RETURN false; END IF;
            END IF;

            outcome_time := clock_timestamp();
            INSERT INTO execution.product_model_budget_settlements(reservation_id,released,actual_tokens,actual_cost,settled_at)
            VALUES (reservation_ref,was_released,final_tokens,charged,outcome_time)
            ON CONFLICT (reservation_id) DO NOTHING;
            IF paired_reservation IS NOT NULL THEN
                INSERT INTO execution.worker_budget_settlements(
                    reservation_id,organization_id,project_id,worker_run_id,released,actual_tokens,actual_cost,settled_at
                ) VALUES (paired_reservation,tenant_org,tenant_project,worker_run_ref,was_released,final_tokens,charged,outcome_time)
                ON CONFLICT (reservation_id) DO NOTHING;
            END IF;
            RETURN true;
        END
        $$;

ALTER FUNCTION execution.finish_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean, final_tokens bigint, final_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION execution.guard_check_result_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE ts timestamptz;
BEGIN  -- an evaluation is immutable once committed: its check results are written in the same transaction (created_at defaults to now())
  SELECT created_at INTO ts FROM execution.readiness_evaluations WHERE id = NEW.readiness_evaluation_id;
  IF ts IS NOT NULL AND ts <> now() THEN
    RAISE EXCEPTION 'check results must be written in the transaction that created the evaluation' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION execution.guard_check_result_insert() OWNER TO ai_res_owner;

CREATE FUNCTION execution.guard_readiness_error_outcome() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            IF NEW.evaluation_status = 'EVALUATOR_ERROR' AND NEW.gate_outcome IS NOT NULL THEN
                RAISE EXCEPTION 'an evaluator error must have an absent outcome' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION execution.guard_readiness_error_outcome() OWNER TO ai_res_owner;

CREATE FUNCTION execution.lock_run_for_evaluation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- the FK only takes KEY SHARE on the run, which does not conflict with the UPDATE that starts it: lock explicitly so "new evaluation" and "start with the previous one" serialise
  PERFORM 1 FROM agents.worker_runs WHERE id = NEW.worker_run_id FOR NO KEY UPDATE;
  RETURN NEW;
END $$;

ALTER FUNCTION execution.lock_run_for_evaluation() OWNER TO ai_res_owner;

CREATE FUNCTION execution.matches_assigned_worker_model_dispatch(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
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
        END $$;

ALTER FUNCTION execution.matches_assigned_worker_model_dispatch(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION execution.matches_assigned_worker_model_dispatch_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) RETURNS boolean
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            current_input record;
            profile_ref uuid := (quote->>'profileId')::uuid;
            profile_version_ref integer := (quote->>'profileVersion')::integer;
            output_tokens integer := (quote->>'maxOutputTokens')::integer;
            call_timeout double precision := (quote->>'timeoutSeconds')::double precision;
            quoted_expiry timestamptz := (quote->>'expiresAt')::timestamptz;
            valid_until timestamptz;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' OR NOT (requested_tokens>=output_tokens AND output_tokens>0 AND call_timeout>0
                AND call_timeout<'Infinity'::double precision AND requested_cost>=0 AND requested_cost<'Infinity'::numeric
                AND quoted_expiry>clock_timestamp() AND credential_expires>clock_timestamp()) IS TRUE
            THEN RETURN false; END IF;

            -- Observed writers take the lifecycle advisory lock from their profile-row trigger.
            -- Immutable profiles use a row lock; never acquire an observed row lock after the advisory lock.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            PERFORM 1 FROM platform.model_profiles p WHERE p.id=profile_ref AND p.identity_mode='IMMUTABLE' FOR SHARE OF p;

            SELECT locked.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) locked;
            IF NOT FOUND OR binding.result_id IS NOT NULL
              OR current_setting('app.organization_id',true) IS DISTINCT FROM binding.organization_id::text
              OR current_setting('app.project_id',true) IS DISTINCT FROM binding.project_id::text
              OR quote->>'correlationId' IS DISTINCT FROM binding.correlation_id::text
            THEN RETURN false; END IF;

            -- Uses the same ordered worker/resource locks as signed input delivery.
            SELECT admitted.envelope,admitted.valid_until,admitted.grant_scope_hash,admitted.model_profile_ref,admitted.classification,
                   admitted.egress_policy,admitted.budget_profile_version INTO current_input
            FROM execution.read_assigned_worker_budget_input(
                quote->'envelope'->>'runPurpose',assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
            IF NOT FOUND OR current_input.envelope IS DISTINCT FROM quote->'envelope'
                         OR (current_input.grant_scope_hash,current_input.model_profile_ref,current_input.classification,
                             current_input.egress_policy,current_input.budget_profile_version) IS DISTINCT FROM
                            (quote->>'grantScopeHash',profile_ref::text,quote->>'classification',quote->>'egress',quote->>'budgetProfileVersion')
            THEN RETURN false; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
                WHERE w.id=worker_run_ref AND w.status='RUNNING' AND e.id=evaluation_ref AND e.policy_engine_version=quote->>'policyVersion'
            ) THEN RETURN false; END IF;

            SELECT least(credential_expires,quoted_expiry,current_input.valid_until,p.deprecated_at) INTO valid_until
            FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref) AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
              AND p.egress=current_input.egress_policy AND current_input.classification=ANY(p.data_classifications)
              AND 'CHAT'=ANY(p.capabilities) AND requested_tokens<=p.context_window_tokens
              AND output_tokens<=p.max_output_tokens AND call_timeout<=p.timeout_seconds
              AND p.cost_currency='USD'
              AND (p.cost_input_per_million,p.cost_output_per_million)=( (quote->>'inputRate')::numeric,(quote->>'outputRate')::numeric )
              AND requested_cost=((requested_tokens-output_tokens)*p.cost_input_per_million
                                   + output_tokens*p.cost_output_per_million)/1000000;
            IF NOT FOUND OR clock_timestamp()+make_interval(secs=>call_timeout)>valid_until THEN RETURN false; END IF;

            -- Settlement takes the Run ledger lock before the product ledger lock. The open-pair check only needs the Run lock.
            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
            IF NOT EXISTS (
                SELECT 1
                FROM execution.product_model_budget_reservations product
                JOIN execution.worker_budget_reservations worker
                  ON (worker.id,worker.organization_id,worker.project_id,worker.worker_run_id,worker.reserved_tokens,worker.reserved_cost)=
                     (product.worker_budget_reservation_id,product.organization_id,product.project_id,
                      product.worker_run_id,product.reserved_tokens,product.reserved_cost)
                JOIN execution.worker_run_budgets budget
                  ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                     (worker.organization_id,worker.project_id,worker.worker_run_id)
                WHERE (product.id,product.worker_budget_reservation_id,product.organization_id,product.project_id,product.operation_id,
                       product.worker_run_id,product.worker_grant_id,product.reserved_tokens,product.reserved_cost,budget.grant_id)=
                      (reservation_ref,reservation_ref,binding.organization_id,binding.project_id,operation_ref,
                       worker_run_ref,grant_ref,requested_tokens,requested_cost,grant_ref)
                  AND worker.product_controlled
                  AND NOT EXISTS (SELECT 1 FROM execution.product_model_budget_settlements s WHERE s.reservation_id=product.id)
                  AND NOT EXISTS (SELECT 1 FROM execution.worker_budget_settlements s WHERE s.reservation_id=worker.id)
            ) THEN RETURN false; END IF;
            RETURN clock_timestamp()+make_interval(secs=>call_timeout)<=valid_until;
        END $$;

ALTER FUNCTION execution.matches_assigned_worker_model_dispatch_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION execution.matches_primary_worker_lineage(org_ref uuid, project_ref uuid, child_ref uuid, parent_ref uuid) RETURNS boolean
    LANGUAGE sql STABLE
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_runs child
                WHERE (child.organization_id,child.project_id,child.id)=(org_ref,project_ref,child_ref)
                  AND (
                      (parent_ref IS NULL AND child.derived_from_worker_run_id IS NULL
                       AND child.derivation_reason IS NULL AND child.attempt_number=1)
                      OR (child.derivation_reason='REWORK' AND child.derived_from_worker_run_id=parent_ref AND EXISTS (
                          SELECT 1 FROM agents.worker_runs parent
                          JOIN agents.worker_run_events decision
                            ON (decision.worker_run_id,decision.event_id,decision.aggregate_sequence,decision.aggregate_version)=
                               (parent.id,child.rework_source_event_id,parent.last_event_sequence,parent.row_version)
                          JOIN agents.worker_run_events derived
                            ON (derived.worker_run_id,derived.aggregate_sequence,derived.causation_id)=
                               (child.id,2,decision.event_id)
                          JOIN work.tasks task
                            ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                               (child.organization_id,child.project_id,child.operation_id,child.task_id)
                          WHERE (parent.organization_id,parent.project_id,parent.id)=(org_ref,project_ref,parent_ref)
                            AND parent.status='REWORK_REQUIRED'
                            AND (decision.event_type,decision.schema_version,decision.to_status)=
                                ('worker_run.rework_required',1,'REWORK_REQUIRED')
                            AND decision.data->'derivedRunRequired'='true'::jsonb
                            AND (derived.event_type,derived.schema_version)=('worker_run.derived',1)
                            AND derived.data=jsonb_build_object(
                                'sourceWorkerRunId',parent.id,'derivedWorkerRunId',child.id,'derivationReason','REWORK')
                            AND ((task.id,task.operation_id)=(parent.task_id,parent.operation_id)
                                 OR task.derived_from_task_id=parent.task_id)
                      ))
                  )
            );
        $$;

ALTER FUNCTION execution.matches_primary_worker_lineage(org_ref uuid, project_ref uuid, child_ref uuid, parent_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION execution.read_assigned_worker_budget_input(purpose text, assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(envelope jsonb, valid_until timestamp with time zone, grant_scope_hash text, model_profile_ref text, classification text, egress_policy text, budget_profile_version text)
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF purpose='INDEPENDENT_QA' THEN
                RETURN QUERY SELECT input.envelope,input.valid_until,input.grant_scope_hash,
                    input.model_profile_ref,input.classification,input.egress_policy,input.budget_profile_version
                FROM platform.read_worker_qa_delivery(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) input;
            ELSIF purpose='PRIMARY' THEN
                RETURN QUERY SELECT input.envelope,input.valid_until,input.grant_scope_hash,
                    input.model_profile_ref,input.classification,input.egress_policy,input.budget_profile_version
                FROM platform.read_worker_primary_delivery(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,NULL,NULL,NULL,NULL
                ) input
                WHERE input.envelope->'allowedTools'='[]'::jsonb;
            END IF;
        END $$;

ALTER FUNCTION execution.read_assigned_worker_budget_input(purpose text, assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION execution.require_confirmed_worker_entry() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NEW; END IF;
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id) =
                      (NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
                  AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
                  AND (NEW.status<>'RUNNING' OR NEW.started_at IS NULL
                       OR NEW.workflow_id IS DISTINCT FROM parent.workflow_id
                       OR NEW.workflow_run_id IS DISTINCT FROM parent.workflow_run_id::text
                       OR NOT EXISTS (
                           SELECT 1 FROM execution.worker_result_input_scopes input
                           JOIN platform.worker_dispatch_assignments dispatch ON dispatch.id=input.assignment_id
                           WHERE (input.organization_id,input.project_id,input.worker_run_id,input.evaluation_id) =
                                 (NEW.organization_id,NEW.project_id,NEW.id,NEW.started_with_readiness_evaluation_id)
                             AND dispatch.operation_assignment_id=parent.id
                             AND dispatch.id::text=current_setting('app.worker_start_assignment',true)
                       ))
            ) THEN
                RAISE EXCEPTION 'the protected WorkerRun first entry must commit execution and admitted input'
                    USING ERRCODE='check_violation', CONSTRAINT='worker_confirmed_first_entry';
            END IF;
            RETURN NEW;
        END
        $$;

ALTER FUNCTION execution.require_confirmed_worker_entry() OWNER TO ai_res_owner;

CREATE FUNCTION execution.require_current_dispatch_lease() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NULL; END IF;
            IF TG_OP = 'UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NULL; END IF;
            IF NOT EXISTS (
                   SELECT 1 FROM execution.readiness_dispatch_leases l
                   JOIN execution.readiness_evaluations e ON e.id=l.evaluation_id AND e.worker_run_id=l.worker_run_id
                   WHERE l.worker_run_id=NEW.id AND l.evaluation_id=NEW.started_with_readiness_evaluation_id
                     AND l.id::text=current_setting('app.revalidated_worker_dispatch_lease', true)
                     AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp() AND e.output_contract_hash IS NOT NULL
               ) THEN
                RAISE EXCEPTION 'the WorkerRun has no current readiness dispatch lease for this transaction'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION execution.require_current_dispatch_lease() OWNER TO ai_res_owner;

CREATE FUNCTION execution.require_worker_qa_input_start() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id)=(NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
            ) AND NOT EXISTS (
                SELECT 1 FROM execution.worker_result_input_scopes admitted
                WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,admitted.context_version_id)=
                    (NEW.organization_id,NEW.project_id,NEW.id,NEW.started_with_readiness_evaluation_id,NEW.context_package_version_id)
                  AND admitted.assignment_id=nullif(current_setting('app.worker_start_assignment',true),'')::uuid
                  AND admitted.qa_review_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Independent QA start requires its exact admitted Review scope'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION execution.require_worker_qa_input_start() OWNER TO ai_res_owner;

CREATE FUNCTION execution.require_worker_result_input_start() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id)=(NEW.organization_id,NEW.project_id,NEW.worker_run_id)
                  AND w.started_with_readiness_evaluation_id=NEW.evaluation_id
                  AND w.context_package_version_id=NEW.context_version_id AND w.started_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Result input scope requires the first WorkerRun start in the same transaction'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION execution.require_worker_result_input_start() OWNER TO ai_res_owner;

CREATE FUNCTION execution.require_worker_start_issuance() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            dispatch_id uuid;
            grant_id uuid;
            issued platform.worker_activity_receipts%ROWTYPE;
        BEGIN
            IF NEW.started_with_readiness_evaluation_id IS NULL THEN RETURN NEW; END IF;
            IF TG_OP='UPDATE' AND OLD.started_with_readiness_evaluation_id IS NOT NULL THEN RETURN NEW; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments parent
                WHERE (parent.organization_id,parent.project_id,parent.operation_id) =
                      (NEW.organization_id,NEW.project_id,NEW.operation_id)
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
            ) THEN RETURN NEW; END IF;

            dispatch_id := nullif(current_setting('app.worker_start_assignment',true),'')::uuid;
            -- Serialize with registration of a new attempt and with revocation.
            SELECT a.grant_id INTO grant_id
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=a.worker_run_id AND l.evaluation_id=a.evaluation_id
            WHERE a.id=dispatch_id AND a.worker_run_id=NEW.id AND a.evaluation_id=NEW.started_with_readiness_evaluation_id
              AND (parent.organization_id,parent.project_id,parent.operation_id) =
                  (NEW.organization_id,NEW.project_id,NEW.operation_id)
              AND (g.organization_id,g.project_id)=(NEW.organization_id,NEW.project_id)
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              -- The deferred lease constraint also fences grant expiry and the Run deadline.
              AND l.expires_at<=g.expires_at AND (NEW.deadline_at IS NULL OR l.expires_at<=NEW.deadline_at)
            FOR UPDATE OF a FOR SHARE OF parent,g;
            IF FOUND THEN
                -- Read again after acquiring the dispatch lock, including attempts committed while we waited.
                SELECT * INTO issued FROM platform.worker_activity_receipts
                WHERE assignment_id=dispatch_id ORDER BY attempt DESC LIMIT 1;
                IF FOUND AND encode(issued.token_digest,'hex')=current_setting('app.worker_start_token_digest',true)
                   AND platform.matches_worker_dispatch(
                       dispatch_id,NEW.operation_id,issued.workflow_run_id,NEW.id,NEW.started_with_readiness_evaluation_id,
                       grant_id,issued.namespace,issued.activity_id
                   ) THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'the WorkerRun has no current Worker Activity issuance for this transaction'
                USING ERRCODE='check_violation', CONSTRAINT='worker_start_native_receipt';
        END
        $$;

ALTER FUNCTION execution.require_worker_start_issuance() OWNER TO ai_res_owner;

CREATE FUNCTION execution.reserve_assigned_worker_model_budget(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $_$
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
        END $_$;

ALTER FUNCTION execution.reserve_assigned_worker_model_budget(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION execution.reserve_assigned_worker_model_budget_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) RETURNS text
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            current_input record;
            profile_ref uuid := (quote->>'profileId')::uuid;
            profile_version_ref integer := (quote->>'profileVersion')::integer;
            output_tokens integer := (quote->>'maxOutputTokens')::integer;
            call_timeout double precision := (quote->>'timeoutSeconds')::double precision;
            quoted_expiry timestamptz := (quote->>'expiresAt')::timestamptz;
            valid_until timestamptz;
            outcome text;
        BEGIN
            IF NOT (requested_tokens>=output_tokens AND output_tokens>0 AND call_timeout>0
                AND call_timeout<'Infinity'::double precision AND requested_cost>=0 AND requested_cost<'Infinity'::numeric
                AND quoted_expiry>clock_timestamp() AND credential_expires>clock_timestamp()) IS TRUE
            THEN RETURN 'DENIED'; END IF;

            -- Observed writers take the lifecycle advisory lock from their profile-row trigger.
            -- Immutable profiles use a row lock; never acquire an observed row lock after the advisory lock.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            PERFORM 1 FROM platform.model_profiles p WHERE p.id=profile_ref AND p.identity_mode='IMMUTABLE' FOR SHARE OF p;

            SELECT locked.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) locked;
            IF NOT FOUND OR binding.result_id IS NOT NULL
              OR current_setting('app.organization_id',true) IS DISTINCT FROM binding.organization_id::text
              OR current_setting('app.project_id',true) IS DISTINCT FROM binding.project_id::text
              OR quote->>'correlationId' IS DISTINCT FROM binding.correlation_id::text
            THEN RETURN 'DENIED'; END IF;

            -- Uses the same ordered worker/resource locks as signed input delivery.
            SELECT admitted.envelope,admitted.valid_until,admitted.grant_scope_hash,admitted.model_profile_ref,admitted.classification,
                   admitted.egress_policy,admitted.budget_profile_version INTO current_input
            FROM execution.read_assigned_worker_budget_input(
                quote->'envelope'->>'runPurpose',assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
            IF NOT FOUND OR current_input.envelope IS DISTINCT FROM quote->'envelope'
                         OR (current_input.grant_scope_hash,current_input.model_profile_ref,current_input.classification,
                             current_input.egress_policy,current_input.budget_profile_version) IS DISTINCT FROM
                            (quote->>'grantScopeHash',profile_ref::text,quote->>'classification',quote->>'egress',quote->>'budgetProfileVersion')
            THEN RETURN 'DENIED'; END IF;
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
                WHERE w.id=worker_run_ref AND w.status='RUNNING' AND e.id=evaluation_ref AND e.policy_engine_version=quote->>'policyVersion'
            ) THEN RETURN 'DENIED'; END IF;

            SELECT least(credential_expires,quoted_expiry,current_input.valid_until,p.deprecated_at) INTO valid_until
            FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref) AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
              AND p.egress=current_input.egress_policy AND current_input.classification=ANY(p.data_classifications)
              AND 'CHAT'=ANY(p.capabilities) AND requested_tokens<=p.context_window_tokens
              AND output_tokens<=p.max_output_tokens AND call_timeout<=p.timeout_seconds
              AND p.cost_currency='USD'
              AND (p.cost_input_per_million,p.cost_output_per_million)=( (quote->>'inputRate')::numeric,(quote->>'outputRate')::numeric )
              AND requested_cost=((requested_tokens-output_tokens)*p.cost_input_per_million
                                   + output_tokens*p.cost_output_per_million)/1000000;
            IF NOT FOUND OR clock_timestamp()+make_interval(secs=>call_timeout)>valid_until THEN RETURN 'DENIED'; END IF;

            outcome := execution.reserve_product_model_budget(
                operation_ref,NULL,NULL,worker_run_ref,grant_ref,reservation_ref,requested_tokens,requested_cost
            );
            -- The existing combined reserve can wait on the shared monthly budget lock. A denial after inserts must roll back.
            IF outcome='RESERVED' AND (clock_timestamp()+make_interval(secs=>call_timeout)>valid_until OR NOT EXISTS (
                SELECT 1 FROM platform.model_profiles p WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref)
                  AND p.status='APPROVED' AND (p.deprecated_at IS NULL OR clock_timestamp()+make_interval(secs=>call_timeout)<=p.deprecated_at)
            )) THEN RAISE EXCEPTION 'Worker model budget authority expired' USING ERRCODE='check_violation'; END IF;
            RETURN outcome;
        END $$;

ALTER FUNCTION execution.reserve_assigned_worker_model_budget_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION execution.reserve_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            tenant_org uuid := nullif(current_setting('app.organization_id',true),'')::uuid;
            tenant_project uuid := nullif(current_setting('app.project_id',true),'')::uuid;
            is_manager boolean := assignment_ref IS NOT NULL AND workflow_run_ref IS NOT NULL
                                  AND worker_run_ref IS NULL AND grant_ref IS NULL;
            admission_time timestamptz;
            admission_month date;
            authority_expires timestamptz;
            granted_profile text;
            run_max_tokens bigint;
            run_max_cost numeric;
            run_used_tokens numeric;
            run_used_cost numeric;
            occupied numeric;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed'
               OR requested_tokens IS NULL OR requested_tokens<0 OR requested_cost IS NULL
               OR NOT (requested_cost>=0 AND requested_cost<'Infinity'::numeric) THEN
                RETURN 'INVALID';
            END IF;
            IF tenant_org IS NULL OR tenant_project IS NULL OR reservation_ref IS NULL
               OR (NOT is_manager AND (assignment_ref IS NOT NULL OR workflow_run_ref IS NOT NULL
                   OR worker_run_ref IS NULL OR grant_ref IS NULL)) THEN
                RETURN 'DENIED';
            END IF;

            -- Match cancellation's assignment-before-Operation order.
            IF is_manager THEN
                PERFORM 1 FROM platform.operation_execution_assignments a
                WHERE (a.id,a.operation_id,a.organization_id,a.project_id,a.workflow_run_id)=
                    (assignment_ref,operation_ref,tenant_org,tenant_project,workflow_run_ref)
                  AND a.workflow_type='ManagerIntakeWorkflow' AND a.workflow_contract_version=1 AND a.task_queue='ai-res-manager'
                  AND a.workflow_id='operation-'||operation_ref::text AND a.start_admitted AND a.revoked_at IS NULL
                FOR SHARE OF a;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;
            END IF;
            PERFORM 1 FROM operations.operations o
            WHERE (o.id,o.organization_id,o.project_id)=(operation_ref,tenant_org,tenant_project)
              AND o.status='RUNNING' AND (NOT is_manager OR o.operation_type='MANAGER_MESSAGE')
            FOR SHARE OF o;
            IF NOT FOUND THEN RETURN 'DENIED'; END IF;

            IF NOT is_manager THEN
                PERFORM 1 FROM agents.worker_runs w
                WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=(worker_run_ref,operation_ref,tenant_org,tenant_project)
                  AND w.status='RUNNING' AND w.started_at IS NOT NULL AND w.started_with_readiness_evaluation_id IS NOT NULL
                FOR SHARE OF w;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                SELECT least(w.deadline_at,g.expires_at),e.budget_profile_version INTO authority_expires,granted_profile
                FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.organization_id,g.project_id)=(w.id,w.organization_id,w.project_id)
                JOIN execution.readiness_evaluations e ON (e.id,e.worker_run_id)=(w.started_with_readiness_evaluation_id,w.id)
                WHERE w.id=worker_run_ref AND g.id=grant_ref AND g.revoked_at IS NULL
                  AND w.latest_readiness_evaluation_id=e.id AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
                  AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
                  AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                  AND e.budget_profile_version=g.scope_snapshot->>'budgetProfileVersion'
                  AND NOT EXISTS (
                      SELECT 1 FROM execution.readiness_evaluations newer
                      WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number
                  ) AND NOT EXISTS (
                      SELECT 1 FROM execution.readiness_evaluation_events invalidated
                      WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale'
                  )
                FOR SHARE OF g;
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                -- Keep the original Run ledger's lock key, before the product lock.
                PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:'||worker_run_ref::text,0));
                SELECT b.max_total_tokens,b.max_cost INTO run_max_tokens,run_max_cost
                FROM execution.worker_run_budgets b
                WHERE (b.worker_run_id,b.organization_id,b.project_id,b.grant_id,b.budget_profile_version)=
                    (worker_run_ref,tenant_org,tenant_project,grant_ref,granted_profile)
                  AND (b.max_cost IS NULL OR b.currency='USD');
                IF NOT FOUND THEN RETURN 'DENIED'; END IF;

                SELECT coalesce(sum(usage.tokens),0),coalesce(sum(usage.cost),0) INTO run_used_tokens,run_used_cost
                FROM (
                    SELECT coalesce(s.actual_tokens,r.reserved_tokens) AS tokens,coalesce(s.actual_cost,r.reserved_cost) AS cost
                    FROM execution.worker_budget_reservations r
                    LEFT JOIN execution.worker_budget_settlements s ON s.reservation_id=r.id
                    WHERE (r.worker_run_id,r.organization_id,r.project_id)=(worker_run_ref,tenant_org,tenant_project)
                    UNION ALL
                    -- Prices or pending holds from 0079 had no corresponding Run row.
                    SELECT coalesce(s.actual_tokens,r.reserved_tokens),coalesce(s.actual_cost,r.reserved_cost)
                    FROM execution.product_model_budget_reservations r
                    LEFT JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
                    WHERE (r.worker_run_id,r.organization_id,r.project_id)=(worker_run_ref,tenant_org,tenant_project)
                      AND r.worker_budget_reservation_id IS NULL
                ) usage;
                IF (run_max_tokens IS NOT NULL AND run_used_tokens+requested_tokens>run_max_tokens)
                   OR (run_max_cost IS NOT NULL AND run_used_cost+requested_cost>run_max_cost) THEN
                    RETURN 'EXHAUSTED';
                END IF;
            END IF;

            PERFORM pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0));
            admission_time := clock_timestamp();
            IF authority_expires IS NOT NULL AND authority_expires<=admission_time THEN RETURN 'DENIED'; END IF;
            admission_month := date_trunc('month',admission_time AT TIME ZONE 'UTC')::date;
            -- Unknown charges keep their hold across midnight and month rollover.
            -- A late positive settlement counts in both implicated UTC periods.
            SELECT coalesce(sum(CASE WHEN s.reservation_id IS NULL THEN r.reserved_cost ELSE s.actual_cost END),0)
                INTO occupied
            FROM execution.product_model_budget_reservations r
            LEFT JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
            WHERE s.reservation_id IS NULL OR r.month_start=admission_month OR s.month_start=admission_month;
            IF occupied+requested_cost>50 THEN RETURN 'EXHAUSTED'; END IF;

            IF NOT is_manager THEN
                INSERT INTO execution.worker_budget_reservations(
                    id,organization_id,project_id,worker_run_id,reserved_tokens,reserved_cost,reserved_at,product_controlled
                ) VALUES (reservation_ref,tenant_org,tenant_project,worker_run_ref,requested_tokens,requested_cost,admission_time,true);
            END IF;
            INSERT INTO execution.product_model_budget_reservations (
                id,organization_id,project_id,operation_id,manager_assignment_id,manager_workflow_run_id,
                worker_run_id,worker_grant_id,reserved_tokens,reserved_cost,reserved_at,worker_budget_reservation_id
            ) VALUES (reservation_ref,tenant_org,tenant_project,operation_ref,assignment_ref,workflow_run_ref,
                      worker_run_ref,grant_ref,requested_tokens,requested_cost,admission_time,
                      CASE WHEN is_manager THEN NULL ELSE reservation_ref END);
            RETURN 'RESERVED';
        END
        $$;

ALTER FUNCTION execution.reserve_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) OWNER TO ai_res_owner;

CREATE FUNCTION governance.assert_baseline_approved() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- deferred: a baseline exists only together with an APPROVED approval of a human user for exactly this baseline (written in the same transaction)
  IF NOT EXISTS (SELECT 1 FROM governance.approvals a WHERE a.baseline_id = NEW.id AND a.decision = 'APPROVED') THEN
    RAISE EXCEPTION 'baseline % has no APPROVED approval of a human user', NEW.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION governance.assert_baseline_approved() OWNER TO ai_res_owner;

CREATE FUNCTION governance.assert_baseline_complete() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE n int; expected int;
BEGIN  -- deferred: the baseline holds exactly item_count items (a partial snapshot rolls the transaction back)
  SELECT item_count INTO expected FROM governance.baselines WHERE id = (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
  IF expected IS NULL THEN RETURN NULL; END IF;
  SELECT count(*) INTO n FROM governance.baseline_items WHERE baseline_id = (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
  IF n <> expected THEN RAISE EXCEPTION 'baseline % declares % items but holds %', (to_jsonb(NEW) ->> TG_ARGV[0]), expected, n USING ERRCODE = 'integrity_constraint_violation'; END IF;
  RETURN NULL;
END $$;

ALTER FUNCTION governance.assert_baseline_complete() OWNER TO ai_res_owner;

CREATE FUNCTION governance.audit_worker_manager_rework_review() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,action,object_type,object_id,
                result,correlation_id,details)
            VALUES (gen_random_uuid(),NEW.organization_id,NEW.project_id,NEW.recorded_at,'MANAGER',NEW.manager_id,
                'WORKER_MANAGER_REWORK_REVIEW_RECORDED','WORKER_RESULT_REVIEW',NEW.id,'SUCCEEDED',NEW.correlation_id,
                jsonb_build_object('sourceWorkerRunId',NEW.source_worker_run_id,'workerResultId',NEW.source_result_id,
                    'verificationId',NEW.verification_id));
            RETURN NULL;
        END $$;

ALTER FUNCTION governance.audit_worker_manager_rework_review() OWNER TO ai_res_owner;

CREATE FUNCTION governance.check_manager_worker_result_decision() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM 1 FROM platform.operation_execution_assignments p
            JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id,w.id)=
                (p.organization_id,p.project_id,p.operation_id,NEW.worker_run_id)
            JOIN governance.worker_result_verifications v ON (v.organization_id,v.project_id,v.source_worker_run_id,v.source_result_id,v.id)=
                (w.organization_id,w.project_id,w.id,NEW.worker_result_id,NEW.verification_id)
            WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.workflow_run_id)=
                (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.assignment_id,NEW.workflow_run_id)
              AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
              AND p.start_admitted AND p.revoked_at IS NULL
              AND 'manager.record_worker_result_review'=ANY(p.allowed_actions)
              AND w.context_package_version_id=NEW.context_package_version_id
              AND w.row_version=NEW.expected_worker_run_version
              AND ROW(v.review_id,v.verification_status,v.qa_outcome,v.human_approval_required,v.escalation_required)
                  IS NOT DISTINCT FROM ROW(NEW.qa_review_id,NEW.verification_status,NEW.qa_outcome,NEW.human_approval_required,NEW.escalation_required)
            FOR SHARE OF p,w;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Manager result review must match its exact assignment and verification'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.check_manager_worker_result_decision() OWNER TO ai_res_owner;

CREATE FUNCTION governance.check_plan_worker_readiness_assignment() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM 1 FROM platform.operation_execution_assignments assignment
            WHERE (assignment.organization_id,assignment.project_id,assignment.operation_id,assignment.id,assignment.workflow_run_id)=
                  (NEW.organization_id,NEW.project_id,NEW.operation_id,NEW.assignment_id,NEW.workflow_run_id)
              AND assignment.workflow_type='PlanExecutionWorkflow' AND assignment.workflow_contract_version=2
              AND assignment.start_admitted AND assignment.revoked_at IS NULL
              AND 'plan.record_worker_readiness'=ANY(assignment.allowed_actions)
            FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Manager readiness requires its exact Plan v2 assignment'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.check_plan_worker_readiness_assignment() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_approval_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE s text;
BEGIN  -- a decision is recorded only for a version that can still be decided
  IF NEW.requirement_version_id IS NOT NULL THEN SELECT status INTO s FROM requirements.requirement_versions WHERE id = NEW.requirement_version_id;
  ELSIF NEW.artifact_version_id IS NOT NULL THEN SELECT status INTO s FROM artifacts.artifact_versions WHERE id = NEW.artifact_version_id;
  ELSE RETURN NEW; END IF;
  IF s IS NULL OR s IN ('REJECTED','SUPERSEDED','ARCHIVED') THEN
    RAISE EXCEPTION 'cannot record a decision for a version in status %', coalesce(s, 'missing') USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_approval_insert() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_baseline_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE prev int;
BEGIN  -- baselines form a chain: number n follows exactly number n-1 of the same project (no forks)
  IF NEW.previous_baseline_id IS NOT NULL THEN
    SELECT baseline_number INTO prev FROM governance.baselines WHERE id = NEW.previous_baseline_id;
    IF prev IS DISTINCT FROM NEW.baseline_number - 1 THEN
      RAISE EXCEPTION 'baseline % must follow baseline number %', NEW.baseline_number, NEW.baseline_number - 1 USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_baseline_insert() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_baseline_item_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE b timestamptz; s text;
BEGIN  -- items exist only in the transaction that created the baseline, and only for approved versions
  SELECT created_at INTO b FROM governance.baselines WHERE id = NEW.baseline_id;
  IF b IS NULL OR b <> now() THEN
    RAISE EXCEPTION 'baseline % is sealed: items can only be added in the transaction that creates it', NEW.baseline_id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.requirement_version_id IS NOT NULL THEN
    SELECT status INTO s FROM requirements.requirement_versions WHERE id = NEW.requirement_version_id;
    IF s IS NULL OR s NOT IN ('APPROVED','IN_BASELINE') THEN RAISE EXCEPTION 'requirement version % is % and cannot enter a baseline', NEW.requirement_version_id, coalesce(s, 'missing') USING ERRCODE = 'integrity_constraint_violation'; END IF;
  ELSE
    SELECT status INTO s FROM artifacts.artifact_versions WHERE id = NEW.artifact_version_id;
    IF s IS NULL OR s NOT IN ('APPROVED','PUBLISHED') THEN RAISE EXCEPTION 'artifact version % is % and cannot enter a baseline', NEW.artifact_version_id, coalesce(s, 'missing') USING ERRCODE = 'integrity_constraint_violation'; END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_baseline_item_insert() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_rule_approver() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- tenant rule versions: the approver is a user of the SAME organization (SYSTEM versions are written only by revisions)
  IF NEW.approver_user_id IS NOT NULL AND NEW.organization_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM iam.users u WHERE u.id = NEW.approver_user_id AND u.organization_id = NEW.organization_id) THEN
    RAISE EXCEPTION 'rule version approver is not a user of the rule''s organization' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_rule_approver() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_rule_record_scope() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE version_ref uuid; target governance.rule_versions%ROWTYPE;
BEGIN
  version_ref := (to_jsonb(NEW) ->> CASE TG_TABLE_NAME WHEN 'rule_validation_reports' THEN 'proposal_version_id'
     WHEN 'rule_exceptions' THEN 'target_version_id' ELSE 'rule_version_id' END)::uuid;
  SELECT * INTO target FROM governance.rule_versions WHERE id=version_ref;
  IF target.id IS NULL OR target.organization_id IS DISTINCT FROM NEW.organization_id
     OR (target.project_id IS NOT NULL AND target.project_id IS DISTINCT FROM NEW.project_id) THEN
    RAISE EXCEPTION 'rule record is outside its target tenant scope' USING ERRCODE='integrity_constraint_violation';
  END IF;
  IF TG_TABLE_NAME='rule_runtime_controls' THEN
    IF target.level IS DISTINCT FROM NEW.level THEN
      RAISE EXCEPTION 'rule control level mismatch' USING ERRCODE='integrity_constraint_violation';
    END IF;
  ELSIF TG_TABLE_NAME='rule_exceptions' THEN
    IF target.level='SYSTEM' OR NOT EXISTS (SELECT 1 FROM governance.rule_versions p WHERE p.id=NEW.permission_version_id
      AND (p.level='SYSTEM' OR (p.organization_id=NEW.organization_id AND (p.project_id IS NULL OR p.project_id=NEW.project_id)))) THEN
      RAISE EXCEPTION 'rule exception target or permission is outside its scope' USING ERRCODE='integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_rule_record_scope() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_version_facts() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE ok boolean;
BEGIN  -- BEFORE UPDATE of a version status. Args: [0] kind: REQUIREMENT | ARTIFACT. A status may only claim facts that exist for exactly this version.
  IF NEW.status IS NOT DISTINCT FROM OLD.status THEN RETURN NEW; END IF;
  IF NEW.status = 'APPROVED' THEN
    IF TG_ARGV[0] = 'REQUIREMENT' THEN
      SELECT EXISTS (SELECT 1 FROM governance.approvals a WHERE a.requirement_version_id = NEW.id AND a.decision = 'APPROVED') INTO ok;
    ELSE
      SELECT EXISTS (SELECT 1 FROM governance.approvals a WHERE a.artifact_version_id = NEW.id AND a.decision = 'APPROVED') INTO ok;
    END IF;
    IF NOT ok THEN RAISE EXCEPTION '% version % cannot become APPROVED without an APPROVED approval of a human user for this exact version', TG_ARGV[0], NEW.id USING ERRCODE = 'integrity_constraint_violation'; END IF;
  ELSIF NEW.status = 'IN_BASELINE' THEN
    SELECT EXISTS (SELECT 1 FROM governance.baseline_items i WHERE i.requirement_version_id = NEW.id) INTO ok;
    IF NOT ok THEN RAISE EXCEPTION 'requirement version % cannot become IN_BASELINE without a baseline item', NEW.id USING ERRCODE = 'integrity_constraint_violation'; END IF;
  ELSIF NEW.status = 'PUBLISHED' THEN
    SELECT EXISTS (SELECT 1 FROM artifacts.publications p WHERE p.artifact_version_id = NEW.id) INTO ok;
    IF NOT ok THEN RAISE EXCEPTION 'artifact version % cannot become PUBLISHED without a publication', NEW.id USING ERRCODE = 'integrity_constraint_violation'; END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION governance.guard_version_facts() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_manager_rework_review() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $_$
        BEGIN
            PERFORM 1 FROM agents.worker_runs run
            WHERE (run.organization_id,run.project_id,run.id,run.context_package_version_id)=
                  (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.context_package_version_id)
              AND run.result_ref->>'id'=NEW.source_result_id::text AND run.status='REVIEW_PENDING'
              AND run.started_with_readiness_evaluation_id IS NOT NULL
            FOR NO KEY UPDATE;
            IF NOT FOUND OR current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'Manager Review requires the exact WorkerRun in review'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.recorded_at := clock_timestamp();
            IF NOT governance.standard_worker_rework_evidenced(
                NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_result_id,
                NEW.context_package_version_id,NEW.verification_id,NEW.recorded_at
            ) OR NOT governance.lock_current_manager_review_context(NEW.organization_id,NEW.project_id,NEW.context_package_version_id)
              OR (CASE WHEN jsonb_typeof(NEW.reason_codes)='array' THEN jsonb_array_length(NEW.reason_codes)>0
                AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.reason_codes) AS reason(code)
                    WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[A-Z][A-Z0-9_]{0,63}$') ELSE false END) IS NOT TRUE THEN
                RAISE EXCEPTION 'Manager Review requires current LOW-risk STANDARD evidence and reason codes'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $_$;

ALTER FUNCTION governance.guard_worker_manager_rework_review() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_result_verification() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NEW.verification_status IN ('VERIFIED','VERIFIED_WITH_LIMITATIONS') AND NOT EXISTS (
                SELECT 1 FROM agents.worker_results result
                WHERE (result.organization_id,result.project_id,result.worker_run_id,result.id)=
                    (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_result_id)
                  AND result.payload->>'resultStatus'='COMPLETED'
            ) THEN
                RAISE EXCEPTION 'Verification requires a completed source result' USING ERRCODE='integrity_constraint_violation';
            END IF;
            IF NEW.qa_outcome IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM governance.worker_review_findings f
                WHERE (f.organization_id,f.project_id,f.review_id,f.outcome)=
                    (NEW.organization_id,NEW.project_id,NEW.review_id,NEW.qa_outcome)
            ) THEN
                RAISE EXCEPTION 'Verification must use the recorded independent QA outcome' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.guard_worker_result_verification() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_review_disclosure() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            finding_time timestamptz;
            allowed_reason text;
        BEGIN
            -- Serialize with both finding submission and repeated disclosure.
            SELECT review.visible_result_reason INTO allowed_reason
            FROM governance.worker_result_reviews review
            JOIN agents.worker_runs r ON (r.id,r.organization_id,r.project_id)=
                (review.reviewer_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (review.source_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=r.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(r.id,r.started_with_readiness_evaluation_id)
            WHERE (review.id,review.organization_id,review.project_id,r.id)=
                (NEW.review_id,NEW.organization_id,NEW.project_id,NEW.reviewer_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND r.derivation_reason='INDEPENDENT_REVIEW'
              AND r.derived_from_worker_run_id=source.id AND r.context_package_version_id<>source.context_package_version_id
              AND r.started_at IS NOT NULL AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')
              AND r.status IN ('RUNNING','RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING','COMPLETED')
            FOR NO KEY UPDATE OF r;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Review scope is unavailable' USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT recorded_at INTO finding_time FROM governance.worker_review_findings WHERE review_id=NEW.review_id;
            IF finding_time IS NULL AND allowed_reason IS NULL THEN
                RAISE EXCEPTION 'Independent findings are required before author disclosure'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.disclosed_at := greatest(clock_timestamp(), finding_time + interval '1 microsecond');
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.guard_worker_review_disclosure() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_review_finding() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $_$
        DECLARE first_disclosure timestamptz;
        BEGIN
            PERFORM 1 FROM governance.worker_result_reviews review
            JOIN agents.worker_runs r ON (r.id,r.organization_id,r.project_id)=
                (review.reviewer_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (review.source_worker_run_id,review.organization_id,review.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=r.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN agents.worker_results result ON result.worker_run_id=r.id AND result.id=NEW.reviewer_result_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(r.id,r.started_with_readiness_evaluation_id)
            WHERE (review.id,review.organization_id,review.project_id,r.id)=
                (NEW.review_id,NEW.organization_id,NEW.project_id,NEW.reviewer_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND r.derivation_reason='INDEPENDENT_REVIEW'
              AND r.derived_from_worker_run_id=source.id AND r.context_package_version_id<>source.context_package_version_id
              AND r.started_at IS NOT NULL AND e.id=NEW.readiness_evaluation_id
              AND r.status IN ('RUNNING','RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING','COMPLETED')
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')
              AND result.contract_version=r.output_contract_version AND result.payload->>'resultStatus'='COMPLETED'
              AND result.payload->>'outcome'=NEW.outcome
              AND ARRAY(SELECT DISTINCT lower(value#>>'{}') FROM
                    jsonb_path_query(result.payload,'$.findings[*].evidenceRefs[*].versionId') AS version_ref(value) ORDER BY 1)
                  =ARRAY(SELECT DISTINCT ref::text FROM unnest(NEW.evidence_refs) AS added(ref) ORDER BY 1)
              AND NOT EXISTS (
                    SELECT 1 FROM jsonb_path_query(result.payload,'$.findings[*].evidenceRefs[*]') AS evidence(ref)
                    WHERE NOT EXISTS (
                        SELECT 1 FROM context.context_package_versions cp
                        CROSS JOIN LATERAL jsonb_array_elements(cp.builder_manifest->'items') AS manifest(item)
                        WHERE (cp.organization_id,cp.project_id,cp.id)=(r.organization_id,r.project_id,r.context_package_version_id)
                          AND lower(ref->>'objectId')=item->>'objectId' AND lower(ref->>'versionId')=item->>'versionId'
                          AND item->>'kind'=CASE ref->>'objectType' WHEN 'RequirementVersion' THEN 'REQUIREMENT_VERSION'
                              WHEN 'SourceVersion' THEN 'SOURCE_VERSION' WHEN 'ArtifactVersion' THEN 'ARTIFACT_VERSION' END
                          AND (ref->>'checksum' IS NULL OR lower(ref->>'checksum')=item->>'contentDigest')
                          AND ref->>'fragmentId' IS NULL AND ref->>'locator' IS NULL AND ref->>'quote' IS NULL
                    )
              )
            FOR NO KEY UPDATE OF r;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Review finding must match the assigned QA result and its own started Gate'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            SELECT disclosed_at INTO first_disclosure FROM governance.worker_review_disclosures WHERE review_id=NEW.review_id;
            NEW.recorded_at := greatest(clock_timestamp(), first_disclosure + interval '1 microsecond');
            RETURN NEW;
        END $_$;

ALTER FUNCTION governance.guard_worker_review_finding() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_review_schedule() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM 1 FROM agents.worker_runs reviewer
            JOIN agents.worker_definition_versions dv ON dv.id=reviewer.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN agents.worker_runs source ON (source.id,source.organization_id,source.project_id)=
                (reviewer.derived_from_worker_run_id,reviewer.organization_id,reviewer.project_id)
            JOIN agents.worker_results result ON (result.id,result.worker_run_id,result.organization_id,result.project_id)=
                (NEW.source_result_id,source.id,source.organization_id,source.project_id)
            WHERE (reviewer.id,reviewer.organization_id,reviewer.project_id,source.id)=
                (NEW.reviewer_worker_run_id,NEW.organization_id,NEW.project_id,NEW.source_worker_run_id)
              AND d.worker_role='QUALITY_ASSURANCE' AND reviewer.derivation_reason='INDEPENDENT_REVIEW'
              AND reviewer.context_package_version_id<>source.context_package_version_id
              AND reviewer.started_at IS NULL AND reviewer.started_with_readiness_evaluation_id IS NULL
              AND reviewer.status IN ('CREATED','PREPARING','WAITING_FOR_GATE','QUEUED')
            FOR NO KEY UPDATE OF reviewer;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'A QA review must be bound before the reviewer starts and must match its exact author result'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            NEW.requested_at := clock_timestamp();
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.guard_worker_review_schedule() OWNER TO ai_res_owner;

CREATE FUNCTION governance.guard_worker_verification_plan() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_runs w
                WHERE (w.organization_id,w.project_id,w.id,w.task_id,w.context_package_version_id)=
                      (NEW.organization_id,NEW.project_id,NEW.source_worker_run_id,NEW.source_task_id,NEW.source_context_version_id)
                  AND w.status IN ('CREATED','PREPARING','WAITING_FOR_GATE','BLOCKED')
                  AND w.started_with_readiness_evaluation_id IS NULL
                  AND NOT EXISTS (SELECT 1 FROM agents.worker_results r WHERE r.worker_run_id=w.id)
                FOR SHARE OF w
            ) THEN
                RAISE EXCEPTION 'Verification plan requires its exact unstarted source' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.guard_worker_verification_plan() OWNER TO ai_res_owner;

CREATE FUNCTION governance.lock_current_manager_review_context(org_ref uuid, project_ref uuid, context_ref uuid) RETURNS boolean
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            manifest jsonb;
            manifest_refs jsonb;
            stored_refs jsonb;
            expected_items integer;
            total_locked integer;
            count_locked integer;
        BEGIN
            SELECT version.builder_manifest,version.item_count INTO manifest,expected_items FROM context.context_package_versions version
            WHERE (version.organization_id,version.project_id,version.id)=(org_ref,project_ref,context_ref)
              AND version.builder_manifest @> jsonb_build_object('builderVersion','explicit-refs-v1','schemaVersion','1.0',
                  'organizationId',org_ref,'projectId',project_ref)
              AND jsonb_typeof(version.builder_manifest->'items')='array';
            IF NOT FOUND OR expected_items<1 THEN RETURN false; END IF;

            SELECT jsonb_agg(jsonb_build_array(kind,ref) ORDER BY kind,ref) INTO manifest_refs
            FROM (SELECT node->>'kind' AS kind,node->>'versionId' AS ref FROM jsonb_array_elements(manifest->'items') node) entries
            HAVING count(*)=expected_items AND count(DISTINCT (kind,ref))=expected_items;
            SELECT jsonb_agg(jsonb_build_array(kind,ref) ORDER BY kind,ref) INTO stored_refs
            FROM (SELECT item_kind AS kind,coalesce(artifact_version_id,requirement_version_id,source_version_id)::text AS ref
                FROM context.context_package_items
                WHERE (organization_id,project_id,context_package_version_id)=(org_ref,project_ref,context_ref)
                  AND inclusion_role='PRIMARY' AND locator IS NULL AND provenance='{}'::jsonb) entries;
            IF manifest_refs IS NULL OR manifest_refs IS DISTINCT FROM stored_refs THEN RETURN false; END IF;

            -- Use the same root lock order as Worker input admission and context verification.
            PERFORM 1 FROM context.context_package_items item
            JOIN artifacts.artifact_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.artifact_version_id)
            JOIN artifacts.artifacts root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.artifact_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='ARTIFACT_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS total_locked = ROW_COUNT;

            PERFORM 1 FROM context.context_package_items item
            JOIN requirements.requirement_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.requirement_version_id)
            JOIN requirements.requirements root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.requirement_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='REQUIREMENT_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            total_locked := total_locked+count_locked;

            PERFORM 1 FROM context.context_package_items item
            JOIN sources.source_versions version ON (version.organization_id,version.project_id,version.id)=
                (item.organization_id,item.project_id,item.source_version_id)
            JOIN sources.sources root ON (root.organization_id,root.project_id,root.id)=
                (version.organization_id,version.project_id,version.source_id)
            WHERE (item.organization_id,item.project_id,item.context_package_version_id)=(org_ref,project_ref,context_ref)
              AND item.item_kind='SOURCE_VERSION' AND root.status='ACTIVE'
            ORDER BY root.id FOR SHARE OF root;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            RETURN total_locked+count_locked=expected_items;
        END $$;

ALTER FUNCTION governance.lock_current_manager_review_context(org_ref uuid, project_ref uuid, context_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION governance.lock_worker_review_source() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM 1 FROM agents.worker_runs run
            WHERE (run.organization_id,run.project_id,run.id)=(NEW.organization_id,NEW.project_id,NEW.source_worker_run_id)
            FOR NO KEY UPDATE;
            IF TG_RELID='governance.worker_result_verifications'::regclass THEN
                NEW.recorded_at := clock_timestamp();
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION governance.lock_worker_review_source() OWNER TO ai_res_owner;

CREATE FUNCTION governance.standard_worker_rework_evidenced(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, context_ref uuid, verification_ref uuid, observed_at timestamp with time zone) RETURNS boolean
    LANGUAGE sql STABLE
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM governance.worker_result_verifications assessment
                JOIN context.context_package_versions context ON (context.organization_id,context.project_id,context.id)=
                    (org_ref,project_ref,context_ref)
                WHERE (assessment.organization_id,assessment.project_id,assessment.source_worker_run_id,assessment.source_result_id,assessment.id)=
                    (org_ref,project_ref,run_ref,result_ref,verification_ref)
                  AND assessment.recorded_at<=observed_at AND assessment.verification_mode='STANDARD' AND assessment.risk_tier='LOW'
                  AND assessment.review_id IS NULL AND assessment.qa_outcome IS NULL
                  AND assessment.verification_status='UNVERIFIED' AND NOT assessment.human_approval_required AND NOT assessment.escalation_required
                  AND assessment.evidence_snapshot #> '{intent}' @> jsonb_build_object(
                      'sourceResultId',result_ref,'verificationMode','STANDARD','riskTier','LOW','reviewId',NULL,
                      'independentQaRequired',false,'materialDisagreement',false,'reservedAuthority',false,
                      'managerVerification',jsonb_build_object('passed',false),'adjudication',NULL)
                  AND CASE WHEN jsonb_typeof(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}')='array'
                      AND context.builder_manifest->>'builderVersion'='explicit-refs-v1'
                      AND jsonb_typeof(context.builder_manifest->'items')='array' THEN
                      jsonb_array_length(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}')>0
                      AND NOT EXISTS (
                          SELECT 1 FROM jsonb_array_elements(assessment.evidence_snapshot#>'{intent,managerVerification,evidenceRefs}') ref(value)
                          WHERE jsonb_typeof(ref.value)<>'string' OR NOT EXISTS (
                              SELECT 1 FROM jsonb_array_elements(context.builder_manifest->'items') item(value)
                              WHERE item.value->>'versionId'=lower(ref.value#>>'{}')
                          )
                      ) ELSE false END
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_reviews qa
                      WHERE (qa.organization_id,qa.project_id,qa.source_worker_run_id,qa.source_result_id)=(org_ref,project_ref,run_ref,result_ref)
                        AND qa.requested_at<=observed_at
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.worker_result_verifications newer
                      WHERE (newer.organization_id,newer.project_id,newer.source_worker_run_id,newer.source_result_id)=
                            (org_ref,project_ref,run_ref,result_ref)
                        AND newer.recorded_at<=observed_at
                        AND (newer.recorded_at,newer.id)>(assessment.recorded_at,assessment.id)
                  )
            );
        $$;

ALTER FUNCTION governance.standard_worker_rework_evidenced(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, context_ref uuid, verification_ref uuid, observed_at timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.advance_by_one() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- TG_ARGV[0] = counter column: a numbering counter moves forward by exactly one per statement (no gaps, no rewinding, no jumps)
  IF (to_jsonb(NEW) ->> TG_ARGV[0])::bigint <> (to_jsonb(OLD) ->> TG_ARGV[0])::bigint + 1 THEN
    RAISE EXCEPTION '%.% must advance by exactly 1', TG_TABLE_NAME, TG_ARGV[0] USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.advance_by_one() OWNER TO ai_res_owner;

CREATE FUNCTION platform.append_worker_result_submitted(worker_run_ref uuid, worker_result_ref uuid, event_ref uuid, outbox_ref uuid, correlation_ref uuid) RETURNS void
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        DECLARE
            submitted record;
            occurred timestamptz;
            occurred_json text;
            event_details jsonb;
            event_subject text;
        BEGIN
            IF current_user<>'ai_res_owner' OR current_setting('app.migration_mode',true) IS DISTINCT FROM 'on' THEN
                RAISE EXCEPTION 'WorkerResult event requires the owning Backend command' USING ERRCODE='insufficient_privilege';
            END IF;
            IF NOT ((event_ref<>outbox_ref
                AND (get_byte(uuid_send(event_ref),6) >> 4)=7 AND (get_byte(uuid_send(event_ref),8) & 192)=128
                AND (get_byte(uuid_send(outbox_ref),6) >> 4)=7 AND (get_byte(uuid_send(outbox_ref),8) & 192)=128) IS TRUE) THEN
                RAISE EXCEPTION 'WorkerResult event and Outbox require distinct UUIDv7 references'
                    USING ERRCODE='invalid_parameter_value';
            END IF;

            UPDATE agents.worker_runs w
            SET status='RESULT_SUBMITTED',result_ref=jsonb_build_object('id',worker_result_ref),
                last_event_sequence=w.last_event_sequence+1,row_version=w.row_version+1
            FROM execution.worker_result_submission_receipts receipt
            JOIN agents.worker_results result ON (result.worker_run_id,result.id,result.organization_id,result.project_id)=
                (receipt.worker_run_id,receipt.result_id,receipt.organization_id,receipt.project_id)
            CROSS JOIN operations.operations operation
            WHERE (w.id,w.organization_id,w.project_id,w.started_with_readiness_evaluation_id)=
                (receipt.worker_run_id,receipt.organization_id,receipt.project_id,receipt.evaluation_id)
              AND (operation.id,operation.organization_id,operation.project_id)=
                  (w.operation_id,w.organization_id,w.project_id)
              AND (w.id,result.id,operation.correlation_id)=(worker_run_ref,worker_result_ref,correlation_ref)
              AND operation.status='RUNNING' AND operation.operation_type='PLAN_EXECUTION'
              AND w.status='RUNNING' AND w.result_ref IS NULL AND w.started_at IS NOT NULL
              AND w.latest_readiness_evaluation_id=receipt.evaluation_id
              AND w.output_contract_version=result.contract_version
            RETURNING w.organization_id,w.project_id,w.operation_id,w.last_event_sequence,w.row_version,
                      result.contract_version,result.payload_hash
                INTO submitted;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'WorkerResult cannot be submitted for this Run'
                    USING ERRCODE='integrity_constraint_violation', CONSTRAINT='worker_result_submission_transition';
            END IF;

            occurred := clock_timestamp();
            occurred_json := to_char(occurred AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
            event_subject := 'worker-runs/' || worker_run_ref::text;
            event_details := jsonb_build_object(
                'resultRef',worker_result_ref,'outputContractVersion',submitted.contract_version,
                'contentChecksum',encode(submitted.payload_hash,'hex')
            );
            -- The domain fact has no transition envelope; the projection CAS above owns the status change.
            INSERT INTO agents.worker_run_events (
                event_id,worker_run_id,aggregate_sequence,aggregate_version,event_type,schema_version,
                source,subject,occurred_at,correlation_id,actor_type,actor_id,data
            ) VALUES (
                event_ref,worker_run_ref,submitted.last_event_sequence,submitted.row_version,'worker_run.result_submitted',1,
                'urn:aires:worker-runs',event_subject,occurred,correlation_ref,'WORKER',worker_run_ref,event_details
            );
            INSERT INTO audit.outbox_events (
                id,organization_id,project_id,event_id,destination,aggregate_type,aggregate_id,aggregate_sequence,event_type,schema_version,envelope
            ) VALUES (
                outbox_ref,submitted.organization_id,submitted.project_id,event_ref,'aires.project.events','WORKER_RUN',worker_run_ref,
                submitted.last_event_sequence,'worker_run.result_submitted',1,
                jsonb_build_object(
                    'specversion','1.0','id',event_ref,'source','urn:aires:worker-runs','type','com.aires.worker_run.result_submitted.v1',
                    'subject',event_subject,'time',occurred_json,'datacontenttype','application/json',
                    'dataschema','urn:aires:schemas:com.aires.worker_run.result_submitted.v1','data',jsonb_build_object(
                        'eventId',event_ref,'schemaVersion',1,'aggregateType','WORKER_RUN','aggregateId',worker_run_ref,
                        'aggregateSequence',submitted.last_event_sequence,'aggregateVersion',submitted.row_version,
                        'organizationId',submitted.organization_id,'projectId',submitted.project_id,'operationId',submitted.operation_id,
                        'occurredAt',occurred_json,'actor',jsonb_build_object('type','WORKER','id',worker_run_ref),
                        'correlationId',correlation_ref,'details',event_details
                    )
                )
            );

            -- PostgreSQL 16 checks these invoker constraints with the active role.
            SET CONSTRAINTS agents.trg_worker_runs_sequence, agents.trg_worker_run_events_sequence,
                audit.trg_outbox_events_matches_event IMMEDIATE;
        END $$;

ALTER FUNCTION platform.append_worker_result_submitted(worker_run_ref uuid, worker_result_ref uuid, event_ref uuid, outbox_ref uuid, correlation_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.apply_owner_identity_decision(o uuid, u uuid, sid uuid, p uuid, d uuid, reviewed jsonb, cmd_text text, expected_text text, observed_text text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $_$
DECLARE state jsonb; cmd jsonb; exp jsonb; obs jsonb; r jsonb; cmd_hash text; eh text; oh text; gen integer; act text;
BEGIN
  IF octet_length(cmd_text)>16384 OR octet_length(expected_text)>65536 OR octet_length(observed_text)>65536 THEN
    RAISE EXCEPTION 'decision too large' USING ERRCODE='check_violation';
  END IF;
  state:=platform.owner_identity_snapshot(o,u,sid,p,d);
  IF reviewed IS DISTINCT FROM state THEN RAISE EXCEPTION 'stale decision state' USING ERRCODE='check_violation'; END IF;
  cmd:=cmd_text::jsonb; exp:=expected_text::jsonb; obs:=observed_text::jsonb; r:=cmd->'review'; act:=cmd->>'action';
  cmd_hash:=encode(sha256(convert_to(cmd_text,'UTF8')),'hex');
  eh:=encode(sha256(convert_to(expected_text,'UTF8')),'hex'); oh:=encode(sha256(convert_to(observed_text,'UTF8')),'hex');
  IF (cmd->>'decisionId'=d::text AND (cmd->>'correlationId')::uuid IS NOT NULL AND act IN ('ACCEPT_IDENTITY','BLOCK')
    AND cmd->>'expectationSha256'=eh AND cmd->>'observationSha256'=oh
    AND r->>'expectation_sha256'=eh AND r->>'observation_sha256'=oh
    AND r->>'binding_sha256' ~ '^[0-9a-f]{64}$' AND r->>'profile_sha256' ~ '^[0-9a-f]{64}$'
    AND r->>'policy_version' ~ '^[A-Za-z0-9_.:-]{1,128}$'
    AND exp->>'schemaVersion'='0.2' AND obs->>'schemaVersion'='0.2' AND exp->>'kind'='EXPECTATION' AND obs->>'kind'='OBSERVATION'
    AND exp->>'evidenceSha256'=oh AND exp->'identity'=obs->'identity' AND exp->'managedVersions'=obs->'managedVersions'
    AND exp->'managedVersions'->>'profileId'=p::text
    AND (exp->'managedVersions'->>'profileVersion')::integer=((state->>'profile')::jsonb->>'profile_version')::integer) IS NOT TRUE THEN
    RAISE EXCEPTION 'invalid decision' USING ERRCODE='check_violation';
  END IF;
  IF state->'receipt'<>'null'::jsonb THEN
    IF state->'receipt'->>'command_sha256'<>cmd_hash THEN RAISE EXCEPTION 'decision reused' USING ERRCODE='check_violation'; END IF;
    RETURN state->'receipt';
  END IF;
  gen:=(state->>'generation')::integer;
  IF (exp->>'admissionGeneration')::integer IS DISTINCT FROM gen+1 THEN RAISE EXCEPTION 'stale generation' USING ERRCODE='check_violation'; END IF;
  IF act='ACCEPT_IDENTITY' THEN
    IF state->'pending'<>'[]'::jsonb THEN RAISE EXCEPTION 'unresolved calls' USING ERRCODE='check_violation'; END IF;
    gen:=gen+1;
    INSERT INTO platform.model_admission_versions(profile_id,generation,profile_version,expectation,expectation_sha256)
      VALUES(p,gen,(exp->'managedVersions'->>'profileVersion')::integer,exp,decode(eh,'hex'));
    INSERT INTO platform.model_admission_controls(profile_id,current_generation) VALUES(p,gen)
      ON CONFLICT(profile_id) DO UPDATE SET current_generation=EXCLUDED.current_generation,blocked=false;
  ELSE
    IF gen=0 THEN RAISE EXCEPTION 'no admission to block' USING ERRCODE='check_violation'; END IF;
    UPDATE platform.model_admission_controls SET blocked=true WHERE profile_id=p;
  END IF;
  INSERT INTO platform.model_admission_decisions(decision_id,profile_id,organization_id,user_id,session_id,action,generation,
    command_sha256,review_sha256,profile_sha256,expectation_sha256,observation_sha256,policy_version,reason_code,correlation_id)
    VALUES(d,p,o,u,sid,act,gen,cmd_hash,r->>'binding_sha256',r->>'profile_sha256',eh,oh,r->>'policy_version',
      CASE WHEN act='ACCEPT_IDENTITY' THEN 'HUMAN_IDENTITY_ACCEPTED' ELSE 'HUMAN_BLOCKED' END,(cmd->>'correlationId')::uuid);
  RETURN jsonb_build_object('generation',gen,'action',act,'command_sha256',cmd_hash);
END $_$;

ALTER FUNCTION platform.apply_owner_identity_decision(o uuid, u uuid, sid uuid, p uuid, d uuid, reviewed jsonb, cmd_text text, expected_text text, observed_text text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.assert_event_sequence_contiguous() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
DECLARE pid uuid; last_seq bigint; mx bigint; seq bigint; has_prev boolean;
BEGIN  -- deferred to COMMIT, O(log n) per call. Args: [0] field of NEW holding the aggregate id, [1] aggregate table, [2] event table, [3] event FK column.
  pid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
  EXECUTE format('SELECT last_event_sequence FROM %s WHERE id = $1', TG_ARGV[1]::regclass) INTO last_seq USING pid;
  IF last_seq IS NULL THEN RETURN NULL; END IF;  -- aggregate invisible/absent: the FK and RLS already decide
  EXECUTE format('SELECT coalesce(max(aggregate_sequence), 0) FROM %s WHERE %I = $1', TG_ARGV[2]::regclass, TG_ARGV[3]) INTO mx USING pid;
  IF mx <> last_seq THEN
    RAISE EXCEPTION 'event sequence of % is not contiguous: last_event_sequence=%, max event sequence=%', pid, last_seq, mx USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF TG_RELID <> TG_ARGV[2]::regclass THEN RETURN NULL; END IF;  -- aggregate-row call: the maximum matches the counter
  seq := (to_jsonb(NEW) ->> 'aggregate_sequence')::bigint;  -- event-row call: every event except the first needs its predecessor (induction => no gaps; events are append-only)
  IF seq > 1 THEN
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE %I = $1 AND aggregate_sequence = $2)', TG_ARGV[2]::regclass, TG_ARGV[3]) INTO has_prev USING pid, seq - 1;  -- EXECUTE does not set FOUND
    IF NOT has_prev THEN
      RAISE EXCEPTION 'event sequence of % has a gap before %', pid, seq USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NULL;
END $_$;

ALTER FUNCTION platform.assert_event_sequence_contiguous() OWNER TO ai_res_owner;

CREATE FUNCTION platform.assert_version_number_contiguous() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
DECLARE pid uuid; last_no int; mx int; no int; has_prev boolean;
BEGIN  -- deferred to COMMIT. Args: [0] column of NEW holding the aggregate id, [1] aggregate table, [2] version table, [3] version-table FK column to the aggregate.
  pid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
  EXECUTE format('SELECT last_version_number FROM %s WHERE id = $1', TG_ARGV[1]::regclass) INTO last_no USING pid;
  IF last_no IS NULL THEN RETURN NULL; END IF;
  EXECUTE format('SELECT coalesce(max(version_number), 0) FROM %s WHERE %I = $1', TG_ARGV[2]::regclass, TG_ARGV[3]) INTO mx USING pid;
  IF mx <> last_no THEN
    RAISE EXCEPTION 'version numbers of % are not contiguous: last_version_number=%, max version number=%', pid, last_no, mx USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF TG_RELID <> TG_ARGV[2]::regclass THEN RETURN NULL; END IF;
  no := (to_jsonb(NEW) ->> 'version_number')::int;
  IF no > 1 THEN
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE %I = $1 AND version_number = $2)', TG_ARGV[2]::regclass, TG_ARGV[3]) INTO has_prev USING pid, no - 1;
    IF NOT has_prev THEN RAISE EXCEPTION 'version numbers of % have a gap before %', pid, no USING ERRCODE = 'integrity_constraint_violation'; END IF;
  END IF;
  RETURN NULL;
END $_$;

ALTER FUNCTION platform.assert_version_number_contiguous() OWNER TO ai_res_owner;

CREATE FUNCTION platform.bound_workflow_task_command_binding(oid uuid, rid uuid, ns text, q text, digest bytea) RETURNS TABLE(assignment_id uuid, workflow_type text, workflow_contract_version integer, input_digest bytea, operation_status text)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT c.assignment_id,c.workflow_type,c.workflow_contract_version,a.input_digest,o.status::text
            FROM platform.bound_workflow_task_context(oid,rid,ns,q,digest) c
            JOIN platform.operation_execution_assignments a ON a.id=c.assignment_id
            JOIN operations.operations o ON o.id=a.operation_id AND o.organization_id=a.organization_id AND o.project_id=a.project_id
        $$;

ALTER FUNCTION platform.bound_workflow_task_command_binding(oid uuid, rid uuid, ns text, q text, digest bytea) OWNER TO ai_res_owner;

CREATE FUNCTION platform.bound_workflow_task_context(oid uuid, rid uuid, ns text, q text, digest bytea) RETURNS TABLE(assignment_id uuid, workflow_type text, workflow_contract_version integer)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT a.id,a.workflow_type,a.workflow_contract_version
            FROM platform.operation_execution_assignments a
            JOIN platform.task_issuance_receipts r ON r.operation_id=a.operation_id AND r.workflow_run_id=a.workflow_run_id
            WHERE a.operation_id=oid AND a.workflow_run_id=rid AND a.namespace=ns AND a.task_queue=q AND a.revoked_at IS NULL
              AND r.token_digest=digest AND r.principal='MANAGER_RUNTIME' AND r.namespace=ns AND r.queue=q AND r.task_kind='WORKFLOW'
              AND a.task_queue='ai-res-manager' AND a.workflow_type IN ('ManagerIntakeWorkflow','PlanExecutionWorkflow')
            FOR SHARE OF a
        $$;

ALTER FUNCTION platform.bound_workflow_task_context(oid uuid, rid uuid, ns text, q text, digest bytea) OWNER TO ai_res_owner;

CREATE FUNCTION platform.capture_manager_epic_context(oid uuid, aid uuid, rid uuid) RETURNS TABLE(context_id uuid, epic_state jsonb)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            intake record;
        BEGIN
            SELECT * INTO binding FROM platform.lock_manager_epic_context_assignment(oid,'manager.read_input');
            IF NOT FOUND OR binding.assignment_id IS DISTINCT FROM aid OR binding.workflow_run_id IS DISTINCT FROM rid
            THEN RETURN; END IF;

            SELECT i.id AS interaction_id,i.epic_id,o.row_version INTO intake
            FROM operations.operations o
            JOIN work.manager_interactions i ON (i.organization_id,i.project_id,i.operation_id)=(o.organization_id,o.project_id,o.id)
            WHERE (o.organization_id,o.project_id,o.id)=(binding.organization_id,binding.project_id,oid)
              AND o.operation_type='MANAGER_MESSAGE' AND o.status='RUNNING'
            FOR NO KEY UPDATE OF o;
            IF NOT FOUND THEN RETURN; END IF;

            IF NOT EXISTS (SELECT 1 FROM platform.manager_epic_context_versions c WHERE c.operation_id=oid) THEN
                INSERT INTO platform.manager_epic_context_versions
                    (id,organization_id,project_id,interaction_id,operation_id,assignment_id,workflow_run_id,epic_state)
                SELECT gen_random_uuid(),e.organization_id,e.project_id,intake.interaction_id,oid,aid,rid,
                       jsonb_build_object('epicVersion',e.row_version,'epicStatus',e.status,
                           'operationVersion',intake.row_version,'operationStatus','RUNNING',
                           'questionSequence',COALESCE(q.sequence,0),'hasOpenQuestion',COALESCE(q.is_open,false),
                           'planVersion',p.version_number,'planDecision',p.decision,'taskCounts',COALESCE(t.counts,'{}'::jsonb))
                FROM work.epics e
                LEFT JOIN LATERAL (
                    SELECT j.sequence,j.event_kind='PROPOSED' AS is_open FROM work.manager_question_journal j
                    WHERE (j.organization_id,j.project_id,j.epic_id)=(e.organization_id,e.project_id,e.id)
                    ORDER BY j.sequence DESC LIMIT 1
                ) q ON true
                LEFT JOIN LATERAL (
                    SELECT v.version_number,d.decision FROM work.plans pl
                    JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.plan_id,v.version_number)
                        =(pl.organization_id,pl.project_id,pl.id,pl.last_version)
                    LEFT JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.plan_version_id)
                        =(v.organization_id,v.project_id,v.id)
                    WHERE (pl.organization_id,pl.project_id,pl.epic_id)=(e.organization_id,e.project_id,e.id)
                ) p ON true
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(status,task_count) AS counts FROM (
                        SELECT task.status,count(*) AS task_count FROM work.tasks task
                        WHERE (task.organization_id,task.project_id,task.epic_id)=(e.organization_id,e.project_id,e.id)
                        GROUP BY task.status
                    ) totals
                ) t ON true
                WHERE (e.organization_id,e.project_id,e.id)=(binding.organization_id,binding.project_id,intake.epic_id)
                ON CONFLICT (operation_id) DO NOTHING;
            END IF;
            RETURN QUERY SELECT c.id,c.epic_state FROM platform.manager_epic_context_versions c
            WHERE (c.organization_id,c.project_id,c.interaction_id,c.operation_id,c.assignment_id,c.workflow_run_id)
                =(binding.organization_id,binding.project_id,intake.interaction_id,oid,aid,rid);
            IF FOUND THEN
                INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,action,object_type,
                                               object_id,result,correlation_id,details)
                VALUES (gen_random_uuid(),binding.organization_id,binding.project_id,clock_timestamp(),'SERVICE',
                        'MANAGER_INPUT_READ','OPERATION',oid,'SUCCEEDED',binding.correlation_id,'{}'::jsonb);
            END IF;
        END $$;

ALTER FUNCTION platform.capture_manager_epic_context(oid uuid, aid uuid, rid uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.check_plan_coordination_delivery_target() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests request
                JOIN agents.worker_runs worker ON (worker.organization_id,worker.project_id,worker.id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id)
                JOIN platform.operation_execution_assignments assignment
                  ON (assignment.organization_id,assignment.project_id,assignment.operation_id)=
                     (worker.organization_id,worker.project_id,worker.operation_id)
                WHERE (request.organization_id,request.project_id,request.requested_event_id,assignment.id,assignment.workflow_run_id)=
                      (NEW.organization_id,NEW.project_id,NEW.event_id,NEW.assignment_id,NEW.workflow_run_id)
                  AND (assignment.workflow_type,assignment.workflow_contract_version)=('PlanExecutionWorkflow',2)
            ) THEN
                RAISE EXCEPTION 'Coordination acknowledgement requires the exact source event and target Run'
                    USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION platform.check_plan_coordination_delivery_target() OWNER TO ai_res_owner;

CREATE FUNCTION platform.check_worker_activity_heartbeat(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_activity_receipts r
                JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=parent.operation_id
                    AND w.organization_id=parent.organization_id AND w.project_id=parent.project_id
                JOIN operations.operations o ON o.id=w.operation_id AND o.organization_id=w.organization_id AND o.project_id=w.project_id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                WHERE r.token_digest=digest AND r.workflow_run_id=workflow_run_ref
                  AND r.namespace=namespace_ref AND r.activity_id=activity_ref AND r.scheduled_event_id=event_ref
                  AND r.attempt=attempt_ref AND o.id=operation_ref AND parent.revoked_at IS NULL
                  AND o.status IN ('RUNNING','CANCEL_REQUESTED')
                  AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                                  WHERE newer.assignment_id=r.assignment_id AND newer.attempt>r.attempt)
                  AND (
                    (w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED','CANCEL_REQUESTED')
                        AND w.started_with_readiness_evaluation_id=a.evaluation_id)
                    OR platform.matches_worker_dispatch(
                        a.id,o.id,r.workflow_run_id,w.id,a.evaluation_id,g.id,r.namespace,r.activity_id
                    )
                  )
            )
        $$;

ALTER FUNCTION platform.check_worker_activity_heartbeat(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) OWNER TO ai_res_owner;

CREATE FUNCTION platform.check_worker_activity_reply(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer, outcome text, worker_result_ref uuid) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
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
        $$;

ALTER FUNCTION platform.check_worker_activity_reply(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer, outcome text, worker_result_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.consume_worker_platform_nonce(request_nonce uuid, credential_expires timestamp with time zone) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at)
            SELECT 'WORKER_RUNTIME', request_nonce, credential_expires
            WHERE request_nonce IS NOT NULL AND credential_expires>clock_timestamp()
            ON CONFLICT DO NOTHING;
            RETURN FOUND AND credential_expires>clock_timestamp();
        END;
        $$;

ALTER FUNCTION platform.consume_worker_platform_nonce(request_nonce uuid, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.fence_model_profile_lifecycle() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
  IF OLD.identity_mode='FLASH_OBSERVED' AND
     ROW(NEW.status,NEW.approved_at,NEW.approved_by,NEW.deprecated_at) IS DISTINCT FROM
     ROW(OLD.status,OLD.approved_at,OLD.approved_by,OLD.deprecated_at) THEN
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
      'ai_res.model_profile_lifecycle:' || OLD.id::text, 0));
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.fence_model_profile_lifecycle() OWNER TO ai_res_owner;

CREATE FUNCTION platform.finish_llm_poc_settlement() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  UPDATE platform.llm_poc_attempts SET state='SETTLED' WHERE account_id=NEW.account_id AND id=NEW.attempt_id;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.finish_llm_poc_settlement() OWNER TO ai_res_owner;

CREATE FUNCTION platform.forbid_unset() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE c text; n jsonb := to_jsonb(NEW); o jsonb := to_jsonb(OLD);
BEGIN  -- once set, these columns (revoked_at, used_at, ...) never change again: a revoked session / used recovery code cannot be resurrected
  FOREACH c IN ARRAY TG_ARGV LOOP
    IF o -> c <> 'null'::jsonb AND n -> c IS DISTINCT FROM o -> c THEN
      RAISE EXCEPTION 'column %.% is write-once', TG_TABLE_NAME, c USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.forbid_unset() OWNER TO ai_res_owner;

CREATE FUNCTION platform.freeze_when_status_in() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE i int;
BEGIN  -- TG_ARGV[0] = status column, TG_ARGV[1..] = terminal values: a terminal aggregate is never modified again (no reopening)
  FOR i IN 1 .. TG_NARGS - 1 LOOP
    IF to_jsonb(OLD) ->> TG_ARGV[0] = TG_ARGV[i] THEN
      RAISE EXCEPTION '%.% is terminal (%): modification rejected', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_ARGV[i] USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.freeze_when_status_in() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_admission_reapproval_generation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF OLD.blocked AND NOT NEW.blocked AND NEW.current_generation<=OLD.current_generation THEN
    RAISE EXCEPTION 'clearing an admission block requires a new generation'
      USING ERRCODE='integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_admission_reapproval_generation() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_llm_poc_account() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF (to_jsonb(NEW)-'attempt_sequence'-'blocked') IS DISTINCT FROM (to_jsonb(OLD)-'attempt_sequence'-'blocked')
     OR NEW.attempt_sequence NOT IN (OLD.attempt_sequence,OLD.attempt_sequence+1) OR (OLD.blocked AND NOT NEW.blocked) THEN
    RAISE EXCEPTION 'technical budget cannot be reset, enlarged or unblocked' USING ERRCODE='integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_llm_poc_account() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_llm_poc_attempt() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE account platform.llm_poc_budget_accounts%ROWTYPE; used_cost numeric;
BEGIN
  SELECT * INTO account FROM platform.llm_poc_budget_accounts WHERE id=NEW.account_id FOR UPDATE;
  IF account.id IS NULL THEN
    RAISE EXCEPTION 'technical budget unavailable' USING ERRCODE='integrity_constraint_violation';
  END IF;
  IF TG_OP='INSERT' THEN
    IF account.blocked OR NEW.sequence<>account.attempt_sequence OR NEW.state<>'RESERVED' OR NEW.claimed_at IS NOT NULL THEN
      RAISE EXCEPTION 'invalid technical reservation' USING ERRCODE='integrity_constraint_violation';
    END IF;
    SELECT account.original_spend+coalesce(sum(coalesce(s.charged_cost,a.reserved_cost)),0) INTO used_cost
      FROM platform.llm_poc_attempts a LEFT JOIN platform.llm_poc_settlements s ON s.account_id=a.account_id AND s.attempt_id=a.id
      WHERE a.account_id=NEW.account_id;
    NEW.reserved_cost := (account.input_bound*account.input_per_million+account.output_bound*account.output_per_million)/1000000;
    NEW.plan_sha256 := account.plan_sha256;
    NEW.tariff_sha256 := account.tariff_sha256;
    IF used_cost+NEW.reserved_cost>account.max_cost OR NEW.sequence>account.max_attempts THEN
      RAISE EXCEPTION 'technical budget exhausted' USING ERRCODE='integrity_constraint_violation';
    END IF;
  ELSE
    IF (to_jsonb(NEW)-'state'-'claimed_at') IS DISTINCT FROM (to_jsonb(OLD)-'state'-'claimed_at') THEN
      RAISE EXCEPTION 'technical request binding is immutable' USING ERRCODE='integrity_constraint_violation';
    END IF;
    IF OLD.state='RESERVED' AND NEW.state='CLAIMED' AND NOT account.blocked THEN
      NEW.claimed_at := clock_timestamp();
    ELSIF OLD.state='CLAIMED' AND NEW.state='SETTLED' AND NEW.claimed_at IS NOT DISTINCT FROM OLD.claimed_at
      AND EXISTS (SELECT 1 FROM platform.llm_poc_settlements WHERE account_id=NEW.account_id AND attempt_id=NEW.id) THEN
      NULL;
    ELSE
      RAISE EXCEPTION 'technical dispatch claim cannot be replayed' USING ERRCODE='integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_llm_poc_attempt() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_llm_poc_settlement() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE account platform.llm_poc_budget_accounts%ROWTYPE; attempt platform.llm_poc_attempts%ROWTYPE;
BEGIN
  SELECT * INTO account FROM platform.llm_poc_budget_accounts WHERE id=NEW.account_id FOR UPDATE;
  SELECT * INTO attempt FROM platform.llm_poc_attempts WHERE account_id=NEW.account_id AND id=NEW.attempt_id;
  IF account.id IS NULL OR attempt.id IS NULL OR attempt.state<>'CLAIMED' THEN
    RAISE EXCEPTION 'technical settlement requires an unresolved dispatch claim' USING ERRCODE='integrity_constraint_violation';
  END IF;
  IF NEW.outcome IN ('KNOWN','OVERRUN') THEN
    IF NEW.input_tokens IS NULL OR NEW.output_tokens IS NULL OR NEW.input_tokens<0 OR NEW.output_tokens<0 THEN
      RAISE EXCEPTION 'invalid technical usage' USING ERRCODE='integrity_constraint_violation';
    END IF;
    NEW.charged_cost := (NEW.input_tokens*account.input_per_million+NEW.output_tokens*account.output_per_million)/1000000;
    NEW.outcome := CASE WHEN NEW.input_tokens>account.input_bound OR NEW.output_tokens>attempt.max_output_tokens THEN 'OVERRUN' ELSE 'KNOWN' END;
  ELSE
    NEW.charged_cost := attempt.reserved_cost;
  END IF;
  IF NEW.outcome IN ('OVERRUN','INVALID_USAGE') THEN
    UPDATE platform.llm_poc_budget_accounts SET blocked=true WHERE id=NEW.account_id;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_llm_poc_settlement() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_model_admission_call() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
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
        END $$;

ALTER FUNCTION platform.guard_model_admission_call() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_model_admission_control() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF NEW.profile_id IS DISTINCT FROM OLD.profile_id THEN
    RAISE EXCEPTION 'admission profile binding is immutable' USING ERRCODE='integrity_constraint_violation';
  END IF;
  IF current_user='ai_res_owner' THEN
    IF NEW.current_generation IS DISTINCT FROM OLD.current_generation AND NEW.current_generation<=OLD.current_generation THEN
      RAISE EXCEPTION 'admission generation must advance' USING ERRCODE='integrity_constraint_violation';
    END IF;
  ELSE
    IF NEW.current_generation IS DISTINCT FROM OLD.current_generation OR (OLD.blocked AND NOT NEW.blocked) THEN
      RAISE EXCEPTION 'runtime cannot approve or clear an admission block' USING ERRCODE='integrity_constraint_violation';
    END IF;
  END IF;
  IF NEW.call_sequence NOT IN (OLD.call_sequence,OLD.call_sequence+1) THEN
    RAISE EXCEPTION 'admission sequence must advance once' USING ERRCODE='integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_model_admission_control() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_model_dispatch_audit() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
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
        END $$;

ALTER FUNCTION platform.guard_model_dispatch_audit() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_model_profile() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE rank_old int; rank_new int;
BEGIN  -- a profile version is a snapshot: born CANDIDATE, only its lifecycle moves, forward only; a row that a run may reference is never deleted
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'CANDIDATE' OR NEW.approved_at IS NOT NULL OR NEW.approved_by IS NOT NULL THEN
      RAISE EXCEPTION 'a model profile is created CANDIDATE and unapproved (approval is a separate, human step)' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'model profile % is never deleted (retire it instead)', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF (to_jsonb(NEW) - 'status' - 'approved_at' - 'approved_by' - 'deprecated_at') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'approved_at' - 'approved_by' - 'deprecated_at') THEN
    RAISE EXCEPTION 'model profile % is immutable except for its lifecycle (publish a new profile_version)', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF OLD.approved_at IS NOT NULL AND (NEW.approved_at IS DISTINCT FROM OLD.approved_at OR NEW.approved_by IS DISTINCT FROM OLD.approved_by) THEN
    RAISE EXCEPTION 'the approval of model profile % is not rewritten', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF OLD.deprecated_at IS NOT NULL AND NEW.deprecated_at IS DISTINCT FROM OLD.deprecated_at THEN
    RAISE EXCEPTION 'deprecated_at of model profile % is not rewritten', OLD.id USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  rank_old := array_position(ARRAY['CANDIDATE','APPROVED','DEPRECATED','RETIRED'], OLD.status);
  rank_new := array_position(ARRAY['CANDIDATE','APPROVED','DEPRECATED','RETIRED'], NEW.status);
  IF rank_new < rank_old THEN
    RAISE EXCEPTION 'model profile % status may not go back from % to %', OLD.id, OLD.status, NEW.status USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.guard_model_profile() OWNER TO ai_res_owner;

CREATE FUNCTION platform.guard_status_transition() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE i int; o text := to_jsonb(OLD) ->> TG_ARGV[0]; n text := to_jsonb(NEW) ->> TG_ARGV[0];
BEGIN  -- TG_ARGV[0] = status column, TG_ARGV[1..] = allowed 'FROM>TO' pairs; a status that is not changed is not checked
  IF o IS NOT DISTINCT FROM n THEN RETURN NEW; END IF;
  FOR i IN 1 .. TG_NARGS - 1 LOOP
    IF TG_ARGV[i] = o || '>' || n THEN RETURN NEW; END IF;
  END LOOP;
  RAISE EXCEPTION '%.% status transition % -> % is not allowed', TG_TABLE_SCHEMA, TG_TABLE_NAME, o, n USING ERRCODE = 'integrity_constraint_violation';
END $$;

ALTER FUNCTION platform.guard_status_transition() OWNER TO ai_res_owner;

CREATE FUNCTION platform.keep_columns_immutable() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE c text; n jsonb := to_jsonb(NEW); o jsonb := to_jsonb(OLD);
BEGIN
  FOREACH c IN ARRAY TG_ARGV LOOP
    IF n -> c IS DISTINCT FROM o -> c THEN
      RAISE EXCEPTION 'column %.% is immutable', TG_TABLE_NAME, c USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.keep_columns_immutable() OWNER TO ai_res_owner;

CREATE FUNCTION platform.keep_non_decreasing() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE c text; n jsonb := to_jsonb(NEW); o jsonb := to_jsonb(OLD);
BEGIN  -- TG_ARGV = bigint columns that may only grow once set (NULL -> value is allowed, value -> smaller/NULL is not)
  FOREACH c IN ARRAY TG_ARGV LOOP
    IF o ->> c IS NOT NULL AND (n ->> c IS NULL OR (n ->> c)::bigint < (o ->> c)::bigint) THEN
      RAISE EXCEPTION 'column %.% can only increase', TG_TABLE_NAME, c USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.keep_non_decreasing() OWNER TO ai_res_owner;

CREATE FUNCTION platform.keep_operation_assignment_binding() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF OLD.revoked_at IS NOT NULL
                OR (OLD.workflow_run_id IS NOT NULL AND NEW.workflow_run_id IS DISTINCT FROM OLD.workflow_run_id)
                OR (OLD.start_admitted AND NOT NEW.start_admitted)
            THEN
                RAISE EXCEPTION 'operation assignment is immutable after binding/revocation' USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION platform.keep_operation_assignment_binding() OWNER TO ai_res_owner;

CREATE FUNCTION platform.keep_plan_dispatch_wake_identity() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF OLD.delivered_at IS NOT NULL OR NEW.delivered_at IS NULL
               OR (to_jsonb(NEW)-'delivered_at') IS DISTINCT FROM (to_jsonb(OLD)-'delivered_at') THEN
                RAISE EXCEPTION 'plan dispatch wake identity and delivery acknowledgement are immutable';
            END IF;
            RETURN NEW;
        END
        $$;

ALTER FUNCTION platform.keep_plan_dispatch_wake_identity() OWNER TO ai_res_owner;

CREATE FUNCTION platform.keep_terminal_status() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN  -- TG_ARGV[0] = terminal status of a `status` column (REVOKED): it can be entered but never left
  IF OLD.status = TG_ARGV[0] AND NEW.status IS DISTINCT FROM OLD.status THEN
    RAISE EXCEPTION '%.status % is terminal', TG_TABLE_NAME, TG_ARGV[0] USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.keep_terminal_status() OWNER TO ai_res_owner;

CREATE FUNCTION platform.lock_manager_epic_context_assignment(oid uuid, expected_action text) RETURNS TABLE(assignment_id uuid, workflow_run_id uuid, organization_id uuid, project_id uuid, correlation_id uuid)
    LANGUAGE sql
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT a.id,a.workflow_run_id,a.organization_id,a.project_id,a.correlation_id
            FROM platform.operation_execution_assignments a
            WHERE a.operation_id=oid AND a.revoked_at IS NULL AND a.workflow_type='ManagerIntakeWorkflow'
              AND expected_action=ANY(a.allowed_actions) AND expected_action=current_setting('app.platform_action',true)
              AND a.organization_id=NULLIF(current_setting('app.organization_id',true),'')::uuid
              AND a.project_id=NULLIF(current_setting('app.project_id',true),'')::uuid
              AND oid=NULLIF(current_setting('app.platform_operation_id',true),'')::uuid
              AND a.id=NULLIF(current_setting('app.platform_assignment_id',true),'')::uuid
              AND a.workflow_run_id=NULLIF(current_setting('app.platform_workflow_run_id',true),'')::uuid
            FOR SHARE OF a
        $$;

ALTER FUNCTION platform.lock_manager_epic_context_assignment(oid uuid, expected_action text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.lock_model_profile_for_read(profile_ref uuid) RETURNS void
    LANGUAGE plpgsql STRICT SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        BEGIN
            -- Observed writers lock their row before the trigger takes the
            -- exclusive advisory fence. Never lock an observed row here.
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.model_profile_lifecycle:' || profile_ref::text,0));
            PERFORM 1 FROM platform.model_profiles p
                WHERE p.id=profile_ref AND p.identity_mode='IMMUTABLE' FOR SHARE OF p;
        END $$;

ALTER FUNCTION platform.lock_model_profile_for_read(profile_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.lock_worker_input_first(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(organization_id uuid, project_id uuid, correlation_id uuid, lease_id uuid, lease_expires_at timestamp with time zone)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            scope record;
            definition_ref uuid;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker input locking requires read committed isolation' USING ERRCODE='feature_not_supported';
            END IF;

            SELECT candidate.* INTO scope FROM platform.resolve_worker_input_attempt(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) candidate;
            IF NOT FOUND THEN RETURN; END IF;

            -- Cancellation locks the parent assignment before its Operation.
            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            WHERE a.id=assignment_ref AND (parent.operation_id,parent.organization_id,parent.project_id)=
                (operation_ref,scope.organization_id,scope.project_id)
            FOR SHARE OF parent;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM operations.operations o
            WHERE (o.id,o.organization_id,o.project_id)=(operation_ref,scope.organization_id,scope.project_id)
              AND o.status='RUNNING'
            FOR NO KEY UPDATE OF o;
            IF NOT FOUND THEN RETURN; END IF;

            SELECT w.worker_definition_version_id INTO definition_ref FROM agents.worker_runs w
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id);
            IF NOT FOUND THEN RETURN; END IF;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || definition_ref::text, 0));

            PERFORM 1 FROM agents.worker_runs w
            JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=
                (w.task_id,w.operation_id,w.organization_id,w.project_id)
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id)
            FOR NO KEY UPDATE OF w FOR SHARE OF t;
            IF NOT FOUND THEN RETURN; END IF;

            -- First-start issuance takes the same lock as registration of the next attempt.
            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            WHERE a.id=assignment_ref AND a.worker_run_id=worker_run_ref AND a.evaluation_id=evaluation_ref AND g.id=grant_ref
              AND (g.organization_id,g.project_id)=(scope.organization_id,scope.project_id)
            FOR UPDATE OF a FOR SHARE OF g;
            IF NOT FOUND THEN RETURN; END IF;

            RETURN QUERY SELECT refreshed.* FROM platform.resolve_worker_input_attempt(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) refreshed
            WHERE (refreshed.organization_id,refreshed.project_id,refreshed.correlation_id,refreshed.lease_id,refreshed.lease_expires_at)=
                (scope.organization_id,scope.project_id,scope.correlation_id,scope.lease_id,scope.lease_expires_at);
        END
        $$;

ALTER FUNCTION platform.lock_worker_input_first(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.lock_worker_input_resources(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) RETURNS TABLE(task_id uuid, definition_version_id uuid, context_version_id uuid, grant_scope_hash text, policy_version text)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            package record;
            allowed_resources jsonb;
            expected_items integer;
            count_locked integer;
            total_locked integer;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker input locking requires read committed isolation' USING ERRCODE='feature_not_supported';
            END IF;
            SELECT candidate.* INTO binding FROM platform.resolve_worker_input_policy_facts(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,first_input
            ) candidate;
            IF NOT FOUND THEN RETURN; END IF;

            -- Context facts are sealed. The owning resource lifecycle can change.
            SELECT v.organization_id,v.project_id,v.item_count,g.scope_snapshot->'resources' AS resources INTO package
            FROM agents.worker_runs w
            JOIN context.context_package_versions v ON (v.id,v.organization_id,v.project_id)=
                (w.context_package_version_id,w.organization_id,w.project_id)
            JOIN execution.worker_run_grants g ON (g.id,g.worker_run_id,g.organization_id,g.project_id)=
                (grant_ref,w.id,w.organization_id,w.project_id)
            WHERE w.id=worker_run_ref AND v.id=binding.context_version_id AND v.builder_manifest IS NOT NULL;
            IF NOT FOUND THEN RETURN; END IF;
            allowed_resources := package.resources;
            expected_items := package.item_count;
            IF expected_items<1 OR jsonb_array_length(allowed_resources)<>expected_items+1
                OR NOT (allowed_resources ? ('v1:CONTEXT_PACKAGE_VERSION:' || binding.context_version_id::text))
            THEN RETURN; END IF;

            -- Stable table and row order for concurrent admissions with intersecting contexts.
            PERFORM 1 FROM context.context_package_items i
            JOIN artifacts.artifact_versions v ON (v.id,v.organization_id,v.project_id)=
                (i.artifact_version_id,i.organization_id,i.project_id)
            JOIN artifacts.artifacts a ON (a.id,a.organization_id,a.project_id)=(v.artifact_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=
                (binding.context_version_id,package.organization_id,package.project_id)
              AND i.item_kind='ARTIFACT_VERSION' AND a.status='ACTIVE' AND allowed_resources ? ('v1:ARTIFACT_VERSION:' || v.id::text)
            ORDER BY a.id FOR SHARE OF a;
            GET DIAGNOSTICS total_locked = ROW_COUNT;

            PERFORM 1 FROM context.context_package_items i
            JOIN requirements.requirement_versions v ON (v.id,v.organization_id,v.project_id)=
                (i.requirement_version_id,i.organization_id,i.project_id)
            JOIN requirements.requirements r ON (r.id,r.organization_id,r.project_id)=(v.requirement_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=
                (binding.context_version_id,package.organization_id,package.project_id)
              AND i.item_kind='REQUIREMENT_VERSION' AND r.status='ACTIVE' AND allowed_resources ? ('v1:REQUIREMENT_VERSION:' || v.id::text)
            ORDER BY r.id FOR SHARE OF r;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            total_locked := total_locked + count_locked;

            PERFORM 1 FROM context.context_package_items i
            JOIN sources.source_versions v ON (v.id,v.organization_id,v.project_id)=
                (i.source_version_id,i.organization_id,i.project_id)
            JOIN sources.sources s ON (s.id,s.organization_id,s.project_id)=(v.source_id,v.organization_id,v.project_id)
            WHERE (i.context_package_version_id,i.organization_id,i.project_id)=
                (binding.context_version_id,package.organization_id,package.project_id)
              AND i.item_kind='SOURCE_VERSION' AND s.status='ACTIVE' AND allowed_resources ? ('v1:SOURCE_VERSION:' || v.id::text)
            ORDER BY s.id FOR SHARE OF s;
            GET DIAGNOSTICS count_locked = ROW_COUNT;
            IF total_locked+count_locked<>expected_items THEN RETURN; END IF;

            RETURN QUERY SELECT refreshed.* FROM platform.resolve_worker_input_policy_facts(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,first_input
            ) refreshed;
        END
        $$;

ALTER FUNCTION platform.lock_worker_input_resources(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) OWNER TO ai_res_owner;

CREATE FUNCTION platform.lock_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(organization_id uuid, project_id uuid, correlation_id uuid, result_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            scope record;
            definition_ref uuid;
        BEGIN
            -- A transaction-wide snapshot could miss a Result committed while waiting for the Run lock.
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker input locking requires read committed isolation' USING ERRCODE='feature_not_supported';
            END IF;
            SELECT current_scope.organization_id,current_scope.project_id INTO scope
            FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN; END IF;

            -- Match cancellation's parent-before-Operation lock order.
            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            WHERE a.id=assignment_ref AND (parent.operation_id,parent.organization_id,parent.project_id)=
                (operation_ref,scope.organization_id,scope.project_id)
            FOR SHARE OF parent;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM operations.operations o
            WHERE (o.id,o.organization_id,o.project_id)=(operation_ref,scope.organization_id,scope.project_id)
              AND o.status='RUNNING'
            FOR SHARE OF o;
            IF NOT FOUND THEN RETURN; END IF;

            SELECT w.worker_definition_version_id INTO definition_ref FROM agents.worker_runs w
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id);
            IF NOT FOUND THEN RETURN; END IF;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || definition_ref::text, 0));

            -- Result and evaluation inserts both take this Run lock before inserting.
            PERFORM 1 FROM agents.worker_runs w
            JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=
                (w.task_id,w.operation_id,w.organization_id,w.project_id)
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,scope.organization_id,scope.project_id)
            FOR NO KEY UPDATE OF w FOR SHARE OF t;
            IF NOT FOUND THEN RETURN; END IF;

            PERFORM 1 FROM platform.worker_dispatch_assignments a
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            WHERE a.id=assignment_ref AND a.worker_run_id=worker_run_ref AND a.evaluation_id=evaluation_ref AND g.id=grant_ref
              AND (g.organization_id,g.project_id)=(scope.organization_id,scope.project_id)
            FOR SHARE OF a,g;
            IF NOT FOUND THEN RETURN; END IF;

            -- A fresh statement sees newer attempts, revocation and any Result committed before the locks.
            RETURN QUERY SELECT refreshed.* FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) refreshed;
        END
        $$;

ALTER FUNCTION platform.lock_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.manager_epic_context_matches_draft(oid uuid, cid uuid) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            issued record;
        BEGIN
            SELECT * INTO binding FROM platform.lock_manager_epic_context_assignment(oid,'manager.record_draft');
            IF NOT FOUND THEN RETURN false; END IF;

            PERFORM 1 FROM operations.operations o
            WHERE (o.organization_id,o.project_id,o.id)=(binding.organization_id,binding.project_id,oid)
              AND o.operation_type='MANAGER_MESSAGE' AND o.status IN ('RUNNING','SUCCEEDED')
            FOR NO KEY UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;

            SELECT c.id,c.assignment_id,c.workflow_run_id INTO issued
            FROM platform.manager_epic_context_versions c WHERE c.operation_id=oid;
            IF NOT FOUND THEN RETURN cid IS NULL; END IF;
            RETURN (issued.id,issued.assignment_id,issued.workflow_run_id)
                IS NOT DISTINCT FROM (cid,binding.assignment_id,binding.workflow_run_id);
        END $$;

ALTER FUNCTION platform.manager_epic_context_matches_draft(oid uuid, cid uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_bound_execution_status(oid uuid, rid uuid, ns text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments a
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
                WHERE a.operation_id=oid AND a.workflow_run_id=rid AND a.namespace=ns AND a.revoked_at IS NULL
                  AND a.task_queue='ai-res-manager'
                  AND (o.operation_type,a.workflow_type) IN (
                      ('MANAGER_MESSAGE','ManagerIntakeWorkflow'),('PLAN_EXECUTION','PlanExecutionWorkflow')
                  )
                  AND o.status IN ('ACCEPTED','QUEUED','RUNNING','WAITING_FOR_HUMAN','WAITING_FOR_DEPENDENCY','RETRYING','CANCEL_REQUESTED')
            )
        $$;

ALTER FUNCTION platform.matches_bound_execution_status(oid uuid, rid uuid, ns text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_bound_manager_task(oid uuid, rid uuid, ns text, queue text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments a
                WHERE a.operation_id=oid AND a.workflow_run_id=rid AND a.namespace=ns AND a.task_queue=queue
                  AND a.task_queue='ai-res-manager' AND a.workflow_type IN ('ManagerIntakeWorkflow','PlanExecutionWorkflow')
                  AND a.revoked_at IS NULL
                FOR SHARE OF a
            )
        $$;

ALTER FUNCTION platform.matches_bound_manager_task(oid uuid, rid uuid, ns text, queue text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_operation_dispatch(aid uuid, wid text, wtype text, ns text, queue text, major integer, digest bytea) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments a
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
                WHERE a.id=aid AND a.workflow_id=wid AND a.workflow_type=wtype AND a.namespace=ns AND a.task_queue=queue
                  AND a.workflow_contract_version=major AND a.input_digest=digest AND a.revoked_at IS NULL
                  AND a.start_admitted AND a.workflow_run_id IS NULL AND o.status='ACCEPTED' AND a.task_queue='ai-res-manager'
                  AND ((o.operation_type='MANAGER_MESSAGE' AND a.workflow_type='ManagerIntakeWorkflow')
                    OR (o.operation_type='PLAN_EXECUTION' AND a.workflow_type='PlanExecutionWorkflow'))
                  AND EXISTS (
                      SELECT 1 FROM audit.outbox_events e WHERE e.aggregate_id=o.id AND e.organization_id=o.organization_id
                        AND e.project_id=o.project_id AND e.aggregate_type='OPERATION'
                        AND e.event_type='operation.accepted' AND e.destination='orchestration.operation-start'
                        AND e.status IN ('PENDING','IN_FLIGHT')
                        AND e.envelope #> '{data,refs}' @> jsonb_build_array(
                            jsonb_build_object('resourceType','OPERATION_EXECUTION_ASSIGNMENT','resourceId',a.id::text))
                  )
            )
        $$;

ALTER FUNCTION platform.matches_operation_dispatch(aid uuid, wid text, wtype text, ns text, queue text, major integer, digest bytea) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_plan_coordination_notice(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                JOIN audit.outbox_events event ON (event.organization_id,event.project_id,event.event_id,event.aggregate_id)=
                    (r.organization_id,r.project_id,r.requested_event_id,r.requested_event_id)
                JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id,w.task_id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.task_id)
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
                JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id)=
                    (o.organization_id,o.project_id,o.id)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
                WHERE (r.requested_event_id,o.id,p.workflow_run_id,p.namespace)=(event_ref,operation_ref,workflow_run_ref,namespace_ref)
                  AND (event.destination,event.aggregate_type,event.event_type,event.schema_version,event.aggregate_sequence)=
                      ('aires.project.events','WORKER_COORDINATION_REQUEST','worker.coordination.requested',1,1)
                  AND r.status='REQUESTED' AND w.status='RUNNING' AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
                  AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND p.workflow_id='operation-'||operation_ref::text
                  AND (p.workflow_type,p.workflow_contract_version,p.task_queue)=('PlanExecutionWorkflow',2,'ai-res-manager')
                  AND p.start_admitted AND p.revoked_at IS NULL
                  AND ARRAY['manager.read_coordination_request','manager.record_coordination_decision']::text[] <@ p.allowed_actions
                  AND NOT EXISTS (
                      SELECT 1 FROM agents.worker_coordination_manager_decisions d
                      WHERE (d.organization_id,d.project_id,d.source_worker_run_id,d.request_id)=
                            (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
                  )
            );
        $$;

ALTER FUNCTION platform.matches_plan_coordination_notice(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_plan_dispatch_wake(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.plan_dispatch_wakes wake
                WHERE wake.id=event_ref
                  AND invalidated_ref IS NOT DISTINCT FROM (CASE WHEN wake.invalidate THEN wake.dispatch_id ELSE NULL END)
                  AND platform.plan_dispatch_wake_eligible(wake.dispatch_id,operation_ref,workflow_run_ref,namespace_ref,wake.invalidate)
            )
        $$;

ALTER FUNCTION platform.matches_plan_dispatch_wake(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_reconciliation_describe(oid uuid, rid uuid, ns text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.operation_execution_assignments a
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
                WHERE a.operation_id=oid AND a.workflow_run_id=rid AND a.namespace=ns AND a.revoked_at IS NULL
                  AND a.task_queue='ai-res-manager' AND a.workflow_type='ManagerIntakeWorkflow' AND a.workflow_contract_version=1
                  AND o.operation_type='MANAGER_MESSAGE' AND o.status IN ('ACCEPTED','QUEUED')
            )
        $$;

ALTER FUNCTION platform.matches_reconciliation_describe(oid uuid, rid uuid, ns text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_worker_checkpoint_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, action_ref text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1
                FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) binding
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,grant_ref)
                WHERE action_ref IN (
                    'worker_run.checkpoint_read','worker_run.checkpoint_list',
                    'worker_run.checkpoint_write','worker_run.checkpoint_pending_writes'
                ) AND g.scope_snapshot->'actions' ? action_ref
            )
        $$;

ALTER FUNCTION platform.matches_worker_checkpoint_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, action_ref text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_worker_dispatch(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN operations.operations o ON o.id=parent.operation_id AND o.organization_id=parent.organization_id
                    AND o.project_id=parent.project_id
                JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=o.id AND w.organization_id=o.organization_id
                    AND w.project_id=o.project_id
                JOIN work.tasks task ON task.id=w.task_id AND task.operation_id=o.id
                JOIN agents.worker_definition_versions def ON def.id=w.worker_definition_version_id
                JOIN execution.readiness_evaluations e ON e.id=a.evaluation_id AND e.worker_run_id=w.id
                JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=w.id AND l.evaluation_id=e.id
                JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                    AND g.organization_id=w.organization_id AND g.project_id=w.project_id
                WHERE a.id=assignment_ref AND o.id=operation_ref AND w.id=worker_run_ref AND e.id=evaluation_ref AND g.id=grant_ref
                  AND parent.workflow_id='operation-'||o.id::text AND parent.workflow_run_id=workflow_run_ref
                  AND parent.namespace=namespace_ref AND parent.workflow_type='PlanExecutionWorkflow'
                  AND parent.task_queue='ai-res-manager' AND parent.workflow_contract_version=2
                  AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND activity_ref='worker-run-'||w.id::text AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
                  AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
                  AND w.latest_readiness_evaluation_id=e.id AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
                  AND task.row_version=e.task_version AND task.status IN ('READY','SCHEDULED','IN_PROGRESS')
                  AND def.status='ACTIVE' AND w.input_contract_version=def.input_contract_version
                  AND w.output_contract_version=def.output_contract_version AND w.output_contract_version=e.output_contract_version
                  AND e.context_package_version_id=w.context_package_version_id AND e.worker_definition_version_id=def.id
                  AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
                  AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
                  AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND l.snapshot_hash=e.snapshot_hash AND l.expires_at>clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                  WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
            )
        $$;

ALTER FUNCTION platform.matches_worker_dispatch(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_worker_notice_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) binding
                JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id,w.id)=
                    (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (w.organization_id,w.project_id,w.id,grant_ref)
                WHERE w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED') AND g.scope_snapshot->'actions' ? 'worker_run.store_notice'
            )
        $$;

ALTER FUNCTION platform.matches_worker_notice_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.matches_worker_result_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT EXISTS (
                SELECT 1
                FROM platform.resolve_worker_input_resume(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) binding
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,grant_ref)
                WHERE g.scope_snapshot->'actions' ? 'worker_run.store_result'
            )
        $$;

ALTER FUNCTION platform.matches_worker_result_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.owner_identity_snapshot(o uuid, u uuid, sid uuid, p uuid, d uuid) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
DECLARE member jsonb; usr jsonb; factors jsonb; mfa text; profile text;
  control text; current_record text; pending jsonb; gen integer; receipt jsonb;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('session_replication_role')<>'origin' THEN
    RAISE EXCEPTION 'operator isolation unavailable' USING ERRCODE='check_violation';
  END IF;
  PERFORM 1 FROM platform.model_admission_operators b WHERE b.database_login=session_user AND b.profile_id=p
    AND b.organization_id=o AND b.user_id=u FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'operator unavailable' USING ERRCODE='insufficient_privilege'; END IF;
  SELECT jsonb_build_object('role_code',m.role_code,'status',m.status,'row_version',m.row_version) INTO member
    FROM organization.memberships m WHERE m.organization_id=o AND m.user_id=u AND m.status='ACTIVE' FOR SHARE;
  SELECT jsonb_build_object('status',v.status,'row_version',v.row_version) INTO usr
    FROM iam.users v WHERE v.organization_id=o AND v.id=u AND v.status='ACTIVE' FOR SHARE;
  IF member IS NULL OR usr IS NULL THEN RAISE EXCEPTION 'owner unavailable' USING ERRCODE='insufficient_privilege'; END IF;
  SELECT coalesce(jsonb_agg(f.id::text ORDER BY f.id),'[]'::jsonb) INTO factors FROM
    (SELECT v.id FROM iam.mfa_factors v WHERE v.organization_id=o AND v.user_id=u AND v.status='ACTIVE' ORDER BY v.id FOR SHARE) f;
  IF factors='[]'::jsonb THEN RAISE EXCEPTION 'MFA unavailable' USING ERRCODE='insufficient_privilege'; END IF;
  SELECT v.mfa_verified_at::text INTO mfa FROM iam.sessions v WHERE v.id=sid AND v.organization_id=o AND v.user_id=u
    AND v.revoked_at IS NULL AND v.idle_expires_at>clock_timestamp() AND v.absolute_expires_at>clock_timestamp() FOR SHARE;
  IF mfa IS NULL THEN RAISE EXCEPTION 'session unavailable' USING ERRCODE='insufficient_privilege'; END IF;
  IF NOT EXISTS(SELECT 1 FROM pg_catalog.pg_trigger t WHERE t.tgrelid='platform.model_profiles'::regclass
    AND t.tgname='trg_model_profiles_lifecycle_fence' AND NOT t.tgisinternal AND t.tgenabled IN ('O','A')
    AND t.tgtype=19 AND t.tgnargs=0 AND t.tgattr=''::pg_catalog.int2vector AND t.tgqual IS NULL
    AND t.tgfoid=pg_catalog.to_regprocedure('platform.fence_model_profile_lifecycle()')) THEN
    RAISE EXCEPTION 'lifecycle fence unavailable' USING ERRCODE='check_violation';
  END IF;
  PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('ai_res.model_profile_lifecycle:' || p::text,0));
  SELECT to_jsonb(v)::text INTO profile FROM platform.model_profiles v WHERE v.id=p AND v.identity_mode='FLASH_OBSERVED'
    AND v.provider='deepseek' AND v.provider_model_id='deepseek-flash' AND v.pinned_model_version IS NULL
    AND v.status IN ('CANDIDATE','APPROVED') AND (v.deprecated_at IS NULL OR v.deprecated_at>clock_timestamp());
  IF profile IS NULL THEN RAISE EXCEPTION 'profile unavailable' USING ERRCODE='check_violation'; END IF;
  SELECT to_jsonb(c)::text,c.current_generation INTO control,gen FROM platform.model_admission_controls c WHERE c.profile_id=p FOR UPDATE;
  gen:=coalesce(gen,0);
  SELECT to_jsonb(v)::text INTO current_record FROM platform.model_admission_versions v WHERE v.profile_id=p AND v.generation=gen;
  IF control IS NOT NULL AND current_record IS NULL THEN RAISE EXCEPTION 'admission unavailable' USING ERRCODE='check_violation'; END IF;
  SELECT coalesce(jsonb_agg(x.snapshot ORDER BY x.call_sequence),'[]'::jsonb) INTO pending FROM
    (SELECT to_jsonb(v)::text AS snapshot,v.call_sequence FROM platform.model_admission_calls v WHERE v.profile_id=p AND v.status='IN_FLIGHT') x;
  SELECT jsonb_build_object('command_sha256',v.command_sha256,'generation',v.generation,'action',v.action) INTO receipt
    FROM platform.model_admission_decisions v WHERE v.decision_id=d AND v.profile_id=p AND v.organization_id=o AND v.user_id=u
    AND v.database_login=session_user AND v.session_id=sid;
  -- Row locks cannot stop time. Recheck AFTER the fence/control waits.
  IF NOT EXISTS(SELECT 1 FROM iam.sessions v WHERE v.id=sid AND v.user_id=u AND v.organization_id=o
    AND v.revoked_at IS NULL AND v.mfa_verified_at IS NOT NULL AND v.idle_expires_at>clock_timestamp() AND v.absolute_expires_at>clock_timestamp())
    OR NOT EXISTS(SELECT 1 FROM platform.model_profiles v WHERE v.id=p AND (v.deprecated_at IS NULL OR v.deprecated_at>clock_timestamp())) THEN
    RAISE EXCEPTION 'owner or profile expired' USING ERRCODE='insufficient_privilege';
  END IF;
  RETURN jsonb_build_object('subject',jsonb_build_object('member',member,'user',usr,'factors',factors,'mfaAt',mfa),
    'profile',profile,'control',control,'current',current_record,'pending',pending,'generation',gen,'receipt',receipt);
END $$;

ALTER FUNCTION platform.owner_identity_snapshot(o uuid, u uuid, sid uuid, p uuid, d uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.pending_plan_dispatch_wakes(after_ref uuid, page_size integer, namespace_ref text) RETURNS TABLE(dispatch_id uuid, invalidate boolean)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT a.id,kind.invalidate FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            CROSS JOIN (VALUES (true),(false)) AS kind(invalidate)
            WHERE p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
              AND p.namespace=namespace_ref AND (after_ref IS NULL OR a.id>after_ref)
              AND NOT EXISTS (SELECT 1 FROM platform.plan_dispatch_wakes wake
                              WHERE wake.dispatch_id=a.id AND wake.invalidate=kind.invalidate AND wake.delivered_at IS NOT NULL)
              AND platform.plan_dispatch_wake_eligible(a.id,p.operation_id,p.workflow_run_id,p.namespace,kind.invalidate)
            ORDER BY a.id,kind.invalidate
            LIMIT greatest(0,coalesce(page_size,0))
        $$;

ALTER FUNCTION platform.pending_plan_dispatch_wakes(after_ref uuid, page_size integer, namespace_ref text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.plan_dispatch_wake_eligible(dispatch_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated boolean) RETURNS boolean
    LANGUAGE sql
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT EXISTS (
                SELECT 1 FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
                JOIN operations.operations o ON (o.id,o.organization_id,o.project_id) =
                    (parent.operation_id,parent.organization_id,parent.project_id)
                JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
                    (a.worker_run_id,o.id,o.organization_id,o.project_id)
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.id)=(w.organization_id,w.project_id,w.task_id)
                JOIN agents.worker_definition_versions definition ON definition.id=w.worker_definition_version_id
                JOIN execution.readiness_evaluations evaluation ON (evaluation.worker_run_id,evaluation.id)=(w.id,a.evaluation_id)
                JOIN execution.readiness_dispatch_leases l ON (l.worker_run_id,l.evaluation_id)=(w.id,a.evaluation_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,a.grant_id)
                WHERE a.id=dispatch_ref AND o.id=operation_ref AND parent.workflow_run_id=workflow_run_ref
                  AND parent.workflow_id='operation-'||o.id::text AND parent.namespace=namespace_ref
                  AND parent.workflow_type='PlanExecutionWorkflow' AND parent.workflow_contract_version=2
                  AND parent.task_queue='ai-res-manager' AND parent.start_admitted AND parent.revoked_at IS NULL
                  AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions) AND o.operation_type='PLAN_EXECUTION'
                  AND o.status='RUNNING' AND w.status IN ('WAITING_FOR_GATE','FAILED','TIMED_OUT','CANCELLED')
                  AND w.started_with_readiness_evaluation_id IS NULL
                  AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts r WHERE r.assignment_id=a.id)
                  AND CASE WHEN invalidated THEN
                      w.status IN ('FAILED','TIMED_OUT','CANCELLED')
                      OR g.revoked_at IS NOT NULL OR g.expires_at<=clock_timestamp() OR l.expires_at<=clock_timestamp()
                      OR task.row_version>evaluation.task_version OR definition.status IN ('DEPRECATED','RETIRED')
                      OR EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                                 WHERE newer.worker_run_id=w.id AND newer.evaluation_number>evaluation.evaluation_number)
                  ELSE platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,w.id,a.evaluation_id,a.grant_id,
                      parent.namespace,'worker-run-'||w.id::text) END
            )
        $$;

ALTER FUNCTION platform.plan_dispatch_wake_eligible(dispatch_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated boolean) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_admitted_worker_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(envelope jsonb, result_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            context_ref uuid;
        BEGIN
            SELECT current_scope.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN; END IF;

            SELECT facts.context_version_id INTO context_ref FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            ) facts;
            IF NOT FOUND OR credential_expires<=clock_timestamp() THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.worker_envelope,binding.result_id
            FROM execution.worker_result_input_scopes admitted
            WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                   admitted.assignment_id,admitted.context_version_id)=
                  (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,assignment_ref,context_ref)
              AND admitted.worker_envelope IS NOT NULL AND admitted.qa_review_id IS NULL
              AND (admitted.worker_envelope->>'runPurpose'<>'PRIMARY' OR execution.matches_primary_worker_lineage(
                    admitted.organization_id,admitted.project_id,admitted.worker_run_id,
                    (admitted.worker_envelope->>'parentWorkerRunId')::uuid));
        END $$;

ALTER FUNCTION platform.read_admitted_worker_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_admitted_worker_qa_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(envelope jsonb, result_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            binding record;
            context_ref uuid;
        BEGIN
            SELECT current_scope.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN; END IF;

            SELECT facts.context_version_id INTO context_ref FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            ) facts;
            IF NOT FOUND THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.qa_envelope,binding.result_id
            FROM execution.worker_result_input_scopes admitted
            WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                   admitted.assignment_id,admitted.context_version_id)=
                (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,assignment_ref,context_ref)
              AND admitted.qa_envelope IS NOT NULL AND credential_expires>clock_timestamp();
        END $$;

ALTER FUNCTION platform.read_admitted_worker_qa_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_assigned_plan_worker_dispatch(plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid) RETURNS TABLE(dispatch_id uuid, worker_run_id uuid, evaluation_id uuid, grant_id uuid)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT selected.id,selected.worker_run_id,selected.evaluation_id,selected.grant_id
            FROM platform.operation_execution_assignments parent
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id) =
                (parent.operation_id,parent.organization_id,parent.project_id)
            LEFT JOIN LATERAL (
                SELECT a.id,a.worker_run_id,a.evaluation_id,a.grant_id
                FROM platform.worker_dispatch_assignments a
                WHERE a.operation_assignment_id=parent.id
                  AND NOT EXISTS (
                      SELECT 1 FROM platform.worker_activity_receipts issued WHERE issued.assignment_id=a.id
                  )
                  AND platform.matches_worker_dispatch(a.id,o.id,parent.workflow_run_id,a.worker_run_id,
                      a.evaluation_id,a.grant_id,parent.namespace,'worker-run-'||a.worker_run_id::text)
                ORDER BY a.worker_run_id,a.id
                LIMIT 1
            ) selected ON true
            WHERE parent.id=plan_assignment_ref AND parent.operation_id=operation_ref AND parent.workflow_id=workflow_ref
              AND parent.workflow_run_id=workflow_run_ref AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL AND 'plan.read_worker_dispatch'=ANY(parent.allowed_actions)
              AND o.operation_type='PLAN_EXECUTION' AND o.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
        $$;

ALTER FUNCTION platform.read_assigned_plan_worker_dispatch(plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_worker_primary_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) RETURNS TABLE(envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text, budget_profile_version text, grant_scope_hash text, valid_until timestamp with time zone)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            admitted record;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN RETURN; END IF;
            SELECT input.* INTO admitted FROM platform.read_admitted_worker_input(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) input;
            IF NOT FOUND OR admitted.envelope->>'runPurpose' IS DISTINCT FROM 'PRIMARY' THEN RETURN; END IF;

            RETURN QUERY SELECT admitted.envelope,admitted.result_id,g.scope_snapshot->>'modelProfileId',
                g.scope_snapshot->>'classification',g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                encode(g.scope_hash,'hex'),least(g.expires_at,w.deadline_at,p.deprecated_at)
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,grant_ref)
            -- The second pass reads the live profile without locking it, as in the QA reader.
            LEFT JOIN platform.model_profiles p ON (p.id,p.profile_version)=(profile_ref,profile_version_ref)
              AND p.id::text=g.scope_snapshot->>'modelProfileId'
            WHERE (w.id,w.operation_id,w.started_with_readiness_evaluation_id)=(worker_run_ref,operation_ref,evaluation_ref)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND credential_expires>clock_timestamp()
              AND (
                (profile_ref IS NULL AND profile_version_ref IS NULL AND output_limit IS NULL AND call_timeout IS NULL)
                OR (
                    p.status='APPROVED' AND p.approved_at<=clock_timestamp()
                    AND p.egress=g.scope_snapshot->>'egressPolicy' AND (g.scope_snapshot->>'classification')=ANY(p.data_classifications)
                    AND 'CHAT'=ANY(p.capabilities) AND output_limit BETWEEN 1 AND p.max_output_tokens
                    AND call_timeout>0 AND call_timeout<'Infinity'::double precision AND call_timeout<=p.timeout_seconds
                    AND call_timeout<=extract(epoch FROM (least(g.expires_at,w.deadline_at,credential_expires,p.deprecated_at)-clock_timestamp()))
                )
              );
        END $$;

ALTER FUNCTION platform.read_worker_primary_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_worker_qa_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text, budget_profile_version text, grant_scope_hash text, valid_until timestamp with time zone)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            input record;
        BEGIN
            -- The existing reader acquires the Run, exact receipt/grant and resource locks before revealing the input.
            SELECT admitted.* INTO input FROM platform.read_admitted_worker_qa_input(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) admitted;
            IF NOT FOUND THEN RETURN; END IF;

            RETURN QUERY SELECT input.envelope,input.result_id,g.scope_snapshot->>'modelProfileId',
                g.scope_snapshot->>'classification',g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                encode(g.scope_hash,'hex'),least(g.expires_at,w.deadline_at)
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,grant_ref)
            WHERE (w.id,w.operation_id,w.started_with_readiness_evaluation_id)=(worker_run_ref,operation_ref,evaluation_ref)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND credential_expires>clock_timestamp();
        END $$;

ALTER FUNCTION platform.read_worker_qa_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.read_worker_qa_model_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) RETURNS TABLE(envelope jsonb, result_id uuid, model_profile_ref text, classification text, egress_policy text, budget_profile_version text, grant_scope_hash text, valid_until timestamp with time zone)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        DECLARE
            admitted record;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN RETURN; END IF;
            SELECT delivery.* INTO admitted FROM platform.read_worker_qa_delivery(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) delivery;
            IF NOT FOUND OR admitted.model_profile_ref IS DISTINCT FROM profile_ref::text THEN RETURN; END IF;

            -- Read current model facts while the input authority locks are held. This MVCC read
            -- takes no profile-row lock, preserving the model-before-Worker lock order for budget calls.
            RETURN QUERY SELECT admitted.envelope,admitted.result_id,admitted.model_profile_ref,
                admitted.classification,admitted.egress_policy,admitted.budget_profile_version,admitted.grant_scope_hash,
                least(admitted.valid_until,p.deprecated_at)
            FROM platform.model_profiles p
            WHERE (p.id,p.profile_version)=(profile_ref,profile_version_ref)
              AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
              AND p.egress=admitted.egress_policy AND admitted.classification=ANY(p.data_classifications)
              AND 'CHAT'=ANY(p.capabilities) AND output_limit BETWEEN 1 AND p.max_output_tokens
              AND call_timeout>0 AND call_timeout<'Infinity'::double precision AND call_timeout<=p.timeout_seconds
              AND call_timeout<=extract(epoch FROM (least(admitted.valid_until,credential_expires,p.deprecated_at)-clock_timestamp()));
        END $$;

ALTER FUNCTION platform.read_worker_qa_model_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) OWNER TO ai_res_owner;

CREATE FUNCTION platform.record_plan_dispatch_wake_delivered(event_ref uuid) RETURNS void
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            UPDATE platform.plan_dispatch_wakes wake SET delivered_at=clock_timestamp()
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            WHERE wake.id=event_ref AND wake.dispatch_id=a.id AND wake.delivered_at IS NULL
              AND p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
        $$;

ALTER FUNCTION platform.record_plan_dispatch_wake_delivered(event_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.register_worker_activity(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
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
        $$;

ALTER FUNCTION platform.register_worker_activity(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) OWNER TO ai_res_owner;

CREATE FUNCTION platform.reject_modification() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  RAISE EXCEPTION '%.% is immutable: % rejected', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP USING ERRCODE = 'integrity_constraint_violation';
END $$;

ALTER FUNCTION platform.reject_modification() OWNER TO ai_res_owner;

CREATE FUNCTION platform.require_initial_state() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE i int; n jsonb := to_jsonb(NEW);
BEGIN  -- BEFORE INSERT. Args: [0] status column, [1] comma-separated allowed initial statuses, [2..] columns that must be NULL at creation (lifecycle facts are earned, never supplied)
  IF (n ->> TG_ARGV[0] = ANY (string_to_array(TG_ARGV[1], ','))) IS NOT TRUE THEN  -- unknown column or NULL status fails closed
    RAISE EXCEPTION '%.% must start in one of (%), not %', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_ARGV[1], n ->> TG_ARGV[0] USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  FOR i IN 2 .. TG_NARGS - 1 LOOP
    IF (n ? TG_ARGV[i]) IS NOT TRUE OR (n -> TG_ARGV[i]) IS DISTINCT FROM 'null'::jsonb THEN  -- a mistyped column name raises instead of skipping the rule
      RAISE EXCEPTION '%.%: column % cannot be supplied at creation', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_ARGV[i] USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

ALTER FUNCTION platform.require_initial_state() OWNER TO ai_res_owner;

CREATE FUNCTION platform.require_model_dispatch_audit() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM platform.model_admission_audit a WHERE (a.profile_id,a.call_id)=(NEW.profile_id,NEW.id)
                  AND a.event_type=CASE WHEN NEW.status='IN_FLIGHT' THEN 'DISPATCH_CLAIMED' ELSE NEW.status END
            ) THEN
                RAISE EXCEPTION 'dispatch transition requires matching audit' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION platform.require_model_dispatch_audit() OWNER TO ai_res_owner;

CREATE FUNCTION platform.resolve_operation_assignment(aid uuid, oid uuid, wid text, rid uuid, action text) RETURNS TABLE(organization_id uuid, project_id uuid, correlation_id uuid)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT a.organization_id, a.project_id, a.correlation_id
            FROM platform.operation_execution_assignments a
            WHERE a.id = aid AND a.operation_id = oid AND a.workflow_id = wid AND a.workflow_run_id = rid
              AND a.revoked_at IS NULL AND action = ANY(a.allowed_actions)
            FOR SHARE OF a
        $$;

ALTER FUNCTION platform.resolve_operation_assignment(aid uuid, oid uuid, wid text, rid uuid, action text) OWNER TO ai_res_owner;

CREATE FUNCTION platform.resolve_worker_input_attempt(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(organization_id uuid, project_id uuid, correlation_id uuid, lease_id uuid, lease_expires_at timestamp with time zone)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT parent.organization_id,parent.project_id,parent.correlation_id,l.id,l.expires_at
            FROM platform.worker_activity_receipts r
            JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=a.worker_run_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=a.worker_run_id AND l.evaluation_id=a.evaluation_id
            JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.organization_id=parent.organization_id
                AND w.project_id=parent.project_id
            WHERE octet_length(digest)=32 AND credential_expires>clock_timestamp()
              AND r.token_digest=digest AND a.id=assignment_ref AND a.worker_run_id=worker_run_ref
              AND a.evaluation_id=evaluation_ref AND a.grant_id=grant_ref AND parent.operation_id=operation_ref
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              AND l.expires_at<=g.expires_at AND (w.deadline_at IS NULL OR l.expires_at<=w.deadline_at)
              AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                              WHERE newer.assignment_id=a.id AND newer.attempt>r.attempt)
              AND platform.matches_worker_dispatch(
                  a.id,operation_ref,r.workflow_run_id,worker_run_ref,evaluation_ref,grant_ref,r.namespace,r.activity_id
              )
        $$;

ALTER FUNCTION platform.resolve_worker_input_attempt(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.resolve_worker_input_policy_facts(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) RETURNS TABLE(task_id uuid, definition_version_id uuid, context_version_id uuid, grant_scope_hash text, policy_version text)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT w.task_id,w.worker_definition_version_id,w.context_package_version_id,encode(g.scope_hash,'hex'),g.policy_version
            FROM agents.worker_runs w
            JOIN execution.worker_run_grants g ON (g.worker_run_id,g.organization_id,g.project_id)=(w.id,w.organization_id,w.project_id)
            WHERE w.id=worker_run_ref AND w.operation_id=operation_ref AND g.id=grant_ref
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
              AND CASE first_input
                  WHEN true THEN EXISTS (SELECT 1 FROM platform.resolve_worker_input_attempt(
                      assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires))
                  WHEN false THEN EXISTS (SELECT 1 FROM platform.resolve_worker_input_resume(
                      assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires))
                  ELSE false
              END
        $$;

ALTER FUNCTION platform.resolve_worker_input_policy_facts(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) OWNER TO ai_res_owner;

CREATE FUNCTION platform.resolve_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(organization_id uuid, project_id uuid, correlation_id uuid, result_id uuid)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT w.organization_id,w.project_id,parent.correlation_id,result.id
            FROM platform.worker_activity_receipts r
            JOIN platform.worker_dispatch_assignments a ON a.id=r.assignment_id
            JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
            JOIN agents.worker_runs w ON w.id=a.worker_run_id AND (w.operation_id,w.organization_id,w.project_id)=
                (parent.operation_id,parent.organization_id,parent.project_id)
            JOIN operations.operations o ON (o.id,o.organization_id,o.project_id)=(w.operation_id,w.organization_id,w.project_id)
            JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=(w.task_id,o.id,w.organization_id,w.project_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN execution.readiness_evaluations e ON e.worker_run_id=w.id AND e.id=a.evaluation_id
            JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=w.id AND l.evaluation_id=e.id
            JOIN execution.worker_run_grants g ON g.id=a.grant_id AND g.worker_run_id=w.id
                AND (g.organization_id,g.project_id)=(w.organization_id,w.project_id)
            LEFT JOIN agents.worker_results result ON (result.worker_run_id,result.organization_id,result.project_id)=
                (w.id,w.organization_id,w.project_id)
            WHERE octet_length(digest)=32 AND credential_expires>clock_timestamp()
              AND r.token_digest=digest AND a.id=assignment_ref AND o.id=operation_ref
              AND w.id=worker_run_ref AND e.id=evaluation_ref AND g.id=grant_ref
              AND parent.workflow_id='operation-'||o.id::text AND parent.workflow_run_id=r.workflow_run_id
              AND parent.namespace=r.namespace AND parent.workflow_type='PlanExecutionWorkflow'
              AND parent.workflow_contract_version=2 AND parent.task_queue='ai-res-manager'
              AND parent.start_admitted AND parent.revoked_at IS NULL
              AND r.activity_id='worker-run-'||w.id::text AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
              AND w.status IN ('STARTING','RUNNING','RESULT_SUBMITTED') AND w.started_at IS NOT NULL
              AND w.started_with_readiness_evaluation_id=e.id AND w.latest_readiness_evaluation_id=e.id
              AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
              AND t.row_version=e.task_version AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND d.status='ACTIVE' AND d.input_contract_version=w.input_contract_version
              AND d.output_contract_version=w.output_contract_version AND e.output_contract_version=w.output_contract_version
              AND e.context_package_version_id=w.context_package_version_id AND e.worker_definition_version_id=d.id
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
              AND e.policy_engine_version=g.policy_version AND e.grant_snapshot_ref->>'id'=g.id::text
              AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
              -- The lease binds the committed admission. Retries cannot use it to start again.
              AND l.snapshot_hash=e.snapshot_hash
              AND (result.id IS NOT NULL OR w.status<>'RESULT_SUBMITTED')
              AND (w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' OR EXISTS (
                  SELECT 1 FROM execution.worker_result_input_scopes admitted
                  WHERE (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                         admitted.context_version_id,admitted.assignment_id)=
                        (w.organization_id,w.project_id,w.id,e.id,w.context_package_version_id,a.id)
                    AND admitted.qa_review_id IS NOT NULL
              ))
              AND (result.id IS NULL OR result.contract_version=w.output_contract_version)
              AND NOT EXISTS (SELECT 1 FROM platform.worker_activity_receipts newer
                              WHERE newer.assignment_id=a.id AND newer.attempt>r.attempt)
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                              WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events invalidated
                              WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale')
        $$;

ALTER FUNCTION platform.resolve_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.resolve_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) RETURNS TABLE(task_id uuid, worker_role text, definition_version_id uuid, output_contract_version text, output_schema_id text, output_schema_version text, output_contract_hash bytea, evidence jsonb)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
            SELECT w.task_id,d.worker_role,dv.id,dv.output_contract_version,dv.output_schema_id,dv.output_schema_version,
                   e.output_contract_hash,admitted.evidence
            FROM platform.resolve_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) binding
            JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
                (worker_run_ref,operation_ref,binding.organization_id,binding.project_id)
            JOIN agents.worker_definition_versions dv ON dv.id=w.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=dv.worker_definition_id
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,evaluation_ref)
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,e.id,w.context_package_version_id,assignment_ref)
            WHERE w.output_contract_version=dv.output_contract_version AND e.output_contract_hash IS NOT NULL
              AND jsonb_typeof(admitted.evidence)='array'
              AND platform.matches_worker_result_action(assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires)
        $$;

ALTER FUNCTION platform.resolve_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.stage_plan_dispatch_wake(dispatch_ref uuid, invalidated boolean) RETURNS TABLE(event_id uuid, operation_id uuid, workflow_run_id uuid, namespace text, delivered boolean)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
        BEGIN
            SELECT p.operation_id,p.workflow_run_id,p.namespace INTO operation_id,workflow_run_id,namespace
            FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            WHERE a.id=dispatch_ref AND p.organization_id=nullif(current_setting('app.organization_id',true),'')::uuid
              AND p.project_id=nullif(current_setting('app.project_id',true),'')::uuid
            FOR UPDATE OF a;
            IF NOT FOUND OR invalidated IS NULL OR NOT platform.plan_dispatch_wake_eligible(
                dispatch_ref,operation_id,workflow_run_id,namespace,invalidated
            ) THEN
                RETURN;
            END IF;

            INSERT INTO platform.plan_dispatch_wakes(dispatch_id,invalidate) VALUES (dispatch_ref,invalidated)
                ON CONFLICT (dispatch_id,invalidate) DO NOTHING;
            SELECT wake.id,wake.delivered_at IS NOT NULL INTO event_id,delivered FROM platform.plan_dispatch_wakes wake
            WHERE wake.dispatch_id=dispatch_ref AND wake.invalidate=invalidated;
            RETURN NEXT;
        END
        $$;

ALTER FUNCTION platform.stage_plan_dispatch_wake(dispatch_ref uuid, invalidated boolean) OWNER TO ai_res_owner;

CREATE FUNCTION platform.store_worker_coordination_notice(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, notice_text text, proposal_text text, audit_ref uuid, max_depth integer, max_outstanding integer, max_request_age interval, trusted_traceparent text, server_received_at timestamp with time zone) RETURNS TABLE(outcome text, notice_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $_$
        DECLARE
            binding record;
            facts record;
            prior record;
            notice jsonb;
            proposal jsonb;
            submitted_notice_id uuid;
            submitted_notice_type text;
            proposal_id uuid;
            proposal_type text;
            proposal_key text;
            notice_digest bytea;
            proposal_digest bytea;
            linked_proposal boolean;
            requested_at timestamptz;
        BEGIN
            IF (max_depth>0 AND max_outstanding>0 AND max_request_age>interval '0'
                AND isfinite(server_received_at) AND server_received_at<=clock_timestamp()
                AND jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{1,32}$' AND key_digests ? active_key
                AND (trusted_traceparent IS NULL OR (
                    trusted_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'
                    AND split_part(trusted_traceparent,'-',2)<>repeat('0',32)
                    AND split_part(trusted_traceparent,'-',3)<>repeat('0',16)
                ))) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digests)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{1,32}$' OR CASE
                    WHEN jsonb_typeof(entry.digests)='object' THEN
                        (entry.digests-ARRAY['keyHash','bodyHash'])<>'{}'::jsonb
                        OR jsonb_typeof(entry.digests->'keyHash') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(entry.digests->'bodyHash') IS DISTINCT FROM 'string'
                        OR entry.digests->>'keyHash' !~ '^[0-9a-f]{64}$'
                        OR entry.digests->>'bodyHash' !~ '^[0-9a-f]{64}$'
                    ELSE true END
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT active.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) active;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            PERFORM 1 FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            );
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT w.status,w.task_id,t.epic_id,w.output_contract_version,admitted.evidence INTO facts
            FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,evaluation_ref,w.context_package_version_id,assignment_ref)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=
                (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
              AND w.started_with_readiness_evaluation_id=evaluation_ref AND jsonb_typeof(admitted.evidence)='array';
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            notice := notice_text::jsonb;
            proposal := proposal_text::jsonb;
            IF jsonb_typeof(notice) IS DISTINCT FROM 'object' OR jsonb_typeof(proposal) IS DISTINCT FROM 'object' THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            submitted_notice_type := notice->>'noticeType';
            proposal_type := CASE submitted_notice_type
                WHEN 'CONSULTATION_REQUEST' THEN 'CONSULTATION'
                WHEN 'DELEGATED_SUBTASK_PROPOSAL' THEN 'DELEGATED_SUBTASK'
                WHEN 'HANDOFF_PROPOSAL' THEN 'HANDOFF'
            END;
            IF ((notice-ARRAY['contractVersion','workerRunId','noticeId','noticeType','severity','message',
                    'evidenceRefs','proposedNextAction','createdAt','coordinationRequest'])='{}'::jsonb
                AND notice->>'contractVersion'='1.1' AND notice->>'contractVersion'=facts.output_contract_version
                AND lower(notice->>'workerRunId')=worker_run_ref::text
                AND lower(notice->>'noticeId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                AND notice->>'severity' IN ('INFO','LOW','MEDIUM','HIGH','CRITICAL')
                AND jsonb_typeof(notice->'message')='string' AND jsonb_typeof(notice->'createdAt')='string'
                AND (NOT notice ? 'proposedNextAction' OR jsonb_typeof(notice->'proposedNextAction') IN ('null','string'))
                AND jsonb_typeof(coalesce(notice->'evidenceRefs','[]'::jsonb))='array'
                AND notice->'coordinationRequest'=proposal AND proposal->>'requestType'=proposal_type
                AND (proposal-ARRAY['contractVersion','coordinationRequestId','sourceWorkerRunId','taskId','projectId','epicId','requestType',
                    'purpose','rationale','targetCapability','inputRefs','expectedOutputSchema','acceptanceCriteria','proposedDependency',
                    'requestedAt','correlationId','idempotencyKey'])='{}'::jsonb
                AND proposal->>'contractVersion'=notice->>'contractVersion'
                AND (lower(proposal->>'sourceWorkerRunId'),lower(proposal->>'taskId'),lower(proposal->>'projectId'),lower(proposal->>'epicId'))=
                    (worker_run_ref::text,facts.task_id::text,binding.project_id::text,facts.epic_id::text)
                AND (NOT proposal ? 'correlationId' OR lower(proposal->>'correlationId')=binding.correlation_id::text)
                AND lower(proposal->>'coordinationRequestId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                AND jsonb_typeof(proposal->'idempotencyKey')='string' AND length(proposal->>'idempotencyKey') BETWEEN 16 AND 128
                AND jsonb_typeof(proposal->'purpose')='string' AND length(proposal->>'purpose') BETWEEN 1 AND 2000
                AND jsonb_typeof(proposal->'rationale')='string' AND length(proposal->>'rationale') BETWEEN 1 AND 4000
                AND proposal->>'targetCapability' IN ('ELICITATION','RESEARCH','BUSINESS_ANALYSIS','REQUIREMENTS','SYSTEM_ANALYSIS',
                    'API_INTEGRATION','MODELING_DIAGRAM_VALIDATION','QUALITY_ASSURANCE','TRACEABILITY_CHANGE')
                AND jsonb_typeof(proposal->'inputRefs')='array'
                AND jsonb_typeof(proposal->'expectedOutputSchema')='object'
                AND jsonb_typeof(proposal->'acceptanceCriteria')='array'
                AND proposal->>'requestedAt' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$'
                AND pg_input_is_valid(proposal->>'requestedAt','timestamptz')) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF jsonb_array_length(proposal->'inputRefs')>100 OR jsonb_array_length(proposal->'acceptanceCriteria') NOT BETWEEN 1 AND 50
                OR EXISTS (
                    SELECT 1 FROM (
                        SELECT jsonb_array_elements(coalesce(notice->'evidenceRefs','[]'::jsonb)) AS ref
                        UNION ALL SELECT jsonb_array_elements(proposal->'inputRefs')
                    ) supplied WHERE NOT EXISTS (
                        SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                    )
                ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            submitted_notice_id := (notice->>'noticeId')::uuid;
            proposal_id := (proposal->>'coordinationRequestId')::uuid;
            proposal_key := proposal->>'idempotencyKey';
            requested_at := (proposal->>'requestedAt')::timestamptz;
            IF requested_at>server_received_at THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            notice_digest := sha256(convert_to(notice_text,'UTF8'));
            proposal_digest := sha256(convert_to(proposal_text,'UTF8'));

            SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash,n.coordination_request_id INTO prior
            FROM execution.worker_notice_submission_receipts r
            JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
            WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.notice_id)=
                (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id);
            IF NOT FOUND THEN
                SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash,n.coordination_request_id INTO prior
                FROM jsonb_each(key_digests) AS accepted(key_id,digests)
                JOIN execution.worker_notice_submission_receipts r ON
                    (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.key_id,r.key_hash)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,
                     accepted.key_id,decode(accepted.digests->>'keyHash','hex'))
                JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
                LIMIT 1;
            END IF;
            IF prior.notice_id IS NOT NULL THEN
                SELECT EXISTS (
                    SELECT 1 FROM agents.worker_coordination_requests r
                    WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id,r.idempotency_key,r.source_grant_id,r.request_hash)=
                        (binding.organization_id,binding.project_id,worker_run_ref,proposal_id,proposal_key,grant_ref,proposal_digest)
                      AND r.request_payload=proposal AND r.requested_event_id IS NOT NULL
                ) INTO linked_proposal;
                IF platform.matches_worker_notice_action(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
                IF (prior.notice_id,prior.key_hash,prior.body_hash,prior.payload_hash,prior.coordination_request_id) IS DISTINCT FROM
                    (submitted_notice_id,decode(key_digests#>>ARRAY[prior.key_id,'keyHash'],'hex'),
                     decode(key_digests#>>ARRAY[prior.key_id,'bodyHash'],'hex'),notice_digest,proposal_id)
                    OR NOT linked_proposal THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,submitted_notice_id;
                END IF;
                RETURN;
            END IF;

            IF EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id)=(binding.organization_id,binding.project_id,worker_run_ref)
                  AND (r.id=proposal_id OR r.idempotency_key=proposal_key)
            ) THEN
                IF platform.matches_worker_notice_action(
                    assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
                ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
                RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid; RETURN;
            END IF;
            IF facts.status<>'RUNNING' OR binding.result_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM execution.worker_notice_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref)
                  AND NOT key_digests ? r.key_id
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            -- The source Run lock serializes limits and semantic repeats with ordinary S24 submissions.
            IF EXISTS (
                WITH RECURSIVE lineage(id,parent,depth) AS (
                    SELECT w.id,coalesce(e.parent_worker_run_id,w.derived_from_worker_run_id),0 FROM agents.worker_runs w
                    LEFT JOIN agents.worker_coordination_executions e ON e.child_worker_run_id=w.id
                    WHERE (w.id,w.organization_id,w.project_id)=(worker_run_ref,binding.organization_id,binding.project_id)
                    UNION ALL
                    SELECT w.id,coalesce(e.parent_worker_run_id,w.derived_from_worker_run_id),l.depth+1 FROM lineage l
                    JOIN agents.worker_runs w ON (w.id,w.organization_id,w.project_id)=(l.parent,binding.organization_id,binding.project_id)
                    LEFT JOIN agents.worker_coordination_executions e ON e.child_worker_run_id=w.id
                    WHERE l.depth<max_depth
                ) CYCLE id SET repeated USING ancestry_path
                SELECT 1 FROM lineage WHERE repeated OR depth>=max_depth
            ) OR agents.count_outstanding_worker_coordination(
                binding.organization_id,binding.project_id,worker_run_ref,NULL
            )>=max_outstanding OR EXISTS (
                SELECT 1 FROM agents.worker_coordination_requests r
                WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id,r.request_type)=
                    (binding.organization_id,binding.project_id,worker_run_ref,grant_ref,proposal_type)
                  AND regexp_replace(r.request_payload->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')=
                      regexp_replace(proposal->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')
                  AND r.request_payload->'targetCapability'=proposal->'targetCapability'
                  AND r.request_payload->'expectedOutputSchema'=proposal->'expectedOutputSchema'
                  AND r.request_payload->'acceptanceCriteria'=proposal->'acceptanceCriteria'
                  AND r.request_payload->'proposedDependency' IS NOT DISTINCT FROM proposal->'proposedDependency'
                  AND jsonb_typeof(r.request_payload->'inputRefs')='array'
                  AND ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(CASE
                      WHEN jsonb_typeof(r.request_payload->'inputRefs')='array' THEN r.request_payload->'inputRefs' ELSE '[]'::jsonb END) ORDER BY value)=
                      ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(proposal->'inputRefs') ORDER BY value)
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            IF clock_timestamp()-server_received_at>=max_request_age OR platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            INSERT INTO agents.worker_coordination_requests (organization_id,project_id,source_worker_run_id,id,task_id,epic_id,source_grant_id,
                request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id,requested_traceparent)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,proposal_id,facts.task_id,facts.epic_id,grant_ref,
                    proposal_type,proposal,proposal_digest,proposal_key,requested_at,server_received_at,binding.correlation_id,trusted_traceparent);
            INSERT INTO agents.worker_notices (organization_id,project_id,worker_run_id,id,evaluation_id,contract_version,
                notice_type,payload,payload_hash,coordination_request_id)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,submitted_notice_id,evaluation_ref,facts.output_contract_version,
                    submitted_notice_type,notice,notice_digest,proposal_id);
            INSERT INTO execution.worker_notice_submission_receipts (organization_id,project_id,worker_run_id,evaluation_id,notice_id,
                key_id,key_hash,body_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id,
                    active_key,decode(key_digests#>>ARRAY[active_key,'keyHash'],'hex'),decode(key_digests#>>ARRAY[active_key,'bodyHash'],'hex'));
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_NOTICE_RECORDED','WORKER_NOTICE',submitted_notice_id,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref,'coordinationRequestId',proposal_id));
            -- PostgreSQL checks the invoker constraint under the active role; retain the owner role for this check.
            SET CONSTRAINTS audit.trg_outbox_coordination_requested IMMEDIATE;
            RETURN QUERY SELECT 'STORED'::text,submitted_notice_id;
        END $_$;

ALTER FUNCTION platform.store_worker_coordination_notice(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, notice_text text, proposal_text text, audit_ref uuid, max_depth integer, max_outstanding integer, max_request_age interval, trusted_traceparent text, server_received_at timestamp with time zone) OWNER TO ai_res_owner;

CREATE FUNCTION platform.store_worker_notice_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, payload_text text, audit_ref uuid) RETURNS TABLE(outcome text, notice_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $_$
        DECLARE
            binding record;
            facts record;
            prior record;
            payload jsonb;
            payload_digest bytea;
            submitted_notice_id uuid;
            submitted_notice_type text;
        BEGIN
            IF (jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{1,32}$' AND key_digests ? active_key) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digests)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{1,32}$' OR CASE
                    WHEN jsonb_typeof(entry.digests)='object' THEN
                        (entry.digests-ARRAY['keyHash','bodyHash'])<>'{}'::jsonb
                        OR jsonb_typeof(entry.digests->'keyHash') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(entry.digests->'bodyHash') IS DISTINCT FROM 'string'
                        OR entry.digests->>'keyHash' !~ '^[0-9a-f]{64}$'
                        OR entry.digests->>'bodyHash' !~ '^[0-9a-f]{64}$'
                    ELSE true END
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT active.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) active;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            PERFORM 1 FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            );
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT w.status,w.output_contract_version,admitted.evidence INTO facts
            FROM agents.worker_runs w
            JOIN execution.worker_result_input_scopes admitted ON
                (admitted.organization_id,admitted.project_id,admitted.worker_run_id,admitted.evaluation_id,
                 admitted.context_version_id,admitted.assignment_id)=
                (w.organization_id,w.project_id,w.id,evaluation_ref,w.context_package_version_id,assignment_ref)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=
                  (binding.organization_id,binding.project_id,operation_ref,worker_run_ref)
              AND w.started_with_readiness_evaluation_id=evaluation_ref AND jsonb_typeof(admitted.evidence)='array';
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            payload := payload_text::jsonb;
            IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            submitted_notice_type := payload->>'noticeType';
            -- Coordination proposals require atomic S24 admission in a separate authorized slice.
            IF ((payload-ARRAY['contractVersion','workerRunId','noticeId','noticeType','severity','message',
                    'evidenceRefs','proposedNextAction','createdAt'])='{}'::jsonb
                AND payload->>'contractVersion'='1.1' AND payload->>'contractVersion'=facts.output_contract_version
                AND lower(payload->>'workerRunId')=worker_run_ref::text
                AND lower(payload->>'noticeId') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                AND submitted_notice_type IN ('MISSING_INFORMATION','CONFLICT_DETECTED','BLOCKER','RISK_DETECTED','CLARIFICATION_REQUEST',
                    'SCOPE_CHANGE_PROPOSAL','TOOL_UNAVAILABLE')
                AND payload->>'severity' IN ('INFO','LOW','MEDIUM','HIGH','CRITICAL')
                AND jsonb_typeof(payload->'message')='string' AND jsonb_typeof(payload->'createdAt')='string'
                AND (NOT payload ? 'proposedNextAction' OR jsonb_typeof(payload->'proposedNextAction') IN ('string','null'))
                AND jsonb_typeof(coalesce(payload->'evidenceRefs','[]'::jsonb))='array') IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            submitted_notice_id := (payload->>'noticeId')::uuid;
            payload_digest := sha256(convert_to(payload_text,'UTF8'));
            IF EXISTS (
                SELECT 1 FROM jsonb_array_elements(coalesce(payload->'evidenceRefs','[]'::jsonb)) supplied(ref) WHERE NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                )
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash INTO prior
            FROM execution.worker_notice_submission_receipts r
            JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
            WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.notice_id)=
                (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id);
            IF NOT FOUND THEN
                SELECT r.notice_id,r.key_id,r.key_hash,r.body_hash,n.payload_hash INTO prior
                FROM jsonb_each(key_digests) AS accepted(key_id,digests)
                JOIN execution.worker_notice_submission_receipts r ON
                    (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.key_id,r.key_hash)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,
                     accepted.key_id,decode(accepted.digests->>'keyHash','hex'))
                JOIN agents.worker_notices n ON (n.worker_run_id,n.id)=(r.worker_run_id,r.notice_id)
                LIMIT 1;
            END IF;

            -- The started Run lock serializes inserts across active key rotations and the result transition.
            IF prior.notice_id IS NULL AND (facts.status NOT IN ('STARTING','RUNNING') OR binding.result_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM execution.worker_notice_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref)
                  AND NOT key_digests ? r.key_id
            )) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF platform.matches_worker_notice_action(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) IS NOT TRUE THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            IF prior.notice_id IS NOT NULL THEN
                IF (prior.notice_id,prior.key_hash,prior.body_hash,prior.payload_hash) IS DISTINCT FROM
                    (submitted_notice_id,decode(key_digests#>>ARRAY[prior.key_id,'keyHash'],'hex'),
                     decode(key_digests#>>ARRAY[prior.key_id,'bodyHash'],'hex'),payload_digest) THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,submitted_notice_id;
                END IF;
                RETURN;
            END IF;

            INSERT INTO agents.worker_notices (organization_id,project_id,worker_run_id,id,evaluation_id,contract_version,
                notice_type,payload,payload_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,submitted_notice_id,evaluation_ref,facts.output_contract_version,
                    submitted_notice_type,payload,payload_digest);
            INSERT INTO execution.worker_notice_submission_receipts (organization_id,project_id,worker_run_id,evaluation_id,notice_id,
                key_id,key_hash,body_hash)
            VALUES (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,submitted_notice_id,
                    active_key,decode(key_digests#>>ARRAY[active_key,'keyHash'],'hex'),decode(key_digests#>>ARRAY[active_key,'bodyHash'],'hex'));
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_NOTICE_RECORDED','WORKER_NOTICE',submitted_notice_id,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref));
            RETURN QUERY SELECT 'STORED'::text,submitted_notice_id;
        END $_$;

ALTER FUNCTION platform.store_worker_notice_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, payload_text text, audit_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.store_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, request_digest bytea, key_digests jsonb, active_key text, payload_text text, proposed_result_ref uuid, audit_ref uuid, event_ref uuid, outbox_ref uuid) RETURNS TABLE(outcome text, result_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $_$
        DECLARE
            binding record;
            facts record;
            prior record;
            payload jsonb;
        BEGIN
            IF (octet_length(request_digest)=32 AND jsonb_typeof(key_digests)='object'
                AND active_key ~ '^[A-Za-z0-9._-]{1,32}$' AND key_digests ? active_key) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(key_digests) AS entry(key_id,digest_hex)
                WHERE entry.key_id !~ '^[A-Za-z0-9._-]{1,32}$' OR jsonb_typeof(entry.digest_hex)<>'string'
                   OR entry.digest_hex#>>'{}' !~ '^[0-9a-f]{64}$'
            ) THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            SELECT active.* INTO binding FROM platform.lock_worker_input_resume(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) active;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            PERFORM 1 FROM platform.lock_worker_input_resources(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,false
            );
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;
            SELECT current_scope.* INTO facts FROM platform.resolve_worker_result_submission(
                assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
            ) current_scope;
            IF NOT FOUND THEN RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN; END IF;

            payload := payload_text::jsonb;
            IF (jsonb_typeof(payload)='object'
                AND (lower(payload->>'workerRunId'),lower(payload->>'taskId'),payload->>'workerRole',payload->>'contractVersion')=
                    (worker_run_ref::text,facts.task_id::text,facts.worker_role,facts.output_contract_version)
                AND jsonb_typeof(payload->'findings')='array' AND jsonb_typeof(payload->'artifactRefs')='array'
                AND payload->'proposedChanges'='[]'::jsonb AND coalesce(payload->'toolExecutionRefs','[]'::jsonb)='[]'::jsonb
                AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT jsonb_path_query(payload,'$.findings[*].evidenceRefs[*]') AS ref
                        UNION ALL SELECT jsonb_array_elements(payload->'artifactRefs')
                    ) supplied WHERE NOT EXISTS (
                        SELECT 1 FROM jsonb_array_elements(facts.evidence) allowed(ref) WHERE allowed.ref=supplied.ref
                    )
                )) IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;

            IF platform.matches_worker_result_action(assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires)
               IS NOT TRUE THEN
                RETURN QUERY SELECT 'DENIED'::text,NULL::uuid; RETURN;
            END IF;
            IF binding.result_id IS NOT NULL THEN
                SELECT r.key_id,r.key_hash,r.body_hash INTO prior FROM execution.worker_result_submission_receipts r
                WHERE (r.organization_id,r.project_id,r.worker_run_id,r.evaluation_id,r.result_id)=
                    (binding.organization_id,binding.project_id,worker_run_ref,evaluation_ref,binding.result_id);
                IF NOT FOUND OR prior.key_hash IS DISTINCT FROM decode(key_digests->>prior.key_id,'hex') THEN
                    RETURN QUERY SELECT 'ALREADY_STORED'::text,NULL::uuid;
                ELSIF prior.body_hash<>request_digest THEN
                    RETURN QUERY SELECT 'KEY_REUSED'::text,NULL::uuid;
                ELSE
                    RETURN QUERY SELECT 'REPLAYED'::text,binding.result_id;
                END IF;
                RETURN;
            END IF;

            INSERT INTO agents.worker_results (id,organization_id,project_id,worker_run_id,contract_version,payload,payload_hash)
            VALUES (proposed_result_ref,binding.organization_id,binding.project_id,worker_run_ref,facts.output_contract_version,
                    payload,sha256(convert_to(payload_text,'UTF8')));
            INSERT INTO execution.worker_result_submission_receipts
                (worker_run_id,organization_id,project_id,evaluation_id,result_id,key_id,key_hash,body_hash)
            VALUES (worker_run_ref,binding.organization_id,binding.project_id,evaluation_ref,proposed_result_ref,
                    active_key,decode(key_digests->>active_key,'hex'),request_digest);
            PERFORM platform.append_worker_result_submitted(worker_run_ref,proposed_result_ref,event_ref,outbox_ref,binding.correlation_id);
            INSERT INTO audit.audit_events (id,organization_id,project_id,occurred_at,actor_type,actor_id,action,
                object_type,object_id,result,correlation_id,details)
            VALUES (audit_ref,binding.organization_id,binding.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
                'WORKER_RESULT_SUBMITTED','WORKER_RESULT',proposed_result_ref,'SUCCEEDED',binding.correlation_id,
                jsonb_build_object('readinessEvaluationId',evaluation_ref,'runGrantId',grant_ref));
            RETURN QUERY SELECT 'STORED'::text,proposed_result_ref;
        END $_$;

ALTER FUNCTION platform.store_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, request_digest bytea, key_digests jsonb, active_key text, payload_text text, proposed_result_ref uuid, audit_ref uuid, event_ref uuid, outbox_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION platform.touch_row() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF NEW.row_version IS DISTINCT FROM OLD.row_version + 1 THEN
    RAISE EXCEPTION 'row_version must advance by exactly 1 (expected %, got %): optimistic concurrency is mandatory', OLD.row_version + 1, NEW.row_version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END $$;

ALTER FUNCTION platform.touch_row() OWNER TO ai_res_owner;

CREATE FUNCTION platform.transition_observed_model_dispatch(profile_ref uuid, call_ref uuid, profile_version_ref integer, generation_ref integer, sequence_ref bigint, request_ref_value text, expectation_digest bytea, claim boolean, audit_ref uuid) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    SET "app.migration_mode" TO 'on'
    AS $$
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
        END $$;

ALTER FUNCTION platform.transition_observed_model_dispatch(profile_ref uuid, call_ref uuid, profile_version_ref integer, generation_ref integer, sequence_ref bigint, request_ref_value text, expectation_digest bytea, claim boolean, audit_ref uuid) OWNER TO ai_res_owner;

CREATE FUNCTION sources.guard_source_version_insert() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE u record;
BEGIN  -- a version made from an upload needs a VERIFIED upload of the SAME source with the same checksum, size and media type (checksum verified before processing)
  IF NEW.upload_id IS NOT NULL THEN
    SELECT * INTO u FROM sources.uploads WHERE id = NEW.upload_id;
    IF NOT FOUND OR u.status <> 'VERIFIED' OR u.source_id <> NEW.source_id OR u.verified_sha256 <> NEW.checksum_sha256 OR u.actual_size_bytes <> NEW.size_bytes
       OR u.object_key IS DISTINCT FROM NEW.object_key OR u.declared_media_type <> NEW.media_type THEN
      RAISE EXCEPTION 'source version %: its upload is missing, not VERIFIED, or does not match source/checksum/size/media type/object key', NEW.id USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;

ALTER FUNCTION sources.guard_source_version_insert() OWNER TO ai_res_owner;

CREATE FUNCTION traceability.assert_endpoint_exists() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
DECLARE t text; ok boolean; side text;
BEGIN  -- polymorphic endpoints cannot carry FKs: the object must exist in THIS tenant (RLS applies); an unmapped object type fails closed
  FOREACH side IN ARRAY ARRAY['source', 'target'] LOOP
    t := CASE to_jsonb(NEW) ->> (side || '_object_type') WHEN 'REQUIREMENT' THEN 'requirements.requirements' WHEN 'REQUIREMENT_VERSION' THEN 'requirements.requirement_versions' WHEN 'SOURCE_VERSION' THEN 'sources.source_versions' WHEN 'ARTIFACT_VERSION' THEN 'artifacts.artifact_versions' WHEN 'TASK' THEN 'work.tasks' WHEN 'EPIC' THEN 'work.epics' WHEN 'DECISION' THEN 'decisions.decisions' WHEN 'ASSUMPTION' THEN 'decisions.assumptions' WHEN 'RISK' THEN 'decisions.risks' WHEN 'ISSUE' THEN 'decisions.issues' WHEN 'UNKNOWN_ITEM' THEN 'decisions.unknowns' WHEN 'HYPOTHESIS' THEN 'decisions.hypotheses' WHEN 'CONFLICT' THEN 'decisions.conflicts' END;
    IF t IS NULL THEN RAISE EXCEPTION 'traceability %: object type % has no endpoint mapping', side, to_jsonb(NEW) ->> (side || '_object_type') USING ERRCODE = 'integrity_constraint_violation'; END IF;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE id = $1 AND organization_id = $2 AND project_id = $3)', t::regclass)
      INTO ok USING (to_jsonb(NEW) ->> (side || '_object_id'))::uuid, NEW.organization_id, NEW.project_id;
    IF NOT ok THEN RAISE EXCEPTION 'traceability % endpoint % does not exist in this project', side, to_jsonb(NEW) ->> (side || '_object_id') USING ERRCODE = 'integrity_constraint_violation'; END IF;
  END LOOP;
  RETURN NEW;
END $_$;

ALTER FUNCTION traceability.assert_endpoint_exists() OWNER TO ai_res_owner;

CREATE FUNCTION work.require_open_operation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        DECLARE st text;
        BEGIN
            IF NEW.operation_id IS NULL THEN RETURN NEW; END IF;
            SELECT status INTO st FROM operations.operations WHERE id=NEW.operation_id FOR SHARE;
            IF st IS NULL OR st IN ('SUCCEEDED','PARTIALLY_SUCCEEDED','FAILED','CANCELLED') THEN
                RAISE EXCEPTION 'task requires an open operation (operation % is %)', NEW.operation_id, coalesce(st, 'not visible')
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF TG_RELID = 'agents.worker_runs'::regclass AND st = 'CANCEL_REQUESTED' THEN
                RAISE EXCEPTION 'cannot create a WorkerRun during cancellation'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION work.require_open_operation() OWNER TO ai_res_owner;

CREATE FUNCTION work.require_platform_plan_item() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM work.plan_item_tasks m
                JOIN work.plan_executions e ON e.operation_id=m.operation_id
                JOIN governance.plan_version_decisions d ON d.id=e.decision_id AND d.plan_version_id=e.plan_version_id
                WHERE m.operation_id=NEW.operation_id AND m.task_id=NEW.id
                  AND d.decision='APPROVE' AND m.item_id=ANY(d.approved_items)
            ) THEN
                RAISE EXCEPTION 'Task needs an approved PlanItem mapping' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NULL;
        END $$;

ALTER FUNCTION work.require_platform_plan_item() OWNER TO ai_res_owner;

CREATE FUNCTION work.require_unsealed_interaction() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
        BEGIN
            PERFORM 1 FROM work.manager_interactions i
            WHERE i.id=NEW.interaction_id AND i.organization_id=NEW.organization_id AND i.project_id=NEW.project_id
            FOR NO KEY UPDATE;
            IF NOT FOUND OR EXISTS (
                SELECT 1 FROM work.manager_interaction_events e
                WHERE e.interaction_id=NEW.interaction_id
            ) THEN
                RAISE EXCEPTION 'Manager interaction attachments are sealed' USING ERRCODE='integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$;

ALTER FUNCTION work.require_unsealed_interaction() OWNER TO ai_res_owner;

SET default_table_access_method = heap;

CREATE TABLE agents.worker_coordination_executions (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    parent_worker_run_id uuid NOT NULL,
    coordination_request_id uuid NOT NULL,
    run_purpose text NOT NULL,
    child_worker_run_id uuid NOT NULL,
    child_evaluation_id uuid NOT NULL,
    child_lease_id uuid NOT NULL,
    child_grant_id uuid NOT NULL,
    child_grant_scope_hash bytea NOT NULL,
    manager_decision_id uuid NOT NULL,
    policy_decision_id uuid NOT NULL,
    policy_effect text DEFAULT 'ALLOW'::text NOT NULL,
    policy_authority_id uuid NOT NULL,
    authorized_actions text[] NOT NULL,
    authorized_resources text[] NOT NULL,
    policy_expires_at timestamp with time zone NOT NULL,
    handoff_disposition_ref uuid,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_coordination_executions_authorized_actions_check CHECK (((cardinality(authorized_actions) > 0) AND (array_position(authorized_actions, NULL::text) IS NULL))),
    CONSTRAINT worker_coordination_executions_authorized_resources_check CHECK (((cardinality(authorized_resources) > 0) AND (array_position(authorized_resources, NULL::text) IS NULL))),
    CONSTRAINT worker_coordination_executions_check CHECK ((parent_worker_run_id <> child_worker_run_id)),
    CONSTRAINT worker_coordination_executions_check1 CHECK (((policy_authority_id <> manager_decision_id) AND (policy_authority_id <> policy_decision_id))),
    CONSTRAINT worker_coordination_executions_check2 CHECK ((policy_expires_at > recorded_at)),
    CONSTRAINT worker_coordination_executions_child_grant_scope_hash_check CHECK ((octet_length(child_grant_scope_hash) = 32)),
    CONSTRAINT worker_coordination_executions_handoff_disposition_ref_check CHECK ((handoff_disposition_ref IS NULL)),
    CONSTRAINT worker_coordination_executions_policy_effect_check CHECK ((policy_effect = 'ALLOW'::text)),
    CONSTRAINT worker_coordination_executions_run_purpose_check CHECK ((run_purpose = ANY (ARRAY['CONSULTATION'::text, 'DELEGATED_SUBTASK'::text])))
);

ALTER TABLE ONLY agents.worker_coordination_executions FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_executions OWNER TO ai_res_owner;

CREATE TABLE agents.worker_coordination_manager_decisions (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    request_id uuid NOT NULL,
    id uuid NOT NULL,
    manager_id uuid NOT NULL,
    outcome text NOT NULL,
    rationale text NOT NULL,
    decided_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    approved_child_run_id uuid,
    handoff_disposition_ref uuid,
    decision_event_id uuid,
    decision_traceparent text,
    CONSTRAINT worker_coordination_manager_decision_decision_traceparent_check CHECK (((decision_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'::text) AND (split_part(decision_traceparent, '-'::text, 2) <> repeat('0'::text, 32)) AND (split_part(decision_traceparent, '-'::text, 3) <> repeat('0'::text, 16)))),
    CONSTRAINT worker_coordination_manager_decisions_outcome_check CHECK ((outcome = ANY (ARRAY['APPROVE'::text, 'REJECT'::text, 'NEEDS_CLARIFICATION'::text, 'CONVERT_TO_TASK'::text]))),
    CONSTRAINT worker_coordination_manager_decisions_rationale_check CHECK (((length(btrim(rationale)) >= 1) AND (length(btrim(rationale)) <= 4000)))
);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_manager_decisions OWNER TO ai_res_owner;

CREATE TABLE agents.worker_coordination_policy_decisions (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    request_id uuid NOT NULL,
    id uuid NOT NULL,
    manager_decision_id uuid NOT NULL,
    manager_outcome text NOT NULL,
    effect text NOT NULL,
    policy_version text NOT NULL,
    reason_code text NOT NULL,
    decided_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    decision_event_id uuid,
    decision_traceparent text,
    CONSTRAINT worker_coordination_policy_decisions_check CHECK ((manager_decision_id <> id)),
    CONSTRAINT worker_coordination_policy_decisions_decision_traceparent_check CHECK (((decision_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'::text) AND (split_part(decision_traceparent, '-'::text, 2) <> repeat('0'::text, 32)) AND (split_part(decision_traceparent, '-'::text, 3) <> repeat('0'::text, 16)))),
    CONSTRAINT worker_coordination_policy_decisions_effect_check CHECK ((effect = ANY (ARRAY['ALLOW'::text, 'DENY'::text]))),
    CONSTRAINT worker_coordination_policy_decisions_manager_outcome_check CHECK ((manager_outcome = ANY (ARRAY['APPROVE'::text, 'CONVERT_TO_TASK'::text]))),
    CONSTRAINT worker_coordination_policy_decisions_policy_version_check CHECK (((length(btrim(policy_version)) >= 1) AND (length(btrim(policy_version)) <= 128))),
    CONSTRAINT worker_coordination_policy_decisions_reason_code_check CHECK (((length(btrim(reason_code)) >= 1) AND (length(btrim(reason_code)) <= 128)))
);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_policy_decisions OWNER TO ai_res_owner;

CREATE TABLE agents.worker_coordination_requests (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    id uuid NOT NULL,
    task_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    source_grant_id uuid NOT NULL,
    request_type text NOT NULL,
    status text DEFAULT 'REQUESTED'::text NOT NULL,
    request_payload jsonb NOT NULL,
    request_hash bytea NOT NULL,
    idempotency_key text NOT NULL,
    requested_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    requested_event_id uuid,
    requested_traceparent text,
    CONSTRAINT worker_coordination_requests_check CHECK ((received_at >= requested_at)),
    CONSTRAINT worker_coordination_requests_idempotency_key_check CHECK (((length(idempotency_key) >= 16) AND (length(idempotency_key) <= 128))),
    CONSTRAINT worker_coordination_requests_request_hash_check CHECK ((octet_length(request_hash) = 32)),
    CONSTRAINT worker_coordination_requests_request_payload_check CHECK ((jsonb_typeof(request_payload) = 'object'::text)),
    CONSTRAINT worker_coordination_requests_request_type_check CHECK ((request_type = ANY (ARRAY['CONSULTATION'::text, 'DELEGATED_SUBTASK'::text, 'HANDOFF'::text]))),
    CONSTRAINT worker_coordination_requests_requested_traceparent_check CHECK (((requested_traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'::text) AND (split_part(requested_traceparent, '-'::text, 2) <> repeat('0'::text, 32)) AND (split_part(requested_traceparent, '-'::text, 3) <> repeat('0'::text, 16)))),
    CONSTRAINT worker_coordination_requests_status_check CHECK ((status = 'REQUESTED'::text))
);

ALTER TABLE ONLY agents.worker_coordination_requests FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_requests OWNER TO ai_res_owner;

CREATE TABLE agents.worker_definition_versions (
    id uuid NOT NULL,
    worker_definition_id uuid NOT NULL,
    version text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    input_contract_version text NOT NULL,
    output_contract_version text NOT NULL,
    output_schema_id text NOT NULL,
    output_schema_version text NOT NULL,
    acceptance_schema jsonb DEFAULT '{}'::jsonb NOT NULL,
    runtime_profile_version text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_worker_definition_versions_acceptance_schema CHECK ((jsonb_typeof(acceptance_schema) = 'object'::text)),
    CONSTRAINT ck_worker_definition_versions_input_contract_version CHECK (((length(input_contract_version) >= 1) AND (length(input_contract_version) <= 32))),
    CONSTRAINT ck_worker_definition_versions_output_contract_version CHECK (((length(output_contract_version) >= 1) AND (length(output_contract_version) <= 32))),
    CONSTRAINT ck_worker_definition_versions_output_schema_id CHECK (((length(output_schema_id) >= 1) AND (length(output_schema_id) <= 200))),
    CONSTRAINT ck_worker_definition_versions_output_schema_version CHECK (((length(output_schema_version) >= 1) AND (length(output_schema_version) <= 32))),
    CONSTRAINT ck_worker_definition_versions_runtime_profile_version CHECK (((length(runtime_profile_version) >= 1) AND (length(runtime_profile_version) <= 64))),
    CONSTRAINT ck_worker_definition_versions_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'DEPRECATED'::text, 'RETIRED'::text]))),
    CONSTRAINT ck_worker_definition_versions_version CHECK (((length(version) >= 1) AND (length(version) <= 64)))
);

ALTER TABLE agents.worker_definition_versions OWNER TO ai_res_owner;

CREATE TABLE agents.worker_definitions (
    id uuid NOT NULL,
    worker_role text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_worker_definitions_worker_role CHECK ((worker_role = ANY (ARRAY['ELICITATION'::text, 'RESEARCH'::text, 'BUSINESS_ANALYSIS'::text, 'REQUIREMENTS'::text, 'SYSTEM_ANALYSIS'::text, 'API_INTEGRATION'::text, 'MODELING_DIAGRAM_VALIDATION'::text, 'QUALITY_ASSURANCE'::text, 'TRACEABILITY_CHANGE'::text])))
);

ALTER TABLE agents.worker_definitions OWNER TO ai_res_owner;

CREATE TABLE agents.worker_notices (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    contract_version text NOT NULL,
    notice_type text NOT NULL,
    payload jsonb NOT NULL,
    payload_hash bytea NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    coordination_request_id uuid,
    CONSTRAINT ck_worker_notices_coordination_type CHECK ((((coordination_request_id IS NULL) AND (notice_type = ANY (ARRAY['MISSING_INFORMATION'::text, 'CONFLICT_DETECTED'::text, 'BLOCKER'::text, 'RISK_DETECTED'::text, 'CLARIFICATION_REQUEST'::text, 'SCOPE_CHANGE_PROPOSAL'::text, 'TOOL_UNAVAILABLE'::text]))) OR ((coordination_request_id IS NOT NULL) AND (notice_type = ANY (ARRAY['CONSULTATION_REQUEST'::text, 'DELEGATED_SUBTASK_PROPOSAL'::text, 'HANDOFF_PROPOSAL'::text]))))),
    CONSTRAINT worker_notices_contract_version_check CHECK ((contract_version = '1.1'::text)),
    CONSTRAINT worker_notices_payload_check CHECK ((jsonb_typeof(payload) = 'object'::text)),
    CONSTRAINT worker_notices_payload_hash_check CHECK ((octet_length(payload_hash) = 32))
);

ALTER TABLE ONLY agents.worker_notices FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_notices OWNER TO ai_res_owner;

CREATE TABLE agents.worker_results (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    contract_version text NOT NULL,
    payload jsonb NOT NULL,
    payload_hash bytea NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_worker_results_payload CHECK ((jsonb_typeof(payload) = 'object'::text)),
    CONSTRAINT ck_worker_results_payload_hash CHECK ((octet_length(payload_hash) = 32))
);

ALTER TABLE ONLY agents.worker_results FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_results OWNER TO ai_res_owner;

CREATE TABLE agents.worker_run_events (
    event_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    coordination_completion_event_id uuid,
    CONSTRAINT ck_worker_run_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_worker_run_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_worker_run_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_worker_run_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY agents.worker_run_events FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_run_events OWNER TO ai_res_owner;

CREATE TABLE agents.worker_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    task_id uuid NOT NULL,
    worker_definition_version_id uuid NOT NULL,
    status text NOT NULL,
    derived_from_worker_run_id uuid,
    derivation_reason text,
    attempt_number integer DEFAULT 1 NOT NULL,
    context_package_version_id uuid NOT NULL,
    latest_readiness_evaluation_id uuid,
    started_with_readiness_evaluation_id uuid,
    workflow_id text,
    workflow_run_id text,
    input_contract_version text NOT NULL,
    output_contract_version text NOT NULL,
    execution_envelope_ref jsonb,
    result_ref jsonb,
    problem_ref jsonb,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    deadline_at timestamp with time zone,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    rework_source_event_id uuid,
    CONSTRAINT ck_worker_run_rework_source_event CHECK (((rework_source_event_id IS NULL) OR (((derivation_reason = 'REWORK'::text) AND (derived_from_worker_run_id IS NOT NULL)) IS TRUE))),
    CONSTRAINT ck_worker_runs_attempt_number CHECK ((attempt_number > 0)),
    CONSTRAINT ck_worker_runs_derivation_reason CHECK ((derivation_reason = ANY (ARRAY['RETRY'::text, 'REWORK'::text, 'NEW_CONTEXT'::text, 'INDEPENDENT_REVIEW'::text, 'REEXECUTION'::text, 'SPECIALIST_HANDOFF'::text]))),
    CONSTRAINT ck_worker_runs_derived_not_self CHECK (((derived_from_worker_run_id IS NULL) OR (derived_from_worker_run_id <> id))),
    CONSTRAINT ck_worker_runs_finished_iff_terminal CHECK (((status = ANY (ARRAY['COMPLETED'::text, 'REWORK_REQUIRED'::text, 'REJECTED'::text, 'UNVERIFIED'::text, 'FAILED'::text, 'TIMED_OUT'::text, 'CANCELLED'::text])) = (finished_at IS NOT NULL))),
    CONSTRAINT ck_worker_runs_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_worker_runs_lineage_has_reason CHECK (((derived_from_worker_run_id IS NULL) = (derivation_reason IS NULL))),
    CONSTRAINT ck_worker_runs_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_worker_runs_started_has_evaluation CHECK ((((status <> ALL (ARRAY['STARTING'::text, 'RUNNING'::text, 'WAITING_FOR_HUMAN'::text, 'WAITING_FOR_DEPENDENCY'::text, 'RESULT_SUBMITTED'::text, 'VALIDATING'::text, 'REVIEW_PENDING'::text, 'QA_PENDING'::text, 'COMPLETED'::text, 'REWORK_REQUIRED'::text, 'REJECTED'::text, 'UNVERIFIED'::text])) AND (started_at IS NULL)) OR (started_with_readiness_evaluation_id IS NOT NULL))),
    CONSTRAINT ck_worker_runs_status CHECK ((status = ANY (ARRAY['CREATED'::text, 'PREPARING'::text, 'WAITING_FOR_GATE'::text, 'BLOCKED'::text, 'QUEUED'::text, 'STARTING'::text, 'RUNNING'::text, 'WAITING_FOR_HUMAN'::text, 'WAITING_FOR_DEPENDENCY'::text, 'RESULT_SUBMITTED'::text, 'VALIDATING'::text, 'REVIEW_PENDING'::text, 'QA_PENDING'::text, 'COMPLETED'::text, 'REWORK_REQUIRED'::text, 'REJECTED'::text, 'UNVERIFIED'::text, 'FAILED'::text, 'TIMED_OUT'::text, 'CANCELLED'::text, 'CANCEL_REQUESTED'::text])))
);

ALTER TABLE ONLY agents.worker_runs FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_runs OWNER TO ai_res_owner;

CREATE TABLE agents.worker_tool_grants (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    identity_id uuid NOT NULL,
    environment text NOT NULL,
    tool_id text NOT NULL,
    tool_version text NOT NULL,
    contract_version text NOT NULL,
    operation text NOT NULL,
    resource_type text NOT NULL,
    resource_id uuid NOT NULL,
    classification text NOT NULL,
    permission_scope text NOT NULL,
    allowed_model_profiles text[] NOT NULL,
    budget_ref uuid NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    rate_minute timestamp with time zone,
    rate_count integer DEFAULT 0 NOT NULL,
    CONSTRAINT ck_worker_tool_grant_rate_count CHECK ((rate_count >= 0)),
    CONSTRAINT ck_worker_tool_grant_rate_window CHECK (((rate_minute IS NULL) = (rate_count = 0)))
);

ALTER TABLE ONLY agents.worker_tool_grants FORCE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_tool_grants OWNER TO ai_res_owner;

CREATE TABLE artifacts.artifact_events (
    event_id uuid NOT NULL,
    artifact_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_artifact_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_artifact_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_artifact_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_artifact_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY artifacts.artifact_events FORCE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifact_events OWNER TO ai_res_owner;

CREATE TABLE artifacts.artifact_types (
    code text NOT NULL,
    title text NOT NULL,
    source_of_truth_mode text NOT NULL,
    CONSTRAINT ck_artifact_types_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_artifact_types_source_of_truth_mode CHECK ((source_of_truth_mode = ANY (ARRAY['DOMAIN_MODEL'::text, 'NATIVE_SPEC'::text, 'DOCUMENT_SOURCE'::text, 'EXTERNAL_SOURCE'::text])))
);

ALTER TABLE artifacts.artifact_types OWNER TO ai_res_owner;

CREATE TABLE artifacts.artifact_version_statuses (
    code text NOT NULL,
    CONSTRAINT ck_artifact_version_statuses_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE artifacts.artifact_version_statuses OWNER TO ai_res_owner;

CREATE TABLE artifacts.artifact_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    artifact_id uuid NOT NULL,
    version_number integer NOT NULL,
    schema_version text NOT NULL,
    content_ref jsonb NOT NULL,
    content_checksum bytea NOT NULL,
    provenance jsonb NOT NULL,
    change_reason text,
    author_type text NOT NULL,
    author_id uuid,
    status text DEFAULT 'DRAFT'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_artifact_versions_author_type CHECK ((author_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'WORKER_RUN'::text, 'IMPORT'::text]))),
    CONSTRAINT ck_artifact_versions_change_reason CHECK (((version_number = 1) OR (length(btrim(change_reason)) > 0))),
    CONSTRAINT ck_artifact_versions_content_checksum CHECK ((octet_length(content_checksum) = 32)),
    CONSTRAINT ck_artifact_versions_content_ref CHECK ((jsonb_typeof(content_ref) = 'object'::text)),
    CONSTRAINT ck_artifact_versions_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_artifact_versions_schema_version CHECK (((length(schema_version) >= 1) AND (length(schema_version) <= 100))),
    CONSTRAINT ck_artifact_versions_version_number CHECK ((version_number > 0))
);

ALTER TABLE ONLY artifacts.artifact_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifact_versions OWNER TO ai_res_owner;

CREATE TABLE artifacts.artifacts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    artifact_type text NOT NULL,
    source_of_truth_mode text NOT NULL,
    title text NOT NULL,
    purpose text,
    owner_user_id uuid,
    epic_id uuid,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    current_version_id uuid,
    last_version_number integer DEFAULT 0 NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_artifacts_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_artifacts_last_version_number CHECK ((last_version_number >= 0)),
    CONSTRAINT ck_artifacts_pointer_needs_version CHECK (((current_version_id IS NULL) OR (last_version_number > 0))),
    CONSTRAINT ck_artifacts_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_artifacts_source_of_truth_mode CHECK ((source_of_truth_mode = ANY (ARRAY['DOMAIN_MODEL'::text, 'NATIVE_SPEC'::text, 'DOCUMENT_SOURCE'::text, 'EXTERNAL_SOURCE'::text]))),
    CONSTRAINT ck_artifacts_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'ARCHIVED'::text]))),
    CONSTRAINT ck_artifacts_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY artifacts.artifacts FORCE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifacts OWNER TO ai_res_owner;

CREATE TABLE artifacts.publications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    artifact_version_id uuid NOT NULL,
    channel text DEFAULT 'DEFAULT'::text NOT NULL,
    published_by uuid NOT NULL,
    published_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_publications_channel CHECK ((channel ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE ONLY artifacts.publications FORCE ROW LEVEL SECURITY;

ALTER TABLE artifacts.publications OWNER TO ai_res_owner;

CREATE TABLE artifacts.validation_reports (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    artifact_version_id uuid NOT NULL,
    validators jsonb NOT NULL,
    status text NOT NULL,
    findings jsonb DEFAULT '[]'::jsonb NOT NULL,
    produced_by_type text NOT NULL,
    produced_by_id uuid,
    validated_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_validation_reports_findings CHECK ((jsonb_typeof(findings) = 'array'::text)),
    CONSTRAINT ck_validation_reports_produced_by_type CHECK ((produced_by_type = ANY (ARRAY['SYSTEM'::text, 'SERVICE'::text, 'WORKER_RUN'::text]))),
    CONSTRAINT ck_validation_reports_status CHECK ((status = ANY (ARRAY['PASSED'::text, 'PASSED_WITH_WARNINGS'::text, 'FAILED'::text, 'ERROR'::text]))),
    CONSTRAINT ck_validation_reports_validators CHECK (((jsonb_typeof(validators) = 'array'::text) AND (jsonb_array_length(validators) > 0)))
);

ALTER TABLE ONLY artifacts.validation_reports FORCE ROW LEVEL SECURITY;

ALTER TABLE artifacts.validation_reports OWNER TO ai_res_owner;

CREATE TABLE audit.aggregate_types (
    code text NOT NULL,
    CONSTRAINT ck_aggregate_types_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE audit.aggregate_types OWNER TO ai_res_owner;

CREATE TABLE audit.audit_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid,
    occurred_at timestamp with time zone NOT NULL,
    actor_type text NOT NULL,
    actor_id uuid,
    action text NOT NULL,
    object_type text NOT NULL,
    object_id uuid,
    result text NOT NULL,
    reason_code text,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    version_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_audit_events_action CHECK ((action ~ '^[A-Z][A-Z0-9_]*$'::text)),
    CONSTRAINT ck_audit_events_actor_type CHECK ((actor_type = ANY (ARRAY['USER'::text, 'SYSTEM'::text, 'MANAGER'::text, 'SERVICE'::text, 'WORKER_RUN'::text]))),
    CONSTRAINT ck_audit_events_object_type CHECK ((object_type ~ '^[A-Z][A-Z0-9_]*$'::text)),
    CONSTRAINT ck_audit_events_result CHECK ((result = ANY (ARRAY['SUCCEEDED'::text, 'DENIED'::text, 'FAILED'::text])))
);

ALTER TABLE ONLY audit.audit_events FORCE ROW LEVEL SECURITY;

ALTER TABLE audit.audit_events OWNER TO ai_res_owner;

CREATE TABLE audit.inbox_checkpoints (
    consumer_name text NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    last_sequence bigint NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_inbox_checkpoints_consumer_name CHECK (((length(consumer_name) >= 1) AND (length(consumer_name) <= 200))),
    CONSTRAINT ck_inbox_checkpoints_last_sequence CHECK ((last_sequence > 0))
);

ALTER TABLE ONLY audit.inbox_checkpoints FORCE ROW LEVEL SECURITY;

ALTER TABLE audit.inbox_checkpoints OWNER TO ai_res_owner;

CREATE TABLE audit.inbox_messages (
    id uuid NOT NULL,
    consumer_name text NOT NULL,
    event_id uuid NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    status text NOT NULL,
    payload_hash bytea NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    processed_at timestamp with time zone,
    error_code text,
    CONSTRAINT ck_inbox_messages_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_inbox_messages_consumer_name CHECK (((length(consumer_name) >= 1) AND (length(consumer_name) <= 200))),
    CONSTRAINT ck_inbox_messages_error_code CHECK ((error_code ~ '^[A-Z][A-Z0-9_]{0,63}$'::text)),
    CONSTRAINT ck_inbox_messages_payload_hash CHECK ((octet_length(payload_hash) = 32)),
    CONSTRAINT ck_inbox_messages_processed_iff_processed CHECK (((status = 'PROCESSED'::text) = (processed_at IS NOT NULL))),
    CONSTRAINT ck_inbox_messages_status CHECK ((status = ANY (ARRAY['PROCESSING'::text, 'PROCESSED'::text, 'QUARANTINED'::text])))
);

ALTER TABLE ONLY audit.inbox_messages FORCE ROW LEVEL SECURITY;

ALTER TABLE audit.inbox_messages OWNER TO ai_res_owner;

CREATE TABLE audit.outbox_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    event_id uuid NOT NULL,
    destination text NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    envelope jsonb NOT NULL,
    status text DEFAULT 'PENDING'::text NOT NULL,
    available_at timestamp with time zone DEFAULT now() NOT NULL,
    attempt_count integer DEFAULT 0 NOT NULL,
    last_error_code text,
    lease_owner text,
    lease_until timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    published_at timestamp with time zone,
    replay_count integer DEFAULT 0 NOT NULL,
    dispatch_assignment_id uuid,
    dispatch_namespace text,
    CONSTRAINT ck_outbox_assigned_route_resolved CHECK (((dispatch_namespace IS NOT NULL) OR (status = ANY (ARRAY['QUARANTINED'::text, 'PUBLISHED'::text])) OR (destination <> ALL (ARRAY['orchestration.operation-start'::text, 'orchestration.operation-cancel'::text])) OR (NOT COALESCE(((envelope #> '{data,refs}'::text[]) @> '[{"resourceType": "OPERATION_EXECUTION_ASSIGNMENT"}]'::jsonb), false)))),
    CONSTRAINT ck_outbox_dispatch_route CHECK ((((dispatch_assignment_id IS NULL) AND (dispatch_namespace IS NULL)) OR ((dispatch_assignment_id IS NOT NULL) AND (dispatch_namespace IS NOT NULL) AND (dispatch_namespace ~ '^[a-z0-9][a-z0-9-]{0,62}$'::text) AND (aggregate_type = 'OPERATION'::text) AND (((destination = 'orchestration.operation-start'::text) AND (event_type = 'operation.accepted'::text) AND (aggregate_sequence = 1)) OR ((destination = 'orchestration.operation-cancel'::text) AND (event_type = 'operation.cancel_requested'::text))) AND (jsonb_array_length(jsonb_path_query_array(envelope, '$."data"."refs"[*]?(@."resourceType" == "OPERATION_EXECUTION_ASSIGNMENT")'::jsonpath)) = 1) AND COALESCE(((envelope #> '{data,refs}'::text[]) @> jsonb_build_array(jsonb_build_object('resourceType', 'OPERATION_EXECUTION_ASSIGNMENT', 'resourceId', (dispatch_assignment_id)::text))), false)))),
    CONSTRAINT ck_outbox_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_outbox_events_attempt_count CHECK ((attempt_count >= 0)),
    CONSTRAINT ck_outbox_events_destination CHECK (((length(destination) >= 1) AND (length(destination) <= 200))),
    CONSTRAINT ck_outbox_events_last_error_code CHECK ((last_error_code ~ '^[A-Z][A-Z0-9_]{0,63}$'::text)),
    CONSTRAINT ck_outbox_events_lease_iff_in_flight CHECK ((((status = 'IN_FLIGHT'::text) = ((lease_owner IS NOT NULL) AND (lease_until IS NOT NULL))) AND ((lease_owner IS NULL) = (lease_until IS NULL)))),
    CONSTRAINT ck_outbox_events_published_iff_published CHECK (((status = 'PUBLISHED'::text) = (published_at IS NOT NULL))),
    CONSTRAINT ck_outbox_events_replay_count CHECK ((replay_count >= 0)),
    CONSTRAINT ck_outbox_events_schema_version CHECK ((schema_version > 0)),
    CONSTRAINT ck_outbox_events_status CHECK ((status = ANY (ARRAY['PENDING'::text, 'IN_FLIGHT'::text, 'PUBLISHED'::text, 'QUARANTINED'::text])))
);

ALTER TABLE ONLY audit.outbox_events FORCE ROW LEVEL SECURITY;

ALTER TABLE audit.outbox_events OWNER TO ai_res_owner;

CREATE TABLE context.context_package_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    context_package_version_id uuid NOT NULL,
    item_kind text NOT NULL,
    source_version_id uuid,
    requirement_version_id uuid,
    artifact_version_id uuid,
    rule_version_id uuid,
    inclusion_role text NOT NULL,
    locator jsonb,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_context_package_items_inclusion_role CHECK ((inclusion_role ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_context_package_items_item_kind CHECK ((item_kind = ANY (ARRAY['SOURCE_VERSION'::text, 'REQUIREMENT_VERSION'::text, 'ARTIFACT_VERSION'::text, 'RULE_VERSION'::text]))),
    CONSTRAINT ck_context_package_items_kind_matches_ref CHECK ((((item_kind = 'SOURCE_VERSION'::text) AND (source_version_id IS NOT NULL) AND (requirement_version_id IS NULL) AND (artifact_version_id IS NULL) AND (rule_version_id IS NULL)) OR ((item_kind = 'REQUIREMENT_VERSION'::text) AND (requirement_version_id IS NOT NULL) AND (source_version_id IS NULL) AND (artifact_version_id IS NULL) AND (rule_version_id IS NULL)) OR ((item_kind = 'ARTIFACT_VERSION'::text) AND (artifact_version_id IS NOT NULL) AND (source_version_id IS NULL) AND (requirement_version_id IS NULL) AND (rule_version_id IS NULL)) OR ((item_kind = 'RULE_VERSION'::text) AND (rule_version_id IS NOT NULL) AND (source_version_id IS NULL) AND (requirement_version_id IS NULL) AND (artifact_version_id IS NULL)))),
    CONSTRAINT ck_context_package_items_locator CHECK ((jsonb_typeof(locator) = 'object'::text)),
    CONSTRAINT ck_context_package_items_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text))
);

ALTER TABLE ONLY context.context_package_items FORCE ROW LEVEL SECURITY;

ALTER TABLE context.context_package_items OWNER TO ai_res_owner;

CREATE TABLE context.context_package_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    context_package_id uuid NOT NULL,
    version_number integer NOT NULL,
    item_count integer NOT NULL,
    content_digest bytea NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    builder_manifest jsonb,
    creation_transaction_id xid8,
    CONSTRAINT ck_context_package_versions_builder_manifest CHECK ((jsonb_typeof(builder_manifest) = 'object'::text)),
    CONSTRAINT ck_context_package_versions_content_digest CHECK ((octet_length(content_digest) = 32)),
    CONSTRAINT ck_context_package_versions_item_count CHECK ((item_count > 0)),
    CONSTRAINT ck_context_package_versions_version_number CHECK ((version_number > 0))
);

ALTER TABLE ONLY context.context_package_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE context.context_package_versions OWNER TO ai_res_owner;

CREATE TABLE context.context_packages (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    name text NOT NULL,
    current_version_id uuid,
    last_version_number integer DEFAULT 0 NOT NULL,
    created_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_context_packages_last_version_number CHECK ((last_version_number >= 0)),
    CONSTRAINT ck_context_packages_name CHECK (((length(btrim(name)) >= 1) AND (length(btrim(name)) <= 240))),
    CONSTRAINT ck_context_packages_pointer_needs_version CHECK (((current_version_id IS NULL) OR (last_version_number > 0))),
    CONSTRAINT ck_context_packages_row_version CHECK ((row_version > 0))
);

ALTER TABLE ONLY context.context_packages FORCE ROW LEVEL SECURITY;

ALTER TABLE context.context_packages OWNER TO ai_res_owner;

CREATE TABLE decisions.assumptions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    statement text NOT NULL,
    consequences_if_wrong text,
    verification_method text,
    verification_criteria text,
    expires_at timestamp with time zone,
    review_trigger text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_assumptions_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_assumptions_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_assumptions_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_assumptions_statement CHECK ((length(btrim(statement)) > 0)),
    CONSTRAINT ck_assumptions_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_assumptions_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.assumptions FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.assumptions OWNER TO ai_res_owner;

CREATE TABLE decisions.conflicts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    conflicting_refs jsonb NOT NULL,
    classification text,
    resolution_approach text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_conflicts_conflicting_refs CHECK (((jsonb_typeof(conflicting_refs) = 'array'::text) AND (jsonb_array_length(conflicting_refs) >= 2))),
    CONSTRAINT ck_conflicts_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_conflicts_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_conflicts_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_conflicts_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_conflicts_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.conflicts FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.conflicts OWNER TO ai_res_owner;

CREATE TABLE decisions.decisions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    question text NOT NULL,
    alternatives jsonb DEFAULT '[]'::jsonb NOT NULL,
    chosen_option text,
    rationale text,
    consequences text,
    approver_user_id uuid,
    review_trigger text,
    scope_description text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_decisions_alternatives CHECK ((jsonb_typeof(alternatives) = 'array'::text)),
    CONSTRAINT ck_decisions_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_decisions_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_decisions_question CHECK ((length(btrim(question)) > 0)),
    CONSTRAINT ck_decisions_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_decisions_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_decisions_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.decisions OWNER TO ai_res_owner;

CREATE TABLE decisions.hypotheses (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    statement text NOT NULL,
    grounds text,
    test_method text,
    result text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_hypotheses_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_hypotheses_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_hypotheses_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_hypotheses_statement CHECK ((length(btrim(statement)) > 0)),
    CONSTRAINT ck_hypotheses_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_hypotheses_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.hypotheses FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.hypotheses OWNER TO ai_res_owner;

CREATE TABLE decisions.issues (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    description text NOT NULL,
    actual_impact text,
    resolution text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_issues_description CHECK ((length(btrim(description)) > 0)),
    CONSTRAINT ck_issues_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_issues_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_issues_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_issues_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_issues_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.issues FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.issues OWNER TO ai_res_owner;

CREATE TABLE decisions.risks (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    cause text,
    risk_event text NOT NULL,
    consequences text,
    probability text DEFAULT 'UNKNOWN'::text NOT NULL,
    impact text DEFAULT 'UNKNOWN'::text NOT NULL,
    triggers jsonb DEFAULT '[]'::jsonb NOT NULL,
    mitigation text,
    contingency text,
    residual_risk text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_risks_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_risks_impact CHECK ((impact ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_risks_probability CHECK ((probability ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_risks_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_risks_risk_event CHECK ((length(btrim(risk_event)) > 0)),
    CONSTRAINT ck_risks_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_risks_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_risks_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240))),
    CONSTRAINT ck_risks_triggers CHECK ((jsonb_typeof(triggers) = 'array'::text))
);

ALTER TABLE ONLY decisions.risks FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.risks OWNER TO ai_res_owner;

CREATE TABLE decisions.unknowns (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    task_id uuid,
    title text NOT NULL,
    status text NOT NULL,
    owner_user_id uuid,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance jsonb DEFAULT '{}'::jsonb NOT NULL,
    information_gap text NOT NULL,
    affected_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    closing_condition text,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_unknowns_affected_refs CHECK ((jsonb_typeof(affected_refs) = 'array'::text)),
    CONSTRAINT ck_unknowns_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_unknowns_information_gap CHECK ((length(btrim(information_gap)) > 0)),
    CONSTRAINT ck_unknowns_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_unknowns_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_unknowns_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_unknowns_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY decisions.unknowns FORCE ROW LEVEL SECURITY;

ALTER TABLE decisions.unknowns OWNER TO ai_res_owner;

CREATE TABLE execution.assigned_worker_model_hold_bindings (
    reservation_id uuid NOT NULL,
    binding_hash bytea NOT NULL,
    CONSTRAINT assigned_worker_model_hold_bindings_binding_hash_check CHECK ((octet_length(binding_hash) = 32))
);

ALTER TABLE ONLY execution.assigned_worker_model_hold_bindings FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.assigned_worker_model_hold_bindings OWNER TO ai_res_owner;

CREATE TABLE execution.legacy_worker_run_starts (
    worker_run_id uuid NOT NULL,
    evaluation_id uuid NOT NULL
);

ALTER TABLE ONLY execution.legacy_worker_run_starts FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.legacy_worker_run_starts OWNER TO ai_res_owner;

CREATE TABLE execution.product_model_budget_reservations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    manager_assignment_id uuid,
    manager_workflow_run_id uuid,
    worker_run_id uuid,
    worker_grant_id uuid,
    reserved_tokens bigint NOT NULL,
    reserved_cost numeric NOT NULL,
    reserved_at timestamp with time zone NOT NULL,
    month_start date GENERATED ALWAYS AS ((date_trunc('month'::text, (reserved_at AT TIME ZONE 'UTC'::text)))::date) STORED,
    worker_budget_reservation_id uuid,
    CONSTRAINT ck_product_worker_reservation_identity CHECK (((worker_budget_reservation_id IS NULL) OR ((worker_run_id IS NOT NULL) AND (worker_budget_reservation_id = id)))),
    CONSTRAINT product_model_budget_reservations_check CHECK ((((manager_assignment_id IS NOT NULL) AND (manager_workflow_run_id IS NOT NULL) AND (worker_run_id IS NULL) AND (worker_grant_id IS NULL)) OR ((manager_assignment_id IS NULL) AND (manager_workflow_run_id IS NULL) AND (worker_run_id IS NOT NULL) AND (worker_grant_id IS NOT NULL)))),
    CONSTRAINT product_model_budget_reservations_reserved_cost_check CHECK (((reserved_cost >= (0)::numeric) AND (reserved_cost < 'Infinity'::numeric))),
    CONSTRAINT product_model_budget_reservations_reserved_tokens_check CHECK ((reserved_tokens >= 0))
);

ALTER TABLE ONLY execution.product_model_budget_reservations FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.product_model_budget_reservations OWNER TO ai_res_owner;

CREATE TABLE execution.product_model_budget_settlements (
    reservation_id uuid NOT NULL,
    released boolean NOT NULL,
    actual_tokens bigint NOT NULL,
    actual_cost numeric NOT NULL,
    settled_at timestamp with time zone NOT NULL,
    month_start date GENERATED ALWAYS AS ((date_trunc('month'::text, (settled_at AT TIME ZONE 'UTC'::text)))::date) STORED,
    CONSTRAINT product_model_budget_settlements_actual_cost_check CHECK (((actual_cost >= (0)::numeric) AND (actual_cost < 'Infinity'::numeric))),
    CONSTRAINT product_model_budget_settlements_actual_tokens_check CHECK ((actual_tokens >= 0)),
    CONSTRAINT product_model_budget_settlements_check CHECK (((NOT released) OR ((actual_tokens = 0) AND (actual_cost = (0)::numeric))))
);

ALTER TABLE ONLY execution.product_model_budget_settlements FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.product_model_budget_settlements OWNER TO ai_res_owner;

CREATE TABLE execution.readiness_check_results (
    id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    readiness_evaluation_id uuid NOT NULL,
    check_code text NOT NULL,
    result text NOT NULL,
    severity text NOT NULL,
    reason_code text,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_readiness_check_results_check_code CHECK ((check_code ~ '^[A-Z][A-Z0-9_]*$'::text)),
    CONSTRAINT ck_readiness_check_results_result CHECK ((result = ANY (ARRAY['PASS'::text, 'FAIL'::text, 'WARN'::text, 'NOT_APPLICABLE'::text]))),
    CONSTRAINT ck_readiness_check_results_severity CHECK ((severity = ANY (ARRAY['INFO'::text, 'LOW'::text, 'MEDIUM'::text, 'HIGH'::text, 'CRITICAL'::text])))
);

ALTER TABLE ONLY execution.readiness_check_results FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_check_results OWNER TO ai_res_owner;

CREATE TABLE execution.readiness_dispatch_leases (
    id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    snapshot_hash bytea NOT NULL,
    issued_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT readiness_dispatch_leases_check CHECK ((expires_at > issued_at)),
    CONSTRAINT readiness_dispatch_leases_snapshot_hash_check CHECK ((octet_length(snapshot_hash) = 32))
);

ALTER TABLE ONLY execution.readiness_dispatch_leases FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_dispatch_leases OWNER TO ai_res_owner;

CREATE TABLE execution.readiness_evaluation_events (
    event_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    CONSTRAINT readiness_evaluation_events_actor_type_check CHECK ((actor_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'SERVICE'::text, 'SYSTEM'::text]))),
    CONSTRAINT readiness_evaluation_events_aggregate_sequence_check CHECK ((aggregate_sequence > 0)),
    CONSTRAINT readiness_evaluation_events_aggregate_version_check CHECK ((aggregate_version > 0)),
    CONSTRAINT readiness_evaluation_events_data_check CHECK ((jsonb_typeof(data) = 'object'::text)),
    CONSTRAINT readiness_evaluation_events_event_type_check CHECK ((event_type = ANY (ARRAY['readiness_evaluation.requested'::text, 'readiness_evaluation.completed'::text, 'readiness_evaluation.blocked'::text, 'readiness_evaluation.stale'::text, 'readiness_evaluation.evaluator_error'::text]))),
    CONSTRAINT readiness_evaluation_events_schema_version_check CHECK ((schema_version = 1))
);

ALTER TABLE ONLY execution.readiness_evaluation_events FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_evaluation_events OWNER TO ai_res_owner;

CREATE TABLE execution.readiness_evaluations (
    id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    evaluation_number integer NOT NULL,
    evaluation_status text NOT NULL,
    gate_outcome text,
    snapshot_hash bytea NOT NULL,
    task_version bigint NOT NULL,
    plan_version_id uuid,
    worker_definition_version_id uuid NOT NULL,
    context_package_version_id uuid NOT NULL,
    ruleset_version text NOT NULL,
    policy_engine_version text NOT NULL,
    grant_snapshot_ref jsonb NOT NULL,
    tool_allowlist_snapshot jsonb NOT NULL,
    output_contract_version text NOT NULL,
    budget_profile_version text NOT NULL,
    dependency_snapshot jsonb NOT NULL,
    evaluator_version text NOT NULL,
    blockers jsonb DEFAULT '[]'::jsonb NOT NULL,
    limitations jsonb DEFAULT '[]'::jsonb NOT NULL,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    evaluated_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    output_contract_hash bytea,
    ready_snapshot jsonb,
    CONSTRAINT ck_readiness_evaluations_evaluation_number CHECK ((evaluation_number > 0)),
    CONSTRAINT ck_readiness_evaluations_evaluation_status CHECK ((evaluation_status = ANY (ARRAY['COMPLETED'::text, 'EVALUATOR_ERROR'::text]))),
    CONSTRAINT ck_readiness_evaluations_gate_outcome CHECK ((gate_outcome = ANY (ARRAY['READY'::text, 'READY_WITH_LIMITATIONS'::text, 'BLOCKED'::text, 'STALE'::text]))),
    CONSTRAINT ck_readiness_evaluations_outcome_matches_status CHECK (((evaluation_status = 'COMPLETED'::text) = ((gate_outcome IS NOT NULL) AND (evaluated_at IS NOT NULL)))),
    CONSTRAINT ck_readiness_evaluations_ready_without_blockers CHECK (((gate_outcome IS DISTINCT FROM 'READY'::text) OR (blockers = '[]'::jsonb))),
    CONSTRAINT ck_readiness_evaluations_snapshot_hash CHECK ((octet_length(snapshot_hash) = 32)),
    CONSTRAINT ck_readiness_output_contract_hash CHECK ((octet_length(output_contract_hash) = 32)),
    CONSTRAINT ck_readiness_ready_snapshot CHECK (((ready_snapshot IS NULL) OR ((NOT (gate_outcome IS DISTINCT FROM 'READY'::text)) AND (evaluation_status = 'COMPLETED'::text) AND (jsonb_typeof(ready_snapshot) = 'object'::text))))
);

ALTER TABLE ONLY execution.readiness_evaluations FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_evaluations OWNER TO ai_res_owner;

CREATE TABLE execution.readiness_event_streams (
    id uuid NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    CONSTRAINT readiness_event_streams_last_event_sequence_check CHECK ((last_event_sequence >= 0)),
    CONSTRAINT readiness_event_streams_row_version_check CHECK ((row_version > 0))
);

ALTER TABLE ONLY execution.readiness_event_streams FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_event_streams OWNER TO ai_res_owner;

CREATE TABLE execution.worker_budget_reservations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    reserved_tokens bigint NOT NULL,
    reserved_cost numeric NOT NULL,
    reserved_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    product_controlled boolean DEFAULT false NOT NULL,
    CONSTRAINT worker_budget_reservations_reserved_cost_check CHECK (((reserved_cost >= (0)::numeric) AND (reserved_cost < 'Infinity'::numeric))),
    CONSTRAINT worker_budget_reservations_reserved_tokens_check CHECK ((reserved_tokens >= 0))
);

ALTER TABLE ONLY execution.worker_budget_reservations FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_budget_reservations OWNER TO ai_res_owner;

CREATE TABLE execution.worker_budget_settlements (
    reservation_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    released boolean NOT NULL,
    actual_tokens bigint NOT NULL,
    actual_cost numeric NOT NULL,
    settled_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_budget_settlements_actual_cost_check CHECK (((actual_cost >= (0)::numeric) AND (actual_cost < 'Infinity'::numeric))),
    CONSTRAINT worker_budget_settlements_actual_tokens_check CHECK ((actual_tokens >= 0)),
    CONSTRAINT worker_budget_settlements_check CHECK (((NOT released) OR ((actual_tokens = 0) AND (actual_cost = (0)::numeric))))
);

ALTER TABLE ONLY execution.worker_budget_settlements FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_budget_settlements OWNER TO ai_res_owner;

CREATE TABLE execution.worker_notice_submission_receipts (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    notice_id uuid NOT NULL,
    key_id text NOT NULL,
    key_hash bytea NOT NULL,
    body_hash bytea NOT NULL,
    CONSTRAINT worker_notice_submission_receipts_body_hash_check CHECK ((octet_length(body_hash) = 32)),
    CONSTRAINT worker_notice_submission_receipts_key_hash_check CHECK ((octet_length(key_hash) = 32)),
    CONSTRAINT worker_notice_submission_receipts_key_id_check CHECK ((key_id ~ '^[A-Za-z0-9._-]{1,32}$'::text))
);

ALTER TABLE ONLY execution.worker_notice_submission_receipts FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_notice_submission_receipts OWNER TO ai_res_owner;

CREATE TABLE execution.worker_result_input_scopes (
    worker_run_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    context_version_id uuid NOT NULL,
    evidence jsonb NOT NULL,
    qa_review_id uuid,
    qa_envelope jsonb,
    worker_envelope jsonb,
    CONSTRAINT ck_worker_admitted_envelope CHECK (((worker_envelope IS NULL) OR (((qa_envelope IS NULL) AND (qa_review_id IS NULL) AND (jsonb_typeof(worker_envelope) = 'object'::text) AND ((worker_envelope ->> 'workerRunId'::text) = (worker_run_id)::text) AND ((worker_envelope ->> 'organizationId'::text) = (organization_id)::text) AND ((worker_envelope ->> 'projectId'::text) = (project_id)::text) AND ((worker_envelope ->> 'contextPackageVersionId'::text) = (context_version_id)::text) AND ((worker_envelope ->> 'runPurpose'::text) = ANY (ARRAY['PRIMARY'::text, 'CONSULTATION'::text, 'DELEGATED_SUBTASK'::text, 'HANDOFF'::text])) AND (COALESCE((worker_envelope -> 'inputRefs'::text), '[]'::jsonb) = evidence)) IS TRUE))),
    CONSTRAINT worker_result_input_scopes_evidence_check CHECK ((jsonb_typeof(evidence) = 'array'::text))
);

ALTER TABLE ONLY execution.worker_result_input_scopes FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_result_input_scopes OWNER TO ai_res_owner;

CREATE TABLE execution.worker_result_submission_receipts (
    worker_run_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    result_id uuid NOT NULL,
    key_id text NOT NULL,
    key_hash bytea NOT NULL,
    body_hash bytea NOT NULL,
    CONSTRAINT worker_result_submission_receipts_body_hash_check CHECK ((octet_length(body_hash) = 32)),
    CONSTRAINT worker_result_submission_receipts_key_hash_check CHECK ((octet_length(key_hash) = 32)),
    CONSTRAINT worker_result_submission_receipts_key_id_check CHECK ((key_id ~ '^[A-Za-z0-9._-]{1,32}$'::text))
);

ALTER TABLE ONLY execution.worker_result_submission_receipts FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_result_submission_receipts OWNER TO ai_res_owner;

CREATE TABLE execution.worker_run_budgets (
    worker_run_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    budget_profile_version text NOT NULL,
    max_total_tokens bigint,
    max_cost numeric,
    currency text,
    established_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_run_budgets_budget_profile_version_check CHECK ((btrim(budget_profile_version) <> ''::text)),
    CONSTRAINT worker_run_budgets_check CHECK (((max_total_tokens IS NOT NULL) OR (max_cost IS NOT NULL))),
    CONSTRAINT worker_run_budgets_check1 CHECK (((max_cost IS NULL) = (currency IS NULL))),
    CONSTRAINT worker_run_budgets_currency_check CHECK ((btrim(currency) <> ''::text)),
    CONSTRAINT worker_run_budgets_max_cost_check CHECK (((max_cost >= (0)::numeric) AND (max_cost < 'Infinity'::numeric))),
    CONSTRAINT worker_run_budgets_max_total_tokens_check CHECK ((max_total_tokens >= 0))
);

ALTER TABLE ONLY execution.worker_run_budgets FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_run_budgets OWNER TO ai_res_owner;

CREATE TABLE execution.worker_run_grants (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    policy_version text NOT NULL,
    scope_snapshot jsonb NOT NULL,
    scope_hash bytea NOT NULL,
    issued_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT worker_run_grants_check CHECK ((scope_hash = sha256(convert_to((scope_snapshot)::text, 'UTF8'::name)))),
    CONSTRAINT worker_run_grants_check1 CHECK ((expires_at > issued_at)),
    CONSTRAINT worker_run_grants_check2 CHECK ((revoked_at >= issued_at)),
    CONSTRAINT worker_run_grants_policy_version_check CHECK (((length(policy_version) >= 1) AND (length(policy_version) <= 128))),
    CONSTRAINT worker_run_grants_scope_snapshot_check CHECK ((((jsonb_typeof(scope_snapshot) = 'object'::text) AND (jsonb_typeof((scope_snapshot -> 'resources'::text)) = 'array'::text) AND (jsonb_typeof((scope_snapshot -> 'actions'::text)) = 'array'::text) AND ((scope_snapshot -> 'actions'::text) <> '[]'::jsonb) AND (jsonb_typeof((scope_snapshot -> 'tools'::text)) = 'array'::text) AND (jsonb_typeof((scope_snapshot -> 'modelProfileId'::text)) = 'string'::text) AND ((scope_snapshot ->> 'modelProfileId'::text) ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'::text) AND (jsonb_typeof((scope_snapshot -> 'classification'::text)) = 'string'::text) AND (btrim((scope_snapshot ->> 'classification'::text)) <> ''::text) AND (jsonb_typeof((scope_snapshot -> 'egressPolicy'::text)) = 'string'::text) AND (btrim((scope_snapshot ->> 'egressPolicy'::text)) <> ''::text) AND (jsonb_typeof((scope_snapshot -> 'budgetProfileVersion'::text)) = 'string'::text) AND (btrim((scope_snapshot ->> 'budgetProfileVersion'::text)) <> ''::text)) IS TRUE))
);

ALTER TABLE ONLY execution.worker_run_grants FORCE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_run_grants OWNER TO ai_res_owner;

CREATE TABLE governance.approvals (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    requirement_version_id uuid,
    artifact_version_id uuid,
    baseline_id uuid,
    decision text NOT NULL,
    approver_user_id uuid NOT NULL,
    rationale text,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_approvals_decision CHECK ((decision = ANY (ARRAY['APPROVED'::text, 'REJECTED'::text]))),
    CONSTRAINT ck_approvals_exactly_one_target CHECK ((((((requirement_version_id IS NOT NULL))::integer + ((artifact_version_id IS NOT NULL))::integer) + ((baseline_id IS NOT NULL))::integer) = 1))
);

ALTER TABLE ONLY governance.approvals FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.approvals OWNER TO ai_res_owner;

CREATE TABLE governance.baseline_events (
    event_id uuid NOT NULL,
    baseline_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_baseline_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_baseline_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_baseline_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_baseline_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY governance.baseline_events FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.baseline_events OWNER TO ai_res_owner;

CREATE TABLE governance.baseline_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    baseline_id uuid NOT NULL,
    requirement_version_id uuid,
    artifact_version_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_baseline_items_exactly_one_target CHECK (((requirement_version_id IS NOT NULL) <> (artifact_version_id IS NOT NULL)))
);

ALTER TABLE ONLY governance.baseline_items FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.baseline_items OWNER TO ai_res_owner;

CREATE TABLE governance.baselines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    baseline_number integer NOT NULL,
    name text NOT NULL,
    previous_baseline_id uuid,
    change_request_id uuid,
    item_count integer NOT NULL,
    last_event_sequence bigint DEFAULT 1 NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_baselines_baseline_number CHECK ((baseline_number > 0)),
    CONSTRAINT ck_baselines_change_control CHECK ((((previous_baseline_id IS NULL) = (baseline_number = 1)) AND ((baseline_number = 1) OR (change_request_id IS NOT NULL)))),
    CONSTRAINT ck_baselines_item_count CHECK ((item_count > 0)),
    CONSTRAINT ck_baselines_last_event_sequence CHECK ((last_event_sequence = 1)),
    CONSTRAINT ck_baselines_name CHECK (((length(btrim(name)) >= 1) AND (length(btrim(name)) <= 240)))
);

ALTER TABLE ONLY governance.baselines FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.baselines OWNER TO ai_res_owner;

CREATE TABLE governance.change_request_events (
    event_id uuid NOT NULL,
    change_request_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_change_request_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_change_request_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_change_request_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_change_request_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY governance.change_request_events FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.change_request_events OWNER TO ai_res_owner;

CREATE TABLE governance.change_requests (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    display_number bigint NOT NULL,
    title text NOT NULL,
    rationale text NOT NULL,
    base_baseline_id uuid,
    status text DEFAULT 'DRAFT'::text NOT NULL,
    requested_by uuid NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_change_requests_display_number CHECK ((display_number > 0)),
    CONSTRAINT ck_change_requests_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_change_requests_rationale CHECK ((length(btrim(rationale)) > 0)),
    CONSTRAINT ck_change_requests_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_change_requests_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_change_requests_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY governance.change_requests FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.change_requests OWNER TO ai_res_owner;

CREATE TABLE governance.manager_proposal_decisions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    proposal_version_id uuid NOT NULL,
    content_hash bytea NOT NULL,
    approver_id uuid NOT NULL,
    decision text NOT NULL,
    comment text,
    decided_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT manager_proposal_decisions_comment_check CHECK ((length(comment) <= 20000)),
    CONSTRAINT manager_proposal_decisions_decision_check CHECK ((decision = ANY (ARRAY['APPROVE'::text, 'REJECT'::text, 'REQUEST_CHANGES'::text])))
);

ALTER TABLE ONLY governance.manager_proposal_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.manager_proposal_decisions OWNER TO ai_res_owner;

CREATE TABLE governance.manager_worker_result_decisions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    worker_result_id uuid NOT NULL,
    context_package_version_id uuid NOT NULL,
    qa_review_id uuid,
    expected_worker_run_version bigint NOT NULL,
    input_hash bytea NOT NULL,
    decision jsonb NOT NULL,
    command_hash bytea NOT NULL,
    verification_id uuid NOT NULL,
    verification_status text NOT NULL,
    qa_outcome text,
    human_approval_required boolean NOT NULL,
    escalation_required boolean NOT NULL,
    policy_version text NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT manager_worker_result_decisio_expected_worker_run_version_check CHECK ((expected_worker_run_version > 0)),
    CONSTRAINT manager_worker_result_decisions_check CHECK (((((decision ->> 'decisionId'::text) = (id)::text) AND ((decision ->> 'outcome'::text) = ANY (ARRAY['ACCEPT_FOR_ORCHESTRATION'::text, 'REQUIRE_REWORK'::text, 'ESCALATE'::text]))) IS TRUE)),
    CONSTRAINT manager_worker_result_decisions_command_hash_check CHECK ((octet_length(command_hash) = 32)),
    CONSTRAINT manager_worker_result_decisions_decision_check CHECK ((jsonb_typeof(decision) = 'object'::text)),
    CONSTRAINT manager_worker_result_decisions_input_hash_check CHECK ((octet_length(input_hash) = 32)),
    CONSTRAINT manager_worker_result_decisions_qa_outcome_check CHECK ((qa_outcome = ANY (ARRAY['PASS'::text, 'FAIL'::text, 'NEEDS_CLARIFICATION'::text, 'UNABLE_TO_VERIFY'::text]))),
    CONSTRAINT manager_worker_result_decisions_verification_status_check CHECK ((verification_status = ANY (ARRAY['VERIFIED'::text, 'VERIFIED_WITH_LIMITATIONS'::text, 'DISPUTED'::text, 'UNVERIFIED'::text])))
);

ALTER TABLE ONLY governance.manager_worker_result_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.manager_worker_result_decisions OWNER TO ai_res_owner;

CREATE TABLE governance.plan_version_decisions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    plan_version_id uuid NOT NULL,
    content_hash bytea NOT NULL,
    approver_id uuid NOT NULL,
    decision text NOT NULL,
    approved_items uuid[] NOT NULL,
    comment text,
    decided_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT plan_version_decisions_approved_items_check CHECK ((array_position(approved_items, NULL::uuid) IS NULL)),
    CONSTRAINT plan_version_decisions_check CHECK (((decision = 'APPROVE'::text) = (cardinality(approved_items) > 0))),
    CONSTRAINT plan_version_decisions_decision_check CHECK ((decision = ANY (ARRAY['APPROVE'::text, 'REJECT'::text, 'REQUEST_CHANGES'::text])))
);

ALTER TABLE ONLY governance.plan_version_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.plan_version_decisions OWNER TO ai_res_owner;

CREATE TABLE governance.plan_worker_readiness_decisions (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    id uuid NOT NULL,
    operation_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    plan_item_id uuid NOT NULL,
    ordinal bigint NOT NULL,
    decision jsonb NOT NULL,
    policy_version text NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT plan_worker_readiness_decisions_check CHECK ((((jsonb_typeof(decision) = 'object'::text) AND ((decision ->> 'decisionId'::text) = (id)::text) AND ((decision ->> 'planItemId'::text) = (plan_item_id)::text) AND ((decision ->> 'outcome'::text) = ANY (ARRAY['READY'::text, 'NEEDS_CLARIFICATION'::text, 'NOT_READY'::text]))) IS TRUE))
);

ALTER TABLE ONLY governance.plan_worker_readiness_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.plan_worker_readiness_decisions OWNER TO ai_res_owner;

ALTER TABLE governance.plan_worker_readiness_decisions ALTER COLUMN ordinal ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME governance.plan_worker_readiness_decisions_ordinal_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE governance.reviews (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    requirement_version_id uuid,
    artifact_version_id uuid,
    reviewer_type text NOT NULL,
    reviewer_id uuid NOT NULL,
    outcome text NOT NULL,
    findings jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_reviews_exactly_one_target CHECK (((requirement_version_id IS NOT NULL) <> (artifact_version_id IS NOT NULL))),
    CONSTRAINT ck_reviews_findings CHECK ((jsonb_typeof(findings) = 'array'::text)),
    CONSTRAINT ck_reviews_outcome CHECK ((outcome = ANY (ARRAY['NO_FINDINGS'::text, 'FINDINGS'::text, 'BLOCKING_FINDINGS'::text]))),
    CONSTRAINT ck_reviews_reviewer_type CHECK ((reviewer_type = ANY (ARRAY['USER'::text, 'WORKER_RUN'::text])))
);

ALTER TABLE ONLY governance.reviews FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.reviews OWNER TO ai_res_owner;

CREATE TABLE governance.rule_evaluations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    context_version_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    evaluated_at timestamp with time zone NOT NULL,
    engine_version text NOT NULL,
    schema_version text NOT NULL,
    input_snapshot jsonb NOT NULL,
    input_hash bytea NOT NULL,
    result jsonb NOT NULL,
    result_hash bytea NOT NULL,
    previous_evaluation_id uuid,
    CONSTRAINT ck_rule_evaluations_engine CHECK ((engine_version ~ '^[A-Za-z0-9_.-]{1,80}$'::text)),
    CONSTRAINT ck_rule_evaluations_input CHECK ((jsonb_typeof(input_snapshot) = 'object'::text)),
    CONSTRAINT ck_rule_evaluations_input_hash CHECK ((octet_length(input_hash) = 32)),
    CONSTRAINT ck_rule_evaluations_not_self CHECK ((previous_evaluation_id IS DISTINCT FROM id)),
    CONSTRAINT ck_rule_evaluations_result CHECK ((jsonb_typeof(result) = 'object'::text)),
    CONSTRAINT ck_rule_evaluations_result_hash CHECK ((octet_length(result_hash) = 32)),
    CONSTRAINT ck_rule_evaluations_schema CHECK ((schema_version ~ '^[A-Za-z0-9_.-]{1,80}$'::text))
);

ALTER TABLE ONLY governance.rule_evaluations FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_evaluations OWNER TO ai_res_owner;

CREATE TABLE governance.rule_exception_revocations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    exception_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    revoked_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY governance.rule_exception_revocations FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_exception_revocations OWNER TO ai_res_owner;

CREATE TABLE governance.rule_exceptions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    target_version_id uuid NOT NULL,
    target_content_hash bytea NOT NULL,
    target_effect_hash bytea NOT NULL,
    permission_version_id uuid NOT NULL,
    object_type text NOT NULL,
    object_id uuid NOT NULL,
    operation text NOT NULL,
    approved_by uuid NOT NULL,
    approved_at timestamp with time zone NOT NULL,
    valid_from timestamp with time zone NOT NULL,
    valid_to timestamp with time zone NOT NULL,
    reason_code text NOT NULL,
    risk_refs uuid[] NOT NULL,
    compensation_refs uuid[] NOT NULL,
    snapshot jsonb NOT NULL,
    snapshot_hash bytea NOT NULL,
    CONSTRAINT ck_rule_exceptions_compensation CHECK (((cardinality(compensation_refs) > 0) AND (array_position(compensation_refs, NULL::uuid) IS NULL))),
    CONSTRAINT ck_rule_exceptions_content_hash CHECK ((octet_length(target_content_hash) = 32)),
    CONSTRAINT ck_rule_exceptions_effect_hash CHECK ((octet_length(target_effect_hash) = 32)),
    CONSTRAINT ck_rule_exceptions_finite_validity CHECK ((isfinite(valid_from) AND isfinite(valid_to) AND (valid_to > valid_from) AND (approved_at <= valid_from))),
    CONSTRAINT ck_rule_exceptions_object_type CHECK ((object_type ~ '^[A-Za-z][A-Za-z0-9_.:-]{0,127}$'::text)),
    CONSTRAINT ck_rule_exceptions_operation CHECK ((operation ~ '^[A-Za-z][A-Za-z0-9_.:-]{0,127}$'::text)),
    CONSTRAINT ck_rule_exceptions_reason CHECK ((reason_code ~ '^[A-Za-z][A-Za-z0-9_.:-]{0,127}$'::text)),
    CONSTRAINT ck_rule_exceptions_risks CHECK (((cardinality(risk_refs) > 0) AND (array_position(risk_refs, NULL::uuid) IS NULL))),
    CONSTRAINT ck_rule_exceptions_snapshot CHECK ((jsonb_typeof(snapshot) = 'object'::text)),
    CONSTRAINT ck_rule_exceptions_snapshot_hash CHECK ((octet_length(snapshot_hash) = 32))
);

ALTER TABLE ONLY governance.rule_exceptions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_exceptions OWNER TO ai_res_owner;

CREATE TABLE governance.rule_runtime_controls (
    id uuid NOT NULL,
    rule_version_id uuid NOT NULL,
    level text NOT NULL,
    organization_id uuid,
    project_id uuid,
    sequence bigint NOT NULL,
    action text NOT NULL,
    actor_id uuid NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_rule_controls_action CHECK ((action = ANY (ARRAY['PUBLISH'::text, 'SUSPEND'::text, 'RESUME'::text, 'RETIRE'::text]))),
    CONSTRAINT ck_rule_controls_level CHECK ((level = ANY (ARRAY['SYSTEM'::text, 'ORGANIZATION'::text, 'PROJECT'::text]))),
    CONSTRAINT ck_rule_controls_scope CHECK ((((level = 'SYSTEM'::text) AND (organization_id IS NULL) AND (project_id IS NULL)) OR ((level = 'ORGANIZATION'::text) AND (organization_id IS NOT NULL) AND (project_id IS NULL)) OR ((level = 'PROJECT'::text) AND (organization_id IS NOT NULL) AND (project_id IS NOT NULL)))),
    CONSTRAINT ck_rule_controls_sequence CHECK ((sequence > 0))
);

ALTER TABLE ONLY governance.rule_runtime_controls FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_runtime_controls OWNER TO ai_res_owner;

CREATE TABLE governance.rule_validation_reports (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid,
    proposal_version_id uuid NOT NULL,
    proposal_hash bytea NOT NULL,
    basis_hash bytea NOT NULL,
    basis jsonb NOT NULL,
    result jsonb NOT NULL,
    result_hash bytea NOT NULL,
    actor_id uuid NOT NULL,
    evaluated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_rule_validation_basis CHECK ((jsonb_typeof(basis) = 'object'::text)),
    CONSTRAINT ck_rule_validation_basis_hash CHECK ((octet_length(basis_hash) = 32)),
    CONSTRAINT ck_rule_validation_proposal_hash CHECK ((octet_length(proposal_hash) = 32)),
    CONSTRAINT ck_rule_validation_result CHECK ((jsonb_typeof(result) = 'object'::text)),
    CONSTRAINT ck_rule_validation_result_hash CHECK ((octet_length(result_hash) = 32))
);

ALTER TABLE ONLY governance.rule_validation_reports FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_validation_reports OWNER TO ai_res_owner;

CREATE TABLE governance.rule_versions (
    id uuid NOT NULL,
    rule_id uuid NOT NULL,
    level text NOT NULL,
    organization_id uuid,
    project_id uuid,
    version_number integer NOT NULL,
    condition jsonb NOT NULL,
    action jsonb NOT NULL,
    applicability jsonb DEFAULT '{}'::jsonb NOT NULL,
    rationale text,
    author_type text NOT NULL,
    author_id uuid,
    status text DEFAULT 'DRAFT'::text NOT NULL,
    approver_user_id uuid,
    approved_at timestamp with time zone,
    valid_from timestamp with time zone,
    valid_to timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_rule_versions_action CHECK ((jsonb_typeof(action) = 'object'::text)),
    CONSTRAINT ck_rule_versions_applicability CHECK ((jsonb_typeof(applicability) = 'object'::text)),
    CONSTRAINT ck_rule_versions_approved_facts CHECK (((status = ANY (ARRAY['APPROVED'::text, 'RETIRED'::text])) <= ((approver_user_id IS NOT NULL) AND (approved_at IS NOT NULL) AND (valid_from IS NOT NULL)))),
    CONSTRAINT ck_rule_versions_author_type CHECK ((author_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'WORKER_RUN'::text, 'IMPORT'::text]))),
    CONSTRAINT ck_rule_versions_condition CHECK ((jsonb_typeof(condition) = 'object'::text)),
    CONSTRAINT ck_rule_versions_level_scope CHECK ((((level = 'SYSTEM'::text) AND (organization_id IS NULL) AND (project_id IS NULL)) OR ((level = 'ORGANIZATION'::text) AND (organization_id IS NOT NULL) AND (project_id IS NULL)) OR ((level = 'PROJECT'::text) AND (organization_id IS NOT NULL) AND (project_id IS NOT NULL)))),
    CONSTRAINT ck_rule_versions_status CHECK ((status = ANY (ARRAY['DRAFT'::text, 'PROPOSED'::text, 'APPROVED'::text, 'REJECTED'::text, 'RETIRED'::text]))),
    CONSTRAINT ck_rule_versions_validity CHECK (((valid_to IS NULL) OR (valid_from IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT ck_rule_versions_version_number CHECK ((version_number > 0))
);

ALTER TABLE ONLY governance.rule_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_versions OWNER TO ai_res_owner;

CREATE TABLE governance.rules (
    id uuid NOT NULL,
    level text NOT NULL,
    organization_id uuid,
    project_id uuid,
    rule_key text NOT NULL,
    title text NOT NULL,
    applies_to_object_type text,
    created_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_version_number integer DEFAULT 0 NOT NULL,
    CONSTRAINT ck_rules_applies_to_object_type CHECK ((applies_to_object_type ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_rules_last_version_number CHECK ((last_version_number >= 0)),
    CONSTRAINT ck_rules_level CHECK ((level = ANY (ARRAY['SYSTEM'::text, 'ORGANIZATION'::text, 'PROJECT'::text]))),
    CONSTRAINT ck_rules_level_scope CHECK ((((level = 'SYSTEM'::text) AND (organization_id IS NULL) AND (project_id IS NULL)) OR ((level = 'ORGANIZATION'::text) AND (organization_id IS NOT NULL) AND (project_id IS NULL)) OR ((level = 'PROJECT'::text) AND (organization_id IS NOT NULL) AND (project_id IS NOT NULL)))),
    CONSTRAINT ck_rules_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_rules_rule_key CHECK ((rule_key ~ '^[A-Za-z][A-Za-z0-9_.-]{0,99}$'::text)),
    CONSTRAINT ck_rules_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY governance.rules FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.rules OWNER TO ai_res_owner;

CREATE TABLE governance.worker_manager_rework_reviews (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    source_result_id uuid NOT NULL,
    context_package_version_id uuid NOT NULL,
    verification_id uuid NOT NULL,
    manager_id uuid NOT NULL,
    reason_codes jsonb NOT NULL,
    correlation_id uuid NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_manager_rework_reviews_reason_codes_check CHECK ((jsonb_typeof(reason_codes) = 'array'::text))
);

ALTER TABLE ONLY governance.worker_manager_rework_reviews FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_manager_rework_reviews OWNER TO ai_res_owner;

CREATE TABLE governance.worker_result_reviews (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    source_result_id uuid NOT NULL,
    reviewer_worker_run_id uuid NOT NULL,
    visible_result_reason text,
    requested_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_result_reviews_check CHECK ((source_worker_run_id <> reviewer_worker_run_id)),
    CONSTRAINT worker_result_reviews_visible_result_reason_check CHECK (((length(btrim(visible_result_reason)) >= 1) AND (length(btrim(visible_result_reason)) <= 1000)))
);

ALTER TABLE ONLY governance.worker_result_reviews FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_result_reviews OWNER TO ai_res_owner;

CREATE TABLE governance.worker_result_verifications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    source_result_id uuid NOT NULL,
    review_id uuid,
    verification_mode text NOT NULL,
    risk_tier text NOT NULL,
    verification_status text NOT NULL,
    qa_outcome text,
    human_approval_required boolean NOT NULL,
    escalation_required boolean NOT NULL,
    input_hash bytea NOT NULL,
    evidence_snapshot jsonb NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_result_verifications_check CHECK ((human_approval_required = (verification_mode = 'HUMAN'::text))),
    CONSTRAINT worker_result_verifications_check1 CHECK (((review_id IS NOT NULL) OR (qa_outcome IS NULL))),
    CONSTRAINT worker_result_verifications_check2 CHECK (((verification_status <> ALL (ARRAY['VERIFIED'::text, 'VERIFIED_WITH_LIMITATIONS'::text])) OR ((NOT human_approval_required) AND (NOT escalation_required) AND (((verification_mode = 'STANDARD'::text) AND (risk_tier = ANY (ARRAY['LOW'::text, 'MEDIUM'::text])) AND (review_id IS NULL)) OR (((review_id IS NOT NULL) AND (qa_outcome = 'PASS'::text)) IS TRUE))))),
    CONSTRAINT worker_result_verifications_evidence_snapshot_check CHECK ((jsonb_typeof(evidence_snapshot) = 'object'::text)),
    CONSTRAINT worker_result_verifications_input_hash_check CHECK ((octet_length(input_hash) = 32)),
    CONSTRAINT worker_result_verifications_qa_outcome_check CHECK ((qa_outcome = ANY (ARRAY['PASS'::text, 'FAIL'::text, 'NEEDS_CLARIFICATION'::text, 'UNABLE_TO_VERIFY'::text]))),
    CONSTRAINT worker_result_verifications_risk_tier_check CHECK ((risk_tier = ANY (ARRAY['UNKNOWN'::text, 'LOW'::text, 'MEDIUM'::text, 'HIGH'::text, 'CRITICAL'::text]))),
    CONSTRAINT worker_result_verifications_verification_mode_check CHECK ((verification_mode = ANY (ARRAY['STANDARD'::text, 'ELEVATED'::text, 'CRITICAL'::text, 'HUMAN'::text]))),
    CONSTRAINT worker_result_verifications_verification_status_check CHECK ((verification_status = ANY (ARRAY['VERIFIED'::text, 'VERIFIED_WITH_LIMITATIONS'::text, 'DISPUTED'::text, 'UNVERIFIED'::text])))
);

ALTER TABLE ONLY governance.worker_result_verifications FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_result_verifications OWNER TO ai_res_owner;

CREATE TABLE governance.worker_review_disclosures (
    review_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    reviewer_worker_run_id uuid NOT NULL,
    disclosed_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

ALTER TABLE ONLY governance.worker_review_disclosures FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_review_disclosures OWNER TO ai_res_owner;

CREATE TABLE governance.worker_review_findings (
    review_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    reviewer_worker_run_id uuid NOT NULL,
    reviewer_result_id uuid NOT NULL,
    readiness_evaluation_id uuid NOT NULL,
    outcome text NOT NULL,
    evidence_refs uuid[] NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_review_findings_evidence_refs_check CHECK (((cardinality(evidence_refs) > 0) AND (array_position(evidence_refs, NULL::uuid) IS NULL))),
    CONSTRAINT worker_review_findings_outcome_check CHECK ((outcome = ANY (ARRAY['PASS'::text, 'FAIL'::text, 'NEEDS_CLARIFICATION'::text, 'UNABLE_TO_VERIFY'::text])))
);

ALTER TABLE ONLY governance.worker_review_findings FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_review_findings OWNER TO ai_res_owner;

CREATE TABLE governance.worker_verification_plans (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_worker_run_id uuid NOT NULL,
    source_task_id uuid NOT NULL,
    source_context_version_id uuid NOT NULL,
    qa_definition_version_id uuid NOT NULL,
    qa_context_version_id uuid NOT NULL,
    model_profile_id uuid NOT NULL,
    acceptance_policy_hash bytea NOT NULL,
    criteria_hash bytea NOT NULL,
    verification_mode text NOT NULL,
    risk_tier text NOT NULL,
    independent_qa_required boolean NOT NULL,
    configuration jsonb NOT NULL,
    plan_hash bytea NOT NULL,
    correlation_id uuid NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_verification_plans_acceptance_policy_hash_check CHECK ((octet_length(acceptance_policy_hash) = 32)),
    CONSTRAINT worker_verification_plans_check CHECK ((source_context_version_id <> qa_context_version_id)),
    CONSTRAINT worker_verification_plans_configuration_check CHECK ((jsonb_typeof(configuration) = 'object'::text)),
    CONSTRAINT worker_verification_plans_criteria_hash_check CHECK ((octet_length(criteria_hash) = 32)),
    CONSTRAINT worker_verification_plans_independent_qa_required_check CHECK (independent_qa_required),
    CONSTRAINT worker_verification_plans_plan_hash_check CHECK ((octet_length(plan_hash) = 32)),
    CONSTRAINT worker_verification_plans_risk_tier_check CHECK ((risk_tier = 'UNKNOWN'::text)),
    CONSTRAINT worker_verification_plans_verification_mode_check CHECK ((verification_mode = ANY (ARRAY['ELEVATED'::text, 'CRITICAL'::text])))
);

ALTER TABLE ONLY governance.worker_verification_plans FORCE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_verification_plans OWNER TO ai_res_owner;

CREATE TABLE iam.credentials (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    kind text NOT NULL,
    password_hash text NOT NULL,
    password_changed_at timestamp with time zone DEFAULT now() NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_credentials_argon2id CHECK (((password_hash ~~ '$argon2id$%'::text) AND (length(password_hash) <= 512))),
    CONSTRAINT ck_credentials_kind CHECK ((kind = 'PASSWORD'::text)),
    CONSTRAINT ck_credentials_row_version CHECK ((row_version > 0))
);

ALTER TABLE ONLY iam.credentials FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.credentials OWNER TO ai_res_owner;

CREATE TABLE iam.mfa_factors (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    factor_type text NOT NULL,
    secret_ciphertext bytea NOT NULL,
    status text DEFAULT 'PENDING'::text NOT NULL,
    confirmed_at timestamp with time zone,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_step bigint,
    CONSTRAINT ck_mfa_factors_factor_type CHECK ((factor_type = 'TOTP'::text)),
    CONSTRAINT ck_mfa_factors_last_used_step CHECK (((last_used_step IS NULL) OR (last_used_step >= 0))),
    CONSTRAINT ck_mfa_factors_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_mfa_factors_secret CHECK ((octet_length(secret_ciphertext) > 0)),
    CONSTRAINT ck_mfa_factors_status CHECK ((status = ANY (ARRAY['PENDING'::text, 'ACTIVE'::text, 'REVOKED'::text])))
);

ALTER TABLE ONLY iam.mfa_factors FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.mfa_factors OWNER TO ai_res_owner;

CREATE TABLE iam.mfa_recovery_codes (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    code_digest bytea NOT NULL,
    used_at timestamp with time zone,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_mfa_recovery_codes_digest CHECK ((octet_length(code_digest) = 32)),
    CONSTRAINT ck_mfa_recovery_codes_row_version CHECK ((row_version > 0))
);

ALTER TABLE ONLY iam.mfa_recovery_codes FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.mfa_recovery_codes OWNER TO ai_res_owner;

CREATE TABLE iam.roles (
    code text NOT NULL,
    org_level boolean NOT NULL,
    project_level boolean NOT NULL,
    CONSTRAINT ck_roles_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_roles_level CHECK ((org_level OR project_level))
);

ALTER TABLE iam.roles OWNER TO ai_res_owner;

CREATE TABLE iam.service_identities (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    service_kind text NOT NULL,
    name text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_service_identities_kind CHECK ((service_kind = ANY (ARRAY['API'::text, 'MANAGER_RUNTIME'::text, 'WORKER_RUNTIME'::text, 'TEMPORAL_ACTIVITY'::text, 'CONNECTOR'::text, 'LLM_GATEWAY'::text]))),
    CONSTRAINT ck_service_identities_name CHECK (((length(btrim(name)) >= 1) AND (length(btrim(name)) <= 200))),
    CONSTRAINT ck_service_identities_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_service_identities_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'DISABLED'::text])))
);

ALTER TABLE ONLY iam.service_identities FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.service_identities OWNER TO ai_res_owner;

CREATE TABLE iam.sessions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    session_digest bytea NOT NULL,
    csrf_digest bytea NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    idle_expires_at timestamp with time zone NOT NULL,
    absolute_expires_at timestamp with time zone NOT NULL,
    mfa_verified_at timestamp with time zone,
    revoked_at timestamp with time zone,
    revoked_reason text,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_sessions_csrf_digest CHECK ((octet_length(csrf_digest) = 32)),
    CONSTRAINT ck_sessions_idle_within_absolute CHECK ((idle_expires_at <= absolute_expires_at)),
    CONSTRAINT ck_sessions_revocation CHECK (((revoked_at IS NULL) = (revoked_reason IS NULL))),
    CONSTRAINT ck_sessions_revoked_reason CHECK (((revoked_reason IS NULL) OR (length(revoked_reason) <= 100))),
    CONSTRAINT ck_sessions_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_sessions_session_digest CHECK ((octet_length(session_digest) = 32))
);

ALTER TABLE ONLY iam.sessions FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.sessions OWNER TO ai_res_owner;

CREATE TABLE iam.users (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    email text NOT NULL,
    email_normalized text NOT NULL,
    display_name text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_users_display_name CHECK (((length(btrim(display_name)) >= 1) AND (length(btrim(display_name)) <= 200))),
    CONSTRAINT ck_users_email CHECK (((length(email) >= 3) AND (length(email) <= 320))),
    CONSTRAINT ck_users_email_normalized CHECK ((email_normalized = lower(btrim(email_normalized)))),
    CONSTRAINT ck_users_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_users_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'DISABLED'::text])))
);

ALTER TABLE ONLY iam.users FORCE ROW LEVEL SECURITY;

ALTER TABLE iam.users OWNER TO ai_res_owner;

CREATE TABLE knowledge.extraction_records (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_version_id uuid NOT NULL,
    pipeline_name text NOT NULL,
    pipeline_version text NOT NULL,
    parser_version text NOT NULL,
    attempt integer DEFAULT 1 NOT NULL,
    status text DEFAULT 'STARTED'::text NOT NULL,
    tool_ref text,
    input_version_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    error_code text,
    operation_id uuid,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    created_by uuid,
    CONSTRAINT ck_extraction_records_attempt CHECK ((attempt > 0)),
    CONSTRAINT ck_extraction_records_completed_iff_finished CHECK (((status = 'STARTED'::text) = (completed_at IS NULL))),
    CONSTRAINT ck_extraction_records_error_code CHECK ((error_code ~ '^[A-Z][A-Z0-9_]{0,63}$'::text)),
    CONSTRAINT ck_extraction_records_failed_has_code CHECK (((status <> 'FAILED'::text) OR (error_code IS NOT NULL))),
    CONSTRAINT ck_extraction_records_input_version_refs CHECK ((jsonb_typeof(input_version_refs) = 'array'::text)),
    CONSTRAINT ck_extraction_records_parser_version CHECK (((length(parser_version) >= 1) AND (length(parser_version) <= 100))),
    CONSTRAINT ck_extraction_records_pipeline_name CHECK (((length(pipeline_name) >= 1) AND (length(pipeline_name) <= 100))),
    CONSTRAINT ck_extraction_records_pipeline_version CHECK (((length(pipeline_version) >= 1) AND (length(pipeline_version) <= 100))),
    CONSTRAINT ck_extraction_records_status CHECK ((status = ANY (ARRAY['STARTED'::text, 'SUCCEEDED'::text, 'PARTIAL'::text, 'FAILED'::text])))
);

ALTER TABLE ONLY knowledge.extraction_records FORCE ROW LEVEL SECURITY;

ALTER TABLE knowledge.extraction_records OWNER TO ai_res_owner;

CREATE TABLE operations.operation_events (
    event_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_operation_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_operation_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_operation_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_operation_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY operations.operation_events FORCE ROW LEVEL SECURITY;

ALTER TABLE operations.operation_events OWNER TO ai_res_owner;

CREATE TABLE operations.operation_types (
    code text NOT NULL,
    CONSTRAINT ck_operation_types_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE operations.operation_types OWNER TO ai_res_owner;

CREATE TABLE operations.operations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    parent_operation_id uuid,
    operation_type text NOT NULL,
    status text NOT NULL,
    initiator_type text NOT NULL,
    initiator_id uuid,
    idempotency_scope text NOT NULL,
    request_fingerprint bytea NOT NULL,
    completion_policy_version text NOT NULL,
    completion_policy_snapshot jsonb NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    workflow_id text,
    workflow_run_id text,
    progress_version bigint DEFAULT 0 NOT NULL,
    progress_snapshot jsonb DEFAULT '{}'::jsonb NOT NULL,
    result_ref jsonb,
    problem_ref jsonb,
    cancel_requested_at timestamp with time zone,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_operations_completed_iff_terminal CHECK (((status = ANY (ARRAY['SUCCEEDED'::text, 'PARTIALLY_SUCCEEDED'::text, 'FAILED'::text, 'CANCELLED'::text])) = (completed_at IS NOT NULL))),
    CONSTRAINT ck_operations_initiator_type CHECK ((initiator_type = ANY (ARRAY['USER'::text, 'SYSTEM'::text, 'MANAGER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_operations_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_operations_parent_not_self CHECK (((parent_operation_id IS NULL) OR (parent_operation_id <> id))),
    CONSTRAINT ck_operations_progress_version CHECK ((progress_version >= 0)),
    CONSTRAINT ck_operations_request_fingerprint CHECK ((octet_length(request_fingerprint) = 32)),
    CONSTRAINT ck_operations_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_operations_status CHECK ((status = ANY (ARRAY['ACCEPTED'::text, 'QUEUED'::text, 'RUNNING'::text, 'WAITING_FOR_HUMAN'::text, 'WAITING_FOR_DEPENDENCY'::text, 'RETRYING'::text, 'CANCEL_REQUESTED'::text, 'SUCCEEDED'::text, 'PARTIALLY_SUCCEEDED'::text, 'FAILED'::text, 'CANCELLED'::text])))
);

ALTER TABLE ONLY operations.operations FORCE ROW LEVEL SECURITY;

ALTER TABLE operations.operations OWNER TO ai_res_owner;

CREATE TABLE organization.memberships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    role_code text NOT NULL,
    org_level boolean DEFAULT true NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_memberships_org_level CHECK (org_level),
    CONSTRAINT ck_memberships_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_memberships_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'SUSPENDED'::text, 'REVOKED'::text])))
);

ALTER TABLE ONLY organization.memberships FORCE ROW LEVEL SECURITY;

ALTER TABLE organization.memberships OWNER TO ai_res_owner;

CREATE TABLE organization.organizations (
    id uuid NOT NULL,
    name text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_organizations_name CHECK (((length(btrim(name)) >= 1) AND (length(btrim(name)) <= 200))),
    CONSTRAINT ck_organizations_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_organizations_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'ARCHIVED'::text])))
);

ALTER TABLE ONLY organization.organizations FORCE ROW LEVEL SECURITY;

ALTER TABLE organization.organizations OWNER TO ai_res_owner;

CREATE TABLE platform.alembic_version (
    version_num character varying(32) NOT NULL
);

ALTER TABLE platform.alembic_version OWNER TO ai_res_owner;

CREATE TABLE platform.bootstrap_state (
    singleton boolean DEFAULT true NOT NULL,
    organization_id uuid NOT NULL,
    secret_digest bytea NOT NULL,
    consumed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_bootstrap_state_secret_digest CHECK ((octet_length(secret_digest) = 32)),
    CONSTRAINT ck_bootstrap_state_singleton CHECK (singleton)
);

ALTER TABLE ONLY platform.bootstrap_state FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.bootstrap_state OWNER TO ai_res_owner;

CREATE TABLE platform.display_number_counters (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    counter_kind text NOT NULL,
    last_number bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_display_number_counters_counter_kind CHECK ((counter_kind ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_display_number_counters_last_number CHECK ((last_number >= 0))
);

ALTER TABLE ONLY platform.display_number_counters FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.display_number_counters OWNER TO ai_res_owner;

CREATE TABLE platform.idempotency_records (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid,
    scope_type text NOT NULL,
    scope_id uuid NOT NULL,
    key_digest bytea NOT NULL,
    key_id text NOT NULL,
    request_fingerprint bytea NOT NULL,
    resource_type text,
    resource_id uuid,
    status text NOT NULL,
    response_status integer,
    response_body_ref jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT ck_idempotency_records_completed_iff_finished CHECK (((status = 'IN_PROGRESS'::text) = (completed_at IS NULL))),
    CONSTRAINT ck_idempotency_records_key_digest CHECK ((octet_length(key_digest) = 32)),
    CONSTRAINT ck_idempotency_records_key_id CHECK (((length(key_id) >= 1) AND (length(key_id) <= 100))),
    CONSTRAINT ck_idempotency_records_request_fingerprint CHECK ((octet_length(request_fingerprint) = 32)),
    CONSTRAINT ck_idempotency_records_scope_type CHECK ((scope_type ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_idempotency_records_status CHECK ((status = ANY (ARRAY['IN_PROGRESS'::text, 'COMPLETED'::text, 'REJECTED'::text])))
);

ALTER TABLE ONLY platform.idempotency_records FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.idempotency_records OWNER TO ai_res_owner;

CREATE TABLE platform.llm_poc_attempts (
    id uuid NOT NULL,
    account_id uuid NOT NULL,
    sequence integer NOT NULL,
    request_ref text NOT NULL,
    case_ref text NOT NULL,
    body_sha256 bytea NOT NULL,
    payload_bytes integer NOT NULL,
    stream boolean NOT NULL,
    max_output_tokens integer NOT NULL,
    plan_sha256 bytea NOT NULL,
    tariff_sha256 bytea NOT NULL,
    reserved_cost numeric NOT NULL,
    state text DEFAULT 'RESERVED'::text NOT NULL,
    claimed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_lpa_body_hash CHECK ((octet_length(body_sha256) = 32)),
    CONSTRAINT ck_lpa_bytes CHECK (((payload_bytes >= 1) AND (payload_bytes <= 4096))),
    CONSTRAINT ck_lpa_case CHECK ((case_ref = ANY (ARRAY['TEXT'::text, 'JSON'::text, 'TOOL'::text, 'SSE'::text, 'CANCEL'::text, 'TIMEOUT'::text, 'RECHECK'::text]))),
    CONSTRAINT ck_lpa_claim_time CHECK ((((state = 'RESERVED'::text) AND (claimed_at IS NULL)) OR ((state = ANY (ARRAY['CLAIMED'::text, 'SETTLED'::text])) AND (claimed_at IS NOT NULL)))),
    CONSTRAINT ck_lpa_cost CHECK (((reserved_cost > (0)::numeric) AND (reserved_cost < 'Infinity'::numeric))),
    CONSTRAINT ck_lpa_output CHECK (((max_output_tokens >= 1) AND (max_output_tokens <= 256))),
    CONSTRAINT ck_lpa_plan CHECK ((octet_length(plan_sha256) = 32)),
    CONSTRAINT ck_lpa_request CHECK (((request_ref ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'::text) AND (request_ref !~ '[[:space:]]'::text))),
    CONSTRAINT ck_lpa_sequence CHECK (((sequence >= 1) AND (sequence <= 8))),
    CONSTRAINT ck_lpa_state CHECK ((state = ANY (ARRAY['RESERVED'::text, 'CLAIMED'::text, 'SETTLED'::text]))),
    CONSTRAINT ck_lpa_tariff CHECK ((octet_length(tariff_sha256) = 32))
);

ALTER TABLE ONLY platform.llm_poc_attempts FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_attempts OWNER TO ai_res_owner;

CREATE TABLE platform.llm_poc_budget_accounts (
    id uuid NOT NULL,
    authorization_key text NOT NULL,
    currency text NOT NULL,
    max_cost numeric NOT NULL,
    original_spend numeric NOT NULL,
    max_attempts integer NOT NULL,
    input_bound bigint NOT NULL,
    output_bound integer NOT NULL,
    body_bound integer NOT NULL,
    provider text NOT NULL,
    model_id text NOT NULL,
    http_method text NOT NULL,
    upstream_host text NOT NULL,
    upstream_path text NOT NULL,
    plan_sha256 bytea NOT NULL,
    tariff_sha256 bytea NOT NULL,
    input_per_million numeric NOT NULL,
    output_per_million numeric NOT NULL,
    attempt_sequence integer DEFAULT 0 NOT NULL,
    blocked boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_lpba_attempts CHECK (((max_attempts >= 1) AND (max_attempts <= 8))),
    CONSTRAINT ck_lpba_authorization CHECK ((authorization_key = 'FLASH_TECHNICAL_ADMISSION_2026_11_17'::text)),
    CONSTRAINT ck_lpba_body CHECK ((body_bound = 4096)),
    CONSTRAINT ck_lpba_cap CHECK (((max_cost > (0)::numeric) AND (max_cost <= (10)::numeric))),
    CONSTRAINT ck_lpba_currency CHECK ((currency = 'USD'::text)),
    CONSTRAINT ck_lpba_host CHECK ((upstream_host = 'api.deepseek.com'::text)),
    CONSTRAINT ck_lpba_input CHECK ((input_bound = 2000000)),
    CONSTRAINT ck_lpba_input_rate CHECK (((input_per_million >= (0)::numeric) AND (input_per_million < 'Infinity'::numeric))),
    CONSTRAINT ck_lpba_method CHECK ((http_method = 'POST'::text)),
    CONSTRAINT ck_lpba_model CHECK ((model_id = 'deepseek-flash'::text)),
    CONSTRAINT ck_lpba_original CHECK (((original_spend >= (0)::numeric) AND (original_spend <= max_cost))),
    CONSTRAINT ck_lpba_output CHECK ((output_bound = 256)),
    CONSTRAINT ck_lpba_output_rate CHECK (((output_per_million >= (0)::numeric) AND (output_per_million < 'Infinity'::numeric))),
    CONSTRAINT ck_lpba_path CHECK ((upstream_path = '/chat/completions'::text)),
    CONSTRAINT ck_lpba_plan CHECK ((octet_length(plan_sha256) = 32)),
    CONSTRAINT ck_lpba_provider CHECK ((provider = 'deepseek'::text)),
    CONSTRAINT ck_lpba_reservable CHECK (((((((input_bound)::numeric * input_per_million) + ((output_bound)::numeric * output_per_million)) / (1000000)::numeric) > (0)::numeric) AND (((((input_bound)::numeric * input_per_million) + ((output_bound)::numeric * output_per_million)) / (1000000)::numeric) <= max_cost))),
    CONSTRAINT ck_lpba_sequence CHECK (((attempt_sequence >= 0) AND (attempt_sequence <= max_attempts))),
    CONSTRAINT ck_lpba_tariff CHECK ((octet_length(tariff_sha256) = 32))
);

ALTER TABLE ONLY platform.llm_poc_budget_accounts FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_budget_accounts OWNER TO ai_res_owner;

CREATE TABLE platform.llm_poc_budget_audit (
    id uuid NOT NULL,
    account_id uuid NOT NULL,
    attempt_id uuid,
    action text NOT NULL,
    reason_code text NOT NULL,
    writer_role text DEFAULT CURRENT_USER NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_lpau_action CHECK ((action = ANY (ARRAY['RESERVE'::text, 'CLAIM'::text, 'SETTLE'::text, 'DENY'::text, 'BLOCK'::text]))),
    CONSTRAINT ck_lpau_reason CHECK ((reason_code = ANY (ARRAY['RESERVED'::text, 'CLAIMED'::text, 'KNOWN'::text, 'UNKNOWN'::text, 'OVERRUN'::text, 'INVALID_USAGE'::text, 'ACCOUNT_BLOCKED'::text, 'BUDGET_EXHAUSTED'::text, 'ATTEMPTS_EXHAUSTED'::text, 'PENDING'::text, 'BINDING_MISMATCH'::text, 'REQUEST_REUSED'::text, 'BODY_REUSED'::text, 'CLAIM_REPLAY'::text, 'SETTLEMENT_CONFLICT'::text, 'INVALID_STATE'::text])))
);

ALTER TABLE ONLY platform.llm_poc_budget_audit FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_budget_audit OWNER TO ai_res_owner;

CREATE TABLE platform.llm_poc_settlements (
    id uuid NOT NULL,
    account_id uuid NOT NULL,
    attempt_id uuid NOT NULL,
    outcome text NOT NULL,
    reason_code text NOT NULL,
    input_tokens bigint,
    output_tokens bigint,
    provider_request_ref text,
    proof_sha256 bytea NOT NULL,
    charged_cost numeric NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_lps_charge CHECK (((charged_cost >= (0)::numeric) AND (charged_cost < 'Infinity'::numeric))),
    CONSTRAINT ck_lps_input CHECK ((input_tokens >= 0)),
    CONSTRAINT ck_lps_outcome CHECK ((outcome = ANY (ARRAY['KNOWN'::text, 'UNKNOWN'::text, 'OVERRUN'::text, 'INVALID_USAGE'::text]))),
    CONSTRAINT ck_lps_output CHECK ((output_tokens >= 0)),
    CONSTRAINT ck_lps_proof CHECK ((octet_length(proof_sha256) = 32)),
    CONSTRAINT ck_lps_provider_ref CHECK (((provider_request_ref ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'::text) AND (provider_request_ref !~ '[[:space:]]'::text))),
    CONSTRAINT ck_lps_reason CHECK ((reason_code = ANY (ARRAY['USAGE'::text, 'TIMEOUT'::text, 'CANCEL'::text, 'NETWORK'::text, 'PROVIDER_ERROR'::text, 'UNTRUSTED_RESPONSE'::text, 'INVALID_USAGE'::text]))),
    CONSTRAINT ck_lps_shape CHECK (((((outcome = ANY (ARRAY['KNOWN'::text, 'OVERRUN'::text])) AND (input_tokens IS NOT NULL) AND (output_tokens IS NOT NULL) AND (provider_request_ref IS NOT NULL) AND (reason_code = 'USAGE'::text)) OR ((outcome = 'UNKNOWN'::text) AND (input_tokens IS NULL) AND (output_tokens IS NULL) AND (provider_request_ref IS NULL) AND (reason_code = ANY (ARRAY['TIMEOUT'::text, 'CANCEL'::text, 'NETWORK'::text, 'PROVIDER_ERROR'::text, 'UNTRUSTED_RESPONSE'::text]))) OR ((outcome = 'INVALID_USAGE'::text) AND (input_tokens IS NULL) AND (output_tokens IS NULL) AND (provider_request_ref IS NULL) AND (reason_code = 'INVALID_USAGE'::text))) IS TRUE))
);

ALTER TABLE ONLY platform.llm_poc_settlements FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_settlements OWNER TO ai_res_owner;

CREATE TABLE platform.manager_epic_context_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    interaction_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    epic_state jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT manager_epic_context_versions_epic_state_check CHECK ((jsonb_typeof(epic_state) = 'object'::text))
);

ALTER TABLE ONLY platform.manager_epic_context_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.manager_epic_context_versions OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_audit (
    id uuid NOT NULL,
    profile_id uuid NOT NULL,
    call_id uuid NOT NULL,
    event_type text NOT NULL,
    reason_code text NOT NULL,
    writer_role text DEFAULT CURRENT_USER NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_maa_event_reason CHECK ((((event_type = 'BEGIN'::text) AND (reason_code = 'RESERVED'::text)) OR ((event_type = 'VALIDATED'::text) AND (reason_code = 'MATCH'::text)) OR ((event_type = 'BLOCKED'::text) AND (reason_code = ANY (ARRAY['IDENTITY_MISMATCH'::text, 'MALFORMED_OBSERVATION'::text]))) OR ((event_type = 'DISPATCH_CLAIMED'::text) AND (reason_code = 'DISPATCH_CLAIMED'::text)) OR ((event_type = 'NOT_DISPATCHED'::text) AND (reason_code = 'PREFLIGHT_REFUSED'::text)))),
    CONSTRAINT ck_maa_reason CHECK ((reason_code = ANY (ARRAY['RESERVED'::text, 'MATCH'::text, 'IDENTITY_MISMATCH'::text, 'MALFORMED_OBSERVATION'::text, 'DISPATCH_CLAIMED'::text, 'PREFLIGHT_REFUSED'::text]))),
    CONSTRAINT ck_maa_type CHECK ((event_type = ANY (ARRAY['BEGIN'::text, 'VALIDATED'::text, 'BLOCKED'::text, 'DISPATCH_CLAIMED'::text, 'NOT_DISPATCHED'::text])))
);

ALTER TABLE ONLY platform.model_admission_audit FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_audit OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_calls (
    id uuid NOT NULL,
    profile_id uuid NOT NULL,
    generation integer NOT NULL,
    call_sequence bigint NOT NULL,
    request_ref text NOT NULL,
    expected_sha256 bytea NOT NULL,
    status text DEFAULT 'IN_FLIGHT'::text NOT NULL,
    observed_sha256 bytea,
    finalized_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    dispatch_phase text DEFAULT 'LEGACY'::text NOT NULL,
    CONSTRAINT ck_mcall_dispatch_phase CHECK (((dispatch_phase = ANY (ARRAY['LEGACY'::text, 'PREPARED'::text, 'CLAIMED'::text])) AND ((status <> 'NOT_DISPATCHED'::text) OR (dispatch_phase = 'PREPARED'::text)) AND ((dispatch_phase <> 'PREPARED'::text) OR (status = ANY (ARRAY['IN_FLIGHT'::text, 'NOT_DISPATCHED'::text]))))),
    CONSTRAINT ck_mcall_expected CHECK ((octet_length(expected_sha256) = 32)),
    CONSTRAINT ck_mcall_final CHECK ((((status = 'IN_FLIGHT'::text) AND (finalized_at IS NULL) AND (observed_sha256 IS NULL)) OR ((status = 'VALIDATED'::text) AND (finalized_at IS NOT NULL) AND (observed_sha256 IS NOT NULL)) OR ((status = 'BLOCKED'::text) AND (finalized_at IS NOT NULL)) OR ((status = 'NOT_DISPATCHED'::text) AND (finalized_at IS NOT NULL) AND (observed_sha256 IS NULL)))),
    CONSTRAINT ck_mcall_observed CHECK (((observed_sha256 IS NULL) OR (octet_length(observed_sha256) = 32))),
    CONSTRAINT ck_mcall_ref CHECK (((request_ref ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'::text) AND (request_ref !~ '[[:space:]]'::text))),
    CONSTRAINT ck_mcall_sequence CHECK ((call_sequence > 0)),
    CONSTRAINT ck_mcall_status CHECK ((status = ANY (ARRAY['IN_FLIGHT'::text, 'VALIDATED'::text, 'BLOCKED'::text, 'NOT_DISPATCHED'::text])))
);

ALTER TABLE ONLY platform.model_admission_calls FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_calls OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_controls (
    profile_id uuid NOT NULL,
    current_generation integer NOT NULL,
    blocked boolean DEFAULT false NOT NULL,
    call_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_mac_sequence CHECK ((call_sequence >= 0))
);

ALTER TABLE ONLY platform.model_admission_controls FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_controls OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_decisions (
    decision_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    session_id uuid NOT NULL,
    database_login name DEFAULT SESSION_USER NOT NULL,
    action text NOT NULL,
    generation integer NOT NULL,
    command_sha256 text NOT NULL,
    review_sha256 text NOT NULL,
    profile_sha256 text NOT NULL,
    expectation_sha256 text NOT NULL,
    observation_sha256 text NOT NULL,
    policy_version text NOT NULL,
    reason_code text NOT NULL,
    correlation_id uuid NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_mad_action CHECK ((action = ANY (ARRAY['ACCEPT_IDENTITY'::text, 'BLOCK'::text]))),
    CONSTRAINT ck_mad_action_reason CHECK ((((action = 'ACCEPT_IDENTITY'::text) AND (reason_code = 'HUMAN_IDENTITY_ACCEPTED'::text)) OR ((action = 'BLOCK'::text) AND (reason_code = 'HUMAN_BLOCKED'::text)))),
    CONSTRAINT ck_mad_command CHECK ((command_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT ck_mad_expectation CHECK ((expectation_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT ck_mad_generation CHECK ((generation > 0)),
    CONSTRAINT ck_mad_observation CHECK ((observation_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT ck_mad_policy CHECK ((policy_version ~ '^[A-Za-z0-9_.:-]{1,128}$'::text)),
    CONSTRAINT ck_mad_profile CHECK ((profile_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT ck_mad_reason CHECK ((reason_code = ANY (ARRAY['HUMAN_IDENTITY_ACCEPTED'::text, 'HUMAN_BLOCKED'::text]))),
    CONSTRAINT ck_mad_review CHECK ((review_sha256 ~ '^[0-9a-f]{64}$'::text))
);

ALTER TABLE ONLY platform.model_admission_decisions FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_decisions OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_operators (
    database_login name NOT NULL,
    profile_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

ALTER TABLE ONLY platform.model_admission_operators FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_operators OWNER TO ai_res_owner;

CREATE TABLE platform.model_admission_versions (
    profile_id uuid NOT NULL,
    generation integer NOT NULL,
    profile_version integer NOT NULL,
    expectation jsonb NOT NULL,
    expectation_sha256 bytea NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_mav_expectation CHECK ((jsonb_typeof(expectation) = 'object'::text)),
    CONSTRAINT ck_mav_generation CHECK ((generation > 0)),
    CONSTRAINT ck_mav_hash CHECK ((octet_length(expectation_sha256) = 32)),
    CONSTRAINT ck_mav_profile_version CHECK ((profile_version > 0))
);

ALTER TABLE ONLY platform.model_admission_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_versions OWNER TO ai_res_owner;

CREATE TABLE platform.model_profiles (
    id uuid NOT NULL,
    profile_key text NOT NULL,
    profile_version integer NOT NULL,
    provider text NOT NULL,
    provider_model_id text NOT NULL,
    pinned_model_version text,
    capabilities text[] NOT NULL,
    context_window_tokens integer NOT NULL,
    max_output_tokens integer NOT NULL,
    data_classifications text[] NOT NULL,
    allowed_regions text[] NOT NULL,
    egress text NOT NULL,
    cost_currency text,
    cost_input_per_million numeric(20,6),
    cost_output_per_million numeric(20,6),
    rate_limit_rpm integer,
    rate_limit_tpm integer,
    timeout_seconds numeric(8,3) NOT NULL,
    retry_class text NOT NULL,
    fallback_group text,
    evaluation_manifest_ref text,
    status text DEFAULT 'CANDIDATE'::text NOT NULL,
    approved_at timestamp with time zone,
    approved_by uuid,
    deprecated_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    identity_mode text DEFAULT 'IMMUTABLE'::text NOT NULL,
    CONSTRAINT ck_model_profiles_allowed_regions CHECK (((cardinality(allowed_regions) >= 1) AND (array_to_string(allowed_regions, ','::text) ~ '^[a-z0-9][a-z0-9-]{0,31}(,[a-z0-9][a-z0-9-]{0,31})*$'::text))),
    CONSTRAINT ck_model_profiles_approval_recorded CHECK (((status = 'CANDIDATE'::text) OR ((approved_at IS NOT NULL) AND (approved_by IS NOT NULL)))),
    CONSTRAINT ck_model_profiles_capabilities CHECK (((cardinality(capabilities) >= 1) AND (capabilities <@ ARRAY['CHAT'::text, 'STRUCTURED_OUTPUT'::text, 'TOOL_CALLING'::text, 'STREAMING'::text, 'VISION'::text, 'EMBEDDING'::text]))),
    CONSTRAINT ck_model_profiles_context_window_tokens CHECK ((context_window_tokens >= 1)),
    CONSTRAINT ck_model_profiles_cost_currency CHECK ((cost_currency ~ '^[A-Z]{3}$'::text)),
    CONSTRAINT ck_model_profiles_cost_input_per_million CHECK ((cost_input_per_million >= (0)::numeric)),
    CONSTRAINT ck_model_profiles_cost_output_per_million CHECK ((cost_output_per_million >= (0)::numeric)),
    CONSTRAINT ck_model_profiles_cost_rates_complete CHECK ((((cost_currency IS NULL) = (cost_input_per_million IS NULL)) AND ((cost_currency IS NULL) = (cost_output_per_million IS NULL)))),
    CONSTRAINT ck_model_profiles_data_classifications CHECK (((cardinality(data_classifications) >= 1) AND (array_to_string(data_classifications, ','::text) ~ '^[A-Z][A-Z0-9_]{0,31}(,[A-Z][A-Z0-9_]{0,31})*$'::text))),
    CONSTRAINT ck_model_profiles_egress CHECK ((egress = ANY (ARRAY['LOCAL'::text, 'EXTERNAL'::text]))),
    CONSTRAINT ck_model_profiles_evaluation_manifest_ref CHECK (((length(evaluation_manifest_ref) >= 1) AND (length(evaluation_manifest_ref) <= 500))),
    CONSTRAINT ck_model_profiles_fallback_group CHECK ((fallback_group ~ '^[a-z][a-z0-9_.-]{0,63}$'::text)),
    CONSTRAINT ck_model_profiles_identity_binding CHECK (((((identity_mode = 'IMMUTABLE'::text) AND (pinned_model_version IS NOT NULL)) OR ((identity_mode = 'FLASH_OBSERVED'::text) AND (pinned_model_version IS NULL) AND (provider = 'deepseek'::text) AND (provider_model_id = 'deepseek-flash'::text))) IS TRUE)),
    CONSTRAINT ck_model_profiles_identity_mode CHECK ((identity_mode = ANY (ARRAY['IMMUTABLE'::text, 'FLASH_OBSERVED'::text]))),
    CONSTRAINT ck_model_profiles_max_output_tokens CHECK (((max_output_tokens >= 1) AND (max_output_tokens <= context_window_tokens))),
    CONSTRAINT ck_model_profiles_pinned_model_version CHECK ((((length(btrim(pinned_model_version)) >= 1) AND (length(btrim(pinned_model_version)) <= 100)) AND (lower(btrim(pinned_model_version)) <> ALL (ARRAY['latest'::text, 'stable'::text, 'default'::text, 'current'::text, 'newest'::text])))),
    CONSTRAINT ck_model_profiles_profile_key CHECK ((profile_key ~ '^[a-z][a-z0-9_.-]{0,63}$'::text)),
    CONSTRAINT ck_model_profiles_profile_version CHECK ((profile_version >= 1)),
    CONSTRAINT ck_model_profiles_provider CHECK (((length(provider) >= 1) AND (length(provider) <= 64))),
    CONSTRAINT ck_model_profiles_provider_model_id CHECK (((length(provider_model_id) >= 1) AND (length(provider_model_id) <= 200))),
    CONSTRAINT ck_model_profiles_rate_limit_rpm CHECK ((rate_limit_rpm >= 1)),
    CONSTRAINT ck_model_profiles_rate_limit_tpm CHECK ((rate_limit_tpm >= 1)),
    CONSTRAINT ck_model_profiles_retry_class CHECK ((retry_class = ANY (ARRAY['NONE'::text, 'BOUNDED'::text]))),
    CONSTRAINT ck_model_profiles_status CHECK ((status = ANY (ARRAY['CANDIDATE'::text, 'APPROVED'::text, 'DEPRECATED'::text, 'RETIRED'::text]))),
    CONSTRAINT ck_model_profiles_timeout_seconds CHECK ((timeout_seconds > (0)::numeric))
);

ALTER TABLE platform.model_profiles OWNER TO ai_res_owner;

CREATE TABLE platform.operation_execution_assignments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    workflow_id text NOT NULL,
    workflow_type text NOT NULL,
    namespace text NOT NULL,
    task_queue text NOT NULL,
    workflow_contract_version integer NOT NULL,
    input_digest bytea NOT NULL,
    correlation_id uuid NOT NULL,
    allowed_actions text[] NOT NULL,
    workflow_run_id uuid,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    revoked_at timestamp with time zone,
    start_admitted boolean DEFAULT false NOT NULL,
    CONSTRAINT ck_operation_assignment_actions CHECK (((cardinality(allowed_actions) > 0) AND (array_position(allowed_actions, NULL::text) IS NULL) AND
CASE workflow_type
    WHEN 'ManagerIntakeWorkflow'::text THEN (allowed_actions <@ ARRAY['operation.acknowledge_start'::text, 'operation.record_failure'::text, 'operation.confirm_cancellation'::text, 'manager.read_input'::text, 'manager.record_draft'::text])
    WHEN 'PlanExecutionWorkflow'::text THEN ((allowed_actions <@ ARRAY['operation.acknowledge_start'::text, 'operation.record_failure'::text, 'operation.confirm_cancellation'::text, 'plan.materialize_tasks'::text, 'plan.read_worker_dispatch'::text, 'manager.read_coordination_request'::text, 'manager.record_coordination_decision'::text, 'plan.record_worker_readiness'::text, 'manager.read_worker_result_review'::text, 'manager.record_worker_result_review'::text, 'manager.read_worker_result_receipt'::text]) AND ((workflow_contract_version = 2) OR (NOT (allowed_actions && ARRAY['plan.read_worker_dispatch'::text, 'manager.read_coordination_request'::text, 'manager.record_coordination_decision'::text, 'plan.record_worker_readiness'::text, 'manager.read_worker_result_review'::text, 'manager.record_worker_result_review'::text, 'manager.read_worker_result_receipt'::text]))))
    ELSE (allowed_actions <@ ARRAY['operation.acknowledge_start'::text, 'operation.record_failure'::text, 'operation.confirm_cancellation'::text])
END)),
    CONSTRAINT ck_operation_assignment_digest CHECK ((octet_length(input_digest) = 32)),
    CONSTRAINT ck_operation_assignment_workflow_id CHECK ((workflow_id = ('operation-'::text || (operation_id)::text))),
    CONSTRAINT ck_operation_assignment_workflow_major CHECK (((((workflow_type = 'ManagerIntakeWorkflow'::text) AND (workflow_contract_version = 1)) OR ((workflow_type = 'PlanExecutionWorkflow'::text) AND (workflow_contract_version = 1))) OR ((workflow_type = 'PlanExecutionWorkflow'::text) AND (workflow_contract_version = 2))))
);

ALTER TABLE ONLY platform.operation_execution_assignments FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.operation_execution_assignments OWNER TO ai_res_owner;

CREATE TABLE platform.plan_coordination_deliveries (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    event_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    acknowledged_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

ALTER TABLE ONLY platform.plan_coordination_deliveries FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.plan_coordination_deliveries OWNER TO ai_res_owner;

CREATE TABLE platform.plan_dispatch_wakes (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    dispatch_id uuid NOT NULL,
    invalidate boolean NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    delivered_at timestamp with time zone
);

ALTER TABLE ONLY platform.plan_dispatch_wakes FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.plan_dispatch_wakes OWNER TO ai_res_owner;

CREATE TABLE platform.platform_auth_events (
    id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    reason text NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    action text,
    CONSTRAINT ck_platform_auth_reason CHECK (((((reason = ANY (ARRAY['INVALID_CREDENTIAL'::text, 'EXPIRED_OR_REPLAY'::text, 'ASSIGNMENT_DENIED'::text, 'INVALID_REQUEST'::text])) AND (action IS NULL)) OR ((reason = 'AUTHORIZED'::text) AND (action = ANY (ARRAY['AUTHORIZE_START'::text, 'REGISTER_TASK'::text, 'CHECK_TASK'::text, 'AUTHORIZE_RECONCILIATION_DESCRIBE'::text, 'AUTHORIZE_BOUND_STATUS'::text, 'AUTHORIZE_BOUND_CANCEL'::text, 'AUTHORIZE_WORKER_SCHEDULE'::text, 'REGISTER_WORKER_ACTIVITY'::text, 'CHECK_WORKER_ACTIVITY_REPLY'::text, 'AUTHORIZE_PLAN_DISPATCH_WAKE'::text, 'AUTHORIZE_PLAN_COORDINATION_NOTICE'::text]))) OR ((action = 'AUTHORIZE_ASSIGNED_DELIVERY'::text) AND (reason = ANY (ARRAY['AUTHORIZED'::text, 'EXPIRED_OR_REPLAY'::text, 'ASSIGNMENT_DENIED'::text])))) IS TRUE))
);

ALTER TABLE ONLY platform.platform_auth_events FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.platform_auth_events OWNER TO ai_res_owner;

CREATE TABLE platform.platform_request_nonces (
    issuer text NOT NULL,
    nonce uuid NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    recorded_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT ck_platform_nonce_issuer CHECK ((issuer = ANY (ARRAY['MANAGER_RUNTIME'::text, 'TEMPORAL_AUTH_CONTROL'::text, 'OUTBOX_DISPATCHER'::text, 'WORKER_RUNTIME'::text])))
);

ALTER TABLE ONLY platform.platform_request_nonces FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.platform_request_nonces OWNER TO ai_res_owner;

CREATE TABLE platform.task_issuance_receipts (
    token_digest bytea NOT NULL,
    principal text NOT NULL,
    namespace text NOT NULL,
    queue text NOT NULL,
    task_kind text NOT NULL,
    operation_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT task_issuance_receipts_check CHECK ((((principal = 'MANAGER_RUNTIME'::text) AND (queue = 'ai-res-manager'::text) AND (task_kind = ANY (ARRAY['WORKFLOW'::text, 'ACTIVITY'::text]))) OR ((principal = 'WORKER_RUNTIME'::text) AND (queue = 'ai-res-workers'::text) AND (task_kind = 'ACTIVITY'::text)))),
    CONSTRAINT task_issuance_receipts_namespace_check CHECK ((namespace ~ '^[a-z0-9][a-z0-9-]{0,62}$'::text)),
    CONSTRAINT task_issuance_receipts_token_digest_check CHECK ((octet_length(token_digest) = 32))
);

ALTER TABLE ONLY platform.task_issuance_receipts FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.task_issuance_receipts OWNER TO ai_res_owner;

CREATE TABLE platform.worker_activity_receipts (
    token_digest bytea NOT NULL,
    assignment_id uuid NOT NULL,
    workflow_run_id uuid NOT NULL,
    namespace text NOT NULL,
    activity_id text NOT NULL,
    scheduled_event_id bigint NOT NULL,
    attempt integer NOT NULL,
    issued_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT worker_activity_receipts_attempt_check CHECK ((attempt > 0)),
    CONSTRAINT worker_activity_receipts_scheduled_event_id_check CHECK ((scheduled_event_id > 0)),
    CONSTRAINT worker_activity_receipts_token_digest_check CHECK ((octet_length(token_digest) = 32))
);

ALTER TABLE ONLY platform.worker_activity_receipts FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.worker_activity_receipts OWNER TO ai_res_owner;

CREATE TABLE platform.worker_dispatch_assignments (
    id uuid NOT NULL,
    operation_assignment_id uuid NOT NULL,
    worker_run_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

ALTER TABLE ONLY platform.worker_dispatch_assignments FORCE ROW LEVEL SECURITY;

ALTER TABLE platform.worker_dispatch_assignments OWNER TO ai_res_owner;

CREATE TABLE project.notification_deliveries (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    recipient_id uuid NOT NULL,
    id uuid NOT NULL,
    mandatory boolean NOT NULL,
    cutoff_at timestamp with time zone NOT NULL,
    published_at timestamp with time zone,
    CONSTRAINT ck_notification_mandatory_published CHECK (((NOT mandatory) OR (published_at IS NOT NULL)))
);

ALTER TABLE ONLY project.notification_deliveries FORCE ROW LEVEL SECURITY;

ALTER TABLE project.notification_deliveries OWNER TO ai_res_owner;

CREATE TABLE project.notification_events (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    recipient_id uuid NOT NULL,
    event_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    proposal_version_id uuid,
    occurred_at timestamp with time zone NOT NULL,
    delivery_id uuid NOT NULL,
    CONSTRAINT ck_notification_single_failure CHECK (((proposal_version_id IS NOT NULL) OR (delivery_id = event_id)))
);

ALTER TABLE ONLY project.notification_events FORCE ROW LEVEL SECURITY;

ALTER TABLE project.notification_events OWNER TO ai_res_owner;

CREATE TABLE project.notification_preferences (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    recipient_id uuid NOT NULL,
    interval_seconds integer NOT NULL,
    row_version bigint NOT NULL,
    CONSTRAINT ck_notification_interval CHECK ((interval_seconds > 0)),
    CONSTRAINT ck_notification_preference_version CHECK ((row_version >= 2))
);

ALTER TABLE ONLY project.notification_preferences FORCE ROW LEVEL SECURITY;

ALTER TABLE project.notification_preferences OWNER TO ai_res_owner;

CREATE TABLE project.project_events (
    event_id uuid NOT NULL,
    project_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_project_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_project_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_project_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_project_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY project.project_events FORCE ROW LEVEL SECURITY;

ALTER TABLE project.project_events OWNER TO ai_res_owner;

CREATE TABLE project.project_memberships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    user_id uuid NOT NULL,
    role_code text NOT NULL,
    project_level boolean DEFAULT true NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_project_memberships_project_level CHECK (project_level),
    CONSTRAINT ck_project_memberships_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_project_memberships_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'SUSPENDED'::text, 'REVOKED'::text])))
);

ALTER TABLE ONLY project.project_memberships FORCE ROW LEVEL SECURITY;

ALTER TABLE project.project_memberships OWNER TO ai_res_owner;

CREATE TABLE project.projects (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    name text NOT NULL,
    description text,
    project_type text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    goal text,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_projects_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_projects_name CHECK (((length(btrim(name)) >= 1) AND (length(btrim(name)) <= 200))),
    CONSTRAINT ck_projects_project_type CHECK ((project_type = ANY (ARRAY['GREENFIELD'::text, 'BROWNFIELD'::text, 'HYBRID'::text, 'UNKNOWN'::text]))),
    CONSTRAINT ck_projects_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_projects_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'ARCHIVED'::text])))
);

ALTER TABLE ONLY project.projects FORCE ROW LEVEL SECURITY;

ALTER TABLE project.projects OWNER TO ai_res_owner;

CREATE TABLE requirements.requirement_epics (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    requirement_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY requirements.requirement_epics FORCE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirement_epics OWNER TO ai_res_owner;

CREATE TABLE requirements.requirement_events (
    event_id uuid NOT NULL,
    requirement_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_requirement_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_requirement_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_requirement_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_requirement_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY requirements.requirement_events FORCE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirement_events OWNER TO ai_res_owner;

CREATE TABLE requirements.requirement_types (
    code text NOT NULL,
    title text NOT NULL,
    CONSTRAINT ck_requirement_types_code CHECK ((code ~ '^[A-Za-z][A-Za-z]*$'::text))
);

ALTER TABLE requirements.requirement_types OWNER TO ai_res_owner;

CREATE TABLE requirements.requirement_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    requirement_id uuid NOT NULL,
    version_number integer NOT NULL,
    requirement_type text NOT NULL,
    declared_type_text text,
    statement text NOT NULL,
    rationale text,
    priority text,
    acceptance_criteria jsonb DEFAULT '[]'::jsonb NOT NULL,
    constraints_info jsonb DEFAULT '[]'::jsonb NOT NULL,
    provenance_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    change_reason text,
    author_type text NOT NULL,
    author_id uuid,
    status text DEFAULT 'CANDIDATE'::text NOT NULL,
    confirmed_by uuid,
    confirmed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_requirement_versions_acceptance_criteria CHECK ((jsonb_typeof(acceptance_criteria) = 'array'::text)),
    CONSTRAINT ck_requirement_versions_author_type CHECK ((author_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'WORKER_RUN'::text, 'IMPORT'::text]))),
    CONSTRAINT ck_requirement_versions_change_reason CHECK (((version_number = 1) OR (length(btrim(change_reason)) > 0))),
    CONSTRAINT ck_requirement_versions_confirmed CHECK (((status = ANY (ARRAY['CONFIRMED'::text, 'APPROVED'::text, 'IN_BASELINE'::text])) <= ((confirmed_by IS NOT NULL) AND (confirmed_at IS NOT NULL)))),
    CONSTRAINT ck_requirement_versions_constraints_info CHECK ((jsonb_typeof(constraints_info) = 'array'::text)),
    CONSTRAINT ck_requirement_versions_declared_type_text CHECK (((length(btrim(declared_type_text)) >= 1) AND (length(btrim(declared_type_text)) <= 100))),
    CONSTRAINT ck_requirement_versions_priority CHECK ((priority ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_requirement_versions_provenance_refs CHECK ((jsonb_typeof(provenance_refs) = 'array'::text)),
    CONSTRAINT ck_requirement_versions_statement CHECK ((length(btrim(statement)) > 0)),
    CONSTRAINT ck_requirement_versions_status CHECK ((status = ANY (ARRAY['EXTRACTED'::text, 'CANDIDATE'::text, 'CONFIRMED'::text, 'APPROVED'::text, 'IN_BASELINE'::text, 'SUPERSEDED'::text, 'REJECTED'::text]))),
    CONSTRAINT ck_requirement_versions_unknown_type_keeps_text CHECK (((requirement_type = 'UNKNOWN'::text) = (declared_type_text IS NOT NULL))),
    CONSTRAINT ck_requirement_versions_version_number CHECK ((version_number > 0))
);

ALTER TABLE ONLY requirements.requirement_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirement_versions OWNER TO ai_res_owner;

CREATE TABLE requirements.requirements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    display_number bigint NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    current_version_id uuid,
    last_version_number integer DEFAULT 0 NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_requirements_display_number CHECK ((display_number > 0)),
    CONSTRAINT ck_requirements_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_requirements_last_version_number CHECK ((last_version_number >= 0)),
    CONSTRAINT ck_requirements_pointer_needs_version CHECK (((current_version_id IS NULL) OR (last_version_number > 0))),
    CONSTRAINT ck_requirements_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_requirements_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'ARCHIVED'::text])))
);

ALTER TABLE ONLY requirements.requirements FORCE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirements OWNER TO ai_res_owner;

CREATE TABLE sources.source_events (
    event_id uuid NOT NULL,
    source_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_source_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_source_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_source_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_source_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY sources.source_events FORCE ROW LEVEL SECURITY;

ALTER TABLE sources.source_events OWNER TO ai_res_owner;

CREATE TABLE sources.source_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_id uuid NOT NULL,
    version_number integer NOT NULL,
    upload_id uuid,
    media_type text NOT NULL,
    size_bytes bigint NOT NULL,
    checksum_sha256 bytea NOT NULL,
    object_key text,
    external_ref jsonb,
    provenance jsonb NOT NULL,
    received_at timestamp with time zone NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_source_versions_checksum_sha256 CHECK ((octet_length(checksum_sha256) = 32)),
    CONSTRAINT ck_source_versions_exactly_one_location CHECK (((object_key IS NOT NULL) <> (external_ref IS NOT NULL))),
    CONSTRAINT ck_source_versions_external_ref CHECK ((jsonb_typeof(external_ref) = 'object'::text)),
    CONSTRAINT ck_source_versions_media_type CHECK (((length(media_type) >= 1) AND (length(media_type) <= 255))),
    CONSTRAINT ck_source_versions_object_iff_upload CHECK (((object_key IS NOT NULL) = (upload_id IS NOT NULL))),
    CONSTRAINT ck_source_versions_provenance CHECK ((jsonb_typeof(provenance) = 'object'::text)),
    CONSTRAINT ck_source_versions_size_bytes CHECK ((size_bytes >= 0)),
    CONSTRAINT ck_source_versions_version_number CHECK ((version_number > 0))
);

ALTER TABLE ONLY sources.source_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE sources.source_versions OWNER TO ai_res_owner;

CREATE TABLE sources.sources (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_kind text NOT NULL,
    title text NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    current_version_id uuid,
    last_version_number integer DEFAULT 0 NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_sources_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_sources_last_version_number CHECK ((last_version_number >= 0)),
    CONSTRAINT ck_sources_pointer_needs_version CHECK (((current_version_id IS NULL) OR (last_version_number > 0))),
    CONSTRAINT ck_sources_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_sources_source_kind CHECK ((source_kind = ANY (ARRAY['FILE'::text, 'OPENAPI_IMPORT'::text, 'GIT_REPOSITORY'::text]))),
    CONSTRAINT ck_sources_status CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'ARCHIVED'::text]))),
    CONSTRAINT ck_sources_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY sources.sources FORCE ROW LEVEL SECURITY;

ALTER TABLE sources.sources OWNER TO ai_res_owner;

CREATE TABLE sources.uploads (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    source_id uuid NOT NULL,
    object_key text NOT NULL,
    declared_media_type text NOT NULL,
    declared_size_bytes bigint NOT NULL,
    declared_sha256 bytea NOT NULL,
    status text DEFAULT 'PENDING'::text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    actual_size_bytes bigint,
    verified_sha256 bytea,
    finalized_at timestamp with time zone,
    rejection_code text,
    created_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_uploads_declared_media_type CHECK (((length(declared_media_type) >= 1) AND (length(declared_media_type) <= 255))),
    CONSTRAINT ck_uploads_declared_sha256 CHECK ((octet_length(declared_sha256) = 32)),
    CONSTRAINT ck_uploads_declared_size_bytes CHECK ((declared_size_bytes > 0)),
    CONSTRAINT ck_uploads_object_key CHECK (((length(object_key) >= 1) AND (length(object_key) <= 1024))),
    CONSTRAINT ck_uploads_rejected_has_code CHECK (((status <> 'REJECTED'::text) OR (rejection_code IS NOT NULL))),
    CONSTRAINT ck_uploads_rejection_code CHECK ((rejection_code ~ '^[A-Z][A-Z0-9_]{0,63}$'::text)),
    CONSTRAINT ck_uploads_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_uploads_status CHECK ((status = ANY (ARRAY['PENDING'::text, 'UPLOADED'::text, 'VERIFIED'::text, 'REJECTED'::text, 'EXPIRED'::text]))),
    CONSTRAINT ck_uploads_verified_matches_declared CHECK (((status <> 'VERIFIED'::text) OR ((verified_sha256 = declared_sha256) AND (actual_size_bytes = declared_size_bytes) AND (finalized_at IS NOT NULL)))),
    CONSTRAINT ck_uploads_verified_sha256 CHECK ((octet_length(verified_sha256) = 32))
);

ALTER TABLE ONLY sources.uploads FORCE ROW LEVEL SECURITY;

ALTER TABLE sources.uploads OWNER TO ai_res_owner;

CREATE TABLE traceability.link_type_rules (
    link_type text NOT NULL,
    source_object_type text NOT NULL,
    target_object_type text NOT NULL
);

ALTER TABLE traceability.link_type_rules OWNER TO ai_res_owner;

CREATE TABLE traceability.link_types (
    code text NOT NULL,
    CONSTRAINT ck_link_types_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE traceability.link_types OWNER TO ai_res_owner;

CREATE TABLE traceability.object_types (
    code text NOT NULL,
    CONSTRAINT ck_object_types_code CHECK ((code ~ '^[A-Z][A-Z_]*$'::text))
);

ALTER TABLE traceability.object_types OWNER TO ai_res_owner;

CREATE TABLE traceability.traceability_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid,
    source_object_type text NOT NULL,
    source_object_id uuid NOT NULL,
    target_object_type text NOT NULL,
    target_object_id uuid NOT NULL,
    link_type text NOT NULL,
    status text DEFAULT 'PROPOSED'::text NOT NULL,
    origin text NOT NULL,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    rationale text,
    created_by uuid,
    confirmed_by uuid,
    confirmed_at timestamp with time zone,
    superseded_at timestamp with time zone,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_traceability_links_confirmed CHECK (((status <> 'CONFIRMED'::text) OR ((confirmed_by IS NOT NULL) AND (confirmed_at IS NOT NULL) AND (jsonb_array_length(evidence_refs) > 0)))),
    CONSTRAINT ck_traceability_links_evidence_refs CHECK ((jsonb_typeof(evidence_refs) = 'array'::text)),
    CONSTRAINT ck_traceability_links_not_self CHECK ((NOT ((source_object_type = target_object_type) AND (source_object_id = target_object_id)))),
    CONSTRAINT ck_traceability_links_origin CHECK ((origin = ANY (ARRAY['HUMAN'::text, 'AGENT'::text, 'IMPORT'::text, 'RULE'::text]))),
    CONSTRAINT ck_traceability_links_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_traceability_links_status CHECK ((status = ANY (ARRAY['PROPOSED'::text, 'CONFIRMED'::text, 'REJECTED'::text, 'SUPERSEDED'::text]))),
    CONSTRAINT ck_traceability_links_superseded CHECK (((status = 'SUPERSEDED'::text) = (superseded_at IS NOT NULL)))
);

ALTER TABLE ONLY traceability.traceability_links FORCE ROW LEVEL SECURITY;

ALTER TABLE traceability.traceability_links OWNER TO ai_res_owner;

CREATE TABLE work.epic_events (
    event_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_epic_events_actor_type CHECK ((actor_type = ANY (ARRAY['SYSTEM'::text, 'USER'::text, 'MANAGER'::text, 'WORKER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_epic_events_aggregate_sequence CHECK ((aggregate_sequence > 0)),
    CONSTRAINT ck_epic_events_aggregate_version CHECK ((aggregate_version > 0)),
    CONSTRAINT ck_epic_events_schema_version CHECK ((schema_version > 0))
);

ALTER TABLE ONLY work.epic_events FORCE ROW LEVEL SECURITY;

ALTER TABLE work.epic_events OWNER TO ai_res_owner;

CREATE TABLE work.epics (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    title text NOT NULL,
    goal text,
    scope_description text,
    outcome_criteria text,
    status text NOT NULL,
    priority text,
    owner_user_id uuid,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_epics_last_event_sequence CHECK ((last_event_sequence >= 0)),
    CONSTRAINT ck_epics_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_epics_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_epics_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240)))
);

ALTER TABLE ONLY work.epics FORCE ROW LEVEL SECURITY;

ALTER TABLE work.epics OWNER TO ai_res_owner;

CREATE TABLE work.manager_interaction_attachments (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    interaction_id uuid NOT NULL,
    ordinal integer NOT NULL,
    source_version_id uuid NOT NULL,
    CONSTRAINT ck_manager_attachment_ordinal CHECK ((ordinal >= 0))
);

ALTER TABLE ONLY work.manager_interaction_attachments FORCE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interaction_attachments OWNER TO ai_res_owner;

CREATE TABLE work.manager_interaction_events (
    event_id uuid NOT NULL,
    interaction_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    CONSTRAINT manager_interaction_events_actor_type_check CHECK ((actor_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'SERVICE'::text]))),
    CONSTRAINT manager_interaction_events_aggregate_sequence_check CHECK ((aggregate_sequence > 0)),
    CONSTRAINT manager_interaction_events_aggregate_version_check CHECK ((aggregate_version > 0)),
    CONSTRAINT manager_interaction_events_event_type_check CHECK ((event_type = ANY (ARRAY['manager.interaction.received'::text, 'manager.question.proposed'::text]))),
    CONSTRAINT manager_interaction_events_schema_version_check CHECK ((schema_version = 1))
);

ALTER TABLE ONLY work.manager_interaction_events FORCE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interaction_events OWNER TO ai_res_owner;

CREATE TABLE work.manager_interactions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    author_id uuid NOT NULL,
    message text NOT NULL,
    expected_response_mode text,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_manager_message_length CHECK (((length(message) >= 1) AND (length(message) <= 20000))),
    CONSTRAINT ck_manager_response_mode CHECK ((expected_response_mode = ANY (ARRAY['NORMAL'::text, 'PROPOSE_PLAN'::text, 'CLARIFICATION'::text, 'REVIEW_RESULT'::text]))),
    CONSTRAINT manager_interactions_last_event_sequence_check CHECK ((last_event_sequence >= 0)),
    CONSTRAINT manager_interactions_row_version_check CHECK ((row_version > 0))
);

ALTER TABLE ONLY work.manager_interactions FORCE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interactions OWNER TO ai_res_owner;

CREATE TABLE work.manager_proposal_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    interaction_id uuid NOT NULL,
    goal text,
    scope text,
    primary_question text,
    content_hash bytea NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    context_version_id uuid,
    CONSTRAINT manager_proposal_versions_content_hash_check CHECK ((octet_length(content_hash) = 32)),
    CONSTRAINT manager_proposal_versions_goal_check CHECK ((length(goal) <= 20000)),
    CONSTRAINT manager_proposal_versions_primary_question_check CHECK ((length(primary_question) <= 20000)),
    CONSTRAINT manager_proposal_versions_scope_check CHECK ((length(scope) <= 20000))
);

ALTER TABLE ONLY work.manager_proposal_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE work.manager_proposal_versions OWNER TO ai_res_owner;

CREATE TABLE work.manager_question_journal (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    sequence bigint NOT NULL,
    interaction_id uuid NOT NULL,
    question_id uuid NOT NULL,
    event_kind text NOT NULL,
    topic text,
    disposition text,
    CONSTRAINT manager_question_journal_check CHECK (((((event_kind = 'PROPOSED'::text) AND ((length(topic) >= 1) AND (length(topic) <= 128)) AND (disposition IS NULL)) OR ((event_kind = 'RESOLVED'::text) AND (topic IS NULL) AND (disposition = ANY (ARRAY['ANSWERED'::text, 'UNKNOWN'::text])))) IS TRUE)),
    CONSTRAINT manager_question_journal_sequence_check CHECK ((sequence > 0))
);

ALTER TABLE ONLY work.manager_question_journal FORCE ROW LEVEL SECURITY;

ALTER TABLE work.manager_question_journal OWNER TO ai_res_owner;

CREATE TABLE work.plan_executions (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    plan_version_id uuid NOT NULL,
    decision_id uuid NOT NULL
);

ALTER TABLE ONLY work.plan_executions FORCE ROW LEVEL SECURITY;

ALTER TABLE work.plan_executions OWNER TO ai_res_owner;

CREATE TABLE work.plan_item_tasks (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    item_id uuid NOT NULL,
    task_id uuid NOT NULL
);

ALTER TABLE ONLY work.plan_item_tasks FORCE ROW LEVEL SECURITY;

ALTER TABLE work.plan_item_tasks OWNER TO ai_res_owner;

CREATE TABLE work.plan_version_events (
    event_id uuid NOT NULL,
    plan_version_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    CONSTRAINT plan_version_events_actor_type_check CHECK ((actor_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'SERVICE'::text, 'SYSTEM'::text]))),
    CONSTRAINT plan_version_events_aggregate_sequence_check CHECK ((aggregate_sequence > 0)),
    CONSTRAINT plan_version_events_aggregate_version_check CHECK ((aggregate_version > 0)),
    CONSTRAINT plan_version_events_event_type_check CHECK ((event_type = ANY (ARRAY['plan.version.proposed'::text, 'plan.version.approved'::text, 'plan.version.rejected'::text]))),
    CONSTRAINT plan_version_events_schema_version_check CHECK ((schema_version = 1))
);

ALTER TABLE ONLY work.plan_version_events FORCE ROW LEVEL SECURITY;

ALTER TABLE work.plan_version_events OWNER TO ai_res_owner;

CREATE TABLE work.plan_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    plan_id uuid NOT NULL,
    version_number integer NOT NULL,
    content_hash bytea NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    row_version bigint DEFAULT 1 NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT plan_versions_content_hash_check CHECK ((octet_length(content_hash) = 32)),
    CONSTRAINT plan_versions_last_event_sequence_check CHECK ((last_event_sequence >= 0)),
    CONSTRAINT plan_versions_row_version_check CHECK ((row_version > 0)),
    CONSTRAINT plan_versions_snapshot_check CHECK ((jsonb_typeof(snapshot) = 'object'::text)),
    CONSTRAINT plan_versions_version_number_check CHECK ((version_number > 0))
);

ALTER TABLE ONLY work.plan_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE work.plan_versions OWNER TO ai_res_owner;

CREATE TABLE work.plans (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    last_version integer DEFAULT 0 NOT NULL,
    CONSTRAINT plans_last_version_check CHECK ((last_version >= 0))
);

ALTER TABLE ONLY work.plans FORCE ROW LEVEL SECURITY;

ALTER TABLE work.plans OWNER TO ai_res_owner;

CREATE TABLE work.task_dependencies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    task_id uuid NOT NULL,
    depends_on_task_id uuid NOT NULL,
    dependency_type text DEFAULT 'BLOCKS'::text NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_task_dependencies_dependency_type CHECK ((dependency_type = 'BLOCKS'::text)),
    CONSTRAINT ck_task_dependencies_not_self CHECK ((task_id <> depends_on_task_id))
);

ALTER TABLE ONLY work.task_dependencies FORCE ROW LEVEL SECURITY;

ALTER TABLE work.task_dependencies OWNER TO ai_res_owner;

CREATE TABLE work.task_events (
    event_id uuid NOT NULL,
    task_id uuid NOT NULL,
    aggregate_sequence bigint NOT NULL,
    aggregate_version bigint NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL,
    source text NOT NULL,
    subject text NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid,
    actor_type text NOT NULL,
    actor_id uuid,
    reason_code text,
    from_status text,
    to_status text,
    data jsonb NOT NULL,
    CONSTRAINT task_events_actor_type_check CHECK ((actor_type = ANY (ARRAY['USER'::text, 'MANAGER'::text, 'SERVICE'::text, 'SYSTEM'::text]))),
    CONSTRAINT task_events_aggregate_sequence_check CHECK ((aggregate_sequence > 0)),
    CONSTRAINT task_events_aggregate_version_check CHECK ((aggregate_version > 0)),
    CONSTRAINT task_events_event_type_check CHECK ((event_type = ANY (ARRAY['task.created'::text, 'task.state.changed'::text, 'task.ready'::text]))),
    CONSTRAINT task_events_schema_version_check CHECK ((schema_version = 1))
);

ALTER TABLE ONLY work.task_events FORCE ROW LEVEL SECURITY;

ALTER TABLE work.task_events OWNER TO ai_res_owner;

CREATE TABLE work.task_requirements (
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    task_id uuid NOT NULL,
    requirement_id uuid NOT NULL,
    requirement_version_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY work.task_requirements FORCE ROW LEVEL SECURITY;

ALTER TABLE work.task_requirements OWNER TO ai_res_owner;

CREATE TABLE work.tasks (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    epic_id uuid NOT NULL,
    derived_from_task_id uuid,
    task_type text NOT NULL,
    title text NOT NULL,
    description text,
    acceptance_criteria jsonb DEFAULT '[]'::jsonb NOT NULL,
    status text NOT NULL,
    priority text,
    initiator_type text NOT NULL,
    initiator_id uuid,
    owner_user_id uuid,
    created_by uuid,
    updated_by uuid,
    row_version bigint DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    CONSTRAINT ck_tasks_acceptance_criteria CHECK ((jsonb_typeof(acceptance_criteria) = 'array'::text)),
    CONSTRAINT ck_tasks_derived_not_self CHECK (((derived_from_task_id IS NULL) OR (derived_from_task_id <> id))),
    CONSTRAINT ck_tasks_initiator_type CHECK ((initiator_type = ANY (ARRAY['USER'::text, 'SYSTEM'::text, 'MANAGER'::text, 'SERVICE'::text]))),
    CONSTRAINT ck_tasks_row_version CHECK ((row_version > 0)),
    CONSTRAINT ck_tasks_status CHECK ((status ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_tasks_task_type CHECK ((task_type ~ '^[A-Z][A-Z_]*$'::text)),
    CONSTRAINT ck_tasks_title CHECK (((length(btrim(title)) >= 1) AND (length(btrim(title)) <= 240))),
    CONSTRAINT tasks_last_event_sequence_check CHECK ((last_event_sequence >= 0))
);

ALTER TABLE ONLY work.tasks FORCE ROW LEVEL SECURITY;

ALTER TABLE work.tasks OWNER TO ai_res_owner;

ALTER TABLE ONLY agents.worker_definition_versions
    ADD CONSTRAINT pk_worker_definition_versions PRIMARY KEY (id);

ALTER TABLE ONLY agents.worker_definitions
    ADD CONSTRAINT pk_worker_definitions PRIMARY KEY (id);

ALTER TABLE ONLY agents.worker_results
    ADD CONSTRAINT pk_worker_results PRIMARY KEY (id);

ALTER TABLE ONLY agents.worker_run_events
    ADD CONSTRAINT pk_worker_run_events PRIMARY KEY (event_id);

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT pk_worker_runs PRIMARY KEY (id);

ALTER TABLE ONLY agents.worker_tool_grants
    ADD CONSTRAINT pk_worker_tool_grants PRIMARY KEY (id);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions
    ADD CONSTRAINT uq_coordination_execution_policy UNIQUE (organization_id, project_id, source_worker_run_id, request_id, id, manager_decision_id, effect);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT uq_coordination_manager_execution_child UNIQUE (organization_id, project_id, source_worker_run_id, request_id, id, approved_child_run_id);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT uq_coordination_request_execution_purpose UNIQUE (organization_id, project_id, source_worker_run_id, id, request_type);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT uq_worker_coordination_requested_event UNIQUE (requested_event_id);

ALTER TABLE ONLY agents.worker_definition_versions
    ADD CONSTRAINT uq_worker_definition_versions_worker_definition_id_version UNIQUE (worker_definition_id, version);

ALTER TABLE ONLY agents.worker_definitions
    ADD CONSTRAINT uq_worker_definitions_worker_role UNIQUE (worker_role);

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT uq_worker_notices_coordination_request UNIQUE (worker_run_id, coordination_request_id);

ALTER TABLE ONLY agents.worker_results
    ADD CONSTRAINT uq_worker_results_organization_id_project_id_worker_run_id UNIQUE (organization_id, project_id, worker_run_id);

ALTER TABLE ONLY agents.worker_results
    ADD CONSTRAINT uq_worker_results_run_and_id UNIQUE (worker_run_id, id);

ALTER TABLE ONLY agents.worker_run_events
    ADD CONSTRAINT uq_worker_run_events_worker_run_id_aggregate_sequence UNIQUE (worker_run_id, aggregate_sequence);

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT uq_worker_runs_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT uq_worker_runs_organization_id_project_id_task_id_attempt_numbe UNIQUE (organization_id, project_id, task_id, attempt_number);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_executions_child_worker_run_id_key UNIQUE (child_worker_run_id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_executions_pkey PRIMARY KEY (organization_id, project_id, parent_worker_run_id, coordination_request_id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_executions_policy_authority_id_key UNIQUE (policy_authority_id);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT worker_coordination_manager_d_organization_id_project_id_so_key UNIQUE (organization_id, project_id, source_worker_run_id, request_id, id, outcome);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT worker_coordination_manager_decisions_decision_event_id_key UNIQUE (decision_event_id);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT worker_coordination_manager_decisions_id_key UNIQUE (id);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT worker_coordination_manager_decisions_pkey PRIMARY KEY (organization_id, project_id, source_worker_run_id, request_id);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions
    ADD CONSTRAINT worker_coordination_policy_decisions_decision_event_id_key UNIQUE (decision_event_id);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions
    ADD CONSTRAINT worker_coordination_policy_decisions_id_key UNIQUE (id);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions
    ADD CONSTRAINT worker_coordination_policy_decisions_pkey PRIMARY KEY (organization_id, project_id, source_worker_run_id, request_id);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_organization_id_project_id_sou_key UNIQUE (organization_id, project_id, source_worker_run_id, idempotency_key);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_pkey PRIMARY KEY (organization_id, project_id, source_worker_run_id, id);

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT worker_notices_organization_id_project_id_worker_run_id_eva_key UNIQUE (organization_id, project_id, worker_run_id, evaluation_id, id);

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT worker_notices_pkey PRIMARY KEY (worker_run_id, id);

ALTER TABLE ONLY agents.worker_run_events
    ADD CONSTRAINT worker_run_events_coordination_completion_event_id_key UNIQUE (coordination_completion_event_id);

ALTER TABLE ONLY artifacts.artifact_events
    ADD CONSTRAINT pk_artifact_events PRIMARY KEY (event_id);

ALTER TABLE ONLY artifacts.artifact_types
    ADD CONSTRAINT pk_artifact_types PRIMARY KEY (code);

ALTER TABLE ONLY artifacts.artifact_version_statuses
    ADD CONSTRAINT pk_artifact_version_statuses PRIMARY KEY (code);

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT pk_artifact_versions PRIMARY KEY (id);

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT pk_artifacts PRIMARY KEY (id);

ALTER TABLE ONLY artifacts.publications
    ADD CONSTRAINT pk_publications PRIMARY KEY (id);

ALTER TABLE ONLY artifacts.validation_reports
    ADD CONSTRAINT pk_validation_reports PRIMARY KEY (id);

ALTER TABLE ONLY artifacts.artifact_events
    ADD CONSTRAINT uq_artifact_events_artifact_id_aggregate_sequence UNIQUE (artifact_id, aggregate_sequence);

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT uq_artifact_versions_artifact_id_id UNIQUE (artifact_id, id);

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT uq_artifact_versions_artifact_id_version_number UNIQUE (artifact_id, version_number);

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT uq_artifact_versions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT uq_artifacts_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY artifacts.publications
    ADD CONSTRAINT uq_publications_artifact_version_id_channel UNIQUE (artifact_version_id, channel);

ALTER TABLE ONLY audit.aggregate_types
    ADD CONSTRAINT pk_aggregate_types PRIMARY KEY (code);

ALTER TABLE ONLY audit.audit_events
    ADD CONSTRAINT pk_audit_events PRIMARY KEY (id);

ALTER TABLE ONLY audit.inbox_checkpoints
    ADD CONSTRAINT pk_inbox_checkpoints PRIMARY KEY (consumer_name, aggregate_type, aggregate_id);

ALTER TABLE ONLY audit.inbox_messages
    ADD CONSTRAINT pk_inbox_messages PRIMARY KEY (id);

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT pk_outbox_events PRIMARY KEY (id);

ALTER TABLE ONLY audit.inbox_messages
    ADD CONSTRAINT uq_inbox_messages_consumer_name_event_id UNIQUE (consumer_name, event_id);

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT uq_outbox_events_aggregate_type_aggregate_id_aggregate_sequence UNIQUE (aggregate_type, aggregate_id, aggregate_sequence, destination);

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT uq_outbox_events_event_id_destination UNIQUE (event_id, destination);

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT pk_context_package_items PRIMARY KEY (id);

ALTER TABLE ONLY context.context_package_versions
    ADD CONSTRAINT pk_context_package_versions PRIMARY KEY (id);

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT pk_context_packages PRIMARY KEY (id);

ALTER TABLE ONLY context.context_package_versions
    ADD CONSTRAINT uq_context_package_versions_context_package_id_id UNIQUE (context_package_id, id);

ALTER TABLE ONLY context.context_package_versions
    ADD CONSTRAINT uq_context_package_versions_context_package_id_version_number UNIQUE (context_package_id, version_number);

ALTER TABLE ONLY context.context_package_versions
    ADD CONSTRAINT uq_context_package_versions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT uq_context_packages_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT pk_assumptions PRIMARY KEY (id);

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT pk_conflicts PRIMARY KEY (id);

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT pk_decisions PRIMARY KEY (id);

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT pk_hypotheses PRIMARY KEY (id);

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT pk_issues PRIMARY KEY (id);

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT pk_risks PRIMARY KEY (id);

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT pk_unknowns PRIMARY KEY (id);

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT uq_assumptions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT uq_conflicts_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT uq_decisions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT uq_hypotheses_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT uq_issues_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT uq_risks_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT uq_unknowns_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY execution.assigned_worker_model_hold_bindings
    ADD CONSTRAINT assigned_worker_model_hold_bindings_pkey PRIMARY KEY (reservation_id);

ALTER TABLE ONLY execution.legacy_worker_run_starts
    ADD CONSTRAINT legacy_worker_run_starts_pkey PRIMARY KEY (worker_run_id);

ALTER TABLE ONLY execution.readiness_check_results
    ADD CONSTRAINT pk_readiness_check_results PRIMARY KEY (id);

ALTER TABLE ONLY execution.readiness_evaluations
    ADD CONSTRAINT pk_readiness_evaluations PRIMARY KEY (id);

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT product_model_budget_reservations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY execution.product_model_budget_settlements
    ADD CONSTRAINT product_model_budget_settlements_pkey PRIMARY KEY (reservation_id);

ALTER TABLE ONLY execution.readiness_dispatch_leases
    ADD CONSTRAINT readiness_dispatch_leases_pkey PRIMARY KEY (id);

ALTER TABLE ONLY execution.readiness_dispatch_leases
    ADD CONSTRAINT readiness_dispatch_leases_worker_run_id_evaluation_id_key UNIQUE (worker_run_id, evaluation_id);

ALTER TABLE ONLY execution.readiness_evaluation_events
    ADD CONSTRAINT readiness_evaluation_events_evaluation_id_aggregate_sequenc_key UNIQUE (evaluation_id, aggregate_sequence);

ALTER TABLE ONLY execution.readiness_evaluation_events
    ADD CONSTRAINT readiness_evaluation_events_evaluation_id_event_type_key UNIQUE (evaluation_id, event_type);

ALTER TABLE ONLY execution.readiness_evaluation_events
    ADD CONSTRAINT readiness_evaluation_events_pkey PRIMARY KEY (event_id);

ALTER TABLE ONLY execution.readiness_event_streams
    ADD CONSTRAINT readiness_event_streams_pkey PRIMARY KEY (id);

ALTER TABLE ONLY execution.readiness_dispatch_leases
    ADD CONSTRAINT uq_coordination_exact_dispatch_lease UNIQUE (worker_run_id, evaluation_id, id);

ALTER TABLE ONLY execution.readiness_check_results
    ADD CONSTRAINT uq_readiness_check_results_readiness_evaluation_id_check_code UNIQUE (readiness_evaluation_id, check_code);

ALTER TABLE ONLY execution.readiness_evaluations
    ADD CONSTRAINT uq_readiness_evaluations_worker_run_id_evaluation_number UNIQUE (worker_run_id, evaluation_number);

ALTER TABLE ONLY execution.readiness_evaluations
    ADD CONSTRAINT uq_readiness_evaluations_worker_run_id_id UNIQUE (worker_run_id, id);

ALTER TABLE ONLY execution.worker_budget_reservations
    ADD CONSTRAINT worker_budget_reservations_organization_id_project_id_worke_key UNIQUE (organization_id, project_id, worker_run_id, id);

ALTER TABLE ONLY execution.worker_budget_reservations
    ADD CONSTRAINT worker_budget_reservations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY execution.worker_budget_settlements
    ADD CONSTRAINT worker_budget_settlements_pkey PRIMARY KEY (reservation_id);

ALTER TABLE ONLY execution.worker_notice_submission_receipts
    ADD CONSTRAINT worker_notice_submission_rece_worker_run_id_key_id_key_hash_key UNIQUE (worker_run_id, key_id, key_hash);

ALTER TABLE ONLY execution.worker_notice_submission_receipts
    ADD CONSTRAINT worker_notice_submission_receipts_pkey PRIMARY KEY (worker_run_id, notice_id);

ALTER TABLE ONLY execution.worker_result_input_scopes
    ADD CONSTRAINT worker_result_input_scopes_pkey PRIMARY KEY (worker_run_id);

ALTER TABLE ONLY execution.worker_result_submission_receipts
    ADD CONSTRAINT worker_result_submission_receipts_pkey PRIMARY KEY (worker_run_id);

ALTER TABLE ONLY execution.worker_run_budgets
    ADD CONSTRAINT worker_run_budgets_organization_id_project_id_worker_run_id_key UNIQUE (organization_id, project_id, worker_run_id);

ALTER TABLE ONLY execution.worker_run_budgets
    ADD CONSTRAINT worker_run_budgets_pkey PRIMARY KEY (worker_run_id);

ALTER TABLE ONLY execution.worker_run_grants
    ADD CONSTRAINT worker_run_grants_pkey PRIMARY KEY (id);

ALTER TABLE ONLY execution.worker_run_grants
    ADD CONSTRAINT worker_run_grants_worker_run_id_id_key UNIQUE (worker_run_id, id);

ALTER TABLE ONLY governance.manager_proposal_decisions
    ADD CONSTRAINT manager_proposal_decisions_proposal_version_id_key UNIQUE (proposal_version_id);

ALTER TABLE ONLY governance.approvals
    ADD CONSTRAINT pk_approvals PRIMARY KEY (id);

ALTER TABLE ONLY governance.baseline_events
    ADD CONSTRAINT pk_baseline_events PRIMARY KEY (event_id);

ALTER TABLE ONLY governance.baseline_items
    ADD CONSTRAINT pk_baseline_items PRIMARY KEY (id);

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT pk_baselines PRIMARY KEY (id);

ALTER TABLE ONLY governance.change_request_events
    ADD CONSTRAINT pk_change_request_events PRIMARY KEY (event_id);

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT pk_change_requests PRIMARY KEY (id);

ALTER TABLE ONLY governance.manager_proposal_decisions
    ADD CONSTRAINT pk_manager_proposal_decisions PRIMARY KEY (id);

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT pk_manager_worker_result_decisions PRIMARY KEY (organization_id, project_id, id);

ALTER TABLE ONLY governance.reviews
    ADD CONSTRAINT pk_reviews PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_evaluations
    ADD CONSTRAINT pk_rule_evaluations PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_exception_revocations
    ADD CONSTRAINT pk_rule_exception_revocations PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT pk_rule_exceptions PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_runtime_controls
    ADD CONSTRAINT pk_rule_runtime_controls PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_validation_reports
    ADD CONSTRAINT pk_rule_validation_reports PRIMARY KEY (id);

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT pk_rule_versions PRIMARY KEY (id);

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT pk_rules PRIMARY KEY (id);

ALTER TABLE ONLY governance.plan_version_decisions
    ADD CONSTRAINT plan_version_decisions_organization_id_project_id_plan_vers_key UNIQUE (organization_id, project_id, plan_version_id, id);

ALTER TABLE ONLY governance.plan_version_decisions
    ADD CONSTRAINT plan_version_decisions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY governance.plan_version_decisions
    ADD CONSTRAINT plan_version_decisions_plan_version_id_key UNIQUE (plan_version_id);

ALTER TABLE ONLY governance.plan_worker_readiness_decisions
    ADD CONSTRAINT plan_worker_readiness_decisions_ordinal_key UNIQUE (ordinal);

ALTER TABLE ONLY governance.plan_worker_readiness_decisions
    ADD CONSTRAINT plan_worker_readiness_decisions_pkey PRIMARY KEY (organization_id, project_id, id);

ALTER TABLE ONLY governance.baseline_events
    ADD CONSTRAINT uq_baseline_events_baseline_id_aggregate_sequence UNIQUE (baseline_id, aggregate_sequence);

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT uq_baselines_organization_id_project_id_baseline_number UNIQUE (organization_id, project_id, baseline_number);

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT uq_baselines_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY governance.change_request_events
    ADD CONSTRAINT uq_change_request_events_change_request_id_aggregate_sequence UNIQUE (change_request_id, aggregate_sequence);

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT uq_change_requests_organization_id_project_id_display_number UNIQUE (organization_id, project_id, display_number);

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT uq_change_requests_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT uq_manager_worker_result_decision_input UNIQUE (organization_id, project_id, worker_run_id, input_hash);

ALTER TABLE ONLY governance.rule_runtime_controls
    ADD CONSTRAINT uq_rule_controls_version_sequence UNIQUE (rule_version_id, sequence);

ALTER TABLE ONLY governance.rule_evaluations
    ADD CONSTRAINT uq_rule_evaluations_scope_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY governance.rule_exception_revocations
    ADD CONSTRAINT uq_rule_exception_revocations_exception UNIQUE (exception_id);

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT uq_rule_exceptions_scope_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT uq_rule_versions_rule_id_version_number UNIQUE (rule_id, version_number);

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT uq_rules_id_level UNIQUE (id, level);

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT uq_rules_id_organization_id UNIQUE (id, organization_id);

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT uq_rules_id_project_id UNIQUE (id, project_id);

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT uq_worker_result_reviews_result_id UNIQUE (source_result_id, id);

ALTER TABLE ONLY governance.worker_manager_rework_reviews
    ADD CONSTRAINT worker_manager_rework_reviews_pkey PRIMARY KEY (id);

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_organization_id_project_id_id_reviewe_key UNIQUE (organization_id, project_id, id, reviewer_worker_run_id);

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_pkey PRIMARY KEY (id);

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_reviewer_worker_run_id_key UNIQUE (reviewer_worker_run_id);

ALTER TABLE ONLY governance.worker_result_verifications
    ADD CONSTRAINT worker_result_verifications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY governance.worker_review_disclosures
    ADD CONSTRAINT worker_review_disclosures_pkey PRIMARY KEY (review_id);

ALTER TABLE ONLY governance.worker_review_findings
    ADD CONSTRAINT worker_review_findings_pkey PRIMARY KEY (review_id);

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_pkey PRIMARY KEY (id);

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_source_worker_run_id_key UNIQUE (source_worker_run_id);

ALTER TABLE ONLY iam.credentials
    ADD CONSTRAINT pk_credentials PRIMARY KEY (id);

ALTER TABLE ONLY iam.mfa_factors
    ADD CONSTRAINT pk_mfa_factors PRIMARY KEY (id);

ALTER TABLE ONLY iam.mfa_recovery_codes
    ADD CONSTRAINT pk_mfa_recovery_codes PRIMARY KEY (id);

ALTER TABLE ONLY iam.roles
    ADD CONSTRAINT pk_roles PRIMARY KEY (code);

ALTER TABLE ONLY iam.service_identities
    ADD CONSTRAINT pk_service_identities PRIMARY KEY (id);

ALTER TABLE ONLY iam.sessions
    ADD CONSTRAINT pk_sessions PRIMARY KEY (id);

ALTER TABLE ONLY iam.users
    ADD CONSTRAINT pk_users PRIMARY KEY (id);

ALTER TABLE ONLY iam.credentials
    ADD CONSTRAINT uq_credentials_user_id_kind UNIQUE (user_id, kind);

ALTER TABLE ONLY iam.mfa_recovery_codes
    ADD CONSTRAINT uq_mfa_recovery_codes_user_id_code_digest UNIQUE (user_id, code_digest);

ALTER TABLE ONLY iam.roles
    ADD CONSTRAINT uq_roles_code_org_level UNIQUE (code, org_level);

ALTER TABLE ONLY iam.roles
    ADD CONSTRAINT uq_roles_code_project_level UNIQUE (code, project_level);

ALTER TABLE ONLY iam.service_identities
    ADD CONSTRAINT uq_service_identities_organization_id_name UNIQUE (organization_id, name);

ALTER TABLE ONLY iam.sessions
    ADD CONSTRAINT uq_sessions_session_digest UNIQUE (session_digest);

ALTER TABLE ONLY iam.users
    ADD CONSTRAINT uq_users_organization_id_email_normalized UNIQUE (organization_id, email_normalized);

ALTER TABLE ONLY iam.users
    ADD CONSTRAINT uq_users_organization_id_id UNIQUE (organization_id, id);

ALTER TABLE ONLY knowledge.extraction_records
    ADD CONSTRAINT pk_extraction_records PRIMARY KEY (id);

ALTER TABLE ONLY knowledge.extraction_records
    ADD CONSTRAINT uq_extraction_records_run UNIQUE (source_version_id, pipeline_name, pipeline_version, parser_version, attempt);

ALTER TABLE ONLY operations.operation_events
    ADD CONSTRAINT pk_operation_events PRIMARY KEY (event_id);

ALTER TABLE ONLY operations.operation_types
    ADD CONSTRAINT pk_operation_types PRIMARY KEY (code);

ALTER TABLE ONLY operations.operations
    ADD CONSTRAINT pk_operations PRIMARY KEY (id);

ALTER TABLE ONLY operations.operation_events
    ADD CONSTRAINT uq_operation_events_operation_id_aggregate_sequence UNIQUE (operation_id, aggregate_sequence);

ALTER TABLE ONLY operations.operations
    ADD CONSTRAINT uq_operations_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY organization.memberships
    ADD CONSTRAINT pk_memberships PRIMARY KEY (id);

ALTER TABLE ONLY organization.organizations
    ADD CONSTRAINT pk_organizations PRIMARY KEY (id);

ALTER TABLE ONLY organization.memberships
    ADD CONSTRAINT uq_memberships_organization_id_user_id UNIQUE (organization_id, user_id);

ALTER TABLE ONLY platform.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_operation_id_key UNIQUE (operation_id);

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_organization_id_project_id_in_key UNIQUE (organization_id, project_id, interaction_id, id);

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY platform.bootstrap_state
    ADD CONSTRAINT pk_bootstrap_state PRIMARY KEY (singleton);

ALTER TABLE ONLY platform.display_number_counters
    ADD CONSTRAINT pk_display_number_counters PRIMARY KEY (organization_id, project_id, counter_kind);

ALTER TABLE ONLY platform.idempotency_records
    ADD CONSTRAINT pk_idempotency_records PRIMARY KEY (id);

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT pk_llm_poc_attempts PRIMARY KEY (id);

ALTER TABLE ONLY platform.llm_poc_budget_accounts
    ADD CONSTRAINT pk_llm_poc_budget_accounts PRIMARY KEY (id);

ALTER TABLE ONLY platform.llm_poc_budget_audit
    ADD CONSTRAINT pk_llm_poc_budget_audit PRIMARY KEY (id);

ALTER TABLE ONLY platform.llm_poc_settlements
    ADD CONSTRAINT pk_llm_poc_settlements PRIMARY KEY (id);

ALTER TABLE ONLY platform.model_admission_audit
    ADD CONSTRAINT pk_model_admission_audit PRIMARY KEY (id);

ALTER TABLE ONLY platform.model_admission_calls
    ADD CONSTRAINT pk_model_admission_calls PRIMARY KEY (id);

ALTER TABLE ONLY platform.model_admission_controls
    ADD CONSTRAINT pk_model_admission_controls PRIMARY KEY (profile_id);

ALTER TABLE ONLY platform.model_admission_decisions
    ADD CONSTRAINT pk_model_admission_decisions PRIMARY KEY (decision_id);

ALTER TABLE ONLY platform.model_admission_operators
    ADD CONSTRAINT pk_model_admission_operators PRIMARY KEY (database_login, profile_id);

ALTER TABLE ONLY platform.model_admission_versions
    ADD CONSTRAINT pk_model_admission_versions PRIMARY KEY (profile_id, generation);

ALTER TABLE ONLY platform.model_profiles
    ADD CONSTRAINT pk_model_profiles PRIMARY KEY (id);

ALTER TABLE ONLY platform.operation_execution_assignments
    ADD CONSTRAINT pk_operation_execution_assignments PRIMARY KEY (id);

ALTER TABLE ONLY platform.platform_auth_events
    ADD CONSTRAINT pk_platform_auth_events PRIMARY KEY (id);

ALTER TABLE ONLY platform.platform_request_nonces
    ADD CONSTRAINT pk_platform_request_nonces PRIMARY KEY (issuer, nonce);

ALTER TABLE ONLY platform.plan_coordination_deliveries
    ADD CONSTRAINT plan_coordination_deliveries_pkey PRIMARY KEY (organization_id, project_id, event_id, assignment_id, workflow_run_id);

ALTER TABLE ONLY platform.plan_dispatch_wakes
    ADD CONSTRAINT plan_dispatch_wakes_dispatch_id_invalidate_key UNIQUE (dispatch_id, invalidate);

ALTER TABLE ONLY platform.plan_dispatch_wakes
    ADD CONSTRAINT plan_dispatch_wakes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY platform.task_issuance_receipts
    ADD CONSTRAINT task_issuance_receipts_pkey PRIMARY KEY (token_digest);

ALTER TABLE ONLY platform.operation_execution_assignments
    ADD CONSTRAINT uq_assignment_dispatch_route UNIQUE (organization_id, project_id, operation_id, id, namespace);

ALTER TABLE ONLY platform.idempotency_records
    ADD CONSTRAINT uq_idempotency_records_organization_id_scope_type_scope_id_key_ UNIQUE (organization_id, scope_type, scope_id, key_digest);

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT uq_lpa_body UNIQUE (account_id, body_sha256);

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT uq_lpa_request UNIQUE (account_id, request_ref);

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT uq_lpa_scope_id UNIQUE (account_id, id);

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT uq_lpa_sequence UNIQUE (account_id, sequence);

ALTER TABLE ONLY platform.llm_poc_budget_accounts
    ADD CONSTRAINT uq_lpba_authorization UNIQUE (authorization_key);

ALTER TABLE ONLY platform.llm_poc_settlements
    ADD CONSTRAINT uq_lps_attempt UNIQUE (attempt_id);

ALTER TABLE ONLY platform.model_admission_audit
    ADD CONSTRAINT uq_maa_call_event UNIQUE (call_id, event_type);

ALTER TABLE ONLY platform.model_admission_versions
    ADD CONSTRAINT uq_mav_binding UNIQUE (profile_id, generation, expectation_sha256);

ALTER TABLE ONLY platform.model_admission_calls
    ADD CONSTRAINT uq_mcall_request UNIQUE (profile_id, request_ref);

ALTER TABLE ONLY platform.model_admission_calls
    ADD CONSTRAINT uq_mcall_scope_id UNIQUE (profile_id, id);

ALTER TABLE ONLY platform.model_admission_calls
    ADD CONSTRAINT uq_mcall_sequence UNIQUE (profile_id, call_sequence);

ALTER TABLE ONLY platform.model_profiles
    ADD CONSTRAINT uq_model_profiles_profile_key_profile_version UNIQUE (profile_key, profile_version);

ALTER TABLE ONLY platform.operation_execution_assignments
    ADD CONSTRAINT uq_operation_execution_assignment UNIQUE (operation_id);

ALTER TABLE ONLY platform.worker_activity_receipts
    ADD CONSTRAINT worker_activity_receipts_assignment_id_attempt_key UNIQUE (assignment_id, attempt);

ALTER TABLE ONLY platform.worker_activity_receipts
    ADD CONSTRAINT worker_activity_receipts_pkey PRIMARY KEY (token_digest);

ALTER TABLE ONLY platform.worker_dispatch_assignments
    ADD CONSTRAINT worker_dispatch_assignments_pkey PRIMARY KEY (id);

ALTER TABLE ONLY platform.worker_dispatch_assignments
    ADD CONSTRAINT worker_dispatch_assignments_worker_run_id_evaluation_id_key UNIQUE (worker_run_id, evaluation_id);

ALTER TABLE ONLY project.notification_deliveries
    ADD CONSTRAINT pk_notification_deliveries PRIMARY KEY (organization_id, project_id, recipient_id, id);

ALTER TABLE ONLY project.notification_events
    ADD CONSTRAINT pk_notification_events PRIMARY KEY (organization_id, project_id, recipient_id, event_id);

ALTER TABLE ONLY project.notification_preferences
    ADD CONSTRAINT pk_notification_preferences PRIMARY KEY (organization_id, project_id, recipient_id);

ALTER TABLE ONLY project.project_events
    ADD CONSTRAINT pk_project_events PRIMARY KEY (event_id);

ALTER TABLE ONLY project.project_memberships
    ADD CONSTRAINT pk_project_memberships PRIMARY KEY (id);

ALTER TABLE ONLY project.projects
    ADD CONSTRAINT pk_projects PRIMARY KEY (id);

ALTER TABLE ONLY project.project_events
    ADD CONSTRAINT uq_project_events_project_id_aggregate_sequence UNIQUE (project_id, aggregate_sequence);

ALTER TABLE ONLY project.project_memberships
    ADD CONSTRAINT uq_project_memberships_project_id_user_id UNIQUE (project_id, user_id);

ALTER TABLE ONLY project.projects
    ADD CONSTRAINT uq_projects_organization_id_id UNIQUE (organization_id, id);

ALTER TABLE ONLY requirements.requirement_epics
    ADD CONSTRAINT pk_requirement_epics PRIMARY KEY (requirement_id, epic_id);

ALTER TABLE ONLY requirements.requirement_events
    ADD CONSTRAINT pk_requirement_events PRIMARY KEY (event_id);

ALTER TABLE ONLY requirements.requirement_types
    ADD CONSTRAINT pk_requirement_types PRIMARY KEY (code);

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT pk_requirement_versions PRIMARY KEY (id);

ALTER TABLE ONLY requirements.requirements
    ADD CONSTRAINT pk_requirements PRIMARY KEY (id);

ALTER TABLE ONLY requirements.requirement_events
    ADD CONSTRAINT uq_requirement_events_requirement_id_aggregate_sequence UNIQUE (requirement_id, aggregate_sequence);

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT uq_requirement_versions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT uq_requirement_versions_requirement_id_id UNIQUE (requirement_id, id);

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT uq_requirement_versions_requirement_id_version_number UNIQUE (requirement_id, version_number);

ALTER TABLE ONLY requirements.requirements
    ADD CONSTRAINT uq_requirements_organization_id_project_id_display_number UNIQUE (organization_id, project_id, display_number);

ALTER TABLE ONLY requirements.requirements
    ADD CONSTRAINT uq_requirements_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY sources.source_events
    ADD CONSTRAINT pk_source_events PRIMARY KEY (event_id);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT pk_source_versions PRIMARY KEY (id);

ALTER TABLE ONLY sources.sources
    ADD CONSTRAINT pk_sources PRIMARY KEY (id);

ALTER TABLE ONLY sources.uploads
    ADD CONSTRAINT pk_uploads PRIMARY KEY (id);

ALTER TABLE ONLY sources.source_events
    ADD CONSTRAINT uq_source_events_source_id_aggregate_sequence UNIQUE (source_id, aggregate_sequence);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT uq_source_versions_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT uq_source_versions_source_id_checksum_sha256 UNIQUE (source_id, checksum_sha256);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT uq_source_versions_source_id_id UNIQUE (source_id, id);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT uq_source_versions_source_id_version_number UNIQUE (source_id, version_number);

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT uq_source_versions_upload_id UNIQUE (upload_id);

ALTER TABLE ONLY sources.sources
    ADD CONSTRAINT uq_sources_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY sources.uploads
    ADD CONSTRAINT uq_uploads_object_key UNIQUE (object_key);

ALTER TABLE ONLY sources.uploads
    ADD CONSTRAINT uq_uploads_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY traceability.link_type_rules
    ADD CONSTRAINT pk_link_type_rules PRIMARY KEY (link_type, source_object_type, target_object_type);

ALTER TABLE ONLY traceability.link_types
    ADD CONSTRAINT pk_link_types PRIMARY KEY (code);

ALTER TABLE ONLY traceability.object_types
    ADD CONSTRAINT pk_object_types PRIMARY KEY (code);

ALTER TABLE ONLY traceability.traceability_links
    ADD CONSTRAINT pk_traceability_links PRIMARY KEY (id);

ALTER TABLE ONLY work.manager_interaction_events
    ADD CONSTRAINT manager_interaction_events_interaction_id_aggregate_sequenc_key UNIQUE (interaction_id, aggregate_sequence);

ALTER TABLE ONLY work.manager_proposal_versions
    ADD CONSTRAINT manager_proposal_versions_interaction_id_key UNIQUE (interaction_id);

ALTER TABLE ONLY work.manager_proposal_versions
    ADD CONSTRAINT manager_proposal_versions_organization_id_project_id_id_con_key UNIQUE (organization_id, project_id, id, content_hash);

ALTER TABLE ONLY work.manager_question_journal
    ADD CONSTRAINT manager_question_journal_interaction_id_event_kind_key UNIQUE (interaction_id, event_kind);

ALTER TABLE ONLY work.manager_question_journal
    ADD CONSTRAINT manager_question_journal_pkey PRIMARY KEY (organization_id, project_id, epic_id, sequence);

ALTER TABLE ONLY work.epic_events
    ADD CONSTRAINT pk_epic_events PRIMARY KEY (event_id);

ALTER TABLE ONLY work.epics
    ADD CONSTRAINT pk_epics PRIMARY KEY (id);

ALTER TABLE ONLY work.manager_interaction_attachments
    ADD CONSTRAINT pk_manager_interaction_attachments PRIMARY KEY (interaction_id, ordinal);

ALTER TABLE ONLY work.manager_interaction_events
    ADD CONSTRAINT pk_manager_interaction_events PRIMARY KEY (event_id);

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT pk_manager_interactions PRIMARY KEY (id);

ALTER TABLE ONLY work.manager_proposal_versions
    ADD CONSTRAINT pk_manager_proposals PRIMARY KEY (id);

ALTER TABLE ONLY work.task_dependencies
    ADD CONSTRAINT pk_task_dependencies PRIMARY KEY (id);

ALTER TABLE ONLY work.task_requirements
    ADD CONSTRAINT pk_task_requirements PRIMARY KEY (task_id, requirement_id);

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT pk_tasks PRIMARY KEY (id);

ALTER TABLE ONLY work.plan_executions
    ADD CONSTRAINT plan_executions_decision_id_key UNIQUE (decision_id);

ALTER TABLE ONLY work.plan_executions
    ADD CONSTRAINT plan_executions_organization_id_project_id_operation_id_key UNIQUE (organization_id, project_id, operation_id);

ALTER TABLE ONLY work.plan_executions
    ADD CONSTRAINT plan_executions_pkey PRIMARY KEY (operation_id);

ALTER TABLE ONLY work.plan_item_tasks
    ADD CONSTRAINT plan_item_tasks_pkey PRIMARY KEY (operation_id, item_id);

ALTER TABLE ONLY work.plan_item_tasks
    ADD CONSTRAINT plan_item_tasks_task_id_key UNIQUE (task_id);

ALTER TABLE ONLY work.plan_version_events
    ADD CONSTRAINT plan_version_events_pkey PRIMARY KEY (event_id);

ALTER TABLE ONLY work.plan_version_events
    ADD CONSTRAINT plan_version_events_plan_version_id_aggregate_sequence_key UNIQUE (plan_version_id, aggregate_sequence);

ALTER TABLE ONLY work.plan_versions
    ADD CONSTRAINT plan_versions_organization_id_project_id_id_content_hash_key UNIQUE (organization_id, project_id, id, content_hash);

ALTER TABLE ONLY work.plan_versions
    ADD CONSTRAINT plan_versions_organization_id_project_id_id_key UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY work.plan_versions
    ADD CONSTRAINT plan_versions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY work.plan_versions
    ADD CONSTRAINT plan_versions_plan_id_version_number_key UNIQUE (plan_id, version_number);

ALTER TABLE ONLY work.plans
    ADD CONSTRAINT plans_organization_id_project_id_epic_id_key UNIQUE (organization_id, project_id, epic_id);

ALTER TABLE ONLY work.plans
    ADD CONSTRAINT plans_organization_id_project_id_id_key UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY work.plans
    ADD CONSTRAINT plans_pkey PRIMARY KEY (id);

ALTER TABLE ONLY work.task_events
    ADD CONSTRAINT task_events_pkey PRIMARY KEY (event_id);

ALTER TABLE ONLY work.task_events
    ADD CONSTRAINT task_events_task_id_aggregate_sequence_key UNIQUE (task_id, aggregate_sequence);

ALTER TABLE ONLY work.epic_events
    ADD CONSTRAINT uq_epic_events_epic_id_aggregate_sequence UNIQUE (epic_id, aggregate_sequence);

ALTER TABLE ONLY work.epics
    ADD CONSTRAINT uq_epics_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT uq_manager_interaction_operation UNIQUE (operation_id);

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT uq_manager_interaction_tenant UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY work.task_dependencies
    ADD CONSTRAINT uq_task_dependencies_task_id_depends_on_task_id UNIQUE (task_id, depends_on_task_id);

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT uq_tasks_operation_id_id UNIQUE (operation_id, id);

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT uq_tasks_organization_id_project_id_id UNIQUE (organization_id, project_id, id);

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT uq_tasks_organization_id_project_id_operation_id_id UNIQUE (organization_id, project_id, operation_id, id);

CREATE INDEX ix_worker_run_events_worker_run_id_occurred_at ON agents.worker_run_events USING btree (worker_run_id, occurred_at DESC);

CREATE INDEX ix_worker_runs_lineage ON agents.worker_runs USING btree (derived_from_worker_run_id) WHERE (derived_from_worker_run_id IS NOT NULL);

CREATE INDEX ix_worker_runs_operation_id_created_at ON agents.worker_runs USING btree (operation_id, created_at DESC);

CREATE INDEX ix_worker_runs_schedulable ON agents.worker_runs USING btree (status, created_at) WHERE (status = ANY (ARRAY['CREATED'::text, 'PREPARING'::text, 'WAITING_FOR_GATE'::text, 'QUEUED'::text, 'STARTING'::text]));

CREATE INDEX ix_worker_runs_task_id_created_at ON agents.worker_runs USING btree (task_id, created_at DESC);

CREATE INDEX ix_worker_runs_worker_definition_version_id ON agents.worker_runs USING btree (worker_definition_version_id);

CREATE INDEX ix_worker_tool_grants_run ON agents.worker_tool_grants USING btree (organization_id, project_id, worker_run_id);

CREATE INDEX ix_artifact_events_artifact_id_occurred_at ON artifacts.artifact_events USING btree (artifact_id, occurred_at DESC);

CREATE INDEX ix_artifacts_epic_id ON artifacts.artifacts USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_artifacts_owner_user_id ON artifacts.artifacts USING btree (owner_user_id);

CREATE INDEX ix_publications_published_by ON artifacts.publications USING btree (published_by);

CREATE INDEX ix_validation_reports_artifact_version_id ON artifacts.validation_reports USING btree (artifact_version_id);

CREATE INDEX ix_audit_events_actor_id ON audit.audit_events USING btree (actor_id) WHERE (actor_id IS NOT NULL);

CREATE INDEX ix_audit_events_object ON audit.audit_events USING btree (object_type, object_id);

CREATE INDEX ix_audit_events_organization_id_occurred_at ON audit.audit_events USING btree (organization_id, occurred_at DESC);

CREATE INDEX ix_inbox_messages_consumer_name_status_received_at ON audit.inbox_messages USING btree (consumer_name, status, received_at);

CREATE INDEX ix_outbox_events_claim_lease ON audit.outbox_events USING btree (lease_until) WHERE (status = 'IN_FLIGHT'::text);

CREATE INDEX ix_outbox_events_claim_pending ON audit.outbox_events USING btree (created_at, aggregate_sequence) WHERE (status = 'PENDING'::text);

CREATE INDEX ix_outbox_events_pending ON audit.outbox_events USING btree (available_at, created_at) WHERE (status = ANY (ARRAY['PENDING'::text, 'IN_FLIGHT'::text]));

CREATE INDEX ix_outbox_events_quarantined ON audit.outbox_events USING btree (created_at) WHERE (status = 'QUARANTINED'::text);

CREATE INDEX ix_outbox_protected_route ON audit.outbox_events USING btree (dispatch_namespace, created_at, aggregate_sequence) WHERE ((dispatch_namespace IS NOT NULL) AND (status = ANY (ARRAY['PENDING'::text, 'IN_FLIGHT'::text])));

CREATE INDEX ix_context_package_items_artifact_version_id ON context.context_package_items USING btree (artifact_version_id) WHERE (artifact_version_id IS NOT NULL);

CREATE INDEX ix_context_package_items_context_package_version_id ON context.context_package_items USING btree (context_package_version_id);

CREATE INDEX ix_context_package_items_requirement_version_id ON context.context_package_items USING btree (requirement_version_id) WHERE (requirement_version_id IS NOT NULL);

CREATE INDEX ix_context_package_items_rule_version_id ON context.context_package_items USING btree (rule_version_id) WHERE (rule_version_id IS NOT NULL);

CREATE INDEX ix_context_package_items_source_version_id ON context.context_package_items USING btree (source_version_id) WHERE (source_version_id IS NOT NULL);

CREATE INDEX ix_assumptions_epic_id ON decisions.assumptions USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_assumptions_project_id_status ON decisions.assumptions USING btree (project_id, status);

CREATE INDEX ix_assumptions_task_id ON decisions.assumptions USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_conflicts_epic_id ON decisions.conflicts USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_conflicts_project_id_status ON decisions.conflicts USING btree (project_id, status);

CREATE INDEX ix_conflicts_task_id ON decisions.conflicts USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_decisions_approver_user_id ON decisions.decisions USING btree (approver_user_id);

CREATE INDEX ix_decisions_epic_id ON decisions.decisions USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_decisions_owner_user_id ON decisions.decisions USING btree (owner_user_id);

CREATE INDEX ix_decisions_project_id_status ON decisions.decisions USING btree (project_id, status);

CREATE INDEX ix_decisions_task_id ON decisions.decisions USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_hypotheses_epic_id ON decisions.hypotheses USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_hypotheses_project_id_status ON decisions.hypotheses USING btree (project_id, status);

CREATE INDEX ix_hypotheses_task_id ON decisions.hypotheses USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_issues_epic_id ON decisions.issues USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_issues_project_id_status ON decisions.issues USING btree (project_id, status);

CREATE INDEX ix_issues_task_id ON decisions.issues USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_risks_epic_id ON decisions.risks USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_risks_project_id_status ON decisions.risks USING btree (project_id, status);

CREATE INDEX ix_risks_task_id ON decisions.risks USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_unknowns_epic_id ON decisions.unknowns USING btree (epic_id) WHERE (epic_id IS NOT NULL);

CREATE INDEX ix_unknowns_project_id_status ON decisions.unknowns USING btree (project_id, status);

CREATE INDEX ix_unknowns_task_id ON decisions.unknowns USING btree (task_id) WHERE (task_id IS NOT NULL);

CREATE INDEX ix_product_budget_legacy_worker ON execution.product_model_budget_reservations USING btree (worker_run_id, organization_id, project_id) WHERE ((worker_budget_reservation_id IS NULL) AND (worker_run_id IS NOT NULL));

CREATE INDEX ix_readiness_evaluations_worker_definition_version_id ON execution.readiness_evaluations USING btree (worker_definition_version_id);

CREATE INDEX ix_readiness_evaluations_worker_run_id_created_at ON execution.readiness_evaluations USING btree (worker_run_id, created_at DESC);

CREATE INDEX ix_approvals_approver_user_id ON governance.approvals USING btree (approver_user_id);

CREATE INDEX ix_approvals_artifact_version_id ON governance.approvals USING btree (artifact_version_id) WHERE (artifact_version_id IS NOT NULL);

CREATE INDEX ix_approvals_baseline_id ON governance.approvals USING btree (baseline_id) WHERE (baseline_id IS NOT NULL);

CREATE INDEX ix_approvals_requirement_version_id ON governance.approvals USING btree (requirement_version_id) WHERE (requirement_version_id IS NOT NULL);

CREATE INDEX ix_baseline_events_baseline_id_occurred_at ON governance.baseline_events USING btree (baseline_id, occurred_at DESC);

CREATE INDEX ix_baseline_items_artifact_version_id ON governance.baseline_items USING btree (artifact_version_id) WHERE (artifact_version_id IS NOT NULL);

CREATE INDEX ix_baseline_items_baseline_id ON governance.baseline_items USING btree (baseline_id);

CREATE INDEX ix_baseline_items_requirement_version_id ON governance.baseline_items USING btree (requirement_version_id) WHERE (requirement_version_id IS NOT NULL);

CREATE INDEX ix_baselines_change_request_id ON governance.baselines USING btree (change_request_id);

CREATE INDEX ix_baselines_previous_baseline_id ON governance.baselines USING btree (previous_baseline_id);

CREATE INDEX ix_change_request_events_change_request_id_occurred_at ON governance.change_request_events USING btree (change_request_id, occurred_at DESC);

CREATE INDEX ix_change_requests_base_baseline_id ON governance.change_requests USING btree (base_baseline_id);

CREATE INDEX ix_change_requests_requested_by ON governance.change_requests USING btree (requested_by);

CREATE INDEX ix_manager_worker_result_decisions_assignment ON governance.manager_worker_result_decisions USING btree (assignment_id);

CREATE INDEX ix_manager_worker_result_decisions_operation ON governance.manager_worker_result_decisions USING btree (operation_id, recorded_at, id);

CREATE INDEX ix_manager_worker_result_decisions_verification ON governance.manager_worker_result_decisions USING btree (verification_id);

CREATE INDEX ix_plan_worker_readiness_latest ON governance.plan_worker_readiness_decisions USING btree (organization_id, project_id, assignment_id, workflow_run_id, plan_item_id, ordinal DESC);

CREATE INDEX ix_reviews_artifact_version_id ON governance.reviews USING btree (artifact_version_id) WHERE (artifact_version_id IS NOT NULL);

CREATE INDEX ix_reviews_requirement_version_id ON governance.reviews USING btree (requirement_version_id) WHERE (requirement_version_id IS NOT NULL);

CREATE INDEX ix_rule_evaluations_actor_id ON governance.rule_evaluations USING btree (actor_id);

CREATE INDEX ix_rule_evaluations_actor_scope ON governance.rule_evaluations USING btree (organization_id, actor_id);

CREATE INDEX ix_rule_evaluations_context_scope ON governance.rule_evaluations USING btree (organization_id, project_id, context_version_id);

CREATE INDEX ix_rule_evaluations_context_version_id ON governance.rule_evaluations USING btree (context_version_id);

CREATE INDEX ix_rule_evaluations_previous_evaluation_id ON governance.rule_evaluations USING btree (previous_evaluation_id);

CREATE INDEX ix_rule_evaluations_previous_scope ON governance.rule_evaluations USING btree (organization_id, project_id, previous_evaluation_id);

CREATE INDEX ix_rule_exception_revocations_actor_id ON governance.rule_exception_revocations USING btree (actor_id);

CREATE INDEX ix_rule_exception_revocations_actor_scope ON governance.rule_exception_revocations USING btree (organization_id, actor_id);

CREATE INDEX ix_rule_exception_revocations_exception_scope ON governance.rule_exception_revocations USING btree (organization_id, project_id, exception_id);

CREATE INDEX ix_rule_exceptions_approved_by ON governance.rule_exceptions USING btree (approved_by);

CREATE INDEX ix_rule_exceptions_approver_scope ON governance.rule_exceptions USING btree (organization_id, approved_by);

CREATE INDEX ix_rule_exceptions_permission_version_id ON governance.rule_exceptions USING btree (permission_version_id);

CREATE INDEX ix_rule_exceptions_scope ON governance.rule_exceptions USING btree (organization_id, project_id);

CREATE INDEX ix_rule_exceptions_target_version_id ON governance.rule_exceptions USING btree (target_version_id);

CREATE INDEX ix_rule_runtime_controls_actor_id ON governance.rule_runtime_controls USING btree (actor_id);

CREATE INDEX ix_rule_runtime_controls_actor_scope ON governance.rule_runtime_controls USING btree (organization_id, actor_id);

CREATE INDEX ix_rule_runtime_controls_scope ON governance.rule_runtime_controls USING btree (organization_id, project_id);

CREATE INDEX ix_rule_validation_reports_actor_id ON governance.rule_validation_reports USING btree (actor_id);

CREATE INDEX ix_rule_validation_reports_actor_scope ON governance.rule_validation_reports USING btree (organization_id, actor_id);

CREATE INDEX ix_rule_validation_reports_proposal_version_id ON governance.rule_validation_reports USING btree (proposal_version_id);

CREATE INDEX ix_rule_validation_reports_scope ON governance.rule_validation_reports USING btree (organization_id, project_id);

CREATE INDEX ix_rule_versions_approver_user_id ON governance.rule_versions USING btree (approver_user_id);

CREATE INDEX ix_worker_result_reviews_source_result ON governance.worker_result_reviews USING btree (source_result_id);

CREATE INDEX ix_worker_result_verifications_source ON governance.worker_result_verifications USING btree (organization_id, project_id, source_result_id, recorded_at DESC, id DESC);

CREATE INDEX ix_worker_verification_plans_project ON governance.worker_verification_plans USING btree (organization_id, project_id);

CREATE UNIQUE INDEX uq_baseline_items_artifact ON governance.baseline_items USING btree (baseline_id, artifact_version_id) WHERE (artifact_version_id IS NOT NULL);

CREATE UNIQUE INDEX uq_baseline_items_requirement ON governance.baseline_items USING btree (baseline_id, requirement_version_id) WHERE (requirement_version_id IS NOT NULL);

CREATE UNIQUE INDEX uq_rule_versions_one_approved ON governance.rule_versions USING btree (rule_id) WHERE (status = 'APPROVED'::text);

CREATE UNIQUE INDEX uq_rules_scope_rule_key ON governance.rules USING btree (level, COALESCE(organization_id, '00000000-0000-0000-0000-000000000000'::uuid), COALESCE(project_id, '00000000-0000-0000-0000-000000000000'::uuid), rule_key);

CREATE INDEX ix_sessions_user_id_active ON iam.sessions USING btree (user_id) WHERE (revoked_at IS NULL);

CREATE UNIQUE INDEX ux_mfa_factors_active_per_user ON iam.mfa_factors USING btree (user_id, factor_type) WHERE (status <> 'REVOKED'::text);

CREATE INDEX ix_extraction_records_operation_id ON knowledge.extraction_records USING btree (operation_id) WHERE (operation_id IS NOT NULL);

CREATE INDEX ix_extraction_records_source_version_id ON knowledge.extraction_records USING btree (source_version_id);

CREATE INDEX ix_manager_operations_notification_candidates ON operations.operations USING btree (organization_id, project_id, initiator_id, id) WHERE ((operation_type = 'MANAGER_MESSAGE'::text) AND (status = ANY (ARRAY['FAILED'::text, 'SUCCEEDED'::text])));

CREATE INDEX ix_operation_events_operation_id_occurred_at ON operations.operation_events USING btree (operation_id, occurred_at DESC);

CREATE INDEX ix_operations_active_status ON operations.operations USING btree (status, updated_at) WHERE (status <> ALL (ARRAY['SUCCEEDED'::text, 'PARTIALLY_SUCCEEDED'::text, 'FAILED'::text, 'CANCELLED'::text]));

CREATE INDEX ix_operations_parent_operation_id ON operations.operations USING btree (parent_operation_id) WHERE (parent_operation_id IS NOT NULL);

CREATE INDEX ix_operations_project_id_created_at ON operations.operations USING btree (project_id, created_at DESC);

CREATE INDEX ix_bootstrap_state_organization_id ON platform.bootstrap_state USING btree (organization_id);

CREATE INDEX ix_idempotency_records_expires_at ON platform.idempotency_records USING btree (expires_at);

CREATE UNIQUE INDEX ix_lpa_single_flight ON platform.llm_poc_attempts USING btree (account_id) WHERE (state = ANY (ARRAY['RESERVED'::text, 'CLAIMED'::text]));

CREATE INDEX ix_lpau_attempt_scope ON platform.llm_poc_budget_audit USING btree (account_id, attempt_id);

CREATE INDEX ix_lps_attempt_scope ON platform.llm_poc_settlements USING btree (account_id, attempt_id);

CREATE INDEX ix_maa_call_scope ON platform.model_admission_audit USING btree (profile_id, call_id);

CREATE INDEX ix_mad_profile ON platform.model_admission_decisions USING btree (profile_id, generation);

CREATE INDEX ix_mad_subject ON platform.model_admission_decisions USING btree (organization_id, user_id);

CREATE INDEX ix_mao_profile ON platform.model_admission_operators USING btree (profile_id);

CREATE INDEX ix_mao_subject ON platform.model_admission_operators USING btree (organization_id, user_id);

CREATE UNIQUE INDEX ix_mcall_single_flight ON platform.model_admission_calls USING btree (profile_id) WHERE (status = 'IN_FLIGHT'::text);

CREATE INDEX ix_model_profiles_approved_by ON platform.model_profiles USING btree (approved_by);

CREATE INDEX ix_notification_deliveries_mandatory ON project.notification_deliveries USING btree (organization_id, project_id, recipient_id, published_at DESC, id DESC) WHERE mandatory;

CREATE INDEX ix_notification_deliveries_published ON project.notification_deliveries USING btree (organization_id, project_id, recipient_id, published_at DESC, id DESC) WHERE (published_at IS NOT NULL);

CREATE INDEX ix_notification_events_delivery ON project.notification_events USING btree (organization_id, project_id, recipient_id, delivery_id, occurred_at DESC, event_id DESC);

CREATE INDEX ix_project_events_project_id_occurred_at ON project.project_events USING btree (project_id, occurred_at DESC);

CREATE UNIQUE INDEX uq_notification_active_digest ON project.notification_deliveries USING btree (organization_id, project_id, recipient_id) WHERE (published_at IS NULL);

CREATE INDEX ix_requirement_epics_epic_id ON requirements.requirement_epics USING btree (epic_id);

CREATE INDEX ix_requirement_events_requirement_id_occurred_at ON requirements.requirement_events USING btree (requirement_id, occurred_at DESC);

CREATE INDEX ix_requirement_versions_confirmed_by ON requirements.requirement_versions USING btree (confirmed_by);

CREATE INDEX ix_source_events_source_id_occurred_at ON sources.source_events USING btree (source_id, occurred_at DESC);

CREATE INDEX ix_uploads_pending_expires_at ON sources.uploads USING btree (expires_at) WHERE (status = ANY (ARRAY['PENDING'::text, 'UPLOADED'::text]));

CREATE INDEX ix_uploads_source_id ON sources.uploads USING btree (source_id);

CREATE INDEX ix_traceability_links_confirmed_by ON traceability.traceability_links USING btree (confirmed_by);

CREATE INDEX ix_traceability_links_link_type_status ON traceability.traceability_links USING btree (link_type, status);

CREATE INDEX ix_traceability_links_source ON traceability.traceability_links USING btree (source_object_type, source_object_id);

CREATE INDEX ix_traceability_links_target ON traceability.traceability_links USING btree (target_object_type, target_object_id);

CREATE UNIQUE INDEX uq_traceability_links_live ON traceability.traceability_links USING btree (project_id, source_object_type, source_object_id, target_object_type, target_object_id, link_type) WHERE (status = ANY (ARRAY['PROPOSED'::text, 'CONFIRMED'::text]));

CREATE INDEX ix_epic_events_epic_id_occurred_at ON work.epic_events USING btree (epic_id, occurred_at DESC);

CREATE INDEX ix_manager_attachment_version ON work.manager_interaction_attachments USING btree (organization_id, project_id, source_version_id);

CREATE INDEX ix_manager_interactions_epic ON work.manager_interactions USING btree (organization_id, project_id, epic_id, created_at, id);

CREATE INDEX ix_manager_interactions_notification_recipients ON work.manager_interactions USING btree (organization_id, project_id, author_id);

CREATE INDEX ix_task_dependencies_depends_on_task_id ON work.task_dependencies USING btree (depends_on_task_id);

CREATE INDEX ix_task_requirements_requirement_id ON work.task_requirements USING btree (requirement_id);

CREATE INDEX ix_tasks_epic_id ON work.tasks USING btree (epic_id);

CREATE INDEX ix_tasks_operation_id_status_priority ON work.tasks USING btree (operation_id, status, priority);

CREATE CONSTRAINT TRIGGER trg_coordination_allow_requires_execution AFTER INSERT ON agents.worker_coordination_policy_decisions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((new.effect = 'ALLOW'::text)) EXECUTE FUNCTION agents.require_coordination_execution_for_allow();

CREATE TRIGGER trg_coordination_decision_assign_event BEFORE INSERT ON agents.worker_coordination_manager_decisions FOR EACH ROW EXECUTE FUNCTION agents.assign_worker_coordination_decision_event();

CREATE TRIGGER trg_coordination_decision_assign_event BEFORE INSERT ON agents.worker_coordination_policy_decisions FOR EACH ROW EXECUTE FUNCTION agents.assign_worker_coordination_decision_event();

CREATE TRIGGER trg_coordination_decision_outbox AFTER INSERT ON agents.worker_coordination_manager_decisions FOR EACH ROW EXECUTE FUNCTION audit.worker_coordination_decision_outbox();

CREATE TRIGGER trg_coordination_decision_outbox AFTER INSERT ON agents.worker_coordination_policy_decisions FOR EACH ROW EXECUTE FUNCTION audit.worker_coordination_decision_outbox();

CREATE TRIGGER trg_coordination_execution_facts BEFORE INSERT ON agents.worker_coordination_executions FOR EACH ROW EXECUTE FUNCTION agents.guard_coordination_execution_facts();

CREATE TRIGGER trg_worker_confirmed_first_entry BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION execution.require_confirmed_worker_entry();

CREATE TRIGGER trg_worker_coordination_executions_immutable BEFORE DELETE OR UPDATE ON agents.worker_coordination_executions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_coordination_manager_decisions_immutable BEFORE DELETE OR UPDATE ON agents.worker_coordination_manager_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_coordination_policy_decisions_immutable BEFORE DELETE OR UPDATE ON agents.worker_coordination_policy_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_coordination_requests_assign_event BEFORE INSERT ON agents.worker_coordination_requests FOR EACH ROW EXECUTE FUNCTION agents.assign_worker_coordination_requested_event();

CREATE TRIGGER trg_worker_coordination_requests_immutable BEFORE DELETE OR UPDATE ON agents.worker_coordination_requests FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_coordination_requests_outbox AFTER INSERT ON agents.worker_coordination_requests FOR EACH ROW EXECUTE FUNCTION audit.worker_coordination_requested_outbox();

CREATE TRIGGER trg_worker_definition_versions_guard BEFORE INSERT OR DELETE OR UPDATE ON agents.worker_definition_versions FOR EACH ROW EXECUTE FUNCTION agents.guard_worker_definition_version();

CREATE TRIGGER trg_worker_definition_versions_lifecycle_lock BEFORE UPDATE OF status ON agents.worker_definition_versions FOR EACH ROW WHEN ((old.status IS DISTINCT FROM new.status)) EXECUTE FUNCTION agents.lock_worker_definition_lifecycle();

CREATE TRIGGER trg_worker_definition_versions_no_truncate BEFORE TRUNCATE ON agents.worker_definition_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_definitions_guard BEFORE DELETE OR UPDATE ON agents.worker_definitions FOR EACH ROW EXECUTE FUNCTION agents.guard_worker_definition();

CREATE TRIGGER trg_worker_definitions_no_truncate BEFORE TRUNCATE ON agents.worker_definitions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_notices_immutable BEFORE DELETE OR UPDATE ON agents.worker_notices FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_notices_no_truncate BEFORE TRUNCATE ON agents.worker_notices FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_results_append_only BEFORE DELETE OR UPDATE ON agents.worker_results FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_results_no_truncate BEFORE TRUNCATE ON agents.worker_results FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_results_require_started_run BEFORE INSERT ON agents.worker_results FOR EACH ROW EXECUTE FUNCTION agents.require_started_open_run();

CREATE TRIGGER trg_worker_run_bind_rework_source BEFORE INSERT ON agents.worker_runs FOR EACH ROW WHEN (((new.derivation_reason = 'REWORK'::text) OR (new.rework_source_event_id IS NOT NULL))) EXECUTE FUNCTION agents.bind_worker_rework_source();

CREATE TRIGGER trg_worker_run_coordination_completed_outbox AFTER INSERT ON agents.worker_run_events FOR EACH ROW WHEN ((new.coordination_completion_event_id IS NOT NULL)) EXECUTE FUNCTION audit.worker_coordination_completed_outbox();

CREATE TRIGGER trg_worker_run_coordination_completion_id BEFORE INSERT ON agents.worker_run_events FOR EACH ROW WHEN (((new.event_type = 'worker_run.completed'::text) OR (new.coordination_completion_event_id IS NOT NULL))) EXECUTE FUNCTION agents.assign_coordination_completion_event();

CREATE TRIGGER trg_worker_run_event_rework_projection AFTER INSERT ON agents.worker_run_events FOR EACH ROW WHEN ((new.event_type = 'worker_run.rework_required'::text)) EXECUTE FUNCTION agents.require_rework_decision_projection();

CREATE TRIGGER trg_worker_run_event_standard_rework_current AFTER INSERT ON agents.worker_run_events FOR EACH ROW WHEN ((new.event_type = 'worker_run.rework_required'::text)) EXECUTE FUNCTION agents.require_current_standard_rework_evidence();

CREATE TRIGGER trg_worker_run_events_append_only BEFORE DELETE OR UPDATE ON agents.worker_run_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_run_events_no_truncate BEFORE TRUNCATE ON agents.worker_run_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_worker_run_events_sequence AFTER INSERT ON agents.worker_run_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('worker_run_id', 'agents.worker_runs', 'agents.worker_run_events', 'worker_run_id');

CREATE CONSTRAINT TRIGGER trg_worker_run_require_rework_history AFTER INSERT ON agents.worker_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((new.rework_source_event_id IS NOT NULL)) EXECUTE FUNCTION agents.audit_worker_rework_lineage();

CREATE TRIGGER trg_worker_run_rework_source_immutable BEFORE UPDATE OF rework_source_event_id ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('rework_source_event_id');

CREATE CONSTRAINT TRIGGER trg_worker_run_verify_rework_decision AFTER INSERT OR UPDATE OF status ON agents.worker_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((new.status = 'REWORK_REQUIRED'::text)) EXECUTE FUNCTION agents.audit_worker_rework_decision();

CREATE TRIGGER trg_worker_runs_freeze_terminal BEFORE UPDATE ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION platform.freeze_when_status_in('status', 'COMPLETED', 'REWORK_REQUIRED', 'REJECTED', 'UNVERIFIED', 'FAILED', 'TIMED_OUT', 'CANCELLED');

CREATE TRIGGER trg_worker_runs_guard_start BEFORE INSERT OR UPDATE ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION agents.guard_worker_run_start();

CREATE TRIGGER trg_worker_runs_immutable_columns BEFORE UPDATE ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'operation_id', 'task_id', 'worker_definition_version_id', 'derived_from_worker_run_id', 'derivation_reason', 'attempt_number', 'context_package_version_id', 'input_contract_version', 'output_contract_version', 'created_at');

CREATE TRIGGER trg_worker_runs_require_open_operation BEFORE INSERT ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION work.require_open_operation();

CREATE CONSTRAINT TRIGGER trg_worker_runs_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON agents.worker_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'agents.worker_runs', 'agents.worker_run_events', 'worker_run_id');

CREATE CONSTRAINT TRIGGER trg_worker_runs_started_ready AFTER INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION agents.assert_worker_run_started_ready();

CREATE CONSTRAINT TRIGGER trg_worker_runs_starting_requires_lease AFTER INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION execution.require_current_dispatch_lease();

CREATE TRIGGER trg_worker_runs_touch BEFORE UPDATE ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_worker_start_issuance BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs FOR EACH ROW EXECUTE FUNCTION execution.require_worker_start_issuance();

CREATE TRIGGER trg_worker_start_qa_input BEFORE INSERT OR UPDATE OF started_with_readiness_evaluation_id ON agents.worker_runs FOR EACH ROW WHEN (((new.derivation_reason = 'INDEPENDENT_REVIEW'::text) AND (new.started_with_readiness_evaluation_id IS NOT NULL))) EXECUTE FUNCTION execution.require_worker_qa_input_start();

CREATE TRIGGER trg_artifact_events_append_only BEFORE DELETE OR UPDATE ON artifacts.artifact_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_artifact_events_no_truncate BEFORE TRUNCATE ON artifacts.artifact_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_artifact_events_sequence AFTER INSERT ON artifacts.artifact_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('artifact_id', 'artifacts.artifacts', 'artifacts.artifact_events', 'artifact_id');

CREATE TRIGGER trg_artifact_versions_facts BEFORE UPDATE ON artifacts.artifact_versions FOR EACH ROW EXECUTE FUNCTION governance.guard_version_facts('ARTIFACT');

CREATE TRIGGER trg_artifact_versions_immutable_columns BEFORE UPDATE ON artifacts.artifact_versions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'artifact_id', 'version_number', 'schema_version', 'content_ref', 'content_checksum', 'provenance', 'change_reason', 'author_type', 'author_id', 'created_at');

CREATE TRIGGER trg_artifact_versions_initial_state BEFORE INSERT ON artifacts.artifact_versions FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'DRAFT');

CREATE TRIGGER trg_artifact_versions_no_delete BEFORE DELETE ON artifacts.artifact_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_artifact_versions_no_truncate BEFORE TRUNCATE ON artifacts.artifact_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_artifact_versions_status BEFORE UPDATE ON artifacts.artifact_versions FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'DRAFT>GENERATING', 'GENERATING>DRAFT', 'DRAFT>VALIDATION_FAILED', 'GENERATING>VALIDATION_FAILED', 'VALIDATION_FAILED>DRAFT', 'DRAFT>READY_FOR_REVIEW', 'GENERATING>READY_FOR_REVIEW', 'READY_FOR_REVIEW>IN_REVIEW', 'READY_FOR_REVIEW>APPROVED', 'IN_REVIEW>CHANGES_REQUESTED', 'IN_REVIEW>APPROVED', 'IN_REVIEW>REJECTED', 'CHANGES_REQUESTED>DRAFT', 'APPROVED>PUBLISHED', 'APPROVED>SUPERSEDED', 'PUBLISHED>SUPERSEDED', 'DRAFT>ARCHIVED', 'REJECTED>ARCHIVED', 'SUPERSEDED>ARCHIVED');

CREATE CONSTRAINT TRIGGER trg_artifact_versions_version_number AFTER INSERT ON artifacts.artifact_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('artifact_id', 'artifacts.artifacts', 'artifacts.artifact_versions', 'artifact_id');

CREATE TRIGGER trg_artifacts_immutable_columns BEFORE UPDATE ON artifacts.artifacts FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'artifact_type', 'source_of_truth_mode', 'created_at', 'created_by');

CREATE CONSTRAINT TRIGGER trg_artifacts_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON artifacts.artifacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'artifacts.artifacts', 'artifacts.artifact_events', 'artifact_id');

CREATE TRIGGER trg_artifacts_touch BEFORE UPDATE ON artifacts.artifacts FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE CONSTRAINT TRIGGER trg_artifacts_version_number AFTER INSERT OR UPDATE OF last_version_number ON artifacts.artifacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('id', 'artifacts.artifacts', 'artifacts.artifact_versions', 'artifact_id');

CREATE TRIGGER trg_publications_append_only BEFORE DELETE OR UPDATE ON artifacts.publications FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_publications_guard_insert BEFORE INSERT ON artifacts.publications FOR EACH ROW EXECUTE FUNCTION artifacts.guard_publication_insert();

CREATE TRIGGER trg_publications_no_truncate BEFORE TRUNCATE ON artifacts.publications FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_validation_reports_append_only BEFORE DELETE OR UPDATE ON artifacts.validation_reports FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_validation_reports_no_truncate BEFORE TRUNCATE ON artifacts.validation_reports FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_assigned_start_quarantine BEFORE UPDATE ON audit.outbox_events FOR EACH ROW EXECUTE FUNCTION audit.guard_assigned_start_quarantine();

CREATE TRIGGER trg_audit_events_append_only BEFORE DELETE OR UPDATE ON audit.audit_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_audit_events_no_truncate BEFORE TRUNCATE ON audit.audit_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_inbox_checkpoints_advance BEFORE UPDATE ON audit.inbox_checkpoints FOR EACH ROW EXECUTE FUNCTION audit.assert_checkpoint_advances();

CREATE TRIGGER trg_inbox_checkpoints_immutable_columns BEFORE UPDATE ON audit.inbox_checkpoints FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('consumer_name', 'aggregate_type', 'aggregate_id');

CREATE TRIGGER trg_inbox_messages_immutable_columns BEFORE UPDATE ON audit.inbox_messages FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'consumer_name', 'event_id', 'aggregate_type', 'aggregate_id', 'aggregate_sequence', 'payload_hash', 'received_at');

CREATE CONSTRAINT TRIGGER trg_outbox_coordination_completed AFTER INSERT ON audit.outbox_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (((new.aggregate_type = 'WORKER_COORDINATION_REQUEST'::text) AND (new.event_type <> ALL (ARRAY['worker.coordination.requested'::text, 'worker.coordination.decision_recorded'::text])))) EXECUTE FUNCTION audit.worker_coordination_completed_outbox();

CREATE CONSTRAINT TRIGGER trg_outbox_coordination_decision AFTER INSERT ON audit.outbox_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (((new.aggregate_type = 'WORKER_COORDINATION_REQUEST'::text) AND (new.event_type = 'worker.coordination.decision_recorded'::text))) EXECUTE FUNCTION audit.worker_coordination_decision_outbox();

CREATE CONSTRAINT TRIGGER trg_outbox_coordination_requested AFTER INSERT ON audit.outbox_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (((new.aggregate_type = 'WORKER_COORDINATION_REQUEST'::text) AND (new.event_type = 'worker.coordination.requested'::text))) EXECUTE FUNCTION audit.worker_coordination_requested_outbox();

CREATE TRIGGER trg_outbox_dispatch_route_immutable BEFORE UPDATE ON audit.outbox_events FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('dispatch_assignment_id', 'dispatch_namespace');

CREATE TRIGGER trg_outbox_events_immutable_columns BEFORE UPDATE ON audit.outbox_events FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'event_id', 'destination', 'aggregate_type', 'aggregate_id', 'aggregate_sequence', 'event_type', 'schema_version', 'envelope', 'created_at');

CREATE CONSTRAINT TRIGGER trg_outbox_events_matches_event AFTER INSERT ON audit.outbox_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((new.aggregate_type <> 'WORKER_COORDINATION_REQUEST'::text)) EXECUTE FUNCTION audit.assert_outbox_matches_event();

CREATE TRIGGER trg_outbox_events_replay_count_step BEFORE UPDATE ON audit.outbox_events FOR EACH ROW EXECUTE FUNCTION audit.assert_replay_count_step();

CREATE TRIGGER trg_context_package_items_append_only BEFORE DELETE OR UPDATE ON context.context_package_items FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_context_package_items_complete AFTER INSERT ON context.context_package_items DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION context.assert_package_version_complete('context_package_version_id');

CREATE TRIGGER trg_context_package_items_guard_insert BEFORE INSERT ON context.context_package_items FOR EACH ROW EXECUTE FUNCTION context.guard_item_insert();

CREATE TRIGGER trg_context_package_items_no_truncate BEFORE TRUNCATE ON context.context_package_items FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_context_package_versions_append_only BEFORE DELETE OR UPDATE ON context.context_package_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_context_package_versions_complete AFTER INSERT ON context.context_package_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION context.assert_package_version_complete('id');

CREATE TRIGGER trg_context_package_versions_creation_transaction BEFORE INSERT ON context.context_package_versions FOR EACH ROW EXECUTE FUNCTION context.stamp_creation_transaction();

CREATE TRIGGER trg_context_package_versions_no_truncate BEFORE TRUNCATE ON context.context_package_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_context_package_versions_version_number AFTER INSERT ON context.context_package_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('context_package_id', 'context.context_packages', 'context.context_package_versions', 'context_package_id');

CREATE TRIGGER trg_context_packages_immutable_columns BEFORE UPDATE ON context.context_packages FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'epic_id', 'task_id', 'created_at', 'created_by');

CREATE TRIGGER trg_context_packages_touch BEFORE UPDATE ON context.context_packages FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE CONSTRAINT TRIGGER trg_context_packages_version_number AFTER INSERT OR UPDATE OF last_version_number ON context.context_packages DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('id', 'context.context_packages', 'context.context_package_versions', 'context_package_id');

CREATE TRIGGER trg_assumptions_immutable_columns BEFORE UPDATE ON decisions.assumptions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_assumptions_touch BEFORE UPDATE ON decisions.assumptions FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_conflicts_immutable_columns BEFORE UPDATE ON decisions.conflicts FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_conflicts_plan_completeness BEFORE INSERT OR DELETE OR UPDATE ON decisions.conflicts FOR EACH ROW EXECUTE FUNCTION decisions.fence_plan_completeness();

CREATE TRIGGER trg_conflicts_touch BEFORE UPDATE ON decisions.conflicts FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_decisions_immutable_columns BEFORE UPDATE ON decisions.decisions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_decisions_touch BEFORE UPDATE ON decisions.decisions FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_hypotheses_immutable_columns BEFORE UPDATE ON decisions.hypotheses FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_hypotheses_touch BEFORE UPDATE ON decisions.hypotheses FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_issues_immutable_columns BEFORE UPDATE ON decisions.issues FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_issues_touch BEFORE UPDATE ON decisions.issues FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_risks_immutable_columns BEFORE UPDATE ON decisions.risks FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_risks_touch BEFORE UPDATE ON decisions.risks FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_unknowns_immutable_columns BEFORE UPDATE ON decisions.unknowns FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at', 'created_by');

CREATE TRIGGER trg_unknowns_plan_completeness BEFORE INSERT OR DELETE OR UPDATE ON decisions.unknowns FOR EACH ROW EXECUTE FUNCTION decisions.fence_plan_completeness();

CREATE TRIGGER trg_unknowns_touch BEFORE UPDATE ON decisions.unknowns FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_assigned_worker_model_hold_bindings_immutable BEFORE DELETE OR UPDATE ON execution.assigned_worker_model_hold_bindings FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_assigned_worker_model_hold_bindings_no_truncate BEFORE TRUNCATE ON execution.assigned_worker_model_hold_bindings FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_product_model_budget_reservations_immutable BEFORE DELETE OR UPDATE ON execution.product_model_budget_reservations FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_product_model_budget_settlements_immutable BEFORE DELETE OR UPDATE ON execution.product_model_budget_settlements FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_check_results_append_only BEFORE DELETE OR UPDATE ON execution.readiness_check_results FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_check_results_no_truncate BEFORE TRUNCATE ON execution.readiness_check_results FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_check_results_same_transaction BEFORE INSERT ON execution.readiness_check_results FOR EACH ROW EXECUTE FUNCTION execution.guard_check_result_insert();

CREATE TRIGGER trg_readiness_dispatch_leases_immutable BEFORE DELETE OR UPDATE ON execution.readiness_dispatch_leases FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_error_outcome BEFORE INSERT ON execution.readiness_evaluations FOR EACH ROW EXECUTE FUNCTION execution.guard_readiness_error_outcome();

CREATE TRIGGER trg_readiness_evaluation_events_immutable BEFORE DELETE OR UPDATE ON execution.readiness_evaluation_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_readiness_evaluation_events_sequence AFTER INSERT ON execution.readiness_evaluation_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('evaluation_id', 'execution.readiness_event_streams', 'execution.readiness_evaluation_events', 'evaluation_id');

CREATE TRIGGER trg_readiness_evaluations_append_only BEFORE DELETE OR UPDATE ON execution.readiness_evaluations FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_evaluations_lock_run BEFORE INSERT ON execution.readiness_evaluations FOR EACH ROW EXECUTE FUNCTION execution.lock_run_for_evaluation();

CREATE TRIGGER trg_readiness_evaluations_no_truncate BEFORE TRUNCATE ON execution.readiness_evaluations FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_readiness_event_streams_keep_id BEFORE UPDATE ON execution.readiness_event_streams FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id');

CREATE CONSTRAINT TRIGGER trg_readiness_event_streams_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON execution.readiness_event_streams DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'execution.readiness_event_streams', 'execution.readiness_evaluation_events', 'evaluation_id');

CREATE TRIGGER trg_worker_budget_reservations_immutable BEFORE DELETE OR UPDATE ON execution.worker_budget_reservations FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_budget_settlements_immutable BEFORE DELETE OR UPDATE ON execution.worker_budget_settlements FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_notice_submission_receipts_immutable BEFORE DELETE OR UPDATE ON execution.worker_notice_submission_receipts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_notice_submission_receipts_no_truncate BEFORE TRUNCATE ON execution.worker_notice_submission_receipts FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_result_input_scope_coordination_envelope BEFORE INSERT ON execution.worker_result_input_scopes FOR EACH ROW WHEN ((new.worker_envelope IS NOT NULL)) EXECUTE FUNCTION execution.check_worker_envelope_coordination();

CREATE TRIGGER trg_worker_result_input_scope_exact BEFORE INSERT ON execution.worker_result_input_scopes FOR EACH ROW EXECUTE FUNCTION execution.check_worker_result_input_scope();

CREATE TRIGGER trg_worker_result_input_scope_immutable BEFORE DELETE OR UPDATE OR TRUNCATE ON execution.worker_result_input_scopes FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_result_input_scope_qa BEFORE INSERT ON execution.worker_result_input_scopes FOR EACH ROW EXECUTE FUNCTION execution.check_worker_qa_input_scope();

CREATE TRIGGER trg_worker_result_input_scope_qa_envelope BEFORE INSERT ON execution.worker_result_input_scopes FOR EACH ROW WHEN ((new.qa_envelope IS NOT NULL)) EXECUTE FUNCTION execution.check_worker_qa_envelope();

CREATE CONSTRAINT TRIGGER trg_worker_result_input_scope_start AFTER INSERT ON execution.worker_result_input_scopes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION execution.require_worker_result_input_start();

CREATE TRIGGER trg_worker_result_submission_receipts_immutable BEFORE DELETE OR UPDATE ON execution.worker_result_submission_receipts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_run_budgets_immutable BEFORE DELETE OR UPDATE ON execution.worker_run_budgets FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_run_grant_revocation_final BEFORE UPDATE ON execution.worker_run_grants FOR EACH ROW WHEN ((old.revoked_at IS NOT NULL)) EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_approvals_append_only BEFORE DELETE OR UPDATE ON governance.approvals FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_approvals_guard_insert BEFORE INSERT ON governance.approvals FOR EACH ROW EXECUTE FUNCTION governance.guard_approval_insert();

CREATE TRIGGER trg_approvals_no_truncate BEFORE TRUNCATE ON governance.approvals FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_baseline_events_append_only BEFORE DELETE OR UPDATE ON governance.baseline_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_baseline_events_no_truncate BEFORE TRUNCATE ON governance.baseline_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_baseline_events_sequence AFTER INSERT ON governance.baseline_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('baseline_id', 'governance.baselines', 'governance.baseline_events', 'baseline_id');

CREATE TRIGGER trg_baseline_items_append_only BEFORE DELETE OR UPDATE ON governance.baseline_items FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_baseline_items_complete AFTER INSERT ON governance.baseline_items DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION governance.assert_baseline_complete('baseline_id');

CREATE TRIGGER trg_baseline_items_guard_insert BEFORE INSERT ON governance.baseline_items FOR EACH ROW EXECUTE FUNCTION governance.guard_baseline_item_insert();

CREATE TRIGGER trg_baseline_items_no_truncate BEFORE TRUNCATE ON governance.baseline_items FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_baselines_append_only BEFORE DELETE OR UPDATE ON governance.baselines FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_baselines_approved AFTER INSERT ON governance.baselines DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION governance.assert_baseline_approved();

CREATE CONSTRAINT TRIGGER trg_baselines_complete AFTER INSERT ON governance.baselines DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION governance.assert_baseline_complete('id');

CREATE TRIGGER trg_baselines_guard_insert BEFORE INSERT ON governance.baselines FOR EACH ROW EXECUTE FUNCTION governance.guard_baseline_insert();

CREATE TRIGGER trg_baselines_no_truncate BEFORE TRUNCATE ON governance.baselines FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_baselines_sequence AFTER INSERT ON governance.baselines DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'governance.baselines', 'governance.baseline_events', 'baseline_id');

CREATE TRIGGER trg_change_request_events_append_only BEFORE DELETE OR UPDATE ON governance.change_request_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_change_request_events_no_truncate BEFORE TRUNCATE ON governance.change_request_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_change_request_events_sequence AFTER INSERT ON governance.change_request_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('change_request_id', 'governance.change_requests', 'governance.change_request_events', 'change_request_id');

CREATE TRIGGER trg_change_requests_immutable_columns BEFORE UPDATE ON governance.change_requests FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'display_number', 'requested_by', 'created_at');

CREATE CONSTRAINT TRIGGER trg_change_requests_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON governance.change_requests DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'governance.change_requests', 'governance.change_request_events', 'change_request_id');

CREATE TRIGGER trg_change_requests_touch BEFORE UPDATE ON governance.change_requests FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_manager_proposal_decisions_immutable BEFORE DELETE OR UPDATE ON governance.manager_proposal_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_manager_worker_result_decisions_binding BEFORE INSERT ON governance.manager_worker_result_decisions FOR EACH ROW EXECUTE FUNCTION governance.check_manager_worker_result_decision();

CREATE TRIGGER trg_manager_worker_result_decisions_immutable BEFORE DELETE OR UPDATE ON governance.manager_worker_result_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_manager_worker_result_decisions_no_truncate BEFORE TRUNCATE ON governance.manager_worker_result_decisions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_version_decisions_immutable BEFORE DELETE OR UPDATE ON governance.plan_version_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_worker_readiness_assignment BEFORE INSERT ON governance.plan_worker_readiness_decisions FOR EACH ROW EXECUTE FUNCTION governance.check_plan_worker_readiness_assignment();

CREATE TRIGGER trg_plan_worker_readiness_immutable BEFORE DELETE OR UPDATE ON governance.plan_worker_readiness_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_worker_readiness_no_truncate BEFORE TRUNCATE ON governance.plan_worker_readiness_decisions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_reviews_append_only BEFORE DELETE OR UPDATE ON governance.reviews FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_reviews_no_truncate BEFORE TRUNCATE ON governance.reviews FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_controls_scope BEFORE INSERT ON governance.rule_runtime_controls FOR EACH ROW EXECUTE FUNCTION governance.guard_rule_record_scope();

CREATE TRIGGER trg_rule_evaluations_append_only BEFORE DELETE OR UPDATE ON governance.rule_evaluations FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_evaluations_no_truncate BEFORE TRUNCATE ON governance.rule_evaluations FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_exception_revocations_append_only BEFORE DELETE OR UPDATE ON governance.rule_exception_revocations FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_exception_revocations_no_truncate BEFORE TRUNCATE ON governance.rule_exception_revocations FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_exceptions_append_only BEFORE DELETE OR UPDATE ON governance.rule_exceptions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_exceptions_no_truncate BEFORE TRUNCATE ON governance.rule_exceptions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_exceptions_scope BEFORE INSERT ON governance.rule_exceptions FOR EACH ROW EXECUTE FUNCTION governance.guard_rule_record_scope();

CREATE TRIGGER trg_rule_runtime_controls_append_only BEFORE DELETE OR UPDATE ON governance.rule_runtime_controls FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_runtime_controls_no_truncate BEFORE TRUNCATE ON governance.rule_runtime_controls FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_validation_reports_append_only BEFORE DELETE OR UPDATE ON governance.rule_validation_reports FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_validation_reports_no_truncate BEFORE TRUNCATE ON governance.rule_validation_reports FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_validation_scope BEFORE INSERT ON governance.rule_validation_reports FOR EACH ROW EXECUTE FUNCTION governance.guard_rule_record_scope();

CREATE TRIGGER trg_rule_versions_approver BEFORE INSERT OR UPDATE ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION governance.guard_rule_approver();

CREATE TRIGGER trg_rule_versions_immutable_columns BEFORE UPDATE ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'rule_id', 'level', 'organization_id', 'project_id', 'version_number', 'condition', 'action', 'applicability', 'rationale', 'author_type', 'author_id', 'created_at');

CREATE TRIGGER trg_rule_versions_initial_state BEFORE INSERT ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'DRAFT', 'approver_user_id', 'approved_at', 'valid_from', 'valid_to');

CREATE TRIGGER trg_rule_versions_no_delete BEFORE DELETE ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_rule_versions_status BEFORE UPDATE ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'DRAFT>PROPOSED', 'DRAFT>REJECTED', 'PROPOSED>APPROVED', 'PROPOSED>REJECTED', 'APPROVED>RETIRED');

CREATE TRIGGER trg_rule_versions_write_once BEFORE UPDATE ON governance.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('approver_user_id', 'approved_at', 'valid_from', 'valid_to');

CREATE TRIGGER trg_rules_immutable_columns BEFORE UPDATE ON governance.rules FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'level', 'organization_id', 'project_id', 'rule_key', 'created_at', 'created_by');

CREATE TRIGGER trg_rules_touch BEFORE UPDATE ON governance.rules FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_worker_manager_rework_review_audit AFTER INSERT ON governance.worker_manager_rework_reviews FOR EACH ROW EXECUTE FUNCTION governance.audit_worker_manager_rework_review();

CREATE TRIGGER trg_worker_manager_rework_review_scope BEFORE INSERT ON governance.worker_manager_rework_reviews FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_manager_rework_review();

CREATE TRIGGER trg_worker_manager_rework_reviews_immutable BEFORE DELETE OR UPDATE OR TRUNCATE ON governance.worker_manager_rework_reviews FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_result_reviews_immutable BEFORE DELETE OR UPDATE ON governance.worker_result_reviews FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_result_verifications_evidence BEFORE INSERT ON governance.worker_result_verifications FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_result_verification();

CREATE TRIGGER trg_worker_result_verifications_immutable BEFORE DELETE OR UPDATE ON governance.worker_result_verifications FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_result_verifications_lock_source BEFORE INSERT ON governance.worker_result_verifications FOR EACH ROW EXECUTE FUNCTION governance.lock_worker_review_source();

CREATE TRIGGER trg_worker_review_blind_first BEFORE INSERT ON governance.worker_review_disclosures FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_disclosure();

CREATE TRIGGER trg_worker_review_disclosures_immutable BEFORE DELETE OR UPDATE ON governance.worker_review_disclosures FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_review_findings_immutable BEFORE DELETE OR UPDATE ON governance.worker_review_findings FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_review_lock_source BEFORE INSERT ON governance.worker_result_reviews FOR EACH ROW EXECUTE FUNCTION governance.lock_worker_review_source();

CREATE TRIGGER trg_worker_review_prestart BEFORE INSERT ON governance.worker_result_reviews FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_schedule();

CREATE TRIGGER trg_worker_review_started_gate BEFORE INSERT ON governance.worker_review_findings FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_review_finding();

CREATE TRIGGER trg_worker_verification_plans_immutable BEFORE DELETE OR UPDATE ON governance.worker_verification_plans FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_verification_plans_no_truncate BEFORE TRUNCATE ON governance.worker_verification_plans FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_verification_plans_source BEFORE INSERT ON governance.worker_verification_plans FOR EACH ROW EXECUTE FUNCTION governance.guard_worker_verification_plan();

CREATE TRIGGER trg_credentials_immutable_columns BEFORE UPDATE ON iam.credentials FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'user_id');

CREATE TRIGGER trg_credentials_touch BEFORE UPDATE ON iam.credentials FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_mfa_factors_immutable_columns BEFORE UPDATE ON iam.mfa_factors FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'user_id');

CREATE TRIGGER trg_mfa_factors_revoked_terminal BEFORE UPDATE ON iam.mfa_factors FOR EACH ROW EXECUTE FUNCTION platform.keep_terminal_status('REVOKED');

CREATE TRIGGER trg_mfa_factors_step_monotonic BEFORE UPDATE ON iam.mfa_factors FOR EACH ROW EXECUTE FUNCTION platform.keep_non_decreasing('last_used_step');

CREATE TRIGGER trg_mfa_factors_touch BEFORE UPDATE ON iam.mfa_factors FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_mfa_recovery_codes_immutable_columns BEFORE UPDATE ON iam.mfa_recovery_codes FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'user_id', 'code_digest');

CREATE TRIGGER trg_mfa_recovery_codes_touch BEFORE UPDATE ON iam.mfa_recovery_codes FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_mfa_recovery_codes_write_once BEFORE UPDATE ON iam.mfa_recovery_codes FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('used_at');

CREATE TRIGGER trg_service_identities_immutable_columns BEFORE UPDATE ON iam.service_identities FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'service_kind');

CREATE TRIGGER trg_service_identities_touch BEFORE UPDATE ON iam.service_identities FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_sessions_immutable_columns BEFORE UPDATE ON iam.sessions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'user_id', 'session_digest', 'csrf_digest', 'absolute_expires_at', 'created_at');

CREATE TRIGGER trg_sessions_touch BEFORE UPDATE ON iam.sessions FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_sessions_write_once BEFORE UPDATE ON iam.sessions FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('revoked_at', 'revoked_reason');

CREATE TRIGGER trg_users_immutable_columns BEFORE UPDATE ON iam.users FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id');

CREATE TRIGGER trg_users_touch BEFORE UPDATE ON iam.users FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_extraction_records_freeze_finished BEFORE UPDATE ON knowledge.extraction_records FOR EACH ROW EXECUTE FUNCTION platform.freeze_when_status_in('status', 'SUCCEEDED', 'PARTIAL', 'FAILED');

CREATE TRIGGER trg_extraction_records_immutable_columns BEFORE UPDATE ON knowledge.extraction_records FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'source_version_id', 'pipeline_name', 'pipeline_version', 'parser_version', 'attempt', 'tool_ref', 'input_version_refs', 'operation_id', 'started_at', 'created_by');

CREATE TRIGGER trg_extraction_records_initial_state BEFORE INSERT ON knowledge.extraction_records FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'STARTED', 'completed_at', 'error_code');

CREATE TRIGGER trg_extraction_records_status BEFORE UPDATE ON knowledge.extraction_records FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'STARTED>SUCCEEDED', 'STARTED>PARTIAL', 'STARTED>FAILED');

CREATE TRIGGER trg_operation_events_append_only BEFORE DELETE OR UPDATE ON operations.operation_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_operation_events_no_truncate BEFORE TRUNCATE ON operations.operation_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_operation_events_sequence AFTER INSERT ON operations.operation_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('operation_id', 'operations.operations', 'operations.operation_events', 'operation_id');

CREATE TRIGGER trg_operations_freeze_terminal BEFORE UPDATE ON operations.operations FOR EACH ROW EXECUTE FUNCTION platform.freeze_when_status_in('status', 'SUCCEEDED', 'PARTIALLY_SUCCEEDED', 'FAILED', 'CANCELLED');

CREATE TRIGGER trg_operations_immutable_columns BEFORE UPDATE ON operations.operations FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'parent_operation_id', 'operation_type', 'initiator_type', 'initiator_id', 'idempotency_scope', 'request_fingerprint', 'correlation_id', 'completion_policy_version', 'completion_policy_snapshot', 'created_at');

CREATE CONSTRAINT TRIGGER trg_operations_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON operations.operations DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'operations.operations', 'operations.operation_events', 'operation_id');

CREATE TRIGGER trg_operations_touch BEFORE UPDATE ON operations.operations FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_memberships_immutable_columns BEFORE UPDATE ON organization.memberships FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'user_id');

CREATE TRIGGER trg_memberships_revoked_terminal BEFORE UPDATE ON organization.memberships FOR EACH ROW EXECUTE FUNCTION platform.keep_terminal_status('REVOKED');

CREATE TRIGGER trg_memberships_touch BEFORE UPDATE ON organization.memberships FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_organizations_immutable_columns BEFORE UPDATE ON organization.organizations FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id');

CREATE TRIGGER trg_organizations_touch BEFORE UPDATE ON organization.organizations FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_bootstrap_state_append_only BEFORE DELETE OR UPDATE ON platform.bootstrap_state FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_bootstrap_state_no_truncate BEFORE TRUNCATE ON platform.bootstrap_state FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_display_number_counters_advance BEFORE UPDATE ON platform.display_number_counters FOR EACH ROW EXECUTE FUNCTION platform.advance_by_one('last_number');

CREATE TRIGGER trg_display_number_counters_immutable_columns BEFORE UPDATE ON platform.display_number_counters FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('organization_id', 'project_id', 'counter_kind');

CREATE TRIGGER trg_idempotency_records_freeze_finished BEFORE UPDATE ON platform.idempotency_records FOR EACH ROW EXECUTE FUNCTION platform.freeze_when_status_in('status', 'COMPLETED', 'REJECTED');

CREATE TRIGGER trg_idempotency_records_immutable_columns BEFORE UPDATE ON platform.idempotency_records FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'scope_type', 'scope_id', 'key_digest', 'key_id', 'request_fingerprint', 'created_at', 'expires_at');

CREATE TRIGGER trg_llm_poc_attempts_append_only BEFORE DELETE ON platform.llm_poc_attempts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_attempts_no_truncate BEFORE TRUNCATE ON platform.llm_poc_attempts FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_budget_accounts_append_only BEFORE DELETE ON platform.llm_poc_budget_accounts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_budget_accounts_no_truncate BEFORE TRUNCATE ON platform.llm_poc_budget_accounts FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_budget_audit_append_only BEFORE DELETE OR UPDATE ON platform.llm_poc_budget_audit FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_budget_audit_no_truncate BEFORE TRUNCATE ON platform.llm_poc_budget_audit FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_settlements_append_only BEFORE DELETE OR UPDATE ON platform.llm_poc_settlements FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_llm_poc_settlements_no_truncate BEFORE TRUNCATE ON platform.llm_poc_settlements FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_lpa_guard BEFORE INSERT OR UPDATE ON platform.llm_poc_attempts FOR EACH ROW EXECUTE FUNCTION platform.guard_llm_poc_attempt();

CREATE TRIGGER trg_lpba_guard BEFORE UPDATE ON platform.llm_poc_budget_accounts FOR EACH ROW EXECUTE FUNCTION platform.guard_llm_poc_account();

CREATE TRIGGER trg_lps_finish AFTER INSERT ON platform.llm_poc_settlements FOR EACH ROW EXECUTE FUNCTION platform.finish_llm_poc_settlement();

CREATE TRIGGER trg_lps_guard BEFORE INSERT ON platform.llm_poc_settlements FOR EACH ROW EXECUTE FUNCTION platform.guard_llm_poc_settlement();

CREATE TRIGGER trg_mac_guard BEFORE UPDATE ON platform.model_admission_controls FOR EACH ROW EXECUTE FUNCTION platform.guard_model_admission_control();

CREATE TRIGGER trg_mac_reapproval_generation BEFORE UPDATE ON platform.model_admission_controls FOR EACH ROW EXECUTE FUNCTION platform.guard_admission_reapproval_generation();

CREATE TRIGGER trg_manager_epic_context_immutable BEFORE DELETE OR UPDATE ON platform.manager_epic_context_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_manager_epic_context_no_truncate BEFORE TRUNCATE ON platform.manager_epic_context_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_mcall_guard BEFORE INSERT OR UPDATE ON platform.model_admission_calls FOR EACH ROW EXECUTE FUNCTION platform.guard_model_admission_call();

CREATE TRIGGER trg_model_admission_audit_append_only BEFORE DELETE OR UPDATE ON platform.model_admission_audit FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_audit_no_truncate BEFORE TRUNCATE ON platform.model_admission_audit FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_calls_no_delete BEFORE DELETE ON platform.model_admission_calls FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_calls_no_truncate BEFORE TRUNCATE ON platform.model_admission_calls FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_controls_no_delete BEFORE DELETE ON platform.model_admission_controls FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_controls_no_truncate BEFORE TRUNCATE ON platform.model_admission_controls FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_decisions_append_only BEFORE DELETE OR UPDATE ON platform.model_admission_decisions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_decisions_no_truncate BEFORE TRUNCATE ON platform.model_admission_decisions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_operators_append_only BEFORE DELETE OR UPDATE ON platform.model_admission_operators FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_operators_no_truncate BEFORE TRUNCATE ON platform.model_admission_operators FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_versions_append_only BEFORE DELETE OR UPDATE ON platform.model_admission_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_admission_versions_no_truncate BEFORE TRUNCATE ON platform.model_admission_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_model_dispatch_audit BEFORE INSERT ON platform.model_admission_audit FOR EACH ROW WHEN ((new.event_type <> 'BEGIN'::text)) EXECUTE FUNCTION platform.guard_model_dispatch_audit();

CREATE TRIGGER trg_model_profiles_guard BEFORE INSERT OR DELETE OR UPDATE ON platform.model_profiles FOR EACH ROW EXECUTE FUNCTION platform.guard_model_profile();

CREATE TRIGGER trg_model_profiles_lifecycle_fence BEFORE UPDATE ON platform.model_profiles FOR EACH ROW EXECUTE FUNCTION platform.fence_model_profile_lifecycle();

CREATE TRIGGER trg_model_profiles_no_truncate BEFORE TRUNCATE ON platform.model_profiles FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_operation_assignment_binding BEFORE UPDATE ON platform.operation_execution_assignments FOR EACH ROW EXECUTE FUNCTION platform.keep_operation_assignment_binding();

CREATE TRIGGER trg_plan_coordination_delivery_immutable BEFORE DELETE OR UPDATE ON platform.plan_coordination_deliveries FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_coordination_delivery_no_truncate BEFORE TRUNCATE ON platform.plan_coordination_deliveries FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_coordination_delivery_target BEFORE INSERT ON platform.plan_coordination_deliveries FOR EACH ROW EXECUTE FUNCTION platform.check_plan_coordination_delivery_target();

CREATE TRIGGER trg_plan_dispatch_wake_identity BEFORE UPDATE ON platform.plan_dispatch_wakes FOR EACH ROW EXECUTE FUNCTION platform.keep_plan_dispatch_wake_identity();

CREATE TRIGGER trg_plan_dispatch_wake_no_delete BEFORE DELETE ON platform.plan_dispatch_wakes FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_dispatch_wake_no_truncate BEFORE TRUNCATE ON platform.plan_dispatch_wakes FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_require_model_dispatch_audit AFTER UPDATE ON platform.model_admission_calls DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((old.dispatch_phase <> 'LEGACY'::text)) EXECUTE FUNCTION platform.require_model_dispatch_audit();

CREATE TRIGGER trg_task_issuance_receipts_immutable BEFORE DELETE OR UPDATE ON platform.task_issuance_receipts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_activity_receipt_immutable BEFORE DELETE OR UPDATE ON platform.worker_activity_receipts FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_worker_dispatch_assignment_immutable BEFORE DELETE OR UPDATE ON platform.worker_dispatch_assignments FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_notification_delivery_publish_once BEFORE UPDATE ON project.notification_deliveries FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('published_at');

CREATE TRIGGER trg_notification_events_immutable BEFORE DELETE OR UPDATE ON project.notification_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_project_events_append_only BEFORE DELETE OR UPDATE ON project.project_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_project_events_no_truncate BEFORE TRUNCATE ON project.project_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_project_events_sequence AFTER INSERT ON project.project_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('project_id', 'project.projects', 'project.project_events', 'project_id');

CREATE TRIGGER trg_project_memberships_immutable_columns BEFORE UPDATE ON project.project_memberships FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'user_id');

CREATE TRIGGER trg_project_memberships_revoked_terminal BEFORE UPDATE ON project.project_memberships FOR EACH ROW EXECUTE FUNCTION platform.keep_terminal_status('REVOKED');

CREATE TRIGGER trg_project_memberships_touch BEFORE UPDATE ON project.project_memberships FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_projects_immutable_columns BEFORE UPDATE ON project.projects FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id');

CREATE CONSTRAINT TRIGGER trg_projects_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON project.projects DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'project.projects', 'project.project_events', 'project_id');

CREATE TRIGGER trg_projects_touch BEFORE UPDATE ON project.projects FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_requirement_events_append_only BEFORE DELETE OR UPDATE ON requirements.requirement_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_requirement_events_no_truncate BEFORE TRUNCATE ON requirements.requirement_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_requirement_events_sequence AFTER INSERT ON requirements.requirement_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('requirement_id', 'requirements.requirements', 'requirements.requirement_events', 'requirement_id');

CREATE TRIGGER trg_requirement_versions_facts BEFORE UPDATE ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION governance.guard_version_facts('REQUIREMENT');

CREATE TRIGGER trg_requirement_versions_immutable_columns BEFORE UPDATE ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'requirement_id', 'version_number', 'requirement_type', 'declared_type_text', 'statement', 'rationale', 'priority', 'acceptance_criteria', 'constraints_info', 'provenance_refs', 'change_reason', 'author_type', 'author_id', 'created_at');

CREATE TRIGGER trg_requirement_versions_initial_state BEFORE INSERT ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'EXTRACTED,CANDIDATE', 'confirmed_by', 'confirmed_at');

CREATE TRIGGER trg_requirement_versions_no_delete BEFORE DELETE ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_requirement_versions_no_truncate BEFORE TRUNCATE ON requirements.requirement_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_requirement_versions_status BEFORE UPDATE ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'EXTRACTED>CANDIDATE', 'EXTRACTED>CONFIRMED', 'EXTRACTED>REJECTED', 'EXTRACTED>SUPERSEDED', 'CANDIDATE>CONFIRMED', 'CANDIDATE>REJECTED', 'CANDIDATE>SUPERSEDED', 'CONFIRMED>APPROVED', 'CONFIRMED>REJECTED', 'CONFIRMED>SUPERSEDED', 'APPROVED>IN_BASELINE', 'APPROVED>SUPERSEDED', 'IN_BASELINE>SUPERSEDED');

CREATE CONSTRAINT TRIGGER trg_requirement_versions_version_number AFTER INSERT ON requirements.requirement_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('requirement_id', 'requirements.requirements', 'requirements.requirement_versions', 'requirement_id');

CREATE TRIGGER trg_requirement_versions_write_once BEFORE UPDATE ON requirements.requirement_versions FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('confirmed_by', 'confirmed_at');

CREATE TRIGGER trg_requirements_immutable_columns BEFORE UPDATE ON requirements.requirements FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'display_number', 'created_at', 'created_by');

CREATE CONSTRAINT TRIGGER trg_requirements_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON requirements.requirements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'requirements.requirements', 'requirements.requirement_events', 'requirement_id');

CREATE TRIGGER trg_requirements_touch BEFORE UPDATE ON requirements.requirements FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE CONSTRAINT TRIGGER trg_requirements_version_number AFTER INSERT OR UPDATE OF last_version_number ON requirements.requirements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('id', 'requirements.requirements', 'requirements.requirement_versions', 'requirement_id');

CREATE TRIGGER trg_source_events_append_only BEFORE DELETE OR UPDATE ON sources.source_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_source_events_no_truncate BEFORE TRUNCATE ON sources.source_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_source_events_sequence AFTER INSERT ON sources.source_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('source_id', 'sources.sources', 'sources.source_events', 'source_id');

CREATE TRIGGER trg_source_versions_append_only BEFORE DELETE OR UPDATE ON sources.source_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_source_versions_guard_insert BEFORE INSERT ON sources.source_versions FOR EACH ROW EXECUTE FUNCTION sources.guard_source_version_insert();

CREATE TRIGGER trg_source_versions_no_truncate BEFORE TRUNCATE ON sources.source_versions FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_source_versions_version_number AFTER INSERT ON sources.source_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('source_id', 'sources.sources', 'sources.source_versions', 'source_id');

CREATE TRIGGER trg_sources_immutable_columns BEFORE UPDATE ON sources.sources FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'source_kind', 'created_at', 'created_by');

CREATE CONSTRAINT TRIGGER trg_sources_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON sources.sources DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'sources.sources', 'sources.source_events', 'source_id');

CREATE TRIGGER trg_sources_touch BEFORE UPDATE ON sources.sources FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE CONSTRAINT TRIGGER trg_sources_version_number AFTER INSERT OR UPDATE OF last_version_number ON sources.sources DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_version_number_contiguous('id', 'sources.sources', 'sources.source_versions', 'source_id');

CREATE TRIGGER trg_uploads_freeze_finished BEFORE UPDATE ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.freeze_when_status_in('status', 'VERIFIED', 'REJECTED', 'EXPIRED');

CREATE TRIGGER trg_uploads_immutable_columns BEFORE UPDATE ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'source_id', 'object_key', 'declared_media_type', 'declared_size_bytes', 'declared_sha256', 'expires_at', 'created_at', 'created_by');

CREATE TRIGGER trg_uploads_initial_state BEFORE INSERT ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'PENDING', 'actual_size_bytes', 'verified_sha256', 'finalized_at', 'rejection_code');

CREATE TRIGGER trg_uploads_status BEFORE UPDATE ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'PENDING>UPLOADED', 'PENDING>REJECTED', 'PENDING>EXPIRED', 'UPLOADED>VERIFIED', 'UPLOADED>REJECTED', 'UPLOADED>EXPIRED');

CREATE TRIGGER trg_uploads_touch BEFORE UPDATE ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_uploads_write_once BEFORE UPDATE ON sources.uploads FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('actual_size_bytes', 'verified_sha256', 'finalized_at', 'rejection_code');

CREATE TRIGGER trg_traceability_links_endpoints BEFORE INSERT ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION traceability.assert_endpoint_exists();

CREATE TRIGGER trg_traceability_links_immutable_columns BEFORE UPDATE ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'epic_id', 'source_object_type', 'source_object_id', 'target_object_type', 'target_object_id', 'link_type', 'origin', 'created_by', 'created_at');

CREATE TRIGGER trg_traceability_links_initial_state BEFORE INSERT ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION platform.require_initial_state('status', 'PROPOSED', 'confirmed_by', 'confirmed_at', 'superseded_at');

CREATE TRIGGER trg_traceability_links_status BEFORE UPDATE ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION platform.guard_status_transition('status', 'PROPOSED>CONFIRMED', 'PROPOSED>REJECTED', 'PROPOSED>SUPERSEDED', 'CONFIRMED>SUPERSEDED');

CREATE TRIGGER trg_traceability_links_touch BEFORE UPDATE ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_traceability_links_write_once BEFORE UPDATE ON traceability.traceability_links FOR EACH ROW EXECUTE FUNCTION platform.forbid_unset('confirmed_by', 'confirmed_at', 'superseded_at');

CREATE TRIGGER trg_epic_events_append_only BEFORE DELETE OR UPDATE ON work.epic_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_epic_events_no_truncate BEFORE TRUNCATE ON work.epic_events FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_epic_events_sequence AFTER INSERT ON work.epic_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('epic_id', 'work.epics', 'work.epic_events', 'epic_id');

CREATE TRIGGER trg_epics_immutable_columns BEFORE UPDATE ON work.epics FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'created_at');

CREATE CONSTRAINT TRIGGER trg_epics_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON work.epics DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'work.epics', 'work.epic_events', 'epic_id');

CREATE TRIGGER trg_epics_touch BEFORE UPDATE ON work.epics FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

CREATE TRIGGER trg_manager_interaction_attachments_immutable BEFORE DELETE OR UPDATE ON work.manager_interaction_attachments FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_manager_interaction_attachments_sealed BEFORE INSERT ON work.manager_interaction_attachments FOR EACH ROW EXECUTE FUNCTION work.require_unsealed_interaction();

CREATE TRIGGER trg_manager_interaction_body_immutable BEFORE UPDATE ON work.manager_interactions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'epic_id', 'operation_id', 'author_id', 'message', 'expected_response_mode', 'created_at');

CREATE TRIGGER trg_manager_interaction_events_immutable BEFORE DELETE OR UPDATE ON work.manager_interaction_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_manager_interaction_events_sequence AFTER INSERT ON work.manager_interaction_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('interaction_id', 'work.manager_interactions', 'work.manager_interaction_events', 'interaction_id');

CREATE TRIGGER trg_manager_interactions_no_delete BEFORE DELETE ON work.manager_interactions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_manager_interactions_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON work.manager_interactions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'work.manager_interactions', 'work.manager_interaction_events', 'interaction_id');

CREATE TRIGGER trg_manager_proposal_versions_immutable BEFORE DELETE OR UPDATE ON work.manager_proposal_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_manager_question_journal_immutable BEFORE DELETE OR UPDATE ON work.manager_question_journal FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_executions_immutable BEFORE DELETE OR UPDATE ON work.plan_executions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_item_tasks_immutable BEFORE DELETE OR UPDATE ON work.plan_item_tasks FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE TRIGGER trg_plan_version_events_immutable BEFORE DELETE OR UPDATE ON work.plan_version_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_plan_version_events_sequence AFTER INSERT ON work.plan_version_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('plan_version_id', 'work.plan_versions', 'work.plan_version_events', 'plan_version_id');

CREATE TRIGGER trg_plan_versions_content_immutable BEFORE UPDATE ON work.plan_versions FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'plan_id', 'version_number', 'content_hash', 'snapshot', 'created_at');

CREATE TRIGGER trg_plan_versions_no_delete BEFORE DELETE ON work.plan_versions FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_plan_versions_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON work.plan_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'work.plan_versions', 'work.plan_version_events', 'plan_version_id');

CREATE TRIGGER trg_task_events_immutable BEFORE DELETE OR UPDATE ON work.task_events FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

CREATE CONSTRAINT TRIGGER trg_task_events_sequence AFTER INSERT ON work.task_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('task_id', 'work.tasks', 'work.task_events', 'task_id');

CREATE CONSTRAINT TRIGGER trg_task_platform_plan_item AFTER INSERT ON work.tasks DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ((CURRENT_USER = 'ai_res_platform_api'::name)) EXECUTE FUNCTION work.require_platform_plan_item();

CREATE TRIGGER trg_tasks_immutable_columns BEFORE UPDATE ON work.tasks FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable('id', 'organization_id', 'project_id', 'operation_id', 'epic_id', 'derived_from_task_id', 'initiator_type', 'initiator_id', 'created_at');

CREATE TRIGGER trg_tasks_require_open_operation BEFORE INSERT ON work.tasks FOR EACH ROW EXECUTE FUNCTION work.require_open_operation();

CREATE CONSTRAINT TRIGGER trg_tasks_sequence AFTER INSERT OR UPDATE OF last_event_sequence ON work.tasks DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION platform.assert_event_sequence_contiguous('id', 'work.tasks', 'work.task_events', 'task_id');

CREATE TRIGGER trg_tasks_touch BEFORE UPDATE ON work.tasks FOR EACH ROW EXECUTE FUNCTION platform.touch_row();

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT fk_coordination_manager_approved_child FOREIGN KEY (organization_id, project_id, approved_child_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_definition_versions
    ADD CONSTRAINT fk_worker_definition_versions_worker_definition_id FOREIGN KEY (worker_definition_id) REFERENCES agents.worker_definitions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT fk_worker_notices_coordination_request FOREIGN KEY (organization_id, project_id, worker_run_id, coordination_request_id) REFERENCES agents.worker_coordination_requests(organization_id, project_id, source_worker_run_id, id);

ALTER TABLE ONLY agents.worker_results
    ADD CONSTRAINT fk_worker_results_worker_run_id_worker_runs FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_run_events
    ADD CONSTRAINT fk_worker_run_events_worker_run_id_worker_runs FOREIGN KEY (worker_run_id) REFERENCES agents.worker_runs(id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT fk_worker_runs_derived_from_worker_run_id_worker_runs FOREIGN KEY (organization_id, project_id, derived_from_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT fk_worker_runs_latest_readiness_evaluation_id_readiness_evaluat FOREIGN KEY (id, latest_readiness_evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT fk_worker_runs_operation_id_task_id_tasks FOREIGN KEY (organization_id, project_id, operation_id, task_id) REFERENCES work.tasks(organization_id, project_id, operation_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT fk_worker_runs_started_with_readiness_evaluation_id_readiness_e FOREIGN KEY (id, started_with_readiness_evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY agents.worker_runs
    ADD CONSTRAINT fk_worker_runs_worker_definition_version_id FOREIGN KEY (worker_definition_version_id) REFERENCES agents.worker_definition_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_tool_grants
    ADD CONSTRAINT fk_worker_tool_grant_run FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_executio_organization_id_project_id_p_fkey1 FOREIGN KEY (organization_id, project_id, parent_worker_run_id, coordination_request_id, manager_decision_id, child_worker_run_id) REFERENCES agents.worker_coordination_manager_decisions(organization_id, project_id, source_worker_run_id, request_id, id, approved_child_run_id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_executio_organization_id_project_id_p_fkey2 FOREIGN KEY (organization_id, project_id, parent_worker_run_id, coordination_request_id, policy_decision_id, manager_decision_id, policy_effect) REFERENCES agents.worker_coordination_policy_decisions(organization_id, project_id, source_worker_run_id, request_id, id, manager_decision_id, effect);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_execution_child_worker_run_id_child_ev_fkey FOREIGN KEY (child_worker_run_id, child_evaluation_id, child_lease_id) REFERENCES execution.readiness_dispatch_leases(worker_run_id, evaluation_id, id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_execution_child_worker_run_id_child_gr_fkey FOREIGN KEY (child_worker_run_id, child_grant_id) REFERENCES execution.worker_run_grants(worker_run_id, id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_execution_organization_id_project_id_c_fkey FOREIGN KEY (organization_id, project_id, child_worker_run_id) REFERENCES execution.worker_run_budgets(organization_id, project_id, worker_run_id);

ALTER TABLE ONLY agents.worker_coordination_executions
    ADD CONSTRAINT worker_coordination_execution_organization_id_project_id_p_fkey FOREIGN KEY (organization_id, project_id, parent_worker_run_id, coordination_request_id, run_purpose) REFERENCES agents.worker_coordination_requests(organization_id, project_id, source_worker_run_id, id, request_type);

ALTER TABLE ONLY agents.worker_coordination_manager_decisions
    ADD CONSTRAINT worker_coordination_manager_d_organization_id_project_id_s_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id, request_id) REFERENCES agents.worker_coordination_requests(organization_id, project_id, source_worker_run_id, id);

ALTER TABLE ONLY agents.worker_coordination_policy_decisions
    ADD CONSTRAINT worker_coordination_policy_de_organization_id_project_id_s_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id, request_id, manager_decision_id, manager_outcome) REFERENCES agents.worker_coordination_manager_decisions(organization_id, project_id, source_worker_run_id, request_id, id, outcome);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_organization_id_project_id_ep_fkey FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_organization_id_project_id_so_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_organization_id_project_id_ta_fkey FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_coordination_requests
    ADD CONSTRAINT worker_coordination_requests_source_worker_run_id_source_g_fkey FOREIGN KEY (source_worker_run_id, source_grant_id) REFERENCES execution.worker_run_grants(worker_run_id, id);

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT worker_notices_organization_id_project_id_worker_run_id_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY agents.worker_notices
    ADD CONSTRAINT worker_notices_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id);

ALTER TABLE ONLY artifacts.artifact_events
    ADD CONSTRAINT fk_artifact_events_artifact_id_artifacts FOREIGN KEY (artifact_id) REFERENCES artifacts.artifacts(id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT fk_artifact_versions_artifact_id_artifacts FOREIGN KEY (organization_id, project_id, artifact_id) REFERENCES artifacts.artifacts(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifact_versions
    ADD CONSTRAINT fk_artifact_versions_status_artifact_version_statuses FOREIGN KEY (status) REFERENCES artifacts.artifact_version_statuses(code) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT fk_artifacts_artifact_type_artifact_types FOREIGN KEY (artifact_type) REFERENCES artifacts.artifact_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT fk_artifacts_current_version_id_artifact_versions FOREIGN KEY (id, current_version_id) REFERENCES artifacts.artifact_versions(artifact_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT fk_artifacts_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT fk_artifacts_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.artifacts
    ADD CONSTRAINT fk_artifacts_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.publications
    ADD CONSTRAINT fk_publications_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.publications
    ADD CONSTRAINT fk_publications_published_by_users FOREIGN KEY (organization_id, published_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY artifacts.validation_reports
    ADD CONSTRAINT fk_validation_reports_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.audit_events
    ADD CONSTRAINT fk_audit_events_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.audit_events
    ADD CONSTRAINT fk_audit_events_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.inbox_checkpoints
    ADD CONSTRAINT fk_inbox_checkpoints_aggregate_type_aggregate_types FOREIGN KEY (aggregate_type) REFERENCES audit.aggregate_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.inbox_messages
    ADD CONSTRAINT fk_inbox_messages_aggregate_type_aggregate_types FOREIGN KEY (aggregate_type) REFERENCES audit.aggregate_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT fk_outbox_dispatch_route FOREIGN KEY (organization_id, project_id, aggregate_id, dispatch_assignment_id, dispatch_namespace) REFERENCES platform.operation_execution_assignments(organization_id, project_id, operation_id, id, namespace) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT fk_outbox_events_aggregate_type_aggregate_types FOREIGN KEY (aggregate_type) REFERENCES audit.aggregate_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY audit.outbox_events
    ADD CONSTRAINT fk_outbox_events_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT fk_context_package_items_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT fk_context_package_items_context_package_version_id_versions FOREIGN KEY (organization_id, project_id, context_package_version_id) REFERENCES context.context_package_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT fk_context_package_items_requirement_version_id_req_versions FOREIGN KEY (organization_id, project_id, requirement_version_id) REFERENCES requirements.requirement_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT fk_context_package_items_rule_version_id_rule_versions FOREIGN KEY (rule_version_id) REFERENCES governance.rule_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_items
    ADD CONSTRAINT fk_context_package_items_source_version_id_source_versions FOREIGN KEY (organization_id, project_id, source_version_id) REFERENCES sources.source_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_package_versions
    ADD CONSTRAINT fk_context_package_versions_context_package_id_context_packages FOREIGN KEY (organization_id, project_id, context_package_id) REFERENCES context.context_packages(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT fk_context_packages_current_version_id_context_package_versions FOREIGN KEY (id, current_version_id) REFERENCES context.context_package_versions(context_package_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT fk_context_packages_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT fk_context_packages_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY context.context_packages
    ADD CONSTRAINT fk_context_packages_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT fk_assumptions_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT fk_assumptions_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT fk_assumptions_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.assumptions
    ADD CONSTRAINT fk_assumptions_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT fk_conflicts_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT fk_conflicts_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT fk_conflicts_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.conflicts
    ADD CONSTRAINT fk_conflicts_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT fk_decisions_approver_user_id_users FOREIGN KEY (organization_id, approver_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT fk_decisions_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT fk_decisions_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT fk_decisions_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.decisions
    ADD CONSTRAINT fk_decisions_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT fk_hypotheses_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT fk_hypotheses_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT fk_hypotheses_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.hypotheses
    ADD CONSTRAINT fk_hypotheses_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT fk_issues_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT fk_issues_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT fk_issues_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.issues
    ADD CONSTRAINT fk_issues_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT fk_risks_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT fk_risks_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT fk_risks_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.risks
    ADD CONSTRAINT fk_risks_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT fk_unknowns_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT fk_unknowns_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT fk_unknowns_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY decisions.unknowns
    ADD CONSTRAINT fk_unknowns_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.assigned_worker_model_hold_bindings
    ADD CONSTRAINT assigned_worker_model_hold_bindings_reservation_id_fkey FOREIGN KEY (reservation_id) REFERENCES execution.product_model_budget_reservations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT fk_product_worker_reservation FOREIGN KEY (organization_id, project_id, worker_run_id, worker_budget_reservation_id) REFERENCES execution.worker_budget_reservations(organization_id, project_id, worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_check_results
    ADD CONSTRAINT fk_readiness_check_results_worker_run_id_readiness_evaluations FOREIGN KEY (worker_run_id, readiness_evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_evaluations
    ADD CONSTRAINT fk_readiness_evaluations_worker_definition_version_id FOREIGN KEY (worker_definition_version_id) REFERENCES agents.worker_definition_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_evaluations
    ADD CONSTRAINT fk_readiness_evaluations_worker_run_id_worker_runs FOREIGN KEY (worker_run_id) REFERENCES agents.worker_runs(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_result_input_scopes
    ADD CONSTRAINT fk_worker_result_input_scope_qa_review FOREIGN KEY (organization_id, project_id, qa_review_id, worker_run_id) REFERENCES governance.worker_result_reviews(organization_id, project_id, id, reviewer_worker_run_id);

ALTER TABLE ONLY execution.legacy_worker_run_starts
    ADD CONSTRAINT legacy_worker_run_starts_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT product_model_budget_reservat_organization_id_project_id_o_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT product_model_budget_reservat_organization_id_project_id_w_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT product_model_budget_reservat_worker_run_id_worker_grant_i_fkey FOREIGN KEY (worker_run_id, worker_grant_id) REFERENCES execution.worker_run_grants(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_reservations
    ADD CONSTRAINT product_model_budget_reservations_manager_assignment_id_fkey FOREIGN KEY (manager_assignment_id) REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.product_model_budget_settlements
    ADD CONSTRAINT product_model_budget_settlements_reservation_id_fkey FOREIGN KEY (reservation_id) REFERENCES execution.product_model_budget_reservations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_dispatch_leases
    ADD CONSTRAINT readiness_dispatch_leases_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_evaluation_events
    ADD CONSTRAINT readiness_evaluation_events_evaluation_id_fkey FOREIGN KEY (evaluation_id) REFERENCES execution.readiness_event_streams(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.readiness_event_streams
    ADD CONSTRAINT readiness_event_streams_id_fkey FOREIGN KEY (id) REFERENCES execution.readiness_evaluations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_budget_reservations
    ADD CONSTRAINT worker_budget_reservations_organization_id_project_id_work_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES execution.worker_run_budgets(organization_id, project_id, worker_run_id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_budget_settlements
    ADD CONSTRAINT worker_budget_settlements_organization_id_project_id_worke_fkey FOREIGN KEY (organization_id, project_id, worker_run_id, reservation_id) REFERENCES execution.worker_budget_reservations(organization_id, project_id, worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_notice_submission_receipts
    ADD CONSTRAINT worker_notice_submission_rece_organization_id_project_id_w_fkey FOREIGN KEY (organization_id, project_id, worker_run_id, evaluation_id, notice_id) REFERENCES agents.worker_notices(organization_id, project_id, worker_run_id, evaluation_id, id);

ALTER TABLE ONLY execution.worker_result_input_scopes
    ADD CONSTRAINT worker_result_input_scopes_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.worker_dispatch_assignments(id);

ALTER TABLE ONLY execution.worker_result_input_scopes
    ADD CONSTRAINT worker_result_input_scopes_organization_id_project_id_work_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY execution.worker_result_input_scopes
    ADD CONSTRAINT worker_result_input_scopes_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id);

ALTER TABLE ONLY execution.worker_result_submission_receipts
    ADD CONSTRAINT worker_result_submission_rece_organization_id_project_id_w_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY execution.worker_result_submission_receipts
    ADD CONSTRAINT worker_result_submission_recei_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id);

ALTER TABLE ONLY execution.worker_result_submission_receipts
    ADD CONSTRAINT worker_result_submission_receipts_worker_run_id_result_id_fkey FOREIGN KEY (worker_run_id, result_id) REFERENCES agents.worker_results(worker_run_id, id);

ALTER TABLE ONLY execution.worker_run_budgets
    ADD CONSTRAINT worker_run_budgets_organization_id_project_id_worker_run_i_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_run_budgets
    ADD CONSTRAINT worker_run_budgets_worker_run_id_grant_id_fkey FOREIGN KEY (worker_run_id, grant_id) REFERENCES execution.worker_run_grants(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY execution.worker_run_grants
    ADD CONSTRAINT worker_run_grants_organization_id_project_id_worker_run_id_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY governance.approvals
    ADD CONSTRAINT fk_approvals_approver_user_id_users FOREIGN KEY (organization_id, approver_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.approvals
    ADD CONSTRAINT fk_approvals_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.approvals
    ADD CONSTRAINT fk_approvals_baseline_id_baselines FOREIGN KEY (organization_id, project_id, baseline_id) REFERENCES governance.baselines(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.approvals
    ADD CONSTRAINT fk_approvals_requirement_version_id_requirement_versions FOREIGN KEY (organization_id, project_id, requirement_version_id) REFERENCES requirements.requirement_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baseline_events
    ADD CONSTRAINT fk_baseline_events_baseline_id_baselines FOREIGN KEY (baseline_id) REFERENCES governance.baselines(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baseline_items
    ADD CONSTRAINT fk_baseline_items_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baseline_items
    ADD CONSTRAINT fk_baseline_items_baseline_id_baselines FOREIGN KEY (organization_id, project_id, baseline_id) REFERENCES governance.baselines(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baseline_items
    ADD CONSTRAINT fk_baseline_items_requirement_version_id_requirement_versions FOREIGN KEY (organization_id, project_id, requirement_version_id) REFERENCES requirements.requirement_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT fk_baselines_change_request_id_change_requests FOREIGN KEY (organization_id, project_id, change_request_id) REFERENCES governance.change_requests(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT fk_baselines_created_by_users FOREIGN KEY (organization_id, created_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT fk_baselines_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.baselines
    ADD CONSTRAINT fk_baselines_previous_baseline_id_baselines FOREIGN KEY (organization_id, project_id, previous_baseline_id) REFERENCES governance.baselines(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.change_request_events
    ADD CONSTRAINT fk_change_request_events_change_request_id_change_requests FOREIGN KEY (change_request_id) REFERENCES governance.change_requests(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT fk_change_requests_base_baseline_id_baselines FOREIGN KEY (organization_id, project_id, base_baseline_id) REFERENCES governance.baselines(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT fk_change_requests_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.change_requests
    ADD CONSTRAINT fk_change_requests_requested_by_users FOREIGN KEY (organization_id, requested_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.reviews
    ADD CONSTRAINT fk_reviews_artifact_version_id_artifact_versions FOREIGN KEY (organization_id, project_id, artifact_version_id) REFERENCES artifacts.artifact_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.reviews
    ADD CONSTRAINT fk_reviews_requirement_version_id_requirement_versions FOREIGN KEY (organization_id, project_id, requirement_version_id) REFERENCES requirements.requirement_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_runtime_controls
    ADD CONSTRAINT fk_rule_controls_actor FOREIGN KEY (organization_id, actor_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_runtime_controls
    ADD CONSTRAINT fk_rule_controls_scope FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_runtime_controls
    ADD CONSTRAINT fk_rule_controls_version FOREIGN KEY (rule_version_id) REFERENCES governance.rule_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_evaluations
    ADD CONSTRAINT fk_rule_evaluations_actor FOREIGN KEY (organization_id, actor_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_evaluations
    ADD CONSTRAINT fk_rule_evaluations_context FOREIGN KEY (organization_id, project_id, context_version_id) REFERENCES context.context_package_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_evaluations
    ADD CONSTRAINT fk_rule_evaluations_previous FOREIGN KEY (organization_id, project_id, previous_evaluation_id) REFERENCES governance.rule_evaluations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exception_revocations
    ADD CONSTRAINT fk_rule_exception_revocations_actor FOREIGN KEY (organization_id, actor_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exception_revocations
    ADD CONSTRAINT fk_rule_exception_revocations_exception FOREIGN KEY (organization_id, project_id, exception_id) REFERENCES governance.rule_exceptions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT fk_rule_exceptions_approver FOREIGN KEY (organization_id, approved_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT fk_rule_exceptions_permission FOREIGN KEY (permission_version_id) REFERENCES governance.rule_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT fk_rule_exceptions_scope FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_exceptions
    ADD CONSTRAINT fk_rule_exceptions_target FOREIGN KEY (target_version_id) REFERENCES governance.rule_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_validation_reports
    ADD CONSTRAINT fk_rule_validation_actor FOREIGN KEY (organization_id, actor_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_validation_reports
    ADD CONSTRAINT fk_rule_validation_proposal FOREIGN KEY (proposal_version_id) REFERENCES governance.rule_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_validation_reports
    ADD CONSTRAINT fk_rule_validation_scope FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT fk_rule_versions_approver_user_id_users FOREIGN KEY (approver_user_id) REFERENCES iam.users(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT fk_rule_versions_rule_id_level_rules FOREIGN KEY (rule_id, level) REFERENCES governance.rules(id, level) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT fk_rule_versions_rule_id_organization_id_rules FOREIGN KEY (rule_id, organization_id) REFERENCES governance.rules(id, organization_id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rule_versions
    ADD CONSTRAINT fk_rule_versions_rule_id_project_id_rules FOREIGN KEY (rule_id, project_id) REFERENCES governance.rules(id, project_id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT fk_rules_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.rules
    ADD CONSTRAINT fk_rules_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_proposal_decisions
    ADD CONSTRAINT manager_proposal_decisions_organization_id_approver_id_fkey FOREIGN KEY (organization_id, approver_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_proposal_decisions
    ADD CONSTRAINT manager_proposal_decisions_organization_id_project_id_prop_fkey FOREIGN KEY (organization_id, project_id, proposal_version_id, content_hash) REFERENCES work.manager_proposal_versions(organization_id, project_id, id, content_hash) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisio_organization_id_project_id_c_fkey FOREIGN KEY (organization_id, project_id, context_package_version_id) REFERENCES context.context_package_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisio_organization_id_project_id_o_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisio_organization_id_project_id_w_fkey FOREIGN KEY (organization_id, project_id, worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisio_worker_run_id_worker_result__fkey FOREIGN KEY (worker_run_id, worker_result_id) REFERENCES agents.worker_results(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisions_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisions_qa_review_id_fkey FOREIGN KEY (qa_review_id) REFERENCES governance.worker_result_reviews(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.manager_worker_result_decisions
    ADD CONSTRAINT manager_worker_result_decisions_verification_id_fkey FOREIGN KEY (verification_id) REFERENCES governance.worker_result_verifications(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.plan_version_decisions
    ADD CONSTRAINT plan_version_decisions_organization_id_approver_id_fkey FOREIGN KEY (organization_id, approver_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.plan_version_decisions
    ADD CONSTRAINT plan_version_decisions_organization_id_project_id_plan_ver_fkey FOREIGN KEY (organization_id, project_id, plan_version_id, content_hash) REFERENCES work.plan_versions(organization_id, project_id, id, content_hash) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.plan_worker_readiness_decisions
    ADD CONSTRAINT plan_worker_readiness_decisio_organization_id_project_id_o_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.plan_worker_readiness_decisions
    ADD CONSTRAINT plan_worker_readiness_decisions_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_manager_rework_reviews
    ADD CONSTRAINT worker_manager_rework_reviews_organization_id_project_id_s_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id);

ALTER TABLE ONLY governance.worker_manager_rework_reviews
    ADD CONSTRAINT worker_manager_rework_reviews_source_worker_run_id_source__fkey FOREIGN KEY (source_worker_run_id, source_result_id) REFERENCES agents.worker_results(worker_run_id, id);

ALTER TABLE ONLY governance.worker_manager_rework_reviews
    ADD CONSTRAINT worker_manager_rework_reviews_verification_id_fkey FOREIGN KEY (verification_id) REFERENCES governance.worker_result_verifications(id);

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_organization_id_project_id_reviewer__fkey FOREIGN KEY (organization_id, project_id, reviewer_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_organization_id_project_id_source_wo_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_result_reviews
    ADD CONSTRAINT worker_result_reviews_source_worker_run_id_source_result_i_fkey FOREIGN KEY (source_worker_run_id, source_result_id) REFERENCES agents.worker_results(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_result_verifications
    ADD CONSTRAINT worker_result_verifications_organization_id_project_id_sou_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_result_verifications
    ADD CONSTRAINT worker_result_verifications_source_result_id_review_id_fkey FOREIGN KEY (source_result_id, review_id) REFERENCES governance.worker_result_reviews(source_result_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_result_verifications
    ADD CONSTRAINT worker_result_verifications_source_worker_run_id_source_re_fkey FOREIGN KEY (source_worker_run_id, source_result_id) REFERENCES agents.worker_results(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_review_disclosures
    ADD CONSTRAINT worker_review_disclosures_organization_id_project_id_revie_fkey FOREIGN KEY (organization_id, project_id, review_id, reviewer_worker_run_id) REFERENCES governance.worker_result_reviews(organization_id, project_id, id, reviewer_worker_run_id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_review_findings
    ADD CONSTRAINT worker_review_findings_organization_id_project_id_review_i_fkey FOREIGN KEY (organization_id, project_id, review_id, reviewer_worker_run_id) REFERENCES governance.worker_result_reviews(organization_id, project_id, id, reviewer_worker_run_id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_review_findings
    ADD CONSTRAINT worker_review_findings_reviewer_worker_run_id_readiness_ev_fkey FOREIGN KEY (reviewer_worker_run_id, readiness_evaluation_id) REFERENCES execution.readiness_evaluations(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_review_findings
    ADD CONSTRAINT worker_review_findings_reviewer_worker_run_id_reviewer_res_fkey FOREIGN KEY (reviewer_worker_run_id, reviewer_result_id) REFERENCES agents.worker_results(worker_run_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_model_profile_id_fkey FOREIGN KEY (model_profile_id) REFERENCES platform.model_profiles(id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_organization_id_project_id_qa_co_fkey FOREIGN KEY (organization_id, project_id, qa_context_version_id) REFERENCES context.context_package_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_organization_id_project_id_sour_fkey1 FOREIGN KEY (organization_id, project_id, source_task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_organization_id_project_id_sour_fkey2 FOREIGN KEY (organization_id, project_id, source_context_version_id) REFERENCES context.context_package_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_organization_id_project_id_sourc_fkey FOREIGN KEY (organization_id, project_id, source_worker_run_id) REFERENCES agents.worker_runs(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY governance.worker_verification_plans
    ADD CONSTRAINT worker_verification_plans_qa_definition_version_id_fkey FOREIGN KEY (qa_definition_version_id) REFERENCES agents.worker_definition_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.credentials
    ADD CONSTRAINT fk_credentials_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.mfa_factors
    ADD CONSTRAINT fk_mfa_factors_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.mfa_recovery_codes
    ADD CONSTRAINT fk_mfa_recovery_codes_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.service_identities
    ADD CONSTRAINT fk_service_identities_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.sessions
    ADD CONSTRAINT fk_sessions_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY iam.users
    ADD CONSTRAINT fk_users_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY knowledge.extraction_records
    ADD CONSTRAINT fk_extraction_records_operation_id_operations FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY knowledge.extraction_records
    ADD CONSTRAINT fk_extraction_records_source_version_id_source_versions FOREIGN KEY (organization_id, project_id, source_version_id) REFERENCES sources.source_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY operations.operation_events
    ADD CONSTRAINT fk_operation_events_operation_id_operations FOREIGN KEY (operation_id) REFERENCES operations.operations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY operations.operations
    ADD CONSTRAINT fk_operations_operation_type_operation_types FOREIGN KEY (operation_type) REFERENCES operations.operation_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY operations.operations
    ADD CONSTRAINT fk_operations_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY operations.operations
    ADD CONSTRAINT fk_operations_parent_operation_id_operations FOREIGN KEY (organization_id, project_id, parent_operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY organization.memberships
    ADD CONSTRAINT fk_memberships_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY organization.memberships
    ADD CONSTRAINT fk_memberships_role_code_org_level_roles FOREIGN KEY (role_code, org_level) REFERENCES iam.roles(code, org_level) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.bootstrap_state
    ADD CONSTRAINT fk_bootstrap_state_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.display_number_counters
    ADD CONSTRAINT fk_display_number_counters_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.idempotency_records
    ADD CONSTRAINT fk_idempotency_records_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.idempotency_records
    ADD CONSTRAINT fk_idempotency_records_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.llm_poc_attempts
    ADD CONSTRAINT fk_lpa_account FOREIGN KEY (account_id) REFERENCES platform.llm_poc_budget_accounts(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.llm_poc_budget_audit
    ADD CONSTRAINT fk_lpau_account FOREIGN KEY (account_id) REFERENCES platform.llm_poc_budget_accounts(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.llm_poc_budget_audit
    ADD CONSTRAINT fk_lpau_attempt FOREIGN KEY (account_id, attempt_id) REFERENCES platform.llm_poc_attempts(account_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.llm_poc_settlements
    ADD CONSTRAINT fk_lps_attempt FOREIGN KEY (account_id, attempt_id) REFERENCES platform.llm_poc_attempts(account_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_audit
    ADD CONSTRAINT fk_maa_call FOREIGN KEY (profile_id, call_id) REFERENCES platform.model_admission_calls(profile_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_controls
    ADD CONSTRAINT fk_mac_generation FOREIGN KEY (profile_id, current_generation) REFERENCES platform.model_admission_versions(profile_id, generation) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_decisions
    ADD CONSTRAINT fk_mad_generation FOREIGN KEY (profile_id, generation) REFERENCES platform.model_admission_versions(profile_id, generation) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_decisions
    ADD CONSTRAINT fk_mad_profile FOREIGN KEY (profile_id) REFERENCES platform.model_profiles(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_decisions
    ADD CONSTRAINT fk_mad_subject FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_operators
    ADD CONSTRAINT fk_mao_profile FOREIGN KEY (profile_id) REFERENCES platform.model_profiles(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_operators
    ADD CONSTRAINT fk_mao_subject FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_versions
    ADD CONSTRAINT fk_mav_profile FOREIGN KEY (profile_id) REFERENCES platform.model_profiles(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_admission_calls
    ADD CONSTRAINT fk_mcall_generation FOREIGN KEY (profile_id, generation, expected_sha256) REFERENCES platform.model_admission_versions(profile_id, generation, expectation_sha256) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.model_profiles
    ADD CONSTRAINT fk_model_profiles_approved_by_users FOREIGN KEY (approved_by) REFERENCES iam.users(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.operation_execution_assignments
    ADD CONSTRAINT fk_operation_assignment_operation FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_organization_id_project_id_i_fkey FOREIGN KEY (organization_id, project_id, interaction_id) REFERENCES work.manager_interactions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.manager_epic_context_versions
    ADD CONSTRAINT manager_epic_context_versions_organization_id_project_id_o_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.plan_coordination_deliveries
    ADD CONSTRAINT plan_coordination_deliveries_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.operation_execution_assignments(id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.plan_coordination_deliveries
    ADD CONSTRAINT plan_coordination_deliveries_event_id_fkey FOREIGN KEY (event_id) REFERENCES agents.worker_coordination_requests(requested_event_id) ON DELETE RESTRICT;

ALTER TABLE ONLY platform.plan_dispatch_wakes
    ADD CONSTRAINT plan_dispatch_wakes_dispatch_id_fkey FOREIGN KEY (dispatch_id) REFERENCES platform.worker_dispatch_assignments(id);

ALTER TABLE ONLY platform.worker_activity_receipts
    ADD CONSTRAINT worker_activity_receipts_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES platform.worker_dispatch_assignments(id);

ALTER TABLE ONLY platform.worker_dispatch_assignments
    ADD CONSTRAINT worker_dispatch_assignments_operation_assignment_id_fkey FOREIGN KEY (operation_assignment_id) REFERENCES platform.operation_execution_assignments(id);

ALTER TABLE ONLY platform.worker_dispatch_assignments
    ADD CONSTRAINT worker_dispatch_assignments_worker_run_id_evaluation_id_fkey FOREIGN KEY (worker_run_id, evaluation_id) REFERENCES execution.readiness_dispatch_leases(worker_run_id, evaluation_id);

ALTER TABLE ONLY platform.worker_dispatch_assignments
    ADD CONSTRAINT worker_dispatch_assignments_worker_run_id_grant_id_fkey FOREIGN KEY (worker_run_id, grant_id) REFERENCES execution.worker_run_grants(worker_run_id, id);

ALTER TABLE ONLY project.notification_deliveries
    ADD CONSTRAINT fk_notification_delivery_project FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_deliveries
    ADD CONSTRAINT fk_notification_delivery_recipient FOREIGN KEY (organization_id, recipient_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_events
    ADD CONSTRAINT fk_notification_event_delivery FOREIGN KEY (organization_id, project_id, recipient_id, delivery_id) REFERENCES project.notification_deliveries(organization_id, project_id, recipient_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_events
    ADD CONSTRAINT fk_notification_event_operation FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_events
    ADD CONSTRAINT fk_notification_event_proposal FOREIGN KEY (proposal_version_id) REFERENCES work.manager_proposal_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_events
    ADD CONSTRAINT fk_notification_event_source FOREIGN KEY (event_id) REFERENCES operations.operation_events(event_id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_preferences
    ADD CONSTRAINT fk_notification_preference_project FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.notification_preferences
    ADD CONSTRAINT fk_notification_preference_recipient FOREIGN KEY (organization_id, recipient_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.project_events
    ADD CONSTRAINT fk_project_events_project_id_projects FOREIGN KEY (project_id) REFERENCES project.projects(id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.project_memberships
    ADD CONSTRAINT fk_project_memberships_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.project_memberships
    ADD CONSTRAINT fk_project_memberships_organization_id_user_id_users FOREIGN KEY (organization_id, user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY project.project_memberships
    ADD CONSTRAINT fk_project_memberships_role_code_project_level_roles FOREIGN KEY (role_code, project_level) REFERENCES iam.roles(code, project_level) ON DELETE RESTRICT;

ALTER TABLE ONLY project.projects
    ADD CONSTRAINT fk_projects_organization_id_organizations FOREIGN KEY (organization_id) REFERENCES organization.organizations(id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_epics
    ADD CONSTRAINT fk_requirement_epics_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_epics
    ADD CONSTRAINT fk_requirement_epics_requirement_id_requirements FOREIGN KEY (organization_id, project_id, requirement_id) REFERENCES requirements.requirements(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_events
    ADD CONSTRAINT fk_requirement_events_requirement_id_requirements FOREIGN KEY (requirement_id) REFERENCES requirements.requirements(id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT fk_requirement_versions_confirmed_by_users FOREIGN KEY (organization_id, confirmed_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT fk_requirement_versions_requirement_id_requirements FOREIGN KEY (organization_id, project_id, requirement_id) REFERENCES requirements.requirements(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirement_versions
    ADD CONSTRAINT fk_requirement_versions_requirement_type_requirement_types FOREIGN KEY (requirement_type) REFERENCES requirements.requirement_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY requirements.requirements
    ADD CONSTRAINT fk_requirements_current_version_id_requirement_versions FOREIGN KEY (id, current_version_id) REFERENCES requirements.requirement_versions(requirement_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY requirements.requirements
    ADD CONSTRAINT fk_requirements_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY sources.source_events
    ADD CONSTRAINT fk_source_events_source_id_sources FOREIGN KEY (source_id) REFERENCES sources.sources(id) ON DELETE RESTRICT;

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT fk_source_versions_source_id_sources FOREIGN KEY (organization_id, project_id, source_id) REFERENCES sources.sources(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY sources.source_versions
    ADD CONSTRAINT fk_source_versions_upload_id_uploads FOREIGN KEY (organization_id, project_id, upload_id) REFERENCES sources.uploads(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY sources.sources
    ADD CONSTRAINT fk_sources_current_version_id_source_versions FOREIGN KEY (id, current_version_id) REFERENCES sources.source_versions(source_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY sources.sources
    ADD CONSTRAINT fk_sources_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY sources.uploads
    ADD CONSTRAINT fk_uploads_source_id_sources FOREIGN KEY (organization_id, project_id, source_id) REFERENCES sources.sources(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.link_type_rules
    ADD CONSTRAINT fk_link_type_rules_link_type_link_types FOREIGN KEY (link_type) REFERENCES traceability.link_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.link_type_rules
    ADD CONSTRAINT fk_link_type_rules_source_object_type_object_types FOREIGN KEY (source_object_type) REFERENCES traceability.object_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.link_type_rules
    ADD CONSTRAINT fk_link_type_rules_target_object_type_object_types FOREIGN KEY (target_object_type) REFERENCES traceability.object_types(code) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.traceability_links
    ADD CONSTRAINT fk_traceability_links_confirmed_by_users FOREIGN KEY (organization_id, confirmed_by) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.traceability_links
    ADD CONSTRAINT fk_traceability_links_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.traceability_links
    ADD CONSTRAINT fk_traceability_links_link_type_rules FOREIGN KEY (link_type, source_object_type, target_object_type) REFERENCES traceability.link_type_rules(link_type, source_object_type, target_object_type) ON DELETE RESTRICT;

ALTER TABLE ONLY traceability.traceability_links
    ADD CONSTRAINT fk_traceability_links_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.epic_events
    ADD CONSTRAINT fk_epic_events_epic_id_epics FOREIGN KEY (epic_id) REFERENCES work.epics(id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.epics
    ADD CONSTRAINT fk_epics_organization_id_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.epics
    ADD CONSTRAINT fk_epics_organization_id_project_id_projects FOREIGN KEY (organization_id, project_id) REFERENCES project.projects(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interaction_attachments
    ADD CONSTRAINT fk_manager_attachment_interaction FOREIGN KEY (organization_id, project_id, interaction_id) REFERENCES work.manager_interactions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interaction_attachments
    ADD CONSTRAINT fk_manager_attachment_version FOREIGN KEY (organization_id, project_id, source_version_id) REFERENCES sources.source_versions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT fk_manager_interaction_author FOREIGN KEY (organization_id, author_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT fk_manager_interaction_epic FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interactions
    ADD CONSTRAINT fk_manager_interaction_operation FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_dependencies
    ADD CONSTRAINT fk_task_dependencies_depends_on_task_id_tasks FOREIGN KEY (organization_id, project_id, depends_on_task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_dependencies
    ADD CONSTRAINT fk_task_dependencies_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_requirements
    ADD CONSTRAINT fk_task_requirements_requirement_id_requirements FOREIGN KEY (organization_id, project_id, requirement_id) REFERENCES requirements.requirements(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_requirements
    ADD CONSTRAINT fk_task_requirements_requirement_version_id_req_versions FOREIGN KEY (requirement_id, requirement_version_id) REFERENCES requirements.requirement_versions(requirement_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_requirements
    ADD CONSTRAINT fk_task_requirements_task_id_tasks FOREIGN KEY (organization_id, project_id, task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT fk_tasks_derived_from_task_id_tasks FOREIGN KEY (organization_id, project_id, derived_from_task_id) REFERENCES work.tasks(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT fk_tasks_epic_id_epics FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT fk_tasks_operation_id_operations FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.tasks
    ADD CONSTRAINT fk_tasks_owner_user_id_users FOREIGN KEY (organization_id, owner_user_id) REFERENCES iam.users(organization_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_interaction_events
    ADD CONSTRAINT manager_interaction_events_interaction_id_fkey FOREIGN KEY (interaction_id) REFERENCES work.manager_interactions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_proposal_versions
    ADD CONSTRAINT manager_proposal_versions_organization_id_project_id_inte_fkey1 FOREIGN KEY (organization_id, project_id, interaction_id, context_version_id) REFERENCES platform.manager_epic_context_versions(organization_id, project_id, interaction_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_proposal_versions
    ADD CONSTRAINT manager_proposal_versions_organization_id_project_id_inter_fkey FOREIGN KEY (organization_id, project_id, interaction_id) REFERENCES work.manager_interactions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_question_journal
    ADD CONSTRAINT manager_question_journal_organization_id_project_id_epic_i_fkey FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.manager_question_journal
    ADD CONSTRAINT manager_question_journal_organization_id_project_id_intera_fkey FOREIGN KEY (organization_id, project_id, interaction_id) REFERENCES work.manager_interactions(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_executions
    ADD CONSTRAINT plan_executions_organization_id_project_id_operation_id_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES operations.operations(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_executions
    ADD CONSTRAINT plan_executions_organization_id_project_id_plan_version_id_fkey FOREIGN KEY (organization_id, project_id, plan_version_id, decision_id) REFERENCES governance.plan_version_decisions(organization_id, project_id, plan_version_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_item_tasks
    ADD CONSTRAINT plan_item_tasks_organization_id_project_id_operation_id_fkey FOREIGN KEY (organization_id, project_id, operation_id) REFERENCES work.plan_executions(organization_id, project_id, operation_id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_item_tasks
    ADD CONSTRAINT plan_item_tasks_organization_id_project_id_operation_id_ta_fkey FOREIGN KEY (organization_id, project_id, operation_id, task_id) REFERENCES work.tasks(organization_id, project_id, operation_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_version_events
    ADD CONSTRAINT plan_version_events_plan_version_id_fkey FOREIGN KEY (plan_version_id) REFERENCES work.plan_versions(id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plan_versions
    ADD CONSTRAINT plan_versions_organization_id_project_id_plan_id_fkey FOREIGN KEY (organization_id, project_id, plan_id) REFERENCES work.plans(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.plans
    ADD CONSTRAINT plans_organization_id_project_id_epic_id_fkey FOREIGN KEY (organization_id, project_id, epic_id) REFERENCES work.epics(organization_id, project_id, id) ON DELETE RESTRICT;

ALTER TABLE ONLY work.task_events
    ADD CONSTRAINT task_events_task_id_fkey FOREIGN KEY (task_id) REFERENCES work.tasks(id) ON DELETE RESTRICT;

CREATE POLICY p_worker_coordination_executions_api ON agents.worker_coordination_executions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_coordination_executions_owner ON agents.worker_coordination_executions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_coordination_manager_decisions_api ON agents.worker_coordination_manager_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_coordination_manager_decisions_owner ON agents.worker_coordination_manager_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_coordination_policy_decisions_api ON agents.worker_coordination_policy_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_coordination_policy_decisions_owner ON agents.worker_coordination_policy_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_coordination_requests_api ON agents.worker_coordination_requests TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_coordination_requests_owner ON agents.worker_coordination_requests TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_notices_owner ON agents.worker_notices TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_results_owner_migration ON agents.worker_results TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_results_tenant_scope ON agents.worker_results TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_run_events_owner_migration ON agents.worker_run_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_run_events_tenant_scope ON agents.worker_run_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = worker_run_events.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = worker_run_events.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_worker_runs_owner_migration ON agents.worker_runs TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_runs_platform_bound ON agents.worker_runs FOR SELECT TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_runs_tenant_scope ON agents.worker_runs TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_tool_grants_migration ON agents.worker_tool_grants TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_tool_grants_tenant ON agents.worker_tool_grants TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE agents.worker_coordination_executions ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_manager_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_policy_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_coordination_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_notices ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_results ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_run_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE agents.worker_tool_grants ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifact_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifact_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifacts.artifacts ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_artifact_events_owner_migration ON artifacts.artifact_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_artifact_events_tenant_scope ON artifacts.artifact_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM artifacts.artifacts p
  WHERE ((p.id = artifact_events.artifact_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM artifacts.artifacts p
  WHERE ((p.id = artifact_events.artifact_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_artifact_versions_owner_migration ON artifacts.artifact_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_artifact_versions_tenant_scope ON artifacts.artifact_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_artifacts_owner_migration ON artifacts.artifacts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_artifacts_tenant_scope ON artifacts.artifacts TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_publications_owner_migration ON artifacts.publications TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_publications_tenant_scope ON artifacts.publications TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_validation_reports_owner_migration ON artifacts.validation_reports TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_validation_reports_tenant_scope ON artifacts.validation_reports TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE artifacts.publications ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifacts.validation_reports ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit.audit_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit.inbox_checkpoints ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit.inbox_messages ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit.outbox_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_audit_events_api_insert ON audit.audit_events FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_audit_events_auditor_select ON audit.audit_events FOR SELECT TO ai_res_auditor_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_audit_events_owner_migration ON audit.audit_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_audit_platform_bound ON audit.audit_events FOR INSERT TO ai_res_platform_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (object_type = 'OPERATION'::text) AND (object_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_inbox_checkpoints_consumer_all ON audit.inbox_checkpoints TO ai_res_consumer_group USING (true) WITH CHECK (true);

CREATE POLICY p_inbox_checkpoints_owner_migration ON audit.inbox_checkpoints TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_inbox_messages_consumer_all ON audit.inbox_messages TO ai_res_consumer_group USING (true) WITH CHECK (true);

CREATE POLICY p_inbox_messages_owner_migration ON audit.inbox_messages TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_outbox_events_api_insert ON audit.outbox_events FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_outbox_events_dispatcher_select ON audit.outbox_events FOR SELECT TO ai_res_outbox_group USING (true);

CREATE POLICY p_outbox_events_dispatcher_update ON audit.outbox_events FOR UPDATE TO ai_res_outbox_group USING (true) WITH CHECK (true);

CREATE POLICY p_outbox_events_owner_migration ON audit.outbox_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_outbox_platform_bound ON audit.outbox_events FOR INSERT TO ai_res_platform_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (aggregate_type = 'OPERATION'::text) AND (aggregate_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_task_outbox_platform ON audit.outbox_events FOR INSERT TO ai_res_platform_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (aggregate_type = 'TASK'::text) AND (EXISTS ( SELECT 1
   FROM work.tasks t
  WHERE ((t.id = outbox_events.aggregate_id) AND (t.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))))));

ALTER TABLE context.context_package_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE context.context_package_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE context.context_packages ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_context_package_items_owner_migration ON context.context_package_items TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_context_package_items_tenant_scope ON context.context_package_items TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_context_package_versions_owner_migration ON context.context_package_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_context_package_versions_tenant_scope ON context.context_package_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_context_packages_owner_migration ON context.context_packages TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_context_packages_tenant_scope ON context.context_packages TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE decisions.assumptions ENABLE ROW LEVEL SECURITY;

ALTER TABLE decisions.conflicts ENABLE ROW LEVEL SECURITY;

ALTER TABLE decisions.decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE decisions.hypotheses ENABLE ROW LEVEL SECURITY;

ALTER TABLE decisions.issues ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_assumptions_owner_migration ON decisions.assumptions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_assumptions_tenant_scope ON decisions.assumptions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_conflicts_owner_migration ON decisions.conflicts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_conflicts_tenant_scope ON decisions.conflicts TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_decisions_owner_migration ON decisions.decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_decisions_tenant_scope ON decisions.decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_hypotheses_owner_migration ON decisions.hypotheses TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_hypotheses_tenant_scope ON decisions.hypotheses TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_issues_owner_migration ON decisions.issues TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_issues_tenant_scope ON decisions.issues TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_risks_owner_migration ON decisions.risks TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_risks_tenant_scope ON decisions.risks TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_unknowns_owner_migration ON decisions.unknowns TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_unknowns_tenant_scope ON decisions.unknowns TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE decisions.risks ENABLE ROW LEVEL SECURITY;

ALTER TABLE decisions.unknowns ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.assigned_worker_model_hold_bindings ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.legacy_worker_run_starts ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_assigned_worker_model_hold_bindings_owner ON execution.assigned_worker_model_hold_bindings TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_legacy_worker_run_starts_migration ON execution.legacy_worker_run_starts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_legacy_worker_run_starts_tenant ON execution.legacy_worker_run_starts FOR SELECT TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations e
  WHERE ((e.worker_run_id = legacy_worker_run_starts.worker_run_id) AND (e.id = legacy_worker_run_starts.evaluation_id)))));

CREATE POLICY p_product_model_budget_reservations_owner ON execution.product_model_budget_reservations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_product_model_budget_settlements_owner ON execution.product_model_budget_settlements TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_check_results_owner_migration ON execution.readiness_check_results TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_check_results_tenant_scope ON execution.readiness_check_results TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = readiness_check_results.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = readiness_check_results.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_readiness_dispatch_leases_migration ON execution.readiness_dispatch_leases TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_dispatch_leases_tenant ON execution.readiness_dispatch_leases TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE ((ev.id = readiness_dispatch_leases.evaluation_id) AND (ev.worker_run_id = readiness_dispatch_leases.worker_run_id))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE ((ev.id = readiness_dispatch_leases.evaluation_id) AND (ev.worker_run_id = readiness_dispatch_leases.worker_run_id)))));

CREATE POLICY p_readiness_evaluation_events_migration ON execution.readiness_evaluation_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_evaluation_events_tenant ON execution.readiness_evaluation_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE (ev.id = readiness_evaluation_events.evaluation_id)))) WITH CHECK ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE (ev.id = readiness_evaluation_events.evaluation_id))));

CREATE POLICY p_readiness_evaluations_owner_migration ON execution.readiness_evaluations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_evaluations_tenant_scope ON execution.readiness_evaluations TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = readiness_evaluations.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM agents.worker_runs wr
  WHERE ((wr.id = readiness_evaluations.worker_run_id) AND (wr.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (wr.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_readiness_event_streams_migration ON execution.readiness_event_streams TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_readiness_event_streams_tenant ON execution.readiness_event_streams TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE (ev.id = readiness_event_streams.id)))) WITH CHECK ((EXISTS ( SELECT 1
   FROM execution.readiness_evaluations ev
  WHERE (ev.id = readiness_event_streams.id))));

CREATE POLICY p_worker_budget_reservations_api ON execution.worker_budget_reservations TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_budget_reservations_owner ON execution.worker_budget_reservations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_budget_reservations_standalone ON execution.worker_budget_reservations AS RESTRICTIVE FOR INSERT TO ai_res_api_group WITH CHECK ((NOT product_controlled));

CREATE POLICY p_worker_budget_settlements_api ON execution.worker_budget_settlements TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_budget_settlements_owner ON execution.worker_budget_settlements TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_budget_settlements_standalone ON execution.worker_budget_settlements AS RESTRICTIVE FOR INSERT TO ai_res_api_group WITH CHECK ((EXISTS ( SELECT 1
   FROM execution.worker_budget_reservations r
  WHERE (((r.id = worker_budget_settlements.reservation_id) AND (r.organization_id = worker_budget_settlements.organization_id) AND (r.project_id = worker_budget_settlements.project_id) AND (r.worker_run_id = worker_budget_settlements.worker_run_id)) AND (NOT r.product_controlled)))));

CREATE POLICY p_worker_notice_submission_receipts_owner ON execution.worker_notice_submission_receipts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_result_input_scopes_api ON execution.worker_result_input_scopes TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_result_input_scopes_owner ON execution.worker_result_input_scopes TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_result_submission_receipts_owner ON execution.worker_result_submission_receipts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_run_budgets_api ON execution.worker_run_budgets TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_run_budgets_owner ON execution.worker_run_budgets TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_run_grants_owner ON execution.worker_run_grants TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_run_grants_tenant ON execution.worker_run_grants TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM agents.worker_runs w
  WHERE ((w.id = worker_run_grants.worker_run_id) AND (w.organization_id = worker_run_grants.organization_id) AND (w.project_id = worker_run_grants.project_id)))));

ALTER TABLE execution.product_model_budget_reservations ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.product_model_budget_settlements ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_check_results ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_dispatch_leases ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_evaluation_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_evaluations ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.readiness_event_streams ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_budget_reservations ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_budget_settlements ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_notice_submission_receipts ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_result_input_scopes ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_result_submission_receipts ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_run_budgets ENABLE ROW LEVEL SECURITY;

ALTER TABLE execution.worker_run_grants ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.approvals ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.baseline_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.baseline_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.baselines ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.change_request_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.change_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.manager_proposal_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.manager_worker_result_decisions ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_approvals_owner_migration ON governance.approvals TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_approvals_tenant_scope ON governance.approvals TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_baseline_events_owner_migration ON governance.baseline_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_baseline_events_tenant_scope ON governance.baseline_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM governance.baselines p
  WHERE ((p.id = baseline_events.baseline_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM governance.baselines p
  WHERE ((p.id = baseline_events.baseline_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_baseline_items_owner_migration ON governance.baseline_items TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_baseline_items_tenant_scope ON governance.baseline_items TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_baselines_owner_migration ON governance.baselines TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_baselines_tenant_scope ON governance.baselines TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_change_request_events_owner_migration ON governance.change_request_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_change_request_events_tenant_scope ON governance.change_request_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM governance.change_requests p
  WHERE ((p.id = change_request_events.change_request_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM governance.change_requests p
  WHERE ((p.id = change_request_events.change_request_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_change_requests_owner_migration ON governance.change_requests TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_change_requests_tenant_scope ON governance.change_requests TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_proposal_decisions_migration ON governance.manager_proposal_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_proposal_decisions_tenant ON governance.manager_proposal_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_worker_result_decisions_api ON governance.manager_worker_result_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_worker_result_decisions_owner ON governance.manager_worker_result_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_owner_migration ON governance.plan_worker_readiness_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_version_decisions_migration ON governance.plan_version_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_version_decisions_platform ON governance.plan_version_decisions FOR SELECT TO ai_res_platform_api_group USING (((current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.plan_executions e
  WHERE (e.decision_id = plan_version_decisions.id)))));

CREATE POLICY p_plan_version_decisions_tenant ON governance.plan_version_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_reviews_owner_migration ON governance.reviews TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_reviews_tenant_scope ON governance.reviews TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_rule_evaluations_insert ON governance.rule_evaluations FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_evaluations_owner_migration ON governance.rule_evaluations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_evaluations_select ON governance.rule_evaluations FOR SELECT TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_exception_revocations_insert ON governance.rule_exception_revocations FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_exception_revocations_owner_migration ON governance.rule_exception_revocations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_exception_revocations_select ON governance.rule_exception_revocations FOR SELECT TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_exceptions_insert ON governance.rule_exceptions FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_exceptions_owner_migration ON governance.rule_exceptions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_exceptions_select ON governance.rule_exceptions FOR SELECT TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_runtime_controls_insert ON governance.rule_runtime_controls FOR INSERT TO ai_res_api_group WITH CHECK (((level <> 'SYSTEM'::text) AND ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_rule_runtime_controls_owner_migration ON governance.rule_runtime_controls TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_runtime_controls_select ON governance.rule_runtime_controls FOR SELECT TO ai_res_api_group USING (((level = 'SYSTEM'::text) OR ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_rule_validation_reports_insert ON governance.rule_validation_reports FOR INSERT TO ai_res_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_validation_reports_owner_migration ON governance.rule_validation_reports TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_validation_reports_select ON governance.rule_validation_reports FOR SELECT TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_versions_insert ON governance.rule_versions FOR INSERT TO ai_res_api_group WITH CHECK (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rule_versions_owner_migration ON governance.rule_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rule_versions_read ON governance.rule_versions FOR SELECT TO ai_res_api_group USING (((level = 'SYSTEM'::text) OR ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_rule_versions_update ON governance.rule_versions FOR UPDATE TO ai_res_api_group USING (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))) WITH CHECK (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rules_insert ON governance.rules FOR INSERT TO ai_res_api_group WITH CHECK (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_rules_owner_migration ON governance.rules TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_rules_read ON governance.rules FOR SELECT TO ai_res_api_group USING (((level = 'SYSTEM'::text) OR ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_rules_update ON governance.rules FOR UPDATE TO ai_res_api_group USING (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))) WITH CHECK (((level <> 'SYSTEM'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND ((project_id IS NULL) OR (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_tenant_api ON governance.plan_worker_readiness_decisions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_manager_rework_reviews_api ON governance.worker_manager_rework_reviews TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_manager_rework_reviews_owner ON governance.worker_manager_rework_reviews TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_result_reviews_api ON governance.worker_result_reviews TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_result_reviews_owner ON governance.worker_result_reviews TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_result_verifications_api ON governance.worker_result_verifications TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_result_verifications_owner ON governance.worker_result_verifications TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_review_disclosures_api ON governance.worker_review_disclosures TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_review_disclosures_owner ON governance.worker_review_disclosures TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_review_findings_api ON governance.worker_review_findings TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_review_findings_owner ON governance.worker_review_findings TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_verification_plans_api ON governance.worker_verification_plans TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_worker_verification_plans_owner ON governance.worker_verification_plans TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

ALTER TABLE governance.plan_version_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.plan_worker_readiness_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_evaluations ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_exception_revocations ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_exceptions ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_runtime_controls ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_validation_reports ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rule_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.rules ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_manager_rework_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_result_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_result_verifications ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_review_disclosures ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_review_findings ENABLE ROW LEVEL SECURITY;

ALTER TABLE governance.worker_verification_plans ENABLE ROW LEVEL SECURITY;

ALTER TABLE iam.credentials ENABLE ROW LEVEL SECURITY;

ALTER TABLE iam.mfa_factors ENABLE ROW LEVEL SECURITY;

ALTER TABLE iam.mfa_recovery_codes ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_credentials_owner_migration ON iam.credentials TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_credentials_tenant_scope ON iam.credentials TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_mfa_factors_owner_migration ON iam.mfa_factors TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_mfa_factors_tenant_scope ON iam.mfa_factors TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_mfa_recovery_codes_owner_migration ON iam.mfa_recovery_codes TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_mfa_recovery_codes_tenant_scope ON iam.mfa_recovery_codes TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_service_identities_owner_migration ON iam.service_identities TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_service_identities_tenant_scope ON iam.service_identities TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_sessions_owner_migration ON iam.sessions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_sessions_tenant_scope ON iam.sessions TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_users_owner_migration ON iam.users TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_users_tenant_scope ON iam.users TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

ALTER TABLE iam.service_identities ENABLE ROW LEVEL SECURITY;

ALTER TABLE iam.sessions ENABLE ROW LEVEL SECURITY;

ALTER TABLE iam.users ENABLE ROW LEVEL SECURITY;

ALTER TABLE knowledge.extraction_records ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_extraction_records_owner_migration ON knowledge.extraction_records TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_extraction_records_tenant_scope ON knowledge.extraction_records TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE operations.operation_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE operations.operations ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_operation_event_sequence_platform ON operations.operation_events FOR SELECT TO ai_res_platform_api_group USING (((operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid) AND (EXISTS ( SELECT 1
   FROM operations.operations o
  WHERE (o.id = operation_events.operation_id)))));

CREATE POLICY p_operation_events_owner_migration ON operations.operation_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_operation_events_platform_bound ON operations.operation_events FOR INSERT TO ai_res_platform_api_group WITH CHECK ((operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid));

CREATE POLICY p_operation_events_tenant_scope ON operations.operation_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM operations.operations o
  WHERE ((o.id = operation_events.operation_id) AND (o.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (o.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM operations.operations o
  WHERE ((o.id = operation_events.operation_id) AND (o.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (o.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_operations_owner_migration ON operations.operations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_operations_platform_bound ON operations.operations TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_operations_tenant_scope ON operations.operations TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE organization.memberships ENABLE ROW LEVEL SECURITY;

ALTER TABLE organization.organizations ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_memberships_owner_migration ON organization.memberships TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_memberships_tenant_scope ON organization.memberships TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_organizations_owner_migration ON organization.organizations TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_organizations_tenant_scope ON organization.organizations TO ai_res_api_group USING ((id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

ALTER TABLE platform.bootstrap_state ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.display_number_counters ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.idempotency_records ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_attempts ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_budget_accounts ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_budget_audit ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.llm_poc_settlements ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.manager_epic_context_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_audit ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_calls ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_controls ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_operators ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.model_admission_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.operation_execution_assignments ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_bootstrap_state_owner_migration ON platform.bootstrap_state TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_bootstrap_state_tenant_scope ON platform.bootstrap_state TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_display_number_counters_owner_migration ON platform.display_number_counters TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_display_number_counters_tenant_scope ON platform.display_number_counters TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_idempotency_records_owner_migration ON platform.idempotency_records TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_idempotency_records_tenant_scope ON platform.idempotency_records TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (NOT (project_id IS DISTINCT FROM (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (NOT (project_id IS DISTINCT FROM (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))));

CREATE POLICY p_llm_poc_attempts_insert ON platform.llm_poc_attempts FOR INSERT TO ai_res_api_group WITH CHECK ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_attempts_owner_migration ON platform.llm_poc_attempts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_llm_poc_attempts_read ON platform.llm_poc_attempts FOR SELECT TO ai_res_api_group USING ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_attempts_update ON platform.llm_poc_attempts FOR UPDATE TO ai_res_api_group USING ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid)) WITH CHECK ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_budget_accounts_owner_migration ON platform.llm_poc_budget_accounts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_llm_poc_budget_accounts_read ON platform.llm_poc_budget_accounts FOR SELECT TO ai_res_api_group USING ((id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_budget_accounts_update ON platform.llm_poc_budget_accounts FOR UPDATE TO ai_res_api_group USING ((id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid)) WITH CHECK ((id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_budget_audit_insert ON platform.llm_poc_budget_audit FOR INSERT TO ai_res_api_group WITH CHECK ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_budget_audit_owner_migration ON platform.llm_poc_budget_audit TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_llm_poc_budget_audit_read ON platform.llm_poc_budget_audit FOR SELECT TO ai_res_api_group USING ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_settlements_insert ON platform.llm_poc_settlements FOR INSERT TO ai_res_api_group WITH CHECK ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_llm_poc_settlements_owner_migration ON platform.llm_poc_settlements TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_llm_poc_settlements_read ON platform.llm_poc_settlements FOR SELECT TO ai_res_api_group USING ((account_id = (NULLIF(current_setting('app.llm_poc_budget_id'::text, true), ''::text))::uuid));

CREATE POLICY p_manager_epic_context_owner ON platform.manager_epic_context_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_audit_owner_migration ON platform.model_admission_audit TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_audit_read ON platform.model_admission_audit FOR SELECT TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_audit_write ON platform.model_admission_audit FOR INSERT TO ai_res_api_group WITH CHECK ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_calls_finalize ON platform.model_admission_calls FOR UPDATE TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid)) WITH CHECK ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_calls_owner_migration ON platform.model_admission_calls TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_calls_read ON platform.model_admission_calls FOR SELECT TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_calls_write ON platform.model_admission_calls FOR INSERT TO ai_res_api_group WITH CHECK ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_controls_owner_migration ON platform.model_admission_controls TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_controls_read ON platform.model_admission_controls FOR SELECT TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_controls_write ON platform.model_admission_controls FOR UPDATE TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid)) WITH CHECK ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_model_admission_decisions_owner_migration ON platform.model_admission_decisions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_operators_owner_migration ON platform.model_admission_operators TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_versions_owner_migration ON platform.model_admission_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_model_admission_versions_read ON platform.model_admission_versions FOR SELECT TO ai_res_api_group USING ((profile_id = (NULLIF(current_setting('app.model_profile_id'::text, true), ''::text))::uuid));

CREATE POLICY p_operation_assignments_api_tenant ON platform.operation_execution_assignments TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_operation_assignments_owner_migration ON platform.operation_execution_assignments TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_coordination_delivery_api ON platform.plan_coordination_deliveries TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_plan_coordination_delivery_owner ON platform.plan_coordination_deliveries TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_dispatch_wakes_owner ON platform.plan_dispatch_wakes TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_platform_auth_events_admin ON platform.platform_auth_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_platform_auth_events_insert ON platform.platform_auth_events FOR INSERT TO ai_res_platform_api_group WITH CHECK (((((reason = ANY (ARRAY['INVALID_CREDENTIAL'::text, 'EXPIRED_OR_REPLAY'::text, 'ASSIGNMENT_DENIED'::text, 'INVALID_REQUEST'::text])) AND (action IS NULL)) OR ((reason = 'AUTHORIZED'::text) AND (action = ANY (ARRAY['AUTHORIZE_START'::text, 'REGISTER_TASK'::text, 'CHECK_TASK'::text, 'AUTHORIZE_RECONCILIATION_DESCRIBE'::text, 'AUTHORIZE_BOUND_STATUS'::text, 'AUTHORIZE_BOUND_CANCEL'::text, 'AUTHORIZE_WORKER_SCHEDULE'::text, 'REGISTER_WORKER_ACTIVITY'::text, 'CHECK_WORKER_ACTIVITY_REPLY'::text, 'AUTHORIZE_PLAN_DISPATCH_WAKE'::text, 'AUTHORIZE_PLAN_COORDINATION_NOTICE'::text])))) IS TRUE));

CREATE POLICY p_platform_nonces_migration ON platform.platform_request_nonces TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_platform_nonces_platform_insert ON platform.platform_request_nonces FOR INSERT TO ai_res_platform_api_group WITH CHECK (((issuer = ANY (ARRAY['MANAGER_RUNTIME'::text, 'TEMPORAL_AUTH_CONTROL'::text])) AND (expires_at > clock_timestamp())));

CREATE POLICY p_platform_nonces_worker_insert ON platform.platform_request_nonces FOR INSERT TO ai_res_owner WITH CHECK (((issuer = 'WORKER_RUNTIME'::text) AND (expires_at > clock_timestamp())));

CREATE POLICY p_task_issuance_receipts_control ON platform.task_issuance_receipts TO ai_res_platform_api_group USING ((current_setting('app.platform_action'::text, true) = ANY (ARRAY['auth.task_issue'::text, 'auth.task_check'::text]))) WITH CHECK ((current_setting('app.platform_action'::text, true) = 'auth.task_issue'::text));

CREATE POLICY p_task_issuance_receipts_migration ON platform.task_issuance_receipts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_activity_receipts_owner ON platform.worker_activity_receipts TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_dispatch_assignments_owner ON platform.worker_dispatch_assignments TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_worker_dispatch_assignments_tenant ON platform.worker_dispatch_assignments TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM (agents.worker_runs w
     JOIN platform.operation_execution_assignments a ON (((a.operation_id = w.operation_id) AND (a.organization_id = w.organization_id) AND (a.project_id = w.project_id))))
  WHERE ((w.id = worker_dispatch_assignments.worker_run_id) AND (a.id = worker_dispatch_assignments.operation_assignment_id)))));

ALTER TABLE platform.plan_coordination_deliveries ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.plan_dispatch_wakes ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.platform_auth_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.platform_request_nonces ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.task_issuance_receipts ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.worker_activity_receipts ENABLE ROW LEVEL SECURITY;

ALTER TABLE platform.worker_dispatch_assignments ENABLE ROW LEVEL SECURITY;

ALTER TABLE project.notification_deliveries ENABLE ROW LEVEL SECURITY;

ALTER TABLE project.notification_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE project.notification_preferences ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_notification_deliveries_migration ON project.notification_deliveries TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_notification_deliveries_scope ON project.notification_deliveries TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_notification_events_migration ON project.notification_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_notification_events_scope ON project.notification_events TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_notification_preferences_migration ON project.notification_preferences TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_notification_preferences_scope ON project.notification_preferences TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (recipient_id = (NULLIF(current_setting('app.notification_recipient_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_project_events_owner_migration ON project.project_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_project_events_tenant_scope ON project.project_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM project.projects p
  WHERE ((p.id = project_events.project_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM project.projects p
  WHERE ((p.id = project_events.project_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_project_memberships_owner_migration ON project.project_memberships TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_project_memberships_tenant_scope ON project.project_memberships TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

CREATE POLICY p_projects_owner_migration ON project.projects TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_projects_tenant_scope ON project.projects TO ai_res_api_group USING ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid));

ALTER TABLE project.project_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE project.project_memberships ENABLE ROW LEVEL SECURITY;

ALTER TABLE project.projects ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_requirement_epics_owner_migration ON requirements.requirement_epics TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_requirement_epics_tenant_scope ON requirements.requirement_epics TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_requirement_events_owner_migration ON requirements.requirement_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_requirement_events_tenant_scope ON requirements.requirement_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM requirements.requirements p
  WHERE ((p.id = requirement_events.requirement_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM requirements.requirements p
  WHERE ((p.id = requirement_events.requirement_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_requirement_versions_owner_migration ON requirements.requirement_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_requirement_versions_tenant_scope ON requirements.requirement_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_requirements_owner_migration ON requirements.requirements TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_requirements_tenant_scope ON requirements.requirements TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE requirements.requirement_epics ENABLE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirement_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirement_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE requirements.requirements ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_source_events_owner_migration ON sources.source_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_source_events_tenant_scope ON sources.source_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM sources.sources p
  WHERE ((p.id = source_events.source_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM sources.sources p
  WHERE ((p.id = source_events.source_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_source_versions_owner_migration ON sources.source_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_source_versions_tenant_scope ON sources.source_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_sources_owner_migration ON sources.sources TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_sources_tenant_scope ON sources.sources TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_uploads_owner_migration ON sources.uploads TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_uploads_tenant_scope ON sources.uploads TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE sources.source_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE sources.source_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE sources.sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE sources.uploads ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_traceability_links_owner_migration ON traceability.traceability_links TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_traceability_links_tenant_scope ON traceability.traceability_links TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE traceability.traceability_links ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.epic_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.epics ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interaction_attachments ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interaction_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.manager_interactions ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.manager_proposal_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.manager_question_journal ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_epic_events_owner_migration ON work.epic_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_epic_events_tenant_scope ON work.epic_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM work.epics p
  WHERE ((p.id = epic_events.epic_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM work.epics p
  WHERE ((p.id = epic_events.epic_id) AND (p.organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (p.project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)))));

CREATE POLICY p_epics_owner_migration ON work.epics TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_epics_tenant_scope ON work.epics TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_interaction_attachments_migration ON work.manager_interaction_attachments TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_interaction_attachments_tenant ON work.manager_interaction_attachments TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_interaction_events_migration ON work.manager_interaction_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_interaction_events_tenant ON work.manager_interaction_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM work.manager_interactions p
  WHERE (p.id = manager_interaction_events.interaction_id))));

CREATE POLICY p_manager_interactions_migration ON work.manager_interactions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_interactions_platform ON work.manager_interactions FOR SELECT TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = ANY (ARRAY['manager.read_input'::text, 'manager.record_draft'::text]))));

CREATE POLICY p_manager_interactions_tenant ON work.manager_interactions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_proposal_versions_migration ON work.manager_proposal_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_proposal_versions_tenant ON work.manager_proposal_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_manager_proposals_context ON work.manager_proposal_versions AS RESTRICTIVE FOR INSERT TO ai_res_platform_api_group WITH CHECK (platform.manager_epic_context_matches_draft((NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid, context_version_id));

CREATE POLICY p_manager_proposals_platform ON work.manager_proposal_versions TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'manager.record_draft'::text) AND (EXISTS ( SELECT 1
   FROM work.manager_interactions i
  WHERE ((i.id = manager_proposal_versions.interaction_id) AND (i.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))))));

CREATE POLICY p_manager_question_journal_migration ON work.manager_question_journal TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_manager_question_journal_tenant ON work.manager_question_journal TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (EXISTS ( SELECT 1
   FROM work.manager_interactions i
  WHERE ((i.id = manager_question_journal.interaction_id) AND (i.epic_id = manager_question_journal.epic_id))))));

CREATE POLICY p_plan_executions_migration ON work.plan_executions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_executions_platform ON work.plan_executions FOR SELECT TO ai_res_platform_api_group USING (((current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_plan_executions_tenant ON work.plan_executions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_plan_item_tasks_migration ON work.plan_item_tasks TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_item_tasks_platform ON work.plan_item_tasks TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid) AND (EXISTS ( SELECT 1
   FROM (work.plan_executions e
     JOIN governance.plan_version_decisions d ON ((d.id = e.decision_id)))
  WHERE ((e.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid) AND (d.decision = 'APPROVE'::text) AND (plan_item_tasks.item_id = ANY (d.approved_items)))))));

CREATE POLICY p_plan_item_tasks_tenant ON work.plan_item_tasks TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_plan_version_events_migration ON work.plan_version_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_version_events_tenant ON work.plan_version_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM work.plan_versions p
  WHERE (p.id = plan_version_events.plan_version_id))));

CREATE POLICY p_plan_versions_migration ON work.plan_versions TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plan_versions_platform ON work.plan_versions FOR SELECT TO ai_res_platform_api_group USING (((current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.plan_executions e
  WHERE (e.plan_version_id = plan_versions.id)))));

CREATE POLICY p_plan_versions_tenant ON work.plan_versions TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_plans_migration ON work.plans TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_plans_platform ON work.plans FOR SELECT TO ai_res_platform_api_group USING (((current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.plan_versions v
  WHERE (v.plan_id = plans.id)))));

CREATE POLICY p_plans_tenant ON work.plans TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_task_dependencies_owner_migration ON work.task_dependencies TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_task_dependencies_platform ON work.task_dependencies FOR INSERT TO ai_res_platform_api_group WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.tasks t
  WHERE ((t.id = task_dependencies.task_id) AND (t.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)))) AND (EXISTS ( SELECT 1
   FROM work.tasks t
  WHERE ((t.id = task_dependencies.depends_on_task_id) AND (t.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))))));

CREATE POLICY p_task_dependencies_tenant_scope ON work.task_dependencies TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_task_events_migration ON work.task_events TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_task_events_platform ON work.task_events TO ai_res_platform_api_group USING (((current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.tasks t
  WHERE ((t.id = task_events.task_id) AND (t.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid)))))) WITH CHECK (((event_type = 'task.created'::text) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (EXISTS ( SELECT 1
   FROM work.tasks t
  WHERE ((t.id = task_events.task_id) AND (t.operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid))))));

CREATE POLICY p_task_events_tenant ON work.task_events TO ai_res_api_group USING ((EXISTS ( SELECT 1
   FROM work.tasks p
  WHERE (p.id = task_events.task_id))));

CREATE POLICY p_task_requirements_owner_migration ON work.task_requirements TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_task_requirements_tenant_scope ON work.task_requirements TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

CREATE POLICY p_tasks_owner_migration ON work.tasks TO ai_res_owner USING ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text)) WITH CHECK ((COALESCE(current_setting('app.migration_mode'::text, true), ''::text) = 'on'::text));

CREATE POLICY p_tasks_platform ON work.tasks TO ai_res_platform_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid) AND (current_setting('app.platform_action'::text, true) = 'plan.materialize_tasks'::text) AND (operation_id = (NULLIF(current_setting('app.platform_operation_id'::text, true), ''::text))::uuid) AND (status = 'PROPOSED'::text)));

CREATE POLICY p_tasks_tenant_scope ON work.tasks TO ai_res_api_group USING (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid))) WITH CHECK (((organization_id = (NULLIF(current_setting('app.organization_id'::text, true), ''::text))::uuid) AND (project_id = (NULLIF(current_setting('app.project_id'::text, true), ''::text))::uuid)));

ALTER TABLE work.plan_executions ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.plan_item_tasks ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.plan_version_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.plan_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.plans ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.task_dependencies ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.task_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.task_requirements ENABLE ROW LEVEL SECURITY;

ALTER TABLE work.tasks ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA agents TO ai_res_api_group;
GRANT USAGE ON SCHEMA agents TO ai_res_outbox_group;
GRANT USAGE ON SCHEMA agents TO ai_res_consumer_group;
GRANT USAGE ON SCHEMA agents TO ai_res_platform_api_group;

GRANT USAGE ON SCHEMA artifacts TO ai_res_api_group;

GRANT USAGE ON SCHEMA audit TO ai_res_api_group;
GRANT USAGE ON SCHEMA audit TO ai_res_outbox_group;
GRANT USAGE ON SCHEMA audit TO ai_res_consumer_group;
GRANT USAGE ON SCHEMA audit TO ai_res_auditor_group;
GRANT USAGE ON SCHEMA audit TO ai_res_platform_api_group;

GRANT USAGE ON SCHEMA context TO ai_res_api_group;

GRANT USAGE ON SCHEMA decisions TO ai_res_api_group;

GRANT USAGE ON SCHEMA execution TO ai_res_api_group;
GRANT USAGE ON SCHEMA execution TO ai_res_consumer_group;

GRANT USAGE ON SCHEMA governance TO ai_res_api_group;
GRANT USAGE ON SCHEMA governance TO ai_res_platform_api_group;

GRANT USAGE ON SCHEMA iam TO ai_res_api_group;

GRANT USAGE ON SCHEMA integrations TO ai_res_api_group;

GRANT USAGE ON SCHEMA knowledge TO ai_res_api_group;

GRANT USAGE ON SCHEMA operations TO ai_res_api_group;
GRANT USAGE ON SCHEMA operations TO ai_res_outbox_group;
GRANT USAGE ON SCHEMA operations TO ai_res_consumer_group;
GRANT USAGE ON SCHEMA operations TO ai_res_platform_api_group;

GRANT USAGE ON SCHEMA organization TO ai_res_api_group;

GRANT USAGE ON SCHEMA platform TO ai_res_api_group;
GRANT USAGE ON SCHEMA platform TO ai_res_model_admission_operator;
GRANT USAGE ON SCHEMA platform TO ai_res_platform_api_group;
GRANT USAGE ON SCHEMA platform TO ai_res_worker_platform_api_group;

GRANT USAGE ON SCHEMA project TO ai_res_api_group;

REVOKE USAGE ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA requirements TO ai_res_api_group;

GRANT USAGE ON SCHEMA sources TO ai_res_api_group;

GRANT USAGE ON SCHEMA traceability TO ai_res_api_group;

GRANT USAGE ON SCHEMA work TO ai_res_api_group;
GRANT USAGE ON SCHEMA work TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION agents.assert_worker_run_started_ready() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.assign_coordination_completion_event() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.assign_worker_coordination_decision_event() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.assign_worker_coordination_requested_event() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.audit_worker_rework_decision() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.audit_worker_rework_lineage() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.bind_worker_rework_source() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.count_outstanding_worker_coordination(org_ref uuid, project_ref uuid, source_run_ref uuid, excluded_request_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION agents.count_outstanding_worker_coordination(org_ref uuid, project_ref uuid, source_run_ref uuid, excluded_request_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION agents.guard_coordination_execution_facts() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.guard_worker_definition() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.guard_worker_definition_version() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.guard_worker_run_start() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.lock_worker_definition_lifecycle() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.require_coordination_execution_for_allow() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.require_current_standard_rework_evidence() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.require_rework_decision_projection() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.require_started_open_run() FROM PUBLIC;

REVOKE ALL ON FUNCTION agents.worker_rework_review_ref(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamp with time zone, details jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION agents.worker_rework_review_ref(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, decided_at timestamp with time zone, details jsonb) TO ai_res_api_group;

REVOKE ALL ON FUNCTION artifacts.guard_publication_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.approve_assigned_start_replay(operation_ref uuid, event_ref uuid, expected_count integer, actor_ref uuid, session_ref uuid, request_ref uuid, audit_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION audit.approve_assigned_start_replay(operation_ref uuid, event_ref uuid, expected_count integer, actor_ref uuid, session_ref uuid, request_ref uuid, audit_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION audit.assert_checkpoint_advances() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.assert_outbox_matches_event() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.assert_replay_count_step() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.authorize_assigned_delivery(row_ref uuid, owner_ref text, attempt integer, generation integer, namespace_ref text, request_nonce uuid, credential_expires timestamp with time zone, request_correlation uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION audit.authorize_assigned_delivery(row_ref uuid, owner_ref text, attempt integer, generation integer, namespace_ref text, request_nonce uuid, credential_expires timestamp with time zone, request_correlation uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION audit.guard_assigned_start_quarantine() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.inspect_assigned_start_replay(operation_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION audit.inspect_assigned_start_replay(operation_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION audit.worker_coordination_completed_outbox() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.worker_coordination_decision_outbox() FROM PUBLIC;

REVOKE ALL ON FUNCTION audit.worker_coordination_requested_outbox() FROM PUBLIC;

REVOKE ALL ON FUNCTION context.assert_package_version_complete() FROM PUBLIC;

REVOKE ALL ON FUNCTION context.guard_item_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION context.stamp_creation_transaction() FROM PUBLIC;

REVOKE ALL ON FUNCTION decisions.fence_plan_completeness() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.assigned_worker_model_hold_hash(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb) FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.check_worker_envelope_coordination() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.check_worker_qa_envelope() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.check_worker_qa_input_scope() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.check_worker_result_input_scope() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.finish_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean, final_tokens bigint, final_cost numeric) FROM PUBLIC;
GRANT ALL ON FUNCTION execution.finish_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, expected_tokens bigint, expected_cost numeric, was_released boolean, final_tokens bigint, final_cost numeric) TO ai_res_api_group;

REVOKE ALL ON FUNCTION execution.guard_check_result_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.guard_readiness_error_outcome() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.lock_run_for_evaluation() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.matches_assigned_worker_model_dispatch(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) FROM PUBLIC;
GRANT ALL ON FUNCTION execution.matches_assigned_worker_model_dispatch(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) TO ai_res_api_group;

REVOKE ALL ON FUNCTION execution.matches_assigned_worker_model_dispatch_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.matches_primary_worker_lineage(org_ref uuid, project_ref uuid, child_ref uuid, parent_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION execution.matches_primary_worker_lineage(org_ref uuid, project_ref uuid, child_ref uuid, parent_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION execution.read_assigned_worker_budget_input(purpose text, assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.require_confirmed_worker_entry() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.require_current_dispatch_lease() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.require_worker_qa_input_start() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.require_worker_result_input_start() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.require_worker_start_issuance() FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.reserve_assigned_worker_model_budget(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) FROM PUBLIC;
GRANT ALL ON FUNCTION execution.reserve_assigned_worker_model_budget(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) TO ai_res_api_group;

REVOKE ALL ON FUNCTION execution.reserve_assigned_worker_model_budget_scope(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, quote jsonb, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) FROM PUBLIC;

REVOKE ALL ON FUNCTION execution.reserve_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) FROM PUBLIC;
GRANT ALL ON FUNCTION execution.reserve_product_model_budget(operation_ref uuid, assignment_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, grant_ref uuid, reservation_ref uuid, requested_tokens bigint, requested_cost numeric) TO ai_res_api_group;

REVOKE ALL ON FUNCTION governance.assert_baseline_approved() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.assert_baseline_complete() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.audit_worker_manager_rework_review() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.check_manager_worker_result_decision() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.check_plan_worker_readiness_assignment() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_approval_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_baseline_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_baseline_item_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_rule_approver() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_rule_record_scope() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_version_facts() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_manager_rework_review() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_result_verification() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_review_disclosure() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_review_finding() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_review_schedule() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.guard_worker_verification_plan() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.lock_current_manager_review_context(org_ref uuid, project_ref uuid, context_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION governance.lock_current_manager_review_context(org_ref uuid, project_ref uuid, context_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION governance.lock_worker_review_source() FROM PUBLIC;

REVOKE ALL ON FUNCTION governance.standard_worker_rework_evidenced(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, context_ref uuid, verification_ref uuid, observed_at timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION governance.standard_worker_rework_evidenced(org_ref uuid, project_ref uuid, run_ref uuid, result_ref uuid, context_ref uuid, verification_ref uuid, observed_at timestamp with time zone) TO ai_res_api_group;

REVOKE ALL ON FUNCTION platform.advance_by_one() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.append_worker_result_submitted(worker_run_ref uuid, worker_result_ref uuid, event_ref uuid, outbox_ref uuid, correlation_ref uuid) FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.apply_owner_identity_decision(o uuid, u uuid, sid uuid, p uuid, d uuid, reviewed jsonb, cmd_text text, expected_text text, observed_text text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.apply_owner_identity_decision(o uuid, u uuid, sid uuid, p uuid, d uuid, reviewed jsonb, cmd_text text, expected_text text, observed_text text) TO ai_res_model_admission_operator;

REVOKE ALL ON FUNCTION platform.assert_event_sequence_contiguous() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.assert_version_number_contiguous() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.bound_workflow_task_command_binding(oid uuid, rid uuid, ns text, q text, digest bytea) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.bound_workflow_task_command_binding(oid uuid, rid uuid, ns text, q text, digest bytea) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.bound_workflow_task_context(oid uuid, rid uuid, ns text, q text, digest bytea) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.bound_workflow_task_context(oid uuid, rid uuid, ns text, q text, digest bytea) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.capture_manager_epic_context(oid uuid, aid uuid, rid uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.capture_manager_epic_context(oid uuid, aid uuid, rid uuid) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.check_plan_coordination_delivery_target() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.check_worker_activity_heartbeat(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.check_worker_activity_heartbeat(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.check_worker_activity_reply(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer, outcome text, worker_result_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.check_worker_activity_reply(operation_ref uuid, workflow_run_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer, outcome text, worker_result_ref uuid) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.consume_worker_platform_nonce(request_nonce uuid, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.consume_worker_platform_nonce(request_nonce uuid, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.fence_model_profile_lifecycle() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.finish_llm_poc_settlement() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.forbid_unset() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.freeze_when_status_in() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_admission_reapproval_generation() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_llm_poc_account() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_llm_poc_attempt() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_llm_poc_settlement() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_model_admission_call() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_model_admission_control() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_model_dispatch_audit() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_model_profile() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.guard_status_transition() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.keep_columns_immutable() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.keep_non_decreasing() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.keep_operation_assignment_binding() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.keep_plan_dispatch_wake_identity() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.keep_terminal_status() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.lock_manager_epic_context_assignment(oid uuid, expected_action text) FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.lock_model_profile_for_read(profile_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.lock_model_profile_for_read(profile_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION platform.lock_worker_input_first(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.lock_worker_input_first(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.lock_worker_input_resources(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.lock_worker_input_resources(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.lock_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.lock_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.manager_epic_context_matches_draft(oid uuid, cid uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.manager_epic_context_matches_draft(oid uuid, cid uuid) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_bound_execution_status(oid uuid, rid uuid, ns text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_bound_execution_status(oid uuid, rid uuid, ns text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_bound_manager_task(oid uuid, rid uuid, ns text, queue text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_bound_manager_task(oid uuid, rid uuid, ns text, queue text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_operation_dispatch(aid uuid, wid text, wtype text, ns text, queue text, major integer, digest bytea) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_operation_dispatch(aid uuid, wid text, wtype text, ns text, queue text, major integer, digest bytea) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_plan_coordination_notice(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_plan_coordination_notice(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_plan_dispatch_wake(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_plan_dispatch_wake(event_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated_ref uuid) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_reconciliation_describe(oid uuid, rid uuid, ns text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_reconciliation_describe(oid uuid, rid uuid, ns text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_worker_checkpoint_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, action_ref text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_worker_checkpoint_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, action_ref text) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_worker_dispatch(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_worker_dispatch(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_worker_notice_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_worker_notice_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.matches_worker_result_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.matches_worker_result_action(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.owner_identity_snapshot(o uuid, u uuid, sid uuid, p uuid, d uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.owner_identity_snapshot(o uuid, u uuid, sid uuid, p uuid, d uuid) TO ai_res_model_admission_operator;

REVOKE ALL ON FUNCTION platform.pending_plan_dispatch_wakes(after_ref uuid, page_size integer, namespace_ref text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.pending_plan_dispatch_wakes(after_ref uuid, page_size integer, namespace_ref text) TO ai_res_api_group;

REVOKE ALL ON FUNCTION platform.plan_dispatch_wake_eligible(dispatch_ref uuid, operation_ref uuid, workflow_run_ref uuid, namespace_ref text, invalidated boolean) FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.read_admitted_worker_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_admitted_worker_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.read_admitted_worker_qa_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_admitted_worker_qa_input(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.read_assigned_plan_worker_dispatch(plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_assigned_plan_worker_dispatch(plan_assignment_ref uuid, operation_ref uuid, workflow_ref text, workflow_run_ref uuid) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.read_worker_primary_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_worker_primary_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.read_worker_qa_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_worker_qa_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.read_worker_qa_model_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.read_worker_qa_model_delivery(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, profile_ref uuid, profile_version_ref integer, output_limit integer, call_timeout double precision) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.record_plan_dispatch_wake_delivered(event_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.record_plan_dispatch_wake_delivered(event_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION platform.register_worker_activity(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.register_worker_activity(assignment_ref uuid, operation_ref uuid, workflow_run_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, namespace_ref text, activity_ref text, digest bytea, event_ref bigint, attempt_ref integer) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.reject_modification() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.require_initial_state() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.require_model_dispatch_audit() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.resolve_operation_assignment(aid uuid, oid uuid, wid text, rid uuid, action text) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.resolve_operation_assignment(aid uuid, oid uuid, wid text, rid uuid, action text) TO ai_res_platform_api_group;

REVOKE ALL ON FUNCTION platform.resolve_worker_input_attempt(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.resolve_worker_input_attempt(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.resolve_worker_input_policy_facts(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.resolve_worker_input_policy_facts(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, first_input boolean) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.resolve_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.resolve_worker_input_resume(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.resolve_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.resolve_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.stage_plan_dispatch_wake(dispatch_ref uuid, invalidated boolean) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.stage_plan_dispatch_wake(dispatch_ref uuid, invalidated boolean) TO ai_res_api_group;

REVOKE ALL ON FUNCTION platform.store_worker_coordination_notice(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, notice_text text, proposal_text text, audit_ref uuid, max_depth integer, max_outstanding integer, max_request_age interval, trusted_traceparent text, server_received_at timestamp with time zone) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.store_worker_coordination_notice(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, notice_text text, proposal_text text, audit_ref uuid, max_depth integer, max_outstanding integer, max_request_age interval, trusted_traceparent text, server_received_at timestamp with time zone) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.store_worker_notice_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, payload_text text, audit_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.store_worker_notice_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, key_digests jsonb, active_key text, payload_text text, audit_ref uuid) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.store_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, request_digest bytea, key_digests jsonb, active_key text, payload_text text, proposed_result_ref uuid, audit_ref uuid, event_ref uuid, outbox_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.store_worker_result_submission(assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid, grant_ref uuid, digest bytea, credential_expires timestamp with time zone, request_digest bytea, key_digests jsonb, active_key text, payload_text text, proposed_result_ref uuid, audit_ref uuid, event_ref uuid, outbox_ref uuid) TO ai_res_worker_platform_api_group;

REVOKE ALL ON FUNCTION platform.touch_row() FROM PUBLIC;

REVOKE ALL ON FUNCTION platform.transition_observed_model_dispatch(profile_ref uuid, call_ref uuid, profile_version_ref integer, generation_ref integer, sequence_ref bigint, request_ref_value text, expectation_digest bytea, claim boolean, audit_ref uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION platform.transition_observed_model_dispatch(profile_ref uuid, call_ref uuid, profile_version_ref integer, generation_ref integer, sequence_ref bigint, request_ref_value text, expectation_digest bytea, claim boolean, audit_ref uuid) TO ai_res_api_group;

REVOKE ALL ON FUNCTION sources.guard_source_version_insert() FROM PUBLIC;

REVOKE ALL ON FUNCTION traceability.assert_endpoint_exists() FROM PUBLIC;

REVOKE ALL ON FUNCTION work.require_open_operation() FROM PUBLIC;

REVOKE ALL ON FUNCTION work.require_platform_plan_item() FROM PUBLIC;

REVOKE ALL ON FUNCTION work.require_unsealed_interaction() FROM PUBLIC;

GRANT SELECT,INSERT ON TABLE agents.worker_coordination_executions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE agents.worker_coordination_manager_decisions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE agents.worker_coordination_policy_decisions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE agents.worker_coordination_requests TO ai_res_api_group;

GRANT SELECT ON TABLE agents.worker_definition_versions TO ai_res_api_group;

GRANT SELECT ON TABLE agents.worker_definitions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE agents.worker_results TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE agents.worker_run_events TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE agents.worker_runs TO ai_res_api_group;

GRANT SELECT(operation_id) ON TABLE agents.worker_runs TO ai_res_platform_api_group;

GRANT SELECT(status) ON TABLE agents.worker_runs TO ai_res_platform_api_group;

GRANT SELECT ON TABLE agents.worker_tool_grants TO ai_res_api_group;

GRANT UPDATE(rate_minute) ON TABLE agents.worker_tool_grants TO ai_res_api_group;

GRANT UPDATE(rate_count) ON TABLE agents.worker_tool_grants TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE artifacts.artifact_events TO ai_res_api_group;

GRANT SELECT ON TABLE artifacts.artifact_types TO ai_res_api_group;

GRANT SELECT ON TABLE artifacts.artifact_version_statuses TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE artifacts.artifact_versions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE artifacts.artifacts TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE artifacts.publications TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE artifacts.validation_reports TO ai_res_api_group;

GRANT INSERT ON TABLE audit.audit_events TO ai_res_api_group;
GRANT SELECT ON TABLE audit.audit_events TO ai_res_auditor_group;
GRANT INSERT ON TABLE audit.audit_events TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE audit.inbox_checkpoints TO ai_res_consumer_group;

GRANT UPDATE(last_sequence) ON TABLE audit.inbox_checkpoints TO ai_res_consumer_group;

GRANT UPDATE(updated_at) ON TABLE audit.inbox_checkpoints TO ai_res_consumer_group;

GRANT SELECT,INSERT ON TABLE audit.inbox_messages TO ai_res_consumer_group;

GRANT UPDATE(status) ON TABLE audit.inbox_messages TO ai_res_consumer_group;

GRANT UPDATE(processed_at) ON TABLE audit.inbox_messages TO ai_res_consumer_group;

GRANT UPDATE(error_code) ON TABLE audit.inbox_messages TO ai_res_consumer_group;

GRANT INSERT ON TABLE audit.outbox_events TO ai_res_api_group;
GRANT SELECT ON TABLE audit.outbox_events TO ai_res_outbox_group;
GRANT INSERT ON TABLE audit.outbox_events TO ai_res_platform_api_group;

GRANT UPDATE(status) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(available_at) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(attempt_count) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(last_error_code) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(lease_owner) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(lease_until) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(published_at) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT UPDATE(replay_count) ON TABLE audit.outbox_events TO ai_res_outbox_group;

GRANT SELECT,INSERT ON TABLE context.context_package_items TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE context.context_package_versions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE context.context_packages TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.assumptions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.conflicts TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.decisions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.hypotheses TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.issues TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.risks TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE decisions.unknowns TO ai_res_api_group;

GRANT SELECT ON TABLE execution.legacy_worker_run_starts TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.readiness_check_results TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.readiness_dispatch_leases TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.readiness_evaluation_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.readiness_evaluations TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.readiness_event_streams TO ai_res_api_group;

GRANT UPDATE(last_event_sequence) ON TABLE execution.readiness_event_streams TO ai_res_api_group;

GRANT UPDATE(row_version) ON TABLE execution.readiness_event_streams TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.worker_budget_reservations TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.worker_budget_settlements TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.worker_result_input_scopes TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.worker_run_budgets TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE execution.worker_run_grants TO ai_res_api_group;

GRANT UPDATE(revoked_at) ON TABLE execution.worker_run_grants TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.approvals TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.baseline_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.baseline_items TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.baselines TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.change_request_events TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE governance.change_requests TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.manager_proposal_decisions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.manager_worker_result_decisions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.plan_version_decisions TO ai_res_api_group;

GRANT SELECT(id) ON TABLE governance.plan_version_decisions TO ai_res_platform_api_group;

GRANT SELECT(plan_version_id) ON TABLE governance.plan_version_decisions TO ai_res_platform_api_group;

GRANT SELECT(decision) ON TABLE governance.plan_version_decisions TO ai_res_platform_api_group;

GRANT SELECT(approved_items) ON TABLE governance.plan_version_decisions TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE governance.plan_worker_readiness_decisions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.reviews TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.rule_evaluations TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.rule_exception_revocations TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.rule_exceptions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.rule_runtime_controls TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.rule_validation_reports TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE governance.rule_versions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE governance.rules TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_manager_rework_reviews TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_result_reviews TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_result_verifications TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_review_disclosures TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_review_findings TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE governance.worker_verification_plans TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.credentials TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.mfa_factors TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.mfa_recovery_codes TO ai_res_api_group;

GRANT SELECT ON TABLE iam.roles TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.service_identities TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.sessions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE iam.users TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE knowledge.extraction_records TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE operations.operation_events TO ai_res_api_group;
GRANT INSERT ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT(event_id) ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT(operation_id) ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT(aggregate_sequence) ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT(event_type) ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT(schema_version) ON TABLE operations.operation_events TO ai_res_platform_api_group;

GRANT SELECT ON TABLE operations.operation_types TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE operations.operations TO ai_res_api_group;

GRANT SELECT(id) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(organization_id) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(project_id) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(operation_type) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(status),UPDATE(status) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT UPDATE(workflow_id) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT UPDATE(result_ref) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT UPDATE(problem_ref) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT UPDATE(started_at) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(completed_at),UPDATE(completed_at) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(last_event_sequence),UPDATE(last_event_sequence) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT(row_version),UPDATE(row_version) ON TABLE operations.operations TO ai_res_platform_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE organization.memberships TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE organization.organizations TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE platform.bootstrap_state TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE platform.display_number_counters TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE platform.idempotency_records TO ai_res_api_group;

GRANT SELECT ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(account_id) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(sequence) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(request_ref) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(case_ref) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(body_sha256) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(payload_bytes) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(stream) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT INSERT(max_output_tokens) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT UPDATE(state) ON TABLE platform.llm_poc_attempts TO ai_res_api_group;

GRANT SELECT ON TABLE platform.llm_poc_budget_accounts TO ai_res_api_group;

GRANT UPDATE(attempt_sequence) ON TABLE platform.llm_poc_budget_accounts TO ai_res_api_group;

GRANT UPDATE(blocked) ON TABLE platform.llm_poc_budget_accounts TO ai_res_api_group;

GRANT SELECT ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT INSERT(account_id) ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT INSERT(attempt_id) ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT INSERT(action) ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT INSERT(reason_code) ON TABLE platform.llm_poc_budget_audit TO ai_res_api_group;

GRANT SELECT ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(account_id) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(attempt_id) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(outcome) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(reason_code) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(input_tokens) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(output_tokens) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(provider_request_ref) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT INSERT(proof_sha256) ON TABLE platform.llm_poc_settlements TO ai_res_api_group;

GRANT SELECT ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT INSERT(profile_id) ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT INSERT(call_id) ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT INSERT(event_type) ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT INSERT(reason_code) ON TABLE platform.model_admission_audit TO ai_res_api_group;

GRANT SELECT ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(profile_id) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(generation) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(call_sequence) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(request_ref) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(expected_sha256) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT UPDATE(status) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT UPDATE(observed_sha256) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT UPDATE(finalized_at) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT INSERT(dispatch_phase) ON TABLE platform.model_admission_calls TO ai_res_api_group;

GRANT SELECT ON TABLE platform.model_admission_controls TO ai_res_api_group;

GRANT UPDATE(blocked) ON TABLE platform.model_admission_controls TO ai_res_api_group;

GRANT UPDATE(call_sequence) ON TABLE platform.model_admission_controls TO ai_res_api_group;

GRANT SELECT ON TABLE platform.model_admission_versions TO ai_res_api_group;

GRANT SELECT ON TABLE platform.model_profiles TO ai_res_api_group;

GRANT SELECT ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(organization_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(project_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(operation_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(workflow_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(workflow_type) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(namespace) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(task_queue) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(workflow_contract_version) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(input_digest) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(correlation_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT INSERT(allowed_actions) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT UPDATE(workflow_run_id) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT UPDATE(revoked_at) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT UPDATE(start_admitted) ON TABLE platform.operation_execution_assignments TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE platform.plan_coordination_deliveries TO ai_res_api_group;

GRANT INSERT(id) ON TABLE platform.platform_auth_events TO ai_res_platform_api_group;

GRANT INSERT(correlation_id) ON TABLE platform.platform_auth_events TO ai_res_platform_api_group;

GRANT INSERT(reason) ON TABLE platform.platform_auth_events TO ai_res_platform_api_group;

GRANT INSERT(action) ON TABLE platform.platform_auth_events TO ai_res_platform_api_group;

GRANT INSERT(issuer) ON TABLE platform.platform_request_nonces TO ai_res_platform_api_group;

GRANT INSERT(nonce) ON TABLE platform.platform_request_nonces TO ai_res_platform_api_group;

GRANT INSERT(expires_at) ON TABLE platform.platform_request_nonces TO ai_res_platform_api_group;

GRANT SELECT(token_digest),INSERT(token_digest) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(principal),INSERT(principal) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(namespace),INSERT(namespace) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(queue),INSERT(queue) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(task_kind),INSERT(task_kind) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(operation_id),INSERT(operation_id) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT(workflow_run_id),INSERT(workflow_run_id) ON TABLE platform.task_issuance_receipts TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE platform.worker_dispatch_assignments TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE project.notification_deliveries TO ai_res_api_group;

GRANT UPDATE(published_at) ON TABLE project.notification_deliveries TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE project.notification_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE project.notification_preferences TO ai_res_api_group;

GRANT UPDATE(interval_seconds) ON TABLE project.notification_preferences TO ai_res_api_group;

GRANT UPDATE(row_version) ON TABLE project.notification_preferences TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE project.project_events TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE project.project_memberships TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE project.projects TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE requirements.requirement_epics TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE requirements.requirement_events TO ai_res_api_group;

GRANT SELECT ON TABLE requirements.requirement_types TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE requirements.requirement_versions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE requirements.requirements TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE sources.source_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE sources.source_versions TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE sources.sources TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE sources.uploads TO ai_res_api_group;

GRANT SELECT ON TABLE traceability.link_type_rules TO ai_res_api_group;

GRANT SELECT ON TABLE traceability.link_types TO ai_res_api_group;

GRANT SELECT ON TABLE traceability.object_types TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE traceability.traceability_links TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.epic_events TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE work.epics TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.manager_interaction_attachments TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.manager_interaction_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.manager_interactions TO ai_res_api_group;

GRANT SELECT(id) ON TABLE work.manager_interactions TO ai_res_platform_api_group;

GRANT SELECT(organization_id) ON TABLE work.manager_interactions TO ai_res_platform_api_group;

GRANT SELECT(project_id) ON TABLE work.manager_interactions TO ai_res_platform_api_group;

GRANT SELECT(operation_id) ON TABLE work.manager_interactions TO ai_res_platform_api_group;

GRANT SELECT(message) ON TABLE work.manager_interactions TO ai_res_platform_api_group;

GRANT UPDATE(row_version) ON TABLE work.manager_interactions TO ai_res_api_group;

GRANT UPDATE(last_event_sequence) ON TABLE work.manager_interactions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.manager_proposal_versions TO ai_res_api_group;

GRANT SELECT(id),INSERT(id) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(organization_id) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(project_id) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT SELECT(interaction_id),INSERT(interaction_id) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(goal) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(scope) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(primary_question) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT SELECT(content_hash),INSERT(content_hash) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT INSERT(context_version_id) ON TABLE work.manager_proposal_versions TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE work.manager_question_journal TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.plan_executions TO ai_res_api_group;

GRANT SELECT(organization_id) ON TABLE work.plan_executions TO ai_res_platform_api_group;

GRANT SELECT(project_id) ON TABLE work.plan_executions TO ai_res_platform_api_group;

GRANT SELECT(operation_id) ON TABLE work.plan_executions TO ai_res_platform_api_group;

GRANT SELECT(plan_version_id) ON TABLE work.plan_executions TO ai_res_platform_api_group;

GRANT SELECT(decision_id) ON TABLE work.plan_executions TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE work.plan_item_tasks TO ai_res_api_group;

GRANT INSERT(organization_id) ON TABLE work.plan_item_tasks TO ai_res_platform_api_group;

GRANT INSERT(project_id) ON TABLE work.plan_item_tasks TO ai_res_platform_api_group;

GRANT SELECT(operation_id),INSERT(operation_id) ON TABLE work.plan_item_tasks TO ai_res_platform_api_group;

GRANT SELECT(item_id),INSERT(item_id) ON TABLE work.plan_item_tasks TO ai_res_platform_api_group;

GRANT SELECT(task_id),INSERT(task_id) ON TABLE work.plan_item_tasks TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE work.plan_version_events TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.plan_versions TO ai_res_api_group;

GRANT SELECT(id) ON TABLE work.plan_versions TO ai_res_platform_api_group;

GRANT SELECT(plan_id) ON TABLE work.plan_versions TO ai_res_platform_api_group;

GRANT SELECT(snapshot) ON TABLE work.plan_versions TO ai_res_platform_api_group;

GRANT UPDATE(row_version) ON TABLE work.plan_versions TO ai_res_api_group;

GRANT UPDATE(last_event_sequence) ON TABLE work.plan_versions TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.plans TO ai_res_api_group;

GRANT SELECT(id) ON TABLE work.plans TO ai_res_platform_api_group;

GRANT SELECT(epic_id) ON TABLE work.plans TO ai_res_platform_api_group;

GRANT UPDATE(last_version) ON TABLE work.plans TO ai_res_api_group;

GRANT SELECT,INSERT ON TABLE work.task_dependencies TO ai_res_api_group;

GRANT INSERT(id) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT INSERT(organization_id) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT INSERT(project_id) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT INSERT(task_id) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT INSERT(depends_on_task_id) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT INSERT(created_by) ON TABLE work.task_dependencies TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE work.task_events TO ai_res_api_group;
GRANT INSERT ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT(event_id) ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT(task_id) ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT(aggregate_sequence) ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT(event_type) ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT(schema_version) ON TABLE work.task_events TO ai_res_platform_api_group;

GRANT SELECT,INSERT ON TABLE work.task_requirements TO ai_res_api_group;

GRANT SELECT,INSERT,UPDATE ON TABLE work.tasks TO ai_res_api_group;

GRANT SELECT(id),INSERT(id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(organization_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(project_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(operation_id),INSERT(operation_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(epic_id),INSERT(epic_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(derived_from_task_id),INSERT(derived_from_task_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(task_type) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(title),INSERT(title) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(description) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(acceptance_criteria) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(status),INSERT(status) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(priority) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(initiator_type) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(initiator_id) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT INSERT(created_by) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(row_version),UPDATE(row_version) ON TABLE work.tasks TO ai_res_platform_api_group;

GRANT SELECT(last_event_sequence),UPDATE(last_event_sequence) ON TABLE work.tasks TO ai_res_platform_api_group;

ALTER DEFAULT PRIVILEGES FOR ROLE ai_res_owner REVOKE ALL ON TYPES FROM PUBLIC;

ALTER DEFAULT PRIVILEGES FOR ROLE ai_res_owner REVOKE ALL ON FUNCTIONS FROM PUBLIC;
