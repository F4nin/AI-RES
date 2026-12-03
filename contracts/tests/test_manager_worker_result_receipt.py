"""NCP-31 restores an exact assigned reference, without a Result selector or text."""

from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, FormatChecker

import contracts_lib as L

CONTRACT = L.CONTRACTS / "internal/AI_RES_Manager_Worker_Result_Review_Internal_API_v1.1.yaml"


def _validator(name):
    doc = L.load(CONTRACT)
    return Draft202012Validator({"$ref": f"#/components/schemas/{name}", "components": doc["components"]}, format_checker=FormatChecker())


def _request():
    operation = str(uuid4())
    return {
        "workflowId": f"operation-{operation}", "workflowRunId": str(uuid4()), "workerRunId": str(uuid4()),
        "workerDispatchAssignmentId": str(uuid4()), "readinessEvaluationId": str(uuid4()),
    }


def test_current_review_contract_retains_previous_actions_and_adds_only_receipt_recovery():
    assert L.validate_openapi(CONTRACT) == []
    doc = L.load(CONTRACT)
    previous = L.load(L.CONTRACTS / "internal/AI_RES_Manager_Worker_Result_Review_Internal_API_v1.0.yaml")
    assert all(doc["paths"][key] == value for key, value in previous["paths"].items())
    assert all(doc["components"]["schemas"][key] == value for key, value in previous["components"]["schemas"].items())
    new = doc["paths"]["/internal/v4/operations/{operationId}/worker-result-receipt"]["post"]
    assert new["x-action"] == "manager.read_worker_result_receipt" and new["x-caller"] == "MANAGER_RUNTIME"
    assert new["responses"]["200"]["headers"]["Cache-Control"]["schema"] == {"const": "no-store"}


@pytest.mark.parametrize("field", ["workerResultId", "organizationId", "projectId", "actorId", "userId", "filter", "status"])
def test_receipt_request_rejects_selection_and_client_authority(field):
    value = _request()
    assert _validator("ResultReceiptRequest").is_valid(value)
    assert not _validator("ResultReceiptRequest").is_valid(value | {field: str(uuid4())})


@pytest.mark.parametrize("field", ["workerRunId", "workerDispatchAssignmentId", "readinessEvaluationId", "workflowRunId"])
def test_receipt_requires_complete_canonical_references(field):
    value = _request()
    assert not _validator("ResultReceiptRequest").is_valid(value | {field: "bad-id"})
    del value[field]
    assert not _validator("ResultReceiptRequest").is_valid(value)


@pytest.mark.parametrize("status,schema", [("FOUND", "FoundResultReceipt"), ("WAITING", "WaitingResultReceipt")])
def test_receipt_response_never_exports_payload_or_claims_verification(status, schema):
    value = {"operationId": str(uuid4()), "workerRunId": str(uuid4()), "status": status}
    if status == "FOUND":
        value["workerResultId"] = str(uuid4())
    validator = _validator(schema)
    assert validator.is_valid(value)
    assert not validator.is_valid(value | {"payload": {"summary": "Hidden"}})
    assert not validator.is_valid(value | {"verificationStatus": "VERIFIED"})
    assert not validator.is_valid(value | {"status": "VERIFIED"})
