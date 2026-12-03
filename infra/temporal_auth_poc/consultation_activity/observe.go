package consultationactivity

import (
	"context"
	"time"

	persistencespb "go.temporal.io/server/api/persistence/v1"
	"go.temporal.io/server/common"
	"go.temporal.io/server/common/clock"
	"go.temporal.io/server/common/definition"
	"go.temporal.io/server/common/locks"
	"go.temporal.io/server/service/history/api"
	historyi "go.temporal.io/server/service/history/interfaces"
	"google.golang.org/protobuf/types/known/durationpb"
	"google.golang.org/protobuf/types/known/timestamppb"
)

const workerActivityPrefix = "worker-run-"

// Attempt is private to the native server. StartRequestID and Stamp must
// be captured from the accepted start and bound to the issuance receipt.
type Attempt struct {
	Workflow         definition.WorkflowKey
	WorkerRunID      string
	ScheduledEventID int64
	Number           int32
	StartRequestID   string
	Stamp            int32
}

func (attempt Attempt) valid() bool {
	return attempt.Workflow.NamespaceID != "" && attempt.Workflow.WorkflowID != "" && attempt.Workflow.RunID != "" &&
		attempt.WorkerRunID != "" && attempt.ScheduledEventID > 0 && attempt.Number > 0 &&
		attempt.StartRequestID != "" && attempt.Stamp >= 0
}

// Observe reads one Activity under the exact Workflow Run's lease. An error
// means the state could not be established. A caller can require a remaining
// timer window that spans its separate local authorization. It must bound that
// interval itself. No native state leaves this call.
func Observe(
	ctx context.Context,
	checker api.WorkflowConsistencyChecker,
	shard historyi.ShardContext,
	attempt Attempt,
	minimumRemaining time.Duration,
) (_ bool, retErr error) {
	if !attempt.valid() || minimumRemaining < 0 {
		return false, nil
	}
	return observe(ctx, checker, shard, attempt, minimumRemaining, Window{})
}

func ObserveWindow(
	ctx context.Context, checker api.WorkflowConsistencyChecker, shard historyi.ShardContext,
	attempt Attempt, minimumRemaining time.Duration, window Window,
) (bool, error) {
	if !attempt.valid() || minimumRemaining < 0 || minimumRemaining > maxWindowDuration || window.ID == "" || window.Receipt == "" {
		return false, nil
	}
	return observe(ctx, checker, shard, attempt, minimumRemaining, window)
}

func observe(
	ctx context.Context, checker api.WorkflowConsistencyChecker, shard historyi.ShardContext,
	attempt Attempt, minimumRemaining time.Duration, window Window,
) (_ bool, retErr error) {
	lease, err := checker.GetWorkflowLease(ctx, nil, attempt.Workflow, locks.PriorityHigh)
	if err != nil {
		return false, err
	}
	defer func() { lease.GetReleaseFn()(retErr) }()
	state := lease.GetMutableState()
	if ctx.Err() != nil {
		return false, ctx.Err()
	}
	if state.GetWorkflowKey() != attempt.Workflow || state.GetExecutionInfo().GetWorkflowTypeName() != "PlanExecutionWorkflow" ||
		!state.IsWorkflowExecutionRunning() || state.IsCancelRequested() {
		return false, nil
	}
	activity, found := state.GetActivityInfo(attempt.ScheduledEventID)
	if !found {
		return false, nil
	}
	// Capture the range associated with this local snapshot before
	// sampling time and checking it against persistence.
	var rangeID int64
	if window.ID != "" {
		rangeID = shard.GetRangeID()
	}
	wallClock := shard.GetTimeSource()
	var openingEpoch *clockEpoch
	if window.ID != "" {
		// The witness monitors the local CLOCK_REALTIME used by History.
		if _, ok := wallClock.(clock.RealTimeSource); !ok {
			return false, nil
		}
		if minimumRemaining > 0 {
			openingEpoch = nativeClock.sample(true)
			if openingEpoch == nil {
				return false, nil
			}
		}
	}
	monotonicNow := time.Now()
	wallNow := wallClock.Now()
	if !activeAttempt(activity, attempt, wallNow, minimumRemaining) {
		return false, nil
	}
	// Verify ownership after sampling time, while holding the Workflow
	// lease, so a stale cache cannot authorize a positive observation.
	if err := shard.AssertOwnership(ctx); err != nil {
		return false, err
	}
	if err := ctx.Err(); err != nil {
		return false, err
	}
	if window.ID == "" {
		return true, nil
	}
	if rangeID != shard.GetRangeID() {
		return false, nil
	}
	// A clock step during the first sample cannot establish an opening.
	// Confirmation validates the same kernel witness after reading time.
	epoch := nativeClock.sample(false)
	if minimumRemaining > 0 {
		return openingEpoch == epoch && nativeWindows.begin(window, attempt, rangeID, epoch, wallNow, monotonicNow, minimumRemaining), nil
	}
	return nativeWindows.finish(window, attempt, rangeID, epoch, wallNow, monotonicNow), nil
}

func activeAttempt(activity *persistencespb.ActivityInfo, attempt Attempt, now time.Time, minimumRemaining time.Duration) bool {
	if activity.GetActivityId() != workerActivityPrefix+attempt.WorkerRunID ||
		activity.GetScheduledEventId() != attempt.ScheduledEventID || activity.GetAttempt() != attempt.Number ||
		activity.GetRequestId() != attempt.StartRequestID || activity.GetStamp() != attempt.Stamp ||
		activity.GetActivityType().GetName() != "execute_worker_run" || activity.GetTaskQueue() != "ai-res-workers" ||
		activity.GetStartedEventId() == common.EmptyEventID ||
		activity.GetCancelRequested() || activity.GetPaused() || activity.GetActivityReset() || activity.GetResetHeartbeats() {
		return false
	}

	started := activity.GetStartedTime()
	scheduled := activity.GetFirstScheduledTime()
	if !beforeDeadline(now, minimumRemaining, started, activity.GetStartToCloseTimeout()) ||
		!beforeDeadline(now, minimumRemaining, scheduled, activity.GetScheduleToCloseTimeout()) || scheduled.AsTime().After(started.AsTime()) {
		return false
	}
	// A delayed timeout task must not be used as evidence that the worker
	// was live. Check the heartbeat deadline even while the Activity is pending.
	lastHeartbeat := started
	if heartbeat := activity.GetLastHeartbeatUpdateTime(); heartbeat != nil {
		if heartbeat.CheckValid() != nil || heartbeat.AsTime().After(now) {
			return false
		}
		if heartbeat.AsTime().After(started.AsTime()) {
			lastHeartbeat = heartbeat
		}
	}
	return beforeDeadline(now, minimumRemaining, lastHeartbeat, activity.GetHeartbeatTimeout())
}

func beforeDeadline(now time.Time, minimumRemaining time.Duration, since *timestamppb.Timestamp, timeout *durationpb.Duration) bool {
	if since == nil || since.CheckValid() != nil || timeout == nil || timeout.CheckValid() != nil {
		return false
	}
	started := since.AsTime()
	duration := timeout.AsDuration()
	return duration > 0 && !started.After(now) && now.Add(minimumRemaining).Before(started.Add(duration))
}
