import asyncio
from collections.abc import Callable
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from ai_res.connectors.commit_sync import Commit, PageFailure, Provider, ProviderPageError, RepositorySync
from ai_res.connectors.hosted_commits import CommitRestLimits, GitHubRestLocation, HostedCommitPages

HEAD, PARENT = "a" * 40, "b" * 40
FAKE_TOKEN = uuid4().hex
LIMITS = CommitRestLimits(4096, 1)


class FixtureCredentials:
    def __init__(self) -> None:
        self.requested: list[RepositorySync] = []
        self.token: str | None = FAKE_TOKEN

    async def read_token(self, scope: RepositorySync) -> str | None:
        self.requested.append(scope)
        return self.token


def selection(provider: Provider) -> RepositorySync:
    return RepositorySync(uuid4(), uuid4(), uuid4(), provider, uuid4(), 17, HEAD, "commits/1", 2, 3)


def adapter(
    scope: RepositorySync, credentials: FixtureCredentials, handle: Callable[[httpx.Request], httpx.Response],
    *, limits: CommitRestLimits = LIMITS,
) -> HostedCommitPages:
    github = GitHubRestLocation("example-org", "example-repo", "2022-11-28") if scope.provider is Provider.GITHUB else None
    return HostedCommitPages(scope, credentials=credentials, transport=httpx.MockTransport(handle), limits=limits, github_location=github)


@pytest.mark.parametrize("provider", [Provider.GITHUB, Provider.GITLAB])
async def test_pages_use_exact_scope_and_head_without_following_provider_urls(provider: Provider) -> None:
    scope, broker = selection(provider), FixtureCredentials()
    requests: list[httpx.Request] = []
    github = provider is Provider.GITHUB
    root = "/repos/example-org/example-repo"

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.method == "GET"
        assert request.url.scheme == "https"
        assert request.headers["Accept-Encoding"] == "identity"
        if github:
            assert request.url.host == "api.github.com"
            assert request.headers["Authorization"] == f"Bearer {FAKE_TOKEN}"
            assert request.headers["X-GitHub-Api-Version"] == "2022-11-28"
            if request.url.path == root:
                return httpx.Response(200, json={"id": 17, "full_name": "example-org/example-repo"})
            assert request.url.path == f"{root}/commits" and request.url.params["sha"] == HEAD
        else:
            assert request.url.host == "gitlab.com" and request.url.path == "/api/v4/projects/17/repository/commits"
            assert request.headers["PRIVATE-TOKEN"] == FAKE_TOKEN and request.url.params["ref_name"] == HEAD
        assert request.url.params["per_page"] == "2"
        page = request.url.params["page"]
        oid, parents = (HEAD, [PARENT]) if page == "1" else (PARENT, [])
        row = {"sha": oid, "parents": [{"sha": parent} for parent in parents]} if github else {"id": oid, "parent_ids": parents}
        row.update({"message": "PRIVATE_PROVIDER_TEXT", "web_url": "https://unrelated.example/"})
        hint = {"Link": '<https://unrelated.example/another-repo?page=99>; rel="next"'} if page == "1" else {}
        return httpx.Response(200, json=[row], headers=hint)

    service = adapter(scope, broker, handle)
    first = await service.read_page(scope, 1)
    second = await service.read_page(scope, 2)
    assert first.commits == (Commit(HEAD, (PARENT,)),) and first.has_more
    assert second.commits == (Commit(PARENT, ()),) and not second.has_more
    assert broker.requested == [scope, scope]
    assert len(requests) == (6 if github else 2)
    assert all(FAKE_TOKEN not in str(request.url) for request in requests)
    assert "PRIVATE_PROVIDER_TEXT" not in repr(first)


async def test_unadmitted_scope_or_missing_credential_make_no_transport_call() -> None:
    scope, broker = selection(Provider.GITLAB), FixtureCredentials()

    def no_requests(request: httpx.Request) -> httpx.Response:
        pytest.fail("unadmitted scope reached transport")

    service = adapter(scope, broker, no_requests)
    for candidate in (replace(scope, repo_id=42), replace(scope, head=PARENT), replace(scope, provider_instance_id=uuid4())):
        with pytest.raises(ProviderPageError) as refused:
            await service.read_page(candidate, 1)
        assert refused.value.failure is PageFailure.UPSTREAM_DENIED
    assert broker.requested == []
    for token in (None, chr(13) + chr(10) + "PRIVATE"):
        broker.token = token
        with pytest.raises(ProviderPageError) as refused:
            await service.read_page(scope, 1)
        assert refused.value.failure is PageFailure.UPSTREAM_DENIED


@pytest.mark.parametrize("changed_after_page", [False, True])
async def test_github_rejects_replaced_repository_slug(changed_after_page: bool) -> None:
    scope, broker = selection(Provider.GITHUB), FixtureCredentials()
    requests: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path.endswith("/commits"):
            return httpx.Response(200, json=[{"sha": HEAD, "parents": []}])
        correct = changed_after_page and len(requests) == 1
        return httpx.Response(200, json={"id": 17 if correct else 42, "full_name": "example-org/example-repo"})

    with pytest.raises(ProviderPageError) as refused:
        await adapter(scope, broker, handle).read_page(scope, 1)
    assert refused.value.failure is PageFailure.UPSTREAM_DENIED
    assert len(requests) == (3 if changed_after_page else 1)


@pytest.mark.parametrize(("status", "headers", "failure", "retry"), [
    (302, {"Location": "https://unrelated.example/"}, PageFailure.UPSTREAM_UNAVAILABLE, None),
    (404, {}, PageFailure.UPSTREAM_DENIED, None),
    (429, {"Retry-After": "65"}, PageFailure.RATE_LIMITED, 65),
    (503, {"Retry-After": "30"}, PageFailure.TRANSIENT, 30),
])
async def test_statuses_do_not_leak_response_or_trigger_another_request(
    status: int, headers: dict[str, str], failure: PageFailure, retry: int | None,
) -> None:
    scope, broker = selection(Provider.GITLAB), FixtureCredentials()
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, headers=headers, text="PRIVATE_PROVIDER_DIAGNOSTIC")

    with pytest.raises(ProviderPageError) as error:
        await adapter(scope, broker, handle).read_page(scope, 1)
    assert error.value.failure is failure and error.value.retry_after_seconds == retry
    assert "PRIVATE_PROVIDER_DIAGNOSTIC" not in repr(error.value)
    assert calls == 1


@pytest.mark.parametrize(("headers", "body"), [
    ({"Content-Type": "application/json", "Content-Encoding": "gzip"}, b"[]"),
    ({"Content-Type": "application/json"}, b'[{ "id": "duplicated", "id": "second", "parent_ids": [] }]'),
    ({"Content-Type": "application/json", "X-Next-Page": "5"}, b"[]"),
    ({"Content-Type": "application/json", "Content-Length": "256"}, b" " * 256),
    ({"Content-Type": "application/json", "Link": "badly formatted"}, b"[]"),
    ({"Content-Type": "text/html"}, b"[]"),
])
async def test_malformed_provider_data_fails_closed(headers: dict[str, str], body: bytes) -> None:
    scope, broker = selection(Provider.GITLAB), FixtureCredentials()
    service = adapter(scope, broker, lambda _: httpx.Response(200, headers=headers, stream=httpx.ByteStream(body)), limits=CommitRestLimits(128, 1))
    with pytest.raises(ProviderPageError) as failure:
        await service.read_page(scope, 2)
    assert failure.value.failure is PageFailure.INVALID_PAGE


@pytest.mark.parametrize(("next_page", "relation"), [("", "next"), ("3", "prev")])
async def test_conflicting_gitlab_pagination_does_not_finish_snapshot(next_page: str, relation: str) -> None:
    scope, broker = selection(Provider.GITLAB), FixtureCredentials()
    headers = {"X-Next-Page": next_page, "Link": f'<https://gitlab.com/api/v4/projects/17/repository/commits>; rel="{relation}"'}
    service = adapter(scope, broker, lambda _: httpx.Response(200, json=[{"id": PARENT, "parent_ids": []}], headers=headers))
    with pytest.raises(ProviderPageError) as failure:
        await service.read_page(scope, 2)
    assert failure.value.failure is PageFailure.INVALID_PAGE


async def test_http_timeout_is_transient_and_transport_is_explicit() -> None:
    scope, broker = selection(Provider.GITLAB), FixtureCredentials()

    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200, json=[])

    service = HostedCommitPages(scope, credentials=broker, transport=httpx.MockTransport(handler), limits=CommitRestLimits(128, 0.01))
    with pytest.raises(ProviderPageError) as failure:
        await service.read_page(scope, 1)
    assert failure.value.failure is PageFailure.TRANSIENT


async def test_late_credential_cannot_reach_transport_after_cancellation() -> None:
    scope = selection(Provider.GITLAB)

    class LateCredentials:
        async def read_token(self, target: RepositorySync) -> str | None:
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                return FAKE_TOKEN
            return None

    def handle(request: httpx.Request) -> httpx.Response:
        pytest.fail("late credential reached transport")

    service = HostedCommitPages(scope, credentials=LateCredentials(), transport=httpx.MockTransport(handle), limits=CommitRestLimits(4096, 0.01))
    with pytest.raises(ProviderPageError) as failure:
        await service.read_page(scope, 1)
    assert failure.value.failure is PageFailure.TRANSIENT


async def test_late_github_identity_reply_cannot_start_commit_request() -> None:
    scope, broker = selection(Provider.GITHUB), FixtureCredentials()
    observed: list[str] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        observed.append(request.url.path)
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            return httpx.Response(200, json={"id": 17, "full_name": "example-org/example-repo"})
        pytest.fail("expected deadline cancellation")

    service = HostedCommitPages(
        scope, credentials=broker, transport=httpx.MockTransport(handle), limits=CommitRestLimits(4096, 0.01),
        github_location=GitHubRestLocation("example-org", "example-repo", "2022-11-28"),
    )
    with pytest.raises(ProviderPageError) as failure:
        await service.read_page(scope, 1)
    assert failure.value.failure is PageFailure.TRANSIENT
    assert observed == ["/repos/example-org/example-repo"]
