"""The late-bound readiness proxies never grant anything before they are bound."""

from unittest.mock import AsyncMock

import pytest

from ai_res.platform.problems import ErrorCode, ProblemError
from tests.integration.postgres.deferred_manager_readiness import DeferredReadiness, DeferredReadinessInput, DeferredWorkerReview


@pytest.mark.parametrize("call", ["read", "authorize", "revalidate", "ensure_matches_decision"])
async def test_unbound_input_is_hidden(call):
    with pytest.raises(ProblemError) as hidden:
        await getattr(DeferredReadinessInput(), call)(object())
    assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_unbound_decision_is_hidden():
    with pytest.raises(ProblemError) as hidden:
        await DeferredReadiness().record(object(), input_hash=None)
    assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_bound_authority_receives_the_exact_call_and_cannot_be_rebound():
    target = AsyncMock()
    target.read.return_value = {"status": "READY"}
    proxy = DeferredReadinessInput()
    proxy.bind(target)
    assert await proxy.read("credential", "execution") == {"status": "READY"}
    target.read.assert_awaited_once_with("credential", "execution")
    with pytest.raises(ValueError, match="already bound"):
        proxy.bind(AsyncMock())


async def test_unbound_worker_review_is_hidden():
    with pytest.raises(ProblemError) as hidden:
        await DeferredWorkerReview().execute(object(), object(), object())
    assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND
