"""S29: private immutable results for exact OpenAPI extraction attempts."""

from alembic import op

revision = "f4829bce5163"
down_revision = "e4aa59c2b9f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE knowledge.openapi_inspection_results (
            extraction_record_id uuid CONSTRAINT pk_openapi_inspection_results PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            source_version_id uuid NOT NULL,
            document jsonb NOT NULL,
            content_sha256 bytea NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_openapi_inspection_results_document CHECK (pg_catalog.jsonb_typeof(document) = 'object'),
            CONSTRAINT ck_openapi_inspection_results_hash CHECK (pg_catalog.octet_length(content_sha256) = 32),
            CONSTRAINT fk_openapi_inspection_results_exact_extraction
                FOREIGN KEY (organization_id, project_id, source_version_id, extraction_record_id)
                REFERENCES knowledge.extraction_records (organization_id, project_id, source_version_id, id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_openapi_inspection_results_exact_extraction
            ON knowledge.openapi_inspection_results (organization_id, project_id, source_version_id);

        CREATE FUNCTION knowledge.check_openapi_inspection_result() RETURNS trigger
          LANGUAGE plpgsql SET search_path = pg_catalog
        AS $body$
        BEGIN
            -- Reject invalid records before constraint diagnostics can include the document.
            IF pg_catalog.num_nulls(NEW.extraction_record_id, NEW.organization_id, NEW.project_id, NEW.source_version_id,
                                    NEW.document, NEW.content_sha256, NEW.created_at) > 0
                OR pg_catalog.jsonb_typeof(NEW.document) <> 'object'
                OR pg_catalog.octet_length(NEW.content_sha256) <> 32
            THEN
                RAISE EXCEPTION 'invalid OpenAPI inspection result' USING ERRCODE = 'check_violation';
            END IF;

            PERFORM 1 FROM knowledge.extraction_records AS e
            JOIN operations.operations AS o
              ON (o.organization_id, o.project_id, o.id) = (e.organization_id, e.project_id, e.operation_id)
            JOIN operations.operation_events AS accepted
              ON accepted.operation_id = o.id AND accepted.aggregate_sequence = 1
              AND accepted.event_type = 'operation.accepted' AND accepted.schema_version = 1
              AND accepted.data->>'sourceVersionId' = CAST(e.source_version_id AS text)
            JOIN sources.source_versions AS v
              ON (v.organization_id, v.project_id, v.id) = (e.organization_id, e.project_id, e.source_version_id)
            JOIN sources.sources AS s
              ON (s.organization_id, s.project_id, s.id) = (v.organization_id, v.project_id, v.source_id)
            WHERE (e.organization_id, e.project_id, e.source_version_id, e.id)
                = (NEW.organization_id, NEW.project_id, NEW.source_version_id, NEW.extraction_record_id)
              AND e.pipeline_name = 'source-openapi' AND e.status = 'STARTED'
              AND o.operation_type = 'SOURCE_INGESTION' AND o.status IN ('ACCEPTED', 'QUEUED', 'RUNNING')
              AND s.source_kind = 'OPENAPI_IMPORT' AND s.status = 'ACTIVE'
              AND v.upload_id IS NOT NULL AND v.media_type = 'application/json'
            FOR SHARE OF e, o, s;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'OpenAPI inspection requires a matching open extraction'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $body$;

        REVOKE ALL ON FUNCTION knowledge.check_openapi_inspection_result() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION knowledge.check_openapi_inspection_result() TO ai_res_api_group;
        CREATE TRIGGER trg_openapi_inspection_results_check BEFORE INSERT ON knowledge.openapi_inspection_results
            FOR EACH ROW EXECUTE FUNCTION knowledge.check_openapi_inspection_result();
        CREATE TRIGGER trg_openapi_inspection_results_append_only BEFORE UPDATE OR DELETE ON knowledge.openapi_inspection_results
            FOR EACH ROW EXECUTE FUNCTION platform.reject_modification();
        CREATE TRIGGER trg_openapi_inspection_results_no_truncate BEFORE TRUNCATE ON knowledge.openapi_inspection_results
            FOR EACH STATEMENT EXECUTE FUNCTION platform.reject_modification();

        ALTER TABLE knowledge.openapi_inspection_results ENABLE ROW LEVEL SECURITY;
        ALTER TABLE knowledge.openapi_inspection_results FORCE ROW LEVEL SECURITY;
        CREATE POLICY p_openapi_inspection_results_owner_migration ON knowledge.openapi_inspection_results
            TO ai_res_owner
            USING (coalesce(pg_catalog.current_setting('app.migration_mode', true), '') = 'on')
            WITH CHECK (coalesce(pg_catalog.current_setting('app.migration_mode', true), '') = 'on');
        CREATE POLICY p_openapi_inspection_results_write ON knowledge.openapi_inspection_results
            FOR INSERT TO ai_res_api_group
            WITH CHECK (
                organization_id = NULLIF(pg_catalog.current_setting('app.organization_id', true), '')::uuid
                AND project_id = NULLIF(pg_catalog.current_setting('app.project_id', true), '')::uuid
            );
        CREATE POLICY p_openapi_inspection_results_published_read ON knowledge.openapi_inspection_results
            FOR SELECT TO ai_res_api_group
            USING (
                organization_id = NULLIF(pg_catalog.current_setting('app.organization_id', true), '')::uuid
                AND project_id = NULLIF(pg_catalog.current_setting('app.project_id', true), '')::uuid
                AND EXISTS (
                    SELECT 1 FROM knowledge.extraction_records AS e
                    WHERE e.id = openapi_inspection_results.extraction_record_id
                      AND e.status = 'SUCCEEDED' AND e.pipeline_name = 'source-openapi'
                )
            );
        GRANT SELECT, INSERT ON knowledge.openapi_inspection_results TO ai_res_api_group;
    """)


def downgrade() -> None:
    raise NotImplementedError("OpenAPI extraction results may hold evidence. Use a forward-fix or the approved recovery procedure.")
