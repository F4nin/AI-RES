"""Deterministic readiness decisions over checks performed by trusted Backend services.

A READY decision requires persistence and final revalidation against live
authority before dispatch. Grant issuance and dispatch belong to separate services.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class CheckCode(StrEnum):
    """Version 1 of the implementation registry (DOC-055 §3.3 and DOC-002 §7.1)."""

    TASK = "TASK"
    PLAN = "PLAN"
    WORKER = "WORKER"
    CONTEXT = "CONTEXT"
    SOURCES = "SOURCES"
    COMPLETENESS = "COMPLETENESS"
    RULES = "RULES"
    GRANT = "GRANT"
    TOOLS = "TOOLS"
    OUTPUT = "OUTPUT"
    BUDGET = "BUDGET"
    DEPENDENCIES = "DEPENDENCIES"
    RISK = "RISK"
    SEMANTIC_ASSESSMENT = "SEMANTIC_ASSESSMENT"
    RUNTIME = "RUNTIME"


class Verdict(StrEnum):
    PASS = "PASS"  # noqa: S105 - canonical check result, not a credential
    FAIL = "FAIL"
    WARN = "WARN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


# Only a trusted producer may establish that a conditional check does not
# apply. An absent policy or observation must never produce NOT_APPLICABLE.
_CONDITIONAL = frozenset({CheckCode.PLAN, CheckCode.TOOLS})


@dataclass(frozen=True, slots=True)
class CheckResult:
    code: CheckCode
    verdict: Verdict


@dataclass(frozen=True, slots=True)
class ReadinessAssessment:
    outcome: Literal["READY", "BLOCKED"] | None
    checks: tuple[CheckResult, ...] = ()
    blockers: tuple[CheckCode, ...] = ()

    @property
    def status(self) -> Literal["COMPLETED", "EVALUATOR_ERROR"]:
        return "EVALUATOR_ERROR" if self.outcome is None else "COMPLETED"


def assess_readiness(checks: Iterable[CheckResult]) -> ReadinessAssessment:
    """Aggregate trusted verdicts and return only fixed diagnostic codes.

    Warnings deny admission until the dispatch path can enforce the required
    limitations through the envelope and scoped grants and budgets.
    """
    by_code: dict[CheckCode, CheckResult] = {}
    for result in checks:
        if (
            type(result) is not CheckResult
            or not isinstance(result.code, CheckCode)
            or not isinstance(result.verdict, Verdict)
            or result.code in by_code
        ):
            return ReadinessAssessment(None)
        by_code[result.code] = result

    ordered = tuple(by_code.get(code, CheckResult(code, Verdict.FAIL)) for code in CheckCode)
    blockers = tuple(
        result.code
        for result in ordered
        if result.verdict is not Verdict.PASS
        and not (result.verdict is Verdict.NOT_APPLICABLE and result.code in _CONDITIONAL)
    )
    return ReadinessAssessment("BLOCKED" if blockers else "READY", ordered, blockers)
