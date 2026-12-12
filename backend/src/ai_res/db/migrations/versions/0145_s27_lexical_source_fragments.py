"""S27: immutable source fragments tied to an exact lexical extraction attempt."""

from alembic import op

revision = "e4aa59c2b9f1"
down_revision = "ac312dc00144"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("""
        ALTER TABLE knowledge.extraction_records
        ADD CONSTRAINT uq_extraction_records_exact_version
        UNIQUE (organization_id, project_id, source_version_id, id);
        ALTER TABLE knowledge.extraction_records
        ADD COLUMN lexical_fragment_count integer NOT NULL DEFAULT 0
            CONSTRAINT ck_extraction_records_lexical_fragment_count CHECK (lexical_fragment_count >= 0),
        ADD COLUMN lexical_end_offset integer NOT NULL DEFAULT 0 CONSTRAINT ck_extraction_records_lexical_end_offset CHECK (lexical_end_offset >= 0);

        CREATE TABLE sources.source_fragments (
            id uuid CONSTRAINT pk_source_fragments PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_version_id uuid NOT NULL,
            extraction_record_id uuid NOT NULL,
            ordinal integer NOT NULL CHECK (ordinal >= 0),
            start_offset integer NOT NULL CHECK (start_offset >= 0),
            end_offset integer NOT NULL CHECK (end_offset > start_offset),
            checksum_sha256 bytea NOT NULL,
            content text NOT NULL,
            search_vector tsvector GENERATED ALWAYS AS (pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, content)) STORED,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_source_fragments_offsets CHECK (
                pg_catalog.char_length(content) BETWEEN 1 AND 511 AND pg_catalog.char_length(content) = end_offset - start_offset
            ),
            CONSTRAINT ck_source_fragments_checksum CHECK (checksum_sha256 = pg_catalog.sha256(pg_catalog.convert_to(content, 'UTF8'))),
            CONSTRAINT uq_source_fragments_extraction_ordinal UNIQUE (extraction_record_id, ordinal),
            CONSTRAINT fk_source_fragments_extraction FOREIGN KEY (organization_id, project_id, source_version_id, extraction_record_id)
                REFERENCES knowledge.extraction_records (organization_id, project_id, source_version_id, id) ON DELETE RESTRICT
        );

        CREATE INDEX ix_source_fragments_exact_extraction
            ON sources.source_fragments (organization_id, project_id, source_version_id, extraction_record_id);
        CREATE INDEX ix_source_fragments_search_vector ON sources.source_fragments USING gin (search_vector);

        CREATE FUNCTION sources.check_lexical_fragment_attempt() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            -- Reject invalid records before PostgreSQL can include the fragment
            -- content in a table-constraint error's failing-row diagnostics.
            IF pg_catalog.num_nulls(
                NEW.id, NEW.organization_id, NEW.project_id, NEW.source_version_id, NEW.extraction_record_id,
                NEW.ordinal, NEW.start_offset, NEW.end_offset, NEW.checksum_sha256, NEW.content, NEW.created_at
            ) > 0 OR NEW.ordinal < 0 OR NEW.start_offset < 0
                OR NEW.end_offset <= NEW.start_offset
                OR pg_catalog.char_length(NEW.content) NOT BETWEEN 1 AND 511
                OR pg_catalog.char_length(NEW.content) <> (NEW.end_offset::bigint - NEW.start_offset::bigint)
                OR NEW.checksum_sha256 <> pg_catalog.sha256(pg_catalog.convert_to(NEW.content, 'UTF8'))
            THEN
                RAISE EXCEPTION 'invalid lexical fragment' USING ERRCODE = 'check_violation';
            END IF;
            UPDATE knowledge.extraction_records AS e
            SET lexical_fragment_count = e.lexical_fragment_count + 1, lexical_end_offset = NEW.end_offset
            WHERE e.id = NEW.extraction_record_id
              AND e.organization_id = NEW.organization_id AND e.project_id = NEW.project_id
              AND e.source_version_id = NEW.source_version_id
              AND e.pipeline_name = 'source-lexical' AND e.status = 'STARTED'
              AND e.lexical_fragment_count = NEW.ordinal AND e.lexical_end_offset = NEW.start_offset;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'fragment must extend the open lexical extraction chain'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;

        REVOKE ALL ON FUNCTION sources.check_lexical_fragment_attempt() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION sources.check_lexical_fragment_attempt() TO ai_res_api_group;

        -- A generation becomes SUCCEEDED only with a gapless fragment chain. The chain is tracked on the record itself: every fragment
        -- insert advances (count, end offset) from exactly where the previous one stopped, so no read of unpublished fragments is needed.
        CREATE FUNCTION knowledge.guard_lexical_generation_progress() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            IF (NEW.lexical_fragment_count, NEW.lexical_end_offset) IS DISTINCT FROM (OLD.lexical_fragment_count, OLD.lexical_end_offset)
               AND pg_catalog.pg_trigger_depth() < 2 THEN
                RAISE EXCEPTION 'lexical progress is advanced only by fragment inserts' USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.pipeline_name = 'source-lexical' AND NEW.status = 'SUCCEEDED' AND OLD.status <> 'SUCCEEDED' AND NEW.lexical_fragment_count < 1 THEN
                RAISE EXCEPTION 'lexical generation is not a complete fragment chain' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;
        REVOKE ALL ON FUNCTION knowledge.guard_lexical_generation_progress() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION knowledge.guard_lexical_generation_progress() TO ai_res_api_group;
        CREATE TRIGGER trg_extraction_records_lexical_progress BEFORE UPDATE ON knowledge.extraction_records
            FOR EACH ROW EXECUTE FUNCTION knowledge.guard_lexical_generation_progress();
        -- Progress cannot be pre-set at INSERT either: a record starts at (0, 0) and only fragment inserts advance it.
        -- pg_trigger_depth() >= 2 identifies the fragment trigger today; a future trigger that updates this table would also pass it.
        CREATE FUNCTION knowledge.reject_preset_lexical_progress() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            IF NEW.lexical_fragment_count <> 0 OR NEW.lexical_end_offset <> 0 THEN
                RAISE EXCEPTION 'lexical progress starts at zero' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;
        REVOKE ALL ON FUNCTION knowledge.reject_preset_lexical_progress() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION knowledge.reject_preset_lexical_progress() TO ai_res_api_group;
        CREATE TRIGGER trg_extraction_records_lexical_progress_insert BEFORE INSERT ON knowledge.extraction_records
            FOR EACH ROW EXECUTE FUNCTION knowledge.reject_preset_lexical_progress();

        CREATE TRIGGER trg_source_fragments_check_attempt BEFORE INSERT ON sources.source_fragments
            FOR EACH ROW EXECUTE FUNCTION sources.check_lexical_fragment_attempt();
        CREATE TRIGGER trg_source_fragments_append_only BEFORE UPDATE OR DELETE ON sources.source_fragments
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_source_fragments_no_truncate BEFORE TRUNCATE ON sources.source_fragments
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        ALTER TABLE sources.source_fragments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sources.source_fragments FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_source_fragments_owner_migration ON sources.source_fragments FOR ALL TO ai_res_owner
            USING (coalesce(current_setting('app.migration_mode', true), '') = 'on')
            WITH CHECK (coalesce(current_setting('app.migration_mode', true), '') = 'on');
        GRANT SELECT, INSERT ON sources.source_fragments TO ai_res_api_group;
    """)
    op.execute("""
        CREATE POLICY p_source_fragments_published_read ON sources.source_fragments FOR SELECT TO ai_res_api_group
        USING (
            organization_id = NULLIF(pg_catalog.current_setting('app.organization_id', true), '')::uuid
            AND project_id = NULLIF(pg_catalog.current_setting('app.project_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM knowledge.extraction_records AS e
                WHERE e.id = source_fragments.extraction_record_id AND e.status = 'SUCCEEDED' AND e.pipeline_name = 'source-lexical'
            )
        );
        CREATE POLICY p_source_fragments_tenant_insert ON sources.source_fragments FOR INSERT TO ai_res_api_group
        WITH CHECK (
            organization_id = NULLIF(pg_catalog.current_setting('app.organization_id', true), '')::uuid
            AND project_id = NULLIF(pg_catalog.current_setting('app.project_id', true), '')::uuid
        );
    """)


def downgrade() -> None:
    raise NotImplementedError("Source fragments may hold evidence. Use a forward-fix or the approved recovery procedure.")
