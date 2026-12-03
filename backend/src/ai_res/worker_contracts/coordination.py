"""Pure DOC-007 coordination fields shared by Worker submission and Manager receipt."""

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from ai_res.worker_contracts.models import WorkerCapability


class CoordinationType(StrEnum):
    CONSULTATION = "CONSULTATION"
    DELEGATED_SUBTASK = "DELEGATED_SUBTASK"
    HANDOFF = "HANDOFF"


class HandoffSourceDisposition(StrEnum):
    CANCEL_ON_SUCCESSOR_START = "CANCEL_ON_SUCCESSOR_START"


class _Contract(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True, hide_input_in_errors=True)


class CoordinationEvidenceRef(_Contract):
    object_type: str
    object_id: UUID
    version_id: UUID | None = None
    fragment_id: UUID | None = None
    checksum: str | None = None


class OutputSchemaRef(_Contract):
    schema_id: str
    schema_version: str


class AcceptanceCriterion(_Contract):
    criterion_id: str
    description: str = Field(repr=False)
    verification_method: Literal["MANAGER_REVIEW", "INDEPENDENT_QA", "SCHEMA_VALIDATION", "TEST_EXECUTION", "HUMAN_REVIEW", "OTHER"]
    mandatory: bool = Field(default=True, strict=True)


class CoordinationProposal[Evidence: CoordinationEvidenceRef](_Contract):
    contract_version: Literal["1.1"]
    coordination_request_id: UUID
    source_worker_run_id: UUID
    task_id: UUID
    project_id: UUID
    epic_id: UUID
    request_type: CoordinationType
    purpose: str = Field(min_length=1, max_length=2000, repr=False)
    rationale: str = Field(min_length=1, max_length=4000, repr=False)
    target_capability: WorkerCapability
    input_refs: tuple[Evidence, ...] = Field(max_length=100, repr=False)
    expected_output_schema: OutputSchemaRef
    acceptance_criteria: tuple[AcceptanceCriterion, ...] = Field(min_length=1, max_length=50, repr=False)
    proposed_dependency: Annotated[str, StringConstraints(max_length=2000)] | None = Field(default=None, repr=False)
    requested_at: AwareDatetime
    correlation_id: UUID | None = None


class ManagerCoordinationProposalModel(CoordinationProposal[CoordinationEvidenceRef]):
    """DOC-090 projection without an idempotency key, quotes or locators."""
