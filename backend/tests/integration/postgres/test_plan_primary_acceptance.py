"""Exact acceptance methods feed the persisted Gate and its Worker input."""

from dataclasses import replace
from uuid import UUID

import pytest

from ai_res.application.plan_acceptance_policy import AcceptanceVerificationMethod, PlanAcceptanceBinding, PlanAcceptancePolicy
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.db.session import create_session_factory
from ai_res.modules.rules.types import canonical_hash

from .test_plan_primary_producer import _insert_context_rule, _prepare_for_gate
from .test_plan_worker_grant_policy import _policy
from .test_repositories import engine_for, world  # noqa: F401

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("expected_output", [None, " ", "Evidence-backed analysis"])
async def test_primary_output_requires_exact_criterion_methods(world, engine_for, expected_output):  # noqa: F811
    engine, _, _, _, decision, assignment, original, authority = await _prepare_for_gate(world, engine_for, expected_output=expected_output)
    _insert_context_rule(world)
    binding = PlanAcceptanceBinding(
        UUID(decision["planVersionId"]), decision["planHash"], UUID(decision["planItemId"]), canonical_hash(["Evidence"]),
        (AcceptanceVerificationMethod.INDEPENDENT_QA,),
    )
    config = replace(original._config, acceptance_policy=PlanAcceptancePolicy("acceptance-v1", (binding,)))
    producer = PlanPrimaryProducer(create_session_factory(engine), _policy(engine), config)
    first = await producer.evaluate(authority, assignment_id=assignment)
    assert first.dispatch is None  # Output methods do not prove Risk/QA availability.
    with world.connect() as connection:
        result, details = connection.execute("""
            SELECT result,details FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='OUTPUT'
        """, (first.evaluation_id,)).fetchone()
        first_hash, = connection.execute("SELECT snapshot_hash FROM execution.readiness_evaluations WHERE id=%s", (first.evaluation_id,)).fetchone()
    assert result == ("PASS" if expected_output and expected_output.strip() else "FAIL")
    assert details["verificationMethods"] == {f'{decision["planItemId"]}:1': "INDEPENDENT_QA"}
    different = PlanAcceptancePolicy("acceptance-v2", (replace(binding, methods=(AcceptanceVerificationMethod.MANAGER_REVIEW,)),))
    producer = PlanPrimaryProducer(create_session_factory(engine), _policy(engine), replace(config, acceptance_policy=different))
    retried = await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=first.evaluation_id)
    with world.connect() as connection:
        second_hash, = connection.execute("SELECT snapshot_hash FROM execution.readiness_evaluations WHERE id=%s", (retried.evaluation_id,)).fetchone()
        assert first_hash != second_hash
        assert connection.execute("""
            SELECT details->'verificationMethods' FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='OUTPUT'
        """, (retried.evaluation_id,)).fetchone() == ({f'{decision["planItemId"]}:1': "MANAGER_REVIEW"},)
