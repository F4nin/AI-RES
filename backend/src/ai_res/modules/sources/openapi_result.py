"""Versioned private JSON representation of an OpenAPI inspection."""

import hashlib
from typing import Any
from uuid import UUID

from ai_res.db.cas import canonical_json
from ai_res.modules.sources.openapi_inspection import (
    OPENAPI_INSPECTION_VERSION,
    OpenApiOperation,
    OpenApiSummary,
    is_inline_path,
    is_openapi_version,
    is_operation_id,
    is_response_code,
    openapi_methods,
)

_RESULT_KEYS = frozenset({"schemaVersion", "sourceVersionId", "sourceSha256", "inspectionVersion", "specVersion", "hasReferences", "operations"})
_OPERATION_KEYS = frozenset({"path", "method", "operationId", "responseCodes"})


class OpenApiResultCorrupt(Exception):
    def __init__(self) -> None:
        super().__init__("Invalid stored OpenAPI inspection result.")


def _digest(document: dict[str, Any]) -> bytes:
    return hashlib.sha256(canonical_json(document).encode("utf-8")).digest()


def encode_openapi_result(source_version_id: UUID, source_sha256: bytes, summary: OpenApiSummary) -> tuple[dict[str, Any], bytes]:
    document = {
        "schemaVersion": 1,
        "sourceVersionId": str(source_version_id),
        "sourceSha256": source_sha256.hex(),
        "inspectionVersion": summary.inspection_version,
        "specVersion": summary.spec_version,
        "hasReferences": summary.has_references,
        "operations": [
            {"path": op.path, "method": op.method, "operationId": op.operation_id, "responseCodes": list(op.response_codes)}
            for op in summary.operations
        ],
    }
    return document, _digest(document)


def decode_openapi_result(document: object, digest: bytes, *, source_version_id: UUID, source_sha256: bytes) -> OpenApiSummary:
    if (not isinstance(document, dict) or document.keys() != _RESULT_KEYS
            or type(document["schemaVersion"]) is not int or document["schemaVersion"] != 1
            or document["sourceVersionId"] != str(source_version_id) or document["sourceSha256"] != source_sha256.hex()
            or document["inspectionVersion"] != OPENAPI_INSPECTION_VERSION or type(document["hasReferences"]) is not bool
            or not isinstance(document["operations"], list)):
        raise OpenApiResultCorrupt()
    version = document["specVersion"]
    if not isinstance(version, str) or not is_openapi_version(version):
        raise OpenApiResultCorrupt()

    operations: list[OpenApiOperation] = []
    seen_ids: set[str] = set()
    methods = {method.upper() for method in openapi_methods(version)}
    for raw in document["operations"]:
        if not isinstance(raw, dict) or raw.keys() != _OPERATION_KEYS:
            raise OpenApiResultCorrupt()
        path, method, operation_id, codes = raw["path"], raw["method"], raw["operationId"], raw["responseCodes"]
        if (not isinstance(path, str) or not is_inline_path(path) or not isinstance(method, str) or method not in methods
                or not isinstance(codes, list) or not all(isinstance(code, str) and is_response_code(code, version) for code in codes)
                or sorted(set(codes)) != codes or (operations and (path, method) <= (operations[-1].path, operations[-1].method))):
            raise OpenApiResultCorrupt()
        if operation_id is not None:
            if not isinstance(operation_id, str) or not is_operation_id(operation_id) or operation_id in seen_ids:
                raise OpenApiResultCorrupt()
            seen_ids.add(operation_id)
        operations.append(OpenApiOperation(path, method, operation_id, tuple(codes)))
    if _digest(document) != digest:
        raise OpenApiResultCorrupt()
    return OpenApiSummary(version, document["hasReferences"], tuple(operations))
