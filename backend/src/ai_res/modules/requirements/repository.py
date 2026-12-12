# ruff: noqa: E501  -- SQL statements stay on one line per clause for review
"""Requirement / RequirementVersion persistence (ADR-056).

A requirement is an identity with a controlled pointer to its current immutable version. Creating a version bumps `last_version_number` and moves the
pointer in ONE compare-and-swap on the requirement row; the database re-checks contiguity and pointer ownership at COMMIT. An unknown type is stored as
UNKNOWN with the declared text and is never mapped to a neighbouring type. Confirmation needs a human user; APPROVED needs an approval fact for exactly
this version (the database refuses otherwise). Display numbers come from a counter row under lock, never MAX()+1.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.db.cas import bind_value
from ai_res.modules.events.aggregate_events import AggregateKind, EventSpec, append_event
from ai_res.platform.concurrency import AggregateVersionConflict, StateConflict
from ai_res.platform.human_approval import require_human_approver
from ai_res.platform.ids import new_id
from ai_res.platform.ports import PolicyDecision, Principal, ServiceIdentity
from ai_res.platform.problems import ErrorCode, ProblemError

REQUIREMENT_KIND = AggregateKind(aggregate_type="REQUIREMENT", table="requirements.requirements", events_table="requirements.requirement_events", fk_column="requirement_id",
                                 mutable={"current_version_id": None, "last_version_number": None, "updated_by": None})
AUTHOR_TYPES = frozenset({"USER", "MANAGER", "WORKER_RUN", "IMPORT"})
DECISIONS = frozenset({"APPROVED", "REJECTED"})
HUMAN_DECISIONS = frozenset({"CONFIRM", "APPROVE", "REJECT"})
_CONFIRMABLE = ("EXTRACTED", "CANDIDATE")
_REJECTABLE = ("CANDIDATE", "CONFIRMED")
PROPOSAL_BLOCKED_STATUSES = frozenset({"IN_BASELINE", "REJECTED", "SUPERSEDED"})  # WORKING: no new proposal on a version in these states (ADR-080)


@dataclass(frozen=True)
class NewRequirementVersion:
    statement: str
    author_type: str
    declared_type: str
    rationale: str | None = None
    priority: str | None = None
    acceptance_criteria: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    provenance_refs: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    change_reason: str | None = None
    author_id: UUID | None = None


@dataclass(frozen=True)
class RequirementRow:
    id: UUID
    display_number: int
    current_version_id: UUID | None
    last_version_number: int
    row_version: int


class RequirementRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def resolve_type(self, declared: str) -> tuple[str, str | None]:
        """(registry code, declared text kept only for UNKNOWN). Exact, case-sensitive match: 'fr' is not 'FR' and 'SAFETY' is not the nearest known type."""
        found = (await self._s.execute(text("SELECT code FROM requirements.requirement_types WHERE code = :c AND code <> 'UNKNOWN'"), {"c": declared})).first()
        return (declared, None) if found else ("UNKNOWN", declared)

    async def _next_number(self, org: UUID, prj: UUID) -> int:
        await self._s.execute(text("INSERT INTO platform.display_number_counters (organization_id, project_id, counter_kind) VALUES (:o, :p, 'REQUIREMENT') ON CONFLICT DO NOTHING"), {"o": org, "p": prj})
        row = (await self._s.execute(text("UPDATE platform.display_number_counters SET last_number = last_number + 1 WHERE organization_id = :o AND project_id = :p AND counter_kind = 'REQUIREMENT' RETURNING last_number"),
                                     {"o": org, "p": prj})).one()
        return int(row[0])

    async def _insert_version(self, org: UUID, prj: UUID, requirement_id: UUID, number: int, v: NewRequirementVersion, vid: UUID) -> UUID:
        if v.author_type not in AUTHOR_TYPES:
            raise ValueError(f"author type {v.author_type!r} is not one of {sorted(AUTHOR_TYPES)}")
        rtype, declared_text = await self.resolve_type(v.declared_type)
        await self._s.execute(text(
            "INSERT INTO requirements.requirement_versions (id, organization_id, project_id, requirement_id, version_number, requirement_type, declared_type_text, statement, rationale, "
            "priority, acceptance_criteria, constraints_info, provenance_refs, change_reason, author_type, author_id) VALUES (:id, :o, :p, :rid, :n, :t, :dt, :st, :ra, :pr, "
            "CAST(:ac AS jsonb), CAST(:co AS jsonb), CAST(:pv AS jsonb), :cr, :at, :aid)"),
            {"id": vid, "o": org, "p": prj, "rid": requirement_id, "n": number, "t": rtype, "dt": declared_text, "st": v.statement, "ra": v.rationale, "pr": v.priority,
             "ac": bind_value(list(v.acceptance_criteria), "jsonb"), "co": bind_value(list(v.constraints), "jsonb"), "pv": bind_value(list(v.provenance_refs), "jsonb"),
             "cr": v.change_reason, "at": v.author_type, "aid": v.author_id})
        return vid

    async def create(self, org: UUID, prj: UUID, first: NewRequirementVersion, created_by: UUID | None = None) -> RequirementRow:
        rid, number = new_id(), await self._next_number(org, prj)
        vid = new_id()
        await self._s.execute(text("INSERT INTO requirements.requirements (id, organization_id, project_id, display_number, current_version_id, last_version_number, created_by) VALUES (:id, :o, :p, :n, :v, 1, :by)"),
                              {"id": rid, "o": org, "p": prj, "n": number, "v": vid, "by": created_by})
        await self._insert_version(org, prj, rid, 1, first, vid)
        return RequirementRow(rid, number, vid, 1, 1)

    async def add_version(self, org: UUID, prj: UUID, requirement_id: UUID, expected_version: int, v: NewRequirementVersion, updated_by: UUID | None = None) -> tuple[UUID, int]:
        """New immutable version + pointer switch under a row_version compare-and-swap (stale -> AggregateVersionConflict / 412 at the API)."""
        if not v.change_reason:
            raise ValueError("a new version needs a change reason")
        if v.author_type not in AUTHOR_TYPES:
            raise ValueError(f"author type {v.author_type!r} is not one of {sorted(AUTHOR_TYPES)}")  # before any write
        vid = new_id()  # the pointer moves in the same compare-and-swap; the FK to the version is deferred to COMMIT
        row = (await self._s.execute(text(
            "UPDATE requirements.requirements SET last_version_number = last_version_number + 1, current_version_id = :v, row_version = row_version + 1, updated_by = :by "
            "WHERE id = :id AND row_version = :expected RETURNING last_version_number"), {"id": requirement_id, "expected": expected_version, "by": updated_by, "v": vid})).first()
        if row is None:
            exists = (await self._s.execute(text("SELECT 1 FROM requirements.requirements WHERE id = :id"), {"id": requirement_id})).first()
            if exists is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            raise AggregateVersionConflict
        number = int(row[0])
        await self._insert_version(org, prj, requirement_id, number, v, vid)
        return vid, number

    async def _transition(self, version_id: UUID, to_status: str, from_statuses: tuple[str, ...], extra: str = "", params: dict[str, Any] | None = None) -> None:
        """Never reports success for a change that did not happen: zero rows -> not found (missing/invisible) or a state conflict."""
        row = (await self._s.execute(text(
            f"UPDATE requirements.requirement_versions SET status = :to{extra} WHERE id = :id AND status = ANY(:from) RETURNING status"),  # noqa: S608 - `extra` is a frozen literal of this module
            {"id": version_id, "to": to_status, "from": list(from_statuses), **(params or {})})).first()
        if row is None:
            current = (await self._s.execute(text("SELECT status FROM requirements.requirement_versions WHERE id = :id"), {"id": version_id})).first()
            if current is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            raise StateConflict

    async def confirm(self, version_id: UUID, confirmed_by: UUID) -> None:
        """A human analyst confirms existence; this is not a business approval."""
        await self._transition(version_id, "CONFIRMED", ("EXTRACTED", "CANDIDATE"), ", confirmed_by = :u, confirmed_at = now()", {"u": confirmed_by})

    async def record_approval(self, org: UUID, prj: UUID, version_id: UUID, approver_user_id: UUID, decision: str, rationale: str | None = None) -> UUID:
        if decision not in DECISIONS:
            raise ValueError(f"decision {decision!r} is not one of {sorted(DECISIONS)}")
        aid = new_id()
        await self._s.execute(text("INSERT INTO governance.approvals (id, organization_id, project_id, requirement_version_id, decision, approver_user_id, rationale) VALUES (:id, :o, :p, :v, :d, :u, :r)"),
                              {"id": aid, "o": org, "p": prj, "v": version_id, "d": decision, "u": approver_user_id, "r": rationale})
        return aid

    async def mark_approved(self, version_id: UUID) -> None:
        """Allowed only after an APPROVED approval of a human user for exactly this version exists (database guard)."""
        await self._transition(version_id, "APPROVED", ("CONFIRMED",))

    async def register(self, org: UUID, prj: UUID, first: NewRequirementVersion, make_spec: Callable[[UUID, UUID, int], EventSpec], created_by: UUID) -> RequirementRow:
        """Requirement + immutable first version (CANDIDATE) + RequirementVersionCreated + outbox. `make_spec(requirement_id, version_id, version_number)`."""
        row = await self.create(org, prj, first, created_by)
        await append_event(self._s, REQUIREMENT_KIND, aggregate_id=row.id, organization_id=org, project_id=prj, operation_id=None, expected_version=row.row_version,
                           spec=make_spec(row.id, row.current_version_id, 1))  # type: ignore[arg-type]  # create() always sets the pointer
        return RequirementRow(row.id, row.display_number, row.current_version_id, 1, row.row_version + 1)

    async def propose_version(self, org: UUID, prj: UUID, requirement_id: UUID, expected_version: int, v: NewRequirementVersion,
                              make_spec: Callable[[UUID, int], EventSpec], updated_by: UUID) -> tuple[UUID, int, int]:
        """New immutable CANDIDATE version, pointer switch, event and outbox in ONE compare-and-swap (one `row_version` step per proposal).
        Returns (version id, version number, new requirement row_version). A stale `expected_version` is the API's 412."""
        if not v.change_reason:
            raise ValueError("a new version needs a change reason")
        if v.author_type not in AUTHOR_TYPES:
            raise ValueError(f"author type {v.author_type!r} is not one of {sorted(AUTHOR_TYPES)}")
        locked = (await self._s.execute(text("SELECT last_version_number, row_version FROM requirements.requirements WHERE id = :id FOR UPDATE"), {"id": requirement_id})).first()
        if locked is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        if int(locked[1]) != expected_version:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The resource was modified; reload and retry.")
        current_status = (await self._s.execute(text("SELECT v.status FROM requirements.requirements r JOIN requirements.requirement_versions v ON v.id = r.current_version_id "
                                                     "WHERE r.id = :id"), {"id": requirement_id})).scalar_one_or_none()
        if current_status in PROPOSAL_BLOCKED_STATUSES:  # a baselined/closed version is changed only through a Change Request (WORKING, ADR-080 / OD-18)
            raise StateConflict
        vid, number = new_id(), int(locked[0]) + 1
        appended = await append_event(self._s, REQUIREMENT_KIND, aggregate_id=requirement_id, organization_id=org, project_id=prj, operation_id=None,
                                      expected_version=expected_version, spec=make_spec(vid, number),
                                      changes={"current_version_id": vid, "last_version_number": number, "updated_by": updated_by})
        await self._insert_version(org, prj, requirement_id, number, v, vid)  # the pointer's FK to the version is deferred to COMMIT
        return vid, number, appended.row_version

    async def decide_version(self, org: UUID, prj: UUID, version_id: UUID, expected_row_version: int, actor: Principal | ServiceIdentity, policy: PolicyDecision,
                             decision: str, make_spec: Callable[[UUID, int, UUID], EventSpec], rationale: str | None = None) -> UUID:
        """One human decision on the exact CURRENT version of a requirement: confirm, approve or reject.

        Only an authenticated human with an ALLOW decision may call it (Worker, Manager and service identities are refused). The requirement row is locked,
        its `row_version` must equal the caller's ETag, and the version must still be the current one: a newer proposal makes every older decision stale.
        The approval fact, the status change, the aggregate event and the Outbox record share the caller's transaction. Neither the author nor the confirmer can approve
        the version (a fail-closed minimum; the full separation-of-duties policy is OD-14). Returns the approval id, or the version id for a
        confirmation, which creates no approval fact. `make_spec(version_id, version_number, human_id)`."""
        if decision not in HUMAN_DECISIONS:
            raise ValueError(f"decision {decision!r} is not one of {sorted(HUMAN_DECISIONS)}")
        human = require_human_approver(actor, policy)
        row = (await self._s.execute(text(
            "SELECT v.requirement_id, v.version_number, v.status, v.author_type, v.author_id, r.current_version_id, r.row_version, v.confirmed_by "
            "FROM requirements.requirement_versions v JOIN requirements.requirements r ON r.id = v.requirement_id "
            "WHERE v.id = :v AND v.organization_id = :o AND v.project_id = :p FOR UPDATE OF r"), {"v": version_id, "o": org, "p": prj})).first()
        if row is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        requirement_id, number, status, author_type, author_id, current_id, row_version, confirmer = row
        if int(row_version) != expected_row_version:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The resource was modified; reload and retry.")
        if current_id != version_id:
            raise StateConflict  # a newer version exists: this one can no longer be decided
        allowed_from: tuple[str, ...] = _CONFIRMABLE if decision == "CONFIRM" else ("CONFIRMED",) if decision == "APPROVE" else _REJECTABLE
        if status not in allowed_from:
            raise StateConflict
        if decision == "APPROVE" and (author_type == "USER" and author_id == human or confirmer == human):
            raise ProblemError(ErrorCode.ACCESS_DENIED, "A different approver is required.")
        result = version_id
        if decision == "CONFIRM":
            await self.confirm(version_id, human)
        elif decision == "APPROVE":
            result = await self.record_approval(org, prj, version_id, human, "APPROVED", rationale)
            await self.mark_approved(version_id)
        else:
            result = await self.record_approval(org, prj, version_id, human, "REJECTED", rationale)
            await self._transition(version_id, "REJECTED", _REJECTABLE)
        await append_event(self._s, REQUIREMENT_KIND, aggregate_id=requirement_id, organization_id=org, project_id=prj, operation_id=None,
                           expected_version=expected_row_version, spec=make_spec(version_id, int(number), human))
        return result

    async def current_type(self, requirement_id: UUID) -> str | None:
        """The declared type of the current version (UNKNOWN keeps its declared text); None when the requirement is not visible."""
        row = (await self._s.execute(text(
            "SELECT v.requirement_type, v.declared_type_text FROM requirements.requirements r JOIN requirements.requirement_versions v ON v.id = r.current_version_id WHERE r.id = :i"),
            {"i": requirement_id})).first()
        return None if row is None else str(row[1] or row[0])
