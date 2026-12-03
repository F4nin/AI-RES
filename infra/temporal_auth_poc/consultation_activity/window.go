package consultationactivity

import (
	"sync"
	"time"
)

const maxWindowDuration = 5 * time.Second

// Bound memory in the isolated native candidate. At capacity, new windows fail closed.
const maxWindowEntries = 1024

type Window struct {
	ID      string
	Receipt string
}

type windowEntry struct {
	attempt     Attempt
	window      Window
	rangeID     int64
	clock       *clockEpoch
	firstWall   time.Time
	firstMono   time.Time
	expiresWall time.Time
	expiresMono time.Time
	retainUntil time.Time
	consumed    bool
}

type windowTable struct {
	mu      sync.Mutex
	entries map[string]windowEntry
}

var nativeWindows = windowTable{entries: make(map[string]windowEntry)}

func (table *windowTable) begin(window Window, attempt Attempt, rangeID int64, epoch *clockEpoch, wall, mono time.Time, duration time.Duration) bool {
	table.mu.Lock()
	defer table.mu.Unlock()
	for id, entry := range table.entries {
		if !mono.Before(entry.retainUntil) {
			delete(table.entries, id)
		}
	}
	if _, exists := table.entries[window.ID]; epoch == nil || exists || len(table.entries) >= maxWindowEntries {
		return false
	}
	table.entries[window.ID] = windowEntry{
		attempt: attempt, window: window, rangeID: rangeID, clock: epoch, firstWall: wall, firstMono: mono,
		expiresWall: wall.Add(duration), expiresMono: mono.Add(duration),
		// Retain the ID for the entire maximum Backend bracket, including
		// after consumption. Replaying a begin cannot extend a pending read.
		retainUntil: mono.Add(maxWindowDuration),
	}
	return true
}

func (table *windowTable) finish(window Window, attempt Attempt, rangeID int64, epoch *clockEpoch, wall, mono time.Time) bool {
	table.mu.Lock()
	defer table.mu.Unlock()
	entry, exists := table.entries[window.ID]
	if !exists || entry.consumed || entry.attempt != attempt || entry.window != window || entry.rangeID != rangeID {
		return false
	}
	entry.consumed = true
	table.entries[window.ID] = entry
	return epoch != nil && epoch == entry.clock && !wall.Before(entry.firstWall) && wall.Before(entry.expiresWall) && !mono.Before(entry.firstMono) && mono.Before(entry.expiresMono)
}
