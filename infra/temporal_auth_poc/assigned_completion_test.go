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
	"go.temporal.io/server/common/activityissuance"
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
	start := activityissuance.Encode(nil, activityissuance.Start{RequestID: sampleID, Stamp: 7})
	handler := func(ctx context.Context, _ any) (any, error) {
		activityissuance.Record(ctx, polled.GetTaskToken(), start)
		return polled, nil
	}
	replies := 0
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		replies++
		var body workerIssuance
		if request.URL.Path != "/internal/auth-control/v1/register-worker-activity" ||
			json.NewDecoder(request.Body).Decode(&body) != nil || body.ScheduledEventID != 19 || body.Attempt != 1 ||
			body.AssignmentID != sampleID || body.Principal != "WORKER_RUNTIME" || body.TokenSHA256 == "" ||
			body.NativeStart != (activityissuance.Start{RequestID: sampleID, Stamp: 7}) {
			t.Error("native registration did not carry the exact issuance")
		}
		if replies == 1 {
			return http.StatusServiceUnavailable
		}
		return http.StatusNoContent
	})
	noCapture := func(context.Context, any) (any, error) { return polled, nil }
	if got, err := client.interceptPoll(ctx, poll, method, noCapture); got != nil || err == nil || replies != 0 {
		t.Fatal("a Worker poll without an accepted native start reached registration")
	}
	if got, err := client.interceptPoll(ctx, poll, method, handler); got != nil || err == nil || replies != 1 {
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
	recovery := proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
	recovery.ActivityType.Name = managerQARecoveryActivity
	recovery.ActivityId = managerQARecoveryPrefix + strings.TrimPrefix(activity.ActivityId, managerReviewActivityPrefix)
	recovery.RetryPolicy = &commonpb.RetryPolicy{NonRetryableErrorTypes: []string{"PermanentPlatformError"}}
	if !exactActivity(recovery, receipt, scope) || permittedManagerActivity("ManagerIntakeWorkflow", managerQARecoveryActivity) {
		t.Fatal("exact unpaid QA recovery rejected or expanded intake scope")
	}
	recovery.ActivityId = activity.ActivityId
	if exactActivity(recovery, receipt, scope) {
		t.Fatal("paid review activity ID accepted on unpaid QA recovery")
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

func TestActiveReadinessLookupExposesOnlyAnAssignedInputHash(t *testing.T) {
	ref := boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, "operation-" + sampleID, sampleID}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, ref.Operation})
	digest := sha256.Sum256(canonical)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: hex.EncodeToString(digest[:]), OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	prefix := activeReadinessLookupPrefix + sampleID
	for _, suffix := range []string{"/1", "/2", "/3", "/01"} {
		attributes := &commandpb.ScheduleActivityTaskCommandAttributes{
			ActivityId: prefix + suffix, ActivityType: &commonpb.ActivityType{Name: planDispatchReadActivity},
			TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, ref),
			ScheduleToCloseTimeout: durationpb.New(30 * time.Second), StartToCloseTimeout: durationpb.New(30 * time.Second),
			RetryPolicy: &commonpb.RetryPolicy{NonRetryableErrorTypes: []string{"PermanentPlatformError"}},
		}
		if exactActivity(attributes, receipt, scope) != (suffix == "/1" || suffix == "/2") {
			t.Fatalf("unexpected scheduling authority for %s", suffix)
		}
		attributes.ScheduleToCloseTimeout = durationpb.New(time.Minute)
		if exactActivity(attributes, receipt, scope) {
			t.Fatal("active readiness lookup allowed to exceed its budget")
		}
	}
	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, prefix+"/1", planDispatchReadActivity, 1, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		if request.URL.Path != "/internal/auth-control/v1/check-task" {
			t.Error("active readiness lookup attempted to authorize another action")
			return http.StatusForbidden
		}
		return http.StatusNoContent
	})
	readinessHash, badHash := strings.Repeat("a", 64), strings.Repeat("0", 63)
	for i, lookup := range []planDispatchReadinessLookup{
		{planDispatchLookup{nil, sampleID}, &readinessHash},
		{planDispatchLookup{nil, sampleID}, nil},
		{planDispatchLookup{&workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}, sampleID}, nil},
		{planDispatchLookup{nil, sampleID}, &badHash},
		{planDispatchLookup{nil, "foreign"}, &readinessHash},
	} {
		result := &workflowservice.RespondActivityTaskCompletedRequest{
			Identity: managerRPCIdentity, Namespace: namespace, TaskToken: token, Result: commandPayload(t, lookup),
		}
		if accepted, available := client.allowActivityCompletion(t.Context(), result); !available || accepted != (i < 2) {
			t.Fatalf("unexpected completion authority for active readiness result %d", i)
		}
	}
}

func TestActiveHandoffLookupBindsExactWakeAndSource(t *testing.T) {
	const wake = "ad921637-0a7b-4fa7-a544-43b2ea1af771"
	const source = "377ad908-6270-4187-8c82-742525829686"
	const successor = "2f5d65f3-41c7-4f07-b309-dd14d77e4792"
	activityID := activeHandoffLookupPrefix + wake + "/" + source
	ref := boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, "operation-" + sampleID, sampleID}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, ref.Operation})
	digest := sha256.Sum256(canonical)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: hex.EncodeToString(digest[:]), OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	attributes := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: activityID, ActivityType: &commonpb.ActivityType{Name: planDispatchReadActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, ref),
		ScheduleToCloseTimeout: durationpb.New(30 * time.Second), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{NonRetryableErrorTypes: []string{"PermanentPlatformError"}},
	}
	if !exactActivity(attributes, receipt, scope) {
		t.Fatal("exact active HANDOFF lookup was rejected")
	}
	for _, suffix := range []string{"/2", "/extra", "/1", "/3", "/2/2"} {
		attributes.ActivityId = activityID + suffix
		if exactActivity(attributes, receipt, scope) != (suffix == "/2") {
			t.Fatalf("unexpected active HANDOFF scheduling authority for %s", suffix)
		}
	}
	attributes.ActivityId = activityID + "/2"
	attributes.ScheduleToCloseTimeout = durationpb.New(time.Minute)
	if exactActivity(attributes, receipt, scope) {
		t.Fatal("active HANDOFF lookup allowed to exceed its budget")
	}

	token, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, activityID+"/2", planDispatchReadActivity, 1, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	for _, status := range []int{http.StatusNoContent, http.StatusForbidden, http.StatusServiceUnavailable} {
		client := workerAuthorizationTestClient(t, func(request *http.Request) int {
			switch request.URL.Path {
			case "/internal/auth-control/v1/check-task":
				return http.StatusNoContent
			case "/internal/auth-control/v1/authorize-plan-dispatch-wake":
				var intent map[string]string
				if err := json.NewDecoder(request.Body).Decode(&intent); err != nil ||
					intent["expectedDispatchId"] != sampleID || intent["sourceWorkerRunId"] != source ||
					intent["eventId"] != wake || intent["invalidatedAssignmentId"] != "" ||
					intent["operationId"] != sampleID || intent["workflowRunId"] != sampleID || intent["namespace"] != namespace {
					t.Error("completion did not request the exact wake, source and dispatch")
					return http.StatusForbidden
				}
				return status
			case "/internal/auth-control/v1/authorize-worker-schedule":
				if status != http.StatusNoContent {
					t.Error("dispatch was checked after witness denial")
				}
				return http.StatusNoContent
			default:
				t.Error("completion requested an unexpected authority")
				return http.StatusForbidden
			}
		})
		dispatch := workerDispatch{
			AssignmentID: sampleID, OperationID: sampleID, ReadinessEvaluationID: sampleID,
			RunGrantID: sampleID, WorkerRunID: successor,
		}
		result := &workflowservice.RespondActivityTaskCompletedRequest{
			Identity: managerRPCIdentity, Namespace: namespace, TaskToken: token,
			Result: commandPayload(t, planDispatchReadinessLookup{planDispatchLookup{&dispatch, sampleID}, nil}),
		}
		accepted, available := client.allowActivityCompletion(t.Context(), result)
		if available != (status != http.StatusServiceUnavailable) || accepted != available {
			t.Fatalf("unexpected completion authority for witness response %d", status)
		}
		if status == http.StatusForbidden {
			var waiting planDispatchLookup
			if !exactTaskPayload(result.GetResult(), &waiting) || waiting.Dispatch != nil || waiting.OperationID != sampleID {
				t.Fatal("witness denial left an unverified dispatch in the history")
			}
		}
		if status == http.StatusNoContent {
			var lookup planDispatchReadinessLookup
			if !exactTaskPayload(result.GetResult(), &lookup) || lookup.Dispatch == nil || lookup.Dispatch.WorkerRunID != successor {
				t.Fatal("the exact successor did not survive the witness check")
			}
		}
		dispatch.WorkerRunID = source
		result.Result = commandPayload(t, planDispatchReadinessLookup{planDispatchLookup{&dispatch, sampleID}, nil})
		if accepted, available := client.allowActivityCompletion(t.Context(), result); accepted || !available {
			t.Fatal("the source was accepted as its own successor")
		}
	}
	malformed, err := tasktoken.NewSerializer().Serialize(tasktoken.NewActivityTaskToken(
		sampleID, "operation-"+sampleID, sampleID, 19, activityID+"/3", planDispatchReadActivity, 1, nil, 0,
	))
	if err != nil {
		t.Fatal(err)
	}
	client := workerAuthorizationTestClient(t, func(request *http.Request) int {
		if request.URL.Path != "/internal/auth-control/v1/check-task" {
			t.Error("malformed HANDOFF completion requested another authority")
			return http.StatusForbidden
		}
		return http.StatusNoContent
	})
	result := &workflowservice.RespondActivityTaskCompletedRequest{
		Identity: managerRPCIdentity, Namespace: namespace, TaskToken: malformed,
		Result: commandPayload(t, planDispatchLookup{nil, sampleID}),
	}
	if accepted, available := client.allowActivityCompletion(t.Context(), result); accepted || !available {
		t.Fatal("malformed HANDOFF completion fell through to an ordinary dispatch lookup")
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
	if managerReviewPatchID(patch, scope) == "" {
		t.Fatal("exact review patch rejected")
	}
	for _, id := range []string{managerReadinessPatch, managerReviewTerminalRecheckPatch, replacementDispatchPatch, managerCoordinationPatch, managerCoordinationReviewPatch,
		activeCoordinationReadinessPatch, activeCoordinationTimerPatch, handoffSuccessorRecoveryPatch, workerTerminalReceiptPatch} {
		current := proto.Clone(patch).(*commandpb.RecordMarkerCommandAttributes)
		current.Details["patch-data"] = commandPayload(t, struct {
			ID         string `json:"id"`
			Deprecated bool   `json:"deprecated"`
		}{id, false})
		if managerReviewPatchID(current, scope) == "" {
			t.Fatalf("exact G03 patch rejected: %s", id)
		}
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
		if managerReviewPatchID(changed, scope) != "" {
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
	searchMetadata := func(key, kind string, ids []string) *commandpb.Command {
		t.Helper()
		data, err := json.Marshal(ids)
		if err != nil {
			t.Fatal(err)
		}
		return &commandpb.Command{
			CommandType: enumspb.COMMAND_TYPE_UPSERT_WORKFLOW_SEARCH_ATTRIBUTES,
			Attributes: &commandpb.Command_UpsertWorkflowSearchAttributesCommandAttributes{
				UpsertWorkflowSearchAttributesCommandAttributes: &commandpb.UpsertWorkflowSearchAttributesCommandAttributes{
					SearchAttributes: &commonpb.SearchAttributes{IndexedFields: map[string]*commonpb.Payload{
						key: {Metadata: map[string][]byte{"encoding": []byte("json/plain"), "type": []byte(kind)}, Data: data},
					}},
				},
			},
		}
	}
	patchMetadata := searchMetadata("TemporalChangeVersion", "KeywordList", []string{managerReviewPatch, managerReadinessPatch})
	coordinationMarker := proto.Clone(marker).(*commandpb.Command)
	coordinationMarker.GetRecordMarkerCommandAttributes().Details["patch-data"] = commandPayload(t, struct {
		ID         string `json:"id"`
		Deprecated bool   `json:"deprecated"`
	}{activeCoordinationTimerPatch, false})
	coordinationMetadata := searchMetadata("TemporalChangeVersion", "KeywordList", []string{managerReviewPatch, activeCoordinationTimerPatch})
	shortTimer := proto.Clone(timer).(*commandpb.Command)
	shortTimer.GetStartTimerCommandAttributes().StartToFireTimeout = durationpb.New(time.Second)
	noncanonical := proto.Clone(patchMetadata).(*commandpb.Command)
	record := noncanonical.GetUpsertWorkflowSearchAttributesCommandAttributes().GetSearchAttributes().GetIndexedFields()["TemporalChangeVersion"]
	record.Data = append([]byte(" "), record.Data...)
	tests := []struct {
		name     string
		commands []*commandpb.Command
		allowed  bool
	}{
		{"existing marker and action", []*commandpb.Command{marker, timer}, true},
		{"SDK marker metadata and action", []*commandpb.Command{marker, patchMetadata, timer}, true},
		{"coordination timer marker and action", []*commandpb.Command{coordinationMarker, coordinationMetadata, timer}, true},
		{"coordination marker leaves timer authority fixed", []*commandpb.Command{coordinationMarker, coordinationMetadata, shortTimer}, false},
		{"metadata without marker", []*commandpb.Command{patchMetadata, timer}, false},
		{"metadata after action", []*commandpb.Command{marker, timer, patchMetadata}, false},
		{"two metadata writes", []*commandpb.Command{marker, patchMetadata, patchMetadata}, false},
		{"two markers", []*commandpb.Command{marker, marker}, false},
		{"two actions", []*commandpb.Command{marker, timer, timer}, false},
		{"late marker", []*commandpb.Command{timer, marker}, false},
		{"other attribute", []*commandpb.Command{marker, searchMetadata("CustomKeyword", "KeywordList", []string{managerReviewPatch}), timer}, false},
		{"wrong attribute type", []*commandpb.Command{marker, searchMetadata("TemporalChangeVersion", "Text", []string{managerReviewPatch}), timer}, false},
		{"missing patch", []*commandpb.Command{marker, searchMetadata("TemporalChangeVersion", "KeywordList", []string{managerReadinessPatch}), timer}, false},
		{"arbitrary patch", []*commandpb.Command{marker, searchMetadata("TemporalChangeVersion", "KeywordList", []string{managerReviewPatch, "other"}), timer}, false},
		{"duplicate patch", []*commandpb.Command{marker, searchMetadata("TemporalChangeVersion", "KeywordList", []string{managerReviewPatch, managerReviewPatch}), timer}, false},
		{"noncanonical JSON", []*commandpb.Command{marker, noncanonical, timer}, false},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			request := &workflowservice.RespondWorkflowTaskCompletedRequest{Namespace: namespace, Identity: managerRPCIdentity, TaskToken: token, Commands: test.commands}
			accepted, available := client.allowWorkflowCompletion(t.Context(), request)
			if !available || accepted != test.allowed {
				t.Fatal("review patch changed the command authority")
			}
		})
	}
	scope.WorkflowContractVersion = 1
	if managerReviewPatchID(patch, scope) != "" {
		t.Fatal("legacy Plan accepted review patch")
	}
	scope.WorkflowContractVersion, scope.WorkflowType = planWorkerWorkflowMajor, "ManagerIntakeWorkflow"
	if managerReviewPatchID(patch, scope) != "" {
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
		result := managerReceiptResult{
			Dispatch: workerDispatch{sampleID, sampleID, sampleID, sampleID, sampleID}, OperationID: sampleID, Status: phase, WorkerResultID: resultID,
		}
		request := &workflowservice.RespondActivityTaskCompletedRequest{
			TaskToken: token, Result: commandPayload(t, result), Identity: managerRPCIdentity, Namespace: namespace,
		}
		if accepted, available := client.allowActivityCompletion(t.Context(), request); !accepted || !available {
			t.Fatal("exact receipt completion rejected")
		}
		foreign := "22222222-2222-4222-a222-222222222222"
		terminal := result
		terminal.Terminal = true
		if got := exactManagerReceiptResult(commandPayload(t, terminal), sampleID, activityID); got != (phase == "WAITING") {
			t.Fatal("terminal flag did not require an exact WAITING frame without a Result")
		}
		terminal.Dispatch.WorkerRunID = foreign
		if exactManagerReceiptResult(commandPayload(t, terminal), sampleID, activityID) {
			t.Fatal("accepted terminal receipt for another Run")
		}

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

func TestAssignedReadinessUsesExactReferencesAndOneAttempt(t *testing.T) {
	start, _ := exactAssignedStart(newAssignedFixture(), namespace)
	input := managerReadinessInput{sampleID, strings.Repeat("a", 64),
		boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, input.Reference.Operation})
	digest := sha256.Sum256(canonical)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: hex.EncodeToString(digest[:]), OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	activity := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: managerReadinessPrefix + sampleID, ActivityType: &commonpb.ActivityType{Name: managerReadinessActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, input),
		ScheduleToCloseTimeout: durationpb.New(time.Minute), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{MaximumAttempts: 1},
	}
	if !exactActivity(activity, receipt, scope) || permittedManagerActivity("ManagerIntakeWorkflow", managerReadinessActivity) {
		t.Fatal("valid Plan v2 readiness rejected or intake admitted")
	}
	changed := proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
	changed.RetryPolicy.MaximumAttempts = 2
	if exactActivity(changed, receipt, scope) {
		t.Fatal("readiness scheduled with a paid retry")
	}
	changed = proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
	input.InputHash = strings.Repeat("F", 64)
	changed.Input = commandPayload(t, input)
	if exactActivity(changed, receipt, scope) {
		t.Fatal("noncanonical digest accepted")
	}
	if !exactManagerReadinessResult(commandPayload(t, map[string]any{"decision_id": nil}), activity.ActivityId) ||
		!exactManagerReadinessResult(commandPayload(t, map[string]any{"decision_id": sampleID}), activity.ActivityId) ||
		exactManagerReadinessResult(commandPayload(t, map[string]any{"decision_id": "foreign"}), activity.ActivityId) ||
		exactManagerReadinessResult(commandPayload(t, map[string]any{"decision_id": sampleID, "opinion": "READY"}), activity.ActivityId) {
		t.Fatal("readiness completion did not require an exact references-only receipt")
	}
}

func TestPlanReadinessLookupDoesNotAdmitContentOrDispatch(t *testing.T) {
	client := &nativeAuthorizationClient{}
	receipt := nativeTaskReceipt{OperationID: sampleID}
	digest := strings.Repeat("a", 64)
	lookup := planDispatchLookup{OperationID: sampleID}
	for _, output := range []any{lookup, planDispatchReadinessLookup{lookup, nil}, planDispatchReadinessLookup{lookup, &digest}} {
		request := &workflowservice.RespondActivityTaskCompletedRequest{Result: commandPayload(t, output)}
		if accepted, _ := client.allowPlanDispatchResult(t.Context(), request, receipt); !accepted {
			t.Fatal("valid waiting/readiness result rejected")
		}
	}
	for _, output := range []any{
		planDispatchReadinessLookup{planDispatchLookup{&workerDispatch{}, sampleID}, &digest},
		map[string]any{"dispatch": nil, "operation_id": sampleID, "readiness_input_hash": digest, "criteria": "foreign text"},
	} {
		request := &workflowservice.RespondActivityTaskCompletedRequest{Result: commandPayload(t, output)}
		if accepted, _ := client.allowPlanDispatchResult(t.Context(), request, receipt); accepted {
			t.Fatal("unexpected content or both alternatives admitted")
		}
	}
}

func TestCoordinationResolutionUsesExactEventAndCompactReceipt(t *testing.T) {
	start, _ := exactAssignedStart(newAssignedFixture(), namespace)
	ref := boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, ref.Operation})
	digest := sha256.Sum256(canonical)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: hex.EncodeToString(digest[:]), OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	activity := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: managerCoordinationPrefix + sampleID + "/1", ActivityType: &commonpb.ActivityType{Name: managerCoordinationActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, managerCoordinationInput{sampleID, ref}),
		ScheduleToCloseTimeout: durationpb.New(30 * time.Second), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{NonRetryableErrorTypes: []string{"PermanentPlatformError"}},
	}
	if !exactActivity(activity, receipt, scope) || permittedManagerActivity("ManagerIntakeWorkflow", managerCoordinationActivity) {
		t.Fatal("valid coordination scheduling rejected or legacy intake admitted")
	}
	foreign := proto.Clone(activity).(*commandpb.ScheduleActivityTaskCommandAttributes)
	foreign.Input = commandPayload(t, managerCoordinationInput{"11111111-1111-4111-8111-111111111111", ref})
	if exactActivity(foreign, receipt, scope) {
		t.Fatal("foreign event accepted")
	}
	id := sampleID
	result := managerCoordinationResult{&id, sampleID, sampleID, &id, "PENDING"}
	if !exactManagerCoordinationResult(commandPayload(t, result), receipt.OperationID, activity.ActivityId) {
		t.Fatal("exact result rejected")
	}
	result.Status = "UNAVAILABLE"
	if exactManagerCoordinationResult(commandPayload(t, result), receipt.OperationID, activity.ActivityId) {
		t.Fatal("unavailable receipt leaked request references")
	}
}

func TestCoordinationReviewBoundAndSingleAttempt(t *testing.T) {
	start, _ := exactAssignedStart(newAssignedFixture(), namespace)
	ref := boundActivityInput{sampleID, assignedOperation{sampleID, sampleID, sampleID}, start.WorkflowID, sampleID}
	canonical, _ := json.Marshal(assignedInput{sampleID, planWorkerWorkflowMajor, ref.Operation})
	digest := sha256.Sum256(canonical)
	scope := workflowTaskContext{AssignmentID: sampleID, WorkflowType: "PlanExecutionWorkflow",
		WorkflowContractVersion: planWorkerWorkflowMajor, InputSha256: hex.EncodeToString(digest[:]), OperationStatus: "RUNNING"}
	receipt := nativeTaskReceipt{OperationID: sampleID, WorkflowRunID: sampleID}
	activity := &commandpb.ScheduleActivityTaskCommandAttributes{
		ActivityId: managerCoordinationReviewPrefix + sampleID + "/1", ActivityType: &commonpb.ActivityType{Name: managerCoordinationReviewActivity},
		TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue}, Input: commandPayload(t, managerCoordinationInput{sampleID, ref}),
		ScheduleToCloseTimeout: durationpb.New(30 * time.Second), StartToCloseTimeout: durationpb.New(30 * time.Second),
		RetryPolicy: &commonpb.RetryPolicy{MaximumAttempts: 1},
	}
	if !exactActivity(activity, receipt, scope) || permittedManagerActivity("ManagerIntakeWorkflow", managerCoordinationReviewActivity) {
		t.Fatal("valid Plan v2 review rejected or intake admitted")
	}
	activity.RetryPolicy.MaximumAttempts = 2
	if exactActivity(activity, receipt, scope) {
		t.Fatal("review scheduled with a paid retry")
	}
	activity.RetryPolicy.MaximumAttempts = 1
	activity.ScheduleToCloseTimeout = durationpb.New(time.Minute)
	if exactActivity(activity, receipt, scope) {
		t.Fatal("oversized coordination schedule admitted")
	}
	for _, outcome := range []struct {
		status string
		id     any
		ok     bool
	}{
		{"RECORDED", sampleID, true}, {"RECORDED", nil, false},
		{"PREFLIGHT_WAITING", nil, true}, {"PREFLIGHT_WAITING", sampleID, false},
		{"SKIPPED", nil, true}, {"SKIPPED", sampleID, false}, {"APPROVE", nil, false},
	} {
		result := commandPayload(t, map[string]any{
			"decision_id": outcome.id, "event_id": sampleID, "operation_id": sampleID, "status": outcome.status,
		})
		if exactManagerCoordinationDecision(result, sampleID, activity.ActivityId) != outcome.ok {
			t.Fatalf("unexpected review receipt admitted for %s", outcome.status)
		}
	}
}
