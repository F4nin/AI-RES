"""S28 working contract checks for bounded, source-scoped lexical search."""

from copy import deepcopy

from jsonschema import Draft202012Validator, FormatChecker

import contracts_lib as L

BASE = L.CONTRACTS / "openapi/AI_RES_Public_API_v1.3.yaml"
PATH = "/projects/{projectId}/sources/{sourceId}/lexical-search"


def overlay_operation():
    doc, errors = L.merged_document("openapi", BASE)
    assert errors == []
    return doc, doc["paths"][PATH]["post"]


def test_search_overlay_keeps_query_in_body_and_requires_browser_security():
    _, operation = overlay_operation()
    assert operation["security"] == [{"sessionCookie": [], "csrfToken": []}]
    assert operation["requestBody"]["required"] is True
    assert [parameter for parameter in operation["parameters"] if parameter.get("in") == "query"] == []
    assert operation["responses"]["default"] == {"$ref": "#/components/responses/Problem"}
    assert operation["responses"]["200"]["headers"]["Cache-Control"]["required"] is True
    assert operation["responses"]["200"]["headers"]["Cache-Control"]["schema"]["const"] == "no-store"
    assert PATH not in L.load(BASE)["paths"]


def test_search_overlay_rejects_missing_or_unbounded_parameters():
    doc, operation = overlay_operation()
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    validator = Draft202012Validator(L.deref(schema, doc), format_checker=FormatChecker())
    assert validator.is_valid({"query": "alpha", "limit": 1})
    for invalid in (
        {"query": "alpha"}, {"query": " ", "limit": 1}, {"query": "x" * 512, "limit": 1}, {"query": "alpha", "limit": 101},
        {"query": "embedded\0null", "limit": 1},
        {"query": "alpha", "limit": 1, "organizationId": "f74d72d1-1bb2-45ab-a0c2-7f38e0111141"},
    ):
        assert not validator.is_valid(invalid)


def test_search_result_example_binds_exact_provenance_and_untrusted_text():
    doc, operation = overlay_operation()
    response = operation["responses"]["200"]["content"]["application/json"]
    payload = response["example"]
    validator = Draft202012Validator(L.deref(response["schema"], doc), format_checker=FormatChecker())
    assert validator.is_valid(payload)
    changed = deepcopy(payload)
    changed["data"][0]["contentTrust"] = "TRUSTED"
    assert not validator.is_valid(changed)
    changed = deepcopy(payload)
    del changed["data"][0]["generationId"]
    assert not validator.is_valid(changed)
