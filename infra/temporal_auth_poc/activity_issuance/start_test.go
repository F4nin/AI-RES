package activityissuance

import (
	"testing"

	"google.golang.org/protobuf/encoding/protowire"
)

func TestCaptureRequiresMatchingToken(t *testing.T) {
	start := Start{RequestID: "12345678-1234-4234-8234-123456789abc", Stamp: 0}
	token := []byte("first-token")
	ctx := WithCapture(t.Context())
	if _, ok := Captured(ctx, token); ok {
		t.Fatal("uncaptured proof accepted")
	}
	other := protowire.AppendVarint(protowire.AppendTag(nil, 45, protowire.VarintType), 1)
	fields := Encode(other, start)
	Record(ctx, token, fields)
	if got, ok := Captured(ctx, token); !ok || got != start {
		t.Fatal("valid start was not bound to the exact token")
	}
	if _, ok := Captured(ctx, []byte("replacement-token")); ok {
		t.Fatal("a sibling token used the captured start")
	}
	if _, ok := Captured(WithCapture(t.Context()), token); ok {
		t.Fatal("proof escaped the poll context")
	}
	Record(ctx, token, fields)
	if _, ok := Captured(ctx, token); ok {
		t.Fatal("a second observation left an ambiguous proof usable")
	}
}

func TestRejectMalformedStart(t *testing.T) {
	good := Start{RequestID: "12345678-1234-4234-8234-123456789abc", Stamp: 2}
	field := Encode(nil, good)
	malformed := map[string][]byte{
		"missing":         nil,
		"truncated":       field[:len(field)-1],
		"duplicate":       Encode(field, good),
		"negative stamp":  Encode(nil, Start{RequestID: good.RequestID, Stamp: -1}),
		"invalid ID":      Encode(nil, Start{RequestID: "unscoped", Stamp: 1}),
		"wrong wire type": protowire.AppendVarint(protowire.AppendTag(nil, startField, protowire.VarintType), 1),
	}
	for name, fields := range malformed {
		t.Run(name, func(t *testing.T) {
			ctx := WithCapture(t.Context())
			Record(ctx, []byte("issued-token"), fields)
			if _, ok := Captured(ctx, []byte("issued-token")); ok {
				t.Fatal("malformed start was accepted")
			}
		})
	}
}
