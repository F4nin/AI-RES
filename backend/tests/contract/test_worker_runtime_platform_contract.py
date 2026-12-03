from pathlib import Path
from uuid import uuid4

import jsonschema
import yaml

from ai_res.modules.iam.platform_credentials import WorkerPlatformAction, WorkerPlatformRequest


def test_worker_ar2_scope_matches_the_private_contract():
    root = Path(__file__).resolve().parents[3]
    internal = root / "contracts/internal"
    contract = yaml.safe_load((internal / "AI_RES_Worker_Runtime_Internal_API_v0.3.yaml").read_text())
    legacy = yaml.safe_load((internal / "AI_RES_Worker_Runtime_Internal_API_v0.2.yaml").read_text())
    run_id = uuid4()
    actions = {
        WorkerPlatformRequest(action, run_id, b"").path.replace(str(run_id), "{workerRunId}"): action.value
        for action in WorkerPlatformAction
    }
    assert actions == {path: item["post"]["x-ai-res-action"] for path, item in contract["paths"].items()}
    assert {path: contract["paths"][path] for path in legacy["paths"]} == legacy["paths"]
    assert {schema: contract["components"]["schemas"][schema] for schema in legacy["components"]["schemas"]} == legacy["components"]["schemas"]


def test_checkpoint_pending_writes_preserve_task_identity_and_order():
    root = Path(__file__).resolve().parents[3]
    contract = yaml.safe_load((root / "contracts/internal/AI_RES_Worker_Runtime_Internal_API_v0.1.yaml").read_text())
    schema = {"$ref": "#/components/schemas/CheckpointReadResponse", "components": contract["components"]}
    writes = [{"taskId": task, "index": 0, "channel": "reasoning", "encoding": "json", "value": index} for index, task in enumerate(("first", "second"))]
    state = {"v": 1, "id": "checkpoint", "ts": "2026-11-24T00:00:00Z", "channelValues": {}, "channelVersions": {}, "versionsSeen": {}, "updatedChannels": None}
    value = {"checkpoint": {"state": state, "metadata": {}, "pendingWrites": writes}}
    jsonschema.validate(value, schema)
    assert [item["taskId"] for item in value["checkpoint"]["pendingWrites"]] == ["first", "second"]
    del writes[1]["taskId"]
    assert not jsonschema.Draft202012Validator(schema).is_valid(value)
