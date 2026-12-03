package consultationactivity

import (
	"bytes"
	"context"
	"time"

	enumspb "go.temporal.io/api/enums/v1"
	workflowpb "go.temporal.io/api/workflow/v1"
	"go.temporal.io/api/workflowservice/v1"
	historyclient "go.temporal.io/server/client/history"
	"go.temporal.io/server/common/definition"
)

type frontendObservationKey struct{}

type FrontendObservation struct {
	WorkerRunID      string
	ScheduledEventID int64
	Number           int32
	StartRequestID   string
	Stamp            int32
	Remaining        time.Duration
	Window           Window
}

// WithFrontendObservation is called only after Frontend authentication.
func WithFrontendObservation(ctx context.Context, observation FrontendObservation) context.Context {
	ctx = historyclient.WithSingleConsultationAttempt(ctx)
	return context.WithValue(ctx, frontendObservationKey{}, observation)
}

func ForwardFrontendObservation(ctx context.Context, client HistoryClient, namespaceID string, request *workflowservice.DescribeWorkflowExecutionRequest) (*workflowservice.DescribeWorkflowExecutionResponse, bool, error) {
	observation, requested := ctx.Value(frontendObservationKey{}).(FrontendObservation)
	if !requested {
		return nil, false, nil
	}
	if !HistoryRoutingEnabled() {
		return nil, true, HistoryObservationUnavailable()
	}
	execution := request.GetExecution()
	active, err := observeOnHistory(ctx, client, Attempt{
		Workflow:    definition.NewWorkflowKey(namespaceID, execution.GetWorkflowId(), execution.GetRunId()),
		WorkerRunID: observation.WorkerRunID, ScheduledEventID: observation.ScheduledEventID,
		Number: observation.Number, StartRequestID: observation.StartRequestID, Stamp: observation.Stamp,
	}, observation.Remaining, observation.Window)
	if err != nil {
		return nil, true, err
	}
	return frontendDecision(active), true, nil
}

func IsFrontendDecision(response *workflowservice.DescribeWorkflowExecutionResponse) bool {
	if response == nil {
		return false
	}
	// No response data beyond the private active/inactive marker.
	raw, err := response.Marshal()
	if err != nil {
		return false
	}
	inactive, _ := frontendDecision(false).Marshal()
	active, _ := frontendDecision(true).Marshal()
	return bytes.Equal(raw, inactive) || bytes.Equal(raw, active)
}

func frontendDecision(active bool) *workflowservice.DescribeWorkflowExecutionResponse {
	// Use a known field so the external SDK bridge preserves it. Inside
	// History the dedicated response remains one bit on its own wire frame.
	status := enumspb.WORKFLOW_EXECUTION_STATUS_COMPLETED
	if active {
		status = enumspb.WORKFLOW_EXECUTION_STATUS_RUNNING
	}
	return &workflowservice.DescribeWorkflowExecutionResponse{
		WorkflowExecutionInfo: &workflowpb.WorkflowExecutionInfo{Status: status},
	}
}
