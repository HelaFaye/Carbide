# Carbide gateway

This is the first executable Carbide serving component. It is a deliberately
small Go reverse proxy in front of a separately supervised, loopback-only
inference engine such as the pinned mx-llama.cpp `llama-server` build.

## Security properties implemented

- Binds to `127.0.0.1:7869` by default. A non-loopback IP bind is rejected
  unless both a valid TLS certificate and private key are supplied.
- Requires a bearer token for every inference route. The token is loaded from
  a regular, non-symlink file; at least 256 bits of printable token material
  are required. It is never accepted in argv or logged.
- The backend must be an explicit HTTP origin on a loopback IP literal. DNS
  names, non-loopback backends, URL credentials and backend paths are rejected.
- Exposes only `GET /v1/models`, `POST /v1/chat/completions`,
  `POST /v1/completions`, and `POST /v1/embeddings`. Engine admin, metrics,
  slot, health, and file-serving routes are not reverse-proxied.
- Removes client authorization, cookies, API-key, and forwarded-identity
  headers before sending a request to the engine.
- Buffers and bounds JSON request bodies, caps concurrent requests, and
  preserves streaming/SSE response flushing.
- Adds no-store and content-sniffing response protections and removes backend
  cookies/CORS headers. Logs contain only request method/path on upstream error.
- Refuses to start as root. The systemd unit runs separately from the engine,
  has no GPU device access, and uses a systemd credential for the API token.

This is a gateway boundary, not an inference engine, and it does not prove
hardware operation. The engine must remain bound to loopback and must not be
reachable from the LAN. The initial unit assumes the engine listens at
`127.0.0.1:8081` and the gateway at `127.0.0.1:7869`; those ports are initial
integration defaults to be locked with the engine build and image plan.

## Build and test

From this directory:

```bash
go test -race ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o dist/carbide-gateway ./cmd/carbide-gateway
```

Create a token outside the image build and install it as a root-owned protected
file, readable only by the gateway's service credential mechanism:

```bash
openssl rand -hex 32
```

The default systemd unit loads `/etc/carbide/api-token` as a systemd credential.
It listens only on loopback and does not configure TLS because remote exposure
is disabled. To expose a remote listener, provide a certificate/key through
systemd credentials and add `--tls-cert` / `--tls-key` and a non-loopback
`--listen` address in a reviewed unit drop-in. Do not add a plaintext LAN bind.

The gateway service is intentionally independent of the not-yet-packaged engine
unit. Add an explicit systemd ordering/dependency on `carbide-engine.service`
once Carbide owns and validates that unit and its exact backend CLI.

The current implementation is only source/test validated until the ARM64 build,
rootfs integration, systemd startup, engine contract, and hardware tests pass.
