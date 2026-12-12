# ruff: noqa: E501  -- SQL statements stay on one line per clause for review
"""Typed Decision / Assumption / Risk registry (DOC-051 §5, S26 slice B).

Each type keeps its own table and its own lifecycle; the shared code is only the transition engine driven by a frozen `TypedObjectSpec`. The graph is the
literal reading of DOC-051 §5, so any further edge (for example closing an Assumption straight from ACTIVE) needs an owner decision. A transition is one human
decision on the object: the caller must hold an authenticated human Principal with an ALLOW decision, the row is locked, `row_version` must match the caller's
ETag, the edge must exist and the target's completeness gate must hold. Whoever created an object cannot take it through an approving edge. The database
holds the statuses only as free uppercase tokens, so the graph is enforced here and in the API role's reach, not by a trigger (a gap recorded in the S26 report).
"""
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.platform.concurrency import StateConflict
from ai_res.platform.human_approval import require_human_approver
from ai_res.platform.ids import new_id
from ai_res.platform.ports import PolicyDecision, Principal, ServiceIdentity
from ai_res.platform.problems import ErrorCode, ProblemError

_UNASSESSED = frozenset({"UNKNOWN", "NOT_ASSESSED", "NOT-ASSESSED", "NOTASSESSED"})
_TOKEN_COLUMNS = frozenset({"probability", "impact"})  # uppercase tokens; the closed scale is a WORKING owner decision, so only the shape is checked
_TOKEN = re.compile(r"[A-Z][A-Z_]*")
MAX_FIELD_CHARS = 20_000  # WORKING technical bound, as for the other free text


def _camel(name: str) -> str:
    head, *tail = name.split("_")
    return head + "".join(part.title() for part in tail)


def _normal(value: Any) -> str:
    return value.strip().upper().replace(" ", "_") if isinstance(value, str) else ""


@dataclass(frozen=True)
class TypedObjectSpec:
    kind: str
    table: str
    initial: str
    transitions: Mapping[str, frozenset[str]]
    register_columns: tuple[str, ...]  # columns a registration may set besides the common ones
    gate: Mapping[str, tuple[str, ...]]  # target status -> columns that must hold a real value after the transition
    approving: frozenset[str]  # target statuses that need the separate approver right and a human other than the creator
    settable: Mapping[str, tuple[str, ...]]  # target status -> columns the deciding human may fill in with the transition
    approver_column: str | None = None


DECISION = TypedObjectSpec(
    kind="DECISION", table="decisions.decisions", initial="PROPOSED",
    transitions={"PROPOSED": frozenset({"UNDER_REVIEW"}), "UNDER_REVIEW": frozenset({"APPROVED", "REJECTED"}),
                 "APPROVED": frozenset({"SUPERSEDED", "REVOKED", "EXPIRED"})},
    register_columns=("question", "alternatives", "scope_description", "rationale", "consequences", "review_trigger"),
    gate={"APPROVED": ("chosen_option", "rationale", "review_trigger"), "REJECTED": ("rationale",)},
    approving=frozenset({"APPROVED", "REJECTED", "REVOKED", "SUPERSEDED"}),
    settable={"APPROVED": ("chosen_option", "rationale", "consequences", "review_trigger"), "REJECTED": ("rationale",)},
    approver_column="approver_user_id")
ASSUMPTION = TypedObjectSpec(
    kind="ASSUMPTION", table="decisions.assumptions", initial="PROPOSED",
    transitions={"PROPOSED": frozenset({"ACTIVE"}), "ACTIVE": frozenset({"UNDER_VALIDATION"}),
                 "UNDER_VALIDATION": frozenset({"VALIDATED", "INVALIDATED", "EXPIRED", "CLOSED"})},
    register_columns=("statement", "consequences_if_wrong", "verification_method", "verification_criteria", "review_trigger"),
    gate={"ACTIVE": ("statement", "consequences_if_wrong", "verification_criteria", "review_trigger")},  # DOC-051: consequences, criterion and a review event are mandatory before dependants rely on it
    approving=frozenset({"ACTIVE"}),
    settable={"ACTIVE": ("consequences_if_wrong", "verification_method", "verification_criteria", "review_trigger")})
RISK = TypedObjectSpec(
    kind="RISK", table="decisions.risks", initial="IDENTIFIED",
    transitions={"IDENTIFIED": frozenset({"ASSESSED"}), "ASSESSED": frozenset({"MITIGATION_PLANNED"}), "MITIGATION_PLANNED": frozenset({"MONITORING"}),
                 "MONITORING": frozenset({"MITIGATED", "ACCEPTED", "CLOSED"})},  # TRIGGERED and REOPENED wait for Issue (slice B2): a triggered risk must link its Issue
    register_columns=("cause", "risk_event", "consequences"),
    gate={"ASSESSED": ("probability", "impact"), "MITIGATION_PLANNED": ("mitigation",), "ACCEPTED": ("residual_risk",)},
    approving=frozenset({"ACCEPTED"}),
    settable={"ASSESSED": ("probability", "impact"), "MITIGATION_PLANNED": ("mitigation", "contingency"), "ACCEPTED": ("residual_risk",), "MITIGATED": ("residual_risk",)})
UNKNOWN = TypedObjectSpec(
    kind="UNKNOWN", table="decisions.unknowns", initial="OPEN",
    transitions={"OPEN": frozenset({"INVESTIGATING"}), "INVESTIGATING": frozenset({"RESOLVED", "ACCEPTED_AS_LIMITATION", "CLOSED"})},
    register_columns=("information_gap", "closing_condition"),
    gate={"INVESTIGATING": ("closing_condition",)},  # DOC-051: an Unknown names the condition that closes it before work on it starts
    approving=frozenset({"ACCEPTED_AS_LIMITATION"}),  # accepting a limitation is a decision, and it never turns the Unknown into a fact
    settable={"INVESTIGATING": ("closing_condition",)})
HYPOTHESIS = TypedObjectSpec(
    kind="HYPOTHESIS", table="decisions.hypotheses", initial="PROPOSED",
    transitions={"PROPOSED": frozenset({"UNDER_TEST"}), "UNDER_TEST": frozenset({"SUPPORTED", "REJECTED", "INCONCLUSIVE"})},
    register_columns=("statement", "grounds", "test_method"),
    gate={"UNDER_TEST": ("test_method",), "SUPPORTED": ("result",), "REJECTED": ("result",), "INCONCLUSIVE": ("result",)},
    approving=frozenset(),
    settable={"UNDER_TEST": ("test_method",), "SUPPORTED": ("result",), "REJECTED": ("result",), "INCONCLUSIVE": ("result",)})
SPECS: Mapping[str, TypedObjectSpec] = {"decisions": DECISION, "assumptions": ASSUMPTION, "risks": RISK, "unknowns": UNKNOWN, "hypotheses": HYPOTHESIS}


class TypedObjectRegistry:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def register(self, spec: TypedObjectSpec, org: UUID, prj: UUID, title: str, values: Mapping[str, Any], created_by: UUID, *,
                       owner: UUID | None = None, evidence_refs: list[str] | None = None) -> tuple[UUID, int]:
        """A new object in its initial status. Provenance records the human author; agent registration is a separate, later path."""
        unknown = set(values) - set(spec.register_columns)
        if unknown:
            raise ValueError(f"columns {sorted(unknown)} cannot be set at registration")
        oid = new_id()
        columns = ["id", "organization_id", "project_id", "title", "status", "owner_user_id", "evidence_refs", "provenance", "created_by", "updated_by", *values]
        marks = [":id", ":org", ":prj", ":title", ":status", ":owner", "CAST(:refs AS jsonb)", "CAST(:prov AS jsonb)", ":by", ":by", *(f":v_{c}" if c != "alternatives" else "CAST(:v_alternatives AS jsonb)" for c in values)]
        params: dict[str, Any] = {"id": oid, "org": org, "prj": prj, "title": title, "status": spec.initial, "owner": owner, "by": created_by,
                                  "refs": _json(evidence_refs or []), "prov": _json({"authorType": "USER", "userId": str(created_by)})}
        params.update({f"v_{c}": (_json(v) if c == "alternatives" else v) for c, v in values.items()})
        await self._s.execute(text(f"INSERT INTO {spec.table} ({', '.join(columns)}) VALUES ({', '.join(marks)})"), params)  # noqa: S608 - identifiers come from the frozen spec
        return oid, 1

    async def transition(self, spec: TypedObjectSpec, org: UUID, prj: UUID, object_id: UUID, expected_version: int, to_status: str,
                         fields: Mapping[str, Any], actor: Principal | ServiceIdentity, policy: PolicyDecision) -> int:
        """Returns the new row_version. Order of refusals: human, existence, ETag, edge, allowed fields, separation, completeness."""
        human = require_human_approver(actor, policy)
        gate_cols = ", ".join(sorted({c for cols in spec.gate.values() for c in cols} | {c for cols in spec.settable.values() for c in cols} | {"status", "row_version", "created_by"}))
        row = (await self._s.execute(text(f"SELECT {gate_cols} FROM {spec.table} WHERE id = :id AND organization_id = :org AND project_id = :prj FOR UPDATE"),  # noqa: S608 - frozen spec
                                     {"id": object_id, "org": org, "prj": prj})).mappings().first()
        if row is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        if int(row["row_version"]) != expected_version:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The resource was modified; reload and retry.")
        if to_status not in spec.transitions.get(str(row["status"]), frozenset()):
            raise StateConflict
        allowed = set(spec.settable.get(to_status, ()))
        if set(fields) - allowed:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "A field is not accepted for this transition.")
        bad = [c for c, v in fields.items() if not isinstance(v, str) or not v.strip() or len(v) > MAX_FIELD_CHARS or (c in _TOKEN_COLUMNS and not _TOKEN.fullmatch(v))]
        if bad:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "A field value is not acceptable.", errors=[{"field": _camel(c), "reason": "invalid"} for c in bad])
        if to_status in spec.approving and row["created_by"] == human:
            raise ProblemError(ErrorCode.ACCESS_DENIED, "A different approver is required.")
        merged = {**{c: row[c] for c in spec.gate.get(to_status, ())}, **fields}
        missing = [c for c in spec.gate.get(to_status, ()) if merged.get(c) is None or (isinstance(merged[c], str) and (not merged[c].strip() or _normal(merged[c]) in _UNASSESSED))]
        if missing:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "The transition needs completed fields.", errors=[{"field": _camel(c), "reason": "required"} for c in missing])
        sets = ["status = :to", "updated_by = :by", "row_version = row_version + 1", *(f"{c} = :f_{c}" for c in fields)]
        params: dict[str, Any] = {"id": object_id, "to": to_status, "by": human, **{f"f_{c}": v for c, v in fields.items()}}
        if spec.approver_column is not None and to_status in spec.approving:
            sets.append(f"{spec.approver_column} = :by")
        await self._s.execute(text(f"UPDATE {spec.table} SET {', '.join(sets)} WHERE id = :id"), params)  # noqa: S608 - frozen spec
        return expected_version + 1

    async def snapshot(self, spec: TypedObjectSpec, object_id: UUID) -> tuple[str, int, str] | None:
        """(title, row_version, status) of a visible object, for rendering a replayed command."""
        row = (await self._s.execute(text(f"SELECT title, row_version, status FROM {spec.table} WHERE id = :id"), {"id": object_id})).first()  # noqa: S608 - frozen spec
        return None if row is None else (str(row[0]), int(row[1]), str(row[2]))


def _json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
