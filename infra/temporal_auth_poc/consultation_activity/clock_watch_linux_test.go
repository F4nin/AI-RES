//go:build linux && temporal_postgres_probe

package consultationactivity

import (
	"testing"
	"time"

	"golang.org/x/sys/unix"
)

func TestKernelRealtimeTimer(t *testing.T) {
	pending := armRealtimeTimer()
	if pending == nil {
		t.Fatal("could not arm a cancel-on-set realtime timer")
	}
	t.Cleanup(pending.close)
	if !pending.pending() {
		t.Fatal("fresh realtime timer is not pending")
	}

	expired := newRealtimeTimer(time.Now().Add(-time.Second))
	if expired == nil {
		t.Fatal("could not arm an expired realtime timer")
	}
	t.Cleanup(expired.close)
	// Linux delivers expiry through the timer callback. Wait for the
	// kernel notification even when the absolute deadline is in the past.
	fds := []unix.PollFd{{Fd: int32(expired.(realtimeTimer)), Events: unix.POLLIN}}
	if n, err := unix.Poll(fds, 1000); err != nil || n != 1 || fds[0].Revents&unix.POLLIN == 0 {
		t.Fatalf("realtime expiry did not become readable: n=%d events=%d err=%v", n, fds[0].Revents, err)
	}
	if expired.pending() {
		t.Fatal("expired realtime timer established a clock epoch")
	}
}
