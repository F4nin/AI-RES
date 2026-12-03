package consultationactivity

import (
	"context"
	"errors"
	"testing"
	"time"

	workflowpb "go.temporal.io/api/workflow/v1"
	"go.temporal.io/server/api/historyservice/v1"
	"go.temporal.io/server/common/definition"
	"google.golang.org/grpc"
)

type stubHistory func(*historyservice.DescribeWorkflowExecutionRequest) (*historyservice.DescribeWorkflowExecutionResponse, error)

func (stub stubHistory) DescribeWorkflowExecution(_ context.Context, request *historyservice.DescribeWorkflowExecutionRequest, _ ...grpc.CallOption) (*historyservice.DescribeWorkflowExecutionResponse, error) {
	return stub(request)
}

func TestRoutedObservationUsesExactRunAndOneBit(t *testing.T) {
	id := "93c7ad5b-1eae-4a56-8c8e-7ea5c106ca67"
	attempt := Attempt{definition.NewWorkflowKey(id, "operation-"+id, id), id, 42, 2, id, 7}
	remaining := 2 * time.Second
	for _, test := range []struct {
		name      string
		reply     *historyservice.DescribeWorkflowExecutionResponse
		err       error
		active    bool
		wantError bool
	}{
		{name: "active", reply: HistoryObservationResult(true), active: true},
		{name: "inactive", reply: HistoryObservationResult(false)},
		{name: "legacy", reply: &historyservice.DescribeWorkflowExecutionResponse{}, wantError: true},
		{name: "unavailable", err: errors.New("unavailable"), wantError: true},
		{name: "missing", wantError: true},
	} {
		t.Run(test.name, func(t *testing.T) {
			stub := stubHistory(func(request *historyservice.DescribeWorkflowExecutionRequest) (*historyservice.DescribeWorkflowExecutionResponse, error) {
				value, requested, err := DecodeHistoryObservation(request)
				if err != nil || !requested || value.Attempt != attempt || value.Remaining != remaining {
					t.Fatal("routed request must decode as the exact attempt")
				}
				return test.reply, test.err
			})
			got, err := ObserveOnHistory(t.Context(), stub, attempt, remaining)
			if got != test.active || (err != nil) != test.wantError {
				t.Fatalf("ObserveOnHistory returned (%t, %v)", got, err)
			}
		})
	}
}

func TestRejectMalformedHistoryObservation(t *testing.T) {
	id := "93c7ad5b-1eae-4a56-8c8e-7ea5c106ca67"
	attempt := Attempt{definition.NewWorkflowKey(id, "operation-"+id, id), id, 42, 2, id, 7}
	stub := stubHistory(func(request *historyservice.DescribeWorkflowExecutionRequest) (*historyservice.DescribeWorkflowExecutionResponse, error) {
		raw := request.ProtoReflect().GetUnknown()
		request.ProtoReflect().SetUnknown(append(raw, raw...))
		if _, requested, err := DecodeHistoryObservation(request); !requested || err == nil {
			t.Fatal("duplicate observation frame was accepted")
		}
		// Redundant zero group in the tag encodes the same protobuf value.
		tag := observationTag()
		noncanonical := append(append([]byte(nil), tag[:len(tag)-1]...), tag[len(tag)-1]|0x80, 0)
		request.ProtoReflect().SetUnknown(append(noncanonical, raw[len(tag):]...))
		if _, requested, err := DecodeHistoryObservation(request); !requested || err == nil {
			t.Fatal("noncanonical observation tag was accepted")
		}
		request.ProtoReflect().SetUnknown(nil)
		if _, requested, err := DecodeHistoryObservation(request); requested || err != nil {
			t.Fatal("legacy History request no longer uses ordinary Describe")
		}
		both := HistoryObservationResult(true)
		both.WorkflowExecutionInfo = &workflowpb.WorkflowExecutionInfo{}
		return both, nil
	})
	if active, err := ObserveOnHistory(t.Context(), stub, attempt, 0); active || err == nil {
		t.Fatal("History response carrying metadata was accepted")
	}
	attempt.Workflow.RunID = ""
	if _, err := ObserveOnHistory(t.Context(), nil, attempt, 0); err == nil {
		t.Fatal("missing Run ID could fall back to current Run")
	}
}
