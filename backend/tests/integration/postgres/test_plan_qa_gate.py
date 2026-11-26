"""Configured QA has its own Gate; source fixture starts after historical admission."""

from dataclasses import replace
from datetime import timedelta

import pytest

from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_primary_gate import evaluate_prepared_primary
from ai_res.db.session import create_session_factory

from .test_plan_primary_producer import _config, _insert_context_rule
from .test_plan_qa_authority import _prepare, _preparer, _resume
from .test_plan_qa_producer import _scenario
from .test_plan_worker_grant_policy import _policy
from .test_repositories import engine_for, world  # noqa: F401
from .test_worker_runtime_readiness import _definition

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("expected_output", ["Independent evidence assessment", None])
async def test_derived_qa_records_its_own_configured_gate(world, engine_for, expected_output):  # noqa: F811
    definition = _definition(world, role="QUALITY_ASSURANCE")
    engine, run, result, _, qa, producer, assignment, _, _ = await _scenario(
        world, engine_for, expected_output=expected_output, qa_definition_version_id=definition,
    )
    _resume(world, run.operation_id)
    prepared = await _prepare(_preparer(engine, qa, producer), run, result, assignment)
    _insert_context_rule(world)
    acceptance = producer._acceptance
    config = replace(
        _config().with_model_profile(qa.model_profile_id), classification=qa.classification, egress_policy=qa.egress_policy,
        budget_profile_version=qa.budget_profile_version, budget=qa.budget, lease_lifetime=timedelta(minutes=2),
        acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=qa,
    )
    evaluated = await evaluate_prepared_primary(
        create_session_factory(engine), _policy(engine), config, prepared, assignment_id=assignment, verification_mechanism=producer,
    )
    assert (evaluated.dispatch is not None) == (expected_output is not None)
    with world.connect() as connection:
        assert connection.execute("SELECT gate_outcome FROM execution.readiness_evaluations WHERE id=%s", (evaluated.evaluation_id,)).fetchone() == (
            "READY" if expected_output is not None else "BLOCKED",
        )
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("RESULT_SUBMITTED",)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE reviewer_worker_run_id=%s",
                                  (prepared.worker_run_id,)).fetchone() == (1,)
        # QA consumes its author's immutable obligation, never creates a QA-of-QA contract.
        assert connection.execute("SELECT count(*) FROM governance.worker_verification_plans WHERE source_worker_run_id=%s",
                                  (prepared.worker_run_id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s",
                                  (prepared.worker_run_id,)).fetchone() == (1 if expected_output is not None else 0,)
