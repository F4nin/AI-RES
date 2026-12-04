//go:build temporal_postgres_probe

package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/pborman/uuid"
	commonpb "go.temporal.io/api/common/v1"
	enumspb "go.temporal.io/api/enums/v1"
	"go.temporal.io/api/workflowservice/v1"
	"go.temporal.io/server/api/historyservice/v1"
	shardpb "go.temporal.io/server/api/persistence/v1"
	"go.temporal.io/server/common"
	"go.temporal.io/server/common/activityissuance"
	"go.temporal.io/server/common/auth"
	"go.temporal.io/server/common/config"
	"go.temporal.io/server/common/definition"
	"go.temporal.io/server/common/dynamicconfig"
	"go.temporal.io/server/common/log"
	"go.temporal.io/server/common/membership"
	"go.temporal.io/server/common/membership/static"
	_ "go.temporal.io/server/common/persistence/sql/sqlplugin/postgresql"
	"go.temporal.io/server/common/primitives"
	"go.temporal.io/server/common/serviceerror"
	"go.temporal.io/server/common/tasktoken"
	"go.temporal.io/server/service/history/api/consultationactivity"
	"go.temporal.io/server/temporal"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials"
	"google.golang.org/grpc/status"
)

// This entry point is available only in a test binary and accepts only the disposable fixture profile.
func TestServeNativePostgresProbe(t *testing.T) {
	root := os.Getenv("G02_NATIVE_POSTGRES_FIXTURE_DIR")
	if root == "" {
		t.Skip("started explicitly by the integration fixture")
	}
	candidate := os.Getenv("G02_NATIVE_COMPOSE_CANDIDATE") == "1"
	networked := candidate && os.Getenv("G02_NATIVE_COMPOSE_NETWORK") == "1"
	if candidate {
		deadline := time.Now().Add(90 * time.Second)
		for {
			if _, err := os.Stat(filepath.Join(root, "ready")); err == nil {
				break
			} else if !errors.Is(err, os.ErrNotExist) || time.Now().After(deadline) {
				t.Fatal("the isolated Compose fixture did not supply a configuration")
			}
			time.Sleep(100 * time.Millisecond)
		}
	}
	cfg, err := config.LoadConfig("poc", root, "")
	if err != nil {
		t.Fatal("invalid PostgreSQL probe fixture configuration")
	}
	frontendIP := "127.0.0.1"
	if networked {
		frontendIP = privateFixtureIP(t, "temporal-workflow")
	}
	if err := validateBoundPostgresProbe(cfg, candidate, frontendIP); err != nil {
		t.Fatal(err)
	}
	if networked {
		privateFixtureIP(t, "postgres")
		privateFixtureIP(t, "platform-api")
		hosts := fixtureHosts(cfg)
		options := []temporal.ServerOption{temporal.WithStaticHosts(hosts)}
		if os.Getenv("G02_PROBE_PAGINATE_HISTORY") == "1" {
			options = append(options, temporal.WithDynamicConfigClient(dynamicconfig.StaticClient{
				dynamicconfig.ExposeAuthorizerErrors.Key(): true,
				dynamicconfig.HistoryMaxPageSize.Key():     1,
			}))
		}
		var check func(context.Context, []byte, activityissuance.Start) bool
		handoff := os.Getenv("G02_PROBE_HANDOFF") == "1"
		if handoff || os.Getenv("G02_PROBE_CONSULTATION") == "1" {
			// Only the cancellation scenario drives the History peer and route changes.
			// The terminal-timeout scenario still checks each issued Activity against History.
			testHistoryRouting := handoff && os.Getenv("G03_PROBE_HANDOFF_TIMEOUT") != "1"
			check = historyProbe(t, cfg, root, hosts, testHistoryRouting)
		}
		if err := serveNativeProbeWith(cfg, root, true, "https://platform-api:8443", check, options...); err != nil {
			t.Fatal(err)
		}
		return
	}
	if candidate {
		addresses, err := net.LookupIP("postgres")
		if err != nil || len(addresses) == 0 {
			t.Fatal("could not resolve the isolated PostgreSQL fixture")
		}
		for _, addr := range addresses {
			if !addr.Equal(net.IPv4(127, 0, 0, 1)) {
				t.Fatal("the Compose candidate database must resolve to IPv4 loopback")
			}
		}
	}
	if err := serveNativeProbe(cfg, root, true); err != nil {
		t.Fatal(err)
	}
}

func fixtureHosts(cfg *config.Config) map[primitives.ServiceName]static.Hosts {
	hosts := make(map[primitives.ServiceName]static.Hosts, len(cfg.Services))
	for name, service := range cfg.Services {
		address := net.JoinHostPort(service.RPC.BindOnIP, strconv.Itoa(service.RPC.GRPCPort))
		hosts[primitives.ServiceName(name)] = static.SingleLocalHost(address)
	}
	return hosts
}

const fixturePeerIP = "127.0.0.2"

// TestServeNativeHistoryPeer runs in a separate OS process of the same
// disposable fixture. Only the History listener is started.
func TestServeNativeHistoryPeer(t *testing.T) {
	if os.Getenv("G02_NATIVE_HISTORY_PEER") != "1" {
		t.Skip("started explicitly by the networked HANDOFF fixture")
	}
	root := os.Getenv("G02_NATIVE_POSTGRES_FIXTURE_DIR")
	if root != "/native" || os.Getenv("G02_NATIVE_COMPOSE_CANDIDATE") != "1" ||
		os.Getenv("G02_NATIVE_COMPOSE_NETWORK") != "1" || os.Getenv("G02_PROBE_HANDOFF") != "1" {
		t.Fatal("History peer requires the isolated HANDOFF candidate")
	}
	cfg, err := config.LoadConfig("poc", root, "")
	if err != nil {
		t.Fatal("invalid History peer configuration")
	}
	if err := validateBoundPostgresProbe(cfg, true, privateFixtureIP(t, "temporal-workflow")); err != nil {
		t.Fatal(err)
	}
	privateFixtureIP(t, "postgres")
	history := cfg.Services["history"]
	history.RPC.BindOnIP = fixturePeerIP
	cfg.Services["history"] = history
	server, err := temporal.NewServer(
		temporal.WithConfig(cfg), temporal.ForServices([]string{"history"}),
		temporal.WithStaticHosts(fixtureHosts(cfg)), temporal.WithLogger(log.NewNoopLogger()),
		temporal.WithDynamicConfigClient(dynamicconfig.StaticClient{
			dynamicconfig.AcquireShardInterval.Key(): time.Hour,
		}),
		temporal.InterruptOn(temporal.InterruptCh()),
	)
	if err != nil || server.Start() != nil {
		t.Fatal("could not serve the isolated History peer")
	}
}

// Test the new path only in the isolated native probe, using the existing
// internode certificate and History listener.
func historyProbe(t *testing.T, cfg *config.Config, root string, hosts map[primitives.ServiceName]static.Hosts, handoff bool) func(context.Context, []byte, activityissuance.Start) bool {
	t.Helper()
	internode := cfg.Global.TLS.Internode
	pair, err := tls.LoadX509KeyPair(internode.Server.CertFile, internode.Server.KeyFile)
	if err != nil {
		t.Fatal("could not load fixture internode identity")
	}
	ca, err := os.ReadFile(internode.Client.RootCAFiles[0])
	roots := x509.NewCertPool()
	if err != nil || !roots.AppendCertsFromPEM(ca) {
		t.Fatal("could not load fixture internode CA")
	}
	history := cfg.Services["history"].RPC
	address := net.JoinHostPort(history.BindOnIP, strconv.Itoa(history.GRPCPort))
	tlsConfig := &tls.Config{
		MinVersion: tls.VersionTLS12, RootCAs: roots, ServerName: internode.Client.ServerName,
		Certificates: []tls.Certificate{pair},
	}
	connect := func(target string) historyservice.HistoryServiceClient {
		connection, err := grpc.NewClient(target, grpc.WithTransportCredentials(credentials.NewTLS(tlsConfig)))
		if err != nil {
			t.Fatal("could not initialize fixture History client")
		}
		t.Cleanup(func() { _ = connection.Close() })
		return historyservice.NewHistoryServiceClient(connection)
	}
	client := connect(address)
	if !handoff {
		return func(ctx context.Context, raw []byte, start activityissuance.Start) bool {
			ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
			defer cancel()
			_, ok := checkIssuedConsultationActivity(t, ctx, client, raw, start)
			return ok
		}
	}
	peerAddress := net.JoinHostPort(fixturePeerIP, strconv.Itoa(history.GRPCPort))
	peer := connect(peerAddress)
	startPeer := func() (func(), error) { return startHistoryPeer(t, peer, peerAddress) }
	stopPeer, err := startPeer()
	if err != nil {
		t.Fatal(err)
	}
	var usePeer atomic.Bool
	primaryHost := membership.NewHostInfoFromAddress(address)
	peerHost := membership.NewHostInfoFromAddress(peerAddress)
	historyHosts := hosts[primitives.HistoryService]
	historyHosts.ProbeLookup = func() membership.HostInfo {
		if usePeer.Load() {
			return peerHost
		}
		return primaryHost
	}
	hosts[primitives.HistoryService] = historyHosts
	var verifyGeneration sync.Once
	verifyRoutes := func(attempt consultationactivity.Attempt) {
		// Start only after the SDK has received this exact Activity.
		if err := waitForFixtureSignal(t.Context(), root, "consultation-check-generation"); err != nil {
			t.Errorf("History generation check was not requested: %v", err)
			return
		}
		ctx, cancel := context.WithTimeout(t.Context(), 15*time.Second)
		defer cancel()
		if err := verifyFixtureHistoryGeneration(ctx, client, peer, attempt, cfg.Persistence.NumHistoryShards, address, peerAddress, &usePeer); err != nil {
			t.Errorf("History shard close consultation check failed: %v", err)
			if err := os.WriteFile("/history-control/generation-failed.tmp", []byte(err.Error()), 0o600); err != nil {
				t.Error("could not write failed History generation check")
			} else if err := os.Rename("/history-control/generation-failed.tmp", "/history-control/generation-failed"); err != nil {
				t.Error("could not acknowledge failed History generation check")
			}
			return
		}
		if err := os.WriteFile("/history-control/generation-ready", nil, 0o600); err != nil {
			t.Error("could not acknowledge the History generation check")
			return
		}
		if err := exerciseFrontendHistoryRoute(t.Context(), root, client, peer, attempt,
			common.WorkflowIDToHistoryShard(attempt.Workflow.NamespaceID, attempt.Workflow.WorkflowID, cfg.Persistence.NumHistoryShards),
			&usePeer, stopPeer, startPeer); err != nil && t.Context().Err() == nil {
			t.Errorf("isolated Frontend History routing check failed: %v", err)
		}
	}
	return func(ctx context.Context, raw []byte, start activityissuance.Start) bool {
		ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
		defer cancel()
		attempt, ok := checkIssuedConsultationActivity(t, ctx, client, raw, start)
		if !ok {
			return false
		}
		verifyGeneration.Do(func() {
			// Keep the exact issuance witness above. The separate shard fault
			// probe runs while the fixture can heartbeat the admitted Activity.
			go verifyRoutes(attempt)
		})
		return true
	}
}

func verifyFixtureHistoryGeneration(
	ctx context.Context, primary, peer historyservice.HistoryServiceClient, attempt consultationactivity.Attempt,
	shardCount int32, primaryAddress, peerAddress string, usePeer *atomic.Bool,
) error {
	defer usePeer.Store(false)
	if err := checkConsultationAfterShardClose(ctx, primary, primary, attempt, shardCount, primaryAddress, primaryAddress, nil); err != nil {
		return err
	}
	// Publish the successor before acquiring its range so ordinary Temporal
	// requests cannot independently reacquire the old History route.
	if err := checkConsultationAfterShardClose(ctx, primary, peer, attempt, shardCount, primaryAddress, peerAddress, func() {
		usePeer.Store(true)
	}); err != nil {
		return err
	}
	shardID := common.WorkflowIDToHistoryShard(attempt.Workflow.NamespaceID, attempt.Workflow.WorkflowID, shardCount)
	if _, err := peer.CloseShard(ctx, &historyservice.CloseShardRequest{ShardId: shardID}); err != nil {
		return fixtureHistoryError("unload peer before returning the shard", err)
	}
	usePeer.Store(false)
	if _, err := primary.CloseShard(ctx, &historyservice.CloseShardRequest{ShardId: shardID}); err != nil {
		return fixtureHistoryError("unload stale primary shard after peer check", err)
	}
	if active, err := consultationactivity.ObserveOnHistory(ctx, primary, attempt, 0); err != nil || !active {
		return fixtureHistoryError("primary did not recover the exact attempt", err)
	}
	return nil
}

func checkIssuedConsultationActivity(
	t *testing.T, ctx context.Context, client historyservice.HistoryServiceClient, raw []byte, start activityissuance.Start,
) (consultationactivity.Attempt, bool) {
	t.Helper()
	facts, err := tasktoken.NewSerializer().Deserialize(raw)
	if err != nil {
		t.Error("could not resolve native start identity")
		return consultationactivity.Attempt{}, false
	}
	attempt := consultationactivity.Attempt{
		Workflow:         definition.NewWorkflowKey(facts.GetNamespaceId(), facts.GetWorkflowId(), facts.GetRunId()),
		WorkerRunID:      strings.TrimPrefix(facts.GetActivityId(), workerActivityPrefix),
		ScheduledEventID: facts.GetScheduledEventId(), Number: facts.GetAttempt(), StartRequestID: start.RequestID, Stamp: start.Stamp,
	}
	active, err := consultationactivity.ObserveOnHistory(ctx, client, attempt, 0)
	if err != nil || !active {
		t.Errorf("History did not recognize the exact issued start (active %t, error %v)", active, err)
		return consultationactivity.Attempt{}, false
	}
	other := attempt
	other.StartRequestID = uuid.New()
	active, err = consultationactivity.ObserveOnHistory(ctx, client, other, 0)
	if err != nil || active {
		t.Errorf("History did not reject a different start (active %t, error %v)", active, err)
		return consultationactivity.Attempt{}, false
	}
	active, err = consultationactivity.ObserveOnHistory(ctx, client, attempt, time.Minute)
	if err != nil || active {
		t.Errorf("History did not reject an insufficient timer window (active %t, error %v)", active, err)
		return consultationactivity.Attempt{}, false
	}
	return attempt, true
}

// The Backend fixture signals these operations using fixed files.
func waitForFixtureSignal(ctx context.Context, root, name string) error {
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	ticker := time.NewTicker(10 * time.Millisecond)
	defer ticker.Stop()
	for {
		if _, err := os.Stat(filepath.Join(root, name)); err == nil {
			return nil
		} else if !errors.Is(err, os.ErrNotExist) {
			return err
		}
		select {
		case <-ticker.C:
		case <-ctx.Done():
			return ctx.Err()
		}
	}
}

func exerciseFrontendHistoryRoute(
	ctx context.Context, root string, primary, peer historyservice.HistoryServiceClient,
	attempt consultationactivity.Attempt, shardID int32, usePeer *atomic.Bool,
	stopPeer func(), startPeer func() (func(), error),
) error {
	defer func() { stopPeer() }()
	acquire := func(client historyservice.HistoryServiceClient, routeToPeer bool) error {
		ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
		defer cancel()
		if _, err := client.CloseShard(ctx, &historyservice.CloseShardRequest{ShardId: shardID}); err != nil {
			return err
		}
		// Once the new route is visible, no fixture action can close the
		// target before its persisted range becomes observable.
		usePeer.Store(routeToPeer)
		active, err := consultationactivity.ObserveOnHistory(ctx, client, attempt, 0)
		if err != nil || !active {
			return fmt.Errorf("expected a live attempt after transfer (active %t, error %v)", active, err)
		}
		return nil
	}
	if err := waitForFixtureSignal(ctx, root, "consultation-use-peer"); err != nil {
		return err
	}
	defer usePeer.Store(false)
	if err := acquire(peer, true); err != nil {
		return err
	}
	if err := waitForFixtureSignal(ctx, root, "consultation-stop-peer"); err != nil {
		return err
	}
	stopPeer()
	if err := os.WriteFile("/history-control/peer-stopped", nil, 0o600); err != nil {
		return fmt.Errorf("acknowledge stopped History peer: %w", err)
	}
	// Keep the same address published while its process is gone. The
	// Backend must observe a failed call before the fixture can restart it.
	if err := waitForFixtureSignal(ctx, root, "consultation-start-peer"); err != nil {
		return err
	}
	replacementStop, err := startPeer()
	if err != nil {
		return err
	}
	stopPeer = replacementStop
	if err := waitForFixtureSignal(ctx, root, "consultation-use-primary"); err != nil {
		return err
	}
	return acquire(primary, false)
}

func startHistoryPeer(t *testing.T, peer historyservice.HistoryServiceClient, address string) (func(), error) {
	t.Helper()
	binary, err := os.Executable()
	if err != nil {
		return nil, fmt.Errorf("resolve the isolated History peer binary: %w", err)
	}
	cmd := exec.CommandContext(t.Context(), binary, "-test.run=^TestServeNativeHistoryPeer$")
	cmd.Env = append(os.Environ(), "G02_NATIVE_HISTORY_PEER=1")
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Start(); err != nil {
		return nil, fmt.Errorf("start the isolated History peer: %w", err)
	}
	stop := sync.OnceFunc(func() {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
	})
	t.Cleanup(stop)

	ctx, cancel := context.WithTimeout(t.Context(), 15*time.Second)
	defer cancel()
	for ctx.Err() == nil {
		readCtx, done := context.WithTimeout(ctx, 200*time.Millisecond)
		reply, err := peer.GetShard(readCtx, &historyservice.GetShardRequest{ShardId: 1}, grpc.WaitForReady(true))
		done()
		if err == nil && strings.HasPrefix(reply.GetShardInfo().GetOwner(), address+"-") {
			return stop, nil
		}
		time.Sleep(50 * time.Millisecond)
	}
	stop()
	return nil, errors.New("isolated History peer did not acquire its initial shard")
}

// Exercise the native range check with real PostgreSQL persistence and a
// live source Activity in the disposable HANDOFF probe.
func checkConsultationAfterShardClose(
	ctx context.Context, primary, target historyservice.HistoryServiceClient, attempt consultationactivity.Attempt,
	shardCount int32, primaryAddress, targetAddress string, publishRoute func(),
) error {
	shardID := common.WorkflowIDToHistoryShard(attempt.Workflow.NamespaceID, attempt.Workflow.WorkflowID, shardCount)
	readShard := func(client historyservice.HistoryServiceClient) (*shardpb.ShardInfo, error) {
		reply, err := client.GetShard(ctx, &historyservice.GetShardRequest{ShardId: shardID})
		if err != nil {
			return nil, err
		}
		info := reply.GetShardInfo()
		if info.GetShardId() != shardID || info.GetRangeId() <= 0 {
			return nil, errors.New("History did not return the exact persisted shard range")
		}
		return info, nil
	}
	describe := &workflowservice.DescribeWorkflowExecutionRequest{Execution: &commonpb.WorkflowExecution{
		WorkflowId: attempt.Workflow.WorkflowID, RunId: attempt.Workflow.RunID,
	}}
	observe := func(client historyservice.HistoryServiceClient, windowID string, duration time.Duration, wantActive bool) error {
		call := consultationactivity.WithFrontendObservation(ctx, consultationactivity.FrontendObservation{
			WorkerRunID: attempt.WorkerRunID, ScheduledEventID: attempt.ScheduledEventID,
			Number: attempt.Number, StartRequestID: attempt.StartRequestID, Stamp: attempt.Stamp,
			Remaining: duration, Window: consultationactivity.Window{ID: windowID, Receipt: strings.Repeat("a", 64)},
		})
		response, routed, err := consultationactivity.ForwardFrontendObservation(call, client, attempt.Workflow.NamespaceID, describe)
		if err != nil {
			return err
		}
		if !routed || !consultationactivity.IsFrontendDecision(response) ||
			(response.GetWorkflowExecutionInfo().GetStatus() == enumspb.WORKFLOW_EXECUTION_STATUS_RUNNING) != wantActive {
			return fmt.Errorf("expected active=%t for native consultation observation", wantActive)
		}
		return nil
	}

	before, err := readShard(primary)
	if err != nil || !strings.HasPrefix(before.GetOwner(), primaryAddress+"-") {
		return fixtureHistoryError("primary did not own the original persisted range", err)
	}
	const duration = 5 * time.Second
	windowDeadline := time.Now().Add(duration)
	oldWindow := uuid.New()
	if err := observe(primary, oldWindow, duration, true); err != nil {
		return fixtureHistoryError("open on the original range", err)
	}
	if current, err := readShard(primary); err != nil || current.GetRangeId() != before.GetRangeId() {
		return fixtureHistoryError("range changed during opening", err)
	}
	// The peer booted first and can still cache its old range. Drop that
	// context so its next observation acquires a new persisted range.
	if _, err := target.CloseShard(ctx, &historyservice.CloseShardRequest{ShardId: shardID}); err != nil {
		return fixtureHistoryError("unload the target shard context", err)
	}
	if publishRoute != nil {
		publishRoute()
	}

	// Opening a different window must load the same live Activity on the
	// reacquired shard. An RPC failure or terminal Activity cannot pass.
	freshWindow := uuid.New()
	if err := observe(target, freshWindow, duration, true); err != nil {
		return fixtureHistoryError("open on the reacquired shard", err)
	}
	after, err := readShard(target)
	if err != nil || after.GetRangeId() <= before.GetRangeId() || !strings.HasPrefix(after.GetOwner(), targetAddress+"-") {
		return fixtureHistoryError("target did not acquire a newer persisted shard range", err)
	}
	if primaryAddress != targetAddress {
		// Still able to reach the original process directly with the
		// unexpired window. Ownership loss must be explicit, not a
		// generic transport error or an expired-window rejection.
		err := observe(primary, oldWindow, 0, false)
		var lost *serviceerror.ShardOwnershipLost
		if !errors.As(serviceerror.FromStatus(status.Convert(err)), &lost) {
			return fixtureHistoryError("former owner did not report persisted ownership loss", err)
		}
	}
	if err := observe(target, oldWindow, 0, false); err != nil {
		return fixtureHistoryError("reject the old window", err)
	}
	if err := observe(target, freshWindow, 0, true); err != nil {
		return fixtureHistoryError("confirm the fresh window", err)
	}
	if !time.Now().Before(windowDeadline) {
		return errors.New("test exceeded the original window and did not prove range isolation")
	}
	return nil
}

func fixtureHistoryError(phase string, err error) error {
	if err == nil {
		return errors.New(phase)
	}
	return fmt.Errorf("%s (gRPC status %s)", phase, status.Code(err))
}

func privateFixtureIP(t *testing.T, name string) string {
	t.Helper()
	addresses, err := net.LookupIP(name)
	if err != nil || len(addresses) != 1 || addresses[0].To4() == nil || !addresses[0].IsPrivate() {
		t.Fatalf("the networked candidate requires one private IPv4 address for %s", name)
	}
	return addresses[0].String()
}

func validatePostgresProbe(cfg *config.Config, candidate bool) error {
	return validateBoundPostgresProbe(cfg, candidate, "127.0.0.1")
}

func validateBoundPostgresProbe(cfg *config.Config, candidate bool, frontendIP string) error {
	if err := validateProbeBindings(cfg, frontendIP); err != nil {
		return err
	}
	for _, service := range cfg.Services {
		if service.RPC.GRPCPort < 1 || service.RPC.GRPCPort > 32767 ||
			service.RPC.MembershipPort < 1 || service.RPC.MembershipPort > 32767 {
			return fmt.Errorf("the PostgreSQL probe requires RPC ports within the signed SMALLINT range")
		}
	}
	tls := cfg.Global.TLS.Internode
	if !tls.Server.RequireClientAuth || tls.Server.CertFile == "" || tls.Server.KeyFile == "" || len(tls.Server.ClientCAFiles) != 1 ||
		len(tls.PerHostOverrides) != 0 || tls.Client.DisableHostVerification || tls.Client.ServerName == "" || len(tls.Client.RootCAFiles) != 1 {
		return fmt.Errorf("the PostgreSQL probe requires internode mTLS and hostname verification")
	}
	persistence := cfg.Persistence
	if persistence.DefaultStore != "default" || persistence.VisibilityStore != "visibility" ||
		persistence.SecondaryVisibilityStore != "" || len(persistence.DataStores) != 2 {
		return fmt.Errorf("the PostgreSQL probe requires separate fixture history and visibility stores")
	}
	names := map[string]string{"default": "temporal_probe_history", "visibility": "temporal_probe_visibility"}
	user, expectedHost := "temporal_probe", "127.0.0.1"
	if candidate {
		names = map[string]string{"default": "temporal_db", "visibility": "temporal_visibility_db"}
		user, expectedHost = "temporal", "postgres"
	}
	for key, name := range names {
		store := persistence.DataStores[key]
		sql := store.SQL
		if sql == nil || sql.PluginName != "postgres12" || sql.DatabaseName != name || sql.User != user ||
			len(sql.ConnectAttributes) != 0 || store.Cassandra != nil || store.Elasticsearch != nil || store.CustomDataStoreConfig != nil {
			return fmt.Errorf("the PostgreSQL probe requires its disposable databases and role")
		}
		if candidate {
			if sql.TLS == nil || *sql.TLS != (auth.TLS{
				Enabled: true, EnableHostVerification: true, CaFile: "/run/secrets/postgres_tls_ca_cert", ServerName: "postgres",
			}) {
				return fmt.Errorf("the Compose candidate requires verified PostgreSQL TLS for both databases")
			}
		} else if sql.TLS != nil {
			return fmt.Errorf("the loopback fixture only accepts its declared database transport")
		}
		host, rawPort, splitErr := net.SplitHostPort(sql.ConnectAddr)
		port, portErr := strconv.Atoi(rawPort)
		if splitErr != nil || portErr != nil || port < 1 || port > 65535 || strconv.Itoa(port) != rawPort ||
			host != expectedHost || sql.ConnectProtocol != "tcp" || (candidate && port != 5432) {
			return fmt.Errorf("the PostgreSQL probe requires its declared fixture address")
		}
	}
	return nil
}

func TestPostgresProbeRejectsUnsafeConfiguration(t *testing.T) {
	for _, test := range []struct {
		name           string
		address        string
		attributes     map[string]string
		membershipPort int
	}{
		{name: "host attribute override", address: "127.0.0.1:20000", attributes: map[string]string{"host": "another.test"}},
		{name: "database attribute override", address: "127.0.0.1:20000", attributes: map[string]string{"dbname": "another_db"}},
		{name: "address with query suffix", address: "127.0.0.1:20000?host=another.test"},
		{name: "membership port too large for PostgreSQL", address: "127.0.0.1:20000", membershipPort: 40000},
	} {
		t.Run(test.name, func(t *testing.T) {
			cfg := probeTransportConfig()
			for key, name := range map[string]string{"default": "temporal_probe_history", "visibility": "temporal_probe_visibility"} {
				cfg.Persistence.DataStores[key] = config.DataStore{SQL: &config.SQL{
					PluginName: "postgres12", DatabaseName: name, User: "temporal_probe", ConnectAddr: "127.0.0.1:20000", ConnectProtocol: "tcp",
				}}
			}
			if err := validatePostgresProbe(&cfg, false); err != nil {
				t.Fatal(err)
			}
			cfg.Persistence.DataStores["default"].SQL.ConnectAddr = test.address
			cfg.Persistence.DataStores["default"].SQL.ConnectAttributes = test.attributes
			if test.membershipPort != 0 {
				frontend := cfg.Services["frontend"]
				frontend.RPC.MembershipPort = test.membershipPort
				cfg.Services["frontend"] = frontend
			}
			if err := validatePostgresProbe(&cfg, false); err == nil {
				t.Fatal("unsafe fixture configuration was accepted")
			}
		})
	}
}

func TestComposeProbeRejectsUnverifiedDatastores(t *testing.T) {
	for _, test := range []struct {
		name   string
		modify func(*config.SQL)
	}{
		{"missing TLS", func(store *config.SQL) { store.TLS = nil }},
		{"TLS disabled", func(store *config.SQL) { store.TLS.Enabled = false }},
		{"hostname verification disabled", func(store *config.SQL) { store.TLS.EnableHostVerification = false }},
		{"unapproved CA", func(store *config.SQL) { store.TLS.CaFile = "other.pem" }},
		{"unexpected destination", func(store *config.SQL) { store.ConnectAddr = "127.0.0.1:5432" }},
		{"privileged database role", func(store *config.SQL) { store.User = "postgres" }},
	} {
		t.Run(test.name, func(t *testing.T) {
			cfg := probeTransportConfig()
			for key, name := range map[string]string{"default": "temporal_db", "visibility": "temporal_visibility_db"} {
				cfg.Persistence.DataStores[key] = config.DataStore{SQL: &config.SQL{
					PluginName: "postgres12", DatabaseName: name, User: "temporal", ConnectAddr: "postgres:5432", ConnectProtocol: "tcp",
					TLS: &auth.TLS{Enabled: true, EnableHostVerification: true, CaFile: "/run/secrets/postgres_tls_ca_cert", ServerName: "postgres"},
				}}
			}
			if err := validatePostgresProbe(&cfg, true); err != nil {
				t.Fatal(err)
			}
			test.modify(cfg.Persistence.DataStores["visibility"].SQL)
			if err := validatePostgresProbe(&cfg, true); err == nil {
				t.Fatal("unsafe Compose datastore was accepted")
			}
		})
	}
}

func probeTransportConfig() config.Config {
	var cfg config.Config
	configureTestLocalCluster(&cfg)
	cfg.Global.Membership.BroadcastAddress = "127.0.0.1"
	cfg.Global.TLS.Frontend.Server = config.ServerTLS{RequireClientAuth: true, CertFile: "fixture.pem",
		KeyFile: "fixture.key", ClientCAFiles: []string{"fixture-ca.pem"}}
	cfg.Global.TLS.Internode.Server = cfg.Global.TLS.Frontend.Server
	cfg.Global.TLS.Internode.Client = config.ClientTLS{ServerName: "internode.test", RootCAFiles: []string{"fixture-ca.pem"}}
	cfg.Services = map[string]config.Service{"frontend": {
		RPC: config.RPC{BindOnIP: "127.0.0.1", GRPCPort: 20001, MembershipPort: 20002},
	}}
	cfg.Persistence.DefaultStore, cfg.Persistence.VisibilityStore = "default", "visibility"
	cfg.Persistence.DataStores = map[string]config.DataStore{}
	return cfg
}
