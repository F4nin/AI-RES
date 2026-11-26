"""Private wire payload for a Manager decision on one exact approved PlanItem."""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from ai_res.platform.redaction import scan_secrets


class PlanWorkerReadinessDecision(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True)

    decision_id: UUID
    task_id: UUID
    task_version: int = Field(strict=True, ge=1, le=2**63 - 1)
    plan_version_id: UUID
    plan_item_id: UUID
    plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_package_version_id: UUID
    context_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    worker_definition_version_id: UUID
    semantic_policy_version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
    outcome: Literal["READY", "NEEDS_CLARIFICATION", "NOT_READY"]
    evidence_refs: tuple[UUID, ...]

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        if (len(self.evidence_refs) != len(set(self.evidence_refs))
                or (self.outcome == "READY" and not self.evidence_refs)
                or scan_secrets(self.semantic_policy_version).found):
            raise ValueError("Invalid readiness evidence.")
        return self
