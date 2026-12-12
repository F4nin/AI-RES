"""S28 internal lexical retrieval within one authorized Source."""

from dataclasses import dataclass, field, replace
from typing import Literal
from uuid import UUID

from opentelemetry import metrics, trace
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.authority import lock_authenticated_session
from ai_res.modules.iam.sessions import AuthenticatedSession
from ai_res.modules.sources.ingestion import MAX_LEXICAL_FRAGMENT_CHARS
from ai_res.modules.sources.lexical_index import LexicalIndexRepository
from ai_res.platform.ports import Effect, PolicyRequest
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.policy.enforcer import PolicyEnforcer

_tracer = trace.get_tracer("ai_res.sources")
_searches = metrics.get_meter("ai_res.sources").create_counter("ai_res.source.lexical.searches", description="Lexical search outcomes")


@dataclass(frozen=True, slots=True)
class RetrievalLimits:
    max_query_chars: int
    max_results: int

    def __post_init__(self) -> None:
        if not 1 <= self.max_query_chars <= MAX_LEXICAL_FRAGMENT_CHARS or self.max_results < 1:
            raise ValueError("Invalid lexical retrieval limits.")


@dataclass(frozen=True, slots=True)
class LexicalHit:
    source_id: UUID
    source_version_id: UUID
    generation_id: UUID
    fragment_id: UUID
    start_offset: int
    end_offset: int
    fragment_sha256: str
    parser_version: str
    index_profile: str
    source_is_stale: bool
    policy_version: str
    score: float
    content: str = field(repr=False)
    content_trust: Literal["UNTRUSTED_SOURCE"] = field(default="UNTRUSTED_SOURCE", init=False)


class LexicalRetrieval:
    """Search one exact source for a server-authenticated human session."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], enforcer: PolicyEnforcer, limits: RetrievalLimits) -> None:
        self._factory, self._policy, self._limits = factory, enforcer, limits

    async def search(self, actor: AuthenticatedSession, project_id: UUID, source_id: UUID, query: str, *, limit: int) -> tuple[LexicalHit, ...]:
        if (not isinstance(query, str) or len(query) > self._limits.max_query_chars or not query.strip() or "\0" in query
                or type(limit) is not int or not 1 <= limit <= self._limits.max_results):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid lexical query or result limit.")
        try:
            query.encode("utf-8")
        except UnicodeEncodeError:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid lexical query or result limit.") from None

        with _tracer.start_as_current_span("sources.lexical_search", record_exception=False, set_status_on_exception=False) as span:
            outcome = "error"
            try:
                hits = await self._search(actor, project_id, source_id, query, limit)
                if hits is None:
                    raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
                outcome = "matched" if hits else "empty"
                return hits
            finally:
                span.set_attribute("outcome", outcome)
                _searches.add(1, {"outcome": outcome})

    async def _search(self, actor: AuthenticatedSession, project_id: UUID, source_id: UUID, query: str, limit: int) -> tuple[LexicalHit, ...] | None:
        org = actor.organization_id
        project_request = PolicyRequest(
            actor_id=str(actor.user_id), organization_id=str(org), project_id=str(project_id),
            action="project.read", resource_type="PROJECT", resource_id=str(project_id),
            attributes={"actor_type": "USER", "mfa_verified": actor.mfa_verified_at is not None},
        )
        await self._policy.decide(project_request, conceal=True)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(org, project_id)
            session = uow.session
            await self._policy.lock_subject_grants(session, actor.user_id, org, project_id)
            mfa = await lock_authenticated_session(session, actor)
            locked_request = replace(project_request, attributes={"actor_type": "USER", "mfa_verified": mfa})
            project_decision = await self._policy.evaluate_in_session(locked_request, session=session)
            if project_decision.effect is not Effect.ALLOW:
                return None
            params = {"org": org, "project": project_id, "source": source_id}
            source = (await session.execute(text("""
                SELECT current_version_id FROM sources.sources
                WHERE organization_id=:org AND project_id=:project AND id=:source AND status='ACTIVE'
                FOR SHARE
            """), params)).one_or_none()
            decision = await self._policy.evaluate_in_session(
                replace(locked_request, action="source.read", resource_type="SOURCE", resource_id=str(source_id)), session=session,
            )
            if source is None or decision.effect is not Effect.ALLOW:
                return None

            generation = await LexicalIndexRepository(session).latest_generation(org, project_id, source_id)
            if generation is None:
                return ()
            try:
                rows = (await session.execute(text("""
                    WITH search_terms AS (
                        SELECT pg_catalog.plainto_tsquery('pg_catalog.simple'::regconfig, :query) AS terms
                    )
                    SELECT f.id, f.source_version_id, f.start_offset, f.end_offset, f.checksum_sha256, f.content,
                           e.parser_version, e.pipeline_version, pg_catalog.ts_rank_cd(f.search_vector, q.terms) AS score
                    FROM sources.source_fragments AS f
                    JOIN sources.source_versions AS v
                      ON (v.organization_id, v.project_id, v.id) = (f.organization_id, f.project_id, f.source_version_id)
                    JOIN knowledge.extraction_records AS e
                      ON (e.organization_id, e.project_id, e.source_version_id, e.id) =
                         (f.organization_id, f.project_id, f.source_version_id, f.extraction_record_id)
                    CROSS JOIN search_terms AS q
                    WHERE f.organization_id=:org AND f.project_id=:project AND v.source_id=:source
                      AND f.extraction_record_id=:generation AND f.search_vector @@ q.terms
                    ORDER BY score DESC, f.ordinal, f.id
                    LIMIT :limit
                """), {**params, "generation": generation, "query": query, "limit": limit})).all()
            except DBAPIError:
                raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Lexical search failed.") from None
            return tuple(LexicalHit(
                source_id=source_id, source_version_id=row.source_version_id, generation_id=generation, fragment_id=row.id,
                start_offset=row.start_offset, end_offset=row.end_offset, fragment_sha256=bytes(row.checksum_sha256).hex(),
                parser_version=row.parser_version, index_profile=row.pipeline_version,
                source_is_stale=row.source_version_id != source.current_version_id, policy_version=decision.policy_version,
                score=row.score, content=row.content,
            ) for row in rows)
