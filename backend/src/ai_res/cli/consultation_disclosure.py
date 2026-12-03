"""Offline administration of exact consultation disclosure; preview is read-only."""

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from contextlib import AsyncExitStack
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text

from ai_res.cli.model_profile import _read, _session_prompt, _unique
from ai_res.db.cas import canonical_json
from ai_res.db.engine import create_runtime_engine
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.iam.tokens import csrf_token_for, parse_session_token, session_digest
from ai_res.platform.config import ConfigError, Settings, load_settings
from ai_res.platform.worker_runtime_contract import WorkerConsultationEvidence


class DisclosureCommand(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    action: Literal["GRANT", "REVOKE"]
    disclosure_id: UUID
    organization_id: UUID
    project_id: UUID
    owner_user_id: UUID
    source_worker_run_id: UUID
    source_grant_id: UUID
    coordination_request_id: UUID
    review_decision_id: UUID
    projection_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    expires_at: AwareDatetime | None = None
    evidence_refs: tuple[WorkerConsultationEvidence, ...] | None = None

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.action == "GRANT":
            if self.expires_at is None or self.evidence_refs is None or len(set(self.evidence_refs)) != len(self.evidence_refs):
                raise ValueError("An exact expiry and evidence set are required.")
        elif self.expires_at is not None or self.evidence_refs is not None:
            raise ValueError("Revocation uses the already recorded scope.")
        return self


async def _execute(command: DisclosureCommand, settings: Settings) -> None:
    if (settings.db_user in {None, "ai_res_migrator", "ai_res_api", "ai_res_owner"}
            or settings.db_name != "ai_res_db" or settings.db_sslmode != "verify-full"):
        raise ConfigError("A provisioned consultation operator login over verified TLS is required.")
    token = _session_prompt("Existing MFA session token: ")
    parsed = parse_session_token(token)
    if parsed is None or parsed.organization_id != command.organization_id:
        raise ConfigError("An existing MFA session in the exact organization is required.")
    proof = csrf_token_for(parsed.raw)
    async with AsyncExitStack() as stack:
        operator = create_runtime_engine(settings)
        stack.push_async_callback(operator.dispose)
        refs = command.evidence_refs
        evidence = None if refs is None else canonical_json([ref.model_dump(mode="json", by_alias=True, exclude_none=True) for ref in refs])
        async with UnitOfWork(create_session_factory(operator)) as uow:
            observed = await uow.session.scalar(text("""
                SELECT platform.set_consultation_disclosure(
                    :org,:project,:user,:bearer_digest,:proof,:source,:grant,:request,:review,:digest,:expiry,CAST(:evidence AS jsonb),:acl
                )
            """), {
                "org": command.organization_id, "project": command.project_id, "user": command.owner_user_id,
                "bearer_digest": session_digest(parsed.raw), "proof": proof,
                "source": command.source_worker_run_id, "grant": command.source_grant_id, "request": command.coordination_request_id,
                "review": command.review_decision_id, "digest": command.projection_sha256, "expiry": command.expires_at,
                "evidence": evidence, "acl": command.disclosure_id,
            })
            if observed != command.disclosure_id:
                raise ConfigError("Consultation operator returned an unexpected receipt.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review or execute an exact consultation disclosure decision.")
    parser.add_argument("--command-file", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-command-sha256")
    args = parser.parse_args(argv)
    try:
        command = DisclosureCommand.model_validate(json.loads(_read(args.command_file), object_pairs_hook=_unique))
        canonical = canonical_json(command.model_dump(mode="json", by_alias=True, exclude_none=True))
        digest = sha256(canonical.encode()).hexdigest()
        if not args.execute:
            print(canonical)
            print(f"PREVIEW command_sha256={digest}")
            return 0
        if args.confirm_command_sha256 != digest:
            raise ConfigError("The exact disclosure decision must be confirmed.")
        asyncio.run(_execute(command, load_settings(os.environ)))
        print(f"{command.action} disclosure_id={command.disclosure_id}")
        return 0
    except Exception:
        print("Consultation disclosure refused.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
