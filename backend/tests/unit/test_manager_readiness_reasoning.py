import hashlib
import json
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from ai_res.llm import LLMLimits
from ai_res.orchestration.manager_workflows import ManagerReadinessCall
from ai_res.orchestration.platform_port import PlatformTransientError
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessInput
from ai_res.runtime.manager_activities import ManagerActivities, ManagerReadinessConfig
from ai_res.runtime.manager_readiness_reasoning import ManagerReadinessModelRoute, ManagerReadinessReasoning

from .test_manager_worker_review_reasoning import reasoning_input as reasoning_input
from .test_manager_worker_review_reasoning import response
from .test_manager_worker_review_reasoning import review as review


def readiness_input(operation_id, *, version=1):
    body = {
        "operationId": str(operation_id), "status": "AVAILABLE",
        "taskId": str(uuid4()), "taskVersion": version, "planVersionId": str(uuid4()),
        "planItemId": str(uuid4()), "planHash": "7" * 64,
        "contextPackageVersionId": str(uuid4()), "contextManifestHash": "8" * 64,
        "workerDefinitionVersionId": str(uuid4()), "semanticPolicyVersion": "readiness/1",
        "acceptanceCriteria": ["Review the independently approved requirement."],
        "expectedOutput": "Assigned technical readiness test canary.",
        "evidence": [{"requirementId": str(uuid4()), "versionId": str(uuid4()), "checksum": "9" * 64}],
    }
    digest = hashlib.sha256(json.dumps(body, separators=(",", ":"), sort_keys=True).encode()).hexdigest()
    return PlanWorkerReadinessInput.model_validate(body | {"inputSha256": digest})


@pytest.mark.parametrize("case", ["ready", "clarify", "foreign_evidence", "duplicate_fields", "fallback", "changed_snapshot", "byte_limit"])
async def test_assessment_records_only_existing_bound_contract_fields(reasoning_input, case):
    source = readiness_input(reasoning_input.snapshot.operation_id)
    refs = [str(source.evidence[0].version_id)]
    outcome = "NEEDS_CLARIFICATION" if case == "clarify" else "READY"
    opinion = json.dumps({"outcome": outcome, "evidenceRefs": [str(uuid4())] if case == "foreign_evidence" else refs})
    if case == "duplicate_fields":
        opinion = opinion.replace('"outcome":', '"outcome":"NOT_READY","outcome":')
    reply = response(reasoning_input, opinion)
    if case == "fallback":
        reply = replace(reply, fallback_used=True)
    if case == "changed_snapshot":
        source = source.model_copy(update={"task_version": source.task_version + 1})
    route = ManagerReadinessModelRoute(reasoning_input.model_profile_id, "test-readiness", "INTERNAL", LLMLimits(96, 2), 512)
    gateway = AsyncMock()
    gateway.chat.return_value = reply
    decision_id = uuid4()
    invoke = ManagerReadinessReasoning(gateway).assess
    if case not in {"ready", "clarify"}:
        with pytest.raises(ValueError):
            await invoke(source, decision_id, route, max_input_bytes=1 if case == "byte_limit" else 4096)
        assert gateway.chat.await_count == int(case not in {"changed_snapshot", "byte_limit"})
        return
    decision = await invoke(source, decision_id, route, max_input_bytes=4096)
    assert (decision.decision_id, decision.outcome, decision.evidence_refs) == (decision_id, outcome, (source.evidence[0].version_id,))
    assert decision.task_id == source.task_id and decision.task_version == source.task_version and decision.plan_hash == source.plan_hash
    assert decision.context_package_version_id == source.context_package_version_id
    assert decision.worker_definition_version_id == source.worker_definition_version_id
    gateway.chat.assert_awaited_once()
    request = gateway.chat.await_args.args[0]
    assert request.purpose == "MANAGER_WORKER_READINESS" and request.request_id == str(decision_id)
    assert request.require_exact_profile and not request.allow_transport_retry and request.tool_definitions_ref is None
    assert request.budget_scope == route.budget_scope and request.data_classification == route.data_classification


async def test_optional_readiness_outage_leaves_dispatch_poll_waiting(review):
    reference = review[0]
    platform = AsyncMock()
    platform.read_worker_dispatch.return_value = None
    platform.read_worker_readiness_input.side_effect = PlatformTransientError("Synthetic readiness Policy outage")
    gateway = AsyncMock()
    build = AsyncMock()
    activity = ManagerActivities(platform, None, readiness=ManagerReadinessConfig(ManagerReadinessReasoning(gateway), build, 4096))
    result = await activity.read_plan_dispatch(reference)
    assert result.operation_id == reference.operation.operation_id
    assert result.dispatch is None and result.readiness_input_hash is None
    build.assert_not_awaited()
    gateway.chat.assert_not_awaited()


async def test_transient_route_preflight_returns_unpaid_receipt(review):
    reference = review[0]
    snapshot = readiness_input(UUID(reference.operation.operation_id))
    platform = AsyncMock()
    platform.read_worker_readiness_input.return_value = snapshot
    build = AsyncMock(side_effect=PlatformTransientError("Synthetic authority dependency outage"))
    gateway = AsyncMock()
    activity = ManagerActivities(platform, None, readiness=ManagerReadinessConfig(ManagerReadinessReasoning(gateway), build, 4096))
    result = await activity.assess_worker_readiness(ManagerReadinessCall(reference, snapshot.input_sha256, uuid4()))
    assert result.decision_id is None
    gateway.chat.assert_not_awaited()
    platform.record_worker_readiness.assert_not_awaited()
