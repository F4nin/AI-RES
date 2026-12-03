package consultationactivity

import (
	"context"
	"testing"
	"time"

	commonpb "go.temporal.io/api/common/v1"
	persistencespb "go.temporal.io/server/api/persistence/v1"
	"go.temporal.io/server/common"
	"go.temporal.io/server/common/clock"
	"go.temporal.io/server/common/definition"
	"go.temporal.io/server/common/locks"
	"go.temporal.io/server/service/history/api"
	historyi "go.temporal.io/server/service/history/interfaces"
	"go.uber.org/mock/gomock"
	"google.golang.org/protobuf/types/known/durationpb"
	"google.golang.org/protobuf/types/known/timestamppb"
)

func issuedAttempt() (Attempt, *persistencespb.ActivityInfo, time.Time) {
	now := time.Date(2026, 12, 1, 12, 0, 0, 0, time.UTC)
	attempt := Attempt{
		Workflow: definition.NewWorkflowKey("namespace", "operation-plan", "workflow-run"), WorkerRunID: "author",
		ScheduledEventID: 8, Number: 1, StartRequestID: "first-start", Stamp: 3,
	}
	info := &persistencespb.ActivityInfo{
		ActivityId: "worker-run-author", ActivityType: &commonpb.ActivityType{Name: "execute_worker_run"},
		TaskQueue: "ai-res-workers", ScheduledEventId: 8, Attempt: 1, RequestId: "first-start", Stamp: 3,
		StartedEventId: common.TransientEventID, StartedTime: timestamppb.New(now.Add(-15 * time.Second)),
		FirstScheduledTime:      timestamppb.New(now.Add(-20 * time.Second)),
		LastHeartbeatUpdateTime: timestamppb.New(now.Add(-3 * time.Second)),
		StartToCloseTimeout:     durationpb.New(30 * time.Second),
		ScheduleToCloseTimeout:  durationpb.New(time.Minute),
		HeartbeatTimeout:        durationpb.New(10 * time.Second),
	}
	return attempt, info, now
}

func TestActiveAttempt(t *testing.T) {
	attempt, info, now := issuedAttempt()
	if !activeAttempt(info, attempt, now, 0) {
		t.Fatal("expected current attempt with a transient start event to be active")
	}
	cases := []struct {
		name   string
		change func(*persistencespb.ActivityInfo)
	}{
		{"wrong worker", func(a *persistencespb.ActivityInfo) { a.ActivityId = "worker-run-other" }},
		{"same activity id rescheduled", func(a *persistencespb.ActivityInfo) { a.ScheduledEventId++ }},
		{"retry", func(a *persistencespb.ActivityInfo) { a.Attempt++ }},
		{"new start at same attempt number", func(a *persistencespb.ActivityInfo) { a.RequestId = "new-start" }},
		{"options changed", func(a *persistencespb.ActivityInfo) { a.Stamp++ }},
		{"wrong queue", func(a *persistencespb.ActivityInfo) { a.TaskQueue = "other" }},
		{"wrong type", func(a *persistencespb.ActivityInfo) { a.ActivityType = nil }},
		{"unstarted", func(a *persistencespb.ActivityInfo) { a.StartedEventId = common.EmptyEventID }},
		{"cancel requested", func(a *persistencespb.ActivityInfo) { a.CancelRequested = true }},
		{"paused", func(a *persistencespb.ActivityInfo) { a.Paused = true }},
		{"reset", func(a *persistencespb.ActivityInfo) { a.ActivityReset = true }},
		{"heartbeat reset", func(a *persistencespb.ActivityInfo) { a.ResetHeartbeats = true }},
		{"start to close elapsed", func(a *persistencespb.ActivityInfo) { a.StartToCloseTimeout = durationpb.New(15 * time.Second) }},
		{"schedule to close elapsed", func(a *persistencespb.ActivityInfo) { a.ScheduleToCloseTimeout = durationpb.New(20 * time.Second) }},
		{"heartbeat elapsed", func(a *persistencespb.ActivityInfo) { a.HeartbeatTimeout = durationpb.New(3 * time.Second) }},
		{"future heartbeat", func(a *persistencespb.ActivityInfo) {
			a.LastHeartbeatUpdateTime = timestamppb.New(now.Add(time.Second))
		}},
		{"missing heartbeat after initial window", func(a *persistencespb.ActivityInfo) { a.LastHeartbeatUpdateTime = nil }},
		{"missing first schedule", func(a *persistencespb.ActivityInfo) { a.FirstScheduledTime = nil }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			attempt, activity, now := issuedAttempt()
			tc.change(activity)
			if activeAttempt(activity, attempt, now, 0) {
				t.Fatal("ambiguous or inactive attempt was accepted")
			}
		})
	}
	t.Run("remaining heartbeat window", func(t *testing.T) {
		if !activeAttempt(info, attempt, now, 6*time.Second) || activeAttempt(info, attempt, now, 7*time.Second) {
			t.Fatal("a deadline at the end of the required interval must deny")
		}
	})
	t.Run("initial heartbeat window", func(t *testing.T) {
		attempt, activity, now := issuedAttempt()
		activity.LastHeartbeatUpdateTime = nil
		if !activeAttempt(activity, attempt, now.Add(-10*time.Second), 0) {
			t.Fatal("expected the attempt to be active before the first heartbeat is due")
		}
	})
}

func TestObserveExactWorkflowLease(t *testing.T) {
	for _, outcome := range []string{"active", "completed activity", "closed workflow", "cancelled workflow", "other workflow", "ownership lost", "unavailable"} {
		t.Run(outcome, func(t *testing.T) {
			attempt, activity, now := issuedAttempt()
			ctx := t.Context()
			ctrl := gomock.NewController(t)
			checker := api.NewMockWorkflowConsistencyChecker(ctrl)
			shard := historyi.NewMockShardContext(ctrl)
			acquire := checker.EXPECT().GetWorkflowLease(ctx, nil, attempt.Workflow, locks.PriorityHigh)
			if outcome == "unavailable" {
				acquire.Return(nil, context.DeadlineExceeded)
			} else {
				state := historyi.NewMockMutableState(ctrl)
				released := false
				acquire.Return(api.NewWorkflowLease(nil, func(err error) {
					if (err != nil) != (outcome == "ownership lost") {
						t.Errorf("release with unexpected error: %v", err)
					}
					released = true
				}, state), nil)
				t.Cleanup(func() {
					if !released {
						t.Error("exact Workflow Run lease was not released")
					}
				})
				key := attempt.Workflow
				if outcome == "other workflow" {
					key.RunID = "different-run"
				}
				state.EXPECT().GetWorkflowKey().Return(key)
				if outcome != "other workflow" {
					state.EXPECT().GetExecutionInfo().Return(&persistencespb.WorkflowExecutionInfo{WorkflowTypeName: "PlanExecutionWorkflow"})
					state.EXPECT().IsWorkflowExecutionRunning().Return(outcome != "closed workflow")
				}
				if outcome == "active" || outcome == "completed activity" || outcome == "ownership lost" || outcome == "cancelled workflow" {
					state.EXPECT().IsCancelRequested().Return(outcome == "cancelled workflow")
				}
				if outcome == "active" || outcome == "ownership lost" || outcome == "completed activity" {
					state.EXPECT().GetActivityInfo(attempt.ScheduledEventID).Return(activity, outcome != "completed activity")
				}
				if outcome == "active" {
					gomock.InOrder(shard.EXPECT().GetTimeSource().Return(clock.NewEventTimeSource().Update(now)),
						shard.EXPECT().AssertOwnership(ctx).Return(nil))
				}
				if outcome == "ownership lost" {
					gomock.InOrder(shard.EXPECT().GetTimeSource().Return(clock.NewEventTimeSource().Update(now)),
						shard.EXPECT().AssertOwnership(ctx).Return(context.DeadlineExceeded))
				}
			}
			active, err := Observe(ctx, checker, shard, attempt, 0)
			if active != (outcome == "active") || (err != nil) != (outcome == "unavailable" || outcome == "ownership lost") {
				t.Fatalf("Observe returned (%v, %v)", active, err)
			}
		})
	}
}
