# ruff: noqa: E501, S608  -- fixed literal SQL in test helpers
"""S26 slice B: Decision, Assumption and Risk keep their own tables and DOC-051 lifecycles; humans move them, approving edges need the approver right."""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import httpx
import jsonschema
import pytest
import yaml

from .test_write_api import CONTRACTS, World, key

pytestmark = pytest.mark.postgres
OVERLAY = yaml.safe_load((CONTRACTS / "openapi/extensions/typed_objects.yaml").read_text())
REGISTER: dict[str, dict[str, Any]] = {
    "decisions": {"title": "Pick the store", "question": "Which store holds the originals?", "alternatives": [{"label": "MinIO"}, {"label": "Disk", "description": "local"}]},
    "assumptions": {"title": "Volumes stay small", "statement": "Uploads stay below 10 MB."},
    "risks": {"title": "Scanner outage", "riskEvent": "The malware scanner is unavailable."},
    "unknowns": {"title": "Retention period", "informationGap": "How long must audit records be kept?"},
    "hypotheses": {"title": "Chunk size", "statement": "Smaller fragments improve recall."},
}
TABLE = {"decisions": "decisions.decisions", "assumptions": "decisions.assumptions", "risks": "decisions.risks", "unknowns": "decisions.unknowns", "hypotheses": "decisions.hypotheses"}


@pytest.fixture
def w(iam_world: Any, tmp_path: Any) -> World:
    world = World(iam_world, tmp_path)
    world.u["reviewer"] = uuid4()
    with iam_world.pg.connect() as c:
        c.execute("INSERT INTO iam.users (id, organization_id, email, email_normalized, display_name) VALUES (%s,%s,%s,%s,%s)",
                  [world.u["reviewer"], iam_world.org_a, "reviewer@example.com", "reviewer@example.com", "reviewer"])
        c.execute("INSERT INTO project.project_memberships (id, organization_id, project_id, user_id, role_code) VALUES (gen_random_uuid(),%s,%s,%s,'REVIEWER_APPROVER')",
                  [iam_world.org_a, world.p1, world.u["reviewer"]])
    return world


def conforms(body: Any) -> None:
    jsonschema.validate(body, {"$ref": "#/components/schemas/TypedObjectReceipt", "components": OVERLAY["components"]}, format_checker=jsonschema.FormatChecker())


async def register(c: httpx.AsyncClient, project: UUID, plural: str, **over: Any) -> httpx.Response:
    return await c.post(f"/api/v1/projects/{project}/{plural}", json={**REGISTER[plural], **over}, headers=key())


def move(c: httpx.AsyncClient, plural: str, oid: str, etag: str | None, to: str, fields: dict[str, str] | None = None) -> Any:
    body: dict[str, Any] = {"toStatus": to, **({"fields": fields} if fields is not None else {})}
    return c.post(f"/api/v1/{plural}/{oid}/transitions", json=body, headers={**key(), **({"If-Match": etag} if etag else {})})


def status(w: World, plural: str, oid: str) -> str:
    return str(w.rows(f"SELECT status FROM {TABLE[plural]} WHERE id = %s", UUID(oid))[0][0])


async def test_a_decision_walks_its_lifecycle_and_the_reviewer_chooses_the_option(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "decisions")
        oid = reg.json()["id"]
        review = await move(analyst, "decisions", oid, reg.headers["etag"], "UNDER_REVIEW")
        approved = await move(reviewer, "decisions", oid, review.headers["etag"], "APPROVED", {"chosenOption": "MinIO", "rationale": "durable", "reviewTrigger": "volume x10"})
    assert (reg.status_code, review.status_code, approved.status_code) == (201, 201, 201)
    for r in (reg, review, approved):
        conforms(r.json())
    assert [r.json()["status"] for r in (reg, review, approved)] == ["PROPOSED", "UNDER_REVIEW", "APPROVED"]
    assert w.rows("SELECT chosen_option, approver_user_id, created_by, row_version, provenance FROM decisions.decisions WHERE id = %s", UUID(oid)) == [
        ("MinIO", w.u["reviewer"], w.u["analyst"], 3, {"authorType": "USER", "userId": str(w.u["analyst"])})]
    assert sorted(r[0] for r in w.rows("SELECT action FROM audit.audit_events WHERE object_id = %s AND action LIKE 'DECISION_%%'", UUID(oid))) == ["DECISION_REGISTER", "DECISION_TRANSITION", "DECISION_TRANSITION"]


async def test_gates_edges_and_fields_are_enforced(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "decisions")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        skip = await move(reviewer, "decisions", oid, etag, "APPROVED", {"chosenOption": "MinIO", "rationale": "x", "reviewTrigger": "y"})
        review = await move(analyst, "decisions", oid, etag, "UNDER_REVIEW")
        etag = review.headers["etag"]
        incomplete = await move(reviewer, "decisions", oid, etag, "APPROVED", {"chosenOption": "MinIO"})
        forbidden_field = await move(reviewer, "decisions", oid, etag, "APPROVED", {"chosenOption": "MinIO", "rationale": "x", "reviewTrigger": "y", "status": "APPROVED"})
        by_analyst = await move(analyst, "decisions", oid, etag, "APPROVED", {"chosenOption": "MinIO", "rationale": "x", "reviewTrigger": "y"})
    assert (skip.status_code, incomplete.status_code, forbidden_field.status_code, by_analyst.status_code) == (409, 422, 422, 403)
    assert {e["field"] for e in incomplete.json()["errors"]} == {"rationale", "reviewTrigger"}
    assert status(w, "decisions", oid) == "UNDER_REVIEW" and w.rows("SELECT approver_user_id FROM decisions.decisions WHERE id = %s", UUID(oid)) == [(None,)]


async def test_the_creator_cannot_approve_and_roles_are_separate(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer, await w.client("viewer") as viewer:
        reg = await register(analyst, w.p1, "decisions")
        oid = reg.json()["id"]
        review = await move(analyst, "decisions", oid, reg.headers["etag"], "UNDER_REVIEW")
        reviewer_registers, viewer_registers = await register(reviewer, w.p1, "decisions"), await register(viewer, w.p1, "decisions")
        reviewer_manages = await move(reviewer, "decisions", oid, review.headers["etag"], "UNDER_REVIEW")
    with w.iam.pg.connect() as c:
        c.execute("UPDATE project.project_memberships SET role_code = 'REVIEWER_APPROVER', row_version = row_version + 1 WHERE project_id = %s AND user_id = %s", [w.p1, w.u["analyst"]])
    async with await w.client("analyst") as promoted:
        own = await move(promoted, "decisions", oid, review.headers["etag"], "APPROVED", {"chosenOption": "A", "rationale": "r", "reviewTrigger": "t"})
    assert (reviewer_registers.status_code, viewer_registers.status_code, reviewer_manages.status_code, own.status_code) == (403, 403, 403, 403)
    assert status(w, "decisions", oid) == "UNDER_REVIEW"


async def test_an_assumption_needs_its_verification_before_it_goes_active(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "assumptions")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        by_analyst = await move(analyst, "assumptions", oid, etag, "ACTIVE", {"consequencesIfWrong": "c", "verificationCriteria": "v", "reviewTrigger": "t"})
        incomplete = await move(reviewer, "assumptions", oid, etag, "ACTIVE", {"consequencesIfWrong": "c"})
        active = await move(reviewer, "assumptions", oid, etag, "ACTIVE", {"consequencesIfWrong": "c", "verificationCriteria": "v", "reviewTrigger": "t"})
        closed_early = await move(analyst, "assumptions", oid, active.headers["etag"], "CLOSED")
        validating = await move(analyst, "assumptions", oid, active.headers["etag"], "UNDER_VALIDATION")
        validated = await move(analyst, "assumptions", oid, validating.headers["etag"], "VALIDATED")
    assert (by_analyst.status_code, incomplete.status_code, active.status_code, closed_early.status_code, validating.status_code, validated.status_code) == (403, 422, 201, 409, 201, 201)
    assert status(w, "assumptions", oid) == "VALIDATED", "closing straight from ACTIVE is not an edge of the DOC-051 chain, so it needs an owner decision"


async def test_a_risk_is_assessed_before_mitigation_and_only_a_reviewer_accepts_it(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "risks")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        unassessed = await move(analyst, "risks", oid, etag, "ASSESSED", {"probability": "UNKNOWN", "impact": "HIGH"})
        assessed = await move(analyst, "risks", oid, etag, "ASSESSED", {"probability": "MEDIUM", "impact": "HIGH"})
        planned = await move(analyst, "risks", oid, assessed.headers["etag"], "MITIGATION_PLANNED", {"mitigation": "second scanner"})
        monitoring = await move(analyst, "risks", oid, planned.headers["etag"], "MONITORING")
        triggered = await move(analyst, "risks", oid, monitoring.headers["etag"], "TRIGGERED")
        by_analyst = await move(analyst, "risks", oid, monitoring.headers["etag"], "ACCEPTED", {"residualRisk": "low"})
        no_residual = await move(reviewer, "risks", oid, monitoring.headers["etag"], "ACCEPTED")
        accepted = await move(reviewer, "risks", oid, monitoring.headers["etag"], "ACCEPTED", {"residualRisk": "low"})
        reopened = await move(analyst, "risks", oid, accepted.headers["etag"], "REOPENED")
    assert [r.status_code for r in (unassessed, assessed, planned, monitoring, triggered, by_analyst, no_residual, accepted, reopened)] == [422, 201, 201, 201, 409, 403, 422, 201, 409]
    assert status(w, "risks", oid) == "ACCEPTED"


async def test_stale_missing_foreign_and_replayed_commands(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("outsider") as outsider:
        reg = await register(analyst, w.p1, "risks")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        missing = await move(analyst, "risks", oid, None, "ASSESSED", {"probability": "LOW", "impact": "LOW"})
        hidden = await move(outsider, "risks", oid, etag, "ASSESSED", {"probability": "LOW", "impact": "LOW"})
        unknown = await move(analyst, "risks", str(uuid4()), etag, "ASSESSED", {"probability": "LOW", "impact": "LOW"})
        foreign_project = await register(analyst, w.pb, "risks")
        headers = {**key(), "If-Match": etag}
        body = {"toStatus": "ASSESSED", "fields": {"probability": "LOW", "impact": "LOW"}}
        first = await analyst.post(f"/api/v1/risks/{oid}/transitions", json=body, headers=headers)
        replay = await analyst.post(f"/api/v1/risks/{oid}/transitions", json=body, headers=headers)
        stale = await move(analyst, "risks", oid, etag, "MITIGATION_PLANNED", {"mitigation": "m"})
    assert (missing.status_code, hidden.status_code, unknown.status_code, foreign_project.status_code) == (428, 404, 404, 404)
    assert first.status_code == replay.status_code == 201 and first.json() == replay.json() and stale.status_code == 412
    assert w.rows("SELECT row_version FROM decisions.risks WHERE id = %s", UUID(oid)) == [(2,)]


async def test_parallel_transitions_with_one_etag_produce_one_winner(w: World) -> None:
    async with await w.client("analyst") as analyst:
        reg = await register(analyst, w.p1, "risks")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        results = await asyncio.gather(*[move(analyst, "risks", oid, etag, "ASSESSED", {"probability": "LOW", "impact": "LOW"}) for _ in range(4)])
    assert sorted(r.status_code for r in results) == [201, 412, 412, 412]


async def test_validation_of_registration_bodies(w: World) -> None:
    async with await w.client("analyst") as analyst:
        bad = [await register(analyst, w.p1, "decisions", question=""), await register(analyst, w.p1, "assumptions", status="ACTIVE"),
               await register(analyst, w.p1, "risks", riskEvent="  "), await register(analyst, w.p1, "decisions", title="x" * 241)]
    assert [r.status_code for r in bad] == [422] * 4
    assert w.count("decisions.decisions") == 0 and w.count("decisions.risks") == 0


async def test_values_are_shaped_and_a_later_edge_never_overwrites_the_approval_record(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        risk = await register(analyst, w.p1, "risks")
        etag = risk.headers["etag"]
        shapes = [await move(analyst, "risks", risk.json()["id"], etag, "ASSESSED", {"probability": p, "impact": "HIGH"}) for p in ("high", "HIGH ", "", "Not Assessed")]
        spelled = [await move(analyst, "risks", risk.json()["id"], etag, "ASSESSED", {"probability": "not_assessed", "impact": "HIGH"})]
        snake_key = await move(analyst, "risks", risk.json()["id"], etag, "ASSESSED", {"risk_event": "x", "probability": "LOW", "impact": "LOW"})
        reg = await register(analyst, w.p1, "decisions")
        oid = reg.json()["id"]
        review = await move(analyst, "decisions", oid, reg.headers["etag"], "UNDER_REVIEW")
        approved = await move(reviewer, "decisions", oid, review.headers["etag"], "APPROVED", {"chosenOption": "MinIO", "rationale": "durable", "reviewTrigger": "t"})
        overwrite = await move(reviewer, "decisions", oid, approved.headers["etag"], "REVOKED", {"rationale": ""})
        revoked = await move(reviewer, "decisions", oid, approved.headers["etag"], "REVOKED")
    assert [r.status_code for r in shapes + spelled + [snake_key]] == [422] * 6
    assert approved.status_code == 201 and overwrite.status_code == 422 and revoked.status_code == 201
    assert w.rows("SELECT status, rationale, chosen_option FROM decisions.decisions WHERE id = %s", UUID(oid)) == [("REVOKED", "durable", "MinIO")]


async def test_an_unknown_names_its_closing_condition_and_a_limitation_is_accepted_only_by_a_reviewer(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "unknowns")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        no_condition = await move(analyst, "unknowns", oid, etag, "INVESTIGATING")
        investigating = await move(analyst, "unknowns", oid, etag, "INVESTIGATING", {"closingCondition": "Legal confirms the period"})
        by_analyst = await move(analyst, "unknowns", oid, investigating.headers["etag"], "ACCEPTED_AS_LIMITATION")
        accepted = await move(reviewer, "unknowns", oid, investigating.headers["etag"], "ACCEPTED_AS_LIMITATION")
        reopened = await move(analyst, "unknowns", oid, accepted.headers["etag"], "OPEN")
    assert [r.status_code for r in (reg, no_condition, investigating, by_analyst, accepted, reopened)] == [201, 422, 201, 403, 201, 409]
    assert status(w, "unknowns", oid) == "ACCEPTED_AS_LIMITATION"


async def test_a_hypothesis_needs_a_test_method_and_a_result_and_needs_no_approver(w: World) -> None:
    async with await w.client("analyst") as analyst, await w.client("reviewer") as reviewer:
        reg = await register(analyst, w.p1, "hypotheses")
        oid, etag = reg.json()["id"], reg.headers["etag"]
        no_method = await move(analyst, "hypotheses", oid, etag, "UNDER_TEST")
        under_test = await move(analyst, "hypotheses", oid, etag, "UNDER_TEST", {"testMethod": "A/B on the golden set"})
        no_result = await move(analyst, "hypotheses", oid, under_test.headers["etag"], "SUPPORTED")
        by_reviewer = await move(reviewer, "hypotheses", oid, under_test.headers["etag"], "SUPPORTED", {"result": "recall +4%"})
        supported = await move(analyst, "hypotheses", oid, under_test.headers["etag"], "SUPPORTED", {"result": "recall +4%"})
    assert [r.status_code for r in (no_method, under_test, no_result, by_reviewer, supported)] == [422, 201, 422, 403, 201]
    assert w.rows("SELECT status, result FROM decisions.hypotheses WHERE id = %s", UUID(oid)) == [("SUPPORTED", "recall +4%")]


def read_schema(name: str) -> dict[str, Any]:
    return {"$ref": f"#/components/schemas/{name}", "components": {**OVERLAY["components"], "schemas": {**OVERLAY["components"]["schemas"], "PageInfo": {
        "type": "object", "required": ["hasMore", "nextCursor"], "properties": {"hasMore": {"type": "boolean"}, "nextCursor": {"type": ["string", "null"]}}}}}}


KIND = {"decisions": ("Decision", "DECISION"), "assumptions": ("Assumption", "ASSUMPTION"), "risks": ("Risk", "RISK"),
        "unknowns": ("Unknown", "UNKNOWN"), "hypotheses": ("Hypothesis", "HYPOTHESIS")}


@pytest.mark.parametrize("plural", list(KIND))
async def test_a_typed_object_is_readable_with_the_etag_commands_need_and_foreign_ids_are_one_404(w: World, plural: str) -> None:
    name, kind = KIND[plural]
    async with await w.client("analyst") as analyst, await w.client("viewer") as viewer, await w.client("outsider") as outsider:
        reg = await register(analyst, w.p1, plural)
        oid = reg.json()["id"]
        seen = await viewer.get(f"/api/v1/{plural}/{oid}")
        second = await register(analyst, w.p1, plural, title="Second")
        first_page = await viewer.get(f"/api/v1/projects/{w.p1}/{plural}", params={"limit": 1})
        cursor = first_page.json()["page"]["nextCursor"]
        second_page = await viewer.get(f"/api/v1/projects/{w.p1}/{plural}", params={"limit": 1, "cursor": cursor})
        hidden = [await outsider.get(f"/api/v1/{plural}/{oid}"), await outsider.get(f"/api/v1/projects/{w.p1}/{plural}"), await viewer.get(f"/api/v1/{plural}/{uuid4()}")]
    assert seen.status_code == 200 and seen.headers["etag"] == reg.headers["etag"]
    jsonschema.validate(seen.json(), read_schema(f"{name}Detail"), format_checker=jsonschema.FormatChecker())
    assert seen.json()["kind"] == kind and seen.json()["projectId"] == str(w.p1) and seen.json()["title"] == REGISTER[plural]["title"]
    pages = [first_page, second_page]
    assert [p.status_code for p in pages] == [200, 200] and [p.json()["page"]["hasMore"] for p in pages] == [True, False]
    for p in pages:
        jsonschema.validate(p.json(), read_schema(f"{name}Page"), format_checker=jsonschema.FormatChecker())
    assert [p.json()["data"][0]["id"] for p in pages] == [oid, second.json()["id"]]
    assert [h.status_code for h in hidden] == [404, 404, 404]
    bodies = [{k: v for k, v in h.json().items() if k not in ("requestId", "instance", "correlationId")} for h in hidden]
    assert bodies[0] == bodies[2]


async def test_a_read_reflects_the_new_status_and_the_etag_of_the_last_transition(w: World) -> None:
    async with await w.client("analyst") as analyst:
        reg = await register(analyst, w.p1, "hypotheses")
        oid = reg.json()["id"]
        moved = await move(analyst, "hypotheses", oid, reg.headers["etag"], "UNDER_TEST", {"testMethod": "A/B"})
        seen = await analyst.get(f"/api/v1/hypotheses/{oid}")
    assert seen.headers["etag"] == moved.headers["etag"] and seen.json()["status"] == "UNDER_TEST" and seen.json()["testMethod"] == "A/B"
