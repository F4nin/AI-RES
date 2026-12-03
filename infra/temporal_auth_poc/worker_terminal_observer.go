package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"slices"
	"strings"
	"time"

	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	historypb "go.temporal.io/api/history/v1"
	"go.temporal.io/api/serviceerror"
	workflowpb "go.temporal.io/api/workflow/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/authorization"
	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/proto"
)

const workerTerminalHeader = "ai-res-worker-terminal"
const workerTerminalDomain = "ai-res-worker-terminal-v1\x00"
const workerTerminalReceipt = "ai-res-worker-terminal-v1"

// Field order matches Backend canonical JSON.

type workerTerminalTicket struct {
	Attempt             int32          `json:"attempt"`
	Dispatch            workerDispatch `json:"dispatch"`
	ExpiresAt           int64          `json:"expiresAtMs"`
	ManagerAssignmentID string         `json:"managerAssignmentId"`
	Namespace           string         `json:"namespace"`
	ScheduledEventID    int64          `json:"scheduledEventId"`
	StartRequestID      string         `json:"startRequestId"`
	WorkflowRunID       string         `json:"workflowRunId"`
}

type workerTerminalResult struct {
	ActivityDeadlineUnixMS int64  `json:"activityDeadlineUnixMs"`
	OccurredAtUnixMS       int64  `json:"occurredAtUnixMs"`
	Outcome                string `json:"outcome"`
	StartedEventID         int64  `json:"startedEventId"`
	TerminalEventID        int64  `json:"terminalEventId"`
}

func verifyWorkerTerminalTicket(values []string, key ed25519.PublicKey, request *workflowservice.DescribeWorkflowExecutionRequest, now time.Time) (workerTerminalTicket, bool) {
	var ticket workerTerminalTicket
	if len(values) != 1 || len(values[0]) > 1500 || len(key) != ed25519.PublicKeySize {
		return ticket, false
	}
	body, signature, ok := strings.Cut(values[0], ".")
	sig, err := base64.RawURLEncoding.Strict().DecodeString(signature)
	if !ok || err != nil || !ed25519.Verify(key, []byte(workerTerminalDomain+body), sig) {
		return ticket, false
	}
	wire, err := base64.RawURLEncoding.Strict().DecodeString(body)
	if err != nil || json.Unmarshal(wire, &ticket) != nil {
		return ticket, false
	}
	canonical, err := json.Marshal(ticket)
	scope, exact := exactReconciliationDescribe(request, namespace)
	_, dispatchOK := ticket.Dispatch.bind(scope.OperationID, workerActivityPrefix+ticket.Dispatch.WorkerRunID)
	return ticket, exact && dispatchOK && err == nil && bytes.Equal(canonical, wire) &&
		ticket.Namespace == scope.Namespace && ticket.WorkflowRunID == scope.WorkflowRunID &&
		ticket.ScheduledEventID > 0 && ticket.Attempt > 0 && uuidForm.MatchString(ticket.ManagerAssignmentID) &&
		uuidForm.MatchString(ticket.StartRequestID) && ticket.ExpiresAt > now.UnixMilli() &&
		ticket.ExpiresAt <= now.Add(5*time.Second).UnixMilli()
}

// The caller supplies complete, contiguous History from the exact Workflow Run.
func finalWorkerAttempt(events []*historypb.HistoryEvent, ticket workerTerminalTicket) workerTerminalResult {
	var result workerTerminalResult
	var startedID, activityDeadline int64
	var exactSchedule bool
	activityID := workerActivityPrefix + ticket.Dispatch.WorkerRunID
	expected, _ := ticket.Dispatch.bind(ticket.Dispatch.OperationID, activityID)
	for _, event := range events {
		id := event.GetEventId()
		if id == 1 {
			started := event.GetWorkflowExecutionStartedEventAttributes()
			if event.GetEventType() != enumspb.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED || !matchesWorkerTerminalWorkflow(started, ticket) {
				return workerTerminalResult{}
			}
		}
		if scheduled := event.GetActivityTaskScheduledEventAttributes(); scheduled != nil {
			if id == ticket.ScheduledEventID {
				binding, exact := exactWorkerDispatch(scheduled.GetInput(), ticket.Dispatch.OperationID, scheduled.GetActivityId())
				if event.GetEventType() != enumspb.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED || !exact || binding != expected || scheduled.GetActivityType().GetName() != assignedWorkerActivity || !normalWorkerQueue(scheduled.GetTaskQueue()) {
					return workerTerminalResult{}
				}
				scheduledAt, budget := event.GetEventTime(), scheduled.GetScheduleToCloseTimeout()
				if scheduledAt.CheckValid() != nil || !boundedDuration(budget, maxAssignedWorkerActivityBudget) {
					return workerTerminalResult{}
				}
				deadline := scheduledAt.AsTime().Add(budget.AsDuration())
				activityDeadline = deadline.UnixMilli()
				if deadline.After(time.UnixMilli(activityDeadline)) {
					activityDeadline++
				}
				if activityDeadline <= 0 {
					return workerTerminalResult{}
				}
				exactSchedule = true
			} else if id > ticket.ScheduledEventID && scheduled.GetActivityId() == activityID {
				return workerTerminalResult{}
			}
		}
		if started := event.GetActivityTaskStartedEventAttributes(); started != nil && started.GetScheduledEventId() == ticket.ScheduledEventID {
			if event.GetEventType() != enumspb.EVENT_TYPE_ACTIVITY_TASK_STARTED || !exactSchedule || started.GetAttempt() != ticket.Attempt || started.GetRequestId() != ticket.StartRequestID || startedID != 0 || id <= ticket.ScheduledEventID {
				return workerTerminalResult{}
			}
			startedID = id
		}
		var scheduled, attemptStart int64
		var outcome string
		var state enumspb.RetryState
		if failed := event.GetActivityTaskFailedEventAttributes(); failed != nil && event.GetEventType() == enumspb.EVENT_TYPE_ACTIVITY_TASK_FAILED {
			scheduled, attemptStart, outcome, state = failed.GetScheduledEventId(), failed.GetStartedEventId(), "FAILED", failed.GetRetryState()
		} else if timed := event.GetActivityTaskTimedOutEventAttributes(); timed != nil && event.GetEventType() == enumspb.EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT {
			scheduled, attemptStart, outcome, state = timed.GetScheduledEventId(), timed.GetStartedEventId(), "TIMED_OUT", timed.GetRetryState()
		}
		if scheduled == ticket.ScheduledEventID {
			terminal := state == enumspb.RETRY_STATE_NON_RETRYABLE_FAILURE || state == enumspb.RETRY_STATE_MAXIMUM_ATTEMPTS_REACHED || state == enumspb.RETRY_STATE_TIMEOUT
			eventTime := event.GetEventTime()
			if !terminal || startedID == 0 || attemptStart != startedID || result.TerminalEventID != 0 ||
				eventTime.CheckValid() != nil || eventTime.AsTime().UnixMilli() <= 0 {
				return workerTerminalResult{}
			}
			result = workerTerminalResult{activityDeadline, eventTime.AsTime().UnixMilli(), outcome, startedID, id}
		}
		if event.GetActivityTaskCompletedEventAttributes().GetScheduledEventId() == ticket.ScheduledEventID ||
			event.GetActivityTaskCanceledEventAttributes().GetScheduledEventId() == ticket.ScheduledEventID {
			return workerTerminalResult{}
		}
	}
	return result
}

func matchesWorkerTerminalWorkflow(started *historypb.WorkflowExecutionStartedEventAttributes, ticket workerTerminalTicket) bool {
	if started == nil || started.GetWorkflowType().GetName() != "PlanExecutionWorkflow" ||
		started.GetTaskQueue().GetName() != assignedManagerQueue || started.GetWorkflowId() != "operation-"+ticket.Dispatch.OperationID ||
		started.GetFirstExecutionRunId() != ticket.WorkflowRunID ||
		started.GetOriginalExecutionRunId() != ticket.WorkflowRunID {
		return false
	}
	input := started.GetInput()
	if len(input.GetPayloads()) != 1 || len(input.ProtoReflect().GetUnknown()) != 0 {
		return false
	}
	payload := input.GetPayloads()[0]
	if len(payload.GetData()) > 512 || len(payload.GetMetadata()) != 1 ||
		string(payload.GetMetadata()["encoding"]) != "json/plain" || len(payload.ProtoReflect().GetUnknown()) != 0 {
		return false
	}
	var parsed assignedInput
	if json.Unmarshal(payload.GetData(), &parsed) != nil ||
		parsed.ContractVersion != planWorkerWorkflowMajor || parsed.AssignmentID != ticket.ManagerAssignmentID ||
		parsed.Operation.OperationID != ticket.Dispatch.OperationID || !uuidForm.MatchString(parsed.Operation.OrganizationID) ||
		!uuidForm.MatchString(parsed.Operation.ProjectID) {
		return false
	}
	canonical, err := json.Marshal(parsed)
	return err == nil && bytes.Equal(payload.GetData(), canonical)
}

func loadWorkerTerminalHistory(ctx context.Context, reader assignedHistoryReader, request *workflowservice.DescribeWorkflowExecutionRequest) ([]*historypb.HistoryEvent, bool) {
	ctx, cancel := context.WithTimeout(ctx, assignedPollHistoryTimeout)
	defer cancel()
	var events []*historypb.HistoryEvent
	var token []byte
	var size int
	for page := 0; page < maxAssignedPollHistoryPages && ctx.Err() == nil; page++ {
		result, err := reader.GetWorkflowExecutionHistory(ctx, &workflowservice.GetWorkflowExecutionHistoryRequest{
			Namespace: request.GetNamespace(), Execution: request.GetExecution(), NextPageToken: token,
			MaximumPageSize: 100, SkipArchival: true, HistoryEventFilterType: enumspb.HISTORY_EVENT_FILTER_TYPE_ALL_EVENT,
		})
		if err != nil || result.GetHistory() == nil || len(result.GetRawHistory()) != 0 {
			return nil, false
		}
		size += proto.Size(result.GetHistory())
		if size > maxAssignedPollHistoryBytes {
			return nil, false
		}
		for _, event := range result.GetHistory().GetEvents() {
			if event.GetEventId() != int64(len(events))+1 {
				return nil, false
			}
			events = append(events, event)
		}
		next := result.GetNextPageToken()
		if len(next) == 0 {
			return events, len(events) > 0 && ctx.Err() == nil
		}
		if len(next) > 8192 || slices.Equal(token, next) {
			return nil, false
		}
		token = next
	}
	return nil, false
}

// This mode is disabled without a separate trusted terminal observer key.
func workerTerminalHeaderValues(ctx context.Context) []string {
	md, _ := metadata.FromIncomingContext(ctx)
	return md.Get(workerTerminalHeader)
}

func (c *nativeAuthorizationClient) interceptWorkerTerminal(ctx context.Context, req any, method *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	md, _ := metadata.FromIncomingContext(ctx)
	values := md.Get(workerTerminalHeader)
	if len(values) == 0 {
		return handler(ctx, req)
	}
	claims, _ := ctx.Value(authorization.MappedClaims).(*authorization.Claims)
	request, valid := req.(*workflowservice.DescribeWorkflowExecutionRequest)
	if !valid || method.FullMethod != workflowRPC+"DescribeWorkflowExecution" || claims == nil || claims.Subject != observer || len(md.Get(consultationHeader)) != 0 {
		return nil, serviceerror.NewPermissionDenied("worker terminal observation denied", "")
	}
	ticket, valid := verifyWorkerTerminalTicket(values, c.workerTerminalKey, request, time.Now())
	if !valid {
		return nil, serviceerror.NewPermissionDenied("worker terminal observation denied", "")
	}
	ctx, cancel := context.WithDeadline(ctx, time.UnixMilli(ticket.ExpiresAt))
	defer cancel()
	md.Delete(workerTerminalHeader)
	ctx = metadata.NewIncomingContext(ctx, md)
	binding := reconciliationDescribe{ticket.Dispatch.OperationID, ticket.WorkflowRunID, ticket.Namespace}
	accepted, available := c.canDescribeReconciliationRun(ctx, binding)
	if !available {
		return nil, serviceerror.NewUnavailable("worker terminal observation unavailable")
	}
	if !accepted {
		return nil, serviceerror.NewPermissionDenied("worker terminal observation denied", "")
	}
	reader, ok := method.Server.(assignedHistoryReader)
	if !ok {
		return nil, serviceerror.NewUnavailable("worker terminal observation unavailable")
	}
	events, read := loadWorkerTerminalHistory(ctx, reader, request)
	if !read || ctx.Err() != nil {
		return nil, serviceerror.NewUnavailable("worker terminal observation unavailable")
	}
	proof := finalWorkerAttempt(events, ticket)
	accepted, available = c.canDescribeReconciliationRun(ctx, binding)
	if !available || ctx.Err() != nil || time.Now().UnixMilli() >= ticket.ExpiresAt {
		return nil, serviceerror.NewUnavailable("worker terminal observation unavailable")
	}
	if !accepted {
		return nil, serviceerror.NewPermissionDenied("worker terminal observation denied", "")
	}
	payload, err := json.Marshal(proof)
	if err != nil {
		return nil, serviceerror.NewUnavailable("worker terminal observation unavailable")
	}
	// Use declared protobuf fields so the Python SDK bridge retains the receipt.
	return &workflowservice.DescribeWorkflowExecutionResponse{
		WorkflowExecutionInfo: &workflowpb.WorkflowExecutionInfo{
			Memo: &commonpb.Memo{Fields: map[string]*commonpb.Payload{
				workerTerminalReceipt: {Metadata: map[string][]byte{"encoding": []byte("json/plain")}, Data: payload},
			}},
		},
	}, nil
}
