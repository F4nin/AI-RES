package consultationactivity

import (
	"testing"
	"time"
)

type testClockTimer struct {
	invalid bool
	closed  bool
}

func (timer *testClockTimer) pending() bool { return !timer.invalid }
func (timer *testClockTimer) close()        { timer.closed = true }

func TestWindowNeedsContinuousClockWitness(t *testing.T) {
	attempt, _, wall := issuedAttempt()
	mono := time.Now()
	first := &testClockTimer{}
	timer := first
	watch := &clockWatch{arm: func() clockTimer { return timer }}
	openingEpoch := watch.sample(true)
	if openingEpoch == nil || watch.sample(false) != openingEpoch {
		t.Fatal("pending timer did not establish a stable epoch")
	}
	windows := windowTable{entries: make(map[string]windowEntry)}
	old := Window{ID: "old", Receipt: "receipt"}
	other := Window{ID: "other", Receipt: "receipt"}
	for _, window := range []Window{old, other} {
		if !windows.begin(window, attempt, 12, openingEpoch, wall, mono, time.Second) {
			t.Fatal("could not open a window")
		}
	}

	// Model kernel cancellation after a step forward and back. The two
	// wall/monotonic samples alone still look like ordinary progress.
	first.invalid = true
	laterWall := wall.Add(10 * time.Millisecond)
	laterMono := mono.Add(10 * time.Millisecond)
	if epoch := watch.sample(false); epoch != nil || windows.finish(old, attempt, 12, epoch, laterWall, laterMono) || !first.closed {
		t.Fatal("window accepted or timer left open after witness loss")
	}

	timer = &testClockTimer{}
	newEpoch := watch.sample(true)
	if newEpoch == nil || newEpoch == openingEpoch || windows.finish(other, attempt, 12, newEpoch, laterWall, laterMono) {
		t.Fatal("rearming established continuity for an old window")
	}
	newWindow := Window{ID: "new", Receipt: "receipt"}
	if !windows.begin(newWindow, attempt, 12, newEpoch, laterWall, laterMono, time.Second) ||
		!windows.finish(newWindow, attempt, 12, watch.sample(false), laterWall, laterMono) {
		t.Fatal("fresh window failed after the witness recovered")
	}
}

func TestClockWatchFailsClosedWhenTimerCannotBeArmed(t *testing.T) {
	watch := &clockWatch{arm: func() clockTimer { return nil }}
	if watch.sample(true) != nil {
		t.Fatal("clock watch accepted an unavailable timer")
	}
}

func TestFreshOpeningReplacesInvalidClockWitness(t *testing.T) {
	first := &testClockTimer{}
	next := &testClockTimer{}
	current := first
	arms := 0
	watch := &clockWatch{arm: func() clockTimer {
		arms++
		return current
	}}
	if watch.sample(false) != nil || arms != 0 {
		t.Fatal("confirmation armed a clock witness")
	}
	old := watch.sample(true)
	first.invalid = true
	current = next
	fresh := watch.sample(true)
	if old == nil || fresh == nil || old == fresh || !first.closed || arms != 2 {
		t.Fatal("opening did not acquire a distinct pending witness")
	}
	next.invalid = true
	if watch.sample(false) != nil || !next.closed || arms != 2 {
		t.Fatal("trailing sample replaced its invalid witness")
	}
}
