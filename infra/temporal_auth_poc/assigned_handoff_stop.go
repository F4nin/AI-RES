package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"strings"

	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	"go.temporal.io/api/workflowservice/v1"
)

const handoffStopSignal = "cancel_handoff_source_v1"
const handoffStopAction = "authorize-handoff-source-stop"
const handoffStopPatch = "g03-handoff-source-cancel-v1"

type handoffStopPayload struct {
	EventID           string `json:"event_id"`
	SourceDispatchID  string `json:"source_dispatch_id"`
	SourceWorkerRunID string `json:"source_worker_run_id"`
}

type handoffStopIntent struct {
	EventID               string `json:"eventId"`
	SourceDispatchID      string `json:"sourceDispatchId"`
	SourceWorkerRunID     string `json:"sourceWorkerRunId"`
	OperationID           string `json:"operationId"`
	WorkflowRunID         string `json:"workflowRunId"`
	Namespace             string `json:"namespace"`
	ScheduledEventID      int64  `json:"scheduledEventId,omitempty"`
	TimeoutAttempt        int32  `json:"timeoutAttempt,omitempty"`
	TimeoutStartRequestID string `json:"timeoutStartRequestId,omitempty"`
}

func handoffStopFromPayload(input *commonpb.Payloads, receipt nativeTaskReceipt) (handoffStopIntent, bool) {
	var payload handoffStopPayload
	if !exactTaskPayload(input, &payload) || !uuidForm.MatchString(payload.EventID) ||
		!uuidForm.MatchString(payload.SourceDispatchID) || !uuidForm.MatchString(payload.SourceWorkerRunID) {
		return handoffStopIntent{}, false
	}
	return handoffStopIntent{
		EventID: payload.EventID, SourceDispatchID: payload.SourceDispatchID, SourceWorkerRunID: payload.SourceWorkerRunID,
		OperationID: receipt.OperationID, WorkflowRunID: receipt.WorkflowRunID, Namespace: receipt.Namespace,
	}, true
}

func exactHandoffStopSignal(request *workflowservice.SignalWorkflowExecutionRequest, expectedNamespace string) (handoffStopIntent, bool) {
	if request == nil || expectedNamespace == "" || request.GetNamespace() != expectedNamespace || request.GetSignalName() != handoffStopSignal ||
		!allowedFields(request.ProtoReflect(), "namespace", "workflow_execution", "signal_name", "request_id", "input") {
		return handoffStopIntent{}, false
	}
	execution := request.GetWorkflowExecution()
	if execution == nil || !allowedFields(execution.ProtoReflect(), "workflow_id", "run_id") {
		return handoffStopIntent{}, false
	}
	operation, assigned := strings.CutPrefix(execution.GetWorkflowId(), "operation-")
	if !assigned || !uuidForm.MatchString(operation) || !uuidForm.MatchString(execution.GetRunId()) {
		return handoffStopIntent{}, false
	}
	intent, exact := handoffStopFromPayload(request.GetInput(), nativeTaskReceipt{
		OperationID: operation, WorkflowRunID: execution.GetRunId(), Namespace: expectedNamespace,
	})
	return intent, exact && intent.EventID == request.GetRequestId()
}

func handoffStopFromHistory(poll *workflowservice.PollWorkflowTaskQueueResponse, receipt nativeTaskReceipt) (handoffStopIntent, []handoffStopIntent) {
	if poll.GetWorkflowType().GetName() != "PlanExecutionWorkflow" || len(poll.GetNextPageToken()) != 0 ||
		poll.GetStartedEventId() < 1 {
		return handoffStopIntent{}, nil
	}
	type sourceKey struct{ run, dispatch string }
	open := make(map[sourceKey]int64)
	closed := make(map[int64]bool)
	type observedIntent struct {
		handoffStopIntent
		signalID int64
	}
	requested := make(map[int64]int64)
	confirmed := make(map[int64]bool)
	type startedAttempt struct {
		scheduled int64
		number    int32
		request   string
	}
	starts := make(map[int64]startedAttempt)
	timeouts := make(map[int64]startedAttempt)
	var intents []observedIntent
	for _, event := range poll.GetHistory().GetEvents() {
		if event.GetEventId() >= poll.GetStartedEventId() {
			break
		}
		switch event.GetEventType() {
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED:
			scheduled := event.GetActivityTaskScheduledEventAttributes()
			if scheduled.GetActivityType().GetName() != assignedWorkerActivity || !normalWorkerQueue(scheduled.GetTaskQueue()) {
				continue
			}
			dispatch, exact := exactWorkerDispatch(scheduled.GetInput(), receipt.OperationID, scheduled.GetActivityId())
			if exact {
				open[sourceKey{dispatch.WorkerRunID, dispatch.AssignmentID}] = event.GetEventId()
			}
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_COMPLETED:
			closed[event.GetActivityTaskCompletedEventAttributes().GetScheduledEventId()] = true
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_FAILED:
			closed[event.GetActivityTaskFailedEventAttributes().GetScheduledEventId()] = true
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_STARTED:
			start := event.GetActivityTaskStartedEventAttributes()
			if start.GetAttempt() > 0 && uuidForm.MatchString(start.GetRequestId()) && event.GetEventId() > start.GetScheduledEventId() {
				starts[event.GetEventId()] = startedAttempt{start.GetScheduledEventId(), start.GetAttempt(), start.GetRequestId()}
			}
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT:
			timed := event.GetActivityTaskTimedOutEventAttributes()
			scheduled := timed.GetScheduledEventId()
			closed[scheduled] = true
			retry := timed.GetRetryState()
			if start, exact := starts[timed.GetStartedEventId()]; exact && start.scheduled == scheduled &&
				(retry == enumspb.RETRY_STATE_TIMEOUT || retry == enumspb.RETRY_STATE_MAXIMUM_ATTEMPTS_REACHED) {
				timeouts[scheduled] = start
			}
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_CANCELED:
			cancelled := event.GetActivityTaskCanceledEventAttributes()
			scheduled := cancelled.GetScheduledEventId()
			closed[scheduled] = true
			confirming := requested[scheduled]
			if confirming > 0 && confirming == cancelled.GetLatestCancelRequestedEventId() &&
				cancelled.GetStartedEventId() > scheduled && event.GetEventId() > poll.GetPreviousStartedEventId() {
				confirmed[scheduled] = true
			}
		case enumspb.EVENT_TYPE_ACTIVITY_TASK_CANCEL_REQUESTED:
			scheduled := event.GetActivityTaskCancelRequestedEventAttributes().GetScheduledEventId()
			closed[scheduled] = true
			requested[scheduled] = event.GetEventId()
		case enumspb.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED:
			signal := event.GetWorkflowExecutionSignaledEventAttributes()
			if signal.GetSignalName() != handoffStopSignal {
				continue
			}
			intent, exact := handoffStopFromPayload(signal.GetInput(), receipt)
			if exact {
				intent.ScheduledEventID = open[sourceKey{intent.SourceWorkerRunID, intent.SourceDispatchID}]
				if intent.ScheduledEventID > 0 {
					intents = append(intents, observedIntent{intent, event.GetEventId()})
				}
			}
		}
	}
	var pending handoffStopIntent
	var outcomes []handoffStopIntent
	reported := make(map[handoffStopIntent]bool)
	conflicting := false
	for _, observed := range intents {
		intent := observed.handoffStopIntent
		if confirmed[intent.ScheduledEventID] && observed.signalID < requested[intent.ScheduledEventID] && !reported[intent] {
			outcomes = append(outcomes, intent)
			reported[intent] = true
		}
		start, timedOut := timeouts[intent.ScheduledEventID]
		// A terminal timeout closes the exact issued attempt even if the
		// cancellation signal arrived after the terminal History event.
		if timedOut && open[sourceKey{intent.SourceWorkerRunID, intent.SourceDispatchID}] == intent.ScheduledEventID && !reported[intent] {
			reported[intent] = true
			intent.TimeoutAttempt, intent.TimeoutStartRequestID = start.number, start.request
			outcomes = append(outcomes, intent)
		}
		if closed[intent.ScheduledEventID] {
			continue
		}
		if pending.ScheduledEventID != 0 && pending != intent {
			conflicting = true
		}
		pending = intent
	}
	if conflicting {
		pending = handoffStopIntent{}
	}
	return pending, outcomes
}

func handoffStopReceipt(token []byte, base nativeTaskReceipt, scheduledEventID int64) nativeTaskReceipt {
	mac := hmac.New(sha256.New, token)
	fmt.Fprintf(mac, "ai-res/workflow-handoff-source-stop/v1:%d", scheduledEventID)
	base.TokenSHA256 = hex.EncodeToString(mac.Sum(nil))
	return base
}

// The native poller registers this only after an authorized exact stop outcome in History.
func handoffStoppedReceipt(base nativeTaskReceipt, eventID string) nativeTaskReceipt {
	digest := sha256.Sum256([]byte("ai-res/handoff-source-stopped/v1:" + eventID))
	base.TokenSHA256 = hex.EncodeToString(digest[:])
	return base
}
