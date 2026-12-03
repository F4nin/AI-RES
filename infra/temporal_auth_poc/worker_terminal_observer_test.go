package main

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	historypb "go.temporal.io/api/history/v1"
	"go.temporal.io/api/serviceerror"
	taskqueuepb "go.temporal.io/api/taskqueue/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/authorization"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/types/known/durationpb"
	"google.golang.org/protobuf/types/known/timestamppb"
)

func terminalFixture(now time.Time) workerTerminalTicket {
	return workerTerminalTicket{
		Namespace: namespace, WorkflowRunID: sampleID, Dispatch: workerDispatch{handoffOtherID, sampleID, sampleID, sampleID, sampleID},
		ScheduledEventID: 2, Attempt: 2, ExpiresAt: now.Add(time.Second).UnixMilli(),
		ManagerAssignmentID: sampleID, StartRequestID: handoffOtherID,
	}
}

func TestWorkerTerminalTicketIsExactAndShortLived(t *testing.T) {
	now := time.Now()
	ticket := terminalFixture(now)
	public, private, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	req := &workflowservice.DescribeWorkflowExecutionRequest{Namespace: namespace,
		Execution: &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID}}
	header := terminalHeader(t, private, ticket)
	if parsed, ok := verifyWorkerTerminalTicket([]string{header}, public, req, now); !ok || parsed != ticket {
		t.Fatal("exact signed ticket rejected")
	}
	if _, ok := verifyWorkerTerminalTicket([]string{header}, nil, req, now); ok {
		t.Fatal("disabled observer accepted a ticket")
	}
	if _, ok := verifyWorkerTerminalTicket([]string{header}, public, req, now.Add(2*time.Second)); ok {
		t.Fatal("expired ticket accepted")
	}
	req.Execution.RunId = handoffOtherID
	if _, ok := verifyWorkerTerminalTicket([]string{header}, public, req, now); ok {
		t.Fatal("foreign Workflow Run accepted")
	}
}

func TestWorkerTerminalOutcomeRequiresExactFinalAttempt(t *testing.T) {
	now := time.Now().Truncate(time.Millisecond)
	ticket := terminalFixture(now)
	activity := &historypb.ActivityTaskScheduledEventAttributes{
		ActivityId:   workerActivityPrefix + ticket.Dispatch.WorkerRunID,
		ActivityType: &commonpb.ActivityType{Name: assignedWorkerActivity},
		TaskQueue:    &taskqueuepb.TaskQueue{Name: assignedWorkerQueue}, Input: commandPayload(t, ticket.Dispatch),
		ScheduleToCloseTimeout: durationpb.New(time.Minute),
	}
	start := &historypb.ActivityTaskStartedEventAttributes{ScheduledEventId: 2, Attempt: 2, RequestId: ticket.StartRequestID}
	failed := &historypb.ActivityTaskFailedEventAttributes{ScheduledEventId: 2, StartedEventId: 3, RetryState: enumspb.RETRY_STATE_MAXIMUM_ATTEMPTS_REACHED}
	parentInput := assignedInput{ticket.ManagerAssignmentID, planWorkerWorkflowMajor, assignedOperation{sampleID, sampleID, sampleID}}
	parent := &historypb.WorkflowExecutionStartedEventAttributes{
		WorkflowType: &commonpb.WorkflowType{Name: "PlanExecutionWorkflow"}, TaskQueue: &taskqueuepb.TaskQueue{Name: assignedManagerQueue},
		WorkflowId: "operation-" + ticket.Dispatch.OperationID, FirstExecutionRunId: ticket.WorkflowRunID, OriginalExecutionRunId: ticket.WorkflowRunID, Input: commandPayload(t, parentInput),
	}
	events := []*historypb.HistoryEvent{
		{EventId: 1, EventType: enumspb.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED, Attributes: &historypb.HistoryEvent_WorkflowExecutionStartedEventAttributes{WorkflowExecutionStartedEventAttributes: parent}},
		{EventId: 2, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED, EventTime: timestamppb.New(now.Add(-time.Minute)), Attributes: &historypb.HistoryEvent_ActivityTaskScheduledEventAttributes{ActivityTaskScheduledEventAttributes: activity}},
		{EventId: 3, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_STARTED, Attributes: &historypb.HistoryEvent_ActivityTaskStartedEventAttributes{ActivityTaskStartedEventAttributes: start}},
		{EventId: 4, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_FAILED, EventTime: timestamppb.New(now), Attributes: &historypb.HistoryEvent_ActivityTaskFailedEventAttributes{ActivityTaskFailedEventAttributes: failed}},
	}
	if got := finalWorkerAttempt(events, ticket); got != (workerTerminalResult{now.UnixMilli(), now.UnixMilli(), "FAILED", 3, 4}) {
		t.Fatalf("final failure not recognized: %+v", got)
	}
	failed.RetryState = enumspb.RETRY_STATE_IN_PROGRESS
	if got := finalWorkerAttempt(events, ticket); got.TerminalEventID != 0 {
		t.Fatal("failure with retry pending accepted")
	}
	events[3].EventType = enumspb.EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT
	events[3].Attributes = &historypb.HistoryEvent_ActivityTaskTimedOutEventAttributes{ActivityTaskTimedOutEventAttributes: &historypb.ActivityTaskTimedOutEventAttributes{
		ScheduledEventId: 2, StartedEventId: 3, RetryState: enumspb.RETRY_STATE_TIMEOUT,
	}}
	if got := finalWorkerAttempt(events, ticket); got != (workerTerminalResult{now.UnixMilli(), now.UnixMilli(), "TIMED_OUT", 3, 4}) {
		t.Fatalf("final timeout not recognized: %+v", got)
	}
	if got := finalWorkerAttempt(append(events, &historypb.HistoryEvent{
		EventId: 5, EventType: enumspb.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED, Attributes: &historypb.HistoryEvent_ActivityTaskScheduledEventAttributes{ActivityTaskScheduledEventAttributes: activity},
	}), ticket); got.TerminalEventID != 0 {
		t.Fatal("terminal outcome accepted after a newer schedule")
	}
	start.RequestId = sampleID
	if got := finalWorkerAttempt(events, ticket); got.TerminalEventID != 0 {
		t.Fatal("another native start request accepted")
	}
	start.RequestId = ticket.StartRequestID
	parentInput.ContractVersion = 1
	parent.Input = commandPayload(t, parentInput)
	if got := finalWorkerAttempt(events, ticket); got.TerminalEventID != 0 {
		t.Fatal("v1 workflow accepted")
	}
	parentInput.ContractVersion = planWorkerWorkflowMajor
	parent.Input = commandPayload(t, parentInput)
	start.Attempt = 1
	if got := finalWorkerAttempt(events, ticket); got.TerminalEventID != 0 {
		t.Fatal("another started attempt accepted")
	}
}

func terminalHeader(t *testing.T, private ed25519.PrivateKey, ticket workerTerminalTicket) string {
	t.Helper()
	wire, err := json.Marshal(ticket)
	if err != nil {
		t.Fatal(err)
	}
	body := base64.RawURLEncoding.EncodeToString(wire)
	sig := ed25519.Sign(private, []byte(workerTerminalDomain+body))
	return body + "." + base64.RawURLEncoding.EncodeToString(sig)
}

func TestWorkerTerminalHistoryRequiresUnbrokenBoundedPages(t *testing.T) {
	request := &workflowservice.DescribeWorkflowExecutionRequest{Namespace: namespace,
		Execution: &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID}}
	for _, tc := range []struct {
		name       string
		finalID    int64
		finalToken []byte
		accepted   bool
	}{
		{"contiguous", 2, nil, true},
		{"gap", 3, nil, false},
		{"repeated token", 2, []byte("second"), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			read := assignedHistoryReadFunc(func(_ context.Context, req *workflowservice.GetWorkflowExecutionHistoryRequest) (*workflowservice.GetWorkflowExecutionHistoryResponse, error) {
				if req.GetNamespace() != request.Namespace || req.GetExecution().GetRunId() != sampleID || !req.GetSkipArchival() {
					t.Fatal("History scope changed across pages")
				}
				if len(req.GetNextPageToken()) == 0 {
					return &workflowservice.GetWorkflowExecutionHistoryResponse{
						History: &historypb.History{Events: []*historypb.HistoryEvent{{EventId: 1}}}, NextPageToken: []byte("second"),
					}, nil
				}
				return &workflowservice.GetWorkflowExecutionHistoryResponse{
					History: &historypb.History{Events: []*historypb.HistoryEvent{{EventId: tc.finalID}}}, NextPageToken: tc.finalToken,
				}, nil
			})
			events, accepted := loadWorkerTerminalHistory(context.Background(), read, request)
			if accepted != tc.accepted || accepted && len(events) != 2 {
				t.Fatal("unexpected complete History decision")
			}
		})
	}
}

func TestWorkerTerminalRechecksBoundAuthorityAfterHistory(t *testing.T) {
	public, private, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	var checks atomic.Int32
	authority := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if req.URL.Path != "/internal/auth-control/v1/authorize-bound-status" {
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		if checks.Add(1) == 1 {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		w.WriteHeader(http.StatusForbidden)
	}))
	defer authority.Close()
	native := &nativeAuthorizationClient{origin: authority.URL, key: private, http: authority.Client(), workerTerminalKey: public}
	ticket := terminalFixture(time.Now())
	request := &workflowservice.DescribeWorkflowExecutionRequest{Namespace: namespace,
		Execution: &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID}}
	ctx := metadata.NewIncomingContext(context.Background(), metadata.Pairs(workerTerminalHeader, terminalHeader(t, private, ticket)))
	ctx = context.WithValue(ctx, authorization.MappedClaims, &authorization.Claims{Subject: observer})
	reader := assignedHistoryReadFunc(func(ctx context.Context, req *workflowservice.GetWorkflowExecutionHistoryRequest) (*workflowservice.GetWorkflowExecutionHistoryResponse, error) {
		if len(workerTerminalHeaderValues(ctx)) != 0 {
			t.Fatal("signed ticket reached History")
		}
		return &workflowservice.GetWorkflowExecutionHistoryResponse{
			History: &historypb.History{Events: []*historypb.HistoryEvent{{EventId: 1}}},
		}, nil
	})
	response, err := native.interceptWorkerTerminal(ctx, request,
		&grpc.UnaryServerInfo{FullMethod: workflowRPC + "DescribeWorkflowExecution", Server: reader},
		func(context.Context, any) (any, error) {
			t.Fatal("terminal request fell through")
			return nil, nil
		})
	if response != nil || serviceerror.ToStatus(err).Code() != codes.PermissionDenied || checks.Load() != 2 {
		t.Fatalf("unexpected response after reauthorization: checks=%d err=%v", checks.Load(), err)
	}
}
