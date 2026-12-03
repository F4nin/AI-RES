import hashlib
from copy import deepcopy
from uuid import uuid4

import pytest

from ai_res.db.cas import canonical_json
from ai_res.modules.sources.openapi_inspection import OpenApiOperation, OpenApiSummary
from ai_res.modules.sources.openapi_result import OpenApiResultCorrupt, decode_openapi_result, encode_openapi_result

SUMMARY = OpenApiSummary("3.1.1", True, (OpenApiOperation("/pets", "GET", "listPets", ("200", "default")),))
ORIGINAL_SHA = bytes(range(32))


def test_result_encoding_and_read_bind_exact_version_and_omit_full_document() -> None:
    version_id = uuid4()
    payload, digest = encode_openapi_result(version_id, ORIGINAL_SHA, SUMMARY)
    assert decode_openapi_result(payload, digest, source_version_id=version_id, source_sha256=ORIGINAL_SHA) == SUMMARY
    differently_ordered = dict(reversed(list(payload.items())))
    assert decode_openapi_result(differently_ordered, digest, source_version_id=version_id, source_sha256=ORIGINAL_SHA) == SUMMARY
    assert payload["operations"] == [{"path": "/pets", "method": "GET", "operationId": "listPets", "responseCodes": ["200", "default"]}]
    assert payload["sourceVersionId"] == str(version_id)


def test_read_fails_closed_for_wrong_hash_provenance_schema_or_shape() -> None:
    version_id = uuid4()
    payload, digest = encode_openapi_result(version_id, ORIGINAL_SHA, SUMMARY)
    for changed in (
        {**payload, "schemaVersion": 2}, {**payload, "sourceVersionId": str(uuid4())}, {**payload, "sourceSha256": "0"*64},
        {**payload, "operations": []}, {**payload, "examples": [{"secret": "PRIVATE_VALUE"}]},
    ):
        with pytest.raises(OpenApiResultCorrupt, match=r"^Invalid stored OpenAPI inspection result\.$"):
            decode_openapi_result(changed, digest, source_version_id=version_id, source_sha256=ORIGINAL_SHA)
    with pytest.raises(OpenApiResultCorrupt):
        decode_openapi_result(payload, digest, source_version_id=uuid4(), source_sha256=ORIGINAL_SHA)
    malformed = deepcopy(payload)
    malformed["operations"][0]["path"] = "//untrusted"
    malformed_digest = hashlib.sha256(canonical_json(malformed).encode("utf-8")).digest()
    with pytest.raises(OpenApiResultCorrupt):
        decode_openapi_result(malformed, malformed_digest, source_version_id=version_id, source_sha256=ORIGINAL_SHA)
