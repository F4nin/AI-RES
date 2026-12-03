from types import SimpleNamespace
from typing import cast

import pytest

from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict, assess_readiness


def passing_checks() -> list[CheckResult]:
    return [CheckResult(code, Verdict.PASS) for code in CheckCode]


def test_ready_requires_the_full_registry_and_preserves_registry_order():
    checks = passing_checks()
    assessment = assess_readiness(reversed(checks))
    assert assessment.status == "COMPLETED"
    assert assessment.outcome == "READY"
    assert assessment.checks == tuple(checks)
    assert assessment.blockers == ()


@pytest.mark.parametrize("code", list(CheckCode))
def test_no_registered_check_can_be_omitted(code: CheckCode):
    assessment = assess_readiness(check for check in passing_checks() if check.code != code)
    assert assessment.status == "COMPLETED"
    assert assessment.outcome == "BLOCKED"
    assert assessment.blockers == (code,)
    assert CheckResult(code, Verdict.FAIL) in assessment.checks


@pytest.mark.parametrize("code", list(CheckCode))
def test_each_registered_check_can_block_admission(code: CheckCode):
    checks = [CheckResult(code, Verdict.FAIL) if check.code == code else check for check in passing_checks()]
    assessment = assess_readiness(checks)
    assert assessment.outcome == "BLOCKED"
    assert assessment.blockers == (code,)


def test_not_applicable_is_accepted_only_for_conditional_checks():
    checks = [
        CheckResult(check.code, Verdict.NOT_APPLICABLE)
        if check.code in {CheckCode.SEMANTIC_ASSESSMENT, CheckCode.GRANT, CheckCode.TOOLS}
        else check
        for check in passing_checks()
    ]
    assessment = assess_readiness(checks)
    assert assessment.outcome == "BLOCKED"
    assert assessment.blockers == (CheckCode.GRANT, CheckCode.SEMANTIC_ASSESSMENT)
    assert CheckResult(CheckCode.SEMANTIC_ASSESSMENT, Verdict.NOT_APPLICABLE) in assessment.checks


def test_explicit_not_applicable_result_for_conditional_check_can_pass():
    checks = [
        CheckResult(CheckCode.TOOLS, Verdict.NOT_APPLICABLE)
        if check.code == CheckCode.TOOLS
        else check
        for check in passing_checks()
    ]
    assert assess_readiness(checks).outcome == "READY"


def test_warning_without_an_enforced_limitation_cannot_admit_a_run():
    checks = [CheckResult(CheckCode.TOOLS, Verdict.WARN) if check.code == CheckCode.TOOLS else check for check in passing_checks()]
    assessment = assess_readiness(checks)
    assert assessment.outcome == "BLOCKED"
    assert assessment.blockers == (CheckCode.TOOLS,)


def test_duplicate_check_is_an_evaluator_error_even_if_both_results_pass():
    checks = passing_checks()
    assessment = assess_readiness([*checks, checks[0]])
    assert assessment.status == "EVALUATOR_ERROR"
    assert assessment.outcome is None
    assert assessment.checks == ()


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        SimpleNamespace(code=CheckCode.TASK, verdict=Verdict.PASS),
        CheckResult(cast("CheckCode", "TASK"), Verdict.PASS),
        CheckResult(CheckCode.TASK, cast("Verdict", "PASS")),
    ],
)
def test_malformed_check_fails_closed_without_returning_untrusted_data(invalid: object):
    assessment = assess_readiness([cast("CheckResult", invalid), *passing_checks()[1:]])
    assert assessment.status == "EVALUATOR_ERROR"
    assert assessment.outcome is None
    assert assessment.checks == ()
