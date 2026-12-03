package consultationactivity

import (
	"bytes"
	"context"
	"encoding/json"
	"regexp"
	"strings"
	"time"

	"github.com/pborman/uuid"
	commonpb "go.temporal.io/api/common/v1"
	"go.temporal.io/api/serviceerror"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/api/historyservice/v1"
	historyclient "go.temporal.io/server/client/history"
	"go.temporal.io/server/common/definition"
	"google.golang.org/grpc"
	"google.golang.org/protobuf/encoding/protowire"
	"google.golang.org/protobuf/reflect/protoreflect"
)

const observationField protowire.Number = 50001

func HistoryObservationUnavailable() error {
	return serviceerror.NewUnavailable("Activity observation unavailable")
}

// HistoryRoutingEnabled keeps the internode extension disabled unless the
// protected binary opts in explicitly. The current composition is test-only.
func HistoryRoutingEnabled() bool {
	return historyRoutingEnabled
}

type wireObservation struct {
	WorkerRun string        `json:"workerRunId"`
	EventID   int64         `json:"scheduledEventId"`
	Attempt   int32         `json:"attempt"`
	RequestID string        `json:"startRequestId"`
	Stamp     int32         `json:"stamp"`
	Remaining time.Duration `json:"minimumRemainingNanos"`
	WindowID  string        `json:"windowId,omitempty"`
	Receipt   string        `json:"receiptSha256,omitempty"`
}

type HistoryClient interface {
	DescribeWorkflowExecution(context.Context, *historyservice.DescribeWorkflowExecutionRequest, ...grpc.CallOption) (*historyservice.DescribeWorkflowExecutionResponse, error)
}

// ObserveOnHistory uses the existing internal routing on namespace and Workflow
// ID. Callers must have already authenticated and resolved an exact receipt.
func ObserveOnHistory(ctx context.Context, client HistoryClient, attempt Attempt, remaining time.Duration) (bool, error) {
	return observeOnHistory(ctx, client, attempt, remaining, Window{})
}

func observeOnHistory(ctx context.Context, client HistoryClient, attempt Attempt, remaining time.Duration, window Window) (bool, error) {
	data, err := json.Marshal(wireObservation{
		attempt.WorkerRunID, attempt.ScheduledEventID, attempt.Number, attempt.StartRequestID, attempt.Stamp, remaining, window.ID, window.Receipt,
	})
	if err != nil {
		return false, err
	}
	request := &historyservice.DescribeWorkflowExecutionRequest{
		NamespaceId: attempt.Workflow.NamespaceID,
		Request: &workflowservice.DescribeWorkflowExecutionRequest{Execution: &commonpb.WorkflowExecution{
			WorkflowId: attempt.Workflow.WorkflowID, RunId: attempt.Workflow.RunID,
		}},
	}
	request.ProtoReflect().SetUnknown(protowire.AppendBytes(observationTag(), data))
	if _, _, err := DecodeHistoryObservation(request); err != nil {
		return false, err
	}
	// Prevent Temporal retry and shard redirect from dispatching the same
	// admission twice. A nonempty request also commits the gRPC retry buffer.
	ctx = historyclient.WithSingleConsultationAttempt(ctx)
	response, err := client.DescribeWorkflowExecution(ctx, request, grpc.MaxRetryRPCBufferSize(0))
	if err != nil {
		return false, err
	}
	if response != nil {
		message := response.ProtoReflect()
		hasDetails := false
		message.Range(func(protoreflect.FieldDescriptor, protoreflect.Value) bool {
			hasDetails = true
			return false
		})
		if !hasDetails {
			raw := message.GetUnknown()
			if bytes.Equal(raw, historyDecision(false)) {
				return false, nil
			}
			if bytes.Equal(raw, historyDecision(true)) {
				return true, nil
			}
		}
	}
	return false, HistoryObservationUnavailable()
}

type HistoryObservation struct {
	Attempt   Attempt
	Remaining time.Duration
	Window    Window
}

// DecodeHistoryObservation recognizes only the dedicated internal extension.
// A legacy Describe contains no extension, and keeps its normal behavior.
func DecodeHistoryObservation(request *historyservice.DescribeWorkflowExecutionRequest) (HistoryObservation, bool, error) {
	if request == nil {
		return HistoryObservation{}, false, nil
	}
	unknown := request.ProtoReflect().GetUnknown()
	raw := unknown
	for len(raw) != 0 {
		number, kind, n := protowire.ConsumeTag(raw)
		if n < 0 {
			return HistoryObservation{}, false, serviceerror.NewInvalidArgument("Invalid History observation")
		}
		if number == observationField {
			if len(raw) != len(unknown) || !bytes.Equal(raw[:n], observationTag()) {
				return HistoryObservation{}, true, serviceerror.NewInvalidArgument("Invalid History observation")
			}
			return decodeObservation(request, kind, raw[n:])
		}
		size := protowire.ConsumeFieldValue(number, kind, raw[n:])
		if size < 0 {
			return HistoryObservation{}, false, serviceerror.NewInvalidArgument("Invalid History observation")
		}
		raw = raw[n+size:]
	}
	return HistoryObservation{}, false, nil
}

func decodeObservation(request *historyservice.DescribeWorkflowExecutionRequest, kind protowire.Type, raw []byte) (HistoryObservation, bool, error) {
	invalid := serviceerror.NewInvalidArgument("Invalid History observation")
	if kind != protowire.BytesType || len(raw) > 384 {
		return HistoryObservation{}, true, invalid
	}
	body, n := protowire.ConsumeBytes(raw)
	var wire wireObservation
	if n != len(raw) || !bytes.Equal(raw, protowire.AppendBytes(nil, body)) || json.Unmarshal(body, &wire) != nil {
		return HistoryObservation{}, true, invalid
	}
	canonical, err := json.Marshal(wire)
	if err != nil || !bytes.Equal(canonical, body) {
		return HistoryObservation{}, true, invalid
	}
	describe := request.GetRequest()
	execution := describe.GetExecution()
	if execution == nil || describe.GetNamespace() != "" ||
		len(describe.ProtoReflect().GetUnknown()) != 0 || len(execution.ProtoReflect().GetUnknown()) != 0 {
		return HistoryObservation{}, true, invalid
	}
	attempt := Attempt{definition.NewWorkflowKey(request.GetNamespaceId(), execution.GetWorkflowId(), execution.GetRunId()),
		wire.WorkerRun, wire.EventID, wire.Attempt, wire.RequestID, wire.Stamp}
	operation, assigned := strings.CutPrefix(execution.GetWorkflowId(), "operation-")
	if !attempt.valid() || !assigned || !exactUUID(operation) || !exactUUID(attempt.Workflow.NamespaceID) ||
		!exactUUID(attempt.Workflow.RunID) || !exactUUID(wire.WorkerRun) || !exactUUID(wire.RequestID) || wire.Remaining < 0 {
		return HistoryObservation{}, true, invalid
	}
	window := Window{wire.WindowID, wire.Receipt}
	if window != (Window{}) && (!exactUUID(window.ID) || !receiptHash.MatchString(window.Receipt) || wire.Remaining > maxWindowDuration) {
		return HistoryObservation{}, true, invalid
	}
	return HistoryObservation{attempt, wire.Remaining, window}, true, nil
}

var receiptHash = regexp.MustCompile(`^[0-9a-f]{64}$`)

func exactUUID(value string) bool {
	id := uuid.Parse(value)
	return id != nil && id.String() == value
}

func HistoryObservationResult(active bool) *historyservice.DescribeWorkflowExecutionResponse {
	response := &historyservice.DescribeWorkflowExecutionResponse{}
	response.ProtoReflect().SetUnknown(historyDecision(active))
	return response
}

func observationTag() []byte {
	return protowire.AppendTag(nil, observationField, protowire.BytesType)
}

func historyDecision(active bool) []byte {
	return protowire.AppendVarint(protowire.AppendTag(nil, observationField, protowire.VarintType), protowire.EncodeBool(active))
}
