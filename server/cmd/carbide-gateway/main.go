package main

import (
	"context"
	"crypto/tls"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/HelaFaye/Carbide/server/gateway"
)

func main() {
	if os.Geteuid() == 0 {
		log.Fatal("refusing to run as root; use the unprivileged carbide-gateway service account")
	}
	cfg := gateway.Defaults()
	flag.StringVar(&cfg.ListenAddr, "listen", cfg.ListenAddr, "gateway listen IP:port (loopback by default)")
	flag.StringVar(&cfg.BackendSocket, "backend-socket", cfg.BackendSocket, "Unix-domain socket for the inference engine")
	flag.StringVar(&cfg.BackendTokenFile, "backend-token-file", cfg.BackendTokenFile, "protected engine API token file or systemd credential")
	flag.StringVar(&cfg.TokenFile, "token-file", cfg.TokenFile, "path to a protected client bearer-token file or systemd credential")
	flag.StringVar(&cfg.TLSCertFile, "tls-cert", "", "TLS certificate for the gateway (required for non-loopback binds)")
	flag.StringVar(&cfg.TLSKeyFile, "tls-key", "", "TLS private key for the gateway (required for non-loopback binds)")
	flag.Int64Var(&cfg.MaxBodyBytes, "max-body-bytes", cfg.MaxBodyBytes, "maximum buffered JSON request size")
	flag.IntVar(&cfg.MaxInFlight, "max-inflight", cfg.MaxInFlight, "maximum concurrent upstream requests")
	flag.Parse()

	handler, err := gateway.New(cfg)
	if err != nil {
		log.Fatalf("gateway configuration rejected: %v", err)
	}
	server := &http.Server{
		Addr:              cfg.ListenAddr,
		Handler:           handler,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       2 * time.Minute,
		IdleTimeout:       60 * time.Second,
		MaxHeaderBytes:    32 << 10,
		// WriteTimeout is intentionally unset: model streaming and long prefills
		// must not be cut off by a short reverse-proxy response deadline.
	}
	if cfg.TLSCertFile != "" {
		server.TLSConfig = &tls.Config{MinVersion: tls.VersionTLS12}
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	errCh := make(chan error, 1)
	go func() {
		log.Printf("carbide gateway listening addr=%q backend_socket=%q tls=%t max_body_bytes=%d max_inflight=%d",
			cfg.ListenAddr, cfg.BackendSocket, cfg.TLSCertFile != "", cfg.MaxBodyBytes, cfg.MaxInFlight)
		if cfg.TLSCertFile != "" {
			errCh <- server.ListenAndServeTLS(cfg.TLSCertFile, cfg.TLSKeyFile)
		} else {
			errCh <- server.ListenAndServe()
		}
	}()

	select {
	case <-ctx.Done():
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if err := server.Shutdown(shutdownCtx); err != nil {
			log.Printf("graceful shutdown failed: %v", err)
			_ = server.Close()
		}
	case err := <-errCh:
		if err != nil && err != http.ErrServerClosed {
			log.Fatalf("gateway stopped: %v", err)
		}
	}
}
