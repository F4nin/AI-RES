import asyncio
import logging
from collections.abc import AsyncIterator

import httpx
import pytest

from ai_res.modules.sources.object_store import ObjectSizeMismatch, ObjectStoreError, S3ObjectStore
from ai_res.modules.sources.presign import StorageCredentials


class Body(httpx.AsyncByteStream):
    def __init__(self, *chunks: bytes) -> None:
        self.chunks = chunks
        self.read_count = 0
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            self.read_count += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


def store(response: httpx.Response) -> S3ObjectStore:
    return S3ObjectStore(
        "https://files.example.test",
        "originals",
        "us-east-1",
        StorageCredentials("test-access-id", "test-signing-key"),
        transport=httpx.MockTransport(lambda request: response),
    )


async def test_read_signs_the_exact_get_without_logging_a_credential(caplog: pytest.LogCaptureFixture) -> None:
    body = Body(b"first ", b"second")

    def get(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url == "https://files.example.test/originals/project/object%20name"
        assert request.headers["accept-encoding"] == "identity"
        assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256 ")
        return httpx.Response(200, stream=body)

    client = S3ObjectStore(
        "https://files.example.test", "originals", "us-east-1",
        StorageCredentials("test-access-id", "test-signing-key"), transport=httpx.MockTransport(get),
    )
    with caplog.at_level(logging.INFO, logger="httpx"):
        assert await client.read("project/object name", size_bytes=12) == b"first second"

    assert all(value not in caplog.text for value in ("test-access-id", "test-signing-key", "Signature=", "first second"))
    assert body.closed


@pytest.mark.parametrize(("actual", "expected"), [((b"ok", b"!", b"unread"), 2), ((b"sh",), 5)])
async def test_stream_size_mismatch_stops_without_reading_the_rest(actual: tuple[bytes, ...], expected: int) -> None:
    body = Body(*actual)
    client = store(httpx.Response(200, stream=body))

    with pytest.raises(ObjectSizeMismatch):
        await client.read("key", size_bytes=expected)
    assert body.read_count <= 2
    assert body.closed


@pytest.mark.parametrize(
    ("response_headers", "error"),
    [
        ({"content-encoding": "gzip"}, ObjectStoreError),
        ({"content-length": "9999"}, ObjectSizeMismatch),
        ({"content-length": "broken"}, ObjectStoreError),
    ],
)
async def test_read_rejects_an_invalid_response_before_reading_the_body(
    response_headers: dict[str, str], error: type[Exception],
) -> None:
    body = Body(b"x")
    client = store(httpx.Response(200, headers=response_headers, stream=body))

    with pytest.raises(error):
        await client.read("key", size_bytes=1)
    assert body.read_count == 0
    assert body.closed


async def test_read_does_not_follow_redirect() -> None:
    body = Body(b"x")
    client = store(httpx.Response(302, headers={"location": "https://other.example.test"}, stream=body))
    with pytest.raises(ObjectStoreError, match="^http 302$"):
        await client.read("key", size_bytes=1)
    assert body.read_count == 0
    assert body.closed


async def test_read_reports_a_missing_original() -> None:
    assert await store(httpx.Response(404)).read("key", size_bytes=1) is None


async def test_read_enforces_an_absolute_deadline() -> None:
    cancelled = False

    async def stalled(request: httpx.Request) -> httpx.Response:
        nonlocal cancelled
        try:
            await asyncio.Future()
        finally:
            cancelled = True
        raise AssertionError("request should be cancelled")

    client = S3ObjectStore(
        "https://files.example.test", "originals", "us-east-1", StorageCredentials("test-access-id", "test-signing-key"),
        timeout_seconds=0.01, transport=httpx.MockTransport(stalled),
    )
    with pytest.raises(ObjectStoreError, match="^TimeoutError$"):
        await client.read("key", size_bytes=1)
    assert cancelled
