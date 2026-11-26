package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"time"

	commandpb "go.temporal.io/api/command/v1"
	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	sdkpb "go.temporal.io/api/sdk/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/tasktoken"
	"google.golang.org/protobuf/encoding/protowire"
	"google.golang.org/protobuf/reflect/protoreflect"
	"google.golang.org/protobuf/types/known/durationpb"
)

const managerRPCIdentity = "ai-res-manager-runtime"
const planDispatchReadActivity = "read_plan_worker_dispatch"
const managerReviewActivity = "review_plan_worker_result"
const managerReviewActivityPrefix = "manager-review/"
const managerReviewPatch = "g03-manager-worker-result-review-v1"
const managerReceiptActivity = "recover_plan_worker_result"
const managerReceiptActivityPrefix = "manager-receipt/"

type workflowTaskContext struct {
	AssignmentID            string `json:"assignmentId"`
	WorkflowContractVersion int    `json:"workflowContractVersion"`
	WorkflowType            string `json:"workflowType"`
	InputSha256             string `json:"inputSha256"`
	OperationStatus         string `json:"operationStatus"`
}

type boundActivityInput struct {
	AssignmentID  string            `json:"assignment_id"`
	Operation     assignedOperation `json:"operation"`
	WorkflowID    string            `json:"workflow_id"`
	WorkflowRunID string            `json:"workflow_run_id"`
}

type planDispatchLookup struct {
	Dispatch    *workerDispatch `json:"dispatch"`
	OperationID string          `json:"operation_id"`
}

type operationState struct {
	OperationID string `json:"operation_id"`
	Status      string `json:"status"`
}

type managerReviewSource struct {
	WorkerResultID string `json:"worker_result_id"`
	WorkerRunID    string `json:"worker_run_id"`
}

type managerReviewInput struct {
	DecisionID string              `json:"decision_id"`
	Receipt    managerReviewSource `json:"receipt"`
	Reference  boundActivityInput  `json:"reference"`
}

type managerReviewResult struct {
	DecisionID     *string `json:"decision_id"`
	OperationID    string  `json:"operation_id"`
	Status         string  `json:"status"`
	WorkerResultID string  `json:"worker_result_id"`
	WorkerRunID    string  `json:"worker_run_id"`
}

type managerReceiptInput struct {
	Dispatch  workerDispatch     `json:"dispatch"`
	Reference boundActivityInput `json:"reference"`
}

type managerReceiptResult struct {
	Dispatch       workerDispatch `json:"dispatch"`
	OperationID    string         `json:"operation_id"`
	Status         string         `json:"status"`
	WorkerResultID *string        `json:"worker_result_id"`
}

func managerReceiptActivityBinding(activityID, operationID string) (workerDispatch, bool) {
	value, prefixed := strings.CutPrefix(activityID, managerReceiptActivityPrefix)
	parts := strings.Split(value, "/")
	if !prefixed || len(parts) != 5 {
		return workerDispatch{}, false
	}
	dispatch := workerDispatch{parts[1], operationID, parts[2], parts[3], parts[0]}
	_, exact := dispatch.bind(operationID, workerActivityPrefix+parts[0])
	attempt, err := strconv.Atoi(parts[4])
	return dispatch, exact && err == nil && attempt > 0 && strconv.Itoa(attempt) == parts[4]
}

func exactManagerReceiptResult(input *commonpb.Payloads, operationID, activityID string) bool {
	var result managerReceiptResult
	dispatch, exact := managerReceiptActivityBinding(activityID, operationID)
	if !exact || !exactTaskPayloadLimit(input, &result, 1024) || result.OperationID != operationID || result.Dispatch != dispatch {
		return false
	}
	switch result.Status {
	case "WAITING":
		return result.WorkerResultID == nil
	case "FOUND":
		return result.WorkerResultID != nil && uuidForm.MatchString(*result.WorkerResultID)
	}
	return false
}

func managerReviewActivityBinding(activityID string) (run, result, decision string, exact bool) {
	value, prefixed := strings.CutPrefix(activityID, managerReviewActivityPrefix)
	parts := strings.Split(value, "/")
	if !prefixed || len(parts) != 4 || !uuidForm.MatchString(parts[0]) || !uuidForm.MatchString(parts[1]) || !uuidForm.MatchString(parts[2]) {
		return "", "", "", false
	}
	attempt, err := strconv.Atoi(parts[3])
	return parts[0], parts[1], parts[2], err == nil && attempt > 0 && strconv.Itoa(attempt) == parts[3]
}

func exactManagerReviewResult(input *commonpb.Payloads, operationID, activityID string) bool {
	var receipt managerReviewResult
	run, result, decision, exact := managerReviewActivityBinding(activityID)
	if !exact || !exactTaskPayload(input, &receipt) || receipt.OperationID != operationID || receipt.WorkerRunID != run || receipt.WorkerResultID != result {
		return false
	}
	switch receipt.Status {
	case "WAITING", "SKIPPED":
		return receipt.DecisionID == nil
	case "RECORDED":
		return receipt.DecisionID != nil && *receipt.DecisionID == decision
	}
	return false
}

func issuedTaskReceipt(token []byte, kind string) (nativeTaskReceipt, bool) {
	if len(token) == 0 || len(token) > 8192 {
		return nativeTaskReceipt{}, false
	}
	facts, err := tasktoken.NewSerializer().Deserialize(token)
	if err != nil || facts.GetScheduledEventId() < 1 || (facts.GetActivityId() != "") != (kind == "ACTIVITY") {
		return nativeTaskReceipt{}, false
	}
	return taskReceipt(&commonpb.WorkflowExecution{WorkflowId: facts.GetWorkflowId(), RunId: facts.GetRunId()}, token, kind)
}

func (c *nativeAuthorizationClient) workflowTaskScope(ctx context.Context, receipt nativeTaskReceipt) (scope workflowTaskContext, accepted, available bool) {
	result := c.post(ctx, "workflow-task-context", receipt)
	if result == nil {
		return workflowTaskContext{}, false, false
	}
	defer result.Body.Close()
	if result.StatusCode != http.StatusOK {
		return workflowTaskContext{}, false, result.StatusCode == http.StatusForbidden
	}
	raw, err := io.ReadAll(io.LimitReader(result.Body, 513))
	if err != nil || len(raw) > 512 {
		return workflowTaskContext{}, false, false
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&scope) != nil || decoder.Decode(new(any)) != io.EOF {
		return workflowTaskContext{}, false, false
	}
	if !validAssignedWorkflowMajor(scope.WorkflowType, scope.WorkflowContractVersion) || !uuidForm.MatchString(scope.AssignmentID) {
		return workflowTaskContext{}, false, false
	}
	digest, err := hex.DecodeString(scope.InputSha256)
	exact := err == nil && len(digest) == sha256.Size && validStatus(scope.OperationStatus)
	return scope, exact, exact
}

func exactTaskPayload[T any](input *commonpb.Payloads, target *T) bool {
	return exactTaskPayloadLimit(input, target, 512)
}

func exactTaskPayloadLimit[T any](input *commonpb.Payloads, target *T, maxBytes int) bool {
	if len(input.GetPayloads()) != 1 || len(input.ProtoReflect().GetUnknown()) != 0 {
		return false
	}
	payload := input.GetPayloads()[0]
	if len(payload.GetData()) > maxBytes || len(payload.GetMetadata()) != 1 || string(payload.GetMetadata()["encoding"]) != "json/plain" ||
		len(payload.ProtoReflect().GetUnknown()) != 0 || json.Unmarshal(payload.GetData(), target) != nil {
		return false
	}
	canonical, err := json.Marshal(target)
	return err == nil && bytes.Equal(payload.GetData(), canonical)
}

func (c *nativeAuthorizationClient) allowPlanDispatchResult(
	ctx context.Context, request *workflowservice.RespondActivityTaskCompletedRequest, receipt nativeTaskReceipt,
) (accepted, available bool) {
	var lookup planDispatchLookup
	if !exactTaskPayload(request.GetResult(), &lookup) || lookup.OperationID != receipt.OperationID {
		return false, true
	}
	if lookup.Dispatch == nil {
		return true, true
	}
	dispatch := lookup.Dispatch
	binding, exact := dispatch.bind(receipt.OperationID, workerActivityPrefix+dispatch.WorkerRunID)
	if !exact {
		return false, true
	}
	schedule := workerSchedule{
		workerActivityBinding{receipt.OperationID, receipt.WorkflowRunID, receipt.Namespace,
			workerActivityPrefix + dispatch.WorkerRunID, assignedWorkerActivity, assignedWorkerQueue}, binding,
	}
	accepted, available = c.checkExecutionAuthority(ctx, "authorize-worker-schedule", schedule)
	if !available || accepted {
		return accepted, available
	}
	// The ready result was never written to history. Record only the same no-assignment outcome
	// the exact private reader would return now. Malformed payloads and unissued tasks still fail closed.
	waiting, err := json.Marshal(planDispatchLookup{OperationID: receipt.OperationID})
	if err != nil {
		return false, false
	}
	request.Result = &commonpb.Payloads{Payloads: []*commonpb.Payload{{
		Metadata: map[string][]byte{"encoding": []byte("json/plain")}, Data: waiting,
	}}}
	return true, true
}

func exactStatus(input *commonpb.Payloads, operationID string) bool {
	var state operationState
	return exactTaskPayload(input, &state) && state.OperationID == operationID && validStatus(state.Status)
}

func validStatus(status string) bool {
	switch status {
	case "ACCEPTED", "QUEUED", "RUNNING", "WAITING_FOR_HUMAN", "WAITING_FOR_DEPENDENCY", "RETRYING",
		"CANCEL_REQUESTED", "SUCCEEDED", "PARTIALLY_SUCCEEDED", "FAILED", "CANCELLED":
		return true
	}
	return false
}

func exactTerminalStatus(input *commonpb.Payloads, operationID, expectedStatus string) bool {
	var state operationState
	if !exactTaskPayload(input, &state) || state.OperationID != operationID || state.Status != expectedStatus {
		return false
	}
	return slices.Contains([]string{"SUCCEEDED", "PARTIALLY_SUCCEEDED", "FAILED", "CANCELLED"}, state.Status)
}

func allowedFields(message protoreflect.Message, fields ...protoreflect.Name) bool {
	if len(message.GetUnknown()) != 0 {
		return false
	}
	allowed := true
	message.Range(func(field protoreflect.FieldDescriptor, _ protoreflect.Value) bool {
		allowed = slices.Contains(fields, field.Name())
		return allowed
	})
	return allowed
}

func exactWorkerVersion(stamp *commonpb.WorkerVersionStamp) bool {
	return stamp == nil || (stamp.GetBuildId() == managerBuild && allowedFields(stamp.ProtoReflect(), "build_id"))
}

func discardWorkerInstanceKey(message protoreflect.Message, workerInstanceKey protowire.Number) bool {
	// Python SDK 1.36 sends a worker-instance ID for tracking in newer frontends.
	// Validate the identifier and drop it before core handling on the pinned frontend.
	unknown := message.GetUnknown()
	if len(unknown) == 0 {
		return true
	}
	if workerInstanceSize(unknown, workerInstanceKey) != len(unknown) {
		return false
	}
	message.SetUnknown(nil)
	return true
}

func workerInstanceSize(raw []byte, field protowire.Number) int {
	number, wireType, tagSize := protowire.ConsumeTag(raw)
	if tagSize < 0 || number != field || wireType != protowire.BytesType {
		return 0
	}
	key, valueSize := protowire.ConsumeString(raw[tagSize:])
	if valueSize < 0 || !uuidForm.MatchString(key) {
		return 0
	}
	return tagSize + valueSize
}

func exactSDKMetadata(metadata *sdkpb.WorkflowTaskCompletedMetadata) bool {
	if metadata == nil {
		return true
	}
	if !allowedFields(metadata.ProtoReflect(), "core_used_flags", "lang_used_flags", "sdk_name", "sdk_version") ||
		(metadata.GetSdkName() != "" && metadata.GetSdkName() != "temporal-python") ||
		(metadata.GetSdkVersion() != "" && metadata.GetSdkVersion() != "1.36.0") {
		return false
	}
	return exactSDKFlags(metadata.GetCoreUsedFlags()) && exactSDKFlags(metadata.GetLangUsedFlags())
}

func exactSDKFlags(flags []uint32) bool {
	var seen uint16
	for _, flag := range flags {
		if flag < 1 || flag > 8 || seen&(1<<flag) != 0 {
			return false
		}
		seen |= 1 << flag
	}
	return true
}

func boundedDuration(value *durationpb.Duration, max time.Duration) bool {
	return value != nil && value.IsValid() && allowedFields(value.ProtoReflect(), "seconds", "nanos") &&
		value.AsDuration() > 0 && value.AsDuration() <= max
}

func exactActivity(
	attributes *commandpb.ScheduleActivityTaskCommandAttributes, receipt nativeTaskReceipt, scope workflowTaskContext,
) bool {
	if attributes == nil || attributes.GetRequestEagerExecution() || attributes.GetTaskQueue().GetName() != assignedManagerQueue ||
		attributes.GetTaskQueue().GetNormalName() != "" ||
		(attributes.GetTaskQueue().GetKind() != enumspb.TASK_QUEUE_KIND_NORMAL && attributes.GetTaskQueue().GetKind() != enumspb.TASK_QUEUE_KIND_UNSPECIFIED) ||
		!allowedFields(attributes.ProtoReflect(), "activity_id", "activity_type", "task_queue", "input", "header",
			"schedule_to_close_timeout", "start_to_close_timeout", "retry_policy", "use_workflow_build_id", "priority") ||
		!permittedManagerActivity(scope.WorkflowType, attributes.GetActivityType().GetName()) ||
		(slices.Contains([]string{planDispatchReadActivity, managerReviewActivity, managerReceiptActivity}, attributes.GetActivityType().GetName()) &&
			scope.WorkflowContractVersion != planWorkerWorkflowMajor) {
		return false
	}
	if !boundedDuration(attributes.GetScheduleToCloseTimeout(), 15*time.Minute) ||
		!boundedDuration(attributes.GetStartToCloseTimeout(), 30*time.Second) ||
		(attributes.GetHeader() != nil && !allowedFields(attributes.GetHeader().ProtoReflect())) ||
		(attributes.GetPriority() != nil && !allowedFields(attributes.GetPriority().ProtoReflect())) ||
		!allowedFields(attributes.GetTaskQueue().ProtoReflect(), "name", "kind") ||
		!allowedFields(attributes.GetActivityType().ProtoReflect(), "name") {
		return false
	}
	retry := attributes.GetRetryPolicy()
	if retry == nil || !allowedFields(retry.ProtoReflect(), "maximum_attempts", "initial_interval", "maximum_interval", "backoff_coefficient", "non_retryable_error_types") {
		return false
	}
	maxRetryInterval := 30 * time.Second
	if retry.GetMaximumAttempts() == 1 {
		maxRetryInterval = 100 * time.Second // Pinned SDK default. The Activity has only one attempt.
	}
	if (retry.GetInitialInterval() != nil && !boundedDuration(retry.GetInitialInterval(), time.Second)) ||
		(retry.GetMaximumInterval() != nil && !boundedDuration(retry.GetMaximumInterval(), maxRetryInterval)) ||
		(retry.GetBackoffCoefficient() != 0 && retry.GetBackoffCoefficient() != 2) {
		return false
	}
	if attributes.GetActivityType().GetName() == "complete_manager_intake" || attributes.GetActivityType().GetName() == managerReviewActivity {
		if retry.GetMaximumAttempts() != 1 || len(retry.GetNonRetryableErrorTypes()) != 0 {
			return false
		}
	} else if retry.GetMaximumAttempts() != 0 || !slices.Equal(retry.GetNonRetryableErrorTypes(), []string{"PermanentPlatformError"}) {
		return false
	}
	var input boundActivityInput
	if attributes.GetActivityType().GetName() == managerReceiptActivity {
		var recovery managerReceiptInput
		dispatch, exact := managerReceiptActivityBinding(attributes.GetActivityId(), receipt.OperationID)
		if !exact || !exactTaskPayloadLimit(attributes.GetInput(), &recovery, 1024) || recovery.Dispatch != dispatch {
			return false
		}
		input = recovery.Reference
	} else if attributes.GetActivityType().GetName() == managerReviewActivity {
		var review managerReviewInput
		run, result, decision, exact := managerReviewActivityBinding(attributes.GetActivityId())
		if !exact || !exactTaskPayloadLimit(attributes.GetInput(), &review, 1024) || review.DecisionID != decision ||
			review.Receipt.WorkerRunID != run || review.Receipt.WorkerResultID != result {
			return false
		}
		input = review.Reference
	} else {
		activityID, err := strconv.Atoi(attributes.GetActivityId())
		if err != nil || activityID < 1 || strconv.Itoa(activityID) != attributes.GetActivityId() || !exactTaskPayload(attributes.GetInput(), &input) {
			return false
		}
	}
	if input.AssignmentID != scope.AssignmentID ||
		input.Operation.OperationID != receipt.OperationID || input.WorkflowID != "operation-"+receipt.OperationID ||
		input.WorkflowRunID != receipt.WorkflowRunID {
		return false
	}
	canonical, err := json.Marshal(assignedInput{input.AssignmentID, scope.WorkflowContractVersion, input.Operation})
	digest := sha256.Sum256(canonical)
	return err == nil && hex.EncodeToString(digest[:]) == scope.InputSha256
}

func exactManagerReviewPatch(attributes *commandpb.RecordMarkerCommandAttributes, scope workflowTaskContext) bool {
	if scope.WorkflowType != "PlanExecutionWorkflow" || scope.WorkflowContractVersion != planWorkerWorkflowMajor ||
		attributes == nil || attributes.GetMarkerName() != "core_patch" || len(attributes.GetDetails()) != 1 ||
		!allowedFields(attributes.ProtoReflect(), "marker_name", "details") {
		return false
	}
	var data struct {
		ID         string `json:"id"`
		Deprecated bool   `json:"deprecated"`
	}
	return exactTaskPayload(attributes.GetDetails()["patch-data"], &data) && data.ID == managerReviewPatch && !data.Deprecated
}

func (c *nativeAuthorizationClient) allowWorkflowCompletion(ctx context.Context, request *workflowservice.RespondWorkflowTaskCompletedRequest) (accepted, available bool) {
	if request == nil || request.GetReturnNewWorkflowTask() || request.GetForceCreateNewWorkflowTask() ||
		request.GetStickyAttributes() != nil || len(request.GetCommands()) > 2 || request.GetIdentity() != managerRPCIdentity ||
		!discardWorkerInstanceKey(request.ProtoReflect(), 19) || !allowedFields(
		request.ProtoReflect(), "task_token", "commands", "identity", "namespace", "worker_version_stamp", "sdk_metadata", "metering_metadata", "capabilities",
	) {
		return false, true
	}
	if !exactWorkerVersion(request.GetWorkerVersionStamp()) || !exactSDKMetadata(request.GetSdkMetadata()) ||
		(request.GetMeteringMetadata() != nil && !allowedFields(request.GetMeteringMetadata().ProtoReflect())) ||
		(request.GetCapabilities() != nil && !allowedFields(request.GetCapabilities().ProtoReflect(), "discard_speculative_workflow_task_with_events")) {
		return false, true
	}
	receipt, exact := issuedTaskReceipt(request.GetTaskToken(), "WORKFLOW")
	if !exact {
		return false, true
	}
	scope, authorized, available := c.workflowTaskScope(ctx, receipt)
	if !authorized {
		return false, available
	}
	markers, actions := 0, 0
	for index, command := range request.GetCommands() {
		if !allowedFields(command.ProtoReflect(), "command_type", "schedule_activity_task_command_attributes",
			"complete_workflow_execution_command_attributes", "fail_workflow_execution_command_attributes", "start_timer_command_attributes",
			"record_marker_command_attributes") {
			return false, true
		}
		switch command.GetCommandType() {
		case enumspb.COMMAND_TYPE_RECORD_MARKER:
			markers++
			if index != 0 || markers > 1 || !exactManagerReviewPatch(command.GetRecordMarkerCommandAttributes(), scope) {
				return false, true
			}
		case enumspb.COMMAND_TYPE_SCHEDULE_ACTIVITY_TASK:
			actions++
			scheduled := command.GetScheduleActivityTaskCommandAttributes()
			if scheduled.GetTaskQueue().GetName() == assignedWorkerQueue {
				intent, exact := exactWorkerSchedule(scheduled, receipt, scope)
				if !exact {
					return false, true
				}
				accepted, available := c.checkExecutionAuthority(ctx, "authorize-worker-schedule", intent)
				if !accepted {
					return false, available
				}
			} else if !exactActivity(scheduled, receipt, scope) {
				return false, true
			}
		case enumspb.COMMAND_TYPE_COMPLETE_WORKFLOW_EXECUTION:
			actions++
			attributes := command.GetCompleteWorkflowExecutionCommandAttributes()
			if attributes == nil || !allowedFields(attributes.ProtoReflect(), "result") ||
				!exactTerminalStatus(attributes.GetResult(), receipt.OperationID, scope.OperationStatus) {
				return false, true
			}
		case enumspb.COMMAND_TYPE_FAIL_WORKFLOW_EXECUTION:
			actions++
			attributes := command.GetFailWorkflowExecutionCommandAttributes()
			if attributes == nil || !allowedFields(attributes.ProtoReflect(), "failure") {
				return false, true
			}
			clean, proof := cleanWorkflowFailure(attributes.GetFailure(), scope)
			if clean == nil || !c.authorize(ctx, "check-task", proof.receipt(request.GetTaskToken(), receipt)) {
				return false, true
			}
			attributes.Failure = clean
		case enumspb.COMMAND_TYPE_START_TIMER:
			actions++
			timer := command.GetStartTimerCommandAttributes()
			timerID, err := strconv.Atoi(timer.GetTimerId())
			if timer == nil || !allowedFields(timer.ProtoReflect(), "timer_id", "start_to_fire_timeout") ||
				err != nil || timerID < 1 || strconv.Itoa(timerID) != timer.GetTimerId() ||
				!boundedDuration(timer.GetStartToFireTimeout(), 30*time.Second) || timer.GetStartToFireTimeout().AsDuration() != 30*time.Second {
				return false, true
			}
		default:
			return false, true
		}
		if actions > 1 {
			return false, true
		}
	}
	return true, true
}

func (c *nativeAuthorizationClient) allowActivityCompletion(
	ctx context.Context, request *workflowservice.RespondActivityTaskCompletedRequest,
) (accepted, available bool) {
	if request == nil || request.GetIdentity() != managerRPCIdentity || !exactWorkerVersion(request.GetWorkerVersion()) ||
		!allowedFields(request.ProtoReflect(), "task_token", "result", "identity", "namespace", "worker_version") {
		return false, true
	}
	receipt, exact := issuedTaskReceipt(request.GetTaskToken(), "ACTIVITY")
	if !exact {
		return false, true
	}
	facts, err := tasktoken.NewSerializer().Deserialize(request.GetTaskToken())
	if err != nil {
		return false, true
	}
	if facts.GetActivityType() == planDispatchReadActivity {
		accepted, available := c.checkExecutionAuthority(ctx, "check-task", receipt)
		if !accepted {
			return false, available
		}
		return c.allowPlanDispatchResult(ctx, request, receipt)
	}
	if facts.GetActivityType() == managerReviewActivity {
		return exactManagerReviewResult(request.GetResult(), receipt.OperationID, facts.GetActivityId()) && c.authorize(ctx, "check-task", receipt), true
	}
	if facts.GetActivityType() == managerReceiptActivity {
		return exactManagerReceiptResult(request.GetResult(), receipt.OperationID, facts.GetActivityId()) && c.authorize(ctx, "check-task", receipt), true
	}
	return exactStatus(request.GetResult(), receipt.OperationID) && c.authorize(ctx, "check-task", receipt), true
}
