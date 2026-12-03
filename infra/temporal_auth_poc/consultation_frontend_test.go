package main

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"strings"
	"testing"
	"time"

	commonpb "go.temporal.io/api/common/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/common/authorization"
	"google.golang.org/grpc/metadata"
)

func TestConsultationTicketBindsExactOperationAndExpiry(t *testing.T) {
	public, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Now()
	ticket := consultationTicket{
		Assignment: sampleID, Attempt: 1, ExpiresAt: now.Add(time.Second).UnixMilli(), Namespace: namespace,
		Operation: sampleID, Event: 25, Start: sampleID, Digest: strings.Repeat("a", 64),
		WindowID: sampleID, WorkerRun: sampleID, WorkflowRun: sampleID, Remaining: 1,
	}
	wire, err := json.Marshal(ticket)
	if err != nil {
		t.Fatal(err)
	}
	header := base64.RawURLEncoding.EncodeToString(wire)
	header += "." + base64.RawURLEncoding.EncodeToString(ed25519.Sign(private, []byte(consultationDomain+header)))
	req := &workflowservice.DescribeWorkflowExecutionRequest{
		Namespace: namespace, Execution: &commonpb.WorkflowExecution{WorkflowId: "operation-" + sampleID, RunId: sampleID},
	}
	if got, valid := verifyConsultationTicket([]string{header}, public, req, now); !valid || got != ticket {
		t.Fatal("signed exact consultation ticket did not verify")
	}
	if _, valid := verifyConsultationTicket([]string{header}, public, req, now.Add(time.Second)); valid {
		t.Fatal("expired consultation ticket verified")
	}
	if _, valid := verifyConsultationTicket([]string{header, header}, public, req, now); valid {
		t.Fatal("duplicate consultation metadata verified")
	}
	req.Execution.RunId = "94c7ad5b-1eae-4a56-8c8e-7ea5c106ca67"
	if _, valid := verifyConsultationTicket([]string{header}, public, req, now); valid {
		t.Fatal("consultation ticket used for a different Workflow Run")
	}
	ctx := metadata.NewIncomingContext(t.Context(), metadata.Pairs(consultationHeader, header))
	auth := exactRPC{native: &nativeAuthorizationClient{consultationKey: public}}
	result, err := auth.Authorize(ctx, &authorization.Claims{Subject: worker}, &authorization.CallTarget{
		APIName: workflowRPC + "GetSystemInfo",
	})
	if err != nil || result.Decision != authorization.DecisionDeny {
		t.Fatal("consultation metadata was accepted on a different RPC")
	}
}
