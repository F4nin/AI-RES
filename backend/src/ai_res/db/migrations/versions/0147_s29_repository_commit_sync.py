"""S29: durable checkpoints and immutable read-only repository commit metadata."""

from alembic import op

revision = "6a95c7d1304e"
down_revision = "f4829bce5163"
branch_labels = None
depends_on = None

_PROJECT_SCOPE = """
    organization_id = NULLIF(pg_catalog.current_setting('app.organization_id', true), '')::uuid
    AND project_id = NULLIF(pg_catalog.current_setting('app.project_id', true), '')::uuid
"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE sources.repository_sync_checkpoints (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            repository_key bytea NOT NULL,
            checkpoint_key bytea NOT NULL,
            scope_identity jsonb NOT NULL,
            applied_pages bigint NOT NULL DEFAULT 0,
            complete boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_repository_sync_checkpoints PRIMARY KEY (organization_id, project_id, repository_key, checkpoint_key),
            CONSTRAINT fk_repository_sync_checkpoints_project FOREIGN KEY (organization_id, project_id)
                REFERENCES project.projects (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_repository_sync_checkpoints_keys CHECK (
                pg_catalog.octet_length(repository_key) = 32 AND pg_catalog.octet_length(checkpoint_key) = 32
            ),
            CONSTRAINT ck_repository_sync_checkpoints_scope CHECK (pg_catalog.jsonb_typeof(scope_identity) = 'object'),
            CONSTRAINT ck_repository_sync_checkpoints_progress CHECK (applied_pages >= 0 AND (applied_pages > 0 OR NOT complete))
        );

        CREATE TABLE sources.repository_commits (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            repository_key bytea NOT NULL,
            oid text NOT NULL,
            parent_oids text[] NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_repository_commits PRIMARY KEY (organization_id, project_id, repository_key, oid),
            CONSTRAINT fk_repository_commits_project FOREIGN KEY (organization_id, project_id)
                REFERENCES project.projects (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_repository_commits_key CHECK (pg_catalog.octet_length(repository_key) = 32),
            CONSTRAINT ck_repository_commits_oid CHECK (oid ~ '^[0-9a-f]{40}([0-9a-f]{24})?$'),
            CONSTRAINT ck_repository_commits_parents CHECK (array_position(parent_oids, NULL) IS NULL AND NOT (oid = ANY(parent_oids)))
        );

        CREATE TABLE sources.repository_sync_seen_commits (
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            repository_key bytea NOT NULL,
            checkpoint_key bytea NOT NULL,
            oid text NOT NULL,
            page_ordinal bigint NOT NULL,
            CONSTRAINT pk_repository_sync_seen_commits PRIMARY KEY (organization_id, project_id, repository_key, checkpoint_key, oid),
            CONSTRAINT fk_repository_sync_seen_commits_checkpoint FOREIGN KEY (organization_id, project_id, repository_key, checkpoint_key)
                REFERENCES sources.repository_sync_checkpoints (organization_id, project_id, repository_key, checkpoint_key) ON DELETE RESTRICT,
            CONSTRAINT fk_repository_sync_seen_commits_commit FOREIGN KEY (organization_id, project_id, repository_key, oid)
                REFERENCES sources.repository_commits (organization_id, project_id, repository_key, oid) ON DELETE RESTRICT,
            CONSTRAINT ck_repository_sync_seen_commits_ordinal CHECK (page_ordinal > 0)
        );
        CREATE INDEX ix_repository_sync_seen_commits_commit
            ON sources.repository_sync_seen_commits (organization_id, project_id, repository_key, oid);
        CREATE INDEX ix_repository_sync_seen_commits_page
            ON sources.repository_sync_seen_commits (organization_id, project_id, repository_key, checkpoint_key, page_ordinal);

        CREATE FUNCTION sources.guard_repository_sync_progress() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            IF OLD.complete OR NEW.applied_pages <> OLD.applied_pages + 1 THEN
                RAISE EXCEPTION 'invalid repository sync checkpoint transition' USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM sources.repository_sync_seen_commits AS seen
                WHERE (seen.organization_id, seen.project_id, seen.repository_key, seen.checkpoint_key)
                      = (OLD.organization_id, OLD.project_id, OLD.repository_key, OLD.checkpoint_key)
                  AND seen.page_ordinal = 1 AND seen.oid = OLD.scope_identity->>'head'
            ) OR (NOT NEW.complete AND NOT EXISTS (
                SELECT 1 FROM sources.repository_sync_seen_commits AS seen
                WHERE (seen.organization_id, seen.project_id, seen.repository_key, seen.checkpoint_key)
                      = (OLD.organization_id, OLD.project_id, OLD.repository_key, OLD.checkpoint_key)
                  AND seen.page_ordinal = NEW.applied_pages
            )) THEN
                RAISE EXCEPTION 'repository sync checkpoint lacks page evidence' USING ERRCODE = 'check_violation';
            END IF;
            -- A complete snapshot is a closed history: every parent of a seen commit was itself seen. A short or truncated last page
            -- (for example when the provider's pagination link is missing) leaves a parent unseen and cannot be marked complete.
            IF NEW.complete AND EXISTS (
                SELECT 1 FROM sources.repository_sync_seen_commits AS seen
                JOIN sources.repository_commits AS commit
                  ON (commit.organization_id, commit.project_id, commit.repository_key, commit.oid)
                     = (seen.organization_id, seen.project_id, seen.repository_key, seen.oid)
                CROSS JOIN LATERAL pg_catalog.unnest(commit.parent_oids) AS parent(oid)
                WHERE (seen.organization_id, seen.project_id, seen.repository_key, seen.checkpoint_key)
                      = (OLD.organization_id, OLD.project_id, OLD.repository_key, OLD.checkpoint_key)
                  AND NOT EXISTS (
                      SELECT 1 FROM sources.repository_sync_seen_commits AS known
                      WHERE (known.organization_id, known.project_id, known.repository_key, known.checkpoint_key)
                            = (OLD.organization_id, OLD.project_id, OLD.repository_key, OLD.checkpoint_key)
                        AND known.oid = parent.oid
                  )
            ) THEN
                RAISE EXCEPTION 'repository sync history is not closed under parents' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;
        REVOKE ALL ON FUNCTION sources.guard_repository_sync_progress() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION sources.guard_repository_sync_progress() TO ai_res_api_group;
        CREATE TRIGGER trg_repository_sync_checkpoints_progress BEFORE UPDATE ON sources.repository_sync_checkpoints
            FOR EACH ROW EXECUTE FUNCTION sources.guard_repository_sync_progress();
        CREATE TRIGGER trg_repository_sync_checkpoints_identity BEFORE UPDATE ON sources.repository_sync_checkpoints
            FOR EACH ROW EXECUTE FUNCTION platform.keep_columns_immutable(
                'organization_id', 'project_id', 'repository_key', 'checkpoint_key', 'scope_identity', 'created_at'
            );
        CREATE TRIGGER trg_repository_sync_checkpoints_no_delete BEFORE DELETE ON sources.repository_sync_checkpoints
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();

        CREATE FUNCTION sources.guard_repository_sync_membership() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            PERFORM 1 FROM sources.repository_sync_checkpoints AS checkpoint
            WHERE (checkpoint.organization_id, checkpoint.project_id, checkpoint.repository_key, checkpoint.checkpoint_key)
                  = (NEW.organization_id, NEW.project_id, NEW.repository_key, NEW.checkpoint_key)
              AND NOT checkpoint.complete AND NEW.page_ordinal = checkpoint.applied_pages + 1
            FOR SHARE OF checkpoint;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'invalid repository sync membership' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;
        REVOKE ALL ON FUNCTION sources.guard_repository_sync_membership() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION sources.guard_repository_sync_membership() TO ai_res_api_group;
        CREATE TRIGGER trg_repository_sync_seen_commits_page BEFORE INSERT ON sources.repository_sync_seen_commits
            FOR EACH ROW EXECUTE FUNCTION sources.guard_repository_sync_membership();
    """)
    for table in ("repository_sync_checkpoints", "repository_commits", "repository_sync_seen_commits"):
        op.execute(f"""
            ALTER TABLE sources.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE sources.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY p_{table}_owner_migration ON sources.{table} TO ai_res_owner
                USING (coalesce(pg_catalog.current_setting('app.migration_mode', true), '') = 'on')
                WITH CHECK (coalesce(pg_catalog.current_setting('app.migration_mode', true), '') = 'on');
            CREATE POLICY p_{table}_project ON sources.{table} TO ai_res_api_group
                USING ({_PROJECT_SCOPE}) WITH CHECK ({_PROJECT_SCOPE});
            CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON sources.{table}
                FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();
            GRANT SELECT ON sources.{table} TO ai_res_api_group;
        """)
    for table in ("repository_commits", "repository_sync_seen_commits"):
        op.execute(f"""
            CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON sources.{table}
                FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
            GRANT INSERT ON sources.{table} TO ai_res_api_group;
        """)
    op.execute("""
        GRANT INSERT (organization_id, project_id, repository_key, checkpoint_key, scope_identity)
            ON sources.repository_sync_checkpoints TO ai_res_api_group
    """)
    op.execute("GRANT UPDATE (applied_pages, complete) ON sources.repository_sync_checkpoints TO ai_res_api_group")


def downgrade() -> None:
    raise NotImplementedError("Repository checkpoints may hold evidence. Use a forward-fix or the approved recovery procedure.")
