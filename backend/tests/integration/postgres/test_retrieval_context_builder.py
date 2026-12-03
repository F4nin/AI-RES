"""S28 seals exact retrieved evidence without changing the existing S19 path."""

import hashlib
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from ai_res.application.retrieval_context import retrieval_context_service, select_lexical_evidence
from ai_res.modules.context.types import ContextItemKind, ContextRef
from ai_res.modules.idempotency.service import IdempotencyKeyRing, IdempotencyService
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.policy.enforcer import PolicyEnforcer
from ai_res.policy.engine import PolicyEngine

from .conftest import IamWorld
from .test_read_api import World
from .test_source_lexical_retrieval import prepare, service

pytestmark = pytest.mark.postgres


@pytest.fixture
def world(iam_world: IamWorld, tmp_path: Path) -> World:
    return World(iam_world, tmp_path)


async def builder(world: World):
    issued = await world.services.sessions.create(world.iam.org_a, world.viewer)
    auth = await world.services.sessions.authenticate(issued.token)
    assert auth.session is not None
    idem = IdempotencyService(IdempotencyKeyRing("test", {"test": bytes(range(32))}), timedelta(hours=1))
    return retrieval_context_service(world.services.factory, world.services.enforcer, idem), auth.session


async def test_exact_retrieved_selection_remains_sealed_after_source_update(world: World) -> None:
    context, actor = await builder(world)
    query = "unique query terms"
    document = "unique query terms from the source"
    ref, _ = await prepare(world, "1", document.encode(), publish=True)
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, query, limit=2)
    result = await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-01")
    original_manifest = world.sql_one("SELECT builder_manifest FROM context.context_package_versions WHERE id=%s", result.version_id)

    assert original_manifest["schemaVersion"] == "1.1"
    assert original_manifest["retrieval"]["querySha256"] == hashlib.sha256(query.encode()).hexdigest()
    assert original_manifest["items"][0]["versionId"] == str(ref.version_id)
    assert original_manifest["retrieval"]["fragments"][0]["fragmentId"] == str(evidence.fragments[0].fragment_id)
    assert query not in repr(original_manifest) and document not in repr(original_manifest)

    newer, _ = await prepare(world, "1", b"unique query terms from a newer generation", publish=True)
    fresh_evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, query, limit=2)
    assert fresh_evidence.fragments[0].source_version_id == newer.version_id
    assert (await context.retrieve_retrieved(actor, ref.project_id, result.version_id)) == result
    assert (await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-01")) == result
    assert world.sql_one("SELECT count(*) FROM context.context_package_versions") == 1
    assert world.sql_one("SELECT count(*) FROM audit.audit_events WHERE action='CONTEXT_PACKAGE_BUILT' AND object_id=%s", result.version_id) == 1
    with pytest.raises(ProblemError) as reused:
        await context.build_retrieved(actor, ref.project_id, fresh_evidence, key="context-retrieval-01")
    assert reused.value.code == ErrorCode.IDEMPOTENCY_KEY_REUSED


async def test_legacy_and_retrieved_packages_have_separate_readers_and_lineage(world: World) -> None:
    context, actor = await builder(world)
    ref, _ = await prepare(world, "1", b"alpha evidence", publish=True)
    explicit_refs = (ContextRef(ContextItemKind.SOURCE_VERSION, ref.version_id),)
    legacy = await context.build(actor, ref.project_id, explicit_refs, key="context-legacy-01")
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, "alpha", limit=2)
    retrieved = await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-02")
    assert legacy.package_id != retrieved.package_id

    assert legacy.manifest.schema_version == "1.0"
    assert (await context.retrieve(actor, ref.project_id, legacy.version_id)) == legacy
    for wrong_path in (context.retrieve(actor, ref.project_id, retrieved.version_id), context.retrieve_retrieved(actor, ref.project_id, legacy.version_id)):
        with pytest.raises(ProblemError) as refused:
            await wrong_path
        assert refused.value.code == ErrorCode.STATE_TRANSITION_NOT_ALLOWED

    with pytest.raises(ProblemError) as mixed:
        await context.build(actor, ref.project_id, explicit_refs, key="context-mixed-01", package_id=retrieved.package_id, expected_version=1)
    assert mixed.value.code == ErrorCode.STATE_TRANSITION_NOT_ALLOWED
    assert world.sql_one("SELECT current_version_id FROM context.context_packages WHERE id=%s", retrieved.package_id) == retrieved.version_id


async def test_fragment_provenance_is_revalidated_under_source_scope(world: World) -> None:
    context, actor = await builder(world)
    ref, _ = await prepare(world, "1", b"alpha permitted", publish=True)
    foreign, _ = await prepare(world, "2", b"alpha other project", publish=True)
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, "alpha", limit=2)
    fragment = evidence.fragments[0]
    with pytest.raises(ProblemError) as corrupted:
        await context.build_retrieved(actor, ref.project_id, replace(evidence, fragments=(replace(fragment, start_offset=1),)), key="context-corrupt-01")
    assert corrupted.value.code == ErrorCode.STATE_TRANSITION_NOT_ALLOWED

    for source_version in (foreign.version_id, uuid4()):
        forged = replace(evidence, fragments=(replace(fragment, source_version_id=source_version),))
        with pytest.raises(ProblemError) as not_found:
            await context.build_retrieved(actor, ref.project_id, forged, key="context-foreign-01")
        assert not_found.value.code == ErrorCode.RESOURCE_NOT_FOUND
    assert world.sql_one("SELECT count(*) FROM context.context_package_versions") == 0
    assert world.sql_one("SELECT count(*) FROM platform.idempotency_records") == 0


async def test_archival_and_revocation_withhold_retrieved_packages_including_replay(world: World) -> None:
    context, actor = await builder(world)
    ref, _ = await prepare(world, "1", b"alpha archived", publish=True)
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, "alpha", limit=1)
    result = await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-revoked")
    world.sql("UPDATE sources.sources SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s", ref.source_id)
    with pytest.raises(ProblemError) as archived:
        await context.retrieve_retrieved(actor, ref.project_id, result.version_id)
    assert archived.value.code == ErrorCode.RESOURCE_NOT_FOUND
    world.sql("UPDATE project.project_memberships SET status='REVOKED',row_version=row_version+1 WHERE user_id=%s", actor.user_id)
    with pytest.raises(ProblemError) as revoked:
        await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-revoked")
    assert revoked.value.code == ErrorCode.RESOURCE_NOT_FOUND
    assert world.sql_one("SELECT count(*) FROM context.context_package_versions") == 1


async def test_revoked_session_cannot_distinguish_retrieved_missing_or_legacy_packages(world: World) -> None:
    context, actor = await builder(world)
    ref, _ = await prepare(world, "1", b"alpha indexed", publish=True)
    explicit = await context.build(actor, ref.project_id, (ContextRef(ContextItemKind.SOURCE_VERSION, ref.version_id),), key="context-legacy-02")
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, "alpha", limit=1)
    retrieved = await context.build_retrieved(actor, ref.project_id, evidence, key="context-retrieval-logout")
    world.sql("UPDATE iam.sessions SET revoked_at=now(),revoked_reason='LOGOUT',row_version=row_version+1 WHERE id=%s", actor.session_id)

    for version_id in (retrieved.version_id, uuid4(), explicit.version_id):
        with pytest.raises(ProblemError) as refused:
            await context.retrieve_retrieved(actor, ref.project_id, version_id)
        assert refused.value.code == ErrorCode.AUTHENTICATION_REQUIRED


async def test_policy_version_is_server_owned_and_replay_preserves_sealed_policy(world: World) -> None:
    context, actor = await builder(world)
    ref, _ = await prepare(world, "1", b"alpha indexed", publish=True)
    evidence = await select_lexical_evidence(service(world), actor, ref.project_id, ref.source_id, "alpha", limit=1)
    result = await context.build_retrieved(actor, ref.project_id, replace(evidence, policy_version="wrong-caller-policy"), key="context-policy-version")
    actual = result.manifest.retrieval
    assert actual is not None and actual.policy_version == evidence.policy_version

    config = world.services.enforcer.config
    assert config is not None
    changed = replace(config, version="new-server-policy")
    updated = PolicyEnforcer(PolicyEngine(changed, world.services.factory), world.services.factory, changed, timeout_seconds=1)
    updated_context = retrieval_context_service(world.services.factory, updated, context.idempotency)
    assert await updated_context.build_retrieved(actor, ref.project_id, evidence, key="context-policy-version") == result
    assert await updated_context.retrieve_retrieved(actor, ref.project_id, result.version_id) == result
    newer = await updated_context.build_retrieved(actor, ref.project_id, evidence, key="context-new-policy-version")
    assert newer.manifest.retrieval is not None and newer.manifest.retrieval.policy_version == "new-server-policy"
