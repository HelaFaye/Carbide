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
2. OmniCortex pin: done 2026-12-07. PR #12 merged in a revised form, and the old pin
   `c310dbcb5194d4208024ae04e85b53da75ee555b` is no longer on any branch. The gitlink now points at OmniCortex `main`
   `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829`, which contains PR #12 and PR #38's OpenAI-compatible endpoint links
   (see `docs/PROGRESS.md`).
3. Lock the Armbian framework, target release, kernel version, U-Boot source,
   ROCm build, Mesa, mx-llama.cpp, and Python requirements. Do not leave
   floating `latest` versions in a release manifest.
4. Resolve the image-build path by reviewing MI50 PR #3 or porting its changes
   as Carbide-owned image orchestration. Never merge a stale/conflicted PR
   solely to unblock integration.

## Phase 2 — define and implement Carbide serving

**Status: partial — gateway, engine and Studio service templates, linked-host
credential handling, and service provisioning are implemented; the pinned
engine binary, ARM64 workbench environment and hardware qualification remain open.**

Implemented in `server/`:
- Go standard-library gateway, loopback-only default, client bearer-token
  validation, and TLS required for non-loopback binds.
- Private Unix-domain engine socket with an independent API key; gateway
  strips caller credentials and sensitive forwarded headers before replacing
  them with the engine credential.
- Strict OpenAI route/method allowlist, JSON/body/concurrency limits,
  no-store/CORS response filtering, and SSE flushing.
- Separate non-root gateway, GPU engine and OmniCortex Studio systemd
  templates; only the engine is granted the configured DRM/KFD device access.
- Studio uses an independent token and a generated linked-host configuration
  to access the gateway at loopback; it does not launch its own engine.
- Add sysusers.d/tmpfiles.d provisioning and regression coverage to ensure
  the gateway and Studio cannot access model files or the engine cache.
- GitHub CI run 47022397609 passed gateway race tests, `go vet`, linked-host
  credential tests, and the static ARM64 Linux cross-build on the previous head.

Remaining:
1. Complete the 217-commit MX fork-only review and choose/freeze the engine
   repository and exact commit (or select upstream plus reviewed gfx906 patches).
2. Build the exact ARM64 HIP engine and verify the CLI flags, model format, API
   routes, socket mode/ownership, credential handling, and no-TCP-listener rule.
3. Add model-directory confinement, model allowlist/hash checks, completion
   limits, engine timeouts and startup/readiness validation.
4. Test gateway-to-engine compatibility, API error handling, streaming cancel,
   restart behaviour, and OmniCortex Studio integration.
5. Verify remote gateway TLS operation and the systemd sandbox on the target.

## Phase 3 — integrate OmniCortex into the image

**Status: partial.** The source is pinned as a submodule and a separate
loopback-only Studio service plus linked-host credential adapter are committed;
the ARM64 Python environment and image packaging are not assembled.

1. Start with the core/no-PyTorch dependency set from
   `workbench/omnicortex/requirements-core.txt`.
2. Lock all ARM64 target dependencies and their hashes. Do not install the
   unrestricted `requirements.txt` or training dependencies into the base
   serving image by accident.
3. Install a pinned read-only source snapshot under `/opt/carbide/omnicortex`
   and a dedicated target-rootfs virtual environment.
4. Build a hash-locked ARM64 virtual environment from the core/no-PyTorch
   dependency set and install the pinned OmniCortex snapshot read-only.
5. Install sysusers/tmpfiles provisioning, the separate `carbide-studio`
   service, three protected credentials, and the linked-host configuration
   tool. Preserve separate inference/workbench ports, tokens, state directories,
   and logs.
6. Audit the final Resolute rootfs for Python/ELF dependencies, ownership,
   sysusers/tmpfiles results, systemd syntax, startup ordering, and secret absence.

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
