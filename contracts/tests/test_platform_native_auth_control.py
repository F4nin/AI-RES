"""Private native authorization route and signed-credential schemas agree."""
import contracts_lib as L
from jsonschema import Draft202012Validator

NATIVE = L.CONTRACTS / "internal/platform-native-auth-control.v1.yaml"


def test_native_auth_control_declares_an_action_for_each_signed_route():
    assert L.validate_openapi(NATIVE) == []
    document = L.load(NATIVE)
    claims = document["components"]["schemas"]["AuthControlClaims"]
    assert set(claims["properties"]["action"]["enum"]) == {path.rsplit("/", 1)[-1] for path in document["paths"]}


def test_assigned_workflow_major_matches_workflow_type():
    doc = L.load(NATIVE)
    ref = "9b8d71d6-49c1-4307-aefe-d91ee4b037b9"
    samples = {
        "DispatchIntent": {"caller": "OUTBOX_DISPATCHER", "workflowId": f"operation-{ref}",
                           "namespace": "default", "taskQueue": "ai-res-manager"},
        "WorkflowTaskContext": {"operationStatus": "RUNNING"},
    }
    for schema_name, fields in samples.items():
        schema = L.deref(doc["components"]["schemas"][schema_name], doc)
        validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
        binding = fields | {"assignmentId": ref, "inputSha256": "a" * 64}
        for workflow_type, majors in (("ManagerIntakeWorkflow", {1}), ("PlanExecutionWorkflow", {1, 2})):
            for major in (1, 2, 3, True, "2"):
                value = binding | {"workflowType": workflow_type, "workflowContractVersion": major}
                assert validator.is_valid(value) is (type(major) is int and major in majors)


def test_reconciliation_describe_requires_only_exact_run_metadata():
    document = L.load(NATIVE)
    metadata = {"operationId": "9b8d71d6-49c1-4307-aefe-d91ee4b037b9",
                "workflowRunId": "759b8a63-f8e7-4d4e-8c15-0ac56c88dbcf", "namespace": "default"}
    for action in ("authorize-reconciliation-describe", "authorize-bound-status"):
        operation = document["paths"][f"/internal/auth-control/v1/{action}"]["post"]
        schema = L.deref(operation["requestBody"]["content"]["application/json"]["schema"], document)
        validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
        assert validator.is_valid(metadata)
        assert not validator.is_valid({key: value for key, value in metadata.items() if key != "workflowRunId"})
        assert not validator.is_valid({**metadata, "projectId": "external"})
        assert "content" not in operation["responses"]["204"]


def test_bound_cancel_requires_assignment_and_exact_run():
    document = L.load(NATIVE)
    operation = document["paths"]["/internal/auth-control/v1/authorize-bound-cancel"]["post"]
    schema = L.deref(operation["requestBody"]["content"]["application/json"]["schema"], document)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    intent = {"assignmentId": "9b8d71d6-49c1-4307-aefe-d91ee4b037b9", "operationId": "90ed515f-69af-4c52-b9dd-53a0be99ee8e",
              "workflowRunId": "759b8a63-f8e7-4d4e-8c15-0ac56c88dbcf", "namespace": "default"}
    assert validator.is_valid(intent)
    for key in intent:
        assert not validator.is_valid({name: value for name, value in intent.items() if name != key})
    assert not validator.is_valid({**intent, "signalName": "request_cancel"})
    assert "content" not in operation["responses"]["204"]


def test_worker_routes_accept_only_exact_schedule_issuance_and_reply_metadata():
    doc = L.load(NATIVE)
    ref = "9b8d71d6-49c1-4307-aefe-d91ee4b037b9"
    schedule = dict.fromkeys(("assignmentId", "operationId", "workflowRunId", "workerRunId", "readinessEvaluationId", "runGrantId"), ref)
    schedule.update(namespace="default", activityId=f"worker-run-{ref}", activityType="execute_worker_run", taskQueue="ai-res-workers")
    issued = schedule | {"principal": "WORKER_RUNTIME", "identity": "ai-res-worker-runtime", "tokenSha256": "a" * 64,
                         "scheduledEventId": 15, "attempt": 1}
    assignment_refs = {"assignmentId", "workerRunId", "readinessEvaluationId", "runGrantId"}
    reply = {key: value for key, value in issued.items() if key not in assignment_refs} | {"outcome": "COMPLETED", "workerResultId": ref}
    for action, example in (("authorize-worker-schedule", schedule), ("register-worker-activity", issued), ("check-worker-activity-reply", reply)):
        operation = doc["paths"][f"/internal/auth-control/v1/{action}"]["post"]
        schema = L.deref(operation["requestBody"]["content"]["application/json"]["schema"], doc)
        validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
        assert validator.is_valid(example)
        for key in example:
            assert not validator.is_valid({name: value for name, value in example.items() if name != key})
        assert not validator.is_valid(example | {"payload": {}})
        assert not validator.is_valid(example | {"taskQueue": "ai-res-manager"})
        assert "content" not in operation["responses"]["204"]
        proof = {"requestId": ref, "stamp": 0}
        assert validator.is_valid(example | {"nativeStart": proof}) is (action == "register-worker-activity")
        for invalid in (None, {}, {"requestId": ref}, proof | {"stamp": -1}, proof | {"stamp": True}, proof | {"payload": {}}):
            assert not validator.is_valid(example | {"nativeStart": invalid})
    reply.pop("workerResultId")
    assert validator.is_valid(reply | {"outcome": "CANCELLED"})
    assert validator.is_valid(reply | {"outcome": "HEARTBEAT"})
    assert not validator.is_valid(reply | {"outcome": "HEARTBEAT", "workerResultId": ref})
    assert not validator.is_valid(reply | {"outcome": "FAILED", "workerResultId": ref})
    assert not validator.is_valid(reply | {"outcome": "FAILED", "assignmentId": ref})


def test_coordination_notice_accepts_only_persisted_event_and_run_metadata():
    document = L.load(NATIVE)
    operation = document["paths"]["/internal/auth-control/v1/authorize-plan-coordination-notice"]["post"]
    schema = L.deref(operation["requestBody"]["content"]["application/json"]["schema"], document)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    ref = "9b8d71d6-49c1-4307-aefe-d91ee4b037b9"
    intent = dict.fromkeys(("eventId", "operationId", "workflowRunId"), ref) | {"namespace": "default"}
    assert validator.is_valid(intent)
    assert not validator.is_valid(intent | {"assignmentId": ref})
    assert not validator.is_valid(intent | {"proposal": {"id": ref}})
    for key in intent:
        assert not validator.is_valid({field: value for field, value in intent.items() if field != key})


def test_handoff_stop_separates_signal_and_command_from_empty_heartbeat():
    document = L.load(NATIVE)
    operation = document["paths"]["/internal/auth-control/v1/authorize-handoff-source-stop"]["post"]
    schema = L.deref(operation["requestBody"]["content"]["application/json"]["schema"], document)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    ref = "9b8d71d6-49c1-4307-aefe-d91ee4b037b9"
    base = {"operationId": ref, "workflowRunId": ref, "namespace": "default"}
    intent = base | dict.fromkeys(("eventId", "sourceDispatchId", "sourceWorkerRunId"), ref)
    heartbeat = base | {
        "activityId": f"worker-run-{ref}", "activityType": "execute_worker_run", "taskQueue": "ai-res-workers",
        "principal": "WORKER_RUNTIME", "identity": "ai-res-worker-runtime", "tokenSha256": "a" * 64,
        "scheduledEventId": 20, "attempt": 2,
    }
    assert validator.is_valid(intent)
    assert validator.is_valid(intent | {"scheduledEventId": 20})
    assert validator.is_valid(heartbeat)
    assert not validator.is_valid(intent | {"scheduledEventId": None})
    assert not validator.is_valid(intent | {"attempt": 2})
    assert not validator.is_valid(heartbeat | {"outcome": "COMPLETED"})
    assert not validator.is_valid(heartbeat | {"eventId": ref})
    assert "content" not in operation["responses"]["204"]
