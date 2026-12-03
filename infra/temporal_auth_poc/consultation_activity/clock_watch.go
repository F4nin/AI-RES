package consultationactivity

import "sync"

// clockTimer is pending until it expires, the kernel cancels it, or its
// status becomes unavailable. Any of those outcomes invalidate its epoch.
type clockTimer interface {
	pending() bool
	close()
}

type clockEpoch struct {
	timer clockTimer
}

type clockWatch struct {
	mu      sync.Mutex
	arm     func() clockTimer
	current *clockEpoch
}

var nativeClock = clockWatch{arm: armRealtimeTimer}

func (watch *clockWatch) sample(opening bool) *clockEpoch {
	watch.mu.Lock()
	defer watch.mu.Unlock()
	if epoch := watch.pendingEpoch(); epoch != nil || !opening {
		return epoch
	}
	// Only a fresh opening can acquire a new witness. Existing windows
	// retain their old epoch and cannot use it to establish continuity.
	if timer := watch.arm(); timer != nil {
		watch.current = &clockEpoch{timer: timer}
	}
	return watch.pendingEpoch()
}

func (watch *clockWatch) pendingEpoch() *clockEpoch {
	if watch.current != nil && !watch.current.timer.pending() {
		watch.current.timer.close()
		watch.current = nil
	}
	return watch.current
}
