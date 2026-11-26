"""Explicit Backend-owned verification methods for exact approved Plan criteria.

This configuration assigns a method; it never proves that a review ran or that
independent QA is scheduled. Those are separate Risk and result-verification
authorities. No method is inferred from criterion prose or schema validity.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanItemSpec
from ai_res.platform.redaction import scan_secrets

_HASH = re.compile(r"[0-9a-f]{64}\Z")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z")


class AcceptanceVerificationMethod(StrEnum):
    """Supported DOC-007 methods; other methods need their own trusted executor."""

    MANAGER_REVIEW = "MANAGER_REVIEW"
    INDEPENDENT_QA = "INDEPENDENT_QA"


def _valid_hash(value: object) -> bool:
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _valid_version(value: object) -> bool:
    return isinstance(value, str) and _VERSION.fullmatch(value) is not None and not scan_secrets(value).found


@dataclass(frozen=True, slots=True)
class PlanAcceptanceBinding:
    """One explicit mapping, bound to the ordered criterion content and Plan hash."""

    plan_version_id: UUID
    plan_hash: str
    plan_item_id: UUID
    criteria_hash: str
    methods: tuple[AcceptanceVerificationMethod, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.plan_version_id, UUID) or not isinstance(self.plan_item_id, UUID):
            raise ValueError("Acceptance binding requires exact Plan identifiers.")
        if not _valid_hash(self.plan_hash) or not _valid_hash(self.criteria_hash):
            raise ValueError("Acceptance binding requires SHA-256 content hashes.")
        if (not isinstance(self.methods, tuple) or not self.methods
                or any(not isinstance(method, AcceptanceVerificationMethod) for method in self.methods)):
            raise ValueError("Acceptance binding requires explicit supported verification methods.")

    def metadata(self) -> dict[str, Any]:
        """Return detached reference-only metadata for the configuration fingerprint."""
        return {
            "planVersionId": str(self.plan_version_id), "planHash": self.plan_hash,
            "planItemId": str(self.plan_item_id), "criteriaHash": self.criteria_hash,
            "verificationMethods": [method.value for method in self.methods],
        }


@dataclass(frozen=True, slots=True)
class PlanAcceptanceResolution:
    """An assignment of methods, with no claim of execution or review availability."""

    binding: PlanAcceptanceBinding
    policy_version: str
    policy_hash: str

    def __post_init__(self) -> None:
        if not isinstance(self.binding, PlanAcceptanceBinding) or not _valid_version(self.policy_version) or not _valid_hash(self.policy_hash):
            raise ValueError("Acceptance resolution requires a bound versioned policy.")

    @property
    def requires_independent_qa(self) -> bool:
        """Risk planning must separately establish this review obligation."""
        return AcceptanceVerificationMethod.INDEPENDENT_QA in self.binding.methods

    def details(self) -> dict[str, Any]:
        """Match build_primary_worker_envelope's existing item-id:number map."""
        return {
            "acceptancePolicyVersion": self.policy_version, "acceptancePolicyHash": self.policy_hash,
            "criteriaHash": self.binding.criteria_hash,
            "verificationMethods": {
                f"{self.binding.plan_item_id}:{number}": method.value
                for number, method in enumerate(self.binding.methods, 1)
            },
        }


@dataclass(frozen=True, slots=True)
class PlanAcceptancePolicy:
    """Immutable explicit configuration supplied only by trusted Backend composition.

    Empty or nonmatching configuration does not assign a default method. A
    persisted Gate must bind fingerprint and methods to its output facts and
    recompute them at final revalidation; this object grants no execution rights.
    """

    version: str
    bindings: tuple[PlanAcceptanceBinding, ...]

    def __post_init__(self) -> None:
        if not _valid_version(self.version):
            raise ValueError("Acceptance policy requires a safe explicit version.")
        if not isinstance(self.bindings, tuple) or any(not isinstance(binding, PlanAcceptanceBinding) for binding in self.bindings):
            raise ValueError("Acceptance policy bindings must be an immutable tuple.")
        keys = {(binding.plan_version_id, binding.plan_item_id) for binding in self.bindings}
        if len(keys) != len(self.bindings):
            raise ValueError("Acceptance policy has a duplicate PlanItem binding.")
        object.__setattr__(self, "bindings", tuple(sorted(self.bindings, key=lambda binding: (str(binding.plan_version_id), str(binding.plan_item_id)))))

    @property
    def fingerprint(self) -> str:
        return canonical_hash({"version": self.version, "bindings": [binding.metadata() for binding in self.bindings]})

    def resolve(self, *, plan_version_id: UUID, plan_hash: str, item: PlanItemSpec) -> PlanAcceptanceResolution | None:
        """Resolve only complete, nonblank, exact-version ordered criteria."""
        if not isinstance(plan_version_id, UUID) or not _valid_hash(plan_hash) or not isinstance(item, PlanItemSpec):
            return None
        criteria = item.acceptance_criteria
        if not isinstance(criteria, tuple) or not criteria or any(not isinstance(criterion, str) or not criterion.strip() for criterion in criteria):
            return None
        criteria_hash = canonical_hash(list(criteria))
        for binding in self.bindings:
            if ((binding.plan_version_id, binding.plan_hash, binding.plan_item_id, binding.criteria_hash)
                    == (plan_version_id, plan_hash, item.id, criteria_hash) and len(binding.methods) == len(criteria)):
                return PlanAcceptanceResolution(binding, self.version, self.fingerprint)
        return None
