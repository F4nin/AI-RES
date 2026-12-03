"""Runtime validation of an outbox envelope against the canonical AsyncAPI messages.

Every message of the contract whose `type` is a constant is indexed by that type. An envelope is accepted only if its `type` is one of them and its whole
shape validates against that message's schema (`additionalProperties: false`, so an unmodelled attribute is a rejection, not an extension). A type that
names a known event with another major version is `UNKNOWN_MAJOR_VERSION` (quarantine + alert, never a silent downgrade); any other type is
`UNKNOWN_EVENT_TYPE`. Event data must not carry secret- or content-looking keys (the same key rule as `append_event`).
The contract file is loaded once; a missing or malformed file is a startup error, never an empty (accept-everything) registry.
"""
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from ai_res.modules.events import delivery
from ai_res.modules.events.envelope import (
    COORDINATION_COMPLETED,
    COORDINATION_DECISION_RECORDED,
    COORDINATION_REQUEST_KIND,
    COORDINATION_REQUESTED,
    DATASCHEMA_PREFIX,
    DOMAIN_DESTINATION,
    RESULT_SUBMITTED,
    SOURCES,
    assert_safe_event_details,
    event_type_name,
    subject_for,
)
from ai_res.modules.events.outbox_repository import OutboxRow
from ai_res.platform.correlation import valid_traceparent
from ai_res.platform.redaction import assert_no_sensitive_keys
from ai_res.worker_contracts.models import WORKER_CAPABILITIES

_TYPE = re.compile(r"^(?P<name>.+)\.v(?P<major>[0-9]+)$")
_BASE = "urn:aires:asyncapi"
_REQUESTED_TYPE = event_type_name(COORDINATION_REQUESTED, 1, COORDINATION_REQUEST_KIND)
_DECISION_TYPE = event_type_name(COORDINATION_DECISION_RECORDED, 1, COORDINATION_REQUEST_KIND)
_COMPLETED_TYPE = event_type_name(COORDINATION_COMPLETED, 1, COORDINATION_REQUEST_KIND)
_COORDINATION_SCHEMAS = {
    "WorkerCoordinationRequestedEvent": _REQUESTED_TYPE,
    "WorkerCoordinationDecisionRecordedEvent": _DECISION_TYPE,
    "WorkerCoordinationCompletedEvent": _COMPLETED_TYPE,
}
_COORDINATION_TYPES = frozenset(_COORDINATION_SCHEMAS.values())
_TASK_SCHEMAS = {
    "TaskCreatedEvent": event_type_name("task.created", 1, "TASK"),
    "TaskStateChangedEvent": event_type_name("task.state.changed", 1, "TASK"),
    "TaskReadyEvent": event_type_name("task.ready", 1, "TASK"),
    "TaskStartedEvent": event_type_name("task.started", 1, "TASK"),
    "TaskCompletedEvent": event_type_name("task.completed", 1, "TASK"),
}
_COORDINATION_ATTRIBUTES = frozenset({
    "specversion", "id", "source", "type", "subject", "time", "datacontenttype", "dataschema", "correlationid", "data",
})
_COORDINATION_DECISION_FIELDS = frozenset({"projectId", "coordinationRequestId", "managerDecision", "policyDecision", "aggregateVersion"})


def _coordination_metadata_matches(event_type: str, envelope: Mapping[str, Any]) -> bool:
    data = envelope["data"]
    attributes = _COORDINATION_ATTRIBUTES | {"causationid"} if event_type == _COMPLETED_TYPE else _COORDINATION_ATTRIBUTES
    if (envelope.keys() - {"traceparent"} != attributes
            or ("traceparent" in envelope and valid_traceparent(envelope["traceparent"]) is None)
            or type(data["aggregateVersion"]) is not int):
        return False
    version = data["aggregateVersion"]
    if event_type == _REQUESTED_TYPE:
        return version == 1 and data["targetCapability"] in WORKER_CAPABILITIES
    if event_type == _COMPLETED_TYPE:
        return version in (2, 3, 4) and data["resultStatus"] == "COMPLETED" and envelope["causationid"] != envelope["id"]
    if data.keys() != _COORDINATION_DECISION_FIELDS or version not in (2, 3):
        return False
    if data["policyDecision"] == "PENDING":
        return version == 2
    return data["managerDecision"] in ("APPROVE", "CONVERT_TO_TASK")


def _type_constant(payload: Mapping[str, Any], schemas: Mapping[str, Any]) -> str | None:
    # Register the referenced messages this service can produce and validate.
    for schema, event_type in (_COORDINATION_SCHEMAS | _TASK_SCHEMAS).items():
        if payload.get("$ref") == f"#/components/schemas/{schema}":
            message_schema = schemas.get(schema, {})
            branches = (message_schema, *message_schema.get("allOf", ()))
            return event_type if any(branch.get("properties", {}).get("type", {}).get("const") == event_type for branch in branches) else None
    const = payload.get("properties", {}).get("type", {}).get("const")
    return const if isinstance(const, str) else None


class EventContract:
    def __init__(self, document: Mapping[str, Any]) -> None:
        registry = Registry().with_resource(_BASE, Resource.from_contents(dict(document), default_specification=DRAFT202012))
        self._validators: dict[str, jsonschema.Draft202012Validator] = {}
        self._names: dict[str, set[str]] = {}
        components = document.get("components", {})
        for name, message in components.get("messages", {}).items():
            const = _type_constant(message.get("payload", {}), components.get("schemas", {}))
            if const is None or not (m := _TYPE.match(const)):
                continue
            self._validators[const] = jsonschema.Draft202012Validator(
                {"$ref": f"{_BASE}#/components/messages/{name}/payload"}, registry=registry, format_checker=jsonschema.FormatChecker())
            self._names.setdefault(m["name"], set()).add(m["major"])
        if not self._validators:
            raise ValueError("the event contract defines no canonical message: refusing to accept every event")

    @classmethod
    def from_file(cls, path: Path) -> "EventContract":
        return cls(yaml.safe_load(path.read_text(encoding="utf-8")))

    def check_row(self, row: "OutboxRow") -> None:
        """Contract check plus agreement of the envelope with the row's own columns (defense in depth next to the database trigger): a valid envelope that
        describes another event, type or aggregate is `ENVELOPE_MISMATCH`, never delivered under the row's identity."""
        self.check(row.envelope)
        env = row.envelope
        if (env.get("id") != str(row.event_id) or env.get("type") != event_type_name(row.event_type, row.schema_version, row.aggregate_type)
                or env.get("subject") != subject_for(row.aggregate_type, row.aggregate_id)):
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)
        event_type = env["type"]
        if event_type in _COORDINATION_TYPES and (
            row.aggregate_type != COORDINATION_REQUEST_KIND or row.aggregate_sequence != env["data"]["aggregateVersion"]
            or (row.aggregate_id == row.event_id) != (event_type == _REQUESTED_TYPE)
            or row.destination != DOMAIN_DESTINATION or env.get("source") != SOURCES[COORDINATION_REQUEST_KIND]
            or env.get("dataschema") != DATASCHEMA_PREFIX + event_type
        ):
            raise delivery.PermanentDeliveryError(delivery.ENVELOPE_MISMATCH)

    @property
    def event_types(self) -> frozenset[str]:
        return frozenset(self._validators)

    def check(self, envelope: Mapping[str, Any]) -> None:
        """Raises PermanentDeliveryError with a machine code; returns None when the envelope is a valid canonical event."""
        etype = envelope.get("type")
        if not isinstance(etype, str):
            raise delivery.PermanentDeliveryError(delivery.SCHEMA_REJECTED)
        validator = self._validators.get(etype)
        if validator is None:
            m = _TYPE.match(etype)
            known_name = m is not None and m["name"] in self._names
            raise delivery.PermanentDeliveryError(delivery.UNKNOWN_MAJOR_VERSION if known_name else delivery.UNKNOWN_EVENT_TYPE)
        if not validator.is_valid(dict(envelope)) or (
            etype in _COORDINATION_TYPES and not _coordination_metadata_matches(etype, envelope)
        ):
            raise delivery.PermanentDeliveryError(delivery.SCHEMA_REJECTED)
        try:
            data = envelope.get("data", {})
            details = data.get("details") if isinstance(data, Mapping) else None
            if etype == event_type_name(RESULT_SUBMITTED, 1, "WORKER_RUN") and isinstance(details, Mapping):
                assert_safe_event_details(RESULT_SUBMITTED, details)
                assert_no_sensitive_keys({field: value for field, value in data.items() if field != "details"})
            else:
                assert_no_sensitive_keys(data)
        except ValueError:
            raise delivery.PermanentDeliveryError(delivery.FORBIDDEN_CONTENT) from None
