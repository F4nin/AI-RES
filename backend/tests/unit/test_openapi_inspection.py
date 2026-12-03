import hashlib
import json
from dataclasses import replace

import pytest

from ai_res.modules.sources.ingestion import MalwareVerdict, SourceContentRejected, SourceScanUnavailable, VerifiedOriginal
from ai_res.modules.sources.openapi_inspection import OpenApiInspectionLimits, OpenApiSummary, inspect_stored_openapi


class Original:
    def __init__(self, content: bytes, verdict: MalwareVerdict = MalwareVerdict.CLEAN) -> None:
        self.content, self.verdict = content, verdict
        self.calls: list[str] = []

    async def read(self, object_key: str, *, size_bytes: int) -> bytes:
        assert object_key == "exact-key"
        self.calls.append("read")
        return self.content

    async def scan(self, content: bytes) -> MalwareVerdict:
        assert content == self.content
        self.calls.append("scan")
        return self.verdict


LIMITS = OpenApiInspectionLimits(max_source_bytes=4096, max_depth=12, max_operations=5, scan_timeout_seconds=1)


def spec(marker: dict[str, str], paths: dict[str, object]) -> bytes:
    return json.dumps({**marker, "info": {"title": "API", "version": "1"}, "paths": paths}).encode()


async def inspect(original: Original, *, content: bytes | None = None, media_type: str = "application/json") -> OpenApiSummary:
    expected = original.content if content is None else content
    version = VerifiedOriginal(media_type, len(expected), hashlib.sha256(expected).digest())
    return await inspect_stored_openapi("exact-key", version, original, original, LIMITS)


@pytest.mark.parametrize("marker", [{"openapi": "3.0.4"}, {"openapi": "3.1.1"}, {"swagger": "2.0"}])
async def test_reports_only_declared_operations_and_never_resolves_references(marker: dict[str, str]) -> None:
    sensitive_url = "https://example.test/must-never-be-requested"
    original = Original(spec(marker, {
        "/z": {"$ref": sensitive_url, "get": {"responses": {"200": {}}}},
        "/a": {"post": {"operationId": "create", "responses": {
            "default": {"$ref": sensitive_url}, "201": {"description": "created", "examples": {"token": "private"}},
        }}},
    }))
    summary = await inspect(original)
    assert original.calls == ["read", "scan"]
    assert summary.spec_version == next(iter(marker.values()))
    assert [(op.path, op.method, op.operation_id, op.response_codes) for op in summary.operations] == [
        ("/a", "POST", "create", ("201", "default")),
    ]
    assert summary.has_references is True
    assert sensitive_url not in repr(summary) and "private" not in repr(summary)


@pytest.mark.parametrize(("content", "error"), [
    (b'{"openapi":"3.1.1","openapi":"3.0.4"}', "INVALID_OPENAPI_JSON"),
    (b'{"openapi":"3.1.1","x-example":NaN}', "INVALID_OPENAPI_JSON"),
    (b'{"openapi":"3.1.1","swagger":"2.0"}', "INVALID_OPENAPI_STRUCTURE"),
    (spec({"openapi": "3.2.1"}, {}), "UNSUPPORTED_OPENAPI_VERSION"),
    (spec({"swagger": "2.0"}, {"/x": {"get": {"operationId": "bad\u0000", "responses": {"200": {}}}}}), "INVALID_OPENAPI_STRUCTURE"),
    (spec({"openapi": "3.1.1"}, {"/x": {"get": {"operationId": "same"}, "put": {"operationId": "same"}}}), "INVALID_OPENAPI_STRUCTURE"),
    (b'{"openapi":"3.1.1","info":{"title":"API","version":"1"},"webhooks":null}', "INVALID_OPENAPI_STRUCTURE"),
    (spec({"openapi": "3.1.1"}, {"//elsewhere": {}}), "INVALID_OPENAPI_STRUCTURE"),
    (spec({"openapi": "3.1.1"}, {"/x": {"GET": {}}}), "INVALID_OPENAPI_STRUCTURE"),
    (b'{"openapi":"3.1.1","x-example":' + b"[" * 13 + b"0" + b"]" * 13 + b"}", "OPENAPI_DEPTH_LIMIT"),
    (spec({"openapi": "3.1.1"}, {f"/{n}": {"get": {"responses": {"200": {}}}} for n in range(6)}), "OPENAPI_OPERATION_LIMIT"),
])
async def test_rejects_malformed_ambiguous_or_over_budget_json(content: bytes, error: str) -> None:
    original = Original(content)
    with pytest.raises(SourceContentRejected, match=f"^{error}$"):
        await inspect(original)
    assert original.calls == ["read", "scan"]


async def test_verifies_bytes_and_requires_clean_scan_before_structural_parse() -> None:
    original = Original(b"nope")
    with pytest.raises(SourceContentRejected, match="CHECKSUM_MISMATCH"):
        await inspect(original, content=b"json")
    assert original.calls == ["read"]
    original.calls.clear()
    with pytest.raises(SourceContentRejected, match="UNSUPPORTED_MEDIA_TYPE"):
        await inspect(original, media_type="text/plain")
    assert not original.calls
    original.verdict = MalwareVerdict.UNAVAILABLE
    with pytest.raises(SourceScanUnavailable, match="SCAN_UNAVAILABLE"):
        await inspect(original)
    original.verdict = MalwareVerdict.INFECTED
    with pytest.raises(SourceContentRejected, match="MALWARE_DETECTED"):
        await inspect(original)


async def test_openapi_31_can_declare_components_without_paths_or_http_responses() -> None:
    standalone = Original(b'{"openapi":"3.1.1","info":{"title":"API","version":"1"},"components":{}}')
    assert (await inspect(standalone)).operations == ()
    original = Original(spec({"openapi": "3.1.1"}, {"/x": {"get": {}}}))
    assert (await inspect(original)).operations[0].response_codes == ()


@pytest.mark.parametrize("override", [
    {"max_source_bytes": float("inf")}, {"max_depth": float("nan")}, {"max_operations": 1.5},
    {"max_operations": True}, {"scan_timeout_seconds": True},
])
def test_inspection_requires_finite_typed_limits(override: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        replace(LIMITS, **override)
