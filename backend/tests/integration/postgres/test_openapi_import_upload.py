"""S29 browser upload intents reuse the existing verified-upload lifecycle."""

import hashlib
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ai_res.api.app import create_app
from ai_res.api.identity import build_identity_services
from ai_res.db.session import create_session_factory
from ai_res.modules.sources.object_store import S3ObjectStore
from ai_res.platform.ports import PolicyDecision, PolicyRequest

from .conftest import IamWorld
from .test_write_api import STORAGE, FakeS3, World, complete, conforms, key, stripped, upload_body

pytestmark = pytest.mark.postgres
PATH = "/api/v1/openapi-imports/uploads"
JSON = "application/json"
SPEC = b'{"openapi":"3.1.0","info":{"title":"Example","version":"1"},"paths":{}}'
SHA = hashlib.sha256(SPEC).hexdigest()


async def test_openapi_intent_and_standard_completion_bind_one_exact_import_version(iam_world: IamWorld, tmp_path: Path) -> None:
    s3 = FakeS3()
    storage = replace(STORAGE, content_types=STORAGE.content_types | {JSON})
    store = S3ObjectStore(storage.endpoint, storage.bucket, storage.region, storage.credentials, transport=s3.transport())
    world = World(iam_world, tmp_path, storage=storage, object_store=store)
    body = upload_body(world.p1, fileName="openapi.json", contentType=JSON, sizeBytes=len(SPEC), sha256=SHA)
    headers = key()
    async with await world.client("analyst") as analyst:
        created = await analyst.post(PATH, json=body, headers=headers)
        assert created.status_code == 201, created.text
        assert created.headers["Cache-Control"] == "no-store"
        conforms(created.json(), "UploadIntent")
        upload_id = UUID(created.json()["uploadId"])
        replay = await analyst.post(PATH, json={**body, "sizeBytes": float(len(SPEC))}, headers=headers)
        assert replay.status_code == 201 and replay.json()["uploadId"] == str(upload_id)
        collision = await analyst.post(PATH, json={**body, "sizeBytes": len(SPEC) + 1}, headers=headers)
        assert collision.status_code == 409
        generic = await analyst.post("/api/v1/uploads", json=body, headers=headers)
        assert generic.status_code == 201 and generic.json()["uploadId"] != str(upload_id)

        assert world.rows("SELECT source_kind FROM sources.sources ORDER BY source_kind") == [("FILE",), ("OPENAPI_IMPORT",)]
        object_key = f"{world.iam.org_a}/{world.p1}/{upload_id}"
        s3.objects[object_key] = (len(SPEC), SHA)
        completed = await complete(analyst, upload_id, sha=SHA)

    assert completed.status_code == 202, completed.text
    assert completed.json()["operationType"] == "SOURCE_INGESTION" and completed.json()["status"] == "ACCEPTED"
    assert s3.heads == [object_key]
    assert world.rows("""
        SELECT s.source_kind, v.media_type, v.size_bytes, encode(v.checksum_sha256, 'hex'), v.object_key
        FROM sources.source_versions v JOIN sources.sources s ON s.id=v.source_id
        WHERE v.upload_id=%s AND s.current_version_id=v.id
    """, upload_id) == [("OPENAPI_IMPORT", JSON, len(SPEC), SHA, object_key)]
    assert world.count("audit.audit_events", "action = 'UPLOAD_INTENT_CREATE'") == 2
    assert world.count("audit.outbox_events", "destination='orchestration.operation-start'") == 0


async def test_openapi_intent_rejects_foreign_project_browser_and_invalid_metadata(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path, storage=replace(STORAGE, content_types=STORAGE.content_types | {JSON}))
    body = upload_body(world.p1, fileName="openapi.json", contentType=JSON)
    async with await world.client("analyst") as analyst:
        foreign = await analyst.post(PATH, json={**body, "projectId": str(world.pb)}, headers=key())
        missing = await analyst.post(PATH, json={**body, "projectId": str(uuid4())}, headers=key())
        assert foreign.status_code == missing.status_code == 404 and stripped(foreign) == stripped(missing)
        for extra in (
            {"url": "https://example.test/spec.json"}, {"contentType": "text/plain"}, {"sizeBytes": "1"}, {"sizeBytes": True}, {"fileName": "x" * 8192},
        ):
            rejected = await analyst.post(PATH, json={**body, **extra}, headers=key())
            assert rejected.status_code == 422
        assert (await analyst.post(PATH, json=body)).status_code == 422
    for who, csrf, origin, status in (
        (None, True, True, 401), ("analyst", False, True, 403), ("analyst", True, False, 403), ("viewer", True, True, 403),
    ):
        async with await world.client(who, csrf=csrf, origin=origin) as client:
            assert (await client.post(PATH, json=body, headers=key())).status_code == status
    assert world.count("sources.uploads") == 0
    assert world.count("sources.sources") == 0


async def test_openapi_intent_uses_existing_storage_media_allowlist(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    body = upload_body(world.p1, fileName="openapi.json", contentType=JSON)
    async with await world.client("analyst") as analyst:
        assert (await analyst.post(PATH, json=body, headers=key())).status_code == 422
    assert world.count("sources.uploads") == 0


async def test_openapi_intent_and_replay_work_with_one_database_connection(iam_world: IamWorld, tmp_path: Path) -> None:
    storage = replace(STORAGE, content_types=STORAGE.content_types | {JSON})
    world = World(iam_world, tmp_path, storage=storage)
    engine = create_async_engine(iam_world.engine().url, pool_size=1, max_overflow=0, pool_timeout=0.1, hide_parameters=True)
    try:
        world.services = build_identity_services(world.settings, create_session_factory(engine))
        world.app = create_app(world.settings, identity=world.services, storage=storage)
        body = upload_body(world.p1, fileName="openapi.json", contentType=JSON)
        headers = key()
        async with await world.client("analyst") as analyst:
            minted = await analyst.post(PATH, json=body, headers=headers)
            replay = await analyst.post(PATH, json=body, headers=headers)
        assert minted.status_code == replay.status_code == 201
        assert minted.json()["uploadId"] == replay.json()["uploadId"]
    finally:
        await engine.dispose()


async def test_openapi_intent_rechecks_grant_before_minting(iam_world: IamWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(iam_world, tmp_path, storage=replace(STORAGE, content_types=STORAGE.content_types | {JSON}))
    decide = world.services.enforcer.decide

    async def downgrade_after_preflight(request: PolicyRequest, *, conceal: bool = False) -> PolicyDecision:
        decision = await decide(request, conceal=conceal)
        if request.action == "source.upload_create":
            with iam_world.pg.connect() as conn:
                conn.execute("UPDATE project.project_memberships SET role_code='READ_ONLY_VIEWER', row_version=row_version+1 "
                             "WHERE user_id=%s AND project_id=%s",
                             [world.u["analyst"], world.p1])
        return decision

    monkeypatch.setattr(world.services.enforcer, "decide", downgrade_after_preflight)
    body = upload_body(world.p1, fileName="openapi.json", contentType=JSON)
    async with await world.client("analyst") as analyst:
        assert (await analyst.post(PATH, json=body, headers=key())).status_code == 403
    assert world.count("sources.uploads") == 0
    assert world.count("audit.audit_events", "action='POLICY_DECISION' AND result='DENIED' AND details->>'policyAction'='source.upload_create'") == 1
