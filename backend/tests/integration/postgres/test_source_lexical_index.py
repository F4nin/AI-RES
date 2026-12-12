"""S27 lexical publication under the deployed API database role."""
import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ai_res.application.lexical_ingestion import LexicalIngestion, LexicalIngestionRequest
from ai_res.db.engine import create_runtime_engine
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.sources.ingestion import (
    MAX_LEXICAL_FRAGMENT_CHARS,
    IngestionLimits,
    MalwareVerdict,
    PreparedSource,
    SourceScanUnavailable,
    VerifiedOriginal,
    prepare_source,
)
from ai_res.modules.sources.lexical_index import LexicalIndexRepository, LexicalIndexWriteError, SourceVersionRef
from ai_res.modules.sources.repository import NewUpload, SourceRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.concurrency import StateConflict
from ai_res.platform.config import load_settings
from ai_res.platform.ports import AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

from .conftest import Pg

pytestmark = pytest.mark.postgres
ORG, PROJECT, OTHER_PROJECT = uuid4(), uuid4(), uuid4()


class CleanScanner:
    async def scan(self, content: bytes) -> MalwareVerdict:
        return MalwareVerdict.CLEAN


@pytest.fixture
async def api(migrated: Pg, tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    with migrated.connect() as conn:
        conn.execute("INSERT INTO organization.organizations (id, name) VALUES (%s, 'test org')", [ORG])
        for project in (PROJECT, OTHER_PROJECT):
            conn.execute(
                "INSERT INTO project.projects (id, organization_id, name, project_type) VALUES (%s, %s, 'test project', 'GREENFIELD')",
                [project, ORG],
            )
    password_file = tmp_path / "api_password"
    password_file.write_text(migrated.passwords["ai_res_api"])
    engine = create_runtime_engine(load_settings({
        "AI_RES_ENVIRONMENT": "test", "AI_RES_DB_HOST": migrated.host, "AI_RES_DB_PORT": str(migrated.port),
        "AI_RES_DB_USER": "ai_res_api", "AI_RES_DB_PASSWORD_FILE": str(password_file), "AI_RES_DB_SSLMODE": "disable",
        "AI_RES_DB_APPLICATION_NAME": "test-s27-lexical",
    }))
    try:
        yield engine
    finally:
        await engine.dispose()


def transaction(api: AsyncEngine) -> UnitOfWork:
    return UnitOfWork(create_session_factory(api))


async def source_version(api: AsyncEngine, content: bytes, source_id: UUID | None = None, *, fragment_chars: int = 8,
                         ) -> tuple[SourceVersionRef, PreparedSource]:
    digest = hashlib.sha256(content).digest()
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        source_repo = SourceRepository(uow.session)
        if source_id is None:
            source_id = await source_repo.create_source(ORG, PROJECT, "FILE", "spec.txt")
        upload = await source_repo.register_upload(NewUpload(
            ORG, PROJECT, source_id, f"{ORG}/{PROJECT}/{uuid4()}", "text/plain", len(content), digest, utc_now() + timedelta(minutes=5),
        ))
        verified = await source_repo.verify_upload(await source_repo.mark_uploaded(upload), len(content), digest)
        version = await source_repo.finalize_version(ORG, PROJECT, verified, received_at=utc_now(), provenance={"via": "test"})
    prepared = await prepare_source(
        VerifiedOriginal("text/plain", len(content), digest), content, CleanScanner(), IngestionLimits(len(content), fragment_chars, 1.0),
    )
    return SourceVersionRef(ORG, PROJECT, source_id, version.id), prepared


async def publish(api: AsyncEngine, ref: SourceVersionRef, prepared: PreparedSource, *, attempt: int = 1) -> UUID:
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        return await LexicalIndexRepository(uow.session).publish(ref, prepared, attempt=attempt, correlation_id=uuid4())


async def test_duplicate_upload_and_concurrent_publication_have_one_generation(api: AsyncEngine, migrated: Pg) -> None:
    content = b"alpha bravo charlie"
    ref, prepared = await source_version(api, content)
    duplicate, _ = await source_version(api, content, ref.source_id)
    assert duplicate == ref

    results = await asyncio.gather(*(publish(api, ref, prepared) for _ in range(3)))
    assert len(set(results)) == 1
    generation = results[0]

    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        repo = LexicalIndexRepository(uow.session)
        original = await repo.resolve_original(ref)
        assert original.metadata.sha256 == hashlib.sha256(content).digest()
        assert await repo.latest_generation(ref.organization_id, ref.project_id, ref.source_id) == generation
        matches = (await uow.session.execute(text(
            "SELECT content FROM sources.source_fragments WHERE extraction_record_id=:id "
            "AND search_vector @@ pg_catalog.plainto_tsquery('pg_catalog.simple', 'bravo')"
        ), {"id": generation})).scalars().all()
        assert matches == ["bravo "]
    with migrated.connect() as conn:
        assert conn.execute("SELECT count(*) FROM knowledge.extraction_records WHERE source_version_id=%s", [ref.version_id]).fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM audit.audit_events WHERE object_id=%s", [generation]).fetchone() == (1,)


async def test_parser_version_change_creates_an_immutable_new_generation(api: AsyncEngine, migrated: Pg) -> None:
    ref, prepared = await source_version(api, b"alpha bravo")
    first = await publish(api, ref, prepared)
    second = await publish(api, ref, replace(prepared, parser_version="utf8-text/2"))
    assert first != second
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        assert await LexicalIndexRepository(uow.session).latest_generation(ORG, PROJECT, ref.source_id) == second
    with migrated.connect() as conn:
        rows = conn.execute(
            "SELECT id, parser_version, status FROM knowledge.extraction_records WHERE source_version_id=%s ORDER BY parser_version",
            [ref.version_id],
        ).fetchall()
        assert rows == [(first, prepared.parser_version, "SUCCEEDED"), (second, "utf8-text/2", "SUCCEEDED")]


async def test_partial_index_failure_keeps_previous_successful_generation(api: AsyncEngine, migrated: Pg) -> None:
    first_ref, first_text = await source_version(api, b"prior generation")
    first = await publish(api, first_ref, first_text)
    newer_ref, newer_text = await source_version(api, b"new generation for search", first_ref.source_id)
    with migrated.connect() as conn:
        conn.execute("""
            CREATE FUNCTION sources.test_lexical_insert_fault() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF current_setting('app.test_lexical_insert_fault', true) = 'on' THEN
                    RAISE EXCEPTION 'test fragment insert failure';
                END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER trg_test_lexical_insert_fault BEFORE INSERT ON sources.source_fragments
                FOR EACH ROW WHEN (NEW.ordinal = 1) EXECUTE FUNCTION sources.test_lexical_insert_fault();
        """)
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        await uow.session.execute(text("SELECT set_config('app.test_lexical_insert_fault','on',true)"))
        with pytest.raises(LexicalIndexWriteError, match="^Lexical fragment write failed\\.$"):
            await LexicalIndexRepository(uow.session).publish(newer_ref, newer_text, attempt=1, correlation_id=uuid4())

    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        assert await LexicalIndexRepository(uow.session).latest_generation(ORG, PROJECT, first_ref.source_id) == first
    with migrated.connect() as conn:
        assert conn.execute("SELECT count(*) FROM sources.source_fragments WHERE source_version_id=%s", [newer_ref.version_id]).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM knowledge.extraction_records WHERE source_version_id=%s", [newer_ref.version_id]).fetchone() == (0,)
    second = await publish(api, newer_ref, newer_text)
    assert second != first


async def test_reference_scoping_and_archive_fence(api: AsyncEngine, migrated: Pg) -> None:
    ref, prepared = await source_version(api, b"private text")
    generation = await publish(api, ref, prepared)
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, OTHER_PROJECT)
        assert (await uow.session.execute(
            text("SELECT count(*) FROM sources.source_fragments WHERE extraction_record_id=:id"), {"id": generation},
        )).scalar_one() == 0
        with pytest.raises(ProblemError) as error:
            await LexicalIndexRepository(uow.session).resolve_original(ref)
        assert error.value.code == ErrorCode.RESOURCE_NOT_FOUND
    async with transaction(api) as uow:
        assert (await uow.session.execute(text("SELECT count(*) FROM sources.source_fragments"))).scalar_one() == 0
    with migrated.connect() as conn:
        conn.execute("UPDATE sources.sources SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s", [ref.source_id])
    with pytest.raises(ProblemError) as error:
        await publish(api, ref, prepared, attempt=2)
    assert error.value.code == ErrorCode.RESOURCE_NOT_FOUND
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        assert await LexicalIndexRepository(uow.session).latest_generation(ORG, PROJECT, ref.source_id) is None


async def test_failure_to_audit_rolls_back_the_generation(api: AsyncEngine, migrated: Pg, monkeypatch: pytest.MonkeyPatch) -> None:
    async def unavailable(_self: object, _record: AuditRecord) -> None:
        raise RuntimeError("test audit failure")

    ref, prepared = await source_version(api, b"audit boundary")
    with monkeypatch.context() as context:
        context.setattr("ai_res.modules.sources.lexical_index.SqlAuditWriter.write", unavailable)
        with pytest.raises(RuntimeError, match="^test audit failure$"):
            await publish(api, ref, prepared)
    with migrated.connect() as conn:
        assert conn.execute("SELECT count(*) FROM knowledge.extraction_records WHERE source_version_id=%s", [ref.version_id]).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM sources.source_fragments WHERE source_version_id=%s", [ref.version_id]).fetchone() == (0,)
    assert await publish(api, ref, prepared)


async def test_finished_generation_rejects_late_fragment_insertion(api: AsyncEngine) -> None:
    ref, prepared = await source_version(api, b"immutable index")
    generation = await publish(api, ref, prepared)
    with pytest.raises(IntegrityError, match="extend the open lexical extraction chain"):
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            await uow.session.execute(text("""
                INSERT INTO sources.source_fragments
                    (id, organization_id, project_id, source_version_id, extraction_record_id, ordinal,
                     start_offset, end_offset, checksum_sha256, content)
                SELECT :id, organization_id, project_id, source_version_id, extraction_record_id, ordinal + 50,
                       start_offset, end_offset, checksum_sha256, content
                FROM sources.source_fragments WHERE extraction_record_id=:generation AND ordinal=0
            """), {"id": uuid4(), "generation": generation})


async def test_invalid_fragment_error_omits_raw_text(api: AsyncEngine) -> None:
    sentinel = "PRIVATE_FRAGMENT_SENTINEL"
    ref, _ = await source_version(api, b"known original")
    generation = uuid4()
    with pytest.raises(IntegrityError, match="invalid lexical fragment") as error:
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            await uow.session.execute(text("""
                INSERT INTO knowledge.extraction_records
                    (id, organization_id, project_id, source_version_id, pipeline_name, pipeline_version, parser_version)
                VALUES (:generation, :org, :project, :version, 'source-lexical', 'test', 'test')
            """), {"generation": generation, **ref.params()})
            await uow.session.execute(text("""
                INSERT INTO sources.source_fragments
                    (id, organization_id, project_id, source_version_id, extraction_record_id, ordinal,
                     start_offset, end_offset, checksum_sha256, content)
                VALUES (:id, :org, :project, :version, :generation, 0, 0, 1, :checksum, :content)
            """), {"id": uuid4(), "generation": generation, "checksum": bytes(32), "content": sentinel, **ref.params()})
    assert sentinel not in str(error.value)
    assert "Failing row contains" not in str(error.value)


async def test_fragments_must_reconstruct_the_exact_original(api: AsyncEngine, migrated: Pg) -> None:
    ref, prepared = await source_version(api, b"original content")
    original_fragment = prepared.fragments[0]
    changed = "x" * len(original_fragment.content)
    fragment = replace(original_fragment, content=changed, sha256=hashlib.sha256(changed.encode()).digest())
    altered = replace(prepared, fragments=(fragment, *prepared.fragments[1:]))
    for rejected in (altered, replace(prepared, fragments=prepared.fragments[:-1])):
        with pytest.raises(StateConflict):
            await publish(api, ref, rejected)
    with migrated.connect() as conn:
        assert conn.execute("SELECT count(*) FROM knowledge.extraction_records WHERE source_version_id=%s", [ref.version_id]).fetchone() == (0,)
    assert await publish(api, ref, prepared)


async def test_empty_success_cannot_replace_the_latest_index_or_be_replayed(api: AsyncEngine) -> None:
    ref, prepared = await source_version(api, b"valid source")
    previous = await publish(api, ref, prepared)
    with pytest.raises(DBAPIError, match="complete fragment chain"):
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            profile = f"1:{prepared.chunker_version}:{prepared.fragment_char_limit}"
            params = {"id": uuid4(), **ref.params(), "profile": profile, "parser": prepared.parser_version}
            await uow.session.execute(text("""
                INSERT INTO knowledge.extraction_records
                    (id, organization_id, project_id, source_version_id, pipeline_name, pipeline_version, parser_version, attempt)
                VALUES (:id, :org, :project, :version, 'source-lexical', :profile, :parser, 2)
            """), params)
            await uow.session.execute(text(
                "UPDATE knowledge.extraction_records SET status='SUCCEEDED', completed_at=clock_timestamp() WHERE id=:id",
            ), params)
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        assert await LexicalIndexRepository(uow.session).latest_generation(ORG, PROJECT, ref.source_id) == previous
    assert await publish(api, ref, prepared, attempt=2) == previous  # a retry with a new attempt reuses the exact generation


async def test_progress_cannot_be_preset_at_insert_or_advanced_by_update(api: AsyncEngine) -> None:
    ref, prepared = await source_version(api, b"valid source")
    base = {**ref.params(), "parser": prepared.parser_version}
    insert = """
        INSERT INTO knowledge.extraction_records (id, organization_id, project_id, source_version_id, pipeline_name, pipeline_version,
            parser_version, attempt, lexical_fragment_count, lexical_end_offset)
        VALUES (:id, :org, :project, :version, 'source-lexical', :profile, :parser, 1, :count, :end)
    """
    with pytest.raises(DBAPIError, match="progress starts at zero"):  # a record cannot be created already "complete"
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            await uow.session.execute(text(insert), {"id": uuid4(), **base, "profile": "preset", "count": 1, "end": 999})
    candidate = uuid4()
    with pytest.raises(DBAPIError, match="advanced only by fragment inserts"):  # nor can the counters be written directly
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            await uow.session.execute(text(insert), {"id": candidate, **base, "profile": "direct", "count": 0, "end": 0})
            await uow.session.execute(text("UPDATE knowledge.extraction_records SET lexical_fragment_count=1, lexical_end_offset=5 WHERE id=:id"),
                                      {"id": candidate})


async def test_generation_with_a_gap_in_its_fragment_chain_cannot_succeed(api: AsyncEngine) -> None:
    ref, prepared = await source_version(api, b"valid source")
    candidate = uuid4()
    with pytest.raises(DBAPIError, match="extend the open lexical extraction chain"):
        async with transaction(api) as uow:
            await uow.with_tenant(ORG, PROJECT)
            await uow.session.execute(text("""
                INSERT INTO knowledge.extraction_records
                    (id, organization_id, project_id, source_version_id, pipeline_name, pipeline_version, parser_version, attempt)
                VALUES (:id, :org, :project, :version, 'source-lexical', 'gap', :parser, 1)
            """), {"id": candidate, **ref.params(), "parser": prepared.parser_version})
            for ordinal, (start, end, content) in enumerate(((0, 3, "val"), (4, 7, "d s"))):  # offset 3 is skipped: the second insert is refused
                await uow.session.execute(text("""
                    INSERT INTO sources.source_fragments (id, organization_id, project_id, source_version_id, extraction_record_id,
                        ordinal, start_offset, end_offset, checksum_sha256, content)
                    VALUES (:id, :org, :project, :version, :extraction, :ordinal, :start, :end, sha256(convert_to(:content, 'UTF8')), :content)
                """), {"id": uuid4(), **ref.params(), "extraction": candidate, "ordinal": ordinal, "start": start, "end": end, "content": content})
            await uow.session.execute(text("UPDATE knowledge.extraction_records SET status='SUCCEEDED', completed_at=clock_timestamp() WHERE id=:id"),
                                      {"id": candidate})


async def test_maximum_fragment_can_be_indexed_with_an_unbroken_lexeme(api: AsyncEngine) -> None:
    word = "a" * MAX_LEXICAL_FRAGMENT_CHARS
    content = (word + "\r\n" + "🧪" * MAX_LEXICAL_FRAGMENT_CHARS).encode()
    ref, prepared = await source_version(api, content, fragment_chars=MAX_LEXICAL_FRAGMENT_CHARS)
    generation = await publish(api, ref, prepared)
    async with transaction(api) as uow:
        await uow.with_tenant(ORG, PROJECT)
        assert (await uow.session.execute(text("""
            SELECT content FROM sources.source_fragments WHERE extraction_record_id=:generation
            AND search_vector @@ pg_catalog.plainto_tsquery('pg_catalog.simple', :word)
        """), {"generation": generation, "word": word})).scalar_one() == word
def test_upgrade_previous_head_preserves_existing_source(empty_db: Pg, upgrade: Callable[..., None]) -> None:
    upgrade("95ce548ce5b0")
    source_id = uuid4()
    with empty_db.connect() as conn:
        conn.execute("INSERT INTO organization.organizations (id, name) VALUES (%s, 'test org')", [ORG])
        conn.execute(
            "INSERT INTO project.projects (id, organization_id, name, project_type) VALUES (%s, %s, 'test project', 'GREENFIELD')",
            [PROJECT, ORG],
        )
        conn.execute(
            "INSERT INTO sources.sources (id, organization_id, project_id, source_kind, title) VALUES (%s,%s,%s,'FILE','before')",
            [source_id, ORG, PROJECT],
        )
    upgrade()
    with empty_db.connect() as conn:
        assert conn.execute("SELECT title FROM sources.sources WHERE id=%s", [source_id]).fetchone() == ("before",)
        assert conn.execute("SELECT count(*) FROM sources.source_fragments").fetchone() == (0,)


class IngestionDependencies:
    """Test ports backed by exact references and the observed PostgreSQL transaction state."""

    def __init__(self, migrated: Pg, request: LexicalIngestionRequest, key: str, content: bytes) -> None:
        self.migrated, self.request, self.key, self.content = migrated, request, key, content
        self.authorized = True
        self.revoke_on_scan = False
        self.verdict = MalwareVerdict.CLEAN
        self.calls: list[str] = []

    async def authorize(self, request: LexicalIngestionRequest) -> bool:
        self.calls.append("authorize")
        return self.authorized and request == self.request

    async def revalidate(self, session: AsyncSession, request: LexicalIngestionRequest) -> bool:
        self.calls.append("revalidate")
        assert session.in_transaction()
        assert (await session.execute(text("SELECT current_setting('app.project_id')"))).scalar_one() == str(request.ref.project_id)
        return self.authorized and request == self.request

    def _assert_outside_transaction(self) -> None:
        with self.migrated.connect() as conn:
            assert conn.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND application_name='test-s27-lexical' AND xact_start IS NOT NULL",
            ).fetchone() == (0,)

    async def read(self, object_key: str, *, size_bytes: int) -> bytes:
        self.calls.append("read")
        self._assert_outside_transaction()
        assert object_key == self.key and size_bytes == len(self.content)
        return self.content

    async def scan(self, content: bytes) -> MalwareVerdict:
        self.calls.append("scan")
        self._assert_outside_transaction()
        if self.revoke_on_scan:
            self.authorized = False
        assert content == self.content
        return self.verdict


async def setup_ingestion(api: AsyncEngine, migrated: Pg, ref: SourceVersionRef, content: bytes, *,
                          attempt: int = 1) -> tuple[LexicalIngestion, IngestionDependencies]:
    async with transaction(api) as uow:
        await uow.with_tenant(ref.organization_id, ref.project_id)
        original = await LexicalIndexRepository(uow.session).resolve_original(ref)
    request = LexicalIngestionRequest(ref=ref, operation_id=uuid4(), attempt=attempt, correlation_id=uuid4())
    ports = IngestionDependencies(migrated, request, original.object_key, content)
    service = LexicalIngestion(create_session_factory(api), authority=ports, reader=ports, scanner=ports,
                               limits=IngestionLimits(len(content), 8, 1.0))
    return service, ports


async def test_ingestion_uses_exact_older_version_and_retries_without_duplicate_publication(api: AsyncEngine, migrated: Pg) -> None:
    content = b"first version"
    ref, _ = await source_version(api, content)
    newest, _ = await source_version(api, b"new current version", ref.source_id)
    service, ports = await setup_ingestion(api, migrated, ref, content)

    generation = await service.ingest(ports.request)
    ports.verdict = MalwareVerdict.UNAVAILABLE
    assert await service.ingest(ports.request) == generation
    ports.authorized = False
    with pytest.raises(ProblemError) as error:
        await service.ingest(ports.request)
    assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    ports.authorized = True
    with migrated.connect() as conn:
        assert conn.execute("SELECT current_version_id FROM sources.sources WHERE id=%s", [ref.source_id]).fetchone() == (newest.version_id,)
        assert conn.execute("SELECT id, source_version_id FROM knowledge.extraction_records").fetchall() == [(generation, ref.version_id)]
        assert conn.execute("SELECT count(*) FROM audit.audit_events WHERE object_id=%s", [generation]).fetchone() == (1,)
        conn.execute("UPDATE sources.sources SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s", [ref.source_id])
    with pytest.raises(ProblemError) as error:
        await service.ingest(ports.request)
    assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert ports.calls == [
        "authorize", "revalidate", "read", "scan", "revalidate", "authorize", "revalidate", "authorize", "authorize", "revalidate",
    ]


async def test_ingestion_denies_foreign_version_and_attempt_before_io(api: AsyncEngine, migrated: Pg) -> None:
    content = b"private version"
    ref, _ = await source_version(api, content)
    service, ports = await setup_ingestion(api, migrated, ref, content)
    request = ports.request
    for candidate in (replace(request, ref=replace(ref, version_id=uuid4())), replace(request, ref=replace(ref, project_id=OTHER_PROJECT)),
                      replace(request, attempt=2), replace(request, operation_id=uuid4())):
        with pytest.raises(ProblemError) as error:
            await service.ingest(candidate)
        assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert ports.calls == ["authorize"] * 4
    with migrated.connect() as conn:
        assert conn.execute("SELECT count(*) FROM knowledge.extraction_records").fetchone() == (0,)


async def test_ingestion_does_not_replay_a_previous_index_profile(api: AsyncEngine, migrated: Pg) -> None:
    content = b"original text"
    ref, prepared = await source_version(api, content, fragment_chars=6)
    previous = await publish(api, ref, prepared)
    service, ports = await setup_ingestion(api, migrated, ref, content)

    ports.verdict = MalwareVerdict.UNAVAILABLE
    with pytest.raises(SourceScanUnavailable):
        await service.ingest(ports.request)
    ports.verdict = MalwareVerdict.CLEAN
    assert await service.ingest(ports.request) != previous


@pytest.mark.parametrize("fail_scan", [False, True])
async def test_ingestion_preserves_index_after_scan_outage_or_revocation(api: AsyncEngine, migrated: Pg, fail_scan: bool) -> None:
    content = b"prior generation"
    ref, prepared = await source_version(api, content, fragment_chars=6)  # the new ingestion uses another profile, so it does not reuse this index
    existing = await publish(api, ref, prepared)
    service, ports = await setup_ingestion(api, migrated, ref, content)
    if fail_scan:
        ports.verdict = MalwareVerdict.UNAVAILABLE
        with pytest.raises(SourceScanUnavailable):
            await service.ingest(ports.request)
        assert ports.calls[-1] == "revalidate"  # the rejection is audited after a fresh authority check
        with migrated.connect() as conn:
            rows = conn.execute("SELECT details->>'reason' FROM audit.audit_events WHERE action='SOURCE_INGESTION_REJECTED'").fetchall()
            assert rows == [("SCAN_UNAVAILABLE",)]
    else:
        ports.revoke_on_scan = True
        with pytest.raises(ProblemError) as error:
            await service.ingest(ports.request)
        assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
        assert ports.calls[-2:] == ["scan", "revalidate"]
    with migrated.connect() as conn:
        assert conn.execute("SELECT id FROM knowledge.extraction_records").fetchall() == [(existing,)]
        assert conn.execute("SELECT count(*) FROM audit.audit_events WHERE action='SOURCE_LEXICAL_GENERATION_PUBLISHED'").fetchone() == (1,)
