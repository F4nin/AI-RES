"""Bind authorized Worker input to still-active exact context resources.

Revision ID: 8e134a0dc95f
Revises: 02c842bcbb41
"""
from alembic import op

revision = "8e134a0dc95f"
down_revision = "02c842bcbb41"
branch_labels = None
depends_on = None

_LOCK = "platform.lock_worker_input_resources(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,boolean)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION platform.lock_worker_input_resources(
            assignment_ref uuid, operation_ref uuid, worker_run_ref uuid, evaluation_ref uuid,
            grant_ref uuid, digest bytea, credential_expires timestamptz, first_input boolean
        ) RETURNS TABLE (task_id uuid, definition_version_id uuid, context_version_id uuid, grant_scope_hash text, policy_version text)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET app.migration_mode='on' AS $body$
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
        $body$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_LOCK} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_LOCK} TO ai_res_worker_platform_api_group")


def downgrade() -> None:
    raise NotImplementedError("Use a forward-fix to retain exact Worker resource authorization.")
