"""A pre-run QA obligation is separate from a Review and actual QA execution."""

from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from ai_res.application.plan_acceptance_policy import AcceptanceVerificationMethod, PlanAcceptanceBinding, PlanAcceptancePolicy
from ai_res.llm.budget import Budget
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.platform.problems import ErrorCode, ProblemError

from .conftest import run_audit, seed_worker_definition_version
from .test_plan_worker_grant_policy import _policy_fixture
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres


class SyntheticReviewMechanism:
    """Only confirms test composition; this is not a product QA scheduler."""
    version = "review-v1"

    def supports(self, config):
        return config.mechanism_version == self.version


async def _scenario(world, engine_for, *, source_is_qa=False, expected_output=None, definition_version_id=None, qa_definition_version_id=None, **plan_options):  # noqa: F811
    from ai_res.application.plan_verification_plan import PlanVerificationConfig
    options = {}
    if definition_version_id is not None:
        options["definition_version_id"] = definition_version_id
    if source_is_qa:
        with world.connect() as connection:
            options["definition_version_id"] = seed_worker_definition_version(
                connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object", "required": ["outcome"]},
            )
    engine, _, run, context, model, decision, _ = await _policy_fixture(world, engine_for, expected_output=expected_output, **options, **plan_options)
    with world.connect() as connection:
        qa_definition = qa_definition_version_id or seed_worker_definition_version(
            connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object", "required": ["outcome"]},
        )
        actor, = connection.execute("SELECT id FROM iam.users ORDER BY id LIMIT 1").fetchone()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        qa_context = await ContextRepository(uow.session).save(context.manifest, actor, package_id=None, expected_version=None)
        snapshot = await uow.session.scalar(text("SELECT snapshot FROM work.plan_versions WHERE id=:id"), {"id": UUID(decision["planVersionId"])})
    item = PlanSnapshot.model_validate(snapshot).items[0]
    binding = PlanAcceptanceBinding(
        UUID(decision["planVersionId"]), decision["planHash"], item.id, canonical_hash(list(item.acceptance_criteria)),
        (AcceptanceVerificationMethod.INDEPENDENT_QA,) * len(item.acceptance_criteria),
    )
    acceptance = PlanAcceptancePolicy("acceptance-v1", (binding,)).resolve(
        plan_version_id=binding.plan_version_id, plan_hash=binding.plan_hash, item=item,
    )
    assert acceptance is not None
    config = PlanVerificationConfig(
        policy_version="verification-v1", qa_definition_version_id=qa_definition, qa_context_version_id=qa_context.version_id,
        model_profile_id=model, classification="INTERNAL", egress_policy="EXTERNAL", budget_profile_version="qa-budget-v1",
        budget=Budget(max_total_tokens=5000, max_cost=Decimal("0.5"), currency="USD"), mechanism_version="review-v1",
    )
    return engine, run, context, acceptance, config


async def _record(engine, run, acceptance, config):
    from ai_res.application.plan_verification_plan import record_plan_verification_plan
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        return await record_plan_verification_plan(uow.session, worker_run_id=run.id, acceptance=acceptance, config=config, correlation_id=uuid4())


async def _load(engine, run, acceptance, config, mechanism=None):
    from ai_res.application.plan_verification_plan import load_plan_verification_plan
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        return await load_plan_verification_plan(uow.session, worker_run_id=run.id, acceptance=acceptance, config=config, mechanism=mechanism)


async def test_absent_or_unconfigured_qa_plan_never_proves_risk_ready(world, engine_for):  # noqa: F811
    engine, run, _, acceptance, config = await _scenario(world, engine_for)
    assert not (await _load(engine, run, acceptance, config, SyntheticReviewMechanism())).ready
    plan = await _record(engine, run, acceptance, config)
    assert plan.id is not None
    assert not (await _load(engine, run, acceptance, config)).ready
    ready = await _load(engine, run, acceptance, config, SyntheticReviewMechanism())
    assert ready.ready and ready.risk_tier == "UNKNOWN" and ready.independent_qa_required
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_results").fetchone() == (0,)


async def test_verification_obligation_replay_is_exact_and_does_not_duplicate_audit(world, engine_for):  # noqa: F811
    engine, run, _, acceptance, config = await _scenario(world, engine_for)
    first = await _record(engine, run, acceptance, config)
    assert await _record(engine, run, acceptance, config) == first
    with pytest.raises(ProblemError) as conflict:
        await _record(engine, run, acceptance, replace(config, mechanism_version="different"))
    assert conflict.value.code is ErrorCode.VERSION_CONFLICT
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_verification_plans").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_VERIFICATION_PLANNED'").fetchone() == (1,)


@pytest.mark.parametrize("invalid", ["same_context", "wrong_role", "missing_context", "missing_definition", "deprecated_model"])
async def test_plan_requires_distinct_live_qa_resources(world, engine_for, invalid):  # noqa: F811
    engine, run, context, acceptance, config = await _scenario(world, engine_for)
    if invalid == "same_context":
        config = replace(config, qa_context_version_id=context.version_id)
    elif invalid == "wrong_role":
        config = replace(config, qa_definition_version_id=run.worker_definition_version_id)
    elif invalid == "missing_context":
        config = replace(config, qa_context_version_id=uuid4())
    elif invalid == "missing_definition":
        config = replace(config, qa_definition_version_id=uuid4())
    else:
        with world.connect() as connection:
            connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s", (config.model_profile_id,))
    with pytest.raises(ProblemError):
        await _record(engine, run, acceptance, config)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_verification_plans").fetchone() == (0,)


async def test_independent_qa_can_reuse_the_qa_definition_in_a_new_context(world, engine_for):  # noqa: F811
    engine, run, context, acceptance, config = await _scenario(world, engine_for, source_is_qa=True)
    assert config.qa_definition_version_id == run.worker_definition_version_id
    assert config.qa_context_version_id != context.version_id
    plan = await _record(engine, run, acceptance, config)
    assert plan.worker_run_id == run.id
    assert (await _load(engine, run, acceptance, config, SyntheticReviewMechanism())).ready


async def test_plan_reader_rechecks_definition_and_tenant_scope(world, engine_for):  # noqa: F811
    from ai_res.application.plan_verification_plan import load_plan_verification_plan
    engine, run, _, acceptance, config = await _scenario(world, engine_for)
    await _record(engine, run, acceptance, config)
    with world.connect() as connection:
        connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (config.qa_definition_version_id,))
    assert not (await _load(engine, run, acceptance, config, SyntheticReviewMechanism())).ready
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert not (await load_plan_verification_plan(
            uow.session, worker_run_id=run.id, acceptance=acceptance, config=config, mechanism=SyntheticReviewMechanism(),
        )).ready
    with world.connect() as connection:
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


async def test_verification_obligation_rolls_back_if_audit_cannot_be_recorded(world, engine_for, monkeypatch):  # noqa: F811
    engine, run, _, acceptance, config = await _scenario(world, engine_for)
    original = SqlAuditWriter.write

    async def fail_plan_audit(self, record):
        if record.action == "WORKER_VERIFICATION_PLANNED":
            raise RuntimeError("synthetic plan audit unavailable")
        return await original(self, record)

    monkeypatch.setattr(SqlAuditWriter, "write", fail_plan_audit)
    with pytest.raises(RuntimeError, match="synthetic plan audit unavailable"):
        await _record(engine, run, acceptance, config)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_verification_plans").fetchone() == (0,)
