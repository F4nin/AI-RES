import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from ai_res.platform.worker_runtime_profile import (
    ASSIGNED_WORKER_BUILD_ID,
    WORKER_RUNTIME_PROFILE_VERSION,
    assess_worker_runtime,
    resolve_worker_runtime_profile,
)
from ai_res.worker_contracts.worker_prompt import WORKER_SPECIALIZATIONS


@pytest.fixture
def facts():
    return {
        "runtime_profile_version": WORKER_RUNTIME_PROFILE_VERSION, "worker_role": "REQUIREMENTS",
        "input_contract_version": "1.1", "output_contract_version": "1.1", "run_purpose": "PRIMARY",
        "tools": (), "model_capabilities": frozenset({"CHAT"}),
    }


def test_current_profile_is_bound_to_the_assigned_build_and_canonical_roles():
    profile = resolve_worker_runtime_profile(WORKER_RUNTIME_PROFILE_VERSION)
    assert profile is not None and profile.build_id == ASSIGNED_WORKER_BUILD_ID == "ai-res-worker-g03-v1"
    assert profile.poller_identity == "ai-res-worker-runtime"
    assert profile.worker_roles == frozenset(WORKER_SPECIALIZATIONS)
    schema = Path(__file__).resolve().parents[3] / "contracts/json-schema/worker/AI_RES_Worker_Contracts_v1.1.schema.json"
    properties = json.loads(schema.read_text())["$defs"]["WorkerRunEnvelope"]["properties"]
    assert profile.worker_roles == frozenset(properties["workerRole"]["enum"])
    assert profile.run_purposes <= frozenset(properties["runPurpose"]["enum"])


@pytest.mark.parametrize("version", [None, "", "runtime-v1", "ai-res-worker-g03-v2", "  ai-res-worker-g03-v1"])
def test_unknown_profiles_are_not_treated_as_live_or_compatible(version, facts):
    assert resolve_worker_runtime_profile(version) is None
    result = assess_worker_runtime(**(facts | {"runtime_profile_version": version}))
    assert not result.compatible and result.reason_code == "RUNTIME_PROFILE_UNSUPPORTED"


def test_known_profile_requires_actual_compatible_definition_and_model_facts(facts):
    result = assess_worker_runtime(**facts)
    assert result.compatible and result.reason_code is None
    assert len(result.fingerprint) == 64
    assert result.details()["compatibilityOnly"] is True
    assert result.details()["runtimeBuildId"] == ASSIGNED_WORKER_BUILD_ID


@pytest.mark.parametrize("field,value,reason", [
    ("worker_role", "ARBITRARY_ROLE", "WORKER_ROLE_UNSUPPORTED"),
    ("input_contract_version", "1.0", "WORKER_CONTRACT_UNSUPPORTED"),
    ("output_contract_version", "2.0", "WORKER_CONTRACT_UNSUPPORTED"),
    ("run_purpose", "ARBITRARY_PURPOSE", "RUN_PURPOSE_UNSUPPORTED"),
    ("run_purpose", "INDEPENDENT_QA", "INDEPENDENT_QA_ROLE_REQUIRED"),
    ("tools", ("lookup/1",), "WORKER_TOOLS_UNSUPPORTED"),
    ("model_capabilities", frozenset({"EMBEDDING"}), "MODEL_CHAT_UNSUPPORTED"),
    ("model_capabilities", frozenset(), "MODEL_CHAT_UNSUPPORTED"),
])
def test_incompatible_requests_fail_closed(facts, field, value, reason):
    result = assess_worker_runtime(**(facts | {field: value}))
    assert not result.compatible and result.reason_code == reason


def test_independent_qa_requires_qa_role_but_qa_role_may_also_do_primary_work(facts):
    assert assess_worker_runtime(**(facts | {"worker_role": "QUALITY_ASSURANCE", "run_purpose": "INDEPENDENT_QA"})).compatible
    assert assess_worker_runtime(**(facts | {"worker_role": "QUALITY_ASSURANCE"})).compatible


@pytest.mark.parametrize("role", sorted(WORKER_SPECIALIZATIONS))
def test_all_nine_current_specialist_prompts_have_primary_compatibility(facts, role):
    assert assess_worker_runtime(**(facts | {"worker_role": role})).compatible


@pytest.mark.parametrize("purpose", ["CONSULTATION", "DELEGATED_SUBTASK", "HANDOFF"])
def test_reference_only_ordinary_reasoning_supports_canonical_derivative_purposes(facts, purpose):
    assert assess_worker_runtime(**(facts | {"run_purpose": purpose})).compatible


def test_runtime_enforcement_can_check_envelope_without_inventing_model_facts(facts):
    profile = resolve_worker_runtime_profile(WORKER_RUNTIME_PROFILE_VERSION)
    assert profile is not None
    envelope_facts = {key: value for key, value in facts.items() if key not in {"runtime_profile_version", "model_capabilities"}}
    assert profile.supports(**envelope_facts)
    assert not profile.supports(**(envelope_facts | {"tools": ("lookup/1",)}))


def test_fingerprint_binds_definition_and_model_facts(facts):
    original = assess_worker_runtime(**facts)
    for changed in (
        {"worker_role": "RESEARCH"}, {"input_contract_version": "2.0"}, {"output_contract_version": "2.0"},
        {"run_purpose": "CONSULTATION"}, {"model_capabilities": frozenset({"CHAT", "STRUCTURED_OUTPUT"})}, {"tools": ("lookup/1",)},
    ):
        assert assess_worker_runtime(**(facts | changed)).fingerprint != original.fingerprint


def test_catalogue_is_immutable_and_metadata_does_not_claim_admission_or_health(facts):
    profile = resolve_worker_runtime_profile(WORKER_RUNTIME_PROFILE_VERSION)
    assert profile is not None
    with pytest.raises(FrozenInstanceError):
        profile.build_id = "another-build"
    details = assess_worker_runtime(**facts).details()
    assert details["compatibilityOnly"] is True
    assert not {"healthy", "approved", "live", "admitted"} & details.keys()
    details.clear()
    assert assess_worker_runtime(**facts).details()


@pytest.mark.parametrize("field,value", [("tools", []), ("model_capabilities", ["CHAT"]), ("model_capabilities", frozenset({None}))])
def test_mutable_or_malformed_configuration_cannot_become_compatible(facts, field, value):
    result = assess_worker_runtime(**(facts | {field: value}))
    assert not result.compatible and result.reason_code == "INVALID_RUNTIME_FACTS"
