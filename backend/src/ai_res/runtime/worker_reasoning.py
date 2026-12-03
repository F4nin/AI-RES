"""LangGraph reasoning for an assigned run with only a result reference checkpointed."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field

from ai_res.llm import LLMGatewayPort, LLMLimits, LLMRequest, Message, Role
from ai_res.llm.errors import LLMError
from ai_res.llm.types import FinishReason
from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
from ai_res.platform.clock import to_rfc3339, utc_now
from ai_res.platform.worker_runtime_profile import resolve_worker_runtime_profile
from ai_res.runtime.worker_checkpointer import WorkerCheckpointSaver
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts
from ai_res.worker_contracts.models import QAOutcome, WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import render_independent_qa_prompt
from ai_res.worker_contracts.worker_prompt import WORKER_EVIDENCE_FIELDS, render_worker_prompt


def _evidence_key(reference: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(reference.get(field) for field in WORKER_EVIDENCE_FIELDS)


def _unambiguous_qa_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise PlatformPermanentError("Worker output violated its contract")
    return fields


class _Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str = Field(min_length=1, max_length=20_000)
    findings: list[dict[str, Any]]
    proposed_changes: list[dict[str, Any]] = Field(alias="proposedChanges")
    questions: list[str]
    blockers: list[str]
    limitations: list[str]


class _QADraft(_Draft):
    model_config = ConfigDict(use_enum_values=True)
    outcome: QAOutcome = Field(strict=False)


@dataclass(frozen=True, slots=True, repr=False)
class WorkerReasoningInput:
    envelope: Mapping[str, Any]
    model_profile_id: UUID
    model_purpose: str
    data_classification: str
    budget_scope: str
    limits: LLMLimits
    source_excerpts: tuple[str, ...] = ()
    existing_result_id: UUID | None = None


class WorkerRunPlatform(Protocol):
    async def input_for(self, dispatch: WorkerDispatch) -> WorkerReasoningInput: ...

    async def record_result(self, dispatch: WorkerDispatch, result: Mapping[str, Any], *, idempotency_key: str) -> UUID: ...


@dataclass(slots=True, repr=False)
class _RunContext:
    dispatch: WorkerDispatch
    input: WorkerReasoningInput
    envelope: WorkerRunEnvelopeModel
    accepted_result_id: UUID | None = None


class _WorkerState(TypedDict, total=False):
    result_id: str


class WorkerReasoning:
    """Fetch authorized input, run the specialist graph and publish an immutable result reference."""

    def __init__(
        self, gateway: LLMGatewayPort, platform: WorkerRunPlatform, contracts: WorkerContracts,
        checkpointer: Callable[[WorkerDispatch], WorkerCheckpointSaver],
    ) -> None:
        self._gateway, self._platform, self._contracts, self._checkpointer = gateway, platform, contracts, checkpointer
        graph = StateGraph(_WorkerState, context_schema=_RunContext)
        graph.add_node("produce_result", self._produce_result)
        graph.add_edge(START, "produce_result")
        graph.add_edge("produce_result", END)
        self._graph = graph

    async def execute(self, dispatch: WorkerDispatch) -> WorkerExecutionReceipt:
        issued = await self._platform.input_for(dispatch)
        try:
            envelope = self._contracts.check("envelope", issued.envelope, ValidationPoint.PRE_EXECUTION)
        except ContractViolation:
            raise PlatformPermanentError("Worker input contract rejected") from None
        if not isinstance(envelope, WorkerRunEnvelopeModel) or envelope.worker_run_id != dispatch.worker_run_id:
            raise PlatformPermanentError("Worker input has a different assignment")
        runtime_profile = resolve_worker_runtime_profile(envelope.runtime_profile_version)
        if runtime_profile is None or envelope.allowed_tools or not runtime_profile.supports(
            worker_role=envelope.worker_role, input_contract_version=envelope.contract_version,
            output_contract_version=envelope.contract_version, run_purpose=envelope.run_purpose, tools=(),
        ):
            raise PlatformPermanentError("Worker runtime profile is incompatible")
        if envelope.run_purpose == "INDEPENDENT_QA" and (
            envelope.worker_role != "QUALITY_ASSURANCE" or envelope.parent_worker_run_id == envelope.worker_run_id
        ):
            raise PlatformPermanentError("Worker input does not identify an independent QA assignment")
        if issued.existing_result_id is not None:
            return WorkerExecutionReceipt(dispatch.worker_run_id, issued.existing_result_id)
        graph = self._graph.compile(checkpointer=self._checkpointer(dispatch))
        run_context = _RunContext(dispatch, issued, envelope)
        # Commit the parent checkpoint before the result node can trigger projection.
        with tracing_context(enabled=False):
            await graph.ainvoke({}, {"configurable": {"thread_id": str(dispatch.worker_run_id)}}, context=run_context, durability="sync")
        if run_context.accepted_result_id is None:
            raise PlatformPermanentError("Worker result has no Backend receipt")
        return WorkerExecutionReceipt(dispatch.worker_run_id, run_context.accepted_result_id)

    async def _produce_result(self, state: _WorkerState, *, runtime: Runtime[_RunContext]) -> _WorkerState:
        scope = runtime.context
        envelope, issued = scope.envelope, scope.input
        independent_qa = envelope.run_purpose == "INDEPENDENT_QA"
        try:
            if independent_qa:
                system, user, input_refs = render_independent_qa_prompt(envelope, source_excerpts=issued.source_excerpts)
            else:
                system, user, input_refs = render_worker_prompt(envelope, source_excerpts=issued.source_excerpts)
        except ValueError as exc:
            raise PlatformPermanentError(str(exc)) from None
        request = LLMRequest(
            request_id=str(scope.dispatch.assignment_id), model_profile_id=issued.model_profile_id, purpose=issued.model_purpose,
            limits=issued.limits, budget_scope=issued.budget_scope, data_classification=issued.data_classification,
            messages=(Message(Role.SYSTEM, system), Message(Role.USER, user)),
            require_exact_profile=True,
        )
        try:
            response = await self._gateway.chat(request)
        except LLMError:
            raise PlatformPermanentError("The governed model call did not complete") from None
        if response.fallback_used or response.identity.model_profile_id != issued.model_profile_id:
            raise PlatformPermanentError("Worker model reply does not match the assigned profile")
        if response.finish_reason is not FinishReason.STOP or response.tool_calls or not isinstance(response.output, str):
            raise PlatformPermanentError("Worker output was incomplete")
        try:
            draft: _Draft
            # A completed QA review can report failure, questions or limitations about its target.
            status = "COMPLETED"
            if independent_qa:
                draft = _QADraft.model_validate(json.loads(response.output, object_pairs_hook=_unambiguous_qa_object))
                if draft.outcome == QAOutcome.PASS and draft.blockers:
                    raise PlatformPermanentError("Independent QA cannot pass with unresolved blockers")
            else:
                draft = _Draft.model_validate_json(response.output)
                status = "BLOCKED" if draft.blockers else "PARTIAL" if draft.questions or draft.limitations else "COMPLETED"
            result = {
                **draft.model_dump(by_alias=True), "contractVersion": envelope.contract_version, "workerRunId": str(envelope.worker_run_id),
                "taskId": str(envelope.task_id), "workerRole": envelope.worker_role, "resultStatus": status,
                "artifactRefs": [], "validation": {"selfAssessment": "NOT_RUN"}, "completedAt": to_rfc3339(utc_now()),
            }
            self._contracts.check("result", result, ValidationPoint.RESULT_RECEIPT)
        except (ValueError, RecursionError, ContractViolation):
            raise PlatformPermanentError("Worker output violated its contract") from None
        evidence = [ref for finding in draft.findings for ref in finding["evidenceRefs"]]
        if independent_qa:
            authorized_refs = {tuple(sorted(ref.items())) for ref in input_refs}
            if not evidence or any(tuple(sorted(ref.items())) not in authorized_refs for ref in evidence):
                raise PlatformPermanentError("Independent QA requires exact evidence from its assigned input")
        else:
            authorized = {_evidence_key(ref) for ref in envelope.input_refs}
            if any(_evidence_key(ref) not in authorized for ref in evidence):
                raise PlatformPermanentError("Worker output referenced evidence outside its assigned input")
        stored = await self._platform.record_result(scope.dispatch, result, idempotency_key=f"result:{scope.dispatch.worker_run_id}")
        scope.accepted_result_id = stored
        return {"result_id": str(stored)}
