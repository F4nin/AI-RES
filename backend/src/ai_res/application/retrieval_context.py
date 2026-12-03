"""Compose S28's internal lexical context path with source-owned readers."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resolvers
from ai_res.modules.context.retrieval_evidence import LexicalContextEvidence
from ai_res.modules.context.service import ContextApplicationService
from ai_res.modules.iam.sessions import AuthenticatedSession
from ai_res.modules.idempotency.service import IdempotencyService
from ai_res.modules.sources.fragment_metadata import SourceFragmentMetadataReader
from ai_res.modules.sources.lexical_retrieval import LexicalRetrieval
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.source_fragment_metadata import SourceFragmentMetadata
from ai_res.policy.enforcer import PolicyEnforcer


def retrieval_context_service(
    factory: async_sessionmaker[AsyncSession], enforcer: PolicyEnforcer, idempotency: IdempotencyService,
) -> ContextApplicationService:
    return ContextApplicationService(factory, enforcer, idempotency, context_resolvers, fragments=SourceFragmentMetadataReader)


async def select_lexical_evidence(
    retrieval: LexicalRetrieval, actor: AuthenticatedSession, project: UUID, source_id: UUID, query: str, *, limit: int,
) -> LexicalContextEvidence:
    """Capture an authorized selection for a later seal command with a stable idempotency input."""
    hits = await retrieval.search(actor, project, source_id, query, limit=limit)
    if not hits:
        raise ProblemError(ErrorCode.OPERATION_NOT_READY, "No lexical fragments matched the context selection.")
    fragments = tuple(SourceFragmentMetadata(
        hit.source_id, hit.source_version_id, hit.generation_id, hit.fragment_id, hit.start_offset, hit.end_offset,
        hit.fragment_sha256, hit.parser_version, hit.index_profile,
    ) for hit in hits)
    return LexicalContextEvidence.capture(query, limit=limit, fragments=fragments, policy_version=hits[0].policy_version)
