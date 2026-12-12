"""Prepare inert, quoted-source text for lexical indexing inside the Backend."""

import asyncio
import hashlib
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol
from unicodedata import category

from opentelemetry import metrics, trace

from ai_res.modules.sources.object_store import ObjectSizeMismatch, ObjectStoreError

PARSER_VERSION = "utf8-text/1"
CHUNKER_VERSION = "text-offset/1"
# At most 2044 UTF-8 bytes and 256 one-character word positions in a fragment.
MAX_LEXICAL_FRAGMENT_CHARS = 511
_TEXT_MEDIA_TYPES = frozenset({"text/plain", "text/markdown"})
_tracer = trace.get_tracer("ai_res.sources")
_preparations = metrics.get_meter("ai_res.sources").create_counter("ai_res.source.preparation.attempts", description="Source preparation outcomes")


@dataclass(frozen=True, slots=True)
class VerifiedOriginal:
    """Immutable metadata obtained by the Backend from the scoped SourceVersion."""

    media_type: str
    size_bytes: int
    sha256: bytes


@dataclass(frozen=True, slots=True)
class IngestionLimits:
    """WORKING limits supplied by the caller's ingestion configuration."""

    max_source_bytes: int
    max_fragment_chars: int
    scan_timeout_seconds: float

    def __post_init__(self) -> None:
        if self.max_source_bytes < 1 or self.max_fragment_chars < 1:
            raise ValueError("Ingestion limits must be positive.")
        if self.max_fragment_chars > MAX_LEXICAL_FRAGMENT_CHARS:
            raise ValueError("Fragment limit exceeds PostgreSQL lexical bounds.")
        if not math.isfinite(self.scan_timeout_seconds) or self.scan_timeout_seconds <= 0:
            raise ValueError("Scanner timeout must be finite and positive.")


class MalwareVerdict(Enum):
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    UNAVAILABLE = "UNAVAILABLE"


class MalwareScanner(Protocol):
    async def scan(self, content: bytes) -> MalwareVerdict:
        """Return the verdict for these bytes. The scanner must bound expansion and recursion."""
        ...


class OriginalReader(Protocol):
    async def read(self, object_key: str, *, size_bytes: int) -> bytes | None: ...


class SourceContentRejected(Exception):
    """Stable reason for an unusable input, without content or object locators."""


class SourceScanUnavailable(Exception):
    """Retryable security check failure. Extraction must wait for a clean verdict."""


@dataclass(frozen=True, slots=True)
class PreparedFragment:
    """Half-open Unicode code point offsets in the decoded original, including line endings."""

    ordinal: int
    start_offset: int
    end_offset: int
    sha256: bytes
    content: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class PreparedSource:
    original: VerifiedOriginal
    parser_version: str
    chunker_version: str
    fragment_char_limit: int
    fragments: tuple[PreparedFragment, ...] = field(repr=False)


def _fragment_text(text: str, max_chars: int) -> tuple[PreparedFragment, ...]:
    fragments: list[PreparedFragment] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text) and not text[end].isspace():
            # Keep words together when a boundary fits in the latter half.
            for boundary in range(end, start + max_chars // 2, -1):
                if text[boundary - 1].isspace():
                    end = boundary
                    break
        fragment = text[start:end]
        fragments.append(PreparedFragment(len(fragments), start, end, hashlib.sha256(fragment.encode("utf-8")).digest(), fragment))
        start = end
    return tuple(fragments)


def _validate_metadata(original: VerifiedOriginal, limits: IngestionLimits) -> None:
    if original.media_type.lower() not in _TEXT_MEDIA_TYPES:
        raise SourceContentRejected("UNSUPPORTED_MEDIA_TYPE")
    if original.size_bytes > limits.max_source_bytes:
        raise SourceContentRejected("SOURCE_TOO_LARGE")


def verify_original_bytes(original: VerifiedOriginal, content: bytes) -> None:
    if len(content) != original.size_bytes:
        raise SourceContentRejected("SIZE_MISMATCH")
    if hashlib.sha256(content).digest() != original.sha256:
        raise SourceContentRejected("CHECKSUM_MISMATCH")


# Bidirectional overrides/isolates and Unicode tag characters can hide or reorder text from a human reviewer. Other format characters
# (soft hyphen, ZWJ/ZWNJ, BOM) occur in ordinary documents and stay allowed: this is a deliberate narrow rule, not a Cf ban.
_HIDDEN_TEXT_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def decode_original_text(content: bytes) -> str:
    """Reject binary representations before any format parser or scanner."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise SourceContentRejected("INVALID_TEXT") from None
    if any((char not in "\t\r\n" and category(char) == "Cc") or char in _HIDDEN_TEXT_CONTROLS or "\U000e0000" <= char <= "\U000e007f" for char in text):
        raise SourceContentRejected("INVALID_TEXT")
    if not text.strip():
        raise SourceContentRejected("EMPTY_TEXT")
    return text


async def require_clean_scan(content: bytes, scanner: MalwareScanner, *, timeout_seconds: float) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    try:
        async with asyncio.timeout_at(deadline):
            verdict = await scanner.scan(content)
    except Exception:
        # A scanner failure can contain scanned data or connection details.
        # Cancellation is outside Exception and propagates to the caller.
        raise SourceScanUnavailable("SCAN_UNAVAILABLE") from None
    if loop.time() >= deadline:
        raise SourceScanUnavailable("SCAN_UNAVAILABLE")
    if verdict is MalwareVerdict.INFECTED:
        raise SourceContentRejected("MALWARE_DETECTED")
    if verdict is not MalwareVerdict.CLEAN:
        raise SourceScanUnavailable("SCAN_UNAVAILABLE")


async def read_original(object_key: str, original: VerifiedOriginal, reader: OriginalReader) -> bytes:
    try:
        content = await reader.read(object_key, size_bytes=original.size_bytes)
    except ObjectSizeMismatch:
        raise SourceContentRejected("SIZE_MISMATCH") from None
    except Exception:
        raise ObjectStoreError("Source storage is unavailable.") from None
    if content is None:
        raise SourceContentRejected("ORIGINAL_NOT_FOUND")
    if not isinstance(content, bytes):
        raise ObjectStoreError("Source storage is unavailable.")
    return content


async def prepare_source(original: VerifiedOriginal, content: bytes, scanner: MalwareScanner, limits: IngestionLimits) -> PreparedSource:
    """Check the downloaded bytes, then extract text without interpreting markup or instructions."""
    _validate_metadata(original, limits)
    verify_original_bytes(original, content)
    text = decode_original_text(content)
    await require_clean_scan(content, scanner, timeout_seconds=limits.scan_timeout_seconds)
    return PreparedSource(original, PARSER_VERSION, CHUNKER_VERSION, limits.max_fragment_chars, _fragment_text(text, limits.max_fragment_chars))


async def prepare_stored_source(object_key: str, original: VerifiedOriginal, reader: OriginalReader, scanner: MalwareScanner,
                                limits: IngestionLimits) -> PreparedSource:
    """Prepare an authorized, exact SourceVersion previously resolved by the Backend."""
    with _tracer.start_as_current_span("sources.prepare_original", record_exception=False, set_status_on_exception=False) as span:
        outcome = "error"
        try:
            _validate_metadata(original, limits)
            content = await read_original(object_key, original, reader)
            result = await prepare_source(original, content, scanner, limits)
            outcome = "prepared"
            return result
        except SourceContentRejected:
            outcome = "rejected"
            raise
        except SourceScanUnavailable:
            outcome = "scan_unavailable"
            raise
        finally:
            span.set_attribute("outcome", outcome)
            _preparations.add(1, {"outcome": outcome})
