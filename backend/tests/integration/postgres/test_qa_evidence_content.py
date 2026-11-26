"""Requirement content is exported only from exact authorized immutable QA inputs."""

import asyncio
import json
from dataclasses import replace
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

from ai_res.application.context import context_evidence_refs, worker_context_resources
from ai_res.application.qa_evidence_content import load_qa_requirement_content
from ai_res.db.cas import canonical_json
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.requirements.repository import NewRequirementVersion, RequirementRepository
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.platform.problems import ErrorCode, ProblemError

from .test_model_admission_lifecycle import wait_blocked
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres


async def _context(
    pg, make_engine, *, statement="The system shall preserve evidence.", rationale="Support independent review.", criteria=("Cite the source.",),
):
    engine = make_engine("ai_res_api")
    actor = uuid4()
    with pg.connect() as connection:
        connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES (%s,%s,'qa-content@example.test','qa-content@example.test','Context owner')
        """, (actor, ORG_A))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        requirement = await RequirementRepository(uow.session).create(
            ORG_A, PRJ_A, NewRequirementVersion(statement=statement, author_type="USER", declared_type="FR", rationale=rationale,
                                                acceptance_criteria=criteria), actor,
        )
        assert requirement.current_version_id is not None
        metadata = await RequirementVersionMetadataReader(uow.session).resolve(requirement.current_version_id, ORG_A, PRJ_A)
        resolved = ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, requirement.current_version_id),
                               metadata.object_id, metadata.version_number, metadata.content_digest)
        context = await ContextRepository(uow.session).save(ContextManifest(ORG_A, PRJ_A, (resolved,)), actor,
                                                          package_id=None, expected_version=None)
    return engine, context, actor


async def _load(engine, context, **overrides):
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        return await load_qa_requirement_content(uow.session, **({
            "organization_id": ORG_A, "project_id": PRJ_A, "context_version_id": context.version_id,
            "context_manifest_hash": context.content_hash, "expected_evidence_refs": tuple(context_evidence_refs(context)),
            "allowed_resources": frozenset(worker_context_resources(context)), "byte_limit": 10_000,
        } | overrides))


async def test_requirement_content_is_bound_to_whole_refs_and_has_no_author_result_or_hidden_fields(world, engine_for):  # noqa: F811
    engine, context, _ = await _context(world, engine_for)
    snapshot = await _load(engine, context)
    assert snapshot.context_version_id == context.version_id and snapshot.context_manifest_hash == context.content_hash
    assert snapshot.byte_count == len(canonical_json(snapshot.source_excerpts).encode("utf-8"))
    assert len(snapshot.snapshot_hash) == 64 and len(snapshot.source_excerpts) == 1
    exported = json.loads(snapshot.source_excerpts[0])
    assert exported == {
        "evidenceRef": context_evidence_refs(context)[0],
        "content": {"statement": "The system shall preserve evidence.", "rationale": "Support independent review.",
                    "acceptanceCriteria": ["Cite the source."]},
    }
    assert "The system" not in repr(snapshot)
    assert await _load(engine, context) == snapshot


@pytest.mark.parametrize("case", ["wrong_context", "wrong_manifest", "wrong_object", "wrong_version", "wrong_checksum", "extra_ref", "missing_ref"])
async def test_content_refuses_substitution_or_partial_reference_scope(world, engine_for, case):  # noqa: F811
    engine, context, _ = await _context(world, engine_for)
    refs = context_evidence_refs(context)
    overrides = {}
    if case == "wrong_context":
        overrides["context_version_id"] = uuid4()
    elif case == "wrong_manifest":
        overrides["context_manifest_hash"] = "f" * 64
    elif case in {"wrong_object", "wrong_version", "wrong_checksum"}:
        key = {"wrong_object": "objectId", "wrong_version": "versionId", "wrong_checksum": "checksum"}[case]
        refs[0][key] = "f" * 64 if key == "checksum" else str(uuid4())
        overrides["expected_evidence_refs"] = tuple(refs)
    elif case == "extra_ref":
        overrides["expected_evidence_refs"] = tuple(refs + refs)
    else:
        overrides["expected_evidence_refs"] = ()
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context, **overrides)
    assert refused.value.code in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND}
    assert "The system" not in str(refused.value)


@pytest.mark.parametrize("resources", [None, frozenset()])
async def test_content_has_no_default_allow_without_current_policy_resources(world, engine_for, resources):  # noqa: F811
    engine, context, _ = await _context(world, engine_for)
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context, allowed_resources=resources)
    assert refused.value.code is ErrorCode.ACCESS_DENIED


async def test_content_requires_every_exact_resource_and_current_tenant(world, engine_for):  # noqa: F811
    engine, context, _ = await _context(world, engine_for)
    resources = frozenset(worker_context_resources(context))
    with pytest.raises(ProblemError):
        await _load(engine, context, allowed_resources=frozenset({next(iter(resources))}))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        with pytest.raises(ProblemError) as refused:
            await load_qa_requirement_content(
                uow.session, organization_id=ORG_A, project_id=PRJ_A, context_version_id=context.version_id,
                context_manifest_hash=context.content_hash, expected_evidence_refs=tuple(context_evidence_refs(context)),
                allowed_resources=resources, byte_limit=10_000,
            )
    assert refused.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_archived_requirement_and_wrong_sealed_semantic_digest_are_rejected(world, engine_for):  # noqa: F811
    engine, context, actor = await _context(world, engine_for)
    wrong = replace(context.manifest.items[0], content_digest="f" * 64)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        wrong_context = await ContextRepository(uow.session).save(ContextManifest(ORG_A, PRJ_A, (wrong,)), actor,
                                                                package_id=None, expected_version=None)
    with pytest.raises(ProblemError):
        await _load(engine, wrong_context)
    with world.connect() as connection:
        connection.execute("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s", (wrong.object_id,))
    with pytest.raises(ProblemError):
        await _load(engine, context)


@pytest.mark.parametrize("field", ["statement", "rationale", "criteria"])
async def test_secrets_are_refused_before_model_export_without_echoing_the_value(world, engine_for, field):  # noqa: F811
    secret = "sk-" + "x" * 32
    args = {field: (secret,) if field == "criteria" else secret}
    engine, context, _ = await _context(world, engine_for, **args)
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context)
    assert refused.value.code is ErrorCode.ACCESS_DENIED and secret not in str(refused.value)


@pytest.mark.parametrize("prefix", ["ｓｋ-", "s\u200bk-"])
async def test_unicode_secret_shapes_are_scanned_before_json_escaping(world, engine_for, prefix):  # noqa: F811
    secret = prefix + "x" * 32
    engine, context, _ = await _context(world, engine_for, statement=secret)
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context)
    assert refused.value.code is ErrorCode.ACCESS_DENIED and secret not in str(refused.value)


async def test_large_semantic_text_is_refused_before_the_metadata_reader_materializes_it(world, engine_for, monkeypatch):  # noqa: F811
    engine, context, _ = await _context(world, engine_for, statement="Large evidence " * 3000)

    async def refuse_materialization(*args, **kwargs):
        pytest.fail("The oversized content must be rejected before materializing full semantic metadata")

    monkeypatch.setattr(RequirementVersionMetadataReader, "resolve", refuse_materialization)
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context, byte_limit=100)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR


async def test_root_archive_waits_for_the_callers_content_transaction(world, engine_for):  # noqa: F811
    engine, context, _ = await _context(world, engine_for)
    action = None
    with world.connect() as writer:
        writer.execute("SET statement_timeout='10s'")
        try:
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                snapshot = await load_qa_requirement_content(
                    uow.session, organization_id=ORG_A, project_id=PRJ_A, context_version_id=context.version_id,
                    context_manifest_hash=context.content_hash, expected_evidence_refs=tuple(context_evidence_refs(context)),
                    allowed_resources=frozenset(worker_context_resources(context)), byte_limit=10_000,
                )
                assert snapshot.source_excerpts
                action = asyncio.create_task(asyncio.to_thread(writer.execute,
                    "UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s",
                    (context.manifest.items[0].object_id,)))
                await wait_blocked(world, writer.info.backend_pid, action)
        finally:
            if action is not None:
                await action
    with pytest.raises(ProblemError):
        await _load(engine, context)


async def test_byte_budget_counts_utf8_and_json_export_and_never_truncates(world, engine_for):  # noqa: F811
    engine, context, _ = await _context(world, engine_for, statement="Проверить полноту доказательств.")
    snapshot = await _load(engine, context)
    assert await _load(engine, context, byte_limit=snapshot.byte_count) == snapshot
    with pytest.raises(ProblemError) as refused:
        await _load(engine, context, byte_limit=snapshot.byte_count - 1)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR


@pytest.mark.parametrize("kind", [ContextItemKind.SOURCE_VERSION, ContextItemKind.ARTIFACT_VERSION])
async def test_source_and_artifact_contexts_need_their_own_content_readers(world, engine_for, kind):  # noqa: F811
    engine, _, actor = await _context(world, engine_for)
    object_id, version_id = uuid4(), uuid4()
    digest = bytes.fromhex("b" * 64)
    with world.connect() as connection, connection.transaction():
        if kind is ContextItemKind.SOURCE_VERSION:
            connection.execute("""
                INSERT INTO sources.sources(id,organization_id,project_id,source_kind,title,last_version_number)
                VALUES (%s,%s,%s,'GIT_REPOSITORY','Unsupported source',1)
            """, (object_id, ORG_A, PRJ_A))
            connection.execute("""
                INSERT INTO sources.source_versions(id,organization_id,project_id,source_id,version_number,media_type,size_bytes,
                    checksum_sha256,external_ref,provenance,received_at)
                VALUES (%s,%s,%s,%s,1,'text/plain',0,%s,%s,%s,clock_timestamp())
            """, (version_id, ORG_A, PRJ_A, object_id, digest, Jsonb({}), Jsonb({})))
        else:
            connection.execute("""
                INSERT INTO artifacts.artifacts(id,organization_id,project_id,artifact_type,source_of_truth_mode,title,last_version_number)
                VALUES (%s,%s,%s,'REQUIREMENTS_CATALOG','DOMAIN_MODEL','Unsupported artifact',1)
            """, (object_id, ORG_A, PRJ_A))
            connection.execute("""
                INSERT INTO artifacts.artifact_versions(id,organization_id,project_id,artifact_id,version_number,schema_version,
                    content_ref,content_checksum,provenance,author_type)
                VALUES (%s,%s,%s,%s,1,'1',%s,%s,%s,'USER')
            """, (version_id, ORG_A, PRJ_A, object_id, Jsonb({}), digest, Jsonb({})))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        unsupported = await ContextRepository(uow.session).save(
            ContextManifest(ORG_A, PRJ_A, (ResolvedRef(ContextRef(kind, version_id), object_id, 1, digest.hex()),)), actor,
            package_id=None, expected_version=None,
        )
    with pytest.raises(ProblemError) as refused:
        await _load(engine, unsupported)
    assert refused.value.code is ErrorCode.ACCESS_DENIED
