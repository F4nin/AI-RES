"""Injected durable authority for the NCP-16 observed path; no persistence here.

Trusted backend composition supplies authorization and exact managed versions.
An observation or an in-memory ticket is never itself an approval or grant.
"""
import asyncio
import logging
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Protocol

from ai_res.llm.errors import InvalidProviderOutput
from ai_res.llm.observed_identity import IdentityObservation, ManagedVersions
from ai_res.llm.registry import ModelProfile
from ai_res.llm.types import LLMRequest

_log = logging.getLogger(__name__)


async def try_close_observed_preparation(close: Awaitable[None]) -> None:
    """Keep the exact closure running through repeated caller cancellation."""
    async def attempt() -> None:
        try:
            await close
        except Exception:
            # An ambiguous or already committed claim remains open for reconciliation.
            _log.warning("observed pre-dispatch closure unavailable")

    task = asyncio.create_task(attempt())
    cancellation = None
    while True:
        try:
            await asyncio.shield(task)
            break
        except asyncio.CancelledError as error:
            if task.cancelled():
                raise
            cancellation = error
    if cancellation is not None:
        raise cancellation


@dataclass(frozen=True, slots=True, repr=False)
class ObservedAdmissionCall:
    managed_versions: ManagedVersions
    ticket: object


class ObservedAdmissionPort(Protocol):
    async def begin(self, profile: ModelProfile, request: LLMRequest) -> ObservedAdmissionCall:
        """Authorize and commit an unresolved receipt before external dispatch."""
        ...

    async def claim_dispatch(self, call: ObservedAdmissionCall) -> None:
        """For exact-profile requests, commit one claim before provider I/O."""
        ...

    async def abort_before_dispatch(self, call: ObservedAdmissionCall) -> None:
        """Close a still-prepared receipt. A claimed or legacy attempt must stay pending."""
        ...

    async def finalize(self, call: ObservedAdmissionCall, observation: IdentityObservation | bytes) -> None:
        """Durably validate or block; an unavailable dependency must refuse output."""
        ...


class ObservedIdentityInvalid(InvalidProviderOutput):
    """Static failure plus bounded metadata for durable drift blocking, never content."""

    def __init__(self, observation: IdentityObservation | None = None) -> None:
        super().__init__("Observed provider identity is missing, inconsistent or invalid", possibly_billed=True)
        self.observation = observation
