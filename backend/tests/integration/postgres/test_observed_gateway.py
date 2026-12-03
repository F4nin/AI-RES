"""Product port -> real PG admission; HTTP/approvals are synthetic fixtures only."""
import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.llm.adapters.bifrost import BifrostTransport
from ai_res.llm.budget import Budget, InMemoryBudgetLedger
from ai_res.llm.errors import ModelProfileNotApproved
from ai_res.llm.gateway import GovernedLLMGateway
from ai_res.llm.observed_identity import IdentityObservation
from ai_res.llm.registry import ModelRegistry, ProfileStatus
from ai_res.llm.types import LLMLimits, LLMRequest, Message, Role, StreamEnd
from ai_res.modules.model_registry.gateway_admission import ModelRegistryAdmission
from ai_res.modules.model_registry.repository import load_model_registry

from .test_model_admission import api_engine, counts, expected_for, guard, install_generation
from .test_model_registry import add_profile, approve

pytestmark = pytest.mark.postgres
__all__ = ["api_engine"]


def payload(expected, *, stream=False, fingerprint=None, reference="synthetic-response"):
    return {"id": reference, "model": expected.identity.response_model_id,
            "system_fingerprint": fingerprint or expected.identity.fingerprint.value,
            "extra_fields": {"routing_info": {"provider": "deepseek", "model": "deepseek-flash"}},
            "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
            "choices": [{"index": 0, "finish_reason": "stop",
                         **({"delta": {"content": "synthetic-output"}} if stream else {"message": {"content": "synthetic-output"}})}]}


async def compose(pg, engine, adapter, *, authorize=None, versions=None):
    # Create immutable synthetic profile fields correctly from the start.
    with pg.connect() as c:
        profile_id = add_profile(c, key="product-observed", provider="deepseek", provider_model_id="deepseek-flash",
                                 identity_mode="FLASH_OBSERVED", pinned_model_version=None,
                                 capabilities=["CHAT", "STREAMING"], retry_class="NONE")
        approve(c, profile_id)
    expected = expected_for(profile_id)
    install_generation(pg, expected)
    async with UnitOfWork(create_session_factory(engine)) as uow:
        registry = await load_model_registry(uow.session)
    p = registry.get(expected.managed_versions.profile_id)

    async def allow(profile, request):
        return True  # TEST ONLY, real caller authority is injected separately

    ledger = InMemoryBudgetLedger()
    ledger.establish("synthetic-budget", Budget(max_total_tokens=10000))
    admission = ModelRegistryAdmission(guard(engine), authorize=authorize or allow,
                                       managed_versions=versions or (lambda p, r: expected.managed_versions))
    gw = GovernedLLMGateway(registry=lambda: registry, transport=adapter, ledger=ledger, admission=admission)
    req = LLMRequest(request_id="product-observed-1", model_profile_id=p.id, purpose="TEST",
                     messages=(Message(Role.USER, "synthetic-input"),), budget_scope="synthetic-budget",
                     data_classification="INTERNAL", limits=LLMLimits(64, 2))
    return expected, gw, req


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("exact", [False, True])
async def test_real_admission_commits_before_dispatch_and_finalizes_before_publication(migrated, api_engine, stream, exact):
    expected = None

    def handle(request):
        assert counts(migrated) == (1, 2 if exact else 1)
        with migrated.connect() as c:
            assert c.execute("SELECT status,dispatch_phase FROM platform.model_admission_calls").fetchone() == (
                "IN_FLIGHT", "CLAIMED" if exact else "LEGACY",
            )
        data = payload(expected, stream=stream)
        if stream:
            return httpx.Response(200, content=("data: " + json.dumps(data) + "\n\ndata: [DONE]\n\n").encode(),
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=data)

    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(handle)) as adapter:
        expected, gw, req = await compose(migrated, api_engine, adapter)
        req = replace(req, require_exact_profile=exact)
        if stream:
            chunks = []
            async for chunk in gw.stream_chat(replace(req, stream=True)):
                assert counts(migrated) == (1, 3 if exact else 2)
                chunks.append(chunk)
            identity = chunks[-1].identity
            assert isinstance(chunks[-1], StreamEnd)
        else:
            identity = (await gw.chat(req)).identity
    assert isinstance(identity.observation, IdentityObservation)
    with migrated.connect() as c:
        assert c.execute("SELECT status FROM platform.model_admission_calls").fetchone() == ("VALIDATED",)
        assert c.execute("SELECT writer_role FROM platform.model_admission_audit WHERE event_type='VALIDATED'").fetchall() == [("ai_res_api",)]


async def test_exact_profile_refusal_after_admission_closes_the_prepared_receipt(migrated, api_engine, monkeypatch):
    sent = []
    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(lambda request: sent.append(request))) as adapter:
        _, gateway, request = await compose(migrated, api_engine, adapter)
        ledger = gateway._ledger
        assert isinstance(ledger, InMemoryBudgetLedger)
        selected = gateway._registry().get(request.model_profile_id)
        assert selected is not None and gateway._admission is not None
        original_begin = gateway._admission.begin

        async def begin_then_refresh(profile, model_request):
            admitted = await original_begin(profile, model_request)
            retired = replace(selected, status=ProfileStatus.RETIRED)
            monkeypatch.setattr(gateway, "_registry", lambda: ModelRegistry([retired]))
            return admitted

        monkeypatch.setattr(gateway._admission, "begin", begin_then_refresh)
        with pytest.raises(ModelProfileNotApproved):
            await gateway.chat(replace(request, require_exact_profile=True))
    assert sent == [] and ledger.usage("synthetic-budget") == (0, 0) and counts(migrated) == (1, 2)
    with migrated.connect() as c:
        assert c.execute("SELECT status,observed_sha256 FROM platform.model_admission_calls").fetchone() == ("NOT_DISPATCHED", None)
        assert c.execute("SELECT blocked FROM platform.model_admission_controls").fetchone() == (False,)


@pytest.mark.parametrize("failure", ["lost-ack", "registry-change"])
async def test_exact_dispatch_refusal_after_claim_keeps_uncertain_receipt(migrated, api_engine, monkeypatch, failure):
    sent = []
    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(lambda r: sent.append(r))) as adapter:
        _, gateway, request = await compose(migrated, api_engine, adapter)
        selected = gateway._registry().get(request.model_profile_id)
        ledger = gateway._ledger
        assert isinstance(ledger, InMemoryBudgetLedger) and selected is not None and gateway._admission is not None
        original_claim = gateway._admission.claim_dispatch

        async def claim_then_fail(call):
            await original_claim(call)
            if failure == "lost-ack":
                raise ConnectionError("synthetic claim acknowledgement loss")
            retired = replace(selected, status=ProfileStatus.RETIRED)
            monkeypatch.setattr(gateway, "_registry", lambda: ModelRegistry([retired]))

        monkeypatch.setattr(gateway._admission, "claim_dispatch", claim_then_fail)
        with pytest.raises(ModelProfileNotApproved):
            await gateway.chat(replace(request, require_exact_profile=True))
    assert sent == [] and ledger.usage("synthetic-budget") == (0, 0) and counts(migrated) == (1, 2)
    with migrated.connect() as c:
        assert c.execute("SELECT status,dispatch_phase FROM platform.model_admission_calls").fetchone() == ("IN_FLIGHT", "CLAIMED")
        assert c.execute("SELECT event_type FROM platform.model_admission_audit ORDER BY event_type").fetchall() == [("BEGIN",), ("DISPATCH_CLAIMED",)]


@pytest.mark.parametrize("failure", ["cancel", "lost_commit_reply"])
async def test_exact_failure_before_begin_returns_closes_committed_preparation(migrated, api_engine, monkeypatch, failure):
    sent = []
    committed = asyncio.Event()

    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(lambda request: sent.append(request))) as adapter:
        _, gateway, request = await compose(migrated, api_engine, adapter)
        original_exit = UnitOfWork.__aexit__

        async def pause_after_first_commit(uow, *args):
            await original_exit(uow, *args)
            if not committed.is_set():
                committed.set()
                if failure == "cancel":
                    await asyncio.Event().wait()
                raise SQLAlchemyError("synthetic begin commit acknowledgement loss")

        monkeypatch.setattr(UnitOfWork, "__aexit__", pause_after_first_commit)
        task = asyncio.create_task(gateway.chat(replace(request, require_exact_profile=True)))
        await asyncio.wait_for(committed.wait(), timeout=2)
        if failure == "cancel":
            with migrated.connect() as connection:
                assert connection.execute("SELECT status,dispatch_phase FROM platform.model_admission_calls").fetchone() == ("IN_FLIGHT", "PREPARED")
            task.cancel()
        with pytest.raises(asyncio.CancelledError if failure == "cancel" else ModelProfileNotApproved):
            await task
        assert sent == [] and isinstance(gateway._ledger, InMemoryBudgetLedger)
        probe = await gateway._ledger.reserve(request.budget_scope, tokens=10_000, cost=None, currency=None)
        await gateway._ledger.release(probe)

    with migrated.connect() as connection:
        assert connection.execute("SELECT status,dispatch_phase FROM platform.model_admission_calls").fetchone() == ("NOT_DISPATCHED", "PREPARED")
        assert connection.execute("SELECT event_type FROM platform.model_admission_audit ORDER BY event_type").fetchall() == [
            ("BEGIN",), ("NOT_DISPATCHED",),
        ]


@pytest.mark.parametrize("claim_committed", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_exact_cancellation_resolves_only_owned_prepared_receipt(migrated, api_engine, monkeypatch, claim_committed, stream):
    sent = []
    waiting = asyncio.Event()
    expected = None

    def handle(request):
        sent.append(request)
        return httpx.Response(200, json=payload(expected))

    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True, http_transport=httpx.MockTransport(handle)) as adapter:
        expected, gateway, request = await compose(migrated, api_engine, adapter)
        assert gateway._admission is not None and isinstance(gateway._ledger, InMemoryBudgetLedger)
        original_claim = gateway._admission.claim_dispatch

        async def pause_claim(call):
            if claim_committed:
                await original_claim(call)
            waiting.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(gateway._admission, "claim_dispatch", pause_claim)
        exact = replace(request, require_exact_profile=True, stream=stream)
        task = asyncio.create_task(anext(gateway.stream_chat(exact)) if stream else gateway.chat(exact))
        await asyncio.wait_for(waiting.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert sent == [] and gateway._ledger.usage(request.budget_scope) == (0, 0)
        # The full budget can be held again, proving the cancellation released the original hold.
        probe = await gateway._ledger.reserve(request.budget_scope, tokens=10_000, cost=None, currency=None)
        await gateway._ledger.release(probe)
        with migrated.connect() as connection:
            status = ("IN_FLIGHT", "CLAIMED") if claim_committed else ("NOT_DISPATCHED", "PREPARED")
            event = "DISPATCH_CLAIMED" if claim_committed else "NOT_DISPATCHED"
            assert connection.execute("SELECT status,dispatch_phase FROM platform.model_admission_calls").fetchall() == [status]
            assert connection.execute("SELECT event_type FROM platform.model_admission_audit ORDER BY event_type").fetchall() == [("BEGIN",), (event,)]

        monkeypatch.setattr(gateway._admission, "claim_dispatch", original_claim)
        retry = replace(request, require_exact_profile=True, request_id="product-observed-after-cancel")
        if claim_committed:
            with pytest.raises(ModelProfileNotApproved):
                await gateway.chat(retry)
            assert sent == []
        else:
            assert (await gateway.chat(retry)).output == "synthetic-output"
            assert len(sent) == 1


@pytest.mark.parametrize("change", ["late-drift", "reverse-drift", "reverse-reference"])
async def test_real_stream_inconsistency_blocks_next_dispatch_across_connections(migrated, api_engine, change):
    sent, emitted = [], []
    expected = None

    def handle(request):
        sent.append(request)
        first = payload(expected, stream=True,
                        fingerprint="other-fingerprint" if change == "reverse-drift" else None,
                        reference="other-response" if change == "reverse-reference" else "synthetic-response")
        first["usage"] = None
        first["choices"][0]["finish_reason"] = None
        end = payload(expected, stream=True, fingerprint="other-fingerprint" if change == "late-drift" else None)
        body = "".join("data: " + json.dumps(frame) + "\n\n" for frame in (first, end)) + "data: [DONE]\n\n"
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(handle)) as adapter:
        expected, gw, req = await compose(migrated, api_engine, adapter)
        with pytest.raises(ModelProfileNotApproved):
            async for chunk in gw.stream_chat(replace(req, stream=True)):
                emitted.append(chunk)
        await api_engine.dispose()
        with pytest.raises(ModelProfileNotApproved):
            await gw.chat(replace(req, request_id="product-observed-2"))
    assert len(sent) == 1 and not emitted and counts(migrated) == (1, 2)
    with migrated.connect() as c:
        assert c.execute("SELECT blocked FROM platform.model_admission_controls").fetchone() == (True,)
        assert c.execute("SELECT status,observed_sha256 FROM platform.model_admission_calls").fetchone() == ("BLOCKED", None)


@pytest.mark.parametrize("change", ["revoke", "policy-outage", "generation", "audit-outage", "cancel"])
async def test_real_product_refuses_result_and_preserves_unresolved_receipt(migrated, api_engine, change):
    expected = None
    sent, emitted = [], []
    dispatched = asyncio.Event()
    allowed = True

    async def authorize(profile, request):
        if dispatched.is_set() and change == "policy-outage":
            raise RuntimeError("synthetic-private-policy-error")
        return allowed

    async def handle(request):
        nonlocal allowed
        sent.append(request)
        dispatched.set()
        if change == "revoke":
            allowed = False
        if change == "generation":
            install_generation(migrated, replace(expected, admission_generation=2))
        if change == "audit-outage":
            with migrated.connect() as c:
                c.execute("CREATE FUNCTION platform.fixture_fail_product_audit() RETURNS trigger LANGUAGE plpgsql AS $$ "
                          "BEGIN RAISE EXCEPTION 'synthetic-private-audit-error'; END $$")
                c.execute("CREATE TRIGGER fixture_fail_product_audit BEFORE INSERT ON platform.model_admission_audit "
                          "FOR EACH ROW EXECUTE FUNCTION platform.fixture_fail_product_audit()")
        if change == "cancel":
            await asyncio.Event().wait()
        return httpx.Response(200, json=payload(expected))

    async with BifrostTransport(virtual_key="synthetic-vk", allow_observed=True,
                               http_transport=httpx.MockTransport(handle)) as adapter:
        expected, gw, req = await compose(migrated, api_engine, adapter, authorize=authorize)
        task = asyncio.create_task(gw.chat(req))
        await dispatched.wait()
        if change == "cancel":
            task.cancel()
        with pytest.raises(asyncio.CancelledError if change == "cancel" else ModelProfileNotApproved):
            emitted.append(await task)
        allowed = True
        await api_engine.dispose()
        with pytest.raises(ModelProfileNotApproved):
            await gw.chat(replace(req, request_id="product-observed-2"))
    assert len(sent) == 1 and not emitted and counts(migrated) == (1, 1)
    with migrated.connect() as c:
        assert c.execute("SELECT status FROM platform.model_admission_calls").fetchone() == ("IN_FLIGHT",)
