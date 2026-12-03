"""Actual Requirement text crosses the QA listener only with explicit current Policy."""

import json
from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
import pytest

from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute, RegisteredQAInputAdmission, WorkerQAInputDelivery
from ai_res.application.worker_result_input_scope import WorkerInputForAdmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.registry import Egress
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import render_independent_qa_prompt

from .test_model_registry import add_profile, approve
from .test_repositories import ORG_A, PRJ_A, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import (
    _AUTHOR_RESULT_MARKER,
    _assigned_qa,
    _content_admission_for_test,
    _ContentPolicyForTest,
    _qa_input_request,
    _register_native_qa_attempt,
    _signed_worker_input,
    _start_assigned_qa,
)
from .test_worker_result_service import SCHEMA

pytestmark = pytest.mark.postgres
_CONTENT = "The service shall preserve the independently supplied requirement evidence."


@pytest.mark.parametrize("case", ["allow", "missing_policy", "deny", "partial", "revoked", "unavailable", "archive", "revoke_grant",
                                  "secret", "unicode_secret", "changed_envelope", "retire_after_second_registry"])
async def test_qa_delivery_exports_only_exact_current_authorized_requirement_content(world, engine_for, case):  # noqa: F811
    api = engine_for("ai_res_api")
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    with world.connect() as connection:
        model_id = add_profile(connection, key="qa-content-admission", egress="LOCAL")
        approve(connection, model_id)
    contracts = WorkerContracts.from_file(SCHEMA)
    statement = ("sk-" if case == "secret" else "ｓｋ-") + "a" * 32 if case in {"secret", "unicode_secret"} else _CONTENT
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=None, model_id=model_id, evidence_statement=statement)
    digest = b"c" * 32
    _register_native_qa_attempt(world, assigned, digest, 1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await _start_assigned_qa(uow.session, assigned, WorkerInputForAdmission(assigned.dispatch, contracts), digest)
    authority, issuer, ttl = _signed_worker_input(api, worker)
    request = _qa_input_request(assigned.dispatch)

    class CurrentPolicy(_ContentPolicyForTest):
        async def authorize(self, binding):
            if case == "deny":
                return None
            if case == "unavailable":
                raise ConnectionError("Private policy outage")
            if case in {"archive", "revoke_grant"}:
                with world.connect() as connection:
                    if case == "archive":
                        connection.execute("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s",
                                           (UUID(assigned.evidence["objectId"]),))
                    else:
                        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s",
                                           (assigned.dispatch.run_grant_id,))
            grant = await super().authorize(binding)
            return replace(grant, allowed_resources=frozenset()) if case == "partial" else grant

        async def revalidate(self, session, grant):
            return case != "revoked"

    content_loader = _content_admission_for_test(api, CurrentPolicy())

    loads = 0

    async def load_registry():
        nonlocal loads
        loads += 1
        async with tenant_uow(api) as uow:
            registry = await load_model_registry(uow.session)
        if case == "retire_after_second_registry" and loads == 2:
            with world.connect() as connection:
                connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s", (model_id,))
        return registry

    registered = RegisteredQAInputAdmission(
        QAInputModelRoute(model_id, 1, "INTERNAL", Egress.LOCAL, "b1", "QA_VERIFICATION", 128, 2), load_registry,
        load_content=None if case == "missing_policy" else content_loader,
    )

    async def admit(facts):
        if case == "changed_envelope":
            forged = json.loads(facts.envelope_json)
            forged["inputRefs"][0]["versionId"] = str(uuid4())
            encoded = canonical_json(forged)
            facts = replace(facts, envelope_json=encoded, envelope_sha256=sha256(encoded.encode()).hexdigest())
        return await registered(facts)

    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)
    delivery = WorkerQAInputDelivery(authority, contracts, admission=admit, timeout_seconds=3)
    app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, qa_input_delivery=delivery)
    token = issuer.issue_bound(request, assignment_id=assigned.dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        response = await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {token}"})
    assert _AUTHOR_RESULT_MARKER not in response.text
    if case == "allow":
        assert response.status_code == 200
        issued = WorkerRuntimeInput.model_validate(response.json())
        assert len(issued.source_excerpts) == 1 and statement in issued.source_excerpts[0]
        _, prompt, _ = render_independent_qa_prompt(WorkerRunEnvelopeModel.model_validate(issued.envelope), source_excerpts=issued.source_excerpts)
        assert statement in prompt and _AUTHOR_RESULT_MARKER not in prompt
    else:
        assert response.status_code == (503 if case == "unavailable" else 404)
        assert statement not in response.text and "Private policy" not in response.text
        assert not {"envelope", "sourceExcerpts", "modelProfileId"} & response.json().keys()
