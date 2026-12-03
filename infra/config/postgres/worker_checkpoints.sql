-- ADR-036. Version 1 of the private JSON checkpoint store. Provisioned outside Alembic.
BEGIN;
SET LOCAL ROLE ai_res_owner;

CREATE TABLE IF NOT EXISTS langgraph.worker_checkpoints (
    worker_run_id uuid NOT NULL,
    checkpoint_id text COLLATE "C" NOT NULL CHECK (length(checkpoint_id) BETWEEN 1 AND 128),
    parent_id text COLLATE "C",
    state jsonb NOT NULL CHECK (jsonb_typeof(state)='object'),
    metadata jsonb NOT NULL CHECK (jsonb_typeof(metadata)='object'),
    new_versions jsonb NOT NULL CHECK (jsonb_typeof(new_versions)='object'),
    PRIMARY KEY (worker_run_id,checkpoint_id),
    FOREIGN KEY (worker_run_id,parent_id) REFERENCES langgraph.worker_checkpoints(worker_run_id,checkpoint_id),
    CHECK ((state->>'id'=checkpoint_id) IS TRUE),
    CHECK (parent_id IS NULL OR (length(parent_id) BETWEEN 1 AND 128 AND parent_id<checkpoint_id))
);

CREATE TABLE IF NOT EXISTS langgraph.worker_checkpoint_writes (
    worker_run_id uuid NOT NULL,
    checkpoint_id text COLLATE "C" NOT NULL,
    task_id text COLLATE "C" NOT NULL CHECK (length(task_id) BETWEEN 1 AND 128),
    task_path text NOT NULL CHECK (length(task_path)<=128),
    writes jsonb NOT NULL CHECK (jsonb_typeof(writes)='array' AND jsonb_array_length(writes)>0),
    PRIMARY KEY (worker_run_id,checkpoint_id,task_id),
    FOREIGN KEY (worker_run_id,checkpoint_id) REFERENCES langgraph.worker_checkpoints(worker_run_id,checkpoint_id)
);

CREATE TABLE IF NOT EXISTS langgraph.worker_checkpoint_commands (
    worker_run_id uuid NOT NULL,
    idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 128),
    request_hash bytea NOT NULL CHECK (octet_length(request_hash)=32),
    PRIMARY KEY (worker_run_id,idempotency_key)
);

ALTER TABLE langgraph.worker_checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE langgraph.worker_checkpoints FORCE ROW LEVEL SECURITY;
ALTER TABLE langgraph.worker_checkpoint_writes ENABLE ROW LEVEL SECURITY;
ALTER TABLE langgraph.worker_checkpoint_writes FORCE ROW LEVEL SECURITY;
ALTER TABLE langgraph.worker_checkpoint_commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE langgraph.worker_checkpoint_commands FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS worker_checkpoint_thread ON langgraph.worker_checkpoints;
CREATE POLICY worker_checkpoint_thread ON langgraph.worker_checkpoints TO ai_res_checkpointer_group
    USING (worker_run_id=nullif(current_setting('app.checkpoint_worker_run_id',true),'')::uuid);
DROP POLICY IF EXISTS worker_checkpoint_thread ON langgraph.worker_checkpoint_writes;
CREATE POLICY worker_checkpoint_thread ON langgraph.worker_checkpoint_writes TO ai_res_checkpointer_group
    USING (worker_run_id=nullif(current_setting('app.checkpoint_worker_run_id',true),'')::uuid);
DROP POLICY IF EXISTS worker_checkpoint_thread ON langgraph.worker_checkpoint_commands;
CREATE POLICY worker_checkpoint_thread ON langgraph.worker_checkpoint_commands TO ai_res_checkpointer_group
    USING (worker_run_id=nullif(current_setting('app.checkpoint_worker_run_id',true),'')::uuid);

-- The audit definer also observes FORCE RLS. It may read only this transaction's thread marker.
DROP POLICY IF EXISTS worker_checkpoint_audit_marker ON langgraph.worker_checkpoint_commands;
CREATE POLICY worker_checkpoint_audit_marker ON langgraph.worker_checkpoint_commands FOR SELECT TO ai_res_owner
    USING (worker_run_id=nullif(current_setting('app.checkpoint_worker_run_id',true),'')::uuid);

REVOKE ALL ON langgraph.worker_checkpoints,langgraph.worker_checkpoint_writes,langgraph.worker_checkpoint_commands FROM PUBLIC;
GRANT USAGE ON SCHEMA langgraph TO ai_res_checkpointer_group;
GRANT SELECT,INSERT ON langgraph.worker_checkpoints,langgraph.worker_checkpoint_writes,langgraph.worker_checkpoint_commands TO ai_res_checkpointer_group;

-- In the storage transaction, record one exact authorized checkpoint command.
-- PL/pgSQL resolves domain relations at execution, after the migration job runs.
DROP FUNCTION IF EXISTS langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text);
CREATE OR REPLACE FUNCTION langgraph.audit_worker_checkpoint(
    event_ref uuid, assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
    grant_ref uuid, digest bytea, credential_expires timestamptz, action_ref text, policy_ref text, command_ref text
) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
DECLARE
    scope record;
BEGIN
    IF nullif(current_setting('app.checkpoint_worker_run_id',true),'')::uuid IS DISTINCT FROM worker_run_ref
        THEN RETURN false; END IF;
    IF action_ref IN ('worker_run.checkpoint_write','worker_run.checkpoint_pending_writes') THEN
        IF NOT EXISTS (SELECT 1 FROM langgraph.worker_checkpoint_commands c
            WHERE c.worker_run_id=worker_run_ref AND c.idempotency_key=command_ref
              AND c.idempotency_key ~ CASE action_ref WHEN 'worker_run.checkpoint_write' THEN '^checkpoint-[0-9a-f]{64}$'
                                         ELSE '^writes-[0-9a-f]{64}$' END)
        THEN RETURN false; END IF;
    ELSIF command_ref IS NOT NULL THEN RETURN false;
    END IF;
    -- Provision runs before Alembic, including on an already running database.
    IF to_regprocedure('platform.resolve_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text)') IS NOT NULL THEN
        SELECT binding.organization_id,binding.project_id,binding.correlation_id INTO scope
        FROM platform.resolve_worker_input_resume(
            assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,action_ref
        ) binding;
    ELSIF platform.matches_worker_checkpoint_action(
        assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires,action_ref
    ) THEN
        SELECT binding.organization_id,binding.project_id,binding.correlation_id INTO scope
        FROM platform.resolve_worker_input_resume(
            assignment_ref,operation_ref,worker_run_ref,evaluation_ref,grant_ref,digest,credential_expires
        ) binding;
    ELSE
        RETURN false;
    END IF;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM execution.worker_run_grants g
        WHERE (g.id,g.worker_run_id,g.organization_id,g.project_id,g.policy_version)=
              (grant_ref,worker_run_ref,scope.organization_id,scope.project_id,policy_ref)
    ) THEN RETURN false; END IF;

    INSERT INTO audit.audit_events(id,organization_id,project_id,occurred_at,actor_type,actor_id,
        action,object_type,object_id,result,correlation_id,details)
    VALUES (event_ref,scope.organization_id,scope.project_id,clock_timestamp(),'WORKER_RUN',worker_run_ref,
        'WORKER_CHECKPOINT_COMMAND','WORKER_RUN',worker_run_ref,'SUCCEEDED',scope.correlation_id,
        jsonb_build_object('checkpointAction',action_ref,'policyVersion',policy_ref));
    RETURN true;
END
$body$;
REVOKE ALL ON FUNCTION langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION langgraph.audit_worker_checkpoint(uuid,uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text,text,text) TO ai_res_checkpointer_group;
COMMIT;
