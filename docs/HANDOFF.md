# Engineering handoff

Updated: 2026-12-02

## Repository and source pins

Carbide is the destination integration monorepo. Resolve the live GitHub
`main` ref before work; the hash in a previous handoff is not necessarily the
current head. The GitHub recursive tree contains the root integration docs,
`.gitmodules`, and two submodule gitlinks.

Initialize and verify the source projects locally:

```bash
git clone --recurse-submodules https://github.com/HelaFaye/Carbide.git
cd Carbide
git submodule status
git status --short
```

Pinned source commits:

- `platform/mi50-arm`: `52a37357d840fc19b8a9145d1bcde96322a4c88a`
- `workbench/omnicortex`: `c310dbcb5194d4208024ae04e85b53da75ee555b`

Do not advance gitlinks simply to follow upstream branches. Read each
submodule's `AGENTS.md` and project plan/progress/handoff before editing.

## Authoritative integration docs

- `AGENTS.md` — cross-component rules, hardware limits, security invariants.
- `docs/ARCHITECTURE.md` — component ownership and service boundaries.
- `docs/PLAN.md` — integration phases and acceptance gates.
- `docs/PROGRESS.md` — verified current state and evidence boundaries.
- `docs/SECURITY-BASELINE.md` — serving/workbench security contract.
- `docs/ENGINE-REVIEW.md` — MX candidate, fork divergence, server constraints.
- `docs/HARDENING-REVIEW.md` — blocked RK3588 SPL refresh patch review.
- `server/README.md` and `server/AGENTS.md` — gateway/engine subtree rules.

## Implemented server state

The Go gateway under `server/`:
- defaults to `127.0.0.1:7869`;
- authenticates the client bearer token and requires TLS for non-loopback binds;
- exposes only `GET /v1/models` and the three POST inference endpoints;
- bounds JSON request bodies and in-flight requests, strips caller credentials
  and forwarded identity, strips backend CORS/cookies, and preserves SSE;
- sends to `/run/carbide/engine.sock` over AF_UNIX and replaces the client
  credential with an independent engine API key;
- validates the socket path and protected parent directory, while allowing
  the socket itself to appear after engine model loading begins.

The engine template is `server/systemd/carbide-engine.service`; the gateway
template is `server/systemd/carbide-gateway.service`. The engine runs as
`carbide-engine:carbide-api`, creates `/run/carbide/engine.sock` with
`UMask=0007`, and is the only service granted the configured DRM/KFD device
nodes. The gateway runs as `carbide-gateway:carbide-api` with
`PrivateDevices=yes`. Both services load distinct keys via
`LoadCredential=`.

The engine service remains a template. The candidate binary/model are not
packaged, and the unit has not been exercised against a real MX server or MI50.
Do not enable it in a release image until the exact engine build and runtime
contract pass acceptance.

## Verification already performed

From `server/` after the current gateway socket-readiness change:

```bash
go test -race -count=1 ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags='-s -w' \
  -o /tmp/carbide-gateway-arm64 ./cmd/carbide-gateway
file /tmp/carbide-gateway-arm64
```

All passed; the output is a static AArch64 ELF. Earlier
`systemd-analyze verify` passed for the two service templates with placeholder
executables; it is syntax validation only.

GitHub Actions run
[47020892546](https://github.com/HelaFaye/Carbide/actions/runs/47020892546)
passed gateway race tests, `go vet`, and ARM64 cross-build. That run predates
the latest missing-socket/startup-readiness test change. The latest branch head
must complete a new CI run before that change is marked CI-verified.

## Ordered next steps

1. Run a recursive local clone and verify both checked-out gitlinks exactly.
2. Finish the fork-only MX review documented in `docs/ENGINE-REVIEW.md`.
   Compare its 217 commits since the common base against the 449 upstream
   commits. Choose a fixed MX commit or a better-supported upstream-plus-patch
   strategy; do not use floating `master`.
3. Run the latest Carbide CI after the socket readiness change. Fix any race,
   vet, cross-build or CI failures, then update this handoff to its exact run.
4. Build the selected engine for ARM64 with the mi50-arm ROCm 6.3.3 toolchain.
   Verify the real binary accepts the template's `--host *.sock`,
   `--api-key-file`, `--load-mode dio`, `--no-ui-mcp-proxy`, `--offline`,
   and `--split-mode none` options.
5. Test actual socket mode/ownership, independent API-key handling, gateway
   route allowlist, SSE streaming, readiness after model-load delay, engine
   restart/shutdown, and prove that no engine TCP listener is open.
6. Add model allowlists/path containment, immutable model/tokenizer revisions
   and hashes, prompt/completion limits, queue/timeout policy, and process
   lifecycle/readiness checks.
7. Build the OmniCortex core/no-PyTorch dependencies for the target ARM64
   Python/OS release with exact version and hash pins. Add a separate
   `carbide-studio` systemd unit and configure Studio as a client of the
   gateway; do not allow it to spawn an unrestricted local inference engine.
8. Reconcile MI50 image PR #3 with the current platform source. Port reviewed
   build/image logic into Carbide's `image/` subtree; do not merge the
   currently non-mergeable PR blindly.
9. Add reproducible image assembly, target-rootfs dependency and service
   audits, manifest/checksums, and image CI. Keep full image builds manual if
   they require dedicated storage/runners.
10. Rework the RK3588 refresh patch from the correct TRM register map. Do not
    add the supplied patch to an image build; it is unsafe as submitted.

## Hardware and release gates

Do not flash U-Boot, change DDR timings, enable the optional memory guard
overlay, or run destructive hardware tests from a cloud environment.

The MX candidate has not been built on ARM64 or run on the physical MI50.
There is no completed Carbide image, board boot, PCIe/KFD validation, HIP
correctness/parity test, long inference soak, thermal qualification, or full
security audit. The rowhammer patch SHA-256 is verified, not its correctness;
see `docs/HARDENING-REVIEW.md`.
