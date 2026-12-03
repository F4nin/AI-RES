import json
from uuid import uuid4

from ai_res.cli import consultation_disclosure


def test_preview_confirms_exact_scope_and_refuses_a_changed_command(tmp_path, capsys, monkeypatch):
    manifest = tmp_path / "disclosure.json"
    values = {
        "action": "GRANT",
        **{field: str(uuid4()) for field in (
            "disclosure_id", "organization_id", "project_id", "owner_user_id", "source_worker_run_id",
            "source_grant_id", "coordination_request_id", "review_decision_id",
        )},
        "projection_sha256": "1" * 64,
        "expires_at": "2035-02-01T10:00:00Z",
        "evidence_refs": [],
    }
    manifest.write_text(json.dumps(values))
    args = ["--command-file", str(manifest)]
    assert consultation_disclosure.main(args) == 0
    scope, receipt = capsys.readouterr().out.splitlines()
    assert json.loads(scope) == values
    sha256 = receipt.removeprefix("PREVIEW command_sha256=")
    executed = []

    async def execute(command, settings):
        executed.append(command)

    monkeypatch.setattr(consultation_disclosure, "_execute", execute)
    monkeypatch.setattr(consultation_disclosure, "load_settings", lambda _env: None)
    execute_args = [*args, "--execute", "--confirm-command-sha256", sha256]
    manifest.write_text(json.dumps(values | {"projection_sha256": "2" * 64}))
    assert consultation_disclosure.main(execute_args) == 2 and not executed
    manifest.write_text(json.dumps(values))
    assert consultation_disclosure.main(execute_args) == 0 and len(executed) == 1
