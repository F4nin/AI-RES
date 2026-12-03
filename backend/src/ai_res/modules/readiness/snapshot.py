"""Exact Backend refs for a readiness evaluation and its final comparison."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter

from ai_res.db.cas import canonical_json
from ai_res.modules.readiness.gate import CheckCode, CheckResult, ReadinessAssessment, Verdict, assess_readiness
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskRevision:
    task_id: UUID
    task_version: int
    plan_version_id: UUID | None
    plan_item_id: UUID | None
    plan_hash: str | None
    context_package_version_id: UUID
    context_manifest_hash: str


@dataclass(frozen=True, slots=True)
class WorkerGrantRef:
    id: UUID
    scope_hash: str

    def as_snapshot_ref(self) -> dict[str, str]:
        return {"id": str(self.id), "scopeHash": self.scope_hash}


CoordinationRunPurpose = Literal["CONSULTATION", "DELEGATED_SUBTASK", "HANDOFF"]


@dataclass(frozen=True, slots=True, kw_only=True)
class GateSnapshot:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    worker_run_id: UUID
    task: TaskRevision
    definition_version_id: UUID
    policy_engine_version: str
    ruleset_hash: str
    grant_set_hash: str
    tool_registry_hash: str
    tool_allowlist_hash: str
    output_contract_hash: str
    budget_profile_hash: str
    dependency_hash: str
    runtime_profile_hash: str
    manager_assessment_id: UUID | None
    semantic_policy_version: str
    worker_grant: WorkerGrantRef | None = None
    acceptance_policy_hash: str | None = None
    completeness_hash: str | None = None
    verification_plan_hash: str | None = None
    runtime_readiness_hash: str | None = None
    coordination_run_purpose: CoordinationRunPurpose | None = None
    handoff_decision_id: UUID | None = None

    def digest(self) -> bytes:
        data = asdict(self)
        data.pop("worker_grant")  # preserve the digest of existing snapshots without an exact grant
        if self.acceptance_policy_hash is None:
            data.pop("acceptance_policy_hash")
        if self.completeness_hash is None:
            data.pop("completeness_hash")
        if self.verification_plan_hash is None:
            data.pop("verification_plan_hash")
        if self.runtime_readiness_hash is None:
            data.pop("runtime_readiness_hash")
        if self.coordination_run_purpose is None:
            data.pop("coordination_run_purpose")
        if self.handoff_decision_id is None:
            data.pop("handoff_decision_id")
        task = data["task"]
        data["task"] = {key: str(value) if isinstance(value, UUID) else value for key, value in task.items()}
        payload = {key: str(value) if isinstance(value, UUID) else value for key, value in data.items()}
        if self.worker_grant is not None:
            payload["worker_grant"] = self.worker_grant.as_snapshot_ref()
        return hashlib.sha256(canonical_json({"version": 1, "snapshot": payload}).encode()).digest()


_SNAPSHOT_ADAPTER = TypeAdapter(GateSnapshot)
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def ready_snapshot_document(snapshot: GateSnapshot) -> dict[str, Any]:
    """Version the storage representation without changing the existing Gate digest."""
    digests = [
        snapshot.task.context_manifest_hash, snapshot.ruleset_hash, snapshot.grant_set_hash, snapshot.tool_registry_hash,
        snapshot.tool_allowlist_hash, snapshot.output_contract_hash, snapshot.budget_profile_hash, snapshot.dependency_hash,
        snapshot.runtime_profile_hash,
    ]
    if snapshot.task.plan_hash is not None:
        digests.append(snapshot.task.plan_hash)
    if snapshot.worker_grant is not None:
        digests.append(snapshot.worker_grant.scope_hash)
    if snapshot.acceptance_policy_hash is not None:
        digests.append(snapshot.acceptance_policy_hash)
    if snapshot.completeness_hash is not None:
        digests.append(snapshot.completeness_hash)
    if snapshot.verification_plan_hash is not None:
        digests.append(snapshot.verification_plan_hash)
    if snapshot.runtime_readiness_hash is not None:
        digests.append(snapshot.runtime_readiness_hash)
    if snapshot.coordination_run_purpose is not None and snapshot.runtime_readiness_hash is None:
        raise ValueError("A coordination Gate requires runtime readiness evidence.")
    if (snapshot.coordination_run_purpose == "HANDOFF") != (snapshot.handoff_decision_id is not None):
        raise ValueError("A HANDOFF Gate requires the exact disposition decision.")
    if any(_SHA256_HEX.fullmatch(digest) is None for digest in digests):
        raise ValueError("Readiness hashes must be lowercase SHA-256 hex.")
    if any(scan_secrets(version).found for version in (snapshot.policy_engine_version, snapshot.semantic_policy_version)):
        raise ValueError("Readiness versions must not contain credentials.")
    document = _SNAPSHOT_ADAPTER.dump_python(snapshot, mode="json")
    if snapshot.acceptance_policy_hash is None:
        document.pop("acceptance_policy_hash")
    if snapshot.completeness_hash is None:
        document.pop("completeness_hash")
    if snapshot.verification_plan_hash is None:
        document.pop("verification_plan_hash")
    if snapshot.runtime_readiness_hash is None:
        document.pop("runtime_readiness_hash")
    if snapshot.coordination_run_purpose is None:
        document.pop("coordination_run_purpose")
    if snapshot.handoff_decision_id is None:
        document.pop("handoff_decision_id")
    return {"version": 1, "snapshot": document}


def read_ready_snapshot(document: object) -> GateSnapshot:
    """Read only the exact typed representation written by the evaluation path."""
    if not isinstance(document, dict) or document.keys() != {"version", "snapshot"}:
        raise ValueError("Invalid stored readiness snapshot.")
    snapshot = _SNAPSHOT_ADAPTER.validate_json(json.dumps(document["snapshot"], allow_nan=False), strict=True)
    if type(document["version"]) is not int or ready_snapshot_document(snapshot) != document:
        raise ValueError("Unsupported stored readiness snapshot.")
    return snapshot


class SemanticOutcome(StrEnum):
    READY = "READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    NOT_READY = "NOT_READY"


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerAssessment:
    id: UUID
    organization_id: UUID
    project_id: UUID
    worker_run_id: UUID
    task: TaskRevision
    policy_version: str
    outcome: SemanticOutcome
    evidence_refs: tuple[UUID, ...]

    def check(self, snapshot: GateSnapshot) -> CheckResult:
        ready = (
            self.outcome is SemanticOutcome.READY
            and bool(self.evidence_refs)
            and self.id == snapshot.manager_assessment_id
            and self.organization_id == snapshot.organization_id
            and self.project_id == snapshot.project_id
            and self.worker_run_id == snapshot.worker_run_id
            and self.task == snapshot.task
            and self.policy_version == snapshot.semantic_policy_version
        )
        return CheckResult(CheckCode.SEMANTIC_ASSESSMENT, Verdict.PASS if ready else Verdict.FAIL)


@dataclass(frozen=True, slots=True)
class SnapshotEvaluation:
    snapshot_hash: bytes
    assessment: ReadinessAssessment


def evaluate_snapshot(
    snapshot: GateSnapshot, checks: Iterable[CheckResult], manager: ManagerAssessment | None,
) -> SnapshotEvaluation:
    semantic = manager.check(snapshot) if manager is not None else CheckResult(CheckCode.SEMANTIC_ASSESSMENT, Verdict.FAIL)
    semantic_payload = None if manager is None else {
        "assessmentId": str(manager.id), "outcome": manager.outcome.value,
        "evidenceRefs": sorted(str(ref) for ref in manager.evidence_refs),
    }
    fingerprint = hashlib.sha256(snapshot.digest() + canonical_json(semantic_payload).encode()).digest()
    return SnapshotEvaluation(fingerprint, assess_readiness((*checks, semantic)))


def revalidate_snapshot(previous: SnapshotEvaluation, current: SnapshotEvaluation) -> bool:
    """Comparison after fetching fresh authoritative refs and re-running checks."""
    return (
        previous.assessment.outcome == "READY"
        and current.assessment.outcome == "READY"
        and previous.snapshot_hash == current.snapshot_hash
        and previous.assessment == current.assessment
    )
