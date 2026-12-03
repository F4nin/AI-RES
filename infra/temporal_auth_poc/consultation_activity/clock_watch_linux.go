//go:build linux && temporal_postgres_probe

package consultationactivity

import (
	"time"

	"golang.org/x/sys/unix"
)

type realtimeTimer int

func armRealtimeTimer() clockTimer {
	// This is the sentinel's lifetime. Each authorization window retains
	// its own shorter wall and monotonic deadline.
	return newRealtimeTimer(time.Now().Add(24 * time.Hour))
}

func newRealtimeTimer(deadline time.Time) clockTimer {
	fd, err := unix.TimerfdCreate(unix.CLOCK_REALTIME, unix.TFD_NONBLOCK|unix.TFD_CLOEXEC)
	if err != nil {
		return nil
	}
	spec := unix.ItimerSpec{Value: unix.NsecToTimespec(deadline.UnixNano())}
	err = unix.TimerfdSettime(fd, unix.TFD_TIMER_ABSTIME|unix.TFD_TIMER_CANCEL_ON_SET, &spec, nil)
	if err != nil {
		_ = unix.Close(fd)
		return nil
	}
	return realtimeTimer(fd)
}

func (timer realtimeTimer) pending() bool {
	var ticks [8]byte
	_, err := unix.Read(int(timer), ticks[:])
	// ECANCELED is sticky until read. Treat every observable event and
	// unexpected error as discontinuity, including sentinel expiry.
	return err == unix.EAGAIN
}

func (timer realtimeTimer) close() {
	_ = unix.Close(int(timer))
}
