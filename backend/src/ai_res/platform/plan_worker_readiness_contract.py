"""Private wire payloads for an assigned Manager's assessment."""

import hashlib
import json
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from ai_res.platform.redaction import scan_secrets


class PlanWorkerReadinessBinding(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True)

    task_id: UUID
    task_version: int = Field(strict=True, ge=1, le=2**63 - 1)
    plan_version_id: UUID
    plan_item_id: UUID
    plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_package_version_id: UUID
    context_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    worker_definition_version_id: UUID
    semantic_policy_version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")


class PlanWorkerReadinessDecision(PlanWorkerReadinessBinding):
    decision_id: UUID
    outcome: Literal["READY", "NEEDS_CLARIFICATION", "NOT_READY"]
    evidence_refs: tuple[UUID, ...]

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        if (len(self.evidence_refs) != len(set(self.evidence_refs))
                or (self.outcome == "READY" and not self.evidence_refs)
                or scan_secrets(self.semantic_policy_version).found):
            raise ValueError("Invalid readiness evidence.")
        return self


class PlanWorkerReadinessEvidence(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True)
    requirement_id: UUID
    version_id: UUID
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")


class PlanWorkerReadinessInput(PlanWorkerReadinessBinding):
    operation_id: UUID
    status: Literal["AVAILABLE"]
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rework_worker_run_id: UUID | None = None
    acceptance_criteria: tuple[str, ...] = Field(min_length=1)
    expected_output: str = Field(min_length=1)
    evidence: tuple[PlanWorkerReadinessEvidence, ...]

    @model_validator(mode="after")
    def check_identity(self) -> Self:
        data = self.model_dump(mode="json", by_alias=True, exclude={"input_sha256"}, exclude_none=True)
        digest = hashlib.sha256(json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()).hexdigest()
        if (self.input_sha256 != digest or not self.expected_output.strip() or any(not item.strip() for item in self.acceptance_criteria)
                or scan_secrets(self.semantic_policy_version).found or len({item.version_id for item in self.evidence}) != len(self.evidence)):
            raise ValueError("Invalid assigned readiness input.")
        return self
