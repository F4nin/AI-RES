"""DOC-091 admits exact review targets, without client actor or status control."""

from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, FormatChecker

import contracts_lib as L

CONTRACT = L.CONTRACTS / "internal/AI_RES_Manager_Worker_Result_Review_Internal_API_v1.0.yaml"


def _validator(name):
    doc = L.load(CONTRACT)
    return Draft202012Validator({**doc["components"]["schemas"][name], "components": doc["components"]}, format_checker=FormatChecker())


def _decision():
    return {
        "decisionId": str(uuid4()), "inputHash": "a" * 64, "expectedWorkerRunVersion": 3,
        "workerRunId": str(uuid4()), "workerResultId": str(uuid4()), "contextPackageVersionId": str(uuid4()),
        "qaReviewId": None, "outcome": "ESCALATE", "evidenceRefs": [str(uuid4())],
        "rationale": "Independent QA remains required.", "reasonCodes": ["MANDATORY_QA_UNAVAILABLE"],
    }


def test_review_contract_is_valid_and_limited_to_the_two_assigned_actions():
    assert L.validate_openapi(CONTRACT) == []
    doc = L.load(CONTRACT)
    assert doc["security"] == [{"platformAr2": []}]
    assert {path["post"]["x-action"] for path in doc["paths"].values()} == {
        "manager.read_worker_result_review", "manager.record_worker_result_review",
    }
    for path in doc["paths"].values():
        assert path["post"]["x-caller"] == "MANAGER_RUNTIME"
        assert path["post"]["responses"]["200"]["headers"]["Cache-Control"]["schema"] == {"const": "no-store"}


@pytest.mark.parametrize("extra", ["actorId", "organizationId", "projectId", "userId", "status", "humanApproval"])
def test_review_decision_rejects_client_authority_and_protected_status(extra):
    validator = _validator("Decision")
    decision = _decision()
    assert validator.is_valid(decision)
    assert not validator.is_valid(decision | {extra: str(uuid4())})


@pytest.mark.parametrize("change", [
    {"outcome": "APPROVE_BASELINE"}, {"inputHash": "not-a-hash"}, {"expectedWorkerRunVersion": 0},
    {"workerResultId": "not-a-uuid"}, {"evidenceRefs": []}, {"reasonCodes": ["ARBITRARY_REASON"]},
])
def test_review_decision_requires_exact_versions_evidence_and_known_outcomes(change):
    assert not _validator("Decision").is_valid(_decision() | change)
