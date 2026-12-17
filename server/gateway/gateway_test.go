package gateway

import (
	"bufio"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const testToken = "0123456789abcdef0123456789abcdef"
const testBackendToken = "abcdef0123456789abcdef0123456789"

func newUnixBackend(t *testing.T, handler http.Handler) string {
	t.Helper()
	socket := filepath.Join(t.TempDir(), "backend.sock")
	listener, err := net.Listen("unix", socket)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(socket, 0o770); err != nil {
		t.Fatal(err)
	}
	server := &http.Server{Handler: handler}
	go func() { _ = server.Serve(listener) }()
	t.Cleanup(func() { _ = server.Close() })
	return socket
}

func newTestGateway(t *testing.T, backendSocket string, mutate func(*Config)) *Gateway {
	t.Helper()
	dir := t.TempDir()
	tokenPath := filepath.Join(dir, "client-token")
	backendTokenPath := filepath.Join(dir, "engine-token")
	if err := os.WriteFile(tokenPath, []byte(testToken+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(backendTokenPath, []byte(testBackendToken+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	cfg := Config{
		ListenAddr: "127.0.0.1:7869", BackendSocket: backendSocket,
		BackendTokenFile: backendTokenPath, TokenFile: tokenPath,
		MaxBodyBytes: 1024, MaxInFlight: 2,
	}
	if mutate != nil {
		mutate(&cfg)
	}
	g, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	return g
}

func call(g http.Handler, method, path, body, auth string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	req.RemoteAddr = "127.0.0.1:12345"
	if auth != "" {
		req.Header.Set("Authorization", auth)
	}
	if body != "" {
		req.Header.Set("Content-Type", "application/json")
	}
	rr := httptest.NewRecorder()
	g.ServeHTTP(rr, req)
	return rr
}

func TestSafeDefaultsAndConfigurationGuards(t *testing.T) {
	cfg := Defaults()
	if cfg.ListenAddr != "127.0.0.1:7869" || cfg.MaxInFlight < 1 || cfg.MaxBodyBytes <= 0 {
		t.Fatalf("unsafe defaults: %+v", cfg)
	}
	dir := t.TempDir()
	clientToken := filepath.Join(dir, "client-token")
	engineToken := filepath.Join(dir, "engine-token")
	if err := os.WriteFile(clientToken, []byte(testToken), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(engineToken, []byte(testBackendToken), 0600); err != nil {
		t.Fatal(err)
	}
	cfg.TokenFile, cfg.BackendTokenFile = clientToken, engineToken
	cfg.BackendSocket = newUnixBackend(t, http.HandlerFunc(func(http.ResponseWriter, *http.Request) {}))
	cfg.ListenAddr = "0.0.0.0:7869"
	if _, err := New(cfg); err == nil || !strings.Contains(err.Error(), "require TLS") {
		t.Fatalf("remote bind accepted without TLS: %v", err)
	}
	cfg.ListenAddr, cfg.BackendSocket = "127.0.0.1:7869", "relative.sock"
	if _, err := New(cfg); err == nil {
		t.Fatal("relative backend socket path accepted")
	}
	cfg.BackendSocket = filepath.Join(dir, "missing.sock")
	if _, err := New(cfg); err != nil {
		t.Fatalf("gateway rejected a secure socket path while the engine is still starting: %v", err)
	}
	badDir := filepath.Join(dir, "world-writable")
	if err := os.Mkdir(badDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(badDir, 0777); err != nil {
		t.Fatal(err)
	}
	cfg.BackendSocket = filepath.Join(badDir, "engine.sock")
	if _, err := New(cfg); err == nil {
		t.Fatal("world-writable backend socket directory accepted")
	}
	wrongType := filepath.Join(dir, "not-a-socket")
	if err := os.WriteFile(wrongType, []byte("file"), 0600); err != nil {
		t.Fatal(err)
	}
	cfg.BackendSocket = wrongType
	if _, err := New(cfg); err == nil {
		t.Fatal("regular file accepted as backend socket")
	}
	worldSocket := newUnixBackend(t, http.HandlerFunc(func(http.ResponseWriter, *http.Request) {}))
	if err := os.Chmod(worldSocket, 0o777); err != nil {
		t.Fatal(err)
	}
	cfg.BackendSocket = worldSocket
	if _, err := New(cfg); err == nil {
		t.Fatal("world-accessible backend socket accepted")
	}
}

func TestTokenMustBeStrongPrivateRegularFile(t *testing.T) {
	backend := newUnixBackend(t, http.HandlerFunc(func(http.ResponseWriter, *http.Request) {}))
	dir := t.TempDir()
	weak := filepath.Join(dir, "weak")
	if err := os.WriteFile(weak, []byte("short"), 0600); err != nil {
		t.Fatal(err)
	}
	backendToken := filepath.Join(dir, "backend-token")
	if err := os.WriteFile(backendToken, []byte(testBackendToken), 0600); err != nil {
		t.Fatal(err)
	}
	cfg := Config{ListenAddr: "127.0.0.1:7869", BackendSocket: backend, BackendTokenFile: backendToken, TokenFile: weak, MaxInFlight: 1}
	if _, err := New(cfg); err == nil {
		t.Fatal("weak token accepted")
	}
	permissive := filepath.Join(dir, "permissive")
	if err := os.WriteFile(permissive, []byte(testToken), 0644); err != nil {
		t.Fatal(err)
	}
	cfg.TokenFile = permissive
	if _, err := New(cfg); err == nil {
		t.Fatal("group/world readable token accepted")
	}
	link := filepath.Join(dir, "link")
	if err := os.Symlink(permissive, link); err != nil {
		t.Fatal(err)
	}
	cfg.TokenFile = link
	if _, err := New(cfg); err == nil {
		t.Fatal("symlink token accepted")
	}
}

func TestAuthenticatedRouteAllowlistAndHeaderIsolation(t *testing.T) {
	backend := newUnixBackend(t, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+testBackendToken {
			t.Errorf("backend authentication token missing or incorrect")
		}
		for _, h := range []string{"Proxy-Authorization", "Cookie", "X-Api-Key", "X-Forwarded-For", "Forwarded"} {
			if r.Header.Get(h) != "" {
				t.Errorf("forwarded sensitive header %s", h)
			}
		}
		if r.URL.Path != "/v1/models" {
			t.Errorf("upstream path=%s", r.URL.Path)
		}
		w.Header().Set("Set-Cookie", "backend=secret")
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		w.Header().Set("Access-Control-Expose-Headers", "X-Private")
		w.WriteHeader(http.StatusOK)
	}))
	g := newTestGateway(t, backend, nil)
	unauth := call(g, http.MethodGet, "/v1/models", "", "Bearer wrong-token-value-xxxxxxxx")
	if unauth.Code != http.StatusUnauthorized {
		t.Fatalf("unauthorized status=%d", unauth.Code)
	}
	unknown := call(g, http.MethodGet, "/admin", "", "Bearer "+testToken)
	if unknown.Code != http.StatusNotFound {
		t.Fatalf("unknown route status=%d", unknown.Code)
	}
	query := call(g, http.MethodGet, "/v1/models?format=full", "", "Bearer "+testToken)
	if query.Code != http.StatusBadRequest {
		t.Fatalf("query parameter status=%d", query.Code)
	}
	wrong := call(g, http.MethodPost, "/v1/models", "{}", "Bearer "+testToken)
	if wrong.Code != http.StatusMethodNotAllowed || wrong.Header().Get("Allow") != http.MethodGet {
		t.Fatalf("wrong method: %d %q", wrong.Code, wrong.Header().Get("Allow"))
	}
	req := httptest.NewRequest(http.MethodGet, "/v1/models", nil)
	req.RemoteAddr = "127.0.0.1:2222"
	req.Header.Set("Authorization", "Bearer "+testToken)
	req.Header.Set("Cookie", "session=secret")
	req.Header.Set("X-Forwarded-For", "203.0.113.8")
	req.Header.Set("X-Real-IP", "203.0.113.8")
	req.Header.Set("X-Original-URL", "/admin")
	rr := httptest.NewRecorder()
	g.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || rr.Header().Get("Set-Cookie") != "" {
		t.Fatalf("proxy response=%d cookie=%q", rr.Code, rr.Header().Get("Set-Cookie"))
	}
	for key := range rr.Header() {
		if strings.HasPrefix(strings.ToLower(key), "access-control-") {
			t.Fatalf("backend CORS header was forwarded: %s", key)
		}
	}
	if rr.Header().Get("Cache-Control") != "no-store" || rr.Header().Get("X-Content-Type-Options") != "nosniff" {
		t.Fatal("missing response security headers")
	}
}

func TestJSONBodyIsBoundedAndValidated(t *testing.T) {
	backend := newUnixBackend(t, http.HandlerFunc(func(http.ResponseWriter, *http.Request) { t.Error("rejected body reached backend") }))
	g := newTestGateway(t, backend, func(c *Config) { c.MaxBodyBytes = 8 })
	large := call(g, http.MethodPost, "/v1/chat/completions", "{\"prompt\":\"too long\"}", "Bearer "+testToken)
	if large.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("large body status=%d", large.Code)
	}
	invalid := call(g, http.MethodPost, "/v1/chat/completions", "{\"a\":", "Bearer "+testToken)
	if invalid.Code != http.StatusBadRequest {
		t.Fatalf("invalid JSON status=%d", invalid.Code)
	}
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader("{}"))
	req.RemoteAddr = "127.0.0.1:1234"
	req.Header.Set("Authorization", "Bearer "+testToken)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Content-Encoding", "gzip")
	rr := httptest.NewRecorder()
	g.ServeHTTP(rr, req)
	if rr.Code != http.StatusUnsupportedMediaType {
		t.Fatalf("compressed body status=%d", rr.Code)
	}
}

func TestInflightLimitRejectsExcessRequests(t *testing.T) {
	started, release := make(chan struct{}, 1), make(chan struct{})
	backend := newUnixBackend(t, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		started <- struct{}{}
		<-release
		w.WriteHeader(http.StatusOK)
	}))
	g := newTestGateway(t, backend, func(c *Config) { c.MaxInFlight = 1 })
	done := make(chan struct{})
	go func() { defer close(done); _ = call(g, http.MethodGet, "/v1/models", "", "Bearer "+testToken) }()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		close(release)
		t.Fatal("first request never reached backend")
	}
	second := call(g, http.MethodGet, "/v1/models", "", "Bearer "+testToken)
	if second.Code != http.StatusServiceUnavailable {
		close(release)
		t.Fatalf("second status=%d", second.Code)
	}
	close(release)
	select {
	case <-done:
	case <-time.After(2 * time.Second):
		t.Fatal("first request did not finish")
	}
}

func TestHealthIsUnauthenticatedButLoopbackOnly(t *testing.T) {
	backend := newUnixBackend(t, http.HandlerFunc(func(http.ResponseWriter, *http.Request) { t.Error("health should not proxy") }))
	g := newTestGateway(t, backend, nil)
	local := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	local.RemoteAddr = "127.0.0.1:1234"
	rr := httptest.NewRecorder()
	g.ServeHTTP(rr, local)
	if rr.Code != http.StatusNoContent {
		t.Fatalf("local health status=%d", rr.Code)
	}
	remote := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	remote.RemoteAddr = "203.0.113.1:1234"
	rr = httptest.NewRecorder()
	g.ServeHTTP(rr, remote)
	if rr.Code != http.StatusUnauthorized {
		t.Fatalf("remote health status=%d", rr.Code)
	}
}

func TestStreamingResponseFlushesFirstEvent(t *testing.T) {
	firstSent, release := make(chan struct{}), make(chan struct{})
	backend := newUnixBackend(t, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		f := w.(http.Flusher)
		_, _ = io.WriteString(w, "data: first\n\n")
		f.Flush()
		close(firstSent)
		<-release
		_, _ = io.WriteString(w, "data: second\n\n")
		f.Flush()
	}))
	g := newTestGateway(t, backend, nil)
	server := httptest.NewServer(g)
	defer server.Close()
	req, _ := http.NewRequest(http.MethodPost, server.URL+"/v1/chat/completions", strings.NewReader("{\"stream\":true}"))
	req.Header.Set("Authorization", "Bearer "+testToken)
	req.Header.Set("Content-Type", "application/json")
	respCh, errCh := make(chan *http.Response, 1), make(chan error, 1)
	go func() {
		resp, err := server.Client().Do(req)
		if err != nil {
			errCh <- err
		} else {
			respCh <- resp
		}
	}()
	select {
	case <-firstSent:
	case <-time.After(2 * time.Second):
		close(release)
		t.Fatal("backend stream did not start")
	}
	var resp *http.Response
	select {
	case resp = <-respCh:
	case err := <-errCh:
		close(release)
		t.Fatal(err)
	case <-time.After(2 * time.Second):
		close(release)
		t.Fatal("no streaming response headers")
	}
	lineCh := make(chan string, 1)
	go func() { line, _ := bufio.NewReader(resp.Body).ReadString('\n'); lineCh <- line }()
	select {
	case line := <-lineCh:
		if line != "data: first\n" {
			close(release)
			t.Fatalf("first event line=%q", line)
		}
	case <-time.After(2 * time.Second):
		close(release)
		t.Fatal("first SSE event was not flushed")
	}
	close(release)
	_, _ = io.ReadAll(resp.Body)
	_ = resp.Body.Close()
}
