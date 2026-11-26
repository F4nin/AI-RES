"""Known unavailable QA is a persisted Gate veto, not a lost evaluation."""

from dataclasses import replace
from uuid import uuid4

import pytest

from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy

from .test_plan_primary_producer import _gate_producer, _insert_context_rule
from .test_plan_verification_plan import _scenario
from .test_repositories import ORG_A, PRJ_A, engine_for, world  # noqa: F401

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("unavailable", ["definition", "context"])
async def test_primary_gate_persists_qa_resource_failure(world, engine_for, unavailable):  # noqa: F811
    engine, run, _, acceptance, config = await _scenario(world, engine_for)
    invalid = replace(config, **{"qa_definition_version_id" if unavailable == "definition" else "qa_context_version_id": uuid4()})
    with world.connect() as connection:
        assignment, decision = connection.execute("""
            SELECT assignment_id,id FROM governance.plan_worker_readiness_decisions WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (run.operation_id,)).fetchone()
    producer = _gate_producer(
        engine, config.model_profile_id,
        acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=invalid,
    )
    authority = await producer.prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id, assignment_id=assignment, decision_id=decision,
    )
    _insert_context_rule(world)
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("SELECT gate_outcome FROM execution.readiness_evaluations WHERE id=%s", (evaluated.evaluation_id,)).fetchone() == ("BLOCKED",)
        assert connection.execute("""
            SELECT result FROM execution.readiness_check_results WHERE readiness_evaluation_id=%s AND check_code='RISK'
        """, (evaluated.evaluation_id,)).fetchone() == ("FAIL",)
        assert connection.execute("SELECT count(*) FROM governance.worker_verification_plans").fetchone() == (0,)
