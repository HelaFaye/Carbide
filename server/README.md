# Carbide gateway and engine service

This directory contains the initial hardened serving boundary for Carbide. The
gateway is a dependency-free Go reverse proxy; the inference engine is a
separate, GPU-enabled process behind a private Unix-domain socket.

## Trust boundary

```text
client
  -- HTTPS or loopback HTTP + client bearer token -->
carbide-gateway : 127.0.0.1:7869
  -- private /run/carbide/engine.sock + independent engine API key -->
carbide-engine (llama-server; no TCP listener)
  -- /dev/kfd and /dev/dri/renderD* -->
AMD MI50 / gfx906
```

The client token and engine API key are independent secrets. The gateway
validates the former and replaces it with the latter for the engine hop. The
gateway user is a member of the narrow `carbide-api` group, which grants access
to the engine socket; it has no GPU device access. The engine runs as a
separate `carbide-engine` identity, binds only a Unix socket, and gets access
to the exact device classes required for ROCm.

## Gateway controls implemented

- Binds to `127.0.0.1:7869` by default. Non-loopback IP binds are rejected
  unless a valid TLS certificate and private key are configured.
- Requires a client bearer token from a regular non-symlink file or systemd
  credential. It requires at least 256 bits of printable token material and
  never accepts secrets in argv or logs.
- Requires a private, existing Unix-domain socket for the backend. Relative
  paths, symlinks, regular files, missing sockets, and world-accessible
  sockets are rejected at startup.
- Loads a second independent engine token and forwards it as a new
  `Authorization: Bearer` header. Caller authorization, cookies, API-key,
  forwarded-identity, client-IP, and original-URL headers are stripped first.
- Exposes only `GET /v1/models`, `POST /v1/chat/completions`,
  `POST /v1/completions`, and `POST /v1/embeddings`. Engine admin, metrics,
  MCP proxy, slot, health, and file-serving routes are not exposed.
- Rejects query strings, unsupported content encodings, non-JSON POSTs,
  malformed/empty JSON, over-sized bodies, and excess in-flight requests.
- Removes backend cookies, server-identification and all CORS response headers;
  adds no-store and content-sniffing protections.
- Preserves streaming/SSE flush behaviour and emits no prompt/completion/token
  content in its upstream-error log.
- Refuses to run as root. The gateway systemd unit uses `PrivateDevices=yes`
  and receives no GPU device access.

## Engine service template

`systemd/carbide-engine.service` records the intended isolation boundary:
- no TCP listener; use `--host /run/carbide/engine.sock`;
- authenticate the local HTTP API using a second credential file passed via
  `--api-key-file`;
- disable the embedded web UI, MCP CORS proxy and offline-download paths;
- use `--split-mode none --load-mode dio` for the single-MI50 target;
- run as `carbide-engine`, with GPU device permissions but no root/capabilities;
- load the prebuilt ROCm environment from `/etc/mi50-rocm.env` when present;
- use `HSA_USERPTR_FOR_PAGED_MEM=0` for the documented non-coherent RK3588 path;
- keep the fork's experimental custom peer-write AllReduce disabled initially.

This is a template, not a qualified service yet. The exact engine commit, build
flags, CLI compatibility, model path/hash, ROCm environment, device node names,
socket permissions produced by the actual server, startup/readiness behaviour,
and systemd sandbox must be verified before enabling the unit. Do not enable
the engine service on an image with no validated engine binary and model.

## Build and test

From this directory:

```bash
go test -race ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags='-s -w' -o dist/carbide-gateway ./cmd/carbide-gateway
```

The root workflow `.github/workflows/ci.yml` runs the same source tests and
ARM64 cross-build. It does not build ROCm or the inference engine.

Generate both secrets separately on the target image or in a secret-provisioning
step; never bake either token into the image:

```bash
openssl rand -hex 32
openssl rand -hex 32
```

Install them as root-owned protected files:

- `/etc/carbide/api-token` — client-facing token;
- `/etc/carbide/engine-api-token` — engine-facing token.

Both systemd units load the necessary file through `LoadCredential=`. The
gateway service requires `carbide-engine.service`; the engine unit is not
automatically enabled by an install target because the engine and hardware
remain unqualified.

Remote gateway binds require a reviewed TLS certificate/key provision and an
explicit unit drop-in; never add a plaintext LAN listener. A VPN or TLS
terminating proxy exception must be separately documented.

## Evidence boundary

The gateway's local race tests, vet, static ARM64 compile and systemd syntax
checks are source/software evidence. They do not qualify the selected mx fork,
HIP execution, the hardware DMA/coherency path, boot reliability, model
compatibility, throughput, thermal behaviour, or the complete security
boundary on an Orange Pi 5 Plus with an MI50.
