//go:build !linux || !temporal_postgres_probe

package consultationactivity

func armRealtimeTimer() clockTimer { return nil }
