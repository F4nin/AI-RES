"""Processing failures stay local to one QA submission."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from ai_res.application import worker_review_consumer as module


async def test_timed_out_review_does_not_hold_the_page_cursor(monkeypatch):
    first, second, lookahead = uuid4(), uuid4(), uuid4()
    results = MagicMock()
    results.all.return_value = [first, second, lookahead]
    uow = MagicMock()
    uow.return_value.__aenter__.return_value = SimpleNamespace(
        with_tenant=AsyncMock(), session=SimpleNamespace(scalars=AsyncMock(return_value=results)),
    )
    record = AsyncMock(side_effect=[TimeoutError, object()])
    monkeypatch.setattr(module, "UnitOfWork", uow)
    monkeypatch.setattr(module, "record_submitted_qa_review", record)

    cursor = await module.process_worker_review_page(
        MagicMock(), uuid4(), uuid4(), namespace="fixture", after=None, page_size=2, timeout_seconds=1,
    )

    assert [call.args[1] for call in record.await_args_list] == [first, second]
    assert cursor == second
