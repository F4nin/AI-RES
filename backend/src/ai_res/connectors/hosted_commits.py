"""Narrow read adapters for hosted GitHub and GitLab commit history."""

import asyncio
import json
import math
import re
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Protocol

import httpx

from ai_res.connectors.commit_sync import Commit, CommitPage, PageFailure, Provider, ProviderPageError, RepositorySync, normalize_page
from ai_res.platform.clock import utc_now

_GITHUB = "https://api.github.com"
_GITLAB = "https://gitlab.com/api/v4"
_OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
_TOKEN = re.compile(r"[\x21-\x7e]{1,4096}")
_DIGITS = re.compile(r"[0-9]{1,12}")


@dataclass(frozen=True, slots=True)
class GitHubRestLocation:
    """The selected repository locator and pinned REST version from the approved instance profile."""

    owner: str
    name: str
    api_version: str

    def __post_init__(self) -> None:
        if (not _OWNER.fullmatch(self.owner) or not _REPO.fullmatch(self.name) or self.name in (".", "..")
                or date.fromisoformat(self.api_version).isoformat() != self.api_version):
            raise ValueError("Invalid GitHub repository profile.")


@dataclass(frozen=True, slots=True)
class CommitRestLimits:
    """Working response and total request budget for one adapter call."""

    max_response_bytes: int
    timeout_seconds: float

    def __post_init__(self) -> None:
        if type(self.max_response_bytes) is not int or self.max_response_bytes < 1:
            raise ValueError("Invalid commit REST response limit.")
        if type(self.timeout_seconds) not in (int, float) or not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("Invalid commit REST timeout.")


class CommitReadCredentials(Protocol):
    async def read_token(self, scope: RepositorySync) -> str | None:
        """Return a current credential admitted for only this provider instance and repository.

        For a GitHub App, issue access for the selected repository ID, with read
        permission only. The slug checks are an additional locator check and do
        not replace the repository-scoped grant.
        """
        ...


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _reject_constant(_: str) -> object:
    raise ValueError


def _require_time(deadline: float) -> None:
    if asyncio.get_running_loop().time() >= deadline:
        raise TimeoutError


def _retry_after(headers: httpx.Headers, *, github: bool) -> int | None:
    supplied = headers.get("Retry-After")
    if supplied is not None and len(supplied) <= 64:
        if _DIGITS.fullmatch(supplied):
            return int(supplied)
        try:
            target = parsedate_to_datetime(supplied)
            if target.tzinfo is not None:
                return max(0, math.ceil((target - utc_now()).total_seconds()))
        except (OverflowError, TypeError, ValueError):
            pass
    if github and headers.get("X-RateLimit-Remaining") == "0":
        reset = headers.get("X-RateLimit-Reset", "")
        if _DIGITS.fullmatch(reset):
            return max(0, math.ceil(int(reset) - utc_now().timestamp()))
    return None


def _check_status(status: int, headers: httpx.Headers, *, github: bool) -> None:
    if status == 200:
        return
    if status == 429 or (github and status == 403 and ("Retry-After" in headers or headers.get("X-RateLimit-Remaining") == "0")):
        raise ProviderPageError(PageFailure.RATE_LIMITED, retry_after_seconds=_retry_after(headers, github=github))
    if status in (401, 403, 404):
        raise ProviderPageError(PageFailure.UPSTREAM_DENIED)
    if 500 <= status < 600:
        raise ProviderPageError(PageFailure.TRANSIENT, retry_after_seconds=_retry_after(headers, github=github))
    raise ProviderPageError(PageFailure.UPSTREAM_UNAVAILABLE)


def _commit(value: object, *, github: bool) -> Commit:
    if not isinstance(value, dict):
        raise ProviderPageError(PageFailure.INVALID_PAGE)
    oid = value.get("sha" if github else "id")
    parents = value.get("parents" if github else "parent_ids")
    if not isinstance(oid, str) or not isinstance(parents, list):
        raise ProviderPageError(PageFailure.INVALID_PAGE)
    if github:
        if any(not isinstance(parent, dict) for parent in parents):
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        parents = [parent.get("sha") for parent in parents]
    if not all(isinstance(parent, str) for parent in parents):
        raise ProviderPageError(PageFailure.INVALID_PAGE)
    return Commit(oid, tuple(parents))


def _has_more(headers: httpx.Headers, *, github: bool, ordinal: int, count: int, page_size: int) -> bool:
    link_next = None
    if "Link" in headers:
        # Only the relation is used. The next request is assembled from the original immutable scope.
        link = headers["Link"]
        if len(link) > 8192:
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        relations = httpx.Response(200, headers={"Link": link}).links
        if not relations or any("rel" not in entry for entry in relations.values()):
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        link_next = "next" in relations
    if not github and "X-Next-Page" in headers:
        hint = headers["X-Next-Page"]
        if hint and (not _DIGITS.fullmatch(hint) or int(hint) != ordinal + 1):
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        next_page = bool(hint)
        if link_next is not None and link_next != next_page:
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        return next_page
    # A full page without pagination metadata may require one additional request.
    return count == page_size if link_next is None else link_next


class HostedCommitPages:
    """Read-only hosted adapter with explicitly injected egress transport and credential broker.

    The GitHub slug checks are not an atomic repository identity proof. A live
    profile must establish the repository restriction of the protected read.
    """

    def __init__(
        self, scope: RepositorySync, *, credentials: CommitReadCredentials, transport: httpx.AsyncBaseTransport,
        limits: CommitRestLimits, github_location: GitHubRestLocation | None = None,
    ) -> None:
        if (scope.provider is Provider.GITHUB) != (github_location is not None):
            raise ValueError("Provider and repository locator do not match.")
        self._scope, self._github = scope, github_location
        self._credentials, self._transport, self._limits = credentials, transport, limits

    async def read_page(self, scope: RepositorySync, ordinal: int) -> CommitPage:
        if scope != self._scope or type(ordinal) is not int or ordinal < 1:
            raise ProviderPageError(PageFailure.UPSTREAM_DENIED)
        deadline = asyncio.get_running_loop().time() + self._limits.timeout_seconds
        try:
            async with asyncio.timeout_at(deadline):
                result = await self._read(scope, ordinal, deadline)
            _require_time(deadline)
            return result
        except ProviderPageError as exc:
            raise ProviderPageError(exc.failure, retry_after_seconds=exc.retry_after_seconds) from None
        except (httpx.TransportError, TimeoutError):
            raise ProviderPageError(PageFailure.TRANSIENT) from None
        except Exception:
            raise ProviderPageError(PageFailure.UPSTREAM_UNAVAILABLE) from None

    async def _read(self, scope: RepositorySync, ordinal: int, deadline: float) -> CommitPage:
        token = await self._credentials.read_token(scope)
        _require_time(deadline)
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            raise ProviderPageError(PageFailure.UPSTREAM_DENIED)
        github = self._github
        headers = {"Accept-Encoding": "identity", "Accept": "application/json"}
        query = {"page": str(ordinal), "per_page": str(scope.page_size)}
        if github is not None:
            headers.update({"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": github.api_version})
            root = f"{_GITHUB}/repos/{github.owner}/{github.name}"
            await self._verify_github_repo(root, headers, github, scope.repo_id, deadline)
            document, response_headers = await self._get(f"{root}/commits", headers, deadline, {**query, "sha": scope.head})
            await self._verify_github_repo(root, headers, github, scope.repo_id, deadline)
        else:
            headers["PRIVATE-TOKEN"] = token
            root = f"{_GITLAB}/projects/{scope.repo_id}"
            document, response_headers = await self._get(f"{root}/repository/commits", headers, deadline, {**query, "ref_name": scope.head})
        if not isinstance(document, list) or len(document) > scope.page_size:
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        commits = tuple(_commit(item, github=github is not None) for item in document)
        more = _has_more(response_headers, github=github is not None, ordinal=ordinal, count=len(commits), page_size=scope.page_size)
        page = CommitPage(scope, ordinal, commits, more)
        normalized = normalize_page(scope, ordinal, page)
        if normalized is None:
            raise ProviderPageError(PageFailure.INVALID_PAGE)
        return normalized

    async def _verify_github_repo(self, url: str, headers: dict[str, str], location: GitHubRestLocation, repo_id: int, deadline: float) -> None:
        document, _ = await self._get(url, headers, deadline)
        if not isinstance(document, dict) or type(document.get("id")) is not int or document["id"] != repo_id:
            raise ProviderPageError(PageFailure.UPSTREAM_DENIED)
        name = document.get("full_name")
        if not isinstance(name, str) or name.lower() != f"{location.owner}/{location.name}".lower():
            raise ProviderPageError(PageFailure.UPSTREAM_DENIED)

    async def _get(self, url: str, headers: dict[str, str], deadline: float, params: dict[str, str] | None = None) -> tuple[object, httpx.Headers]:
        # Using the injected transport directly gives this adapter no redirect, proxy, cookie, or URL-following behavior.
        _require_time(deadline)
        request = httpx.Request("GET", url, headers=headers, params=params)
        response = await self._transport.handle_async_request(request)
        try:
            _require_time(deadline)
            _check_status(response.status_code, response.headers, github=self._github is not None)
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ProviderPageError(PageFailure.INVALID_PAGE)
            kind = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
            if kind not in {"application/json", "application/vnd.github+json"}:
                raise ProviderPageError(PageFailure.INVALID_PAGE)
            declared = response.headers.get("Content-Length")
            if declared is not None and (not _DIGITS.fullmatch(declared) or int(declared) > self._limits.max_response_bytes):
                raise ProviderPageError(PageFailure.INVALID_PAGE)
            body = bytearray()
            if response.is_stream_consumed:
                if len(response.content) > self._limits.max_response_bytes:
                    raise ProviderPageError(PageFailure.INVALID_PAGE)
                body.extend(response.content)
            else:
                async for chunk in response.aiter_raw():
                    if len(chunk) + len(body) > self._limits.max_response_bytes:
                        raise ProviderPageError(PageFailure.INVALID_PAGE)
                    body.extend(chunk)
            if declared is not None and len(body) != int(declared):
                raise ProviderPageError(PageFailure.INVALID_PAGE)
            try:
                decoded = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
            except (RecursionError, ValueError):
                raise ProviderPageError(PageFailure.INVALID_PAGE) from None
            return decoded, response.headers
        finally:
            await response.aclose()
