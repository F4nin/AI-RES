"""Server-side binding from an immutable WorkerDefinition version to an output schema."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.exceptions import Unresolvable


@dataclass(frozen=True, slots=True)
class OutputContractRef:
    definition_version_id: UUID
    worker_contract_version: str
    schema_id: str
    schema_version: str


def _validate_references(schema: Mapping[str, Any]) -> None:
    def visit(node: Any, *, root: bool = False) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if "$dynamicRef" in node or (not root and "$id" in node):
                raise ValueError("Worker output schemas use a single local reference scope")
            if (reference := node.get("$ref")) is not None and reference != "#":
                if not isinstance(reference, str) or not reference.startswith("#/"):
                    raise ValueError("Worker output schemas require local JSON Pointer references")
                target: Any = schema
                try:
                    for part in unquote(reference[2:]).split("/"):
                        key = part.replace("~1", "/").replace("~0", "~")
                        target = target[int(key)] if isinstance(target, list) and key.isdecimal() else target[key]
                except (KeyError, TypeError, IndexError):
                    raise ValueError("Worker output schema references an absent local definition") from None
                if not isinstance(target, (dict, bool)):
                    raise ValueError("Worker output schema reference must identify a schema")
            for item in node.values():
                visit(item)

    visit(schema, root=True)


class WorkerOutputContracts:
    def __init__(self, schemas: Mapping[tuple[str, str], Mapping[str, Any]]) -> None:
        self._schemas: dict[tuple[str, str], tuple[bytes, Draft202012Validator]] = {}
        for reference, schema in schemas.items():
            if not all(reference) or not schema:
                raise ValueError("an exact, nonempty Worker output schema is required")
            serialized = json.dumps(schema, sort_keys=True, separators=(",", ":"), allow_nan=False)
            snapshot = json.loads(serialized)
            Draft202012Validator.check_schema(snapshot)
            _validate_references(snapshot)
            validator = Draft202012Validator(snapshot, registry=Registry(), format_checker=FormatChecker())
            self._schemas[reference] = (hashlib.sha256(serialized.encode()).digest(), validator)

    def fingerprint(self, reference: OutputContractRef) -> bytes | None:
        found = self._schemas.get((reference.schema_id, reference.schema_version))
        if found is None:
            return None
        encoded = json.dumps([str(reference.definition_version_id), reference.worker_contract_version,
                              reference.schema_id, reference.schema_version, found[0].hex()], separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).digest()

    def accepts(self, reference: OutputContractRef, expected_hash: bytes, result: Mapping[str, Any]) -> bool:
        fingerprint = self.fingerprint(reference)
        if fingerprint is None or fingerprint != expected_hash or result.get("contractVersion") != reference.worker_contract_version:
            return False
        validator = self._schemas[(reference.schema_id, reference.schema_version)][1]
        try:
            return validator.is_valid(result)
        except Unresolvable:
            return False
