from dataclasses import replace
from uuid import uuid4

import pytest

from ai_res.modules.sources.lexical_retrieval import LexicalHit
from ai_res_testkit.retrieval_eval import evaluate_lexical_hits


def make_hit(*, stale: bool = False) -> LexicalHit:
    return LexicalHit(
        source_id=uuid4(), source_version_id=uuid4(), generation_id=uuid4(), fragment_id=uuid4(),
        start_offset=0, end_offset=3, fragment_sha256="0" * 64, parser_version="p1", index_profile="test",
        source_is_stale=stale, policy_version="test", score=1.0, content="abc",
    )


def test_rank_metrics_use_exact_citations_and_ignore_duplicates_for_gain() -> None:
    negative, positive, missed = make_hit(), make_hit(stale=True), make_hit()
    hit_list = (negative, positive, positive)
    expected = {hit.fragment_id: (hit.source_id, hit.source_version_id, 0, 3, "0" * 64) for hit in (negative, positive, missed)}
    metrics = evaluate_lexical_hits(
        hit_list, authorized_sources={negative.source_id, positive.source_id, missed.source_id},
        citations=expected, relevant={positive.fragment_id, missed.fragment_id}, k=3,
    )
    assert metrics.precision_at_k == pytest.approx(1 / 3)
    assert metrics.recall_at_k == 0.5
    assert metrics.reciprocal_rank == 0.5
    assert 0 < metrics.ndcg_at_k < 1
    assert metrics.citation_correctness == 1
    assert metrics.stale_rate == pytest.approx(2 / 3)


def test_wrong_locator_is_not_counted_as_relevant() -> None:
    hit = make_hit()
    metrics = evaluate_lexical_hits(
        (replace(hit, start_offset=1),), authorized_sources={hit.source_id},
        citations={hit.fragment_id: (hit.source_id, hit.source_version_id, 0, 3, "0" * 64)}, relevant={hit.fragment_id}, k=1,
    )
    assert (metrics.citation_correctness, metrics.recall_at_k, metrics.ndcg_at_k) == (0.0, 0.0, 0.0)


def test_forbidden_source_fails_even_outside_metric_cutoff() -> None:
    allowed, denied = make_hit(), make_hit()
    with pytest.raises(ValueError, match="Unauthorized retrieval result"):
        evaluate_lexical_hits(
            (allowed, denied), authorized_sources={allowed.source_id},
            citations={allowed.fragment_id: (allowed.source_id, allowed.source_version_id, 0, 3, "0" * 64)},
            relevant={allowed.fragment_id}, k=1,
        )
