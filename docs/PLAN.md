# Integration plan

Updated: 2026-12-02

This plan is the single ordering for the Carbide monorepo. Detailed source-
component plans remain in their submodules and are not copied here.

## Phase 0 — establish the integration repository

**Status: foundation committed.**

- Create a root `AGENTS.md` for cross-component policy.
- Record the component boundaries and source pins.
- Add MI50 platform and OmniCortex as pinned submodules.
- Record source PR state, build evidence, and hardware qualification limits.
- Create the integration architecture, progress, and handoff documents.

## Phase 1 — stabilize source inputs

**Status: in progress.**

1. Review the MI50 platform branch and open image-builder PR #3. Its PR head
   (`af3b4e1f57c5011fde5a749b05d52ebe06f8ebcb`) is currently non-mergeable
   against the PR's recorded base (`b8cd536d5e65f0159d983453c5119c2ceb3f7191`),
   while the platform default branch is at
   `52a37357d840fc19b8a9145d1bcde96322a4c88a`. Do not pin the PR branch until
   its base/conflicts and exact-head CI are resolved.
2. Review OmniCortex PR #12. Its head
   `c310dbcb5194d4208024ae04e85b53da75ee555b` has exact-head CI run
   `47003800221` successful. The PR remains open; the integration currently
   pins that tested head deliberately. Reconcile the pin after the PR merges
   or is revised.
3. Lock the Armbian framework, target release, kernel version, U-Boot source,
   ROCm build, Mesa, mx-llama.cpp, and Python requirements. Do not leave
   floating `latest` versions in a release manifest.
4. Resolve the image-build path by reviewing MI50 PR #3 or porting its changes
   as Carbide-owned image orchestration. Never merge a stale/conflicted PR
   solely to unblock integration.

## Phase 2 — define and implement Carbide serving

**Status: partial — the authenticated gateway front door is implemented; the
engine service and model/runtime policy remain open.**

Implemented in `server/`:
- Go standard-library gateway, loopback-only default, bearer-token validation,
  TLS required for non-loopback binds, and a loopback-only backend origin.
- Strict OpenAI route/method allowlist, JSON/body/concurrency limits,
  credential/header stripping, no-store response headers, and SSE flushing.
- Non-root systemd unit using `LoadCredential`; the gateway itself has no GPU
  device access.
- Local race tests, `go vet`, and static ARM64 cross-build pass.

Remaining:
1. Pin the exact engine repository/commit and verify CLI/API compatibility.
2. Add the separate non-root GPU engine service and model-directory confinement.
3. Add process health/readiness, restart/ordering and startup dependency checks.
4. Test gateway-to-engine compatibility and OmniCortex Studio integration.
5. Add the request/resource/process failure tests required by the engine contract
   and verify TLS remote-bind operation with a real certificate.

## Phase 3 — integrate OmniCortex into the image

**Status: planned.**

1. Start with the core/no-PyTorch dependency set from
   `workbench/omnicortex/requirements-core.txt`.
2. Lock all ARM64 target dependencies and their hashes. Do not install the
   unrestricted `requirements.txt` or training dependencies into the base
   serving image by accident.
3. Install a pinned read-only source snapshot under `/opt/carbide/omnicortex`
   and a dedicated target-rootfs virtual environment.
4. Package a separate Studio systemd unit, running as a non-root service
   identity, with its own bind/auth policy.
5. Configure Studio to point at Carbide's endpoint. Preserve separate
   inference and management ports, credentials, permissions, and logs.
6. Audit the final Resolute rootfs for Python/ELF dependencies, ownership,
   systemd syntax, startup ordering, and secret absence.

## Phase 4 — integrate RK3588 hardening safely

**Status: blocked pending a corrected U-Boot design.**

The supplied rowhammer patch has a valid archive checksum, but its RK3588
uMCTL register offsets and bitfields conflict with Rockchip RK3588 TRM Part 2.
Do not apply it or advertise 2x refresh until the corrected register set,
frequency-set behaviour, dynamic programming sequence, SPL timing, and
channel-detection logic are verified. See `docs/HARDENING-REVIEW.md`.

The other host-hardening mechanisms (KSM policy, hugepages, kernel command
line, sysctls, optional no-map guard overlay, and DDR DFS lock) must each be
reviewed independently for target memory size, performance, runtime impact,
and reversibility. The 16 GiB guard overlay remains opt-in and is not proof of
row-level isolation.

## Phase 5 — CI, release manifests, and qualification

**Status: planned.**

- Integrate fast host tests into Carbide's existing workflow.
- Run ARM64 build and dependency audits on an appropriate runner.
- Keep complete image builds manual/explicit if they require large disk or
  dedicated builders.
- Produce a manifest with exact source pins, toolchain/package versions,
  kernel/U-Boot/ROCm/engine versions, patch SHA-256 values, and image digest.
- Require physical board cold boots before promoting an image beyond an
  unqualified alpha candidate.
- Require MI50 PCIe/driver/KFD checks, HIP smoke/parity tests, inference soak,
  memory headroom, thermal checks, and security review before release.
