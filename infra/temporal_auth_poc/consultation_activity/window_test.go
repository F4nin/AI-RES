package consultationactivity

import (
	"fmt"
	"testing"
	"time"

	"google.golang.org/protobuf/types/known/timestamppb"
)

func TestWindowCannotBeExtendedOrReused(t *testing.T) {
	attempt, activity, wall := issuedAttempt()
	mono := time.Now()
	epoch := &clockEpoch{}
	window := Window{ID: "one", Receipt: "receipt"}
	newTable := func() *windowTable { return &windowTable{entries: make(map[string]windowEntry)} }
	table := newTable()
	if table.finish(window, attempt, 12, epoch, wall, mono) {
		t.Fatal("confirmation without a successful opening")
	}
	if !table.begin(window, attempt, 12, epoch, wall, mono, time.Second) {
		t.Fatal("could not open a window")
	}
	if newTable().finish(window, attempt, 12, epoch, wall, mono) || table.finish(window, attempt, 13, epoch, wall, mono) {
		t.Fatal("confirmation used a new process or different shard generation")
	}
	other := window
	other.Receipt = "other"
	if table.finish(other, attempt, 12, epoch, wall, mono) || table.begin(window, attempt, 13, epoch, wall, mono, time.Second) {
		t.Fatal("opening/reuse after a receipt or owner change")
	}
	if !table.finish(window, attempt, 12, epoch, wall, mono) || table.finish(window, attempt, 12, epoch, wall, mono) ||
		table.begin(window, attempt, 12, epoch, wall, mono, time.Second) {
		t.Fatal("window is not one-use, or a duplicate opening extended it")
	}

	expired := Window{ID: "two", Receipt: "receipt"}
	if !table.begin(expired, attempt, 12, epoch, wall, mono, time.Second) {
		t.Fatal("could not open expiry case")
	}
	// History can accept a late heartbeat while the timeout task is delayed.
	// Even when a new state sample is positive, the old window is expired.
	later := wall.Add(2 * time.Second)
	activity.LastHeartbeatUpdateTime = activity.StartedTime
	if activeAttempt(activity, attempt, later, 0) {
		t.Fatal("test setup expected a due heartbeat")
	}
	activity.LastHeartbeatUpdateTime = timestamppb.New(later)
	if !activeAttempt(activity, attempt, later, 0) || table.finish(expired, attempt, 12, epoch, later, mono.Add(2*time.Second)) {
		t.Fatal("a late heartbeat revived an expired authorization window")
	}
}

func TestWindowChecksBothClocksAndCapacity(t *testing.T) {
	attempt, _, wall := issuedAttempt()
	mono := time.Now()
	epoch := &clockEpoch{}
	for _, test := range []struct {
		wallDelta time.Duration
		monoDelta time.Duration
	}{
		{-time.Second, time.Millisecond},
		{time.Second, time.Millisecond},
		{time.Millisecond, time.Second},
	} {
		table := windowTable{entries: make(map[string]windowEntry)}
		window := Window{ID: "time", Receipt: "receipt"}
		if !table.begin(window, attempt, 12, epoch, wall, mono, time.Second) ||
			table.finish(window, attempt, 12, epoch, wall.Add(test.wallDelta), mono.Add(test.monoDelta)) {
			t.Fatalf("unsafe clock interval accepted: %+v", test)
		}
	}
	table := windowTable{entries: make(map[string]windowEntry)}
	for i := 0; i < maxWindowEntries; i++ {
		if !table.begin(Window{ID: fmt.Sprint(i), Receipt: "receipt"}, attempt, 12, epoch, wall, mono, time.Second) {
			t.Fatal("could not fill table")
		}
	}
	extra := Window{ID: "extra", Receipt: "receipt"}
	if table.begin(extra, attempt, 12, epoch, wall, mono, time.Second) ||
		!table.begin(extra, attempt, 12, epoch, wall.Add(maxWindowDuration), mono.Add(maxWindowDuration), time.Second) {
		t.Fatal("capacity or expiration bound not enforced")
	}
}
