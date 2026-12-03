"""The no-paid probe must refuse a live relay before attempting any inference request."""
import io
import json
import sys
import urllib.request
from copy import deepcopy
from subprocess import CompletedProcess

import check_llm_poc as probe
import pytest


@pytest.mark.parametrize("health", [{"status": "enabled"}, {"status": "unknown"}, {}])
def test_probe_checks_disabled_state_before_any_model_shaped_request(monkeypatch, health):
    requested = []

    class Reply(io.BytesIO):
        status = 200

    class Opener:
        def open(self, request, timeout):
            requested.append(request)
            assert request == "http://127.0.0.1:8081/health"
            return Reply(json.dumps(health).encode())

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Opener())
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"bifrost_virtual_key": "fixture", "bifrost_admin_password": "fixture"})))
    with pytest.raises(SystemExit) as stopped:
        exec(compile(probe.PROBE, "isolated_poc_probe", "exec"), {})  # noqa: S102 -- execute only our fixed probe, with network mocked
    assert stopped.value.code == 2
    assert requested == ["http://127.0.0.1:8081/health"]


def test_host_preflight_refuses_commands_provider_env_and_secret_mounts_that_could_enable_live_inference():
    model = {"Config": {"Cmd": ["python", "/poc/relay.py"], "Env": []}, "Mounts": [{"Destination": "/run/secrets/llm_relay_auth"}]}
    assert probe.disabled_relay_configuration(model)
    for kind in ("command", "provider_env", "provider_mount"):
        changed = deepcopy(model)
        if kind == "command":
            changed["Config"]["Cmd"].append("--allow-provider-calls")
        elif kind == "provider_env":
            changed["Config"]["Env"].append("AI_RES_DEEPSEEK_API_KEY_FILE=/run/secrets/provider")
        else:
            changed["Mounts"].append({"Destination": "/run/secrets/provider"})
        assert not probe.disabled_relay_configuration(changed)


@pytest.mark.parametrize("wrong", ["checkout", "overlay", "secret_source"])
def test_poc_refuses_wrong_checkout_files_or_secrets_before_running_probe(monkeypatch, wrong):
    labels = {
        "com.docker.compose.project": probe.PROJECT_NAME,
        "com.docker.compose.service": "llm-gateway",
        "com.docker.compose.project.working_dir": str(probe.ROOT / "infra"),
        "com.docker.compose.project.config_files": ",".join(map(str, probe.PROJECT_FILES)),
    }
    source = probe.SECRETS / "llm_relay_auth"
    if wrong == "checkout":
        labels["com.docker.compose.project.working_dir"] += "-other"
    elif wrong == "overlay":
        labels["com.docker.compose.project.config_files"] += ",overlay.yaml"
    else:
        source = source.with_name("untrusted_secret")
    model = {"Config": {"Labels": labels}, "Mounts": [{"Destination": "/run/secrets/llm_relay_auth", "Source": str(source)}]}

    def run(args, *, data=None):
        assert data is None
        if args[-3:] == ["ps", "-q", "llm-gateway"]:
            return CompletedProcess(args, 0, stdout="candidate")
        assert args == ["docker", "inspect", "candidate"]
        return CompletedProcess(args, 0, stdout=json.dumps([model]))

    monkeypatch.setattr(probe, "run", run)
    assert probe.main() == 1
