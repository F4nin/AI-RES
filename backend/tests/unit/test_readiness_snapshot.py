from dataclasses import replace
from uuid import uuid4

import pytest

from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.snapshot import (
    GateSnapshot,
    ManagerAssessment,
    SemanticOutcome,
    TaskRevision,
    WorkerGrantRef,
    evaluate_snapshot,
    read_ready_snapshot,
    ready_snapshot_document,
    revalidate_snapshot,
)


@pytest.fixture
def snapshot() -> GateSnapshot:
    digest = "a" * 64
    return GateSnapshot(
        organization_id=uuid4(), project_id=uuid4(), operation_id=uuid4(), worker_run_id=uuid4(),
        task=TaskRevision(task_id=uuid4(), task_version=1, plan_version_id=uuid4(), plan_item_id=uuid4(), plan_hash=digest,
                          context_package_version_id=uuid4(), context_manifest_hash=digest),
        definition_version_id=uuid4(), policy_engine_version="policy-1", ruleset_hash=digest,
        grant_set_hash=digest, tool_registry_hash=digest, tool_allowlist_hash=digest, output_contract_hash=digest,
        budget_profile_hash=digest, dependency_hash=digest, runtime_profile_hash=digest, manager_assessment_id=uuid4(),
        semantic_policy_version="mvp-1",
    )


@pytest.fixture
def manager(snapshot: GateSnapshot) -> ManagerAssessment:
    assert snapshot.manager_assessment_id is not None
    return ManagerAssessment(
        id=snapshot.manager_assessment_id, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
        worker_run_id=snapshot.worker_run_id, task=snapshot.task, policy_version=snapshot.semantic_policy_version,
        outcome=SemanticOutcome.READY, evidence_refs=(uuid4(),),
    )


@pytest.fixture
def checks() -> tuple[CheckResult, ...]:
    return tuple(CheckResult(code, Verdict.PASS) for code in CheckCode if code is not CheckCode.SEMANTIC_ASSESSMENT)


def test_explicit_bound_manager_assessment_is_required(snapshot, manager, checks):
    assert evaluate_snapshot(snapshot, checks, manager).assessment.outcome == "READY"
    for invalid in (None, replace(manager, project_id=uuid4()), replace(manager, worker_run_id=uuid4()),
                    replace(manager, outcome=SemanticOutcome.NEEDS_CLARIFICATION), replace(manager, evidence_refs=()),
                    replace(manager, task=replace(manager.task, task_version=2)), replace(manager, task=replace(manager.task, plan_hash="b" * 64)),
                    replace(manager, policy_version="mvp-2")):
        result = evaluate_snapshot(snapshot, checks, invalid)
        assert result.assessment.blockers == (CheckCode.SEMANTIC_ASSESSMENT,)


def test_acceptance_policy_is_bound_without_changing_legacy_snapshot_bytes(snapshot):
    import hashlib
    from dataclasses import asdict

    from ai_res.db.cas import canonical_json

    legacy = asdict(snapshot)
    legacy.pop("worker_grant")
    legacy.pop("acceptance_policy_hash", None)
    legacy.pop("completeness_hash", None)
    legacy.pop("verification_plan_hash", None)
    legacy.pop("runtime_readiness_hash", None)
    legacy.pop("coordination_run_purpose", None)
    legacy.pop("handoff_decision_id", None)
    legacy["task"] = {key: str(value) if isinstance(value, type(snapshot.worker_run_id)) else value for key, value in legacy["task"].items()}
    legacy = {key: str(value) if isinstance(value, type(snapshot.worker_run_id)) else value for key, value in legacy.items()}
    assert snapshot.digest() == hashlib.sha256(canonical_json({"version": 1, "snapshot": legacy}).encode()).digest()
    assert "acceptance_policy_hash" not in ready_snapshot_document(snapshot)["snapshot"]
    bound = replace(snapshot, acceptance_policy_hash="b" * 64, completeness_hash="b" * 64, verification_plan_hash="b" * 64, runtime_readiness_hash="b" * 64)
    assert bound.digest() != snapshot.digest()
    assert read_ready_snapshot(ready_snapshot_document(bound)) == bound
    assert replace(bound, acceptance_policy_hash="c" * 64).digest() != bound.digest()
    assert replace(bound, completeness_hash="c" * 64).digest() != bound.digest()
    assert replace(bound, verification_plan_hash="c" * 64).digest() != bound.digest()
    assert replace(bound, runtime_readiness_hash="c" * 64).digest() != bound.digest()
    with pytest.raises(ValueError):
        ready_snapshot_document(replace(bound, acceptance_policy_hash="invalid"))


@pytest.mark.parametrize("field", ["ruleset_hash", "grant_set_hash", "tool_registry_hash", "tool_allowlist_hash",
                                   "output_contract_hash", "budget_profile_hash", "dependency_hash", "runtime_profile_hash"])
def test_version_changes_require_new_evaluation(snapshot, manager, checks, field):
    initial = evaluate_snapshot(snapshot, checks, manager)
    same = evaluate_snapshot(replace(snapshot), reversed(checks), manager)
    updated = evaluate_snapshot(replace(snapshot, **{field: "b" * 64}), checks, manager)
    assert revalidate_snapshot(initial, same)
    assert len(initial.snapshot_hash) == 32
    assert updated.assessment.outcome == "READY"
    assert not revalidate_snapshot(initial, updated)


def test_revoked_grant_blocks_revalidation_even_at_same_version(snapshot, manager, checks):
    initial = evaluate_snapshot(snapshot, checks, manager)
    live_checks = [CheckResult(c.code, Verdict.FAIL) if c.code is CheckCode.GRANT else c for c in checks]
    current = evaluate_snapshot(snapshot, live_checks, manager)
    assert current.snapshot_hash == initial.snapshot_hash
    assert not revalidate_snapshot(initial, current)


def test_exact_grant_identity_and_scope_are_part_of_the_snapshot_digest(snapshot):
    grant = WorkerGrantRef(uuid4(), "a" * 64)
    bound = replace(snapshot, worker_grant=grant)
    assert bound.digest() != snapshot.digest()
    assert bound.digest() != replace(bound, worker_grant=replace(grant, id=uuid4())).digest()
    assert bound.digest() != replace(bound, worker_grant=replace(grant, scope_hash="b" * 64)).digest()


def test_changed_manager_evidence_requires_a_new_evaluation(snapshot, manager, checks):
    initial = evaluate_snapshot(snapshot, checks, manager)
    current = evaluate_snapshot(snapshot, checks, replace(manager, evidence_refs=(uuid4(),)))
    assert current.assessment.outcome == "READY"
    assert not revalidate_snapshot(initial, current)


def test_caller_cannot_replace_semantic_assessment_with_check(snapshot, checks):
    forged = (*checks, CheckResult(CheckCode.SEMANTIC_ASSESSMENT, Verdict.PASS))
    assert evaluate_snapshot(snapshot, forged, None).assessment.status == "EVALUATOR_ERROR"


def test_readiness_storage_round_trip_keeps_exact_references(snapshot):
    bound = replace(snapshot, worker_grant=WorkerGrantRef(uuid4(), "b" * 64))
    document = ready_snapshot_document(bound)
    assert read_ready_snapshot(document) == bound
    assert read_ready_snapshot(document).digest() == bound.digest()
    with pytest.raises(ValueError):
        read_ready_snapshot({**document, "version": True})
    with pytest.raises(ValueError):
        read_ready_snapshot({**document, "snapshot": {**document["snapshot"], "unexpected": None}})
    with pytest.raises(ValueError):
        read_ready_snapshot({**document, "snapshot": {**document["snapshot"], "task": {**document["snapshot"]["task"], "task_version": True}}})


def test_handoff_snapshot_requires_and_fingerprints_exact_decision(snapshot):
    handoff = replace(snapshot, runtime_readiness_hash="b" * 64, coordination_run_purpose="HANDOFF", handoff_decision_id=uuid4())
    assert read_ready_snapshot(ready_snapshot_document(handoff)) == handoff
    assert replace(handoff, handoff_decision_id=uuid4()).digest() != handoff.digest()
    with pytest.raises(ValueError, match="exact disposition"):
        ready_snapshot_document(replace(handoff, handoff_decision_id=None))
    with pytest.raises(ValueError, match="exact disposition"):
        ready_snapshot_document(replace(handoff, coordination_run_purpose="CONSULTATION"))


def test_readiness_storage_rejects_content_in_reference_fields(snapshot):
    with pytest.raises(ValueError, match="SHA-256"):
        ready_snapshot_document(replace(snapshot, runtime_profile_hash="unexpected content"))
    with pytest.raises(ValueError, match="credentials"):
        ready_snapshot_document(replace(snapshot, semantic_policy_version="sk-" + "a" * 24))
