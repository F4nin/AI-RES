"""Code-owned capabilities of the assigned Worker build, without health claims.

Backend Gate and Worker Runtime use the same exact profile catalogue. This
checks static compatibility only: model approval, dispatch admission, budgets,
egress, process availability and independent QA require their own authorities.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

WORKER_RUNTIME_REGISTRY_VERSION = "worker-runtime-capabilities-v1"
ASSIGNED_WORKER_BUILD_ID = "ai-res-worker-g03-v1"
WORKER_RUNTIME_PROFILE_VERSION = "ai-res-worker-g03-v1"


def _fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class WorkerRuntimeProfile:
    """Exact implemented graph capability; registration does not activate a Run."""

    profile_version: str
    build_id: str
    poller_identity: str
    input_contract_versions: frozenset[str]
    output_contract_versions: frozenset[str]
    worker_roles: frozenset[str]
    run_purposes: frozenset[str]

    def metadata(self) -> dict[str, Any]:
        return {
            "profileVersion": self.profile_version, "buildId": self.build_id, "pollerIdentity": self.poller_identity,
            "inputContractVersions": sorted(self.input_contract_versions), "outputContractVersions": sorted(self.output_contract_versions),
            "workerRoles": sorted(self.worker_roles), "runPurposes": sorted(self.run_purposes),
            "toolExecution": False, "requiredModelCapabilities": ["CHAT"],
        }

    def supports(
        self, *, worker_role: str, input_contract_version: str, output_contract_version: str,
        run_purpose: str, tools: tuple[str, ...],
    ) -> bool:
        """Check an Envelope's static fields without inventing model capability facts."""
        return (
            all(isinstance(value, str) for value in (worker_role, input_contract_version, output_contract_version, run_purpose))
            and isinstance(tools, tuple) and not tools
            and worker_role in self.worker_roles and run_purpose in self.run_purposes
            and (run_purpose != "INDEPENDENT_QA" or worker_role == "QUALITY_ASSURANCE")
            and input_contract_version in self.input_contract_versions and output_contract_version in self.output_contract_versions
        )


_PROFILES = (
    WorkerRuntimeProfile(
        profile_version=WORKER_RUNTIME_PROFILE_VERSION, build_id=ASSIGNED_WORKER_BUILD_ID, poller_identity="ai-res-worker-runtime",
        input_contract_versions=frozenset({"1.1"}), output_contract_versions=frozenset({"1.1"}),
        worker_roles=frozenset({
            "ELICITATION", "RESEARCH", "BUSINESS_ANALYSIS", "REQUIREMENTS", "SYSTEM_ANALYSIS", "API_INTEGRATION",
            "MODELING_DIAGRAM_VALIDATION", "QUALITY_ASSURANCE", "TRACEABILITY_CHANGE",
        }),
        run_purposes=frozenset({"PRIMARY", "CONSULTATION", "DELEGATED_SUBTASK", "INDEPENDENT_QA", "HANDOFF"}),
    ),
)


def resolve_worker_runtime_profile(version: str | None) -> WorkerRuntimeProfile | None:
    """Unknown or absent profile versions never acquire default capabilities."""
    return next((profile for profile in _PROFILES if profile.profile_version == version), None)


@dataclass(frozen=True, slots=True)
class WorkerRuntimeCompatibility:
    compatible: bool
    reason_code: str | None
    fingerprint: str
    profile: WorkerRuntimeProfile | None

    def details(self) -> dict[str, Any]:
        """Export only known catalogue metadata, never untrusted requested labels."""
        return {
            "runtimeRegistryVersion": WORKER_RUNTIME_REGISTRY_VERSION,
            "runtimeProfileVersion": None if self.profile is None else self.profile.profile_version,
            "runtimeBuildId": None if self.profile is None else self.profile.build_id,
            "runtimeCompatibilityHash": self.fingerprint, "compatibilityOnly": True,
        }


def assess_worker_runtime(
    *, runtime_profile_version: str | None, worker_role: str, input_contract_version: str, output_contract_version: str,
    run_purpose: str, tools: tuple[str, ...], model_capabilities: frozenset[str],
) -> WorkerRuntimeCompatibility:
    """Compare loaded WorkerDefinition and model facts to the implemented build.

    No provider call or runtime probe is performed. A compatible result cannot
    replace the current model/profile admission or final pre-start revalidation.
    """
    profile = resolve_worker_runtime_profile(runtime_profile_version)
    metadata = {"registryVersion": WORKER_RUNTIME_REGISTRY_VERSION, "profile": None if profile is None else profile.metadata()}
    valid = (
        (runtime_profile_version is None or isinstance(runtime_profile_version, str))
        and all(isinstance(value, str) for value in (worker_role, input_contract_version, output_contract_version, run_purpose))
        and isinstance(tools, tuple) and all(isinstance(tool, str) for tool in tools)
        and isinstance(model_capabilities, frozenset) and all(isinstance(capability, str) for capability in model_capabilities)
    )
    if not valid:
        return WorkerRuntimeCompatibility(False, "INVALID_RUNTIME_FACTS", _fingerprint(metadata | {"invalidFacts": True}), profile)
    digest = _fingerprint(metadata | {"facts": {
        "runtimeProfileVersion": runtime_profile_version, "workerRole": worker_role,
        "inputContractVersion": input_contract_version, "outputContractVersion": output_contract_version,
        "runPurpose": run_purpose, "tools": list(tools), "modelCapabilities": sorted(model_capabilities),
    }})
    reason = None
    if profile is None:
        reason = "RUNTIME_PROFILE_UNSUPPORTED"
    elif worker_role not in profile.worker_roles:
        reason = "WORKER_ROLE_UNSUPPORTED"
    elif input_contract_version not in profile.input_contract_versions or output_contract_version not in profile.output_contract_versions:
        reason = "WORKER_CONTRACT_UNSUPPORTED"
    elif run_purpose not in profile.run_purposes:
        reason = "RUN_PURPOSE_UNSUPPORTED"
    elif run_purpose == "INDEPENDENT_QA" and worker_role != "QUALITY_ASSURANCE":
        reason = "INDEPENDENT_QA_ROLE_REQUIRED"
    elif tools:
        reason = "WORKER_TOOLS_UNSUPPORTED"
    elif "CHAT" not in model_capabilities:
        reason = "MODEL_CHAT_UNSUPPORTED"
    return WorkerRuntimeCompatibility(reason is None, reason, digest, profile)
