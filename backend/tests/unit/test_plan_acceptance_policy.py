from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest

from ai_res.application.plan_acceptance_policy import (
    AcceptanceVerificationMethod,
    PlanAcceptanceBinding,
    PlanAcceptancePolicy,
)
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanItemSpec


@pytest.fixture
def item():
    return PlanItemSpec(id=uuid4(), title="Review constraints", task_type="ANALYSIS", acceptance_criteria=("Identify constraints", "Cite evidence"))


@pytest.fixture
def binding(item):
    return PlanAcceptanceBinding(
        plan_version_id=uuid4(), plan_hash="a" * 64, plan_item_id=item.id,
        criteria_hash=canonical_hash(list(item.acceptance_criteria)),
        methods=(AcceptanceVerificationMethod.MANAGER_REVIEW, AcceptanceVerificationMethod.INDEPENDENT_QA),
    )


def resolve(policy, binding, item):
    return policy.resolve(plan_version_id=binding.plan_version_id, plan_hash=binding.plan_hash, item=item)


def test_explicit_exact_mapping_projects_the_existing_envelope_keys(item, binding):
    policy = PlanAcceptancePolicy("acceptance-v1", (binding,))
    result = resolve(policy, binding, item)
    assert result is not None
    assert result.details() == {
        "acceptancePolicyVersion": "acceptance-v1", "acceptancePolicyHash": policy.fingerprint,
        "criteriaHash": binding.criteria_hash,
        "verificationMethods": {f"{item.id}:1": "MANAGER_REVIEW", f"{item.id}:2": "INDEPENDENT_QA"},
    }
    assert result.requires_independent_qa


@pytest.mark.parametrize("changed", ["plan_version_id", "plan_hash", "plan_item_id", "criteria_hash"])
def test_stale_or_foreign_binding_does_not_assign_methods(item, binding, changed):
    value = uuid4() if changed in {"plan_version_id", "plan_item_id"} else "b" * 64
    policy = PlanAcceptancePolicy("acceptance-v1", (replace(binding, **{changed: value}),))
    assert resolve(policy, binding, item) is None


def test_unconfigured_criteria_have_no_default_method(item, binding):
    assert resolve(PlanAcceptancePolicy("acceptance-v1", ()), binding, item) is None


@pytest.mark.parametrize("criteria", [(), ("",), ("   ",), ("Different constraint", "Cite evidence"), ("Cite evidence", "Identify constraints")])
def test_missing_blank_changed_or_reordered_criteria_deny_resolution(item, binding, criteria):
    policy = PlanAcceptancePolicy("acceptance-v1", (binding,))
    assert resolve(policy, binding, item.model_copy(update={"acceptance_criteria": criteria})) is None


def test_every_criterion_requires_one_explicit_method(item, binding):
    policy = PlanAcceptancePolicy("acceptance-v1", (replace(binding, methods=(AcceptanceVerificationMethod.MANAGER_REVIEW,)),))
    assert resolve(policy, binding, item) is None


@pytest.mark.parametrize("method", ["SCHEMA_VALIDATION", "TEST_EXECUTION", "OTHER", "UNKNOWN", "MANAGER_REVIEW", None])
def test_unbacked_methods_and_untyped_configuration_are_rejected(binding, method):
    with pytest.raises(ValueError, match="verification methods"):
        replace(binding, methods=(method,))


def test_manager_review_does_not_claim_independent_qa(item, binding):
    explicit = replace(binding, methods=(AcceptanceVerificationMethod.MANAGER_REVIEW,) * 2)
    result = resolve(PlanAcceptancePolicy("acceptance-v1", (explicit,)), binding, item)
    assert result is not None and not result.requires_independent_qa


def test_duplicate_mapping_is_rejected_even_with_a_different_plan_hash(binding):
    with pytest.raises(ValueError, match="duplicate"):
        PlanAcceptancePolicy("acceptance-v1", (binding, replace(binding, plan_hash="b" * 64)))


def test_policy_fingerprint_is_order_independent_and_covers_all_configuration(binding):
    other = replace(binding, plan_item_id=uuid4())
    policy = PlanAcceptancePolicy("acceptance-v1", (binding, other))
    assert policy.fingerprint == PlanAcceptancePolicy("acceptance-v1", (other, binding)).fingerprint
    assert policy.fingerprint != PlanAcceptancePolicy("acceptance-v2", (binding, other)).fingerprint
    assert policy.fingerprint != PlanAcceptancePolicy("acceptance-v1", (binding,)).fingerprint
    assert policy.fingerprint != PlanAcceptancePolicy("acceptance-v1", (
        replace(binding, methods=(AcceptanceVerificationMethod.INDEPENDENT_QA,) * 2), other,
    )).fingerprint


def test_configuration_and_result_are_immutable_and_details_are_detached(item, binding):
    policy = PlanAcceptancePolicy("acceptance-v1", (binding,))
    result = resolve(policy, binding, item)
    assert result is not None
    with pytest.raises(FrozenInstanceError):
        policy.version = "changed"
    with pytest.raises(FrozenInstanceError):
        binding.methods = ()
    details = result.details()
    details["verificationMethods"].clear()
    assert len(result.details()["verificationMethods"]) == 2
    assert "Identify constraints" not in repr(result.details())


@pytest.mark.parametrize("version", ["", " has-spaces ", "a" * 129, "sk-" + "a" * 24])
def test_invalid_or_secret_policy_versions_are_rejected(version):
    with pytest.raises(ValueError, match="version"):
        PlanAcceptancePolicy(version, ())


def test_mutable_configuration_containers_are_rejected(binding):
    with pytest.raises(ValueError, match="tuple"):
        PlanAcceptancePolicy("acceptance-v1", [binding])
    with pytest.raises(ValueError, match="verification methods"):
        replace(binding, methods=list(binding.methods))


@pytest.mark.parametrize("field,value", [
    ("plan_version_id", "not-an-id"), ("plan_item_id", "not-an-id"), ("plan_hash", "invalid"), ("criteria_hash", "invalid"),
])
def test_malformed_binding_identity_is_rejected(binding, field, value):
    with pytest.raises(ValueError):
        replace(binding, **{field: value})
