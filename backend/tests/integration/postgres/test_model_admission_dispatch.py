"""Tracked dispatch receipts and their audit under the real PostgreSQL API role."""

import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege, IntegrityConstraintViolation
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_res.db.engine import create_runtime_engine
from ai_res.modules.model_registry.admission import AdmissionDenied, AdmissionTicket, AdmissionUnavailable
from ai_res.platform.config import load_settings

from .conftest import Pg
from .test_model_admission import api_engine as api_engine
from .test_model_admission import counts, guard, observed, seed

pytestmark = pytest.mark.postgres


def _receipt(pg: Pg, ticket: AdmissionTicket) -> tuple[str, str, bool, bool]:
    with pg.connect() as conn:
        row = conn.execute(
            """SELECT status,dispatch_phase,finalized_at IS NOT NULL,observed_sha256 IS NOT NULL
               FROM platform.model_admission_calls WHERE id=%s""",
            [ticket.call_id],
        ).fetchone()
    assert row is not None
    return row


def _history(pg: Pg, ticket: AdmissionTicket) -> list[tuple[str, str]]:
    with pg.connect() as conn:
        return conn.execute(
            """SELECT event_type,reason_code FROM platform.model_admission_audit
               WHERE call_id=%s ORDER BY event_type""",
            [ticket.call_id],
        ).fetchall()


def _assert_unblocked(pg: Pg, ticket: AdmissionTicket) -> None:
    with pg.connect() as conn:
        assert conn.execute(
            "SELECT blocked FROM platform.model_admission_controls WHERE profile_id=%s", [ticket.profile_id],
        ).fetchone() == (False,)


async def test_abort_is_exact_idempotent_and_keeps_profile_unblocked(migrated: Pg, api_engine: AsyncEngine):
    versions = seed(migrated).managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "PREPARED", False, False)

    for wrong in (replace(ticket, call_id=uuid4()), replace(ticket, request_ref="forged"),
                  replace(ticket, expected_sha256="f" * 64)):
        with pytest.raises(AdmissionDenied):
            await service.claim_dispatch(wrong)
        with pytest.raises(AdmissionDenied):
            await service.abort_before_dispatch(wrong)
    assert counts(migrated) == (1, 1)
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "PREPARED", False, False)

    await service.abort_before_dispatch(ticket)
    await service.abort_before_dispatch(ticket)
    with pytest.raises(AdmissionDenied):
        await service.abort_before_dispatch(replace(ticket, request_ref="forged"))
    with pytest.raises(AdmissionDenied):
        await service.claim_dispatch(ticket)
    assert _receipt(migrated, ticket) == ("NOT_DISPATCHED", "PREPARED", True, False)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED"), ("NOT_DISPATCHED", "PREFLIGHT_REFUSED")]
    _assert_unblocked(migrated, ticket)

    with pytest.raises(AdmissionDenied) as reused:
        await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    assert reused.value.code == "CALL_UNRESOLVED_OR_REUSED"
    assert counts(migrated) == (1, 2)
    next_ticket = await service.begin(versions.profile_id, versions, request_ref="call-2", track_dispatch=True)
    assert next_ticket.call_id != ticket.call_id
    assert next_ticket.call_sequence == ticket.call_sequence + 1
    assert _receipt(migrated, next_ticket) == ("IN_FLIGHT", "PREPARED", False, False)


async def test_dispatch_audit_guard_rejects_raw_updates_and_contradictory_events(migrated: Pg, api_engine: AsyncEngine):
    expected = seed(migrated)
    versions = expected.managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    scoped = "SELECT set_config('app.model_profile_id',%s,true)"
    audit = "INSERT INTO platform.model_admission_audit(id,profile_id,call_id,event_type,reason_code) VALUES(%s,%s,%s,%s,%s)"
    for event, reason, error in (
        ("NOT_DISPATCHED", "PREFLIGHT_REFUSED", InsufficientPrivilege), ("VALIDATED", "MATCH", IntegrityConstraintViolation),
    ):
        with migrated.connect("ai_res_api") as c, pytest.raises(error), c.transaction():
            c.execute(scoped, [str(ticket.profile_id)])
            c.execute(audit, [uuid4(), ticket.profile_id, ticket.call_id, event, reason])
    await service.claim_dispatch(ticket)
    with migrated.connect("ai_res_api") as c, pytest.raises(IntegrityConstraintViolation, match="requires matching audit"), c.transaction():
        c.execute(scoped, [str(ticket.profile_id)])
        c.execute("""UPDATE platform.model_admission_calls SET status='BLOCKED',finalized_at=clock_timestamp() WHERE id=%s""", [ticket.call_id])
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "CLAIMED", False, False)
    with migrated.connect() as c:
        assert c.execute("SELECT writer_role FROM platform.model_admission_audit WHERE event_type='DISPATCH_CLAIMED'").fetchone() == ("ai_res_api",)


async def test_abort_after_profile_block_preserves_generation_and_block(migrated: Pg, api_engine: AsyncEngine):
    versions = seed(migrated).managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    with migrated.connect() as c:
        c.execute("UPDATE platform.model_admission_controls SET blocked=true WHERE profile_id=%s", [ticket.profile_id])
    with pytest.raises(AdmissionDenied):
        await service.claim_dispatch(ticket)
    await service.abort_before_dispatch(ticket)
    assert _receipt(migrated, ticket) == ("NOT_DISPATCHED", "PREPARED", True, False)
    with migrated.connect() as c:
        assert c.execute("SELECT blocked,current_generation,call_sequence FROM platform.model_admission_controls WHERE profile_id=%s",
                         [ticket.profile_id]).fetchone() == (True, ticket.generation, ticket.call_sequence)


@pytest.mark.parametrize("claim", [False, True])
async def test_dispatch_transition_rolls_back_on_audit_failure(migrated: Pg, api_engine: AsyncEngine, claim):
    versions = seed(migrated).managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    with migrated.connect() as c:
        c.execute("""CREATE FUNCTION platform.fail_dispatch_test() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'synthetic audit failure'; END $$""")
        c.execute("""CREATE TRIGGER fixture_fail_dispatch_audit BEFORE INSERT ON platform.model_admission_audit
            FOR EACH ROW WHEN (NEW.event_type<>'BEGIN') EXECUTE FUNCTION platform.fail_dispatch_test()""")
    with pytest.raises(AdmissionUnavailable):
        await (service.claim_dispatch(ticket) if claim else service.abort_before_dispatch(ticket))
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "PREPARED", False, False)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED")]


async def test_upgrade_from_0098_keeps_old_pending_receipt_non_abortable(empty_db: Pg, upgrade, tmp_path):
    upgrade("5c44e7810098")
    expected = seed(empty_db)
    versions = expected.managed_versions
    password_file = tmp_path / "api_pw"
    password_file.write_text(empty_db.passwords["ai_res_api"])
    engine = create_runtime_engine(load_settings({
        "AI_RES_ENVIRONMENT": "test", "AI_RES_DB_HOST": empty_db.host, "AI_RES_DB_PORT": str(empty_db.port),
        "AI_RES_DB_USER": "ai_res_api", "AI_RES_DB_PASSWORD_FILE": str(password_file), "AI_RES_DB_SSLMODE": "disable",
    }))
    try:
        service = guard(engine)
        ticket = await service.begin(versions.profile_id, versions, request_ref="call-1")
        upgrade()
        assert _receipt(empty_db, ticket) == ("IN_FLIGHT", "LEGACY", False, False)
        with pytest.raises(AdmissionDenied):
            await service.abort_before_dispatch(ticket)
        with pytest.raises(AdmissionDenied):
            await service.begin(versions.profile_id, versions, request_ref="new-call", track_dispatch=True)
        assert _history(empty_db, ticket) == [("BEGIN", "RESERVED")]
        await service.finalize(ticket, observed(expected))
        assert _receipt(empty_db, ticket) == ("VALIDATED", "LEGACY", True, True)
    finally:
        await engine.dispose()

async def test_claim_is_one_shot_and_required_to_finalize_tracked_call(
    migrated: Pg, api_engine: AsyncEngine,
):
    expected = seed(migrated)
    versions = expected.managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    with pytest.raises(AdmissionDenied):
        await service.finalize(ticket, observed(expected))
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "PREPARED", False, False)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED")]

    await service.claim_dispatch(ticket)
    with pytest.raises(AdmissionDenied):
        await service.claim_dispatch(ticket)
    with pytest.raises(AdmissionDenied):
        await service.abort_before_dispatch(ticket)
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "CLAIMED", False, False)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED"), ("DISPATCH_CLAIMED", "DISPATCH_CLAIMED")]

    await service.finalize(ticket, observed(expected))
    assert _receipt(migrated, ticket) == ("VALIDATED", "CLAIMED", True, True)
    assert _history(migrated, ticket) == [
        ("BEGIN", "RESERVED"), ("DISPATCH_CLAIMED", "DISPATCH_CLAIMED"), ("VALIDATED", "MATCH"),
    ]
    _assert_unblocked(migrated, ticket)


async def test_legacy_calls_keep_existing_finalization_without_dispatch_transitions(
    migrated: Pg, api_engine: AsyncEngine,
):
    expected = seed(migrated)
    versions = expected.managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1")
    with pytest.raises(AdmissionDenied):
        await service.claim_dispatch(ticket)
    with pytest.raises(AdmissionDenied):
        await service.abort_before_dispatch(ticket)
    assert _receipt(migrated, ticket) == ("IN_FLIGHT", "LEGACY", False, False)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED")]

    await service.finalize(ticket, observed(expected))
    assert _receipt(migrated, ticket) == ("VALIDATED", "LEGACY", True, True)
    assert _history(migrated, ticket) == [("BEGIN", "RESERVED"), ("VALIDATED", "MATCH")]


async def test_concurrent_claim_and_abort_serialize_to_one_durable_outcome(
    migrated: Pg, api_engine: AsyncEngine,
):
    versions = seed(migrated).managed_versions
    service = guard(api_engine)
    ticket = await service.begin(versions.profile_id, versions, request_ref="call-1", track_dispatch=True)
    claim, abort = await asyncio.gather(
        service.claim_dispatch(ticket),
        service.abort_before_dispatch(ticket),
        return_exceptions=True,
    )
    if isinstance(claim, AdmissionDenied):
        assert not isinstance(abort, BaseException)
        assert _receipt(migrated, ticket) == ("NOT_DISPATCHED", "PREPARED", True, False)
        assert _history(migrated, ticket) == [("BEGIN", "RESERVED"), ("NOT_DISPATCHED", "PREFLIGHT_REFUSED")]
    else:
        assert not isinstance(claim, BaseException)
        assert isinstance(abort, AdmissionDenied)
        assert _receipt(migrated, ticket) == ("IN_FLIGHT", "CLAIMED", False, False)
        assert _history(migrated, ticket) == [("BEGIN", "RESERVED"), ("DISPATCH_CLAIMED", "DISPATCH_CLAIMED")]
    _assert_unblocked(migrated, ticket)
