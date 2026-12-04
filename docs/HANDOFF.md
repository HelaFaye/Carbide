# Engineering handoff

Updated: 2026-12-04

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

- `platform/mi50-arm`: `5e3a328d34dfed43a975381967cc2d2a59d57e16` (reviewed builder feature commit; PR #5)
- `workbench/omnicortex`: `c310dbcb5194d4208024ae04e85b53da75ee555b`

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

1. Verify the latest exact-head Carbide CI run and inspect any failed step/log.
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
   and hash pins. Confirm all Studio CLI options against the pinned source,
   then test its service sandbox and linked-host API call.
7. Run the pinned platform base-image preflight and build through
   `image/build-platform-base.sh`; retain the source manifest, Armbian log,
   raw/compressed image checksums, and rootfs audit.
8. Extend image composition to install Carbide gateway, the pinned ARM64
   inference engine, the no-PyTorch Studio environment, separate service
   identities/credentials and systemd policy. Complete the target-rootfs
   dependency/security audit and manifest.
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

## 2026-12-04 continuation

Current integration work is on Carbide branch
`feat/arm64-platform-image-build`. The branch adds release-driven immutable
submodule pin updates. The updater and weekly/manual workflow are in
`scripts/update-source-pins.py` and
`.github/workflows/source-release-pins.yml`; tests are in
`tests/test_source_pin_releases.py`. It only proposes a new stable release
when the release commit descends from the current gitlink. It reports
divergence for manual review and never follows default-branch heads.

No stable GitHub Release currently exists for either MI50 platform or
OmniCortex. Do not bump either gitlink just because main advanced. OmniCortex
PR #12 merged on 2026-12-04, but its latest main commit is not a published
release. Review that integration separately if a specific Carbide feature
requires it.

The base image build path is in MI50 platform PR #5, now ready for review:
https://github.com/HelaFaye/mi50-arm/pull/5
It is based on current MI50 platform main commit
`52a37357d840fc19b8a9145d1bcde96322a4c88a`, not the stale PR #3 base.
The reviewed source branch head is
`5e3a328d34dfed43a975381967cc2d2a59d57e16`. Exact-head normal CI
`47408882866` and gfx906 compile CI `47408882865` passed. Carbide's
integration branch already pins this exact commit; the full local image build
is the remaining build milestone.

### Ordered next steps

1. Review and merge platform PR #5 as appropriate. Its exact-head source and
   gfx906 compile CI has passed; its self-hosted MI50 runtime job is skipped.
2. Carbide's integration branch already pins platform commit
   `5e3a328d34dfed43a975381967cc2d2a59d57e16`. Do not advance it to a newer
   unreviewed main head. Keep OmniCortex's pin unchanged until a stable release
   or concrete integration requirement.
4. Run the local non-destructive preflight from the pinned MI50 source tree:
   `scripts/run-mi50-resolute-image-local.sh all --check-only`. The build
   host needs x86-64, at least 24 GiB RAM, 120 GiB free persistent storage,
   Docker, and the documented LLVM/Clang, QEMU, sysroot, mount and image tools.
5. If preflight passes, run `scripts/run-mi50-resolute-image-local.sh all`
   on that host. Preserve the builder logs, manifest, raw/compressed image
   hashes and rootfs audit results. This is a platform base image, not yet a
   full Carbide image.
6. Integrate the Carbide gateway, separately pinned inference engine, and
   no-PyTorch OmniCortex Studio into the target rootfs; build and hash-lock the
   ARM64 Python environment and engine; run target-rootfs security/service
   audits before claiming a Carbide alpha.
7. Perform physical Orange Pi cold boots, MI50 PCIe/driver/KFD checks,
   HIP smoke/parity and inference soak against the exact image hash.

No full image build or physical hardware test has been run in this work turn.

## 2026-12-04 — current platform builder integration

Current Carbide feature branch: `feat/arm64-platform-image-build`.
The MI50 submodule gitlink on this branch is pinned to
`5e3a328d34dfed43a975381967cc2d2a59d57e16`, the exact reviewed local
Resolute image-builder commit from MI50 platform PR #5 (ready for review):
https://github.com/HelaFaye/mi50-arm/pull/5

The platform's exact-head normal CI run
[47408882866](https://github.com/HelaFaye/mi50-arm/actions/runs/47408882866)
passed. It includes the shell/static regression suite, image-preparation and
rootfs dependency fixtures, ROCm cross-build regression tests, native ARM64
Resolute image customizer, and ARM64 Linux 6.18 AMDGPU TTM object compile.
The separate gfx906 codegen/libdrm lane
[47408882865](https://github.com/HelaFaye/mi50-arm/actions/runs/47408882865)
also passed. Its self-hosted MI50 build was skipped. The full ROCm
prefix/image build was not performed.

The Carbide adapter is
`image/build-platform-base.sh`. From the Carbide root checkout, initialize
submodules and run a non-destructive build preflight:

```bash
git submodule update --init --recursive
bash image/build-platform-base.sh all --check-only
```

The full platform base image command is:

```bash
MI50_BUILDER_ROOT=/path/to/large-volume/mi50-builder \
  bash image/build-platform-base.sh all
```

The image host must be x86-64 Linux, have at least 24 GiB RAM and 120 GiB free
persistent workspace storage, plus Docker, an AMDGPU-enabled Clang/LLVM,
QEMU AArch64 user-mode support, sysroot bootstrap tools, and the documented
read-only image audit tools. Docker's data root needs 50 GiB free when it
resides on another filesystem. Refresh sudo credentials with `sudo -v`
before preflight so the read-only mount checks can pass.

The result is only a MI50/Resolute platform base image with the core ARM64
ROCm/HIP prefix. Carbide's Go gateway, separately pinned MX engine, and
OmniCortex no-PyTorch Studio environment still need to be installed and
audited in the image. No physical Orange Pi boot, MI50 PCIe/KFD, HIP runtime,
parity or performance evidence is claimed.

### Updated next steps

1. Finish checking gfx906 lane #47408882865 and resolve any failure.
2. Run the local platform preflight above on the maintainer's x86-64 Linux
   build host. Correct missing prerequisites/resources without weakening
   the checks.
3. Run `bash image/build-platform-base.sh all` and retain the raw image,
   compressed image, manifest, checksums, split/reassembly digest, and Armbian
   build log in the external builder root.
4. Extend image composition to install Carbide gateway, pinned ARM64 engine,
   no-PyTorch Studio environment, service accounts/credentials and systemd
   hardening. Add the final rootfs audit and full component manifest.
5. Keep physical board boot, MI50 PCIe/driver/KFD and HIP parity/soak as
   separate qualification gates tied to the exact image SHA-256.
