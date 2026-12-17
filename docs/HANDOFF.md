# Engineering handoff

Updated: 2026-12-07

## Repository and source pins

Carbide is the destination integration monorepo. Resolve the live GitHub
`main` ref before work. The recursive GitHub tree contains the root
integration docs, `.gitmodules`, and two source-project gitlinks.

Initialize and verify the source projects locally:

```bash
git clone --recurse-submodules https://github.com/HelaFaye/Carbide.git
cd Carbide
git submodule status
git status --short
```

Pinned source commits:

- `platform/mi50-arm`: `52a37357d840fc19b8a9145d1bcde96322a4c88a`
- `workbench/omnicortex`: `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` (OmniCortex `main`, 2026-12-07; the previous
  pin `c310dbc` is on no OmniCortex branch)

Do not advance gitlinks just to follow upstream branches. Read each
submodule's `AGENTS.md` and its plan/progress/handoff before editing.

## Authoritative integration docs

- `AGENTS.md` — cross-component rules, hardware limits, security invariants.
- `docs/ARCHITECTURE.md` — component ownership and service boundaries.
- `docs/PLAN.md` — integration phases and acceptance gates.
- `docs/PROGRESS.md` — verified current state and evidence boundaries.
- `docs/SECURITY-BASELINE.md` — serving/workbench security contract.
- `docs/ENGINE-REVIEW.md` — MX candidate, fork divergence and server constraints.
- `docs/HARDENING-REVIEW.md` — blocked RK3588 SPL refresh patch review.
- `server/README.md` and `server/AGENTS.md` — server/security and packaging rules.

## Three-service topology

- `carbide-engine` runs the candidate llama-server on
  `/run/carbide/engine.sock`, under the `carbide-api` socket group, with
  DRM/KFD permissions and the `carbide-models` read group.
- `carbide-gateway` binds to `127.0.0.1:7869`, authenticates client calls,
  and forwards only the inference route allowlist to the engine socket using a
  separate engine API token. It has no GPU devices or model-read membership.
- `carbide-studio` binds to `127.0.0.1:7870`, has a separate Studio token
  and private state, and uses a generated linked-host file to call the gateway.
  It has no GPU devices or model-read membership and does not spawn an engine.

The service templates are:
`server/systemd/carbide-engine.service`,
`server/systemd/carbide-gateway.service`, and
`server/systemd/carbide-studio.service`.

System accounts and shared filesystem policy are defined in:
`server/systemd/sysusers.d/carbide.conf` and
`server/systemd/tmpfiles.d/carbide.conf`. Apply them before enabling units:

```bash
sudo install -D -m 0644 server/systemd/sysusers.d/carbide.conf \
  /usr/lib/sysusers.d/carbide.conf
sudo install -D -m 0644 server/systemd/tmpfiles.d/carbide.conf \
  /usr/lib/tmpfiles.d/carbide.conf
sudo systemd-sysusers /usr/lib/sysusers.d/carbide.conf
sudo systemd-tmpfiles --create /usr/lib/tmpfiles.d/carbide.conf
```

Provision three independent runtime secrets; never bake them into the image:

```bash
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/api-token'
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/engine-api-token'
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/carbide/studio-token'
```

Only `carbide-engine` belongs to `carbide-models`; gateway and Studio must
not be added. The model directory is `root:carbide-models 0750`; model files
should be `0640`. Engine cache and Studio state are private `0700`
directories. The engine socket directory is `0750` and is removed when the
service stops.

## Verification status

Exact-head CI run
[47022397609](https://github.com/HelaFaye/Carbide/actions/runs/47022397609)
passed on the previous code head: Go race tests, `go vet`, OmniCortex
linked-host credential tests, and ARM64 cross-build. This run predates the
new sysusers/tmpfiles fragments and systemd layout test.

The new root CI step `tests/test_systemd_layout.py` executes the real
systemd-sysusers and systemd-tmpfiles parsers against an isolated temporary
root. Verify the new exact-head run before treating this provisioning change
as tested.

The Studio linked-host helper is
`server/tools/configure-omnicortex-links.py`; its tests are in
`server/tools/test_configure_omnicortex_links.py`. It writes only a minimal
linked-host configuration under a private runtime directory and does not
print or persist its bearer token outside that generated file.

## Ordered next steps

1. Verify the latest exact-head CI run and inspect any failed step/log.
2. Complete the 217-commit MX fork-only review in `docs/ENGINE-REVIEW.md`.
   Choose a fixed MX commit or a reviewed upstream-plus-gfx906-patch strategy;
   do not float `master`.
3. Build the chosen engine for ARM64 with the mi50-arm ROCm 6.3.3 toolchain;
   retain logs, CMake cache, build ID, binary hash and dependency manifest.
4. Test actual engine socket mode/ownership, separate API credentials,
   SSE streaming, delayed model-load readiness, shutdown/restart, and absence
   of a TCP listener on the real target.
5. Add model allowlist/path confinement, immutable model/tokenizer revisions
   and hashes, prompt/completion limits, queue/timeout policy and lifecycle
   readiness tests.
6. Build the OmniCortex core/no-PyTorch ARM64 environment with exact version
   and hash pins, then test the Studio service sandbox. On x86, against the 2026-12-07 pin, the Studio CLI
   options and the `kind: "openai"` linked-host call were checked with a fake gateway (`docs/PROGRESS.md`).
   Repeat that call against the real gateway and engine.
7. Port reviewed MI50 image-builder logic into Carbide's `image/` subtree;
   do not merge MI50 PR #3 blindly while it is non-mergeable.
8. Add reproducible image assembly, target-rootfs dependency/service audits,
   manifests/checksums, and image CI.
9. Rework the RK3588 refresh patch from the correct TRM register map. Do not
   add the supplied patch to an image build; it is unsafe as submitted.

## Hardware and release gates

Do not flash U-Boot, change DDR timings, enable the optional memory guard
overlay, or run destructive hardware tests from a cloud environment.

The MX candidate has not been built on ARM64 or run on the physical MI50.
There is no completed Carbide image, board boot, PCIe/KFD validation, HIP
correctness/parity test, long inference soak, thermal qualification, or full
security audit. The rowhammer patch SHA-256 is verified, not its correctness;
see `docs/HARDENING-REVIEW.md`.
