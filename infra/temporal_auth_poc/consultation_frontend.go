package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"time"

	"go.temporal.io/api/serviceerror"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/authorization"
	"go.temporal.io/server/service/history/api/consultationactivity"
	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
)

const consultationHeader = "ai-res-consultation"
const consultationDomain = "ai-res-consultation-v1\x00"

var consultationDigest = regexp.MustCompile(`^[0-9a-f]{64}$`)
var consultationWindowID = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`)

type consultationTicket struct {
	Assignment  string `json:"assignmentId"`
	Attempt     int32  `json:"attempt"`
	ExpiresAt   int64  `json:"expiresAtMs"`
	Remaining   int64  `json:"minimumRemainingNanos"`
	Namespace   string `json:"namespace"`
	Operation   string `json:"operationId"`
	Event       int64  `json:"scheduledEventId"`
	Stamp       int32  `json:"stamp"`
	Start       string `json:"startRequestId"`
	Digest      string `json:"tokenSha256"`
	WindowID    string `json:"windowId"`
	WorkerRun   string `json:"workerRunId"`
	WorkflowRun string `json:"workflowRunId"`
}

func consultationHeaderValues(ctx context.Context) []string {
	md, _ := metadata.FromIncomingContext(ctx)
	return md.Get(consultationHeader)
}

func verifyConsultationTicket(values []string, key ed25519.PublicKey, request *workflowservice.DescribeWorkflowExecutionRequest, now time.Time) (consultationTicket, bool) {
	var ticket consultationTicket
	if len(values) != 1 || len(values[0]) > 1024 || len(key) != ed25519.PublicKeySize {
		return ticket, false
	}
	body, signature, separated := strings.Cut(values[0], ".")
	bits, err := base64.RawURLEncoding.Strict().DecodeString(signature)
	if !separated || err != nil || len(bits) != ed25519.SignatureSize ||
		!ed25519.Verify(key, []byte(consultationDomain+body), bits) {
		return ticket, false
	}
	wire, err := base64.RawURLEncoding.Strict().DecodeString(body)
	if err != nil || json.Unmarshal(wire, &ticket) != nil {
		return ticket, false
	}
	canonical, err := json.Marshal(ticket)
	if err != nil || !bytes.Equal(wire, canonical) {
		return ticket, false
	}
	scope, exact := exactReconciliationDescribe(request, namespace)
	if !exact || (reconciliationDescribe{ticket.Operation, ticket.WorkflowRun, ticket.Namespace}) != scope ||
		!uuidForm.MatchString(ticket.Assignment) || !uuidForm.MatchString(ticket.Start) || !uuidForm.MatchString(ticket.WorkerRun) ||
		!consultationDigest.MatchString(ticket.Digest) || !consultationWindowID.MatchString(ticket.WindowID) || ticket.Event <= 0 || ticket.Attempt <= 0 || ticket.Stamp < 0 ||
		ticket.Remaining < 0 || time.Duration(ticket.Remaining) > 5*time.Second ||
		ticket.ExpiresAt <= now.UnixMilli() || ticket.ExpiresAt > now.Add(5*time.Second).UnixMilli() {
		return ticket, false
	}
	return ticket, true
}

func (c *nativeAuthorizationClient) interceptConsultation(ctx context.Context, req any, method *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	values := consultationHeaderValues(ctx)
	if len(values) == 0 {
		return boundRunStatusOnly(ctx, req, method, handler)
	}
	if method.FullMethod != workflowRPC+"DescribeWorkflowExecution" {
		return nil, serviceerror.NewPermissionDenied("consultation observation denied", "")
	}
	claims, _ := ctx.Value(authorization.MappedClaims).(*authorization.Claims)
	request, ok := req.(*workflowservice.DescribeWorkflowExecutionRequest)
	if !ok || claims == nil || claims.Subject != observer || !consultationactivity.HistoryRoutingEnabled() {
		return nil, serviceerror.NewPermissionDenied("consultation observation denied", "")
	}
	ticket, verified := verifyConsultationTicket(values, c.consultationKey, request, time.Now())
	if !verified {
		return nil, serviceerror.NewPermissionDenied("consultation observation denied", "")
	}
	if ticket.Remaining > 0 {
		if err := c.admitConsultationOpening(ctx, ticket); err != nil {
			return nil, err
		}
		if time.Now().UnixMilli() >= ticket.ExpiresAt {
			return nil, consultationactivity.HistoryObservationUnavailable()
		}
	}
	incoming, _ := metadata.FromIncomingContext(ctx)
	incoming.Delete(consultationHeader)
	ctx = metadata.NewIncomingContext(ctx, incoming)
	receipt := sha256.Sum256([]byte(ticket.Assignment + ":" + ticket.Digest))
	ctx = consultationactivity.WithFrontendObservation(ctx, consultationactivity.FrontendObservation{
		WorkerRunID: ticket.WorkerRun, ScheduledEventID: ticket.Event, Number: ticket.Attempt,
		StartRequestID: ticket.Start, Stamp: ticket.Stamp, Remaining: time.Duration(ticket.Remaining),
		Window: consultationactivity.Window{ID: ticket.WindowID, Receipt: hex.EncodeToString(receipt[:])},
	})
	response, err := handler(ctx, req)
	if err != nil || time.Now().UnixMilli() >= ticket.ExpiresAt {
		return nil, consultationactivity.HistoryObservationUnavailable()
	}
	result, ok := response.(*workflowservice.DescribeWorkflowExecutionResponse)
	if !ok || !consultationactivity.IsFrontendDecision(result) {
		return nil, consultationactivity.HistoryObservationUnavailable()
	}
	return result, nil
}

// Use the signed window ID as the one-use auth-control nonce. The Platform
// commits it before authorization can succeed, even across Frontend processes.
// Once committed, the nonce remains spent even if the opening is rejected
// or its response is lost. Only History can confirm the window.
func (c *nativeAuthorizationClient) admitConsultationOpening(ctx context.Context, ticket consultationTicket) error {
	intent := reconciliationDescribe{ticket.Operation, ticket.WorkflowRun, ticket.Namespace}
	response := c.postWithNonce(ctx, "authorize-bound-status", intent, ticket.WindowID)
	if response == nil {
		return consultationactivity.HistoryObservationUnavailable()
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case http.StatusNoContent:
		return nil
	case http.StatusUnauthorized, http.StatusForbidden:
		return serviceerror.NewPermissionDenied("consultation observation denied", "")
	default:
		return consultationactivity.HistoryObservationUnavailable()
	}
}
