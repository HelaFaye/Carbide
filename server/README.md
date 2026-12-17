# Carbide server and workbench services

Carbide has three independent processes. They are not interchangeable and
must not share a Unix identity or broad filesystem/device privileges.

```text
client
  -- loopback HTTP + client bearer token (or HTTPS with explicit TLS) -->
carbide-gateway : 127.0.0.1:7869
  -- /run/carbide/engine.sock + independent engine bearer token -->
carbide-engine (llama-server; Unix socket only)
  -- /dev/kfd and /dev/dri/renderD* -->
AMD MI50 / gfx906

browser
  -- loopback only -->
carbide-studio : 127.0.0.1:7870
  -- linked-host API request + client bearer token -->
carbide-gateway
```

## Deployment profiles

Standalone is the default installation. Studio/workbench, control plane,
worker, gateway and local engine runtimes run on one machine; the local browser
can use loopback without a second server. Remote clients are optional and must
use authenticated TLS or a trusted VPN.

Proxmox is optional for mixed-device hosts. Its PVE host retains the kernel
drivers; minimal worker guests receive only assigned device nodes, runtime
libraries, model access and worker/engine processes. The management plane runs
in a separate management guest on the same physical server or on a different
machine. Do not install Studio in every worker guest.

The current Studio unit is restricted (`--no-jit --no-jobs`, one worker) and
is not the final full-featured standalone profile. Preserve the workbench's
supported model, trace, evaluation and job features through separate
least-privilege workers. Job execution requires explicit owner authorization
and sandboxing; it must not run inside Studio as root.

## Service identities and access boundaries

| Service | User / primary group | Additional groups | Device access | Writable data |
| --- | --- | --- | --- | --- |
| Gateway | `carbide-gateway:carbide-api` | none | none; `PrivateDevices=yes` | runtime only |
| Engine | `carbide-engine:carbide-api` | `render`, `video`, `carbide-models` | configured KFD/DRM nodes | private cache and socket |
| Studio | `carbide-studio:carbide-studio` | none | none; `PrivateDevices=yes` | private Studio state/runtime |

The `carbide-api` group exists only for gateway-to-engine socket access.
The `carbide-models` group is used only for model reads and contains only
`carbide-engine`. Neither the gateway nor Studio should ever be added to it.
Studio accesses inference through the authenticated gateway's linked-host
configuration; it does not spawn a local inference engine.

## Provisioning

The image must install these systemd provisioning fragments:

- `systemd/sysusers.d/carbide.conf` creates the service users and groups.
- `systemd/tmpfiles.d/carbide.conf` creates the credential and model roots.

Install and apply before enabling services:

```bash
sudo install -D -m 0644 server/systemd/sysusers.d/carbide.conf \
  /usr/lib/sysusers.d/carbide.conf
sudo install -D -m 0644 server/systemd/tmpfiles.d/carbide.conf \
  /usr/lib/tmpfiles.d/carbide.conf
sudo systemd-sysusers /usr/lib/sysusers.d/carbide.conf
sudo systemd-tmpfiles --create /usr/lib/tmpfiles.d/carbide.conf
getent group render
getent group video
```

The target OS's DRM/udev packages must provide `render` and `video`; the
engine unit intentionally fails if they are unavailable. The model root is
`root:carbide-models` mode `0750`. Install approved model files as
`root:carbide-models` mode `0640`; model subdirectories should be `0750`.
The engine's cache is private (`0700`). Studio's StateDirectory is private
(`0700`), with its generated linked-host file in a runtime directory mode
`0700`; that JSON file is mode `0600`.

## Credentials

Generate three independent secrets at runtime. Do not bake them into the
image, repository, package, or CI artifact:

```bash
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/api-token'
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/engine-api-token'
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/studio-token'
```

All three files are root-owned and mode `0600` under `/etc/carbide` mode
`0700`. systemd injects them into the correct service using `LoadCredential=`.
The credentials have distinct purposes:

- `api-token`: client-to-gateway token, also used by Studio's linked-host
  client configuration.
- `engine-api-token`: gateway-to-engine authentication only.
- `studio-token`: browser-to-Studio authentication only.

## Gateway

The Go standard-library gateway:

- binds to `127.0.0.1:7869` by default. Non-loopback binds require a valid TLS
  certificate/key and a separately reviewed exposure policy.
- authenticates client bearer tokens from protected regular files or systemd
  credentials, requiring at least 256 bits of printable token material.
- exposes only `GET /v1/models`, `POST /v1/chat/completions`,
  `POST /v1/completions`, and `POST /v1/embeddings`.
- rejects query strings, unsupported content encodings, non-JSON bodies,
  malformed JSON, oversized requests, and excess in-flight requests.
- strips client credentials, cookies, API keys, forwarded identity and
  original-URL headers, then injects the independent engine token.
- removes backend CORS/cookie/server headers, sets `no-store`, and preserves
  streaming/SSE flush behaviour.
- does not expose engine administration, metrics, MCP proxy, slot, model-file,
  or engine-health routes.

The private socket parent is `/run/carbide`, created by systemd with mode
`0750`, owner `carbide-engine:carbide-api`. The engine umask is `0007`,
so the socket is intended to be group-connectable and not world-accessible.
The gateway accepts an absent socket during model load, but an existing path
must be a Unix socket with group read/write permission and no world access.
The engine runtime directory is removed on service stop so stale socket
pathnames are not preserved across restarts.

## Engine candidate template

`systemd/carbide-engine.service` is a candidate, not a qualified deployment:

- no TCP listener; use `--host /run/carbide/engine.sock`;
- use `--api-key-file` for the independent engine credential;
- disable UI/MCP CORS proxy and offline download paths;
- `--split-mode none --load-mode dio` for the initial single-MI50 target;
- `HSA_USERPTR_FOR_PAGED_MEM=0` for the documented non-coherent RK3588 path;
- keep the experimental custom peer-write AllReduce disabled initially.

The candidate `mxxm-t/mx-llama.cpp@557a6068f4c5c8fb0ba9982d2a912eeeb2dcaa08`
supports the template's Unix socket, API-key-file and launch options at source
level. It has a substantial 217-commit fork-only delta and is not yet accepted
as a release dependency. See `docs/ENGINE-REVIEW.md`. Do not enable the engine
unit until the exact ARM64 HIP build, API/socket behaviour, model compatibility,
and physical MI50 runtime gates pass.

## OmniCortex Studio

`systemd/carbide-studio.service` launches the pinned OmniCortex workbench as
a separate non-root service. It binds to `127.0.0.1:7870`, has its own Studio
token, no JIT model loading, no jobs, a private state directory, and no GPU
devices. The service uses `configure-omnicortex-links.py` at start to produce
a minimal private linked-host configuration that points at the Carbide
gateway; it reads the client token from a protected systemd credential and
writes the linked-host JSON only to `/run/carbide-studio` mode `0600`.
The helper rejects symlinked or weak credentials and non-private output
directories. Its regression tests run in the existing CI workflow.

The image still needs a locked ARM64 core/no-PyTorch Python environment and
the pinned OmniCortex source at `/opt/carbide/omnicortex`. Do not include
PyTorch, bitsandbytes, training, plugins, MCP administration, or project
execution features in the base image without a separate dependency and
privilege review.

## Build and verification

From `server/`:

```bash
go test -race -count=1 ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags='-s -w' \
  -o dist/carbide-gateway ./cmd/carbide-gateway
python3 -m unittest discover -s tools -p 'test_*.py' -v
```

From the repository root, the systemd provisioning regression runs with:

```bash
sudo python3 tests/test_systemd_layout.py
```

These tests validate gateway logic, linked-host credential handling, service
identity creation, and target-rootfs directory modes. They do not build the
mx engine, verify HIP execution, boot an Orange Pi, or qualify the physical
MI50/RK3588 DMA/coherency path, performance, thermals, or full security model.


## Heterogeneous workers

Treat AMD MI50, RK3588 Mali and RK3588 NPU as separate device classes. MI50
uses its own ROCm/HIP-compatible engine. The NPU needs an RKNPU driver/runtime
and either converted RKLLM artifacts or a reviewed RKNPU2-compatible engine;
those are separate model formats and deployment paths. Mali is useful for
graphics/display, but LLM compute must be measured independently. CPU remains
a distinct fallback.

Do not give all device nodes to one generic engine process. Use separate
engine identities and exact device permissions per backend. Report backend,
runtime/driver versions, model artifact identity, actual operator/layer
offload, CPU fallback and device utilization. Keep the authenticated gateway
as the OpenAI-compatible front door; backend administration and PVE lifecycle
operations use separately scoped management APIs.

## Proxmox management adapter

The optional PVE management client is implemented separately in
server/proxmox; it is not part of the inference gateway and has no GPU device
access. The first version is read-only: PVE version, node, QEMU guest, LXC
guest and node-storage inventory. It requires HTTPS certificate validation
(system trust or an explicit CA file), a dedicated API token ID and a protected
secret file. It rejects token-file symlinks/weak permissions, redirects,
non-JSON responses and responses larger than 4 MiB.

No guest lifecycle, arbitrary API proxy, shell, file, console or package
management operation is exposed. Validate the exact read-only ACLs against a
disposable PVE 9.x host before deploying. See
../docs/PROXMOX-CONTROL-PLANE.md.


## Read-only Proxmox inventory command

The optional management-side inventory command queries a PVE API endpoint
without installing a Carbide service on the PVE host:

```bash
server/cmd/carbide-proxmox-inventory --api-url https://pve.example:8006 \
  --token-id carbide@pve!inventory \
  --token-file /run/credentials/carbide-proxmox-inventory.service/pve-api-token \
  --ca-file /etc/carbide/pve-ca.pem
```

The token ID is not secret; the token secret is read only from the protected
file or systemd credential directory. The command refuses to run as root,
emits a JSON inventory, and exits with status 2 if any node inventory is
partial. It performs no guest or storage mutations. The command can run in a
management guest on the same physical PVE machine or on a separate machine.


## OmniCortex linked-host endpoint type

The generated Studio linked-host configuration sets `kind: "openai"` for the
Carbide gateway. This is an inference endpoint, not another OmniCortex Studio
administration link. Keep the exact endpoint keys and credential isolation
covered by `tools/test_configure_omnicortex_links.py`; the helper reads the
client token from a systemd credential and writes only to the private
`/run/carbide-studio` runtime directory.
