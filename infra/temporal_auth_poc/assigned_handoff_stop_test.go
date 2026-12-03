package main

import (
	"crypto/ed25519"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	commandpb "go.temporal.io/api/command/v1"
	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	historypb "go.temporal.io/api/history/v1"
	taskqueuepb "go.temporal.io/api/taskqueue/v1"
	"go.temporal.io/api/workflowservice/v1"
	tokenspb "go.temporal.io/server/api/token/v1"
	"go.temporal.io/server/common/tasktoken"
)

const handoffOtherID = "ad921637-0a7b-4fa7-a544-43b2ea1af771"

func TestHandoffStopUsesOnlyExactOpenSourceHistory(t *testing.T) {
	ref := &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID}
	payload := handoffStopPayload{sampleID, handoffOtherID, sampleID}
	inbound := &workflowservice.SignalWorkflowExecutionRequest{Namespace: namespace, WorkflowExecution: ref, SignalName: handoffStopSignal,
		Input: commandPayload(t, payload), RequestId: payload.EventID}
	if intent, exact := exactHandoffStopSignal(inbound, namespace); !exact || intent.SourceDispatchID != handoffOtherID {
		t.Fatal("bound stop signal rejected")
	}
	inbound.RequestId = handoffOtherID
	if _, exact := exactHandoffStopSignal(inbound, namespace); exact {
		t.Fatal("different request ID authorized")
	}

	worker := &historypb.ActivityTaskScheduledEventAttributes{
		ActivityId: workerActivityPrefix + sampleID, ActivityType: &commonpb.ActivityType{Name: assignedWorkerActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedWorkerQueue},
		Input: commandPayload(t, workerDispatch{AssignmentID: handoffOtherID, OperationID: sampleID, ReadinessEvaluationID: sampleID,
			RunGrantID: sampleID, WorkerRunID: sampleID}),
	}
	schedule := &historypb.HistoryEvent{EventId: 20, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED,
		Attributes: &historypb.HistoryEvent_ActivityTaskScheduledEventAttributes{ActivityTaskScheduledEventAttributes: worker}}
	signal := &historypb.WorkflowExecutionSignaledEventAttributes{SignalName: handoffStopSignal, Input: inbound.Input}
	notified := &historypb.HistoryEvent{EventId: 24, EventType: enumspb.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED,
		Attributes: &historypb.HistoryEvent_WorkflowExecutionSignaledEventAttributes{WorkflowExecutionSignaledEventAttributes: signal}}
	poll := &workflowservice.PollWorkflowTaskQueueResponse{WorkflowType: &commonpb.WorkflowType{Name: "PlanExecutionWorkflow"},
		StartedEventId: 29, History: &historypb.History{Events: []*historypb.HistoryEvent{schedule, notified}}}
	base := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID, Namespace: namespace}
	if intent, outcomes := handoffStopFromHistory(poll, base); intent.ScheduledEventID != 20 || len(outcomes) != 0 {
		t.Fatal("active exact source schedule did not produce a stop witness")
	}
	signal.Input = commandPayload(t, handoffStopPayload{sampleID, sampleID, sampleID})
	if pending, outcomes := handoffStopFromHistory(poll, base); pending.ScheduledEventID != 0 || len(outcomes) != 0 {
		t.Fatal("another dispatch produced a stop witness")
	}
	signal.Input = inbound.Input
	poll.History.Events = append(poll.History.Events, &historypb.HistoryEvent{EventId: 26, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_CANCEL_REQUESTED,
		Attributes: &historypb.HistoryEvent_ActivityTaskCancelRequestedEventAttributes{ActivityTaskCancelRequestedEventAttributes: &historypb.ActivityTaskCancelRequestedEventAttributes{
			ScheduledEventId: 20,
		}}})
	if pending, outcomes := handoffStopFromHistory(poll, base); pending.ScheduledEventID != 0 || len(outcomes) != 0 {
		t.Fatal("already requested cancellation produced a second witness")
	}
	cancelled := &historypb.ActivityTaskCanceledEventAttributes{
		ScheduledEventId: 20, StartedEventId: 21, LatestCancelRequestedEventId: 25,
	}
	poll.History.Events = append(poll.History.Events, &historypb.HistoryEvent{EventId: 28, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_CANCELED,
		Attributes: &historypb.HistoryEvent_ActivityTaskCanceledEventAttributes{ActivityTaskCanceledEventAttributes: cancelled}})
	if _, outcomes := handoffStopFromHistory(poll, base); len(outcomes) != 0 {
		t.Fatal("cancellation attributed to a different request")
	}
	cancelled.LatestCancelRequestedEventId = 26
	if _, outcomes := handoffStopFromHistory(poll, base); len(outcomes) != 1 || outcomes[0].EventID != payload.EventID {
		t.Fatal("confirmed source cancellation did not produce an outcome witness")
	}

	started := &historypb.HistoryEvent{EventId: 21, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_STARTED,
		Attributes: &historypb.HistoryEvent_ActivityTaskStartedEventAttributes{ActivityTaskStartedEventAttributes: &historypb.ActivityTaskStartedEventAttributes{
			ScheduledEventId: 20, Attempt: 2, RequestId: handoffOtherID,
		}}}
	timed := &historypb.ActivityTaskTimedOutEventAttributes{
		ScheduledEventId: 20, StartedEventId: 21, RetryState: enumspb.RETRY_STATE_MAXIMUM_ATTEMPTS_REACHED,
	}
	timeout := &historypb.HistoryEvent{EventId: 22, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT,
		Attributes: &historypb.HistoryEvent_ActivityTaskTimedOutEventAttributes{ActivityTaskTimedOutEventAttributes: timed}}
	poll.History.Events = []*historypb.HistoryEvent{schedule, started, timeout, notified}
	if pending, outcomes := handoffStopFromHistory(poll, base); pending.ScheduledEventID != 0 || len(outcomes) != 1 ||
		outcomes[0].TimeoutAttempt != 2 || outcomes[0].TimeoutStartRequestID != handoffOtherID {
		t.Fatal("exact terminal timeout before signal did not prove the issued source outcome")
	}
	timed.RetryState = enumspb.RETRY_STATE_IN_PROGRESS
	if _, outcomes := handoffStopFromHistory(poll, base); len(outcomes) != 0 {
		t.Fatal("retryable timeout authorized source settlement")
	}
	timed.RetryState = enumspb.RETRY_STATE_TIMEOUT
	timed.StartedEventId = 19
	if _, outcomes := handoffStopFromHistory(poll, base); len(outcomes) != 0 {
		t.Fatal("timeout without the exact start authorized source settlement")
	}
}

func TestHandoffCancelCommandRequiresItsDerivedTaskReceipt(t *testing.T) {
	token, err := tasktoken.NewSerializer().Serialize(&tokenspb.Task{WorkflowId: "operation-" + sampleID, RunId: sampleID, ScheduledEventId: 25})
	if err != nil {
		t.Fatal(err)
	}
	base, ok := issuedTaskReceipt(token, "WORKFLOW")
	if !ok {
		t.Fatal("invalid test workflow token")
	}
	witness := handoffStopReceipt(token, base, 20)
	server := httptest.NewTLSServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		switch request.URL.Path {
		case "/internal/auth-control/v1/workflow-task-context":
			_ = json.NewEncoder(response).Encode(workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
				WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef", OperationStatus: "RUNNING"})
		case "/internal/auth-control/v1/check-task":
			var received nativeTaskReceipt
			if json.NewDecoder(request.Body).Decode(&received) == nil && received == witness {
				response.WriteHeader(http.StatusNoContent)
			} else {
				response.WriteHeader(http.StatusForbidden)
			}
		default:
			t.Error("unexpected cancellation authorization")
			response.WriteHeader(http.StatusForbidden)
		}
	}))
	t.Cleanup(server.Close)
	client := &nativeAuthorizationClient{origin: server.URL, key: ed25519.NewKeyFromSeed(make([]byte, ed25519.SeedSize)), http: server.Client()}
	target := &commandpb.RequestCancelActivityTaskCommandAttributes{ScheduledEventId: 20}
	command := &commandpb.Command{CommandType: enumspb.COMMAND_TYPE_REQUEST_CANCEL_ACTIVITY_TASK,
		Attributes: &commandpb.Command_RequestCancelActivityTaskCommandAttributes{RequestCancelActivityTaskCommandAttributes: target}}
	request := &workflowservice.RespondWorkflowTaskCompletedRequest{
		Namespace: namespace, Identity: managerRPCIdentity, TaskToken: token, Commands: []*commandpb.Command{command},
	}
	if accepted, available := client.allowWorkflowCompletion(t.Context(), request); !accepted || !available {
		t.Fatal("witnessed cancellation rejected")
	}
	target.ScheduledEventId = 21
	if accepted, available := client.allowWorkflowCompletion(t.Context(), request); accepted || !available {
		t.Fatal("cancellation targeted another scheduled Activity")
	}
	target.ScheduledEventId = 20
	request.Commands = append(request.Commands, command)
	if accepted, _ := client.allowWorkflowCompletion(t.Context(), request); accepted {
		t.Fatal("duplicate cancellation exceeded one action per Workflow Task")
	}
}

func TestHandoffHeartbeatUsesStopAuthorityOnlyAfterRegularDenial(t *testing.T) {
	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 20, workerActivityPrefix+sampleID, assignedWorkerActivity, 2, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	check := http.StatusForbidden
	stopCalls := 0
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		switch request.URL.Path {
		case "/internal/auth-control/v1/check-worker-activity-reply":
			return check
		case "/internal/auth-control/v1/" + handoffStopAction:
			stopCalls++
			var payload workerTaskToken
			if json.NewDecoder(request.Body).Decode(&payload) != nil || payload.Attempt != 2 || payload.ScheduledEventID != 20 {
				t.Error("invalid stop heartbeat token")
				return http.StatusForbidden
			}
			return http.StatusNoContent
		default:
			t.Error("unexpected heartbeat authorization")
			return http.StatusForbidden
		}
	})
	request := &workflowservice.RecordActivityTaskHeartbeatRequest{TaskToken: token, Namespace: namespace, Identity: workerRPCIdentity}
	if accepted, available := client.heartbeatWorker(t.Context(), request); !accepted || !available || stopCalls != 1 {
		t.Fatal("exact revoked source heartbeat did not use stop authority")
	}
	check = http.StatusNoContent
	if accepted, available := client.heartbeatWorker(t.Context(), request); !accepted || !available || stopCalls != 1 {
		t.Fatal("ordinary successful heartbeat attempted stop authorization")
	}
	request.Details = commandPayload(t, "unexpected content")
	if accepted, available := client.heartbeatWorker(t.Context(), request); accepted || !available || stopCalls != 1 {
		t.Fatal("payload-bearing heartbeat could access stop authority")
	}
}
