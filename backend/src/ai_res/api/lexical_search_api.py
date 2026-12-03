"""Browser API for the WORKING exact-source lexical search contract."""

from asyncio import timeout
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ai_res.api.identity import IdentityServices
from ai_res.modules.iam.sessions import AuthenticatedSession
from ai_res.modules.sources.ingestion import MAX_LEXICAL_FRAGMENT_CHARS
from ai_res.modules.sources.lexical_retrieval import LexicalHit, LexicalRetrieval, RetrievalLimits
from ai_res.platform.boundary import read_bounded_body
from ai_res.platform.problems import ErrorCode, ProblemError

_LIMITS = RetrievalLimits(max_query_chars=MAX_LEXICAL_FRAGMENT_CHARS, max_results=100)
# One code point may use a pair of six-byte JSON Unicode escapes.
_MAX_SEARCH_BODY_BYTES = _LIMITS.max_query_chars * 12 + 256
_BODY_READ_TIMEOUT_SECONDS = 10


class LexicalSearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=_LIMITS.max_query_chars)
    limit: int = Field(ge=1, le=_LIMITS.max_results)

    @field_validator("limit", mode="before")
    @classmethod
    def integral_json_number(cls, value: object) -> object:
        # JSON Schema's integer type includes integral JSON numbers like 1.0.
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value


def _hit_dto(hit: LexicalHit) -> dict[str, Any]:
    return {
        "sourceId": str(hit.source_id), "sourceVersionId": str(hit.source_version_id),
        "generationId": str(hit.generation_id), "fragmentId": str(hit.fragment_id),
        "startOffset": hit.start_offset, "endOffset": hit.end_offset, "fragmentSha256": hit.fragment_sha256,
        "parserVersion": hit.parser_version, "indexProfile": hit.index_profile, "sourceIsStale": hit.source_is_stale,
        "policyVersion": hit.policy_version, "score": hit.score, "content": hit.content, "contentTrust": hit.content_trust,
    }


def register_lexical_search_api(app: FastAPI, services: IdentityServices) -> None:
    if services.current_session is None or services.origin_guard is None:
        raise RuntimeError("Register identity before lexical search.")
    router = APIRouter(prefix="/api/v1")
    Session = Annotated[AuthenticatedSession, Depends(services.current_session)]
    origin_guard = services.origin_guard
    retrieval = LexicalRetrieval(services.factory, services.enforcer, _LIMITS)

    def require_origin(request: Request) -> None:
        try:
            origin_guard(request)
        except ValueError:
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Origin is not allowed.") from None

    @router.post(
        "/projects/{project_id}/sources/{source_id}/lexical-search", operation_id="searchSourceFragments", dependencies=[Depends(require_origin)],
    )
    async def search_source_fragments(
        project_id: UUID, source_id: UUID, request: Request, response: Response, actor: Session,
    ) -> dict[str, Any]:
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "application/json":
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Lexical search requires a JSON body.", status=415)
        try:
            async with timeout(_BODY_READ_TIMEOUT_SECONDS):
                raw = await read_bounded_body(request, _MAX_SEARCH_BODY_BYTES)
            body = LexicalSearchBody.model_validate_json(raw)
        except (TimeoutError, ValidationError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid lexical search request.") from None
        hits = await retrieval.search(actor, project_id, source_id, body.query, limit=body.limit)
        response.headers["Cache-Control"] = "no-store"
        return {"data": [_hit_dto(hit) for hit in hits]}

    app.include_router(router)
