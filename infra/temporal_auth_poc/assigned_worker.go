package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"strings"
	"time"

	commandpb "go.temporal.io/api/command/v1"
	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	failurepb "go.temporal.io/api/failure/v1"
	taskqueuepb "go.temporal.io/api/taskqueue/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/activityissuance"
	"go.temporal.io/server/common/tasktoken"
	"google.golang.org/protobuf/types/known/durationpb"
)

const (
	assignedWorkerQueue    = "ai-res-workers"
	assignedWorkerActivity = "execute_worker_run"
	workerRPCIdentity      = "ai-res-worker-runtime"
	assignedWorkerBuild    = "ai-res-worker-g03-v1"
	workerActivityPrefix   = "worker-run-"
)

// Field order matches the Temporal Python SDK canonical JSON encoding.
type workerDispatch struct {
	AssignmentID          string `json:"assignment_id"`
	OperationID           string `json:"operation_id"`
	ReadinessEvaluationID string `json:"readiness_evaluation_id"`
	RunGrantID            string `json:"run_grant_id"`
	WorkerRunID           string `json:"worker_run_id"`
}

type workerActivityBinding struct {
	OperationID   string `json:"operationId"`
	WorkflowRunID string `json:"workflowRunId"`
	Namespace     string `json:"namespace"`
	ActivityID    string `json:"activityId"`
	ActivityType  string `json:"activityType"`
	TaskQueue     string `json:"taskQueue"`
}

type workerAssignmentBinding struct {
	AssignmentID          string `json:"assignmentId"`
	WorkerRunID           string `json:"workerRunId"`
	ReadinessEvaluationID string `json:"readinessEvaluationId"`
	RunGrantID            string `json:"runGrantId"`
}

type workerSchedule struct {
	workerActivityBinding
	workerAssignmentBinding
}

type workerTaskToken struct {
	workerActivityBinding
	Principal        string `json:"principal"`
	Identity         string `json:"identity"`
	TokenSHA256      string `json:"tokenSha256"`
	ScheduledEventID int64  `json:"scheduledEventId"`
	Attempt          int32  `json:"attempt"`
}

type workerIssuance struct {
	workerTaskToken
	workerAssignmentBinding
	NativeStart activityissuance.Start `json:"nativeStart"`
}

type workerReply struct {
	workerTaskToken
	Outcome        string `json:"outcome"`
	WorkerResultID string `json:"workerResultId,omitempty"`
}

type workerResult struct {
	WorkerResultID string `json:"worker_result_id"`
	WorkerRunID    string `json:"worker_run_id"`
}

func exactWorkerDispatch(input *commonpb.Payloads, operationID string, activityID string) (workerAssignmentBinding, bool) {
	var dispatch workerDispatch
	if !exactTaskPayload(input, &dispatch) {
		return workerAssignmentBinding{}, false
	}
	return dispatch.bind(operationID, activityID)
}

func (dispatch workerDispatch) bind(operationID string, activityID string) (workerAssignmentBinding, bool) {
	if dispatch.OperationID != operationID ||
		!uuidForm.MatchString(dispatch.WorkerRunID) || activityID != workerActivityPrefix+dispatch.WorkerRunID ||
		!uuidForm.MatchString(dispatch.AssignmentID) || !uuidForm.MatchString(dispatch.ReadinessEvaluationID) ||
		!uuidForm.MatchString(dispatch.RunGrantID) {
		return workerAssignmentBinding{}, false
	}
	return workerAssignmentBinding{dispatch.AssignmentID, dispatch.WorkerRunID, dispatch.ReadinessEvaluationID, dispatch.RunGrantID}, true
}

func normalWorkerQueue(queue *taskqueuepb.TaskQueue) bool {
	return queue.GetName() == assignedWorkerQueue &&
		(queue.GetKind() == enumspb.TASK_QUEUE_KIND_NORMAL || queue.GetKind() == enumspb.TASK_QUEUE_KIND_UNSPECIFIED) &&
		allowedFields(queue.ProtoReflect(), "name", "kind")
}

func exactWorkerSchedule(
	attributes *commandpb.ScheduleActivityTaskCommandAttributes, receipt nativeTaskReceipt, scope workflowTaskContext,
) (workerSchedule, bool) {
	if attributes == nil || scope.WorkflowType != "PlanExecutionWorkflow" ||
		scope.WorkflowContractVersion != planWorkerWorkflowMajor || scope.OperationStatus != "RUNNING" ||
		!normalWorkerQueue(attributes.GetTaskQueue()) || attributes.GetActivityType().GetName() != assignedWorkerActivity ||
		!allowedFields(attributes.GetActivityType().ProtoReflect(), "name") ||
		!allowedFields(attributes.ProtoReflect(), "activity_id", "activity_type", "task_queue", "input", "header",
			"schedule_to_close_timeout", "start_to_close_timeout", "heartbeat_timeout", "retry_policy", "priority") ||
		(attributes.GetHeader() != nil && !allowedFields(attributes.GetHeader().ProtoReflect())) ||
		(attributes.GetPriority() != nil && !allowedFields(attributes.GetPriority().ProtoReflect())) ||
		!boundedWorkerTiming(attributes) {
		return workerSchedule{}, false
	}
	assignment, ok := exactWorkerDispatch(attributes.GetInput(), receipt.OperationID, attributes.GetActivityId())
	binding := workerActivityBinding{receipt.OperationID, receipt.WorkflowRunID, receipt.Namespace, attributes.GetActivityId(),
		assignedWorkerActivity, assignedWorkerQueue}
	return workerSchedule{binding, assignment}, ok
}

const maxAssignedWorkerActivityBudget = 15 * time.Minute

func boundedWorkerTiming(attributes *commandpb.ScheduleActivityTaskCommandAttributes) bool {
	// Use the existing native command envelope ceiling. Run deadlines and grant
	// expiry are domain policy and checked separately by the Backend.
	budget := attributes.GetScheduleToCloseTimeout()
	start := attributes.GetStartToCloseTimeout()
	heartbeat := attributes.GetHeartbeatTimeout()
	retry := attributes.GetRetryPolicy()
	return boundedDuration(budget, maxAssignedWorkerActivityBudget) &&
		boundedDuration(start, budget.AsDuration()) && boundedDuration(heartbeat, start.AsDuration()) &&
		retry != nil && retry.GetMaximumAttempts() > 0 &&
		allowedFields(retry.ProtoReflect(), "maximum_attempts", "initial_interval", "maximum_interval", "backoff_coefficient") &&
		(retry.GetInitialInterval() == nil || workerRetryInterval(retry.GetInitialInterval(), budget.AsDuration())) &&
		(retry.GetMaximumInterval() == nil || workerRetryInterval(retry.GetMaximumInterval(), budget.AsDuration())) &&
		(retry.GetBackoffCoefficient() == 0 || retry.GetBackoffCoefficient() == 2)
}

func workerRetryInterval(interval *durationpb.Duration, budget time.Duration) bool {
	return boundedDuration(interval, budget) && interval.AsDuration() >= time.Second
}

func validWorkerPoll(subject string, request *workflowservice.PollActivityTaskQueueRequest) bool {
	return subject == worker && request.GetNamespace() == namespace && request.GetIdentity() == workerRPCIdentity &&
		normalWorkerQueue(request.GetTaskQueue()) &&
		(request.GetWorkerVersionCapabilities() == nil ||
			request.GetWorkerVersionCapabilities().GetBuildId() == assignedWorkerBuild &&
				allowedFields(request.GetWorkerVersionCapabilities().ProtoReflect(), "build_id")) &&
		(request.GetTaskQueueMetadata() == nil || allowedFields(request.GetTaskQueueMetadata().ProtoReflect()))
}

func decodeWorkerTask(raw []byte) (workerTaskToken, bool) {
	if len(raw) == 0 || len(raw) > 8192 {
		return workerTaskToken{}, false
	}
	facts, err := tasktoken.NewSerializer().Deserialize(raw)
	if err != nil {
		return workerTaskToken{}, false
	}
	operationID, assigned := strings.CutPrefix(facts.GetWorkflowId(), "operation-")
	workerRunID, workerActivity := strings.CutPrefix(facts.GetActivityId(), workerActivityPrefix)
	if !assigned || !uuidForm.MatchString(operationID) || !uuidForm.MatchString(facts.GetNamespaceId()) ||
		!uuidForm.MatchString(facts.GetRunId()) || !workerActivity || !uuidForm.MatchString(workerRunID) ||
		facts.GetActivityType() != assignedWorkerActivity || facts.GetScheduledEventId() < 1 || facts.GetAttempt() < 1 ||
		len(facts.ProtoReflect().GetUnknown()) != 0 {
		return workerTaskToken{}, false
	}
	digest := sha256.Sum256(raw)
	binding := workerActivityBinding{operationID, facts.GetRunId(), namespace, facts.GetActivityId(), assignedWorkerActivity, assignedWorkerQueue}
	return workerTaskToken{binding, "WORKER_RUNTIME", workerRPCIdentity, hex.EncodeToString(digest[:]), facts.GetScheduledEventId(), facts.GetAttempt()}, true
}

func (c *nativeAuthorizationClient) registerWorkerPoll(
	ctx context.Context, poll *workflowservice.PollActivityTaskQueueResponse, start activityissuance.Start,
) (accepted, available bool) {
	token, ok := decodeWorkerTask(poll.GetTaskToken())
	ref := poll.GetWorkflowExecution()
	if !ok || poll.GetWorkflowNamespace() != namespace || poll.GetWorkflowType().GetName() != "PlanExecutionWorkflow" ||
		ref.GetWorkflowId() != "operation-"+token.OperationID || ref.GetRunId() != token.WorkflowRunID ||
		poll.GetActivityType().GetName() != token.ActivityType || poll.GetActivityId() != token.ActivityID ||
		poll.GetAttempt() != token.Attempt || (poll.GetHeader() != nil && !allowedFields(poll.GetHeader().ProtoReflect())) ||
		!emptyWorkerDetails(poll.GetHeartbeatDetails()) || len(poll.ProtoReflect().GetUnknown()) != 0 {
		return false, true
	}
	assignment, exact := exactWorkerDispatch(poll.GetInput(), token.OperationID, token.ActivityID)
	if !exact {
		return false, true
	}
	accepted, available = c.checkExecutionAuthority(ctx, "register-worker-activity", workerIssuance{token, assignment, start})
	if accepted && c.checkIssuedStart != nil && !c.checkIssuedStart(ctx, poll.GetTaskToken(), start) {
		return false, false
	}
	return accepted, available
}

func emptyWorkerDetails(details *commonpb.Payloads) bool {
	return details == nil || allowedFields(details.ProtoReflect())
}

func exactAssignedWorkerVersion(stamp *commonpb.WorkerVersionStamp) bool {
	return stamp == nil || (stamp.GetBuildId() == assignedWorkerBuild && allowedFields(stamp.ProtoReflect(), "build_id"))
}

func (c *nativeAuthorizationClient) checkWorkerReply(
	ctx context.Context, token workerTaskToken, outcome string, result string,
) (accepted, available bool) {
	return c.checkExecutionAuthority(ctx, "check-worker-activity-reply", workerReply{token, outcome, result})
}

func (c *nativeAuthorizationClient) completeWorker(
	ctx context.Context, request *workflowservice.RespondActivityTaskCompletedRequest,
) (accepted, available bool) {
	if request.GetNamespace() != namespace || request.GetIdentity() != workerRPCIdentity ||
		!exactAssignedWorkerVersion(request.GetWorkerVersion()) ||
		!allowedFields(request.ProtoReflect(), "task_token", "result", "identity", "namespace", "worker_version") {
		return false, true
	}
	token, ok := decodeWorkerTask(request.GetTaskToken())
	var result workerResult
	if !ok || !exactTaskPayload(request.GetResult(), &result) ||
		workerActivityPrefix+result.WorkerRunID != token.ActivityID || !uuidForm.MatchString(result.WorkerResultID) {
		return false, true
	}
	return c.checkWorkerReply(ctx, token, "COMPLETED", result.WorkerResultID)
}

func fixedWorkerFailure(failure *failurepb.Failure) (*failurepb.Failure, bool) {
	if failure == nil || !allowedFields(failure.ProtoReflect(), "message", "source", "stack_trace", "application_failure_info") ||
		(failure.GetSource() != "" && failure.GetSource() != "PythonSDK") {
		return nil, false
	}
	application := failure.GetApplicationFailureInfo()
	if application == nil || !allowedFields(application.ProtoReflect(), "type", "non_retryable") {
		return nil, false
	}
	var message string
	permanent := true
	switch application.GetType() {
	case "PlatformTransientError":
		message, permanent = "worker platform temporarily unavailable", false
	case "PermanentPlatformError":
		message = "worker platform rejected the execution"
	case "WorkerExecutionError":
		message = "worker execution failed"
	case "WorkerShutdown":
		message, permanent = "Worker is shutting down and this activity did not complete in time", false
	default:
		return nil, false
	}
	if failure.GetMessage() != message || application.GetNonRetryable() != permanent {
		return nil, false
	}
	return &failurepb.Failure{Message: message, FailureInfo: &failurepb.Failure_ApplicationFailureInfo{
		ApplicationFailureInfo: &failurepb.ApplicationFailureInfo{Type: application.GetType(), NonRetryable: permanent},
	}}, true
}

func (c *nativeAuthorizationClient) failWorker(
	ctx context.Context, request *workflowservice.RespondActivityTaskFailedRequest,
) (accepted, available bool) {
	if request.GetNamespace() != namespace || request.GetIdentity() != workerRPCIdentity ||
		!exactAssignedWorkerVersion(request.GetWorkerVersion()) ||
		!emptyWorkerDetails(request.GetLastHeartbeatDetails()) ||
		!discardSDKActivityFailureCause(request.ProtoReflect()) ||
		!allowedFields(request.ProtoReflect(), "task_token", "failure", "identity", "namespace", "worker_version", "last_heartbeat_details") {
		return false, true
	}
	token, ok := decodeWorkerTask(request.GetTaskToken())
	clean, exact := fixedWorkerFailure(request.GetFailure())
	if !ok || !exact {
		return false, true
	}
	accepted, available = c.checkWorkerReply(ctx, token, "FAILED", "")
	if accepted {
		request.Failure = clean
	}
	return accepted, available
}

func (c *nativeAuthorizationClient) cancelWorker(
	ctx context.Context, request *workflowservice.RespondActivityTaskCanceledRequest,
) (accepted, available bool) {
	if request.GetNamespace() != namespace || request.GetIdentity() != workerRPCIdentity || !emptyWorkerDetails(request.GetDetails()) ||
		!exactAssignedWorkerVersion(request.GetWorkerVersion()) ||
		!allowedFields(request.ProtoReflect(), "task_token", "identity", "namespace", "worker_version", "details") {
		return false, true
	}
	token, ok := decodeWorkerTask(request.GetTaskToken())
	if !ok {
		return false, true
	}
	return c.checkWorkerReply(ctx, token, "CANCELLED", "")
}

func (c *nativeAuthorizationClient) heartbeatWorker(
	ctx context.Context, request *workflowservice.RecordActivityTaskHeartbeatRequest,
) (accepted, available bool) {
	if request.GetNamespace() != namespace || request.GetIdentity() != workerRPCIdentity || !emptyWorkerDetails(request.GetDetails()) ||
		!allowedFields(request.ProtoReflect(), "task_token", "identity", "namespace", "details") {
		return false, true
	}
	token, ok := decodeWorkerTask(request.GetTaskToken())
	if !ok {
		return false, true
	}
	accepted, available = c.checkWorkerReply(ctx, token, "HEARTBEAT", "")
	if accepted || !available {
		return accepted, available
	}
	// A revoked HANDOFF source may report an empty heartbeat to receive
	// cancellation. The exact latest issuance and committed transfer are verified separately.
	return c.checkExecutionAuthority(ctx, handoffStopAction, token)
}
