// Package gateway implements Carbide's narrow, authenticated OpenAI API front door.
// The inference engine remains a separate loopback-only process.
package gateway

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"crypto/tls"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"mime"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const (
	defaultMaxBodyBytes = int64(16 << 20)
	maxAllowedBodyBytes = int64(256 << 20)
	maxAllowedInflight  = 128
)

type Config struct {
	ListenAddr       string
	BackendSocket    string
	BackendTokenFile string
	TokenFile        string
	TLSCertFile      string
	TLSKeyFile       string
	MaxBodyBytes     int64
	MaxInFlight      int
}

type Gateway struct {
	proxy     *httputil.ReverseProxy
	tokenHash [32]byte
	maxBody   int64
	inflight  chan struct{}
}

func Defaults() Config {
	return Config{
		ListenAddr:       "127.0.0.1:7869",
		BackendSocket:    "/run/carbide/engine.sock",
		BackendTokenFile: "/etc/carbide/engine-api-token",
		TokenFile:        "/etc/carbide/api-token",
		MaxBodyBytes:     defaultMaxBodyBytes,
		MaxInFlight:      8,
	}
}

func regularFile(path string) (os.FileInfo, error) {
	if strings.TrimSpace(path) == "" {
		return nil, fmt.Errorf("file path is required")
	}
	info, err := os.Lstat(path)
	if err != nil {
		return nil, fmt.Errorf("inspect protected file: %w", err)
	}
	if !info.Mode().IsRegular() {
		return nil, fmt.Errorf("protected path must be a regular file and not a symlink")
	}
	return info, nil
}

func readToken(path string) ([]byte, error) {
	info, err := regularFile(path)
	if err != nil {
		return nil, fmt.Errorf("token file: %w", err)
	}
	if info.Size() < 32 || info.Size() > 4096 {
		return nil, fmt.Errorf("token file must contain between 32 and 4096 bytes")
	}
	if info.Mode().Perm()&0o077 != 0 {
		return nil, fmt.Errorf("token file must not be group- or world-accessible")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("open token file: %w", err)
	}
	defer f.Close()
	openedInfo, err := f.Stat()
	if err != nil || !os.SameFile(info, openedInfo) {
		return nil, fmt.Errorf("token file changed while it was opened")
	}
	data, err := io.ReadAll(io.LimitReader(f, 4097))
	if err != nil {
		return nil, fmt.Errorf("read token file: %w", err)
	}
	if len(data) > 4096 {
		return nil, fmt.Errorf("token file exceeds 4096 bytes")
	}
	token := strings.TrimSuffix(string(data), "\n")
	token = strings.TrimSuffix(token, "\r")
	if len(token) < 32 || len(token) > 256 {
		return nil, fmt.Errorf("bearer token must contain 32 to 256 printable ASCII bytes")
	}
	for i := 0; i < len(token); i++ {
		if token[i] < 0x21 || token[i] > 0x7e {
			return nil, fmt.Errorf("bearer token must contain printable non-space ASCII only")
		}
	}
	return []byte(token), nil
}

func parseListenIP(addr string) (net.IP, error) {
	host, port, err := net.SplitHostPort(addr)
	if err != nil {
		return nil, fmt.Errorf("listen address must be an IP:port pair: %w", err)
	}
	if net.ParseIP(host) == nil {
		return nil, fmt.Errorf("listen host must be an IP literal; DNS names are not accepted")
	}
	p, err := strconv.Atoi(port)
	if err != nil || p < 1 || p > 65535 {
		return nil, fmt.Errorf("listen port must be between 1 and 65535")
	}
	return net.ParseIP(host), nil
}

func validateBackendSocket(path string) error {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path || path == "/" {
		return fmt.Errorf("backend socket must be an absolute, clean filesystem path")
	}
	parent := filepath.Dir(path)
	parentInfo, err := os.Lstat(parent)
	if err != nil {
		return fmt.Errorf("inspect backend socket directory: %w", err)
	}
	if !parentInfo.IsDir() || parentInfo.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("backend socket parent must be a real directory")
	}
	if parentInfo.Mode().Perm()&0o022 != 0 {
		return fmt.Errorf("backend socket directory must not be group- or world-writable")
	}
	resolvedParent, err := filepath.EvalSymlinks(parent)
	if err != nil || filepath.Clean(resolvedParent) != parent {
		return fmt.Errorf("backend socket directory must not traverse symlinks")
	}
	// The engine may still be loading its model when systemd starts the
	// gateway. A missing socket is therefore a readiness condition, not a
	// configuration error; transport failures return 502 until it appears.
	info, err := os.Lstat(path)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return fmt.Errorf("inspect backend socket: %w", err)
	}
	if info.Mode()&os.ModeSocket == 0 {
		return fmt.Errorf("backend path is not a Unix-domain socket (symlinks are rejected)")
	}
	if info.Mode().Perm()&0o007 != 0 {
		return fmt.Errorf("backend socket must not be accessible by other users")
	}
	if info.Mode().Perm()&0o060 != 0o060 {
		return fmt.Errorf("backend socket must grant read/write access to its service group")
	}
	return nil
}

func validateTLS(certFile, keyFile string, remote bool) error {
	if (certFile == "") != (keyFile == "") {
		return fmt.Errorf("TLS certificate and key must be configured together")
	}
	if remote && certFile == "" {
		return fmt.Errorf("non-loopback listeners require TLS certificate and key")
	}
	if certFile == "" {
		return nil
	}
	if _, err := regularFile(certFile); err != nil {
		return fmt.Errorf("TLS certificate: %w", err)
	}
	keyInfo, err := regularFile(keyFile)
	if err != nil {
		return fmt.Errorf("TLS key: %w", err)
	}
	if keyInfo.Mode().Perm()&0o077 != 0 {
		return fmt.Errorf("TLS private key must not be group- or world-accessible")
	}
	if _, err := tls.LoadX509KeyPair(certFile, keyFile); err != nil {
		return fmt.Errorf("load TLS key pair: %w", err)
	}
	return nil
}

func New(cfg Config) (*Gateway, error) {
	listenIP, err := parseListenIP(cfg.ListenAddr)
	if err != nil {
		return nil, err
	}
	if err := validateBackendSocket(cfg.BackendSocket); err != nil {
		return nil, err
	}
	if cfg.MaxBodyBytes == 0 {
		cfg.MaxBodyBytes = defaultMaxBodyBytes
	}
	if cfg.MaxBodyBytes < 1 || cfg.MaxBodyBytes > maxAllowedBodyBytes {
		return nil, fmt.Errorf("max body size must be between 1 byte and 256 MiB")
	}
	if cfg.MaxInFlight < 1 || cfg.MaxInFlight > maxAllowedInflight {
		return nil, fmt.Errorf("max in-flight requests must be between 1 and 128")
	}
	if cfg.MaxBodyBytes*int64(cfg.MaxInFlight) > 512<<20 {
		return nil, fmt.Errorf("max body size multiplied by max in-flight requests exceeds 512 MiB")
	}
	if err := validateTLS(cfg.TLSCertFile, cfg.TLSKeyFile, !listenIP.IsLoopback()); err != nil {
		return nil, err
	}
	token, err := readToken(cfg.TokenFile)
	if err != nil {
		return nil, err
	}
	backendToken, err := readToken(cfg.BackendTokenFile)
	if err != nil {
		return nil, fmt.Errorf("backend token: %w", err)
	}
	target := &url.URL{Scheme: "http", Host: "carbide-engine"}
	transport := &http.Transport{
		Proxy: nil,
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{Timeout: 5 * time.Second, KeepAlive: 30 * time.Second}).DialContext(ctx, "unix", cfg.BackendSocket)
		},
		ForceAttemptHTTP2:     false,
		MaxIdleConns:          64,
		MaxIdleConnsPerHost:   16,
		IdleConnTimeout:       90 * time.Second,
		TLSHandshakeTimeout:   5 * time.Second,
		ExpectContinueTimeout: 1 * time.Second,
	}
	proxy := &httputil.ReverseProxy{
		Transport: transport,
		Rewrite: func(pr *httputil.ProxyRequest) {
			pr.SetURL(target)
			pr.Out.Host = target.Host
			for key := range pr.Out.Header {
				lower := strings.ToLower(key)
				if lower == "authorization" || lower == "proxy-authorization" ||
					lower == "cookie" || lower == "x-api-key" || lower == "forwarded" ||
					lower == "x-real-ip" || lower == "x-client-ip" ||
					lower == "true-client-ip" || lower == "cf-connecting-ip" ||
					lower == "x-original-forwarded-for" ||
					strings.HasPrefix(lower, "x-forwarded-") ||
					strings.HasPrefix(lower, "x-original-") {
					pr.Out.Header.Del(key)
				}
			}
			pr.Out.Header.Set("Authorization", "Bearer "+string(backendToken))
		},
		FlushInterval: -1,
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, _ error) {
			log.Printf("carbide gateway upstream failure method=%q path=%q", r.Method, r.URL.Path)
			http.Error(w, "inference backend unavailable", http.StatusBadGateway)
		},
		ModifyResponse: func(resp *http.Response) error {
			resp.Header.Del("Set-Cookie")
			resp.Header.Del("Server")
			for key := range resp.Header {
				if strings.HasPrefix(strings.ToLower(key), "access-control-") {
					resp.Header.Del(key)
				}
			}
			resp.Header.Set("Cache-Control", "no-store")
			resp.Header.Set("X-Content-Type-Options", "nosniff")
			resp.Header.Set("X-Accel-Buffering", "no")
			return nil
		},
	}
	return &Gateway{
		proxy: proxy, tokenHash: sha256.Sum256(token), maxBody: cfg.MaxBodyBytes,
		inflight: make(chan struct{}, cfg.MaxInFlight),
	}, nil
}

func healthPath(r *http.Request) bool {
	if r.Method != http.MethodGet || r.URL.Path != "/healthz" {
		return false
	}
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return false
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

func allowedRoute(method, path string) (bool, string) {
	switch path {
	case "/v1/models":
		return method == http.MethodGet, http.MethodGet
	case "/v1/chat/completions", "/v1/completions", "/v1/embeddings":
		return method == http.MethodPost, http.MethodPost
	default:
		return false, ""
	}
}

func (g *Gateway) authorized(header string) bool {
	const prefix = "Bearer "
	if !strings.HasPrefix(header, prefix) {
		return false
	}
	got := sha256.Sum256([]byte(strings.TrimPrefix(header, prefix)))
	return subtle.ConstantTimeCompare(got[:], g.tokenHash[:]) == 1
}

func (g *Gateway) serveError(w http.ResponseWriter, message string, status int) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	http.Error(w, message, status)
}

func (g *Gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	if healthPath(r) {
		w.WriteHeader(http.StatusNoContent)
		return
	}
	if !g.authorized(r.Header.Get("Authorization")) {
		w.Header().Set("WWW-Authenticate", "Bearer")
		g.serveError(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	if r.URL.RawQuery != "" {
		g.serveError(w, "query parameters are not supported", http.StatusBadRequest)
		return
	}
	ok, allowedMethod := allowedRoute(r.Method, r.URL.Path)
	if !ok {
		if allowedMethod != "" {
			w.Header().Set("Allow", allowedMethod)
			g.serveError(w, "method not allowed", http.StatusMethodNotAllowed)
		} else {
			g.serveError(w, "not found", http.StatusNotFound)
		}
		return
	}
	select {
	case g.inflight <- struct{}{}:
		defer func() { <-g.inflight }()
	default:
		w.Header().Set("Retry-After", "1")
		g.serveError(w, "server busy", http.StatusServiceUnavailable)
		return
	}
	if r.Method == http.MethodPost {
		encoding := strings.TrimSpace(strings.ToLower(r.Header.Get("Content-Encoding")))
		if encoding != "" && encoding != "identity" {
			g.serveError(w, "request content encoding is not supported", http.StatusUnsupportedMediaType)
			return
		}
		mediaType, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || mediaType != "application/json" {
			g.serveError(w, "content type must be application/json", http.StatusUnsupportedMediaType)
			return
		}
		if r.ContentLength > g.maxBody {
			g.serveError(w, "request body too large", http.StatusRequestEntityTooLarge)
			return
		}
		body, err := io.ReadAll(io.LimitReader(r.Body, g.maxBody+1))
		if err != nil {
			g.serveError(w, "invalid request body", http.StatusBadRequest)
			return
		}
		if int64(len(body)) > g.maxBody {
			g.serveError(w, "request body too large", http.StatusRequestEntityTooLarge)
			return
		}
		if len(bytes.TrimSpace(body)) == 0 {
			g.serveError(w, "request body is empty", http.StatusBadRequest)
			return
		}
		if !json.Valid(body) {
			g.serveError(w, "request body must be valid JSON", http.StatusBadRequest)
			return
		}
		r.Body = io.NopCloser(bytes.NewReader(body))
		r.ContentLength = int64(len(body))
		r.Header.Del("Content-Length")
		r.Header.Set("Content-Length", strconv.FormatInt(int64(len(body)), 10))
	} else if r.ContentLength > 0 || len(r.TransferEncoding) > 0 {
		g.serveError(w, "GET request body is not supported", http.StatusBadRequest)
		return
	}
	r.Header.Del("Authorization")
	r.Header.Del("Proxy-Authorization")
	r.Header.Del("Cookie")
	r.Header.Del("X-API-Key")
	g.proxy.ServeHTTP(w, r)
}
