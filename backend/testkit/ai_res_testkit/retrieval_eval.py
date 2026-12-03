"""Deterministic scoring of sanitized lexical retrieval fixtures."""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from math import log2
from uuid import UUID

from ai_res.modules.sources.lexical_retrieval import LexicalHit

type Citation = tuple[UUID, UUID, int, int, str]


@dataclass(frozen=True, slots=True)
class LexicalEvaluation:
    precision_at_k: float
    recall_at_k: float
    reciprocal_rank: float
    ndcg_at_k: float
    citation_correctness: float
    stale_rate: float


def evaluate_lexical_hits(
    hits: Sequence[LexicalHit], *, authorized_sources: Set[UUID], citations: Mapping[UUID, Citation], relevant: Set[UUID], k: int,
) -> LexicalEvaluation:
    """Compare exact citations against a binary-relevance fixture, without quality thresholds."""
    if k < 1 or not relevant <= citations.keys():
        raise ValueError("Invalid retrieval evaluation fixture.")
    if any(hit.source_id not in authorized_sources for hit in hits):
        raise ValueError("Unauthorized retrieval result.")

    ranks: list[int] = []
    cited: set[UUID] = set()
    correct = stale = 0
    top_hits = hits[:k]
    for rank, hit in enumerate(top_hits, start=1):
        actual = (hit.source_id, hit.source_version_id, hit.start_offset, hit.end_offset, hit.fragment_sha256)
        if citations.get(hit.fragment_id) == actual:
            correct += 1
            if hit.fragment_id in relevant and hit.fragment_id not in cited:
                ranks.append(rank)
                cited.add(hit.fragment_id)
        stale += hit.source_is_stale

    dcg = sum(1 / log2(rank + 1) for rank in ranks)
    ideal_dcg = sum(1 / log2(rank + 1) for rank in range(1, min(k, len(relevant)) + 1))
    return LexicalEvaluation(
        precision_at_k=len(ranks) / k,
        recall_at_k=len(ranks) / len(relevant) if relevant else 0.0,
        reciprocal_rank=1 / ranks[0] if ranks else 0.0,
        ndcg_at_k=dcg / ideal_dcg if ideal_dcg else 0.0,
        citation_correctness=correct / len(top_hits) if top_hits else 0.0,
        stale_rate=stale / len(top_hits) if top_hits else 0.0,
    )
