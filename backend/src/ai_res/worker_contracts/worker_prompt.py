"""Deterministic ordinary Worker model input shared by Runtime and Backend."""

import json
from typing import Any

from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import QA_SPECIALIZATION, WORKER_SYSTEM_PROMPT

WORKER_EVIDENCE_FIELDS = ("objectType", "objectId", "versionId", "fragmentId", "checksum")
WORKER_SPECIALIZATIONS = {
    "ELICITATION": "Identify stakeholder needs, unanswered questions and missing decision evidence.",
    "RESEARCH": "Compare the available evidence and qualify its coverage and uncertainty.",
    "BUSINESS_ANALYSIS": "Describe the business process, actors, dependencies and relevant constraints.",
    "REQUIREMENTS": "Draft verifiable requirement candidates and identify gaps in acceptance criteria.",
    "SYSTEM_ANALYSIS": "Analyze system behavior, boundaries, states and dependencies.",
    "API_INTEGRATION": "Analyze interface behavior, compatibility, data flows and integration assumptions.",
    "MODELING_DIAGRAM_VALIDATION": "Validate consistency of diagrams and models against the assigned evidence.",
    "QUALITY_ASSURANCE": QA_SPECIALIZATION,
    "TRACEABILITY_CHANGE": "Trace the assigned objects and assess changes and missing links.",
}


def render_worker_prompt(
    envelope: WorkerRunEnvelopeModel, *, source_excerpts: tuple[str, ...] = (),
) -> tuple[str, str, list[dict[str, Any]]]:
    specialization = WORKER_SPECIALIZATIONS.get(envelope.worker_role)
    if specialization is None:
        raise ValueError("The Worker specialization is unavailable")
    refs = [{field: ref[field] for field in WORKER_EVIDENCE_FIELDS if field in ref} for ref in envelope.input_refs]
    user = json.dumps({
        "specialization": envelope.worker_role, "goal": envelope.goal, "scope": envelope.scope,
        "constraints": envelope.constraints, "acceptanceCriteria": envelope.acceptance_criteria,
        "inputRefs": refs, "sourceExcerpts": source_excerpts,
    }, ensure_ascii=False, sort_keys=True)
    return f"{WORKER_SYSTEM_PROMPT} {specialization}", user, refs
