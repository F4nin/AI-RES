package main

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	commandpb "go.temporal.io/api/command/v1"
	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	failurepb "go.temporal.io/api/failure/v1"
	taskqueuepb "go.temporal.io/api/taskqueue/v1"
	"go.temporal.io/api/workflowservice/v1"
	tokenspb "go.temporal.io/server/api/token/v1"
	"go.temporal.io/server/common/authorization"
	"go.temporal.io/server/common/tasktoken"
	"google.golang.org/grpc"
	"google.golang.org/protobuf/encoding/protowire"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/types/known/durationpb"
)

func workerAuthorizationTestClient(t *testing.T, handle func(*http.Request) int) *nativeAuthorizationClient {
	t.Helper()
	server := httptest.NewTLSServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		response.WriteHeader(handle(request))
	}))
	t.Cleanup(server.Close)
	return &nativeAuthorizationClient{
		origin: server.URL, key: ed25519.NewKeyFromSeed(make([]byte, ed25519.SeedSize)), http: server.Client(),
	}
}

func TestWorkerScheduleUsesExactPlanAuthority(t *testing.T) {
	dispatch := workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}
	scheduled := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: "worker-run-" + sampleID, ActivityType: &commonpb.ActivityType{Name: assignedWorkerActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedWorkerQueue}, Input: commandPayload(t, dispatch),
		ScheduleToCloseTimeout: durationpb.New(time.Minute), StartToCloseTimeout: durationpb.New(30 * time.Second),
		HeartbeatTimeout: durationpb.New(5 * time.Second), RetryPolicy: &commonpb.RetryPolicy{MaximumAttempts: 2},
	}
	receipt := nativeTaskReceipt{Namespace: namespace, OperationID: sampleID, WorkflowRunID: sampleID}
	scope := workflowTaskContext{WorkflowType: "PlanExecutionWorkflow", WorkflowContractVersion: planWorkerWorkflowMajor, OperationStatus: "RUNNING"}
	if _, ok := exactWorkerSchedule(scheduled, receipt, scope); !ok {
		t.Fatal("exact worker schedule rejected")
	}
	scope.WorkflowContractVersion = 1
	if _, ok := exactWorkerSchedule(scheduled, receipt, scope); ok {
		t.Fatal("legacy Plan can schedule a worker")
	}
	scope.WorkflowType = "ManagerIntakeWorkflow"
	if _, ok := exactWorkerSchedule(scheduled, receipt, scope); ok {
		t.Fatal("intake can schedule a worker")
	}
	scope.WorkflowType = "PlanExecutionWorkflow"
	scope.WorkflowContractVersion = planWorkerWorkflowMajor
	scheduled.RequestEagerExecution = true
	if _, ok := exactWorkerSchedule(scheduled, receipt, scope); ok {
		t.Fatal("eager execution bypasses issuance")
	}
	scheduled.RequestEagerExecution = false
	token, err := tasktoken.NewSerializer().Serialize(&tokenspb.Task{
		WorkflowId: "operation-" + sampleID, RunId: sampleID, ScheduledEventId: 3,
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, status := range []int{http.StatusNoContent, http.StatusForbidden, http.StatusServiceUnavailable, http.StatusBadGateway} {
		server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			switch r.URL.Path {
			case "/internal/auth-control/v1/workflow-task-context":
				if status == http.StatusBadGateway {
					w.WriteHeader(status)
					return
				}
				_ = json.NewEncoder(w).Encode(workflowTaskContext{AssignmentID: sampleID, WorkflowContractVersion: planWorkerWorkflowMajor,
					WorkflowType: "PlanExecutionWorkflow", OperationStatus: "RUNNING", InputSha256: strings.Repeat("0", 64)})
			case "/internal/auth-control/v1/authorize-worker-schedule":
				var body workerSchedule
				if json.NewDecoder(r.Body).Decode(&body) != nil || body.OperationID != sampleID ||
					body.WorkerRunID != sampleID || body.WorkflowRunID != sampleID || body.ActivityID != scheduled.ActivityId {
					t.Error("scheduled Worker authority lost a binding")
				}
				w.WriteHeader(status)
			default:
				t.Error("unexpected native authorization action")
				w.WriteHeader(http.StatusBadRequest)
			}
		}))
		client := &nativeAuthorizationClient{origin: server.URL, key: ed25519.NewKeyFromSeed(make([]byte, ed25519.SeedSize)), http: server.Client()}
		accepted, available := client.allowWorkflowCompletion(t.Context(), &workflowservice.RespondWorkflowTaskCompletedRequest{
			Namespace: namespace, Identity: managerRPCIdentity, TaskToken: token,
			Commands: []*commandpb.Command{{CommandType: enumspb.COMMAND_TYPE_SCHEDULE_ACTIVITY_TASK,
				Attributes: &commandpb.Command_ScheduleActivityTaskCommandAttributes{ScheduleActivityTaskCommandAttributes: scheduled}}},
		})
		server.Close()
		shouldBeAvailable := status == http.StatusNoContent || status == http.StatusForbidden
		if accepted != (status == http.StatusNoContent) || available != shouldBeAvailable {
			t.Fatalf("native worker schedule HTTP %d was treated as accepted=%v available=%v", status, accepted, available)
		}
	}
}

func workerToken(t *testing.T, attempt int32) []byte {
	t.Helper()
	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, "worker-run-"+sampleID, assignedWorkerActivity, attempt, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	return token
}

func TestWorkerPollRequiresDurableReceiptBeforeDeliveringToken(t *testing.T) {
	polled := &workflowservice.PollActivityTaskQueueResponse{
		TaskToken: workerToken(t, 1), WorkflowNamespace: namespace, WorkflowType: &commonpb.WorkflowType{Name: "PlanExecutionWorkflow"},
		WorkflowExecution: &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID},
		ActivityType:      &commonpb.ActivityType{Name: assignedWorkerActivity}, ActivityId: "worker-run-" + sampleID,
		Attempt: 1, Input: commandPayload(t, workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}),
	}
	ctx := context.WithValue(context.Background(), authorization.MappedClaims, &authorization.Claims{Subject: worker})
	poll := &workflowservice.PollActivityTaskQueueRequest{Namespace: namespace, Identity: workerRPCIdentity,
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedWorkerQueue, Kind: enumspb.TASK_QUEUE_KIND_NORMAL}}
	method := &grpc.UnaryServerInfo{FullMethod: workflowRPC + "PollActivityTaskQueue"}
	handler := func(context.Context, any) (any, error) { return polled, nil }
	replies := 0
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		replies++
		var body workerIssuance
		if request.URL.Path != "/internal/auth-control/v1/register-worker-activity" ||
			json.NewDecoder(request.Body).Decode(&body) != nil || body.ScheduledEventID != 19 || body.Attempt != 1 ||
			body.AssignmentID != sampleID || body.Principal != "WORKER_RUNTIME" || body.TokenSHA256 == "" {
			t.Error("native registration did not carry the exact issuance")
		}
		if replies == 1 {
			return http.StatusServiceUnavailable
		}
		return http.StatusNoContent
	})
	if got, err := client.interceptPoll(ctx, poll, method, handler); got != nil || err == nil {
		t.Fatal("task released without durable registration")
	}
	if got, err := client.interceptPoll(ctx, poll, method, handler); got != polled || err != nil {
		t.Fatal("admitted task was not delivered")
	}
	polled.Attempt = 2
	if got, err := client.interceptPoll(ctx, poll, method, handler); got != nil || err == nil || replies != 2 {
		t.Fatal("mismatched poll attempt reached registration")
	}
}

func TestWorkerRepliesUseOriginalTokenFacts(t *testing.T) {
	resultID := "22222222-2222-4222-a222-222222222222"
	token := workerToken(t, 2)
	var seen []string
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		var body workerReply
		if request.URL.Path != "/internal/auth-control/v1/check-worker-activity-reply" ||
			json.NewDecoder(request.Body).Decode(&body) != nil || body.ScheduledEventID != 19 || body.Attempt != 2 ||
			body.ActivityID != "worker-run-"+sampleID || (body.Outcome == "COMPLETED") != (body.WorkerResultID == resultID) {
			t.Error("reply did not carry the exact issued token facts")
		}
		seen = append(seen, body.Outcome)
		return http.StatusNoContent
	})
	ctx := context.Background()
	auth := exactRPC{native: client}
	verify := func(subject string, rpc string, request any) bool {
		target := &authorization.CallTarget{APIName: workflowRPC + rpc, Namespace: namespace, Request: request}
		decision, err := auth.Authorize(ctx, &authorization.Claims{Subject: subject}, target)
		return err == nil && decision.Decision == authorization.DecisionAllow
	}
	completed := &workflowservice.RespondActivityTaskCompletedRequest{
		Identity: workerRPCIdentity, Namespace: namespace, TaskToken: token, Result: commandPayload(t, workerResult{resultID, sampleID}),
	}
	if verify(manager, "RespondActivityTaskCompleted", completed) || !verify(worker, "RespondActivityTaskCompleted", completed) {
		t.Fatal("completion accepted outside the Worker identity")
	}
	completed.Result = commandPayload(t, workerResult{resultID, resultID})
	if verify(worker, "RespondActivityTaskCompleted", completed) {
		t.Fatal("completion for a different WorkerRun accepted")
	}
	failed := &workflowservice.RespondActivityTaskFailedRequest{
		Identity: workerRPCIdentity, Namespace: namespace, TaskToken: token,
		LastHeartbeatDetails: &commonpb.Payloads{},
		Failure: &failurepb.Failure{
			Message: "worker execution failed", StackTrace: "fixture-private",
			FailureInfo: &failurepb.Failure_ApplicationFailureInfo{
				ApplicationFailureInfo: &failurepb.ApplicationFailureInfo{Type: "WorkerExecutionError", NonRetryable: true},
			},
		},
	}
	if !verify(worker, "RespondActivityTaskFailed", failed) || failed.GetFailure().GetStackTrace() != "" {
		t.Fatal("fixed failure was denied or its stack was forwarded")
	}
	cancel := &workflowservice.RespondActivityTaskCanceledRequest{Identity: workerRPCIdentity, Namespace: namespace, TaskToken: token}
	if !verify(worker, "RespondActivityTaskCanceled", cancel) {
		t.Fatal("issued worker cancellation was denied")
	}
	heartbeat := &workflowservice.RecordActivityTaskHeartbeatRequest{Identity: workerRPCIdentity, Namespace: namespace, TaskToken: token}
	if !verify(worker, "RecordActivityTaskHeartbeat", heartbeat) {
		t.Fatal("issued worker heartbeat was denied")
	}
	heartbeat.Details = commandPayload(t, "fixture-private")
	if verify(worker, "RecordActivityTaskHeartbeat", heartbeat) ||
		verify(worker, "RespondActivityTaskCompletedById", completed) ||
		len(seen) != 4 {
		t.Fatal("non-empty heartbeat or a non-assigned reply reached native authorization")
	}
}

func commandPayload(t *testing.T, value any) *commonpb.Payloads {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return &commonpb.Payloads{Payloads: []*commonpb.Payload{{
		Data: raw, Metadata: map[string][]byte{"encoding": []byte("json/plain")},
	}}}
}

func TestAssignedActivityPreservesExactInputBinding(t *testing.T) {
	start, ok := exactAssignedStart(newAssignedFixture(), namespace)
	if !ok {
		t.Fatal("invalid start fixture")
	}
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: start.WorkflowType,
		WorkflowContractVersion: start.WorkflowContractVersion, InputSha256: start.InputSha256, OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	input := boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}
	scheduled := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: "1", ActivityType: &commonpb.ActivityType{Name: "complete_manager_intake"},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, input),
		ScheduleToCloseTimeout: durationpb.New(time.Minute), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{MaximumAttempts: 1},
	}
	if !exactActivity(scheduled, receipt, scope) {
		t.Fatal("exact activity rejected")
	}
	nested := protowire.AppendString(protowire.AppendTag(nil, 20, protowire.BytesType), "fixture")
	for _, duration := range []*durationpb.Duration{scheduled.StartToCloseTimeout, scheduled.ScheduleToCloseTimeout} {
		duration.ProtoReflect().SetUnknown(nested)
		if exactActivity(scheduled, receipt, scope) {
			t.Fatal("activity with unexpected duration metadata accepted")
		}
		duration.ProtoReflect().SetUnknown(nil)
	}
	input.Operation.ProjectID = "22222222-2222-4222-a222-222222222222"
	scheduled.Input = commandPayload(t, input)
	if exactActivity(scheduled, receipt, scope) {
		t.Fatal("activity with a substituted tenant reference accepted")
	}
}

func TestPollDisallowsEmbeddedHeartbeatAndVersioning(t *testing.T) {
	workflow := &workflowservice.PollWorkflowTaskQueueRequest{Identity: managerRPCIdentity, Namespace: namespace,
		TaskQueue:                 &taskqueuepb.TaskQueue{Name: assignedManagerQueue},
		WorkerVersionCapabilities: &commonpb.WorkerVersionCapabilities{BuildId: managerBuild},
	}
	if !exactWorkflowPoll(workflow) {
		t.Fatal("pinned worker build rejected")
	}
	key := protowire.AppendString(protowire.AppendTag(nil, 8, protowire.BytesType), sampleID)
	pool := protowire.AppendVarint(protowire.AppendTag(nil, 1, protowire.VarintType), 5)
	compatibility := protowire.AppendBytes(protowire.AppendTag(key, 11, protowire.BytesType), pool)
	workflow.ProtoReflect().SetUnknown(compatibility)
	if !exactWorkflowPoll(workflow) || len(workflow.ProtoReflect().GetUnknown()) != 0 {
		t.Fatal("known SDK poller metadata was not removed")
	}
	workflow.WorkerVersionCapabilities.UseVersioning = true
	if exactWorkflowPoll(workflow) {
		t.Fatal("workflow poll can change version routing")
	}
	activity := &workflowservice.PollActivityTaskQueueRequest{Identity: managerRPCIdentity, Namespace: namespace,
		TaskQueue:                 &taskqueuepb.TaskQueue{Name: assignedManagerQueue},
		WorkerVersionCapabilities: &commonpb.WorkerVersionCapabilities{BuildId: "unexpected-build"},
	}
	if exactActivityPoll(activity) {
		t.Fatal("activity poll can submit an arbitrary build identity")
	}
	heartbeat := workflow.ProtoReflect().Descriptor().Fields().ByName("worker_heartbeat")
	workflow.WorkerVersionCapabilities.UseVersioning = false
	workflow.ProtoReflect().Mutable(heartbeat)
	if exactWorkflowPoll(workflow) {
		t.Fatal("embedded worker heartbeat reached the frontend")
	}
}

func TestTerminalWorkflowResultMatchesDomainOperation(t *testing.T) {
	result := commandPayload(t, operationState{sampleID, "SUCCEEDED"})
	if !exactTerminalStatus(result, sampleID, "SUCCEEDED") || exactTerminalStatus(result, sampleID, "FAILED") {
		t.Fatal("workflow terminal result does not follow the domain Operation")
	}
	if exactTerminalStatus(commandPayload(t, operationState{sampleID, "RUNNING"}), sampleID, "RUNNING") {
		t.Fatal("workflow completed while its Operation is still running")
	}
}

func TestOnlyTheKnownSdkWorkerInstanceFieldCanBeDiscarded(t *testing.T) {
	request := new(workflowservice.RespondWorkflowTaskCompletedRequest).ProtoReflect()
	key := protowire.AppendString(protowire.AppendTag(nil, 19, protowire.BytesType), sampleID)
	request.SetUnknown(key)
	if !discardWorkerInstanceKey(request, 19) || len(request.GetUnknown()) != 0 {
		t.Fatal("known SDK compatibility field was not removed")
	}
	for _, input := range [][]byte{
		protowire.AppendString(protowire.AppendTag(nil, 20, protowire.BytesType), sampleID),
		protowire.AppendString(protowire.AppendTag(nil, 19, protowire.BytesType), "not-a-uuid"),
		append(append([]byte{}, key...), key...),
	} {
		request.SetUnknown(input)
		if discardWorkerInstanceKey(request, 19) {
			t.Fatal("unexpected compatibility metadata accepted")
		}
	}
}

func TestPlanDispatchCompletionChecksReceiptAndWorkerAuthority(t *testing.T) {
	tokenFor := func(activity string) []byte {
		token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
			sampleID, "operation-"+sampleID, sampleID, 19, "1", activity, 1, nil, 0,
		))
		if err != nil {
			t.Fatal(err)
		}
		return token
	}
	read := tokenFor(planDispatchReadActivity)
	legacy := tokenFor("prepare_plan_tasks")
	binding := &workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}
	ready := commandPayload(t, planDispatchLookup{binding, sampleID})
	waiting := commandPayload(t, planDispatchLookup{nil, sampleID})
	scheduleStatus := http.StatusNoContent
	registered := true
	scheduled := 0
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		switch request.URL.Path {
		case "/internal/auth-control/v1/check-task":
			if registered {
				return http.StatusNoContent
			}
		case "/internal/auth-control/v1/authorize-worker-schedule":
			scheduled++
			var schedule workerSchedule
			if json.NewDecoder(request.Body).Decode(&schedule) != nil || schedule.OperationID != sampleID ||
				schedule.WorkflowRunID != sampleID || schedule.WorkerRunID != sampleID || schedule.ActivityID != workerActivityPrefix+sampleID {
				t.Error("wrong Worker schedule binding")
			}
			return scheduleStatus
		default:
			t.Error("unexpected native action")
		}
		return http.StatusForbidden
	})
	complete := func(token []byte, result *commonpb.Payloads) (*commonpb.Payloads, bool) {
		request := &workflowservice.RespondActivityTaskCompletedRequest{
			TaskToken: token, Result: result, Identity: managerRPCIdentity, Namespace: namespace,
		}
		accepted, available := client.allowActivityCompletion(t.Context(), request)
		if !available {
			t.Fatal("unexpected unavailable authorization")
		}
		return request.GetResult(), accepted
	}
	if _, ok := complete(read, waiting); !ok {
		t.Fatal("bound waiting result rejected")
	}
	if result, ok := complete(read, ready); !ok || result != ready {
		t.Fatal("authorized ready result rejected")
	}
	if _, ok := complete(legacy, ready); ok || scheduled != 1 {
		t.Fatal("unrelated Activity accepted a dispatch result")
	}
	scheduleStatus = http.StatusForbidden
	if result, ok := complete(read, ready); !ok || scheduled != 2 || !proto.Equal(result, waiting) {
		t.Fatal("stale Worker authority was not reduced to a waiting result")
	}
	scheduleStatus = http.StatusServiceUnavailable
	request := &workflowservice.RespondActivityTaskCompletedRequest{
		TaskToken: read, Result: ready, Identity: managerRPCIdentity, Namespace: namespace,
	}
	if accepted, available := client.allowActivityCompletion(t.Context(), request); accepted || available || request.GetResult() != ready {
		t.Fatal("authority outage was not retryable, or modified the result")
	}
	registered = false
	if _, ok := complete(read, ready); ok || scheduled != 3 {
		t.Fatal("an unregistered Activity returned a result")
	}
}

func TestManagerReviewActivityExactBindingAndSinglePaidAttempt(t *testing.T) {
	start, _ := exactAssignedStart(newAssignedFixture(), namespace)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: start.InputSha256, OperationStatus: "RUNNING"}
	input := managerReviewInput{sampleID, managerReviewSource{sampleID, sampleID},
		boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, input.Reference.Operation})
	digest := sha256.Sum256(canonical)
	scope.InputSha256 = hex.EncodeToString(digest[:])
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	activity := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId:   managerReviewActivityPrefix + sampleID + "/" + sampleID + "/" + sampleID + "/1",
		ActivityType: &commonpb.ActivityType{Name: managerReviewActivity}, TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue},
		Input: commandPayload(t, input), ScheduleToCloseTimeout: durationpb.New(time.Minute),
		StartToCloseTimeout: durationpb.New(30 * time.Second), RetryPolicy: &commonpb.RetryPolicy{MaximumAttempts: 1},
	}
	if !permittedManagerActivity("PlanExecutionWorkflow", managerReviewActivity) || permittedManagerActivity("ManagerIntakeWorkflow", managerReviewActivity) ||
		!exactActivity(activity, receipt, scope) {
		t.Fatal("exact Plan v2 review rejected or expanded intake scope")
	}
	for _, mutation := range []func(*commandpb.ScheduleActivityTaskCommandAttributes){
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.RetryPolicy.MaximumAttempts = 2 },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.ActivityId += "bad" },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.ActivityId = "1" },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			value.Input = commandPayload(t, input.Reference)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Receipt.WorkerResultID = "22222222-2222-4222-a222-222222222222"
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Reference.Operation.ProjectID = "22222222-2222-4222-a222-222222222222"
			value.Input = commandPayload(t, changed)
		},
	} {
		changed := proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
		mutation(changed)
		if exactActivity(changed, receipt, scope) {
			t.Fatal("mutated Manager review binding accepted")
		}
	}
	scope.WorkflowContractVersion = 1
	if exactActivity(activity, receipt, scope) {
		t.Fatal("legacy Plan major accepted review")
	}
}

func TestManagerReviewCompletionBindsExactIssuedActivityReferences(t *testing.T) {
	activityID := managerReviewActivityPrefix + sampleID + "/" + sampleID + "/" + sampleID + "/1"
	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, activityID, managerReviewActivity, 1, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		if request.URL.Path != "/internal/auth-control/v1/check-task" {
			t.Error("review introduced an unexpected native action")
		}
		return http.StatusNoContent
	})
	for _, phase := range []string{"WAITING", "SKIPPED", "RECORDED"} {
		var decision *string
		if phase == "RECORDED" {
			id := sampleID
			decision = &id
		}
		result := managerReviewResult{decision, sampleID, phase, sampleID, sampleID}
		request := &workflowservice.RespondActivityTaskCompletedRequest{
			TaskToken: token, Result: commandPayload(t, result), Identity: managerRPCIdentity, Namespace: namespace,
		}
		if accepted, available := client.allowActivityCompletion(t.Context(), request); !accepted || !available {
			t.Fatal("exact compact review receipt rejected")
		}
		for _, field := range []string{"operation", "run", "result", "decision", "status"} {
			changed := result
			foreign := "22222222-2222-4222-a222-222222222222"
			switch field {
			case "operation":
				changed.OperationID = foreign
			case "run":
				changed.WorkerRunID = foreign
			case "result":
				changed.WorkerResultID = foreign
			case "decision":
				changed.DecisionID = &foreign
			case "status":
				changed.Status = "APPROVED"
			}
			request.Result = commandPayload(t, changed)
			if accepted, _ := client.allowActivityCompletion(t.Context(), request); accepted {
				t.Fatalf("foreign %s accepted in review receipt", field)
			}
		}
	}
}

func TestManagerReviewPatchPermitsOnlyOneExactMarkerAndExistingCommand(t *testing.T) {
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: strings.Repeat("0", 64), OperationStatus: "RUNNING"}
	patch := &commandpb.RecordMarkerCommandAttributes{MarkerName: "core_patch", Details: map[string]*commonpb.Payloads{
		"patch-data": commandPayload(t, struct {
			ID         string `json:"id"`
			Deprecated bool   `json:"deprecated"`
		}{managerReviewPatch, false}),
	}}
	if !exactManagerReviewPatch(patch, scope) {
		t.Fatal("exact review patch rejected")
	}
	for _, mutate := range []func(*commandpb.RecordMarkerCommandAttributes){
		func(value *commandpb.RecordMarkerCommandAttributes) { value.MarkerName = "arbitrary" },
		func(value *commandpb.RecordMarkerCommandAttributes) {
			value.Details["other"] = commandPayload(t, "extra")
		},
		func(value *commandpb.RecordMarkerCommandAttributes) {
			value.Details["patch-data"] = commandPayload(t, map[string]any{"id": managerReviewPatch + "-other", "deprecated": false})
		},
		func(value *commandpb.RecordMarkerCommandAttributes) {
			value.Details["patch-data"] = commandPayload(t, map[string]any{"id": managerReviewPatch, "deprecated": true})
		},
	} {
		changed := proto.Clone(patch).(*commandpb.RecordMarkerCommandAttributes)
		mutate(changed)
		if exactManagerReviewPatch(changed, scope) {
			t.Fatal("arbitrary marker expanded the review patch scope")
		}
	}
	token, err := tasktoken.NewSerializer().Serialize(&tokenspb.Task{WorkflowId: "operation-" + sampleID, RunId: sampleID, ScheduledEventId: 3})
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/internal/auth-control/v1/workflow-task-context" {
			t.Error("unexpected patch authorization action")
		}
		_ = json.NewEncoder(w).Encode(scope)
	}))
	defer server.Close()
	client := &nativeAuthorizationClient{origin: server.URL, key: ed25519.NewKeyFromSeed(make([]byte, ed25519.SeedSize)), http: server.Client()}
	marker := &commandpb.Command{CommandType: enumspb.COMMAND_TYPE_RECORD_MARKER,
		Attributes: &commandpb.Command_RecordMarkerCommandAttributes{RecordMarkerCommandAttributes: patch}}
	timer := &commandpb.Command{CommandType: enumspb.COMMAND_TYPE_START_TIMER,
		Attributes: &commandpb.Command_StartTimerCommandAttributes{StartTimerCommandAttributes: &commandpb.StartTimerCommandAttributes{
			TimerId: "1", StartToFireTimeout: durationpb.New(30 * time.Second),
		}}}
	for index, commands := range [][]*commandpb.Command{{marker, timer}, {marker, marker}, {timer, timer}, {timer, marker}, {marker, timer, timer}} {
		request := &workflowservice.RespondWorkflowTaskCompletedRequest{Namespace: namespace, Identity: managerRPCIdentity, TaskToken: token, Commands: commands}
		accepted, available := client.allowWorkflowCompletion(t.Context(), request)
		if !available || accepted != (index == 0) {
			t.Fatal("review patch loosened the one-action command boundary")
		}
	}
	scope.WorkflowContractVersion = 1
	if exactManagerReviewPatch(patch, scope) {
		t.Fatal("legacy Plan accepted review patch")
	}
	scope.WorkflowContractVersion, scope.WorkflowType = planWorkerWorkflowMajor, "ManagerIntakeWorkflow"
	if exactManagerReviewPatch(patch, scope) {
		t.Fatal("intake accepted review patch")
	}
}

func TestManagerReceiptRecoveryBindsExactDispatchAndUnpaidActivity(t *testing.T) {
	start, _ := exactAssignedStart(newAssignedFixture(), namespace)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, OperationStatus: "RUNNING"}
	dispatch := workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}
	input := managerReceiptInput{dispatch, boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, input.Reference.Operation})
	digest := sha256.Sum256(canonical)
	scope.InputSha256 = hex.EncodeToString(digest[:])
	activityID := managerReceiptActivityPrefix + sampleID + "/" + sampleID + "/" + sampleID + "/" + sampleID + "/1"
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	activity := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: activityID, ActivityType: &commonpb.ActivityType{Name: managerReceiptActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, input),
		ScheduleToCloseTimeout: durationpb.New(time.Minute), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{NonRetryableErrorTypes: []string{"PermanentPlatformError"}},
	}
	if !permittedManagerActivity("PlanExecutionWorkflow", managerReceiptActivity) || permittedManagerActivity("ManagerIntakeWorkflow", managerReceiptActivity) ||
		!exactActivity(activity, receipt, scope) {
		t.Fatal("exact unpaid receipt recovery rejected or intake authority widened")
	}
	foreign := "22222222-2222-4222-a222-222222222222"
	for _, mutation := range []func(*commandpb.ScheduleActivityTaskCommandAttributes){
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.ActivityId += "extra" },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.ActivityId = "1" },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) { value.RetryPolicy.MaximumAttempts = 1 },
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Dispatch.WorkerRunID = foreign
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Dispatch.AssignmentID = foreign
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Dispatch.ReadinessEvaluationID = foreign
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Dispatch.RunGrantID = foreign
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			changed := input
			changed.Reference.Operation.ProjectID = foreign
			value.Input = commandPayload(t, changed)
		},
		func(value *commandpb.ScheduleActivityTaskCommandAttributes) {
			value.Input = commandPayload(t, map[string]any{"dispatch": dispatch, "reference": input.Reference, "sourceText": "forbidden"})
		},
	} {
		changed := proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
		mutation(changed)
		if exactActivity(changed, receipt, scope) {
			t.Fatal("mutated or text-bearing receipt recovery accepted")
		}
	}
	scope.WorkflowContractVersion = 1
	if exactActivity(activity, receipt, scope) {
		t.Fatal("legacy Plan major accepted recovery")
	}
}

func TestManagerReceiptCompletionKeepsOnlyExactResultReference(t *testing.T) {
	activityID := managerReceiptActivityPrefix + sampleID + "/" + sampleID + "/" + sampleID + "/" + sampleID + "/1"
	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, activityID, managerReceiptActivity, 1, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		if request.URL.Path != "/internal/auth-control/v1/check-task" {
			t.Error("receipt recovery introduced unrelated native authority")
		}
		return http.StatusNoContent
	})
	for _, phase := range []string{"WAITING", "FOUND"} {
		var resultID *string
		if phase == "FOUND" {
			value := sampleID
			resultID = &value
		}
		result := managerReceiptResult{workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}, sampleID, phase, resultID}
		request := &workflowservice.RespondActivityTaskCompletedRequest{
			TaskToken: token, Result: commandPayload(t, result), Identity: managerRPCIdentity, Namespace: namespace,
		}
		if accepted, available := client.allowActivityCompletion(t.Context(), request); !accepted || !available {
			t.Fatal("exact receipt completion rejected")
		}
		foreign := "22222222-2222-4222-a222-222222222222"
		for _, mutation := range []func(*managerReceiptResult){
			func(value *managerReceiptResult) { value.OperationID = foreign },
			func(value *managerReceiptResult) { value.Dispatch.OperationID = foreign },
			func(value *managerReceiptResult) { value.Dispatch.WorkerRunID = foreign },
			func(value *managerReceiptResult) { value.Dispatch.AssignmentID = foreign },
			func(value *managerReceiptResult) { value.Dispatch.ReadinessEvaluationID = foreign },
			func(value *managerReceiptResult) { value.Dispatch.RunGrantID = foreign },
			func(value *managerReceiptResult) { value.Status = "SKIPPED" },
			func(value *managerReceiptResult) { invalid := "not-a-reference"; value.WorkerResultID = &invalid },
		} {
			changed := result
			mutation(&changed)
			request.Result = commandPayload(t, changed)
			if accepted, _ := client.allowActivityCompletion(t.Context(), request); accepted {
				t.Fatal("unbound receipt completion accepted")
			}
		}
	}
}
