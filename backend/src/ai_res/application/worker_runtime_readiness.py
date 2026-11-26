"""Read-only configured Worker compatibility in a trusted Backend transaction.

The caller supplies an already authorized exact grant scope and, for observed
models, the ManagedVersions of its actual configured gateway. No caller claim,
provider request, admission reservation, process probe or approval is created.
Keep this short UoW open through final admission; repeat after any earlier UoW.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from jsonschema.exceptions import SchemaError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.llm.observed_identity import InvalidIdentityEvidence, ManagedVersions
from ai_res.modules.model_registry.admission import AdmissionDenied, lock_profile_lifecycle, read_admission_expectation
from ai_res.modules.rules.types import canonical_hash
from ai_res.platform.worker_runtime_profile import WorkerRuntimeCompatibility, assess_worker_runtime
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

_VERSION = "worker-configured-runtime-readiness-v1"


@dataclass(frozen=True, slots=True)
class WorkerRuntimeReadiness:
    ready: bool
    reason_code: str | None
    snapshot_hash: str
    compatibility: WorkerRuntimeCompatibility | None

    def details(self) -> dict[str, Any]:
        """Only catalogue references and hashes; no model identity/provider text."""
        return {
            **({} if self.compatibility is None else self.compatibility.details()),
            "runtimeReadinessSourceVersion": _VERSION, "runtimeReadinessHash": self.snapshot_hash,
            "configuredRuntimeOnly": True,
        }


async def load_worker_runtime_readiness(
    session: AsyncSession, *, definition_version_id: UUID, scope: WorkerGrantScope, run_purpose: str,
    managed_versions: ManagedVersions | None = None,
) -> WorkerRuntimeReadiness:
    """Fail closed on unavailable or incompatible current database/config facts.

This source is Backend API-pool only. Policy/classification of actual content,
budget, native exact-build issuance and actual per-call admission remain separate.
Unexpected SQL failures propagate instead of being presented as a verdict.
"""
    facts: dict[str, Any] = {
        "sourceVersion": _VERSION, "definitionVersionId": str(definition_version_id),
        "scopeHash": canonical_hash(scope.model_dump(by_alias=True, mode="json")), "runPurpose": run_purpose,
    }
    compatibility = None

    def result(reason: str | None) -> WorkerRuntimeReadiness:
        return WorkerRuntimeReadiness(reason is None, reason, canonical_hash(facts | {"reasonCode": reason}), compatibility)

    try:
        await lock_profile_lifecycle(session, scope.model_profile_id, shared=True)
    except AdmissionDenied:
        return result("RUNTIME_LIFECYCLE_UNAVAILABLE")
    await session.execute(text("""
        SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS uuid)::text,0))
    """), {"definition": definition_version_id})
    definition = (await session.execute(text("""
        SELECT v.status,v.runtime_profile_version,d.worker_role,v.input_contract_version,v.output_contract_version,
               v.output_schema_id,v.output_schema_version,v.acceptance_schema
        FROM agents.worker_definition_versions v JOIN agents.worker_definitions d ON d.id=v.worker_definition_id
        WHERE v.id=:definition
    """), {"definition": definition_version_id})).one_or_none()
    if definition is None or definition.status != "ACTIVE":
        return result("WORKER_DEFINITION_UNAVAILABLE")
    facts["definitionHash"] = canonical_hash(dict(definition._mapping))
    await session.execute(text("SELECT set_config('app.model_profile_id',:profile,true)"), {"profile": str(scope.model_profile_id)})
    profile = (await session.execute(text("""
        SELECT profile_version,identity_mode,status,pinned_model_version,capabilities,data_classifications,egress,
               approved_at,deprecated_at,clock_timestamp() AS checked_at
        FROM platform.model_profiles WHERE id=:profile
    """), {"profile": scope.model_profile_id})).one_or_none()
    if profile is None:
        return result("MODEL_PROFILE_UNAVAILABLE")
    facts["modelProfileHash"] = canonical_hash({
        key: value.isoformat() if key in {"approved_at", "deprecated_at"} and value is not None else value
        for key, value in profile._mapping.items() if key != "checked_at"
    })
    if (profile.status != "APPROVED" or profile.approved_at is None or profile.approved_at > profile.checked_at
            or profile.deprecated_at is not None and profile.deprecated_at <= profile.checked_at
            or scope.classification not in profile.data_classifications or scope.egress_policy != profile.egress):
        return result("MODEL_PROFILE_UNAVAILABLE")
    compatibility = assess_worker_runtime(
        runtime_profile_version=definition.runtime_profile_version, worker_role=definition.worker_role,
        input_contract_version=definition.input_contract_version, output_contract_version=definition.output_contract_version,
        run_purpose=run_purpose, tools=scope.tools, model_capabilities=frozenset(profile.capabilities),
    )
    facts["compatibilityHash"] = compatibility.fingerprint
    if not compatibility.compatible:
        return result(compatibility.reason_code)
    try:
        outputs = WorkerOutputContracts({(definition.output_schema_id, definition.output_schema_version): definition.acceptance_schema})
        output_hash = outputs.fingerprint(OutputContractRef(definition_version_id, definition.output_contract_version,
                                                           definition.output_schema_id, definition.output_schema_version))
    except (SchemaError, ValueError):
        return result("WORKER_OUTPUT_CONTRACT_UNAVAILABLE")
    if output_hash is None:
        return result("WORKER_OUTPUT_CONTRACT_UNAVAILABLE")
    facts["outputContractHash"] = output_hash.hex()
    if profile.identity_mode == "IMMUTABLE":
        return result(None if profile.pinned_model_version else "MODEL_PIN_UNAVAILABLE")
    if profile.identity_mode != "FLASH_OBSERVED":
        return result("MODEL_IDENTITY_MODE_UNSUPPORTED")
    try:
        versions = ManagedVersions.from_dict(managed_versions.to_dict()) if managed_versions is not None else None
    except (InvalidIdentityEvidence, AttributeError):
        return result("MANAGED_VERSIONS_UNAVAILABLE")
    if versions is None:
        return result("MANAGED_VERSIONS_UNAVAILABLE")
    facts["managedVersionsHash"] = canonical_hash(versions.to_dict())
    control = (await session.execute(text("""
        SELECT current_generation,blocked FROM platform.model_admission_controls WHERE profile_id=:profile
    """), {"profile": scope.model_profile_id})).one_or_none()
    if control is None or control.blocked or control.current_generation < 1:
        return result("MODEL_ADMISSION_UNAVAILABLE")
    facts["admissionGeneration"] = control.current_generation
    try:
        expected = await read_admission_expectation(session, scope.model_profile_id, control.current_generation)
    except AdmissionDenied:
        return result("MODEL_ADMISSION_UNAVAILABLE")
    facts["expectationHash"] = canonical_hash(expected.to_dict())
    if expected.managed_versions != versions:
        return result("MANAGED_VERSIONS_MISMATCH")
    inflight = await session.scalar(text("""
        SELECT EXISTS(SELECT 1 FROM platform.model_admission_calls WHERE profile_id=:profile AND status='IN_FLIGHT')
    """), {"profile": scope.model_profile_id})
    return result("MODEL_ADMISSION_IN_FLIGHT" if inflight else None)
