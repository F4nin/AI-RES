"""Inspect inline operations of a scanned OpenAPI document stored as local JSON."""

import json
import math
import re
from dataclasses import dataclass, field
from typing import Final, Literal, NoReturn
from unicodedata import category

from ai_res.modules.sources.ingestion import (
    MalwareScanner,
    OriginalReader,
    SourceContentRejected,
    VerifiedOriginal,
    decode_original_text,
    read_original,
    require_clean_scan,
    verify_original_bytes,
)

_METHODS = frozenset({"delete", "get", "head", "options", "patch", "post", "put", "trace"})
_VERSION = re.compile(r"3\.[01]\.(0|[1-9][0-9]*)", re.ASCII)
_CODE = re.compile(r"[1-5][0-9]{2}", re.ASCII)
_CODE_RANGE = re.compile(r"[1-5]XX", re.ASCII)
_REFERENCE_KEYS = frozenset({"$ref", "$dynamicRef", "operationRef"})
OPENAPI_INSPECTION_VERSION: Final = "openapi-json/1"


@dataclass(frozen=True, slots=True)
class OpenApiInspectionLimits:
    """Bounds provided by the caller's WORKING inspection profile."""

    max_source_bytes: int
    max_depth: int
    max_operations: int
    scan_timeout_seconds: float

    def __post_init__(self) -> None:
        if any(type(bound) is not int or bound < 1 for bound in (self.max_source_bytes, self.max_depth, self.max_operations)):
            raise ValueError("OpenAPI inspection bounds must be positive integers.")
        if (type(self.scan_timeout_seconds) not in (int, float)
                or not math.isfinite(self.scan_timeout_seconds) or self.scan_timeout_seconds <= 0):
            raise ValueError("Scanner timeout must be finite and positive.")


@dataclass(frozen=True, slots=True)
class OpenApiOperation:
    path: str = field(repr=False)
    method: str
    operation_id: str | None = field(repr=False)
    response_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OpenApiSummary:
    spec_version: str = field(repr=False)
    has_references: bool
    operations: tuple[OpenApiOperation, ...] = field(repr=False)
    inspection_version: Literal["openapi-json/1"] = field(default=OPENAPI_INSPECTION_VERSION, init=False)
    content_trust: Literal["UNTRUSTED_SOURCE"] = field(default="UNTRUSTED_SOURCE", init=False)


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _reject_constant(_: str) -> NoReturn:
    raise ValueError


def _has_references(root: dict[str, object], max_depth: int) -> bool:
    found = False
    nodes: list[tuple[object, int]] = [(root, 1)]
    while nodes:
        value, depth = nodes.pop()
        if isinstance(value, (dict, list)) and depth > max_depth:
            raise SourceContentRejected("OPENAPI_DEPTH_LIMIT")
        if isinstance(value, dict):
            found = found or not _REFERENCE_KEYS.isdisjoint(value)
            nodes.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            nodes.extend((item, depth + 1) for item in value)
    return found


def _contains_control(value: str) -> bool:
    return any(category(char) in {"Cc", "Cf", "Cs"} for char in value)


def is_openapi_version(version: str) -> bool:
    return version == "2.0" or bool(_VERSION.fullmatch(version))


def openapi_methods(version: str) -> frozenset[str]:
    return _METHODS - {"trace"} if version == "2.0" else _METHODS


def is_inline_path(path: str) -> bool:
    return (path.startswith("/") and not path.startswith("//") and not _contains_control(path)
            and not any(char.isspace() or char in "?#\\" for char in path))


def is_operation_id(value: str) -> bool:
    return bool(value.strip()) and not _contains_control(value)


def is_response_code(code: str, version: str) -> bool:
    return code == "default" or bool(_CODE.fullmatch(code)) or (version != "2.0" and bool(_CODE_RANGE.fullmatch(code)))


def _operations(paths: dict[str, object], version: str, max_operations: int) -> tuple[OpenApiOperation, ...]:
    methods = openapi_methods(version)
    item_fields = methods | {"parameters", "$ref"}
    if version != "2.0":
        item_fields |= {"summary", "description", "servers"}
    result: list[OpenApiOperation] = []
    seen_operation_ids: set[str] = set()
    for path in sorted(paths):
        if path.startswith("x-"):
            continue
        item = paths[path]
        if not is_inline_path(path) or not isinstance(item, dict):
            raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
        if any(name not in item_fields and not name.startswith("x-") for name in item):
            raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
        if "$ref" in item:  # Referenced items are outside the inline operation summary.
            continue
        for method in sorted(methods.intersection(item)):
            if len(result) >= max_operations:
                raise SourceContentRejected("OPENAPI_OPERATION_LIMIT")
            operation = item[method]
            if not isinstance(operation, dict):
                raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
            operation_id = operation.get("operationId")
            if "operationId" in operation:
                if (not isinstance(operation_id, str) or not is_operation_id(operation_id)
                        or operation_id in seen_operation_ids):
                    raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
                seen_operation_ids.add(operation_id)
            responses = operation.get("responses", {} if version.startswith("3.1.") else None)
            if not isinstance(responses, dict):
                raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
            codes = []
            for code, response in responses.items():
                if code.startswith("x-"):
                    continue
                if not is_response_code(code, version) or not isinstance(response, dict):
                    raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
                codes.append(code)
            result.append(OpenApiOperation(path, method.upper(), operation_id, tuple(sorted(codes))))
    return tuple(result)


def _inspect(text: str, limits: OpenApiInspectionLimits) -> OpenApiSummary:
    try:
        root = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
    except RecursionError:
        raise SourceContentRejected("OPENAPI_DEPTH_LIMIT") from None
    except ValueError:
        raise SourceContentRejected("INVALID_OPENAPI_JSON") from None
    if not isinstance(root, dict) or ("swagger" in root) == ("openapi" in root):
        raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
    swagger = "swagger" in root
    version = root["swagger" if swagger else "openapi"]
    if not isinstance(version, str) or not is_openapi_version(version) or swagger != (version == "2.0"):
        raise SourceContentRejected("UNSUPPORTED_OPENAPI_VERSION")
    references = _has_references(root, limits.max_depth)

    info = root.get("info")
    if not isinstance(info, dict) or not all(isinstance(info.get(name), str) for name in ("title", "version")):
        raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
    paths = root.get("paths")
    if "paths" not in root and version.startswith("3.1.") and any(isinstance(root.get(name), dict) for name in ("components", "webhooks")):
        paths = {}
    if not isinstance(paths, dict):
        raise SourceContentRejected("INVALID_OPENAPI_STRUCTURE")
    return OpenApiSummary(version, references, _operations(paths, version, limits.max_operations))


async def inspect_stored_openapi(object_key: str, original: VerifiedOriginal, reader: OriginalReader, scanner: MalwareScanner,
                                 limits: OpenApiInspectionLimits) -> OpenApiSummary:
    """Inspect one exact verified original without resolving any URLs or references."""
    if original.media_type.lower() != "application/json":
        raise SourceContentRejected("UNSUPPORTED_MEDIA_TYPE")
    if original.size_bytes < 1:
        raise SourceContentRejected("EMPTY_TEXT")
    if original.size_bytes > limits.max_source_bytes:
        raise SourceContentRejected("SOURCE_TOO_LARGE")
    content = await read_original(object_key, original, reader)
    verify_original_bytes(original, content)
    text = decode_original_text(content)
    await require_clean_scan(content, scanner, timeout_seconds=limits.scan_timeout_seconds)
    return _inspect(text, limits)
