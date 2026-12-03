"""S29 local file intake extends the existing upload contract."""

from jsonschema import Draft202012Validator, FormatChecker

import contracts_lib as L

BASE = L.CONTRACTS / "openapi/AI_RES_Public_API_v1.3.yaml"
PATH = "/openapi-imports/uploads"


def test_openapi_upload_reuses_the_scoped_upload_lifecycle():
    doc, errors = L.merged_document("openapi", BASE)
    assert errors == []
    canonical = L.load(BASE)
    assert PATH not in canonical["paths"]
    for path in ("/uploads", "/uploads/{uploadId}/complete"):
        assert doc["paths"][path] == canonical["paths"][path]
    operation = doc["paths"][PATH]["post"]
    assert operation["security"] == [{"sessionCookie": [], "csrfToken": []}]
    assert operation["parameters"] == [{"$ref": "#/components/parameters/IdempotencyKey"}]
    assert operation["responses"]["201"]["headers"]["Cache-Control"]["schema"]["const"] == "no-store"
    assert operation["responses"]["201"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/UploadIntent"}
    assert operation["responses"]["default"] == {"$ref": "#/components/responses/Problem"}


def test_openapi_upload_requires_local_json_and_rejects_remote_or_unscoped_intents():
    doc, errors = L.merged_document("openapi", BASE)
    assert errors == []
    media = doc["paths"][PATH]["post"]["requestBody"]["content"]["application/json"]
    validator = Draft202012Validator(L.deref(media["schema"], doc), format_checker=FormatChecker())
    valid = media["example"]
    assert validator.is_valid(valid)
    for override in (
        {"url": "https://example.test/openapi.json"},
        {"objectKey": "another-object.json"},
        {"organizationId": "f74d72d1-1bb2-45ab-a0c2-7f38e0111141"},
        {"projectId": "unscoped"},
        {"fileName": "  "},
        {"sizeBytes": 0},
        {"sha256": "unverified"},
        {"contentType": "text/html"},
    ):
        assert not validator.is_valid({**valid, **override})
