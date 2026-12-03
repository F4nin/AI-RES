from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ai_res.modules.worker_coordination.admission import (
    CoordinationBudget,
    CoordinationDenial,
    CoordinationLimits,
    CoordinationSource,
    DerivativeRun,
    ManagerApproval,
    PolicyApproval,
    RiskTier,
    RunAuthority,
    check_coordination_request,
    check_derivative,
    manager_may_adjudicate,
)
from ai_res.modules.worker_coordination.contracts import CoordinationType, WorkerCoordinationRequest, request_from_notice
from ai_res.platform.ports import Effect
from ai_res.worker_contracts.validation import ValidationPoint, WorkerContracts

NOW = datetime(2026, 11, 24, tzinfo=UTC)


@pytest.fixture
def authority():
    return RunAuthority(*(uuid4() for _ in range(7)), frozenset({uuid4()}), uuid4())


@pytest.fixture
def payload(authority):
    return {
        "contractVersion": "1.1", "coordinationRequestId": str(uuid4()), "sourceWorkerRunId": str(authority.run_id),
        "taskId": str(authority.task_id), "projectId": str(authority.project_id), "epicId": str(authority.epic_id),
        "requestType": "CONSULTATION", "purpose": "Clarify a requirement", "rationale": "The interface needs review",
        "targetCapability": "API_INTEGRATION",
        "inputRefs": [{"objectType": "REQUIREMENT", "objectId": str(uuid4()), "versionId": str(uuid4())}],
        "expectedOutputSchema": {"schemaId": "consultation", "schemaVersion": "1"},
        "acceptanceCriteria": [{"criterionId": "clarity", "description": "Identify conflicting inputs", "verificationMethod": "MANAGER_REVIEW"}],
        "requestedAt": NOW.isoformat(), "idempotencyKey": str(uuid4()),
    }


@pytest.fixture
def request_model(payload):
    return WorkerCoordinationRequest.model_validate(payload)


@pytest.fixture
def source(authority, request_model):
    return CoordinationSource(authority, "RUNNING", (), 0, NOW, frozenset(request_model.input_refs))


@pytest.fixture
def budget():
    return CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD")


@pytest.fixture
def limits(budget):
    return CoordinationLimits(2, 1, timedelta(minutes=1), budget)


@pytest.mark.parametrize("kind", tuple(CoordinationType))
def test_contract_accepts_only_the_three_worker_requests(payload, kind):
    assert WorkerCoordinationRequest.model_validate(payload | {"requestType": kind.value}).request_type is kind


@pytest.mark.parametrize("changes", [
    {"requestType": "INDEPENDENT_QA"}, {"requestType": "REWORK"}, {"contractVersion": "2.0"},
    {"riskTier": "LOW"}, {"targetWorkerRunId": str(uuid4())}, {"requestedAt": "2026-11-24T00:00:00"},
    {"inputRefs": [{"objectId": str(uuid4()), "objectType": "SOURCE", "url": "https://example.invalid"}]},
])
def test_contract_rejects_an_unknown_or_untyped_request(payload, changes):
    with pytest.raises(ValidationError):
        WorkerCoordinationRequest.model_validate(payload | changes)


def test_request_matches_the_canonical_notice_kind_version_and_source(payload):
    root = Path(__file__).resolve().parents[3]
    validator = WorkerContracts.from_file(root / "contracts/json-schema/worker/AI_RES_Worker_Contracts_v1.1.schema.json")
    canonical = {
        "contractVersion": "1.1", "workerRunId": payload["sourceWorkerRunId"], "noticeId": str(uuid4()),
        "noticeType": "CONSULTATION_REQUEST", "severity": "INFO", "message": "Consultation proposed",
        "createdAt": NOW.isoformat(), "coordinationRequest": payload,
    }
    parsed = validator.check("notice", canonical, ValidationPoint.RESULT_RECEIPT)
    assert request_from_notice(parsed) == WorkerCoordinationRequest.model_validate(payload)
    for update in ({"noticeType": "HANDOFF_PROPOSAL"}, {"workerRunId": str(uuid4())}):
        other = validator.check("notice", canonical | update, ValidationPoint.RESULT_RECEIPT)
        with pytest.raises(ValueError, match="does not match"):
            request_from_notice(other)


def test_request_uses_authenticated_run_scope_and_exact_evidence(request_model, source, payload, limits):
    assert check_coordination_request(request_model, source, limits, now=NOW) is None
    for field in ("sourceWorkerRunId", "projectId", "epicId", "taskId"):
        wrong = WorkerCoordinationRequest.model_validate(payload | {field: str(uuid4())})
        assert check_coordination_request(wrong, source, limits, now=NOW) is CoordinationDenial.SCOPE
    assert check_coordination_request(request_model, replace(source, allowed_input_refs=frozenset()), limits, now=NOW) is CoordinationDenial.INPUT_REFS
    quoted = WorkerCoordinationRequest.model_validate(payload | {"inputRefs": [payload["inputRefs"][0] | {"quote": "inline text"}]})
    with_quote = replace(source, allowed_input_refs=frozenset(quoted.input_refs))
    assert check_coordination_request(quoted, with_quote, limits, now=NOW) is CoordinationDenial.INPUT_REFS


def test_configured_time_depth_and_outstanding_bounds(request_model, source, limits):
    assert check_coordination_request(request_model, replace(source, status="CANCEL_REQUESTED"), limits, now=NOW) is CoordinationDenial.SOURCE_INACTIVE
    assert check_coordination_request(request_model, replace(source, other_outstanding=1), limits, now=NOW) is CoordinationDenial.OUTSTANDING
    assert check_coordination_request(request_model, replace(source, other_outstanding=-1), limits, now=NOW) is CoordinationDenial.OUTSTANDING
    assert check_coordination_request(request_model, replace(source, ancestry=(uuid4(),)), limits, now=NOW) is None
    assert check_coordination_request(request_model, replace(source, ancestry=(uuid4(), uuid4())), limits, now=NOW) is CoordinationDenial.DEPTH_OR_CYCLE
    assert check_coordination_request(request_model, replace(source, ancestry=(source.authority.run_id,)), limits, now=NOW) is CoordinationDenial.DEPTH_OR_CYCLE
    assert check_coordination_request(request_model, source, limits, now=NOW + limits.max_request_age) is CoordinationDenial.REQUEST_TIME
    assert check_coordination_request(request_model, source, limits, now=NOW - timedelta(seconds=1)) is CoordinationDenial.REQUEST_TIME
    with pytest.raises(ValueError):
        replace(limits, max_outstanding=True)


@pytest.fixture
def candidate(source, request_model, budget):
    authority = replace(
        source.authority, run_id=uuid4(), context_version_id=uuid4(), readiness_evaluation_id=uuid4(),
        grant_ids=frozenset({uuid4()}), budget_id=uuid4(),
    )
    child = DerivativeRun(
        authority, source.authority.run_id, request_model.coordination_request_id, request_model.request_type, budget,
        uuid4(), request_model.expected_output_schema, True, NOW + timedelta(seconds=10),
    )
    manager = ManagerApproval(uuid4(), request_model.coordination_request_id, child)
    policy = PolicyApproval(uuid4(), manager.id, child, Effect.ALLOW, NOW + timedelta(seconds=30))
    return child, manager, policy


def test_derivation_requires_exact_distinct_authorities_and_a_new_gate(source, request_model, limits, candidate):
    child, manager, policy = candidate
    assert check_derivative(request_model, source, child, limits, manager, policy, now=NOW) is None
    for field in ("run_id", "context_version_id", "readiness_evaluation_id", "grant_ids", "budget_id"):
        reused = replace(child.authority, **{field: getattr(source.authority, field)})
        rejected_child = replace(child, authority=reused)
        assert check_derivative(request_model, source, rejected_child, limits, manager, policy, now=NOW) is CoordinationDenial.DERIVATIVE
    assert check_derivative(request_model, source, child, limits, None, policy, now=NOW) is CoordinationDenial.MANAGER
    assert check_derivative(request_model, source, child, limits, manager, None, now=NOW) is CoordinationDenial.POLICY
    for rejected in (replace(policy, effect=Effect.DENY), replace(policy, expires_at=NOW), replace(policy, manager_decision_id=uuid4()),
                     replace(policy, id=manager.id), replace(policy, derivative=replace(child, authority=replace(child.authority, budget_id=uuid4())))):
        assert check_derivative(request_model, source, child, limits, manager, rejected, now=NOW) is CoordinationDenial.POLICY


def test_handoff_preserves_task_and_requires_explicit_disposition(source, request_model, limits, candidate):
    child, manager, policy = candidate
    request_model = request_model.model_copy(update={"request_type": CoordinationType.HANDOFF})
    child = replace(child, purpose=CoordinationType.HANDOFF)
    manager, policy = replace(manager, derivative=child), replace(policy, derivative=child)
    assert check_derivative(request_model, source, child, limits, manager, policy, now=NOW) is CoordinationDenial.MANAGER
    manager = replace(manager, handoff_disposition_ref=uuid4())
    assert check_derivative(request_model, source, child, limits, manager, policy, now=NOW) is None
    wrong_task = replace(child, authority=replace(child.authority, task_id=uuid4()))
    assert check_derivative(request_model, source, wrong_task, limits, replace(manager, derivative=wrong_task),
                            replace(policy, derivative=wrong_task), now=NOW) is CoordinationDenial.DERIVATIVE


def test_delegation_requires_separate_task(source, request_model, limits, candidate):
    child, manager, policy = candidate
    request_model = request_model.model_copy(update={"request_type": CoordinationType.DELEGATED_SUBTASK})
    child = replace(child, purpose=CoordinationType.DELEGATED_SUBTASK)
    assert check_derivative(request_model, source, child, limits, manager, policy, now=NOW) is CoordinationDenial.DERIVATIVE


def test_derivation_refuses_expired_gate_foreign_scope_or_non_exact_decision(source, request_model, limits, candidate):
    child, manager, policy = candidate
    assert check_derivative(request_model, source, replace(child, gate_ready=False), limits, manager, policy, now=NOW) is CoordinationDenial.DERIVATIVE
    assert check_derivative(request_model, source, replace(child, gate_expires_at=NOW), limits, manager, policy, now=NOW) is CoordinationDenial.DERIVATIVE
    foreign = replace(child, authority=replace(child.authority, organization_id=uuid4()))
    assert check_derivative(request_model, source, foreign, limits, manager, policy, now=NOW) is CoordinationDenial.SCOPE
    altered = replace(child, definition_version_id=uuid4())
    assert check_derivative(request_model, source, altered, limits, manager, policy, now=NOW) is CoordinationDenial.MANAGER
    assert check_derivative(request_model, source, altered, limits, replace(manager, derivative=altered), policy, now=NOW) is CoordinationDenial.POLICY


def test_derivative_does_not_exceed_configured_time_token_or_cost_budget(source, request_model, limits, candidate):
    child, manager, policy = candidate
    for rejected in (replace(child.budget, tokens=101), replace(child.budget, timeout=timedelta(seconds=11)),
                     replace(child.budget, cost=Decimal("1.01")), replace(child.budget, currency="EUR")):
        assert check_derivative(request_model, source, replace(child, budget=rejected), limits, manager, policy, now=NOW) is CoordinationDenial.BUDGET
    with pytest.raises(ValueError):
        replace(child.budget, cost=Decimal("NaN"))


def test_only_deterministic_low_risk_with_evidence_is_manager_adjudicable():
    for risk in (None, RiskTier.MEDIUM, RiskTier.HIGH, RiskTier.CRITICAL):
        assert not manager_may_adjudicate(risk, evidence_refs=(uuid4(),), rationale="Observed evidence")
    assert not manager_may_adjudicate(RiskTier.LOW, evidence_refs=(), rationale="Observed evidence")
    assert not manager_may_adjudicate(RiskTier.LOW, evidence_refs=(uuid4(),), rationale=" ")
    assert manager_may_adjudicate(RiskTier.LOW, evidence_refs=(uuid4(),), rationale="Observed evidence")
