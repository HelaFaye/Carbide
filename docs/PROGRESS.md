# Progress

Updated: 2026-12-02

## Integration structure

Carbide is the destination monorepo. The root README, AGENTS policy,
architecture, plan, progress, handoff, security baseline, and hardening review
are committed on `main`. The source projects remain git submodules so their
commit histories and component-specific instructions stay authoritative.

| Component | Gitlink revision | Current status |
| --- | --- | --- |
| `platform/mi50-arm` | `52a37357d840fc19b8a9145d1bcde96322a4c88a` | Current default branch head inspected; image-builder PR #3 remains open and non-mergeable |
| `workbench/omnicortex` | `c310dbcb5194d4208024ae04e85b53da75ee555b` | PR #12 head; exact-head CI 47003800221 passed, CPU/x86 only |

A local recursive clone/submodule checkout has not yet been performed; the
GitHub recursive tree was used to verify the two mode-`160000` gitlinks.

## Carbide gateway

Implemented under `server/`:
- Go standard-library API gateway with client bearer authentication,
  loopback-only default listener and TLS required for non-loopback binds.
- Strict inference-route/method allowlist, JSON content/body validation,
  bounded request body and in-flight concurrency, query-string rejection,
  no-store/security headers, CORS/cookie stripping, and SSE flushing.
- Private Unix-domain backend at `/run/carbide/engine.sock`; independent
  client and engine credentials; the gateway replaces the caller token with
  the engine token and strips sensitive caller headers.
- Socket-path validation rejects symlinked paths, unsafe writable parent
  directories, non-socket files, world-accessible sockets, and sockets which
  do not grant group read/write access. A not-yet-created socket is accepted
  inside a secured parent directory so the gateway can survive engine model
  load/startup time; requests return 502 until the engine socket exists.
- Separate non-root `carbide-gateway` and `carbide-engine` systemd templates.
  The gateway has `PrivateDevices=yes` and no GPU access; the engine gets
  only the configured DRM/KFD device paths and runs with
  `HSA_USERPTR_FOR_PAGED_MEM=0`.
- The engine template passes the separate key through systemd credentials,
  disables the web UI and MCP/CORS proxy, unsets the MX private-proxy debug
  override, uses offline mode, single-device split mode, and DirectIO loading.
  It is a template; it is not enabled by default or hardware-qualified.
- `server/AGENTS.md` records the private-socket and dual-token invariants.
  `server/README.md` documents service roles and evidence boundaries.

Local validation, from `server/` with Go 1.23.2, after the socket-readiness
change:
```bash
go test -race -count=1 ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags='-s -w' \
  -o /tmp/carbide-gateway-arm64 ./cmd/carbide-gateway
file /tmp/carbide-gateway-arm64
```
All passed. The output is a statically linked AArch64 ELF. Earlier
`systemd-analyze verify` passed on both systemd templates using temporary
placeholder executables; this checks unit syntax only, not runtime service
operation with the actual engine.

GitHub Actions run
[47020892546](https://github.com/HelaFaye/Carbide/actions/runs/47020892546)
passed all steps (Go setup, gateway race tests, `go vet`, ARM64 cross-build).
That run predates the latest socket-readiness validation change. The current
latest branch head must run again before that change is considered CI-verified.

## Engine candidate review

`docs/ENGINE-REVIEW.md` records the initial review of
`mxxm-t/mx-llama.cpp`:
- candidate head `557a6068f4c5c8fb0ba9982d2a912eeeb2dcaa08`;
- current upstream comparison `ggml-org/llama.cpp` head
  `ee4671584cbb7da8a281e7ee846c61083fb63f58`;
- common base `aaa807c568f2ffdb50d51455658ee91f5cbeedc1`;
- the fork has 217 commits since the base; upstream has 449. This is substantial
  divergence, so the MX revision remains a candidate rather than an accepted
  production dependency.
- The fork's current source explicitly supports `--host /path.sock` through
  AF_UNIX and `--api-key-file`. Its `--load-mode dio`, `--no-ui`,
  `--no-ui-mcp-proxy`, `--offline`, and `--split-mode none` flags were
  checked in `common/arg.cpp`.
- The MX CORS/MCP proxy has a private-address debug environment override
  `LLAMA_SERVER_DEBUG_PROXY_ALLOW_PRIVATE`; the Carbide engine template
  disables that proxy and unsets the variable. The gateway never exposes
  `/cors-proxy`.
- The full 217-commit fork-only delta and physical HIP behaviour have not been
  audited/qualified. Do not pin this revision as a release engine yet.

## Other source and hardware findings

- MI50 PR #3 is open and currently non-mergeable against its recorded base.
  Its head is `af3b4e1f57c5011fde5a749b05d52ebe06f8ebcb`; do not merge it
  blindly. Port or rebase its image-builder improvements into Carbide after
  review.
- OmniCortex PR #12 is open and its head is
  `c310dbcb5194d4208024ae04e85b53da75ee555b`; run 47003800221 was successful
  on x86/CPU, not MI50/HIP.
- The supplied rowhammer patch archive hash is verified:
  `e8dc329652b93265284ea6a01f32de851af91d84764bde33568ebf1f49595058`.
  Its RK3588 SPL refresh register offsets/bitfields conflict with the extracted
  RK3588 TRM. It was not applied; see `docs/HARDENING-REVIEW.md`. The TRM
  PDF screenshot endpoint failed twice, so visual PDF verification is not
  claimed.

## Not yet done

- No local recursive clone or submodule checkout verification.
- No MX fork-only code audit, ARM64 ROCm/HIP build, real engine start, or
  engine-to-gateway integration test.
- No model allowlist/path-confinement layer, model hash verification,
  request completion-token limit, or engine-specific timeout policy.
- No locked ARM64 OmniCortex core dependency set or Studio systemd service.
- No Carbide image composition, rootfs audit, or image build.
- No physical RK3588 boot, MI50 enumeration, HIP correctness/parity, inference
  soak, memory/thermal qualification, or complete security penetration test.
