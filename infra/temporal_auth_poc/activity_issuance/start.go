// Package activityissuance carries an accepted History start from Matching to
// the private frontend interceptor. It does not change the SDK poll response.
package activityissuance

import (
	"context"
	"crypto/sha256"

	"github.com/pborman/uuid"
	"google.golang.org/protobuf/encoding/protowire"
)

// Matching-only extension for the pinned upstream PollActivityTaskQueueResponse.
const startField protowire.Number = 50000

type Start struct {
	RequestID string `json:"requestId"`
	Stamp     int32  `json:"stamp"`
}

func (start Start) valid() bool {
	id := uuid.Parse(start.RequestID)
	return id != nil && id.String() == start.RequestID && start.Stamp >= 0
}

// Encode appends the proof to an internal Matching response. Call only after
// History accepted the exact RecordActivityTaskStarted request.
func Encode(existing []byte, start Start) []byte {
	if !start.valid() {
		return existing
	}
	payload := protowire.AppendString(nil, start.RequestID)
	payload = protowire.AppendVarint(payload, uint64(start.Stamp))
	return protowire.AppendBytes(protowire.AppendTag(existing, startField, protowire.BytesType), payload)
}

func decode(fields []byte) (Start, bool) {
	var start Start
	seen := false
	for len(fields) != 0 {
		number, kind, n := protowire.ConsumeTag(fields)
		if n < 0 {
			return Start{}, false
		}
		fields = fields[n:]
		if number != startField {
			n = protowire.ConsumeFieldValue(number, kind, fields)
			if n < 0 {
				return Start{}, false
			}
			fields = fields[n:]
			continue
		}
		if seen || kind != protowire.BytesType {
			return Start{}, false
		}
		value, size := protowire.ConsumeBytes(fields)
		if size < 0 {
			return Start{}, false
		}
		requestID, idSize := protowire.ConsumeString(value)
		if idSize < 0 {
			return Start{}, false
		}
		stamp, stampSize := protowire.ConsumeVarint(value[idSize:])
		if stampSize < 0 || stampSize != len(value)-idSize || stamp > 1<<31-1 {
			return Start{}, false
		}
		start = Start{requestID, int32(stamp)}
		seen = true
		fields = fields[size:]
	}
	return start, seen && start.valid()
}

type captureKey struct{}

type capture struct {
	digest   [sha256.Size]byte
	start    Start
	recorded bool
	valid    bool
}

// WithCapture scopes proof collection to a single authenticated Worker poll.
func WithCapture(ctx context.Context) context.Context {
	return context.WithValue(ctx, captureKey{}, &capture{})
}

// Record is called by the upstream frontend on the internal Matching response,
// before it constructs the public response. It never keeps the token.
func Record(ctx context.Context, token, matchingFields []byte) {
	sink, _ := ctx.Value(captureKey{}).(*capture)
	if sink == nil {
		return
	}
	if sink.recorded {
		sink.valid = false
		return
	}
	sink.recorded = true
	if len(token) == 0 || len(token) > 8192 {
		return
	}
	sink.start, sink.valid = decode(matchingFields)
	if sink.valid {
		sink.digest = sha256.Sum256(token)
	}
}

// Captured verifies that the accepted start belongs to the token being issued.
func Captured(ctx context.Context, token []byte) (Start, bool) {
	sink, _ := ctx.Value(captureKey{}).(*capture)
	if sink == nil || !sink.valid || len(token) == 0 || len(token) > 8192 || sink.digest != sha256.Sum256(token) {
		return Start{}, false
	}
	return sink.start, true
}
