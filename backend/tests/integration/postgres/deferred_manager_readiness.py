"""Late-bound Manager readiness authorities for the native scenario.

The Platform listener is created before its Plan, Definition and Context exist,
so these test-only proxies stand in until the real controls are bound. Unbound
they answer exactly as a missing resource, so every caller stays fail-closed.
"""

from typing import Any

from ai_res.application.manager_readiness_control import ManagerReadinessControl
from ai_res.application.manager_readiness_input import ManagerReadinessInputControl
from ai_res.application.manager_worker_review_control import ManagerWorkerReviewControl
from ai_res.platform.problems import ErrorCode, ProblemError


def _unbound() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Readiness input unavailable.")


class _Deferred[T]:
    def __init__(self) -> None:
        self._target: T | None = None

    def bind(self, target: T) -> None:
        if self._target is not None:
            raise ValueError("Deferred readiness authority is already bound.")
        self._target = target

    def _bound(self) -> T:
        if self._target is None:
            raise _unbound()
        return self._target


class DeferredReadinessInput(_Deferred[ManagerReadinessInputControl]):
    async def read(self, *args: Any) -> dict[str, Any]:
        return await self._bound().read(*args)

    async def authorize(self, *args: Any) -> Any:
        return await self._bound().authorize(*args)

    async def revalidate(self, *args: Any) -> Any:
        return await self._bound().revalidate(*args)

    async def ensure_matches_decision(self, *args: Any) -> Any:
        return await self._bound().ensure_matches_decision(*args)


class DeferredReadiness(_Deferred[ManagerReadinessControl]):
    async def record(self, *args: Any, **kwargs: Any) -> Any:
        return await self._bound().record(*args, **kwargs)


class DeferredWorkerReview(_Deferred[ManagerWorkerReviewControl]):
    async def execute(self, *args: Any) -> dict[str, Any]:
        return await self._bound().execute(*args)
