"""A signed native QA attempt must authorize both durable model budget holds."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ai_res.application.assigned_worker_model_budget import AssignedWorkerModelBudgetLedger
from ai_res.application.product_model_budget import PostgresProductModelBudgetLedger, WorkerModelBudgetScope
from ai_res.application.readiness_dispatch import issue_dispatch_lease
from ai_res.application.worker_input_authority import AuthorizedWorkerResume
from ai_res.application.worker_qa_input import build_blind_first_qa_envelope
from ai_res.application.worker_qa_input_delivery import QAInputModelAdmission
from ai_res.application.worker_result_input_scope import WorkerInputForAdmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.errors import BudgetNotEstablished, BudgetUnenforceable
from ai_res.llm.gateway import GatewayPolicy, GovernedLLMGateway, estimate_model_tokens
from ai_res.llm.guard import guard_messages
from ai_res.llm.observed_identity import IdentityObservation
from ai_res.llm.registry import CostRates, ModelProfile, ModelRegistry, ProfileIdentityMode
from ai_res.llm.transport import TransportCall, TransportEmbeddingCall, TransportEmbeddingResult, TransportResult
from ai_res.llm.types import FinishReason, LLMLimits, LLMRequest, Message, Role, StreamChunk, Usage
from ai_res.modules.model_registry.gateway_admission import ModelRegistryAdmission
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.clock import utc_now
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import render_independent_qa_prompt
from ai_res.worker_contracts.worker_prompt import render_worker_prompt

from .conftest import Pg
from .test_model_admission import expected_for, guard, install_generation
from .test_model_admission import observed as model_observation
from .test_model_registry import add_profile, approve
from .test_repositories import ORG_A, PRJ_A, engine_for, spec, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import (
    _assigned_qa,
    _AssignedQA,
    _qa_content_for_test,
    _qa_input_request,
    _register_native_qa_attempt,
    _signed_worker_input,
    _start_assigned_qa,
)
from .test_worker_result_service import SCHEMA

pytestmark = pytest.mark.postgres
_DIGEST = b"b" * 32
_ACTUAL_TOKENS = 8
_ACTUAL_COST = Decimal("0.000012")
_Authorize = Callable[[AuthorizedWorkerResume, ModelProfile, LLMRequest], Awaitable[bool]]


async def _allow(attempt: AuthorizedWorkerResume, profile: ModelProfile, request: LLMRequest) -> bool:
    return attempt.existing_result_id is None and profile.id == request.model_profile_id


@dataclass(frozen=True)
class _BudgetScenario:
    api: AsyncEngine
    factory: async_sessionmaker[AsyncSession]
    assigned: _AssignedQA
    attempt: AuthorizedWorkerResume
    admission: QAInputModelAdmission
    request: LLMRequest
    envelope: dict

    @property
    def tokens(self) -> int:
        guarded, _ = guard_messages(self.request.messages)
        return self.request.limits.max_output_tokens + sum(
            estimate_model_tokens(message.content, GatewayPolicy().bytes_per_token_estimate) for message in guarded
        )

    @property
    def cost(self) -> Decimal:
        rates = self.admission.profile.cost_rates
        assert rates is not None
        output = self.request.limits.max_output_tokens
        return rates.cost(self.tokens - output, output)

    def ledger(
        self, *, admission: QAInputModelAdmission | None = None, authorize: _Authorize = _allow,
    ) -> AssignedWorkerModelBudgetLedger:
        return AssignedWorkerModelBudgetLedger(
            self.factory, self.attempt, admission or self.admission, self.request,
            envelope=self.envelope, gateway_policy=GatewayPolicy(), authorize=authorize, policy_timeout_seconds=2,
        )

async def _seed_historical_qa_start(
    session: AsyncSession, assigned: _AssignedQA, contracts: WorkerContracts, *, running: bool,
) -> dict:
    """Write the legacy two-phase projection and the input-scope schema available before 0103."""
    dispatch = assigned.dispatch
    lease = await issue_dispatch_lease(
        session, assigned.lease.evaluation_id, snapshot=assigned.snapshot, checks=assigned.checks,
        manager=assigned.manager, output_contracts=assigned.outputs, lifetime=timedelta(minutes=2),
        authority_expires_at=assigned.expiry,
    )
    assert lease == assigned.lease
    envelope = await build_blind_first_qa_envelope(session, dispatch, assigned.snapshot, contracts)
    await session.execute(text("""
        INSERT INTO execution.worker_result_input_scopes(
            organization_id,project_id,worker_run_id,assignment_id,evaluation_id,context_version_id,evidence,qa_review_id,qa_envelope
        ) VALUES (:org,:project,:run,:assignment,:evaluation,:context,CAST(:evidence AS jsonb),:review,CAST(:envelope AS jsonb))
    """), {"org": ORG_A, "project": PRJ_A, "run": dispatch.worker_run_id, "assignment": dispatch.assignment_id,
           "evaluation": dispatch.readiness_evaluation_id, "context": UUID(envelope["contextPackageVersionId"]),
           "evidence": canonical_json(envelope["inputRefs"]), "review": UUID(envelope["reviewId"]), "envelope": canonical_json(envelope)})
    await session.execute(text("""
        SELECT set_config('app.revalidated_worker_dispatch_lease', :lease, true),
               set_config('app.worker_start_assignment', :assignment, true),
               set_config('app.worker_start_token_digest', :digest, true)
    """), {"lease": str(lease.id), "assignment": str(dispatch.assignment_id), "digest": _DIGEST.hex()})
    runs = WorkerRunRepository(session)
    waiting = await runs.get(dispatch.worker_run_id)
    assert waiting is not None
    await runs.start(waiting, lease.evaluation_id, spec("worker_run.started", data={"readinessEvaluationId": str(lease.evaluation_id)}))
    if running:
        starting = await runs.get(dispatch.worker_run_id)
        assert starting is not None and starting.status == "STARTING"
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
    return envelope


@pytest.fixture
def historical_start() -> str | None:
    return None


@pytest.fixture
async def scenario(
    world: Pg, engine_for: Callable[[str], AsyncEngine], request: pytest.FixtureRequest, historical_start: str | None,  # noqa: F811
) -> _BudgetScenario:
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    observed_fields = {
        "identity_mode": "FLASH_OBSERVED", "provider": "deepseek", "provider_model_id": "deepseek-flash",
        "pinned_model_version": None, "capabilities": ["CHAT"], "retry_class": "NONE",
    } if getattr(request, "param", False) else {}
    with world.connect() as connection:
        model_id = add_profile(
            connection, key="assigned-budget-qa", egress="LOCAL", cost_currency="USD",
            cost_input_per_million=1, cost_output_per_million=2, **observed_fields,
        )
        approve(connection, model_id)
    contracts = WorkerContracts.from_file(SCHEMA)
    assigned = await _assigned_qa(
        world, api, contracts, visible_result_reason=None, model_id=model_id, historical_assignment=historical_start is not None,
    )
    dispatch = assigned.dispatch
    _register_native_qa_attempt(world, assigned, _DIGEST, 1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        registry = await load_model_registry(uow.session)
        if historical_start is None:
            envelope = await _start_assigned_qa(uow.session, assigned, WorkerInputForAdmission(dispatch, contracts), _DIGEST)
        else:
            envelope = await _seed_historical_qa_start(uow.session, assigned, contracts, running=historical_start == "RUNNING")
        run = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
        assert run is not None and run.status == (historical_start or "RUNNING")
        content = await _qa_content_for_test(uow.session, assigned, envelope)
    assert envelope is not None
    profile = registry.resolve(model_id, utc_now())

    authority, issuer, ttl = _signed_worker_input(api, worker)
    command = _qa_input_request(dispatch)
    credential = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=_DIGEST)
    attempt = await authority.authorize(
        command.worker_run_id, credential, command.body, method="POST", path=command.path.encode(), query=b"",
    )
    assert isinstance(attempt, AuthorizedWorkerResume) and attempt.existing_result_id is None
    admission = QAInputModelAdmission(
        grant_scope_hash=assigned.snapshot.grant_set_hash,
        envelope_sha256=sha256(canonical_json(envelope).encode()).hexdigest(),
        profile=profile, purpose="QA_VERIFICATION", classification="INTERNAL", egress_policy="LOCAL",
        budget_profile_version="b1", max_output_tokens=16, timeout_seconds=2,
        expires_at=min(attempt.credential_expires_at, assigned.expiry),
        source_excerpts=content.source_excerpts, content_snapshot_hash=content.snapshot_hash,
    )
    scope = WorkerModelBudgetScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
    system, user, _ = render_independent_qa_prompt(WorkerRunEnvelopeModel.model_validate(envelope), source_excerpts=content.source_excerpts)
    model_request = LLMRequest(
        request_id=str(dispatch.assignment_id), model_profile_id=model_id, purpose=admission.purpose,
        budget_scope=scope.key, data_classification=admission.classification, limits=LLMLimits(16, 2),
        messages=(Message(Role.SYSTEM, system), Message(Role.USER, user)), require_exact_profile=True,
    )
    return _BudgetScenario(api, factory, assigned, attempt, admission, model_request, envelope)


def _reservations(pg: Pg, run: UUID) -> tuple[int, int]:
    with pg.connect() as connection:
        row = connection.execute("""
            SELECT (SELECT count(*) FROM execution.worker_budget_reservations WHERE worker_run_id=%s),
                   (SELECT count(*) FROM execution.product_model_budget_reservations WHERE worker_run_id=%s)
        """, (run, run)).fetchone()
    assert row is not None
    return row


class _ChatTransport:
    conservative_usage_on_error = True

    def __init__(
        self, pg: Pg, run_id: UUID, observation: IdentityObservation | None = None, *, output: str = "Synthetic QA output.",
    ) -> None:
        self._pg = pg
        self._run_id = run_id
        self._observation = observation
        self._output = output
        self.calls: list[TransportCall] = []
        self.holds_on_call: list[tuple[int, int]] = []

    async def complete(self, call: TransportCall) -> TransportResult:
        self.calls.append(call)
        self.holds_on_call.append(_reservations(self._pg, self._run_id))
        return TransportResult(
            output=self._output, finish_reason=FinishReason.STOP, usage=Usage(4, 4), observation=self._observation,
            provider_request_ref=self._observation.provider_request_ref if self._observation is not None else None,
        )

    def stream(self, call: TransportCall) -> AsyncIterator[StreamChunk]:
        raise AssertionError("This fixture only accepts chat completions.")

    async def embed(self, call: TransportEmbeddingCall) -> TransportEmbeddingResult:
        raise AssertionError("This fixture only accepts chat completions.")


async def assert_primary_model_budget(pg, api, authority, issuer, ttl, command, dispatch, digest, envelope, model_id):
    credential = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
    attempt = await authority.authorize(
        command.worker_run_id, credential, command.body, method="POST", path=command.path.encode(), query=b"",
    )
    assert isinstance(attempt, AuthorizedWorkerResume) and attempt.existing_result_id is None
    async with tenant_uow(api) as uow:
        registry = await load_model_registry(uow.session)
    profile = registry.resolve(model_id, utc_now())
    admission = QAInputModelAdmission(
        attempt.grant_scope_hash, sha256(canonical_json(envelope).encode()).hexdigest(), profile, "FIXTURE",
        "INTERNAL", "LOCAL", "b1", 16, 2, attempt.credential_expires_at,
    )
    scope = WorkerModelBudgetScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
    system, user, _ = render_worker_prompt(WorkerRunEnvelopeModel.model_validate(envelope))
    request = LLMRequest(
        request_id=str(dispatch.assignment_id), model_profile_id=model_id, purpose=admission.purpose,
        budget_scope=scope.key, data_classification=admission.classification, limits=LLMLimits(16, 2),
        messages=(Message(Role.SYSTEM, system), Message(Role.USER, user)), require_exact_profile=True,
    )
    factory = create_session_factory(api)

    def ledger(request, admission, envelope):
        return AssignedWorkerModelBudgetLedger(
            factory, attempt, admission, request, envelope=envelope, gateway_policy=GatewayPolicy(),
            authorize=_allow, policy_timeout_seconds=2,
        )

    _, altered_user, _ = render_worker_prompt(WorkerRunEnvelopeModel.model_validate(envelope), source_excerpts=("Fixture excerpt.",))
    with pytest.raises(BudgetNotEstablished, match="saved PRIMARY envelope"):
        ledger(replace(request, messages=(request.messages[0], Message(Role.USER, altered_user))), admission, envelope)

    tampered = envelope | {"goal": "Substituted fixture goal."}
    _, tampered_user, _ = render_worker_prompt(WorkerRunEnvelopeModel.model_validate(tampered))
    tampered_admission = replace(admission, envelope_sha256=sha256(canonical_json(tampered).encode()).hexdigest())
    tampered_request = replace(request, messages=(request.messages[0], Message(Role.USER, tampered_user)))
    transport = _ChatTransport(pg, dispatch.worker_run_id)
    gateway = GovernedLLMGateway(registry=lambda: registry, transport=transport, ledger=ledger(tampered_request, tampered_admission, tampered))
    with pytest.raises(BudgetNotEstablished):
        await gateway.chat(tampered_request)
    assert transport.calls == [] and _reservations(pg, dispatch.worker_run_id) == (0, 0)

    current_ledger = ledger(request, admission, envelope)
    gateway = GovernedLLMGateway(registry=lambda: registry, transport=transport, ledger=current_ledger)
    assert (await gateway.chat(request)).usage == Usage(4, 4)
    assert transport.holds_on_call == [(1, 1)]
    with pg.connect() as connection:
        assert connection.execute("""
            SELECT worker.actual_tokens,worker.actual_cost,product.actual_tokens,product.actual_cost
            FROM execution.product_model_budget_reservations r
            JOIN execution.product_model_budget_settlements product ON product.reservation_id=r.id
            JOIN execution.worker_budget_settlements worker ON worker.reservation_id=r.worker_budget_reservation_id
            WHERE r.worker_run_id=%s
        """, [dispatch.worker_run_id]).fetchall() == [(_ACTUAL_TOKENS, _ACTUAL_COST, _ACTUAL_TOKENS, _ACTUAL_COST)]
    call = transport.calls[0]
    rates = profile.cost_rates
    assert rates is not None
    output_limit = request.limits.max_output_tokens
    input_tokens = sum(estimate_model_tokens(message.content, GatewayPolicy().bytes_per_token_estimate) for message in call.messages)
    hold = await current_ledger.reserve_model_request(
        request, profile, tokens=input_tokens + output_limit, cost=rates.cost(input_tokens, output_limit), currency="USD",
    )
    await current_ledger.release(hold)
    with pytest.raises(BudgetNotEstablished, match="dispatch is unavailable"):
        await current_ledger.verify_model_dispatch(request, profile, hold)


@pytest.mark.parametrize("scenario", [False, True], indirect=True)
async def test_gateway_reserves_before_dispatch_and_settles_both_budgets_from_usage(
    world: Pg, scenario: _BudgetScenario,  # noqa: F811
):
    dispatch = scenario.attempt.dispatch
    profile = scenario.admission.profile
    registry = ModelRegistry([profile])
    admission = None
    observation = None
    if profile.identity_mode is ProfileIdentityMode.FLASH_OBSERVED:
        expected = expected_for(profile.id)
        install_generation(world, expected)
        observation = model_observation(expected, scenario.request.request_id)

        async def allow(selected: ModelProfile, request: LLMRequest) -> bool:
            return (selected, request) == (profile, scenario.request)

        admission = ModelRegistryAdmission(guard(scenario.api), authorize=allow, managed_versions=lambda _p, _r: expected.managed_versions)
    transport = _ChatTransport(world, dispatch.worker_run_id, observation)
    gateway = GovernedLLMGateway(registry=lambda: registry, transport=transport, ledger=scenario.ledger(), admission=admission)

    response = await gateway.chat(scenario.request)

    assert response.identity.model_profile_id == profile.id and response.usage == Usage(4, 4)
    assert response.identity.observation == observation
    assert response.attempts == 1 and not response.fallback_used
    assert transport.holds_on_call == [(1, 1)]
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert (call.profile, call.request_id, call.messages) == (profile, scenario.request.request_id, scenario.request.messages)
    model_input = json.loads(call.messages[1].content)
    assert model_input["sourceExcerpts"] == [json.loads(excerpt) for excerpt in scenario.admission.source_excerpts]
    assert model_input["sourceExcerpts"][0]["content"]["statement"] == "Requirement reviewed independently"
    assert "Author result text reserved" not in call.messages[1].content
    with world.connect() as connection:
        assert connection.execute("""
            SELECT w.reserved_tokens,w.reserved_cost,p.reserved_tokens,p.reserved_cost,
                   sw.actual_tokens,sw.actual_cost,sp.actual_tokens,sp.actual_cost,sw.released,sp.released
            FROM execution.product_model_budget_reservations p
            JOIN execution.worker_budget_reservations w ON w.id=p.worker_budget_reservation_id
            JOIN execution.worker_budget_settlements sw ON sw.reservation_id=w.id
            JOIN execution.product_model_budget_settlements sp ON sp.reservation_id=p.id
            WHERE w.worker_run_id=%s AND p.worker_grant_id=%s
        """, (dispatch.worker_run_id, dispatch.run_grant_id)).fetchall() == [
            (scenario.tokens, scenario.cost, scenario.tokens, scenario.cost, _ACTUAL_TOKENS, _ACTUAL_COST, _ACTUAL_TOKENS, _ACTUAL_COST, False, False),
        ]


@pytest.mark.parametrize(
    ("scenario", "invalidate"),
    [(False, "replace_receipt"), (False, "revoke_grant"), (False, "deny_policy"), (False, "cancel"),
     (True, "revoke_grant"), (True, "block_profile"), (True, "new_generation")],
    indirect=["scenario"],
)
async def test_gateway_rechecks_model_authority_after_the_hold(
    world: Pg, scenario: _BudgetScenario, invalidate: str,  # noqa: F811
):
    dispatch = scenario.attempt.dispatch
    transport = _ChatTransport(world, dispatch.worker_run_id)
    profile = scenario.admission.profile
    observed = profile.identity_mode is ProfileIdentityMode.FLASH_OBSERVED
    calls = 0
    invalidated = False

    async def allow_observed(selected: ModelProfile, request: LLMRequest) -> bool:
        return (selected, request) == (profile, scenario.request)

    async def authorize(attempt: AuthorizedWorkerResume, profile: ModelProfile, request: LLMRequest) -> bool:
        nonlocal calls, invalidated
        assert (attempt, profile, request) == (scenario.attempt, scenario.admission.profile, scenario.request)
        calls += 1
        if calls == 1:
            assert _reservations(world, dispatch.worker_run_id) == (0, 0)
            return True
        assert _reservations(world, dispatch.worker_run_id) == (1, 1)
        if observed:
            with world.connect() as connection:
                assert connection.execute(
                    "SELECT status,dispatch_phase FROM platform.model_admission_calls WHERE profile_id=%s", (profile.id,),
                ).fetchone() == ("IN_FLIGHT", "CLAIMED")
        if invalidate == "replace_receipt":
            _register_native_qa_attempt(world, scenario.assigned, b"r" * 32, 2)
        elif invalidate == "revoke_grant":
            async with tenant_uow(scenario.api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                assert await uow.session.scalar(text("""
                    UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:grant RETURNING id
                """), {"grant": dispatch.run_grant_id}) == dispatch.run_grant_id
        elif invalidate == "block_profile":
            async with tenant_uow(scenario.api) as uow:
                await uow.session.execute(text("""
                    SELECT pg_advisory_xact_lock(hashtextextended('ai_res.model_profile_lifecycle:' || :profile,0)),
                           set_config('app.model_profile_id',:profile,true)
                """), {"profile": str(profile.id)})
                assert await uow.session.scalar(text("""
                    UPDATE platform.model_admission_controls SET blocked=true WHERE profile_id=:profile RETURNING profile_id
                """), {"profile": profile.id}) == profile.id
        elif invalidate == "new_generation":
            install_generation(world, expected_for(profile.id, generation=2))
        elif invalidate == "cancel":
            invalidated = True
            raise asyncio.CancelledError
        invalidated = True
        return invalidate != "deny_policy"

    admission = None
    if observed:
        expected = expected_for(profile.id)
        install_generation(world, expected)
        admission = ModelRegistryAdmission(
            guard(scenario.api), authorize=allow_observed, managed_versions=lambda _p, _r: expected.managed_versions,
        )
    registry = ModelRegistry([profile])
    gateway = GovernedLLMGateway(
        registry=lambda: registry, transport=transport, ledger=scenario.ledger(authorize=authorize), admission=admission,
    )
    with pytest.raises(asyncio.CancelledError if invalidate == "cancel" else BudgetNotEstablished):
        await gateway.chat(scenario.request)

    assert calls == 2 and invalidated and transport.calls == []
    with world.connect() as connection:
        assert connection.execute("""
            SELECT sw.released,sw.actual_tokens,sw.actual_cost,sp.released,sp.actual_tokens,sp.actual_cost
            FROM execution.product_model_budget_reservations p
            JOIN execution.worker_budget_settlements sw ON sw.reservation_id=p.worker_budget_reservation_id
            JOIN execution.product_model_budget_settlements sp ON sp.reservation_id=p.id
            WHERE p.worker_run_id=%s
        """, (dispatch.worker_run_id,)).fetchall() == [(True, 0, 0, True, 0, 0)]
        if observed:
            assert connection.execute(
                "SELECT status,dispatch_phase FROM platform.model_admission_calls WHERE profile_id=%s", (profile.id,),
            ).fetchone() == ("IN_FLIGHT", "CLAIMED")
            assert connection.execute(
                "SELECT event_type FROM platform.model_admission_audit WHERE profile_id=%s ORDER BY event_type", (profile.id,),
            ).fetchall() == [("BEGIN",), ("DISPATCH_CLAIMED",)]


@pytest.mark.parametrize("scenario", [True], indirect=True)
async def test_observed_reserve_needs_a_live_claim_for_its_request(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    request, profile, ledger = scenario.request, scenario.admission.profile, scenario.ledger()
    expected = expected_for(profile.id)
    install_generation(world, expected)
    hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")

    with pytest.raises(BudgetNotEstablished, match="model dispatch is unavailable"):
        await ledger.verify_model_dispatch(request, profile, hold)
    model_guard = guard(scenario.api)
    other_request_ref = str(uuid4())
    other_ticket = await model_guard.begin(profile.id, expected.managed_versions, request_ref=other_request_ref, track_dispatch=True)
    await model_guard.claim_dispatch(other_ticket)
    with pytest.raises(BudgetNotEstablished, match="model dispatch is unavailable"):
        await ledger.verify_model_dispatch(request, profile, hold)
    await model_guard.finalize(other_ticket, model_observation(expected, other_request_ref))
    ticket = await model_guard.begin(profile.id, expected.managed_versions, request_ref=request.request_id, track_dispatch=True)
    with pytest.raises(BudgetNotEstablished, match="model dispatch is unavailable"):
        await ledger.verify_model_dispatch(request, profile, hold)
    await model_guard.claim_dispatch(ticket)
    await ledger.verify_model_dispatch(request, profile, hold)
    await model_guard.finalize(ticket, model_observation(expected, request.request_id))
    with pytest.raises(BudgetNotEstablished, match="model dispatch is unavailable"):
        await ledger.verify_model_dispatch(request, profile, hold)
    await ledger.release(hold)


@pytest.mark.parametrize("scenario", [True], indirect=True)
async def test_live_observed_claim_cannot_dispatch_after_waiting_past_its_deadline(
    world: Pg, scenario: _BudgetScenario,  # noqa: F811
):
    profile = scenario.admission.profile
    expected = expected_for(profile.id)
    install_generation(world, expected)
    model_guard = guard(scenario.api)
    ticket = await model_guard.begin(profile.id, expected.managed_versions, request_ref=scenario.request.request_id, track_dispatch=True)
    await model_guard.claim_dispatch(ticket)

    deadline = utc_now() + timedelta(seconds=1.5)
    request = replace(scenario.request, limits=LLMLimits(scenario.request.limits.max_output_tokens, 0.1))
    ledger = replace(scenario, request=request).ledger(admission=replace(scenario.admission, expires_at=deadline))
    hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    with world.connect() as connection:
        connection.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", [f"ai_res.worker_budget:{scenario.attempt.dispatch.worker_run_id}"])
        verification = asyncio.create_task(ledger.verify_model_dispatch(request, profile, hold))
        async with asyncio.timeout(1):
            while not connection.execute("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE wait_event='advisory'
                    AND query LIKE '%%matches_assigned_worker_model_dispatch%%')
            """).fetchone()[0]:
                await asyncio.sleep(0.01)
        await asyncio.sleep(max(0, (deadline - utc_now()).total_seconds()) + 0.05)

    with pytest.raises(BudgetNotEstablished, match="model dispatch is unavailable"):
        await verification
    await ledger.release(hold)


async def test_pretransport_recheck_rejects_a_released_pair(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    ledger, request, profile = scenario.ledger(), scenario.request, scenario.admission.profile
    hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    await ledger.verify_model_dispatch(request, profile, hold)
    await ledger.release(hold)
    with pytest.raises(BudgetNotEstablished):
        await ledger.verify_model_dispatch(request, profile, hold)
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (1, 1)


@pytest.mark.parametrize("substitution", ["same_amount_generic_hold", "different_request", "new_activity_attempt"])
async def test_dispatch_requires_the_saved_request_and_attempt_binding(
    world: Pg, scenario: _BudgetScenario, engine_for: Callable[[str], AsyncEngine], substitution: str,  # noqa: F811
):
    ledger, request, profile = scenario.ledger(), scenario.request, scenario.admission.profile
    dispatch = scenario.attempt.dispatch
    if substitution == "same_amount_generic_hold":
        scope = WorkerModelBudgetScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
        generic = PostgresProductModelBudgetLedger(scenario.factory, scope)
        old_hold = await generic.reserve(scope.key, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    else:
        old_hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
        await ledger.verify_model_dispatch(request, profile, old_hold)

    if substitution == "different_request":
        purpose = "QA_ALTERNATE_PURPOSE"
        request = replace(request, purpose=purpose)
        ledger_after_change = replace(scenario, request=request).ledger(admission=replace(scenario.admission, purpose=purpose))
    elif substitution == "new_activity_attempt":
        new_digest = b"r" * 32
        _register_native_qa_attempt(world, scenario.assigned, new_digest, 2)
        worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
        authority, issuer, ttl = _signed_worker_input(scenario.api, worker)
        command = _qa_input_request(dispatch)
        credential = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=new_digest)
        retry = await authority.authorize(command.worker_run_id, credential, command.body, method="POST", path=command.path.encode(), query=b"")
        assert isinstance(retry, AuthorizedWorkerResume)
        ledger_after_change = replace(scenario, attempt=retry).ledger()
    else:
        ledger_after_change = ledger

    with pytest.raises(BudgetNotEstablished):
        await ledger_after_change.verify_model_dispatch(request, profile, old_hold)
    new_hold = await ledger_after_change.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    await ledger_after_change.verify_model_dispatch(request, profile, new_hold)
    assert (old_hold.tokens, old_hold.cost) == (new_hold.tokens, new_hold.cost)
    with world.connect() as connection:
        binding, direct_read, direct_reserve = connection.execute("""
            SELECT (SELECT octet_length(binding_hash) FROM execution.assigned_worker_model_hold_bindings WHERE reservation_id=%s),
                   has_table_privilege('ai_res_api','execution.assigned_worker_model_hold_bindings','SELECT'),
                   has_function_privilege('ai_res_api',
                     'execution.reserve_assigned_worker_model_budget_scope(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,jsonb,uuid,bigint,numeric)',
                     'EXECUTE')
        """, (UUID(int=new_hold.token),)).fetchone()
    assert (binding, direct_read, direct_reserve) == (32, False, False)
    await ledger.release(old_hold)
    await ledger_after_change.release(new_hold)
    assert _reservations(world, dispatch.worker_run_id) == (2, 2)


class TestAssignedBudgetBindingUpgrade:
    @pytest.fixture
    def migrated(self, empty_db: Pg, upgrade: Callable[..., None]) -> Pg:
        upgrade("ccf82de30102")
        return empty_db

    @pytest.fixture
    def historical_start(self, request: pytest.FixtureRequest) -> str:
        return getattr(request, "param", "RUNNING")

    @pytest.mark.parametrize("historical_start", ["STARTING"], indirect=True)
    async def test_gate_admitted_attempt_cannot_reserve_while_starting(
        self, world: Pg, scenario: _BudgetScenario, upgrade: Callable[..., None],  # noqa: F811
    ):
        await scenario.api.dispose()
        upgrade()
        with pytest.raises(BudgetNotEstablished):
            await scenario.ledger().reserve_model_request(
                scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD",
            )
        assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)

    async def test_open_assigned_hold_can_settle_but_cannot_dispatch_after_upgrade(
        self, world: Pg, scenario: _BudgetScenario, upgrade: Callable[..., None],  # noqa: F811
    ):
        ledger, request, profile = scenario.ledger(), scenario.request, scenario.admission.profile
        hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
        await ledger.verify_model_dispatch(request, profile, hold)
        await scenario.api.dispose()
        upgrade()

        with pytest.raises(BudgetNotEstablished):
            await ledger.verify_model_dispatch(request, profile, hold)
        await ledger.settle(hold, tokens=_ACTUAL_TOKENS, cost=_ACTUAL_COST)
        new_hold = await ledger.reserve_model_request(request, profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
        await ledger.verify_model_dispatch(request, profile, new_hold)
        await ledger.release(new_hold)
        with world.connect() as connection:
            assert connection.execute("""
                SELECT p.actual_tokens,p.actual_cost,w.actual_tokens,w.actual_cost
                FROM execution.product_model_budget_settlements p
                JOIN execution.worker_budget_settlements w ON w.reservation_id=p.reservation_id
                WHERE p.reservation_id=%s
            """, (UUID(int=hold.token),)).fetchone() == (_ACTUAL_TOKENS, _ACTUAL_COST, _ACTUAL_TOKENS, _ACTUAL_COST)


@pytest.mark.parametrize("substitution", ["messages", "route_with_same_profile_id"])
async def test_gateway_refuses_substitutions_before_an_assigned_call_or_hold(
    world: Pg, scenario: _BudgetScenario, substitution: str,  # noqa: F811
):
    request, profile = scenario.request, scenario.admission.profile
    if substitution == "messages":
        system, user = request.messages
        altered = user.content[:-1] + " "
        assert len(altered.encode()) == len(user.content.encode())
        request = replace(request, messages=(system, Message(Role.USER, altered)))
    else:
        profile = replace(profile, provider_model_id="substituted-model-route")
    registry = ModelRegistry([profile])
    run_id = scenario.attempt.dispatch.worker_run_id
    transport = _ChatTransport(world, run_id)
    gateway = GovernedLLMGateway(registry=lambda: registry, transport=transport, ledger=scenario.ledger())

    with pytest.raises(BudgetNotEstablished):
        await gateway.chat(request)

    assert transport.calls == []
    assert _reservations(world, run_id) == (0, 0)


@pytest.mark.parametrize("tamper", ["goal", "source_excerpt", "system", "trace"])
async def test_backend_rejects_changed_model_input_before_binding(
    world: Pg, scenario: _BudgetScenario, tamper: str,  # noqa: F811
):
    system, user = scenario.request.messages
    payload = json.loads(user.content)
    if tamper == "goal":
        payload["goal"] = "Evaluate substituted input."
    elif tamper == "source_excerpt":
        payload["sourceExcerpts"] = ["Text outside the saved QA envelope."]
    elif tamper == "system":
        system = Message(Role.SYSTEM, "Use substituted instructions.")
    changed = replace(scenario.request, messages=(system, Message(Role.USER, json.dumps(payload, ensure_ascii=False, sort_keys=True))))
    if tamper == "trace":
        changed = replace(changed, traceparent=f"00-{'a' * 32}-{'b' * 16}-01")
    with pytest.raises(BudgetNotEstablished, match="does not match the saved QA envelope"):
        replace(scenario, request=changed).ledger()
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)


@pytest.mark.parametrize("tamper", ["missing", "hash", "foreign", "secret", "same_ref_altered_text"])
async def test_backend_refuses_content_admission_substitution_before_a_quote(world: Pg, scenario: _BudgetScenario, tamper):  # noqa: F811
    excerpt = json.loads(scenario.admission.source_excerpts[0])
    if tamper == "foreign":
        excerpt["evidenceRef"]["versionId"] = str(uuid4())
    elif tamper in {"secret", "same_ref_altered_text"}:
        excerpt["content"]["statement"] = "ｓｋ-" + "a" * 32 if tamper == "secret" else "Substituted evidence text"
    admission = replace(scenario.admission, source_excerpts=() if tamper == "missing" else (canonical_json(excerpt),))
    if tamper == "hash":
        admission = replace(admission, content_snapshot_hash="f" * 64)
    with pytest.raises(BudgetNotEstablished):
        scenario.ledger(admission=admission)
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)


async def test_quote_contains_content_digest_and_exact_request_digest_without_evidence_text(scenario: _BudgetScenario):
    quote = json.loads(scenario.ledger()._assignment_params["quote"])
    request_body = canonical_json({"purpose": scenario.request.purpose, "traceparent": scenario.request.traceparent,
                                   "messages": [(message.role.value, message.content) for message in scenario.request.messages]})
    assert quote["requestDigest"] == sha256(request_body.encode()).hexdigest()
    assert quote["contentSnapshotHash"] == scenario.admission.content_snapshot_hash
    assert "sourceExcerpts" not in canonical_json(quote) and "Requirement reviewed independently" not in canonical_json(quote)


async def test_signed_running_attempt_holds_and_settles_both_budgets(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    ledger = scenario.ledger()
    scope = scenario.request.budget_scope
    hold = await ledger.reserve_model_request(scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    assert (hold.scope, hold.tokens, hold.cost) == (scope, scenario.tokens, scenario.cost)
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (1, 1)
    await ledger.settle(hold, tokens=_ACTUAL_TOKENS, cost=_ACTUAL_COST)
    await ledger.settle(hold, tokens=_ACTUAL_TOKENS, cost=_ACTUAL_COST)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT w.reserved_tokens,w.reserved_cost,p.reserved_tokens,p.reserved_cost,
                   sw.actual_tokens,sw.actual_cost,sp.actual_tokens,sp.actual_cost,sw.released,sp.released
            FROM execution.product_model_budget_reservations p
            JOIN execution.worker_budget_reservations w ON w.id=p.worker_budget_reservation_id
            JOIN execution.worker_budget_settlements sw ON sw.reservation_id=w.id
            JOIN execution.product_model_budget_settlements sp ON sp.reservation_id=p.id
            WHERE p.id=%s AND w.worker_run_id=%s AND p.worker_grant_id=%s
        """, (UUID(int=hold.token), scenario.attempt.dispatch.worker_run_id, scenario.attempt.dispatch.run_grant_id)).fetchall() == [
            (scenario.tokens, scenario.cost, scenario.tokens, scenario.cost, _ACTUAL_TOKENS, _ACTUAL_COST, _ACTUAL_TOKENS, _ACTUAL_COST, False, False),
        ]


async def test_wrong_scope_cost_or_stale_rates_make_no_reservations(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    ledger = scenario.ledger()
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve_model_request(
            replace(scenario.request, budget_scope="unrelated-budget"), scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD",
        )
    with pytest.raises(BudgetUnenforceable):
        await ledger.reserve_model_request(scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=Decimal(0), currency="USD")
    stale_rates = CostRates(currency="USD", input_per_million=Decimal(1), output_per_million=Decimal(3))
    stale_admission = replace(scenario.admission, profile=replace(scenario.admission.profile, cost_rates=stale_rates))
    stale_cost = stale_rates.cost(scenario.tokens - scenario.request.limits.max_output_tokens, scenario.request.limits.max_output_tokens)
    with pytest.raises(BudgetNotEstablished):
        await scenario.ledger(admission=stale_admission).reserve_model_request(
            scenario.request, stale_admission.profile, tokens=scenario.tokens, cost=stale_cost, currency="USD",
        )
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)


@pytest.mark.parametrize("invalidate", ["replace_receipt", "revoke_grant"])
async def test_lost_authority_blocks_new_holds_and_preserves_previous_settlement(
    world: Pg, scenario: _BudgetScenario, invalidate: str,  # noqa: F811
):
    ledger = scenario.ledger()
    hold = await ledger.reserve_model_request(scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    dispatch = scenario.attempt.dispatch
    if invalidate == "replace_receipt":
        _register_native_qa_attempt(world, scenario.assigned, b"r" * 32, 2)
    else:
        async with tenant_uow(scenario.api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            assert await uow.session.scalar(text("""
                UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:grant RETURNING id
            """), {"grant": dispatch.run_grant_id}) == dispatch.run_grant_id

    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve_model_request(scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    assert _reservations(world, dispatch.worker_run_id) == (1, 1)
    await ledger.settle(hold, tokens=_ACTUAL_TOKENS, cost=_ACTUAL_COST)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT sw.actual_tokens,sw.actual_cost,sp.actual_tokens,sp.actual_cost
            FROM execution.product_model_budget_reservations p
            JOIN execution.worker_budget_settlements sw ON sw.reservation_id=p.worker_budget_reservation_id
            JOIN execution.product_model_budget_settlements sp ON sp.reservation_id=p.id
            WHERE p.id=%s
        """, (UUID(int=hold.token),)).fetchall() == [(_ACTUAL_TOKENS, _ACTUAL_COST, _ACTUAL_TOKENS, _ACTUAL_COST)]


async def test_independent_model_call_policy_can_refuse_without_a_hold(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    checks: list[tuple[AuthorizedWorkerResume, ModelProfile, LLMRequest]] = []

    async def deny(attempt: AuthorizedWorkerResume, profile: ModelProfile, request: LLMRequest) -> bool:
        checks.append((attempt, profile, request))
        return False

    with pytest.raises(BudgetNotEstablished):
        await scenario.ledger(authorize=deny).reserve_model_request(
            scenario.request, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD",
        )
    assert checks == [(scenario.attempt, scenario.admission.profile, scenario.request)]
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)


async def test_reserve_rejects_changed_request_envelope_and_expiry(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    scope = scenario.request.budget_scope
    ledger = scenario.ledger()
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(scope, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    changed = replace(scenario.request, messages=(Message(Role.USER, "Other approved evidence."),))
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve_model_request(changed, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD")
    output = scenario.request.limits.max_output_tokens
    rates = scenario.admission.profile.cost_rates
    assert rates is not None
    with pytest.raises(BudgetUnenforceable):
        await ledger.reserve_model_request(scenario.request, scenario.admission.profile, tokens=output, cost=rates.cost(0, output), currency="USD")
    with pytest.raises(BudgetNotEstablished):
        replace(scenario, attempt=replace(scenario.attempt, credential_expires_at=scenario.attempt.credential_expires_at + timedelta(seconds=1))).ledger()
    with pytest.raises(BudgetNotEstablished):
        scenario.ledger(admission=replace(scenario.admission, envelope_sha256="a" * 64))
    with pytest.raises(BudgetNotEstablished, match="model input is unavailable"):
        replace(scenario, envelope=scenario.envelope | {"goal": float("nan")}).ledger()
    impostor = scenario.envelope | {"goal": "Other content."}
    forged = replace(scenario.admission, envelope_sha256=sha256(canonical_json(impostor).encode()).hexdigest())
    system, user, _ = render_independent_qa_prompt(WorkerRunEnvelopeModel.model_validate(impostor), source_excerpts=scenario.admission.source_excerpts)
    altered = replace(
        scenario, envelope=impostor, request=replace(scenario.request, messages=(Message(Role.SYSTEM, system), Message(Role.USER, user))),
    )
    altered_ledger = altered.ledger(admission=forged)
    with pytest.raises(BudgetNotEstablished):
        await altered_ledger.reserve_model_request(
            altered.request, scenario.admission.profile, tokens=altered.tokens, cost=altered.cost, currency="USD",
        )
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)


async def test_quote_expiring_at_monthly_lock_rolls_back_both_holds(world: Pg, scenario: _BudgetScenario):  # noqa: F811
    deadline = utc_now() + timedelta(seconds=1.5)
    revised = replace(scenario.request, limits=LLMLimits(scenario.request.limits.max_output_tokens, 0.1))
    ledger = replace(scenario, request=revised).ledger(admission=replace(scenario.admission, expires_at=deadline))
    with world.connect() as c:
        c.execute("SELECT pg_advisory_lock(hashtextextended('ai_res.product_model_budget',0))")
        task = asyncio.create_task(ledger.reserve_model_request(
            revised, scenario.admission.profile, tokens=scenario.tokens, cost=scenario.cost, currency="USD",
        ))
        async with asyncio.timeout(1):
            while not c.execute("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE wait_event='advisory'
                    AND query LIKE '%%reserve_assigned_worker_model_budget%%')
            """).fetchone()[0]:
                await asyncio.sleep(0.01)
        await asyncio.sleep(max(0, (deadline - utc_now()).total_seconds()) + 0.05)
    with pytest.raises(BudgetUnenforceable):
        await task
    assert _reservations(world, scenario.attempt.dispatch.worker_run_id) == (0, 0)
