# Integration plan

Updated: 2026-12-16

## Golden integration branch — 2026-12-13

Carbide `main` is the sole integration destination, and the aggregate platform-image, diagnostics, service, launcher and Proxmox integration stack was merged in PR #3 at `6bb4408451ce7e2dd9e94fc317c5160000b04361`. The exact PR-head core workflow passed. Retain the MI50 source pin `6810a56500001575faf5e8deee8e5e76aedd1774`. OmniCortex pin update to `adf932704803756dd7126d66b8dcafc95187be29` merged in Carbide PR #5 at `da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`. The 88-commit upstream range passed OmniCortex's full exact-main workflow, and Carbide's PR-head and post-merge integration workflows passed.

The RKNPU candidate remains separate from the MI50 core image. Carbide has
added a local patch candidate for the pinned driver's zero-length MEM_SYNC
regression: valid empty ranges are no-ops only when flags are valid and
`offset <= object_size`; nonempty over-range requests remain `-EINVAL`.
The patch is applied only in the focused candidate workflow and module build,
not to the third-party repository or the production image. Exact-head
sanitizer/MODPOST CI is the next validation gate; the candidate remains
unapproved and hardware-unqualified. Image assembly, Orange Pi boot, and
physical MI50/KFD/HIP qualification remain outstanding.

This plan is the single ordering for the Carbide monorepo. Detailed source-
component plans remain in their submodules and are not copied here.

## Deployment profiles

### Default: standalone all-in-one

Standalone is the default Carbide product. The complete Studio/workbench,
control plane, local worker, authenticated inference gateway and selected
engine runtimes run on one machine. The browser can run on that same machine;
a different client or separate management machine is optional.

Keep trust boundaries separate despite co-location. Studio is not the engine,
the worker is not a privileged shell, and the inference gateway is not the
management API. Preserve separate users, tokens, model/cache paths, runtime
directories and device permissions. Keep local listeners on loopback by
default; optional remote clients use authenticated TLS or a trusted VPN.

The current `carbide-studio.service` template disables JIT and jobs and limits
workers. It is a restricted integration template, not the full standalone
product profile. The complete standalone profile must retain supported model
management, tracing, evaluation, orchestration and job features. High-risk
operations must be delegated to least-privilege workers with owner
authorization, path/resource limits, cancellation and audit records.

### Optional: Proxmox execution host

Proxmox VE is optional, especially useful when several GPU/NPU devices share a
physical server and should be isolated into separate LXC worker guests. Keep
the PVE host focused on virtualization, networking/storage and kernel drivers.
Do not install the full Carbide workbench or general orchestration stack into
every worker or the privileged PVE host OS.

Each execution guest should contain only its worker agent, selected backend
runtime(s), Carbide gateway, read-only model access, private cache and the
device nodes/libraries needed by its assigned hardware. Keep Studio/control
outside worker guests. A separate management guest may run on the same
physical Proxmox machine, or the control plane may live on another machine.
Neither requires a dedicated remote controller.

The source-built PVE manager/dashboard and console/mobile UI packages belong
only to this optional Proxmox host profile. They are not Carbide Studio and
not dependencies of the standalone default. Carbide may integrate PVE
lifecycle management through a separate least-privilege PVE API credential
and link to/use the official PVE UI. Never add PVE administration to the
OpenAI-compatible inference gateway.

## Heterogeneous accelerator backends

Model hardware by actual backend capability, not by a generic GPU flag.
The AMD MI50, RK3588 Mali GPU, RK3588 NPU and RK3588 CPU are distinct
resources; do not combine their memory into one pool.

| Resource | Backend family | Intended use |
| --- | --- | --- |
| AMD MI50 / gfx906 | ROCm/HIP with a reviewed gfx906 engine; Vulkan/RADV separately qualified | Main high-memory inference and suitable GPU compute |
| RK3588 NPU | Rockchip RKNPU driver with RKLLM, or reviewed RKNPU2 llama.cpp backend | Small/medium converted LLMs and operations proven on NPU |
| RK3588 NPU (research option) | Mainline Rocket with a Carbide-owned compiler and scheduler (see below) | Open-source, mainline-only path; no workload qualified yet |
| RK3588 Mali GPU | Mesa graphics/Vulkan/OpenCL as provided by the actual stack | Display/graphics; compute only after workload-specific measurement |
| RK3588 CPU | Native CPU backend | Control services, orchestration, fallback and suitable CPU workloads |

Rockchip RKLLM converts supported Hugging Face models on a suitable build
workstation into target-specific `.rkllm` artifacts, then runs them on the
board through the RKLLM C/C++ runtime. It does not directly load ordinary
GGUFs. The inspected Rockchip source reference is
`airockchip/rknn-llm@f7390530443bf84f0394255a449d7cbe81e69d1c` (v1.3.1);
it is not yet an approved Carbide production pin.

The community `Mojo24x7/rk-llama.cpp` RKNPU2 branch was inspected at
`712f4de2de8e75f0ce2193779144bee1a4e35447` (2026-07-30). It is based on
llama.cpp `f5b9bd39b56c7a7839a9795a100b6a00b84ac961` (2026-07-29); current
upstream is `489b7443e8611f256bef3bdd0d3344ec4510060` (2026-12-05), 2,837
commits beyond that base. The fork is 16 commits beyond its base, and its
lineage document has stale commit-count/branch-name claims. It remains a
promising GGUF route, but must not be transplanted wholesale.

The source review found proprietary/confidential Rockchip notices in the
vendored RKNN headers, including the matmul API required by this backend, plus
an unprovenanced 7.7 MB `librknnrt.so`. The official RKNN SDK is governed by
a separate Rockchip agreement; the fork's MIT license does not establish
redistribution rights for vendor headers or runtime binaries. Treat vendor
SDK rights and runtime provenance as hard gates. The next steps are physical
driver/runtime inventory, SDK license review, then an isolated backend-specific
port/reconciliation and operator telemetry design. Keep vendor files out of
Carbide unless their exact use and redistribution rights are established.
Its own `AGENTS.md` prohibits autonomous agent contributions; Carbide's
evaluation remains read-only.

That project's older Mali OpenCL path measured 22-32x slower than CPU on its
tested ROCK 5B+ setup and was not carried to its current RKNPU2 branch. This
does not make the Mali GPU useless for graphics/display, nor establish a
universal result for every Mali workload; it does mean LLM compute should not
be assumed beneficial without local evidence.

Every backend requires independent device/driver/runtime discovery, supported
model formats and operators, model artifact hashes, actual device-use
telemetry, output correctness and measured performance. Report full
acceleration, partial offload and CPU fallback distinctly. Never silently
convert model formats or quantization. Discover actual device nodes on the
target; do not assume an RKNPU node name from documentation alone.

### RKNPU driver ownership gate

The Orange Pi 5 Plus RK3588 device tree exposes three NPU core nodes with
`rockchip,rk3588-rknn-core`. The external vendor RKNPU candidate and mainline
Rocket both match this compatible, while the pinned Armbian current config
builds Rocket as a module. A target image choosing one stack must ensure the
other does not bind the same nodes. Before runtime qualification, require
one exclusive owner across all three cores with:

```bash
python3 scripts/probe-rk3588-npu.py \
  --require-driver-owner rknpu --expect-device-count 3
```

This is a read-only post-boot binding assertion. It does not load modules or
change the system. Image configuration must separately disable/blacklist
the competing driver and then verify the actual driver symlinks.

### Research option: own compiler and scheduler on mainline Rocket (planned, 2026-12-22)

An additional NPU path, alongside the vendor RKNPU route, not instead of it. Status: **planned**. Nothing is implemented or measured yet.

**Why:**
- it runs on a mainline kernel driver (Rocket, `drivers/accel/rocket`, `CONFIG_DRM_ACCEL_ROCKET=m` in the pinned Armbian config);
- it needs no out-of-tree module;
- it needs no proprietary `librknnrt`/`librkllmrt`, which avoids their redistribution limits (see `docs/NPU-REVIEW.md`).

**What exists today:**
- **Rocket's interface** has four ioctls: `CREATE_BO`, `SUBMIT`, `PREP_BO`, `FINI_BO` (`include/uapi/drm/rocket_accel.h`). It is not the `rknpu` interface, so none of the vendor runtimes or the RKNPU2 llama.cpp backend can use it.
- **Reference userspace:** Mesa Teflon (a TensorFlow Lite external delegate). Its documented RK3588 workloads are CNNs such as MobileNet and SSDLite. No transformer or LLM support is documented. Use Mesa's Rocket driver as the reference for building the NPU's job buffers. Record the exact Mesa revision and licence before copying or deriving anything.

**Work, in order:**
1. **Source study:** pin the Rocket kernel source (matching the image kernel) and a Mesa revision. Document job submission, buffer-object lifetime, cache maintenance (`PREP_BO`/`FINI_BO`) and multi-core use from that source. Label facts taken from source separately from hypotheses.
2. **Rocket-only boot profile:** test-only and reversible, the mirror image of step 0b in `docs/HARDWARE-TESTS.md`. Rocket must own all three cores (`probe-rk3588-npu.py --require-driver-owner rocket --expect-device-count 3`), and `rknpu` must not be loaded. The two paths never run in the same boot.
3. **First operator:** one INT8 matrix multiply submitted through Rocket. Check it bit-exactly against a CPU reference, reusing the shapes and thresholds of the existing MatMul conformance harness (`scripts/research/littlebit_rknpu/`).
4. **Scheduler:** split work across the three cores, overlap transfers, and enforce cache maintenance. Add a Rocket-only fault/timeout test.
5. **Transformer pieces:** MatMul-heavy layers first, then attention or other parts only where the hardware supports them; everything else falls back to the CPU. Count operations offloaded, CPU fallbacks and errors explicitly.
6. **Integration:** an engine backend behind the same gateway and device-permission model as the other backends.

**Gates:** the same as every NPU path (`docs/NPU-REVIEW.md`, "Qualification gates"): output correctness against a corpus, proof of real NPU activity, latency, throughput, memory and thermal measurements, and repeated load and restart. Rocket enumerating or binding is not evidence of correctness or performance.

**Not established:** whether the RK3588 NPU's operator set and memory model can run LLM layers efficiently through Rocket at all.

## Phase 0 — establish the integration repository

**Status: foundation committed.**

- Create a root `AGENTS.md` for cross-component policy.
- Record the component boundaries and source pins.
- Add MI50 platform and OmniCortex as pinned submodules.
- Record source PR state, build evidence, and hardware qualification limits.
- Create the integration architecture, progress, and handoff documents.

## Phase 1 — stabilize source inputs

**Status: in progress.**

1. The earlier MI50 image-builder PR #3 was stale and non-mergeable because it
   was based on an older platform commit. Its replacement, [PR #5](https://github.com/HelaFaye/mi50-arm/pull/5),
   is based on current platform tip `52a37357d840fc19b8a9145d1bcde96322a4c88a`.
   The Carbide integration branch now pins builder commit
   `5e3a328d34dfed43a975381967cc2d2a59d57e16` after exact-head source and
   gfx906 compile CI passed. Do not float this pin to a future branch head.
2. OmniCortex PR #12 merged on 2026-12-04. The integration deliberately
   retains the tested pin `c310dbcb5194d4208024ae04e85b53da75ee555b` until
   a stable upstream release or a concrete Carbide compatibility requirement
   justifies a reviewed immutable revision update.
3. Lock the Armbian framework, target release, kernel version, U-Boot source,
   ROCm build, Mesa, mx-llama.cpp, and Python requirements. Do not leave
   floating `latest` versions in a release manifest.
4. The platform base-image build path is available through Carbide's
   `image/build-platform-base.sh` adapter. The full image build still needs to
   be run on a suitably provisioned x86-64 host; do not treat the CI compile
   checks as a produced image.

## Phase 2 — define and implement Carbide serving

**Status: partial — gateway, engine and restricted Studio integration templates,
linked-host credential handling and service provisioning exist. The complete
standalone default profile, worker capability service, locked target runtimes,
engine binary and hardware qualification remain open.**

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
- The current Studio unit is explicitly a restricted integration template
  (`--no-jit`, `--no-jobs`, one worker), not the complete standalone product
  profile. The default product must preserve supported workbench features
  with separate worker/job authorization and sandboxing.
- Add sysusers.d/tmpfiles.d provisioning and regression coverage to ensure
  the gateway and Studio cannot access model files or the engine cache.
- Main CI run [47023158723](https://github.com/HelaFaye/Carbide/actions/runs/47023158723)
  passed gateway race tests, `go vet`, linked-host credential tests,
  systemd provisioning tests, and the static ARM64 Linux cross-build.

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

**Status: partial.** OmniCortex is a pinned submodule and the restricted
loopback-only Studio service plus linked-host credential adapter are committed.
The hash-locked ARM64 Python environment and full standalone service profile
are not assembled. This phase packages Studio for the standalone default;
the optional Proxmox worker profile intentionally omits Studio.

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

**Status: in progress — deterministic source tests and exact-head CI are integrated; local image assembly and physical qualification remain pending.**

- The pinned-source pre-assembly test gate is implemented in `scripts/test-next-build.sh` and enforced by the canonical `scripts/build-local.sh` `image`/`build` modes.
- Gateway, source-policy, service/device-policy, NPU discovery/telemetry, Proxmox planning, launcher regressions and ARM64 cross-build pass on the current exact head.
- MI50 exact-head standard and gfx906 compile CI pass; the self-hosted MI50 job is skipped.
- Keep full image assembly explicit on the maintainer's local high-capacity host. Retain the current ROCm prefix only when the builder validates its exact manifest inputs.
- Produce a manifest with exact source pins, toolchain/package versions, kernel/U-Boot/ROCm/engine versions, patch SHA-256 values, and final image digest.
- Require physical Orange Pi boots, MI50 PCIe/driver/KFD checks, HIP smoke/parity tests, inference soak, memory headroom, thermal checks, and security review before release.

The independent RKNPU candidate's Linux 6.18 module build now passes MODPOST with zero warnings, but its offline MEM_SYNC regression still fails cases 14–16. Track that separately in [Carbide issue #4](https://github.com/HelaFaye/Carbide/issues/4); the RKNPU candidate is not in the current MI50 core-image payload.

## Update — 2026-12-04

The source-pin policy is now release-driven: stable upstream releases are
checked daily, and eligible release commits are proposed as immutable
submodule gitlink updates in a review PR. Drafts/prereleases are excluded;
divergent histories and apparent downgrades are not applied automatically.
At this review point neither pinned source repository publishes a stable
GitHub Release, so no release-driven pin update was applied. The MI50 platform
pin was separately advanced to the reviewed builder feature commit from PR #5.

The MI50 platform image-builder PR #3 was based on a stale source tip and
could not be merged. Its replacement PR #5,
[Build the Resolute MI50 core image locally](https://github.com/HelaFaye/mi50-arm/pull/5),
ports its local-first Docker/Armbian builder onto current platform head
`52a37357d840fc19b8a9145d1bcde96322a4c88a`. Exact-head source and gfx906
compile CI passed; Carbide pins its builder commit
`5e3a328d34dfed43a975381967cc2d2a59d57e16` on this integration branch. The resulting alpha is a
platform base image only; it does not yet package Carbide's gateway, inference
engine, or OmniCortex Studio.

The build host requirements are at least 24 GiB RAM, 120 GiB free persistent
workspace storage, Docker with at least 50 GiB free data-root storage when on
a separate filesystem, and the pinned ARM64/gfx906 cross-build prerequisites.
The full image has not been built or audited yet. Physical board and GPU
qualification remain separate gates.

## 2026-12-04 image build path decision

The Carbide integration branch now pins MI50 platform commit
`5e3a328d34dfed43a975381967cc2d2a59d57e16`, from MI50 platform PR #5, now ready for review.
This is a deliberate immutable feature pin for the image builder, not a
floating branch update or a stable-release pin change. The exact-head platform
CI run `47408882866` passed its source checks, ARM64 Resolute customizer and
Linux 6.18 AMDGPU TTM object compile. The separate gfx906 compile lane `47408882865` passed; the full self-hosted
MI50 ROCm job was skipped.

The root integration now exposes `image/build-platform-base.sh`, a thin
adapter into the pinned platform builder. Use its `all --check-only` mode
before starting the cross-build and Armbian image assembly. This only produces
a MI50/Resolute platform base; Carbide gateway, MX engine and OmniCortex Studio
packaging remain unimplemented in the image rootfs.


## 2026-12-04 — external local platform checkout

The platform builder adapter can now use either the pinned
`platform/mi50-arm` submodule or a separate local MI50 checkout selected by
`--platform-source DIR` / `MI50_PLATFORM_SOURCE_DIR`. Both are required to
match the immutable platform gitlink in the current Carbide commit. The
requested MI50 branch tip and the existing gitlink both resolve to
`5e3a328d34dfed43a975381967cc2d2a59d57e16`, so the pin itself was already
current and was intentionally not rewritten. The adapter regression tests are wired into the existing CI workflow.
Exact-head Carbide CI run [47426980019](https://github.com/HelaFaye/Carbide/actions/runs/47426980019)
passed on commit `6fe115578931b20469072b8c8f01bb65407e0a48`, including the
external-checkout adapter tests and static ARM64 gateway build. The actual
ROCm prefix and image build still require the maintainer's local x86-64 host.


## Phase 6 — optional Proxmox VE ARM64 source-built host stack

This is an optional deployment profile, not the default Carbide installation.
The standalone product must remain usable without installing Proxmox VE. The
PVE host/dashboard packages belong only to the Proxmox host profile; keep
Studio/control services in a separate management placement and GPU/NPU worker
guests minimal.


**Status: source inventory, safe clone tooling, signed binary-package inventory
and conservative dependency closure are implemented and passed exact-head CI
(run 47486792519); local upstream clones and package builds are not yet
performed.** Armbian remains the image builder,
board integration and host-kernel owner. The selected Proxmox package set is
to be built as ARM64 Debian packages and installed into the Armbian rootfs; do
not switch to a Proxmox ISO installer or replace the Armbian kernel.

The initial target candidate is Armbian Debian 13 Trixie because Armbian's
documented Proxmox VE 9 integration targets Trixie. This is not yet an approved
base-image change: the current MI50 image is Ubuntu Resolute and ROCm/HIP
compatibility with Trixie must be tested first.

See [PROXMOX-SOURCES.md](PROXMOX-SOURCES.md) and
[config/proxmox-source-repository-map.json](../config/proxmox-source-repository-map.json)
for the 50 current upstream checkouts (32 GitHub candidates plus 18 canonical
Proxmox Git-service repositories), 49 Debian Source-to-Git mappings, 49 exact
signed-version/changelog-commit matches, and six unresolved selected-profile
Source names, with discovery SHAs, exclusions and remaining provenance gaps.

Ordered work:
1. Run `scripts/inventory-proxmox-package-index.py` with the installed Proxmox
   archive keyring. It verifies the signed Trixie InRelease and ARM64
   Packages.gz checksum, records binary package/source package versions and
   source-map provenance, and produces a conservative dependency closure
   seeded by `pve-manager`, `pve-container`, and `qemu-server`. It expands
   all available alternatives and virtual Provides within the component, but
   is not an APT solver: version/architecture restrictions and Multi-Arch
   semantics are retained but not evaluated. The public no-subscription repo
   is a binary index; do not expect a Proxmox Sources.gz from it.
2. Clone the 39 source checkouts (32 GitHub candidates plus seven official
   Proxmox Git-service sources) directly into a separate large-volume workspace
   using `scripts/clone-proxmox-sources.py`. Preserve
   full history, leave upstream as `origin`, and retain the generated
   `proxmox-source-manifest.json` with exact fetched commit SHAs. Do not put
   the checkouts inside Carbide or turn them into git submodules.
3. Close the source package inventory: map every selected binary Source
   package/version to its authoritative VCS URL, matching changelog version,
   tag and exact commit. Resolve source packages not mirrored in the public
   Proxmox GitHub organization.
4. Select a mutually compatible source snapshot from the authenticated Trixie
   package set. The 2026-12-04 index contains `pve-manager 9.3.1` and
   `proxmox-ve 9.3.0`; the earlier PVE 9.2-only target description is stale.
   Do not combine independent latest branch heads as though they were a release. Convert the
   reviewed source set and Debian build dependencies into immutable pins.
5. Build .deb packages in isolated Trixie build roots, using cross-compilation
   only when the package's Debian rules support it; generate a local signed
   ARM64 APT repository with source/build provenance.
6. Retain the Armbian kernel/DT/U-Boot and qualify KVM, LXC, networking,
   firewall, storage, web UI and reboot behaviour on the Orange Pi 5 Plus.
7. Validate MI50 ROCm/HIP compatibility on Trixie before changing the existing
   Resolute platform baseline.
8. Install the same PVE source-built package set in both server and KDE Plasma
   image profiles, keeping desktop packages out of the headless server.


No GitHub forks are required. Existing source checkouts are reused only when
their origin matches the expected Proxmox upstream; the helper does not fetch
or modify them. `pve-qemu` is cloned with its nested `mirror_qemu` submodule.
The clone list deliberately excludes the stale public GitHub `proxmox-backup`
mirror and instead uses the canonical Git-service URL. The `pve-xtermjs`
checkout contains both `xterm.js/` and `termproxy/`; `proxmox-perl-rs`
contains `common/pkg/` and `pve-rs/`. Exact changelog commits are recorded for
all three Git-service-only package families; no exact tag points to those
three commits, so retain immutable commit SHAs and the changelog evidence.


## 2026-12-04 — live Proxmox Trixie source-version reconciliation

The separate live snapshot workflow
[47487470891](https://github.com/HelaFaye/Carbide/actions/runs/47487470891)
passed keyring authentication, InRelease signature verification, Packages.gz
digest/size verification and artifact retention. It captured the official
Trixie `pve-no-subscription` ARM64 component at Release date
`Fri, 04 Dec 2026 01:29:30 +0000`. Its metadata is
`Suite: stable`, `Codename: trixie`; the suite alias is not a different
distribution. The retained artifact (ID `15918946856`) contains 799
ARM64/architecture-independent binary records, 290 source-package/version
pairs and 80 distinct source package names.

Verified index hashes:
- InRelease: `435359365fb8eb22d94226c1d30157ab93a0ddc5b546554994eb35aed561e3a9`
- Packages.gz: `152d478ad657dbef9eb9b61bc6764c513800681768f5eec09fe57747e9bbf667`

The source map now covers 49 package names; all 49 have the highest source
version from this index, the exact immutable Git commit whose Debian
changelog begins with that source/version, and the matching changelog path
and line. The no-Recommends APT install plan selects 52 distinct Proxmox
Source names: 46 are mapped and all 46 have exact matching commits. Six
selected Source names remain unmapped pending Debian Vcs/packaging review.
The canonical matches include `novnc-pve 1.7.0-3`,
`proxmox-mini-journalreader 1.7`, and `rust-proxmox-backup 4.2.14-1`; none
has an exact tag pointing to its matched commit. The snapshot's highest
versions include `pve-manager 9.3.1` and `proxmox-ve 9.3.0`, invalidating
the old 9.2-only target assumption.

The index generator now accepts the moving `stable` suite when
`Codename: trixie` is explicit. Regression tests cover that alias and
incomplete/mismatched version evidence. The clone helper now records the
signed-index-aligned xterm.js version `6.0.0-3` and its exact version commit;
the mirror head has already advanced to `6.0.0-4`, so a default-branch clone
must not be mistaken for the signed package revision.

Current closure remains conservative (324 binary package/version nodes), not
an APT solver result. A separate successful APT simulation now resolves the
three guest-management roots with and without Recommends. The no-Recommends
plan selects 531 binaries (89 from Proxmox); the default-Recommends plan
selects 836 (124 from Proxmox) and pulls the Proxmox kernel family. Use the
no-Recommends plan as the Armbian-kernel candidate; do not apply the default
Recommends plan unchanged. No local 48-repository source workspace, PVE .deb build,
Trixie image, or Orange Pi/MI50 hardware qualification has been completed.
The 49 changelog-version commits are exact source-version evidence, not yet
approved build pins. The first exact-tag audit covered 40 commits and found no
tags resolving directly to them; a subsequent candidate probe found one exact
AppArmor tag (`proxmox/4.1.1-pmx1`). Run a full 49-entry tag audit against the
current map. Ancestry and full source-diff review remain required. The APT
install simulation does not solve source Build-Depends, and package tests,
source build guidance and architecture review remain gates.


## Current source mapping and APT profile (2026-12-05)

The current upstream clone plan is 50 checkouts: 32 GitHub repositories and
18 canonical Proxmox Git-service repositories, including the build-only
`proxmox-biome` and `proxmox-wasm-builder` repositories. In addition to pve-xtermjs,
novnc-pve, proxmox-mini-journalreader, corosync-pve, kronosnet,
proxmox-perl-rs and proxmox-backup, the expanded set includes apparmor,
fonts-font-logos, ifupdown2, extjs, libjs-qrcodejs, proxmox-acme,
librados2-perl, lxcfs and smartmontools. All nine new sources have exact
signed-index version/changelog commit evidence. AppArmor has an exact version
tag; the other eight new commits have no exact tag at the commit. For
proxmox-backup the public GitHub mirror is stale, so the clone plan uses the
canonical Git-service URL and retains its immutable commit SHA.

The source map contains 49 entries, all with exact changelog version/commit
evidence. The no-Recommends APT plan selects 52 distinct Proxmox source-package
names; 46 now have mappings and exact commit matches. Six remain unresolved:
libcrypt-openssl-rsa-perl, libtpms, lvm2,
proxmox-enterprise-support-keyring, rrdtool and swtpm. Classify them using
Debian Vcs and packaging metadata before deciding whether to source-build or
consume signed binary packages.

APT resolved the selected ARM64 packages from Debian Trixie main/contrib/
non-free-firmware, Trixie updates, Trixie security, and the authenticated
Proxmox no-subscription component. The no-Recommends install plan contains
531 binary packages, 89 from Proxmox. The default-Recommends plan contains
836 binary packages, including 124 from Proxmox and the Proxmox host-kernel
family. Because Carbide retains the Armbian kernel, the default-Recommends
plan is diagnostic only; the no-Recommends plan is the candidate profile.
The retained plans are simulations, not package installs and not source
Build-Depends solves.


### Canonical Git-service source matches

The workflow found the signed-version changelog headers at these canonical
Proxmox commits:
- `novnc-pve 1.7.0-3`: `25ef2ee4a26e6aa2c1c91e7b644c7297cc17894a`
- `proxmox-mini-journalreader 1.7`: `a5dca1a3044226df598b24aaec73f3fc707f4302`
- `rust-proxmox-backup 4.2.14-1`: `b6aa2aa4f45c9bc5aa25b5239604e258bf0ab4cb`

The complete tag audit checked all 49 mapped source commits across 46 unique
Git remotes. All lookups succeeded. Exactly one tag resolves to the changelog-
version commit: AppArmor `proxmox/4.1.1-pmx1`; the other 48 commits have no
tag resolving exactly to them. The Proxmox Backup remote advertised 77 tags,
none at the selected `4.2.14-1` commit. Exact tag-to-commit absence does not
imply that a commit has no tagged ancestor.
 
The latest successful APT/tag-audit snapshot is workflow run
[47492933490](https://github.com/HelaFaye/Carbide/actions/runs/47492933490),
artifact `15921676782`, SHA-256
`4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`.
Its APT source-map digest is
`36d0b915fe37321b0f550908055b46b84953a8627309587c4b41f3e84d16811f`.

The source map now has 49 entries with 49 exact changelog commit matches. Of
the 52 Proxmox source names selected by the no-Recommends APT simulation, 46
are mapped and all 46 have exact commits; the other six remain unresolved
pending Debian Vcs/packaging and licensing classification. This closes source
version-to-commit matching for the mapped install-profile sources, not source
diff review, build-Depends resolution, package builds or hardware qualification.


## 2026-12-05 — source-build requirement for the Proxmox package set

The selected ARM64 Trixie Proxmox package set is now a source-build deliverable, not a plan to install Proxmox's prebuilt `.deb` files. The no-Recommends APT simulation selects 531 binaries overall, 89 from the Proxmox component, and 52 Proxmox Source package/version pairs. Build every one of those 52 source packages from reviewed source. Debian Trixie base dependencies may be consumed as authenticated binary packages; do not use this exception to substitute Proxmox binaries.

The new `scripts/plan-proxmox-source-builds.py` validates the signed package-index evidence, the APT resolver result, the source-map digest and the selected source versions, then emits a retained source-build plan from the no-Recommends profile. It currently records 46 selected sources with exact changelog-version Git commits and six unresolved source origins. It does not promote the 46 to approved build pins and does not claim any package build has run.

Next sequence:
1. Resolve the six source origins and exact packaging revisions; do not invent repository URLs or accept nearby Debian versions as exact source evidence.
2. Review all 52 sources at their candidate revisions: complete source diff, ancestry/tags, licenses, nested submodules, Debian packaging and architecture constraints.
3. Identify the package-specific build entry point and output package set for every source. The Proxmox source projects use different `make dsc`, `make deb`, build-directory and per-crate flows.
4. Resolve each source's Build-Depends in isolated Debian Trixie environments and generate the real source-build dependency DAG, including any PVE build dependencies outside the 52 runtime-selected sources.
5. Build ARM64 packages in dependency order using native ARM64 or validated emulation/cross-build paths; retain `.dsc`, source archives, `.buildinfo`, `.changes`, logs and hashes.
6. Verify every output package's name/version/architecture, ELF machine type and file contents; publish only the reviewed builds to Carbide's local APT repository and install those artifacts into the target rootfs.

The six currently unresolved selected sources are `libcrypt-openssl-rsa-perl 0.35-1.1`, `libtpms 0.10.2+pve1`, `lvm2 2.03.31-2+pmx1`, `proxmox-enterprise-support-keyring 1.1`, `rrdtool 1.7.2-4.2+pve5`, and `swtpm 0.10.2+pve3`. Their candidate-probe results are recorded in `docs/PROXMOX-SOURCES.md`; the RRDtool broad history scan timed out and must not be represented as a negative match.

No Proxmox source build has been performed. No package is ready to install into the image until the complete source set, build-dependency DAG and ARM64 package outputs pass the above gates. Physical RK3588/MI50 qualification remains later and independent.


## 2026-12-05 — Build-Depends inventory and provenance gate

Exact-head Carbide CI run [47513313680](https://github.com/HelaFaye/Carbide/actions/runs/47513313680) passed on code head `5b3729a561217a2410474dfd7be8c3ef4ed1b949`, including the new exact-revision Build-Depends inventory tests and source-hint/provenance tests. The signed package snapshot [47513108788](https://github.com/HelaFaye/Carbide/actions/runs/47513108788) also passed and retained artifact `15930270437`.

The latest source-only plan remains 52 selected Proxmox source package/version entries, 89 Proxmox binary package outputs, 46 exact source-version commits across 44 upstream repositories, and six unresolved source origins. The `proxmox-enterprise-support-keyring 1.1` binary documents a canonical Git-service URL and commit, but both git:// and HTTPS transports failed in CI; it remains unresolved and must not be substituted with the repository binary.

A new read-only tool, `scripts/inventory-proxmox-build-depends.py`, is tested and available after the 48-repository full-history source workspace has been cloned. It checks each mapped selected source against its canonical origin, exact commit object, clean checkout, Debian changelog and Source field, then inventories Build-Depends fields, alternatives/profile restrictions, preliminary selected-PVE-source edges, metadata hashes/previews and source submodules. It does not fetch, modify or build sources. The runtime APT plan is explicitly not a source-build closure.

The first 22 manually inspected exact-revision Debian control files demonstrate the additional graph complexity: PVE library build dependencies, Rust/wasm crate dependencies, documentation toolchains, EDK2 cross-compilers and upstream-specific source build conventions. These checks are useful examples, not a full 52-source Build-Depends audit.

### Remaining sequence

1. Clone the 50 upstream candidates to the maintainer's external large-volume workspace; preserve full histories, canonical origins, tags, gitlinks and the generated clone manifest.
2. Run `scripts/inventory-proxmox-build-depends.py` using the retained source-build plan from snapshot artifact `15930270437`. Review its output for all mapped sources; resolve any missing or mismatched repositories/commits.
3. Resolve the six missing exact source revisions. In particular, the keyring package's embedded commit is currently inaccessible using both published Git transports. Recover authoritative source from Proxmox or another verifiable source archive; do not invent a URL or fall back to the binary.
4. Complete full diff, tag/ancestry, licensing, submodule and source-specific packaging review for all 52 selected sources. Confirm the PVE source deltas documented in `docs/PROXMOX-SOURCES.md`.
5. Solve Build-Depends/Build-Conflicts for each source in isolated Debian Trixie roots and compute a real source-build DAG, including source packages and build tools not present in the runtime APT install plan.
6. Build the source packages in dependency order for ARM64, using native ARM64 builders or package-validated emulation/cross-builds. Preserve .dsc, orig/debian archives, .buildinfo, .changes, hashes, logs and toolchain manifests. Audit package names, exact versions, architecture, ELF machine and payloads.
7. Publish only those outputs to a signed/versioned local APT repository, then integrate them into the Armbian-derived rootfs and run the full image audit.

**Still not done:** no Proxmox source .deb has been built, no external source workspace has been cloned in this environment, the complete Build-Depends graph does not yet exist, and no Trixie image or physical RK3588/MI50 qualification has been completed.


## 2026-12-05 — explicit Proxmox dashboard compilation

The package build must produce the Proxmox management web UI as well as its server/runtime dependencies. Dashboard work is split into three explicit targets in `config/proxmox-dashboard-build-plan.json`:

1. **Classic ExtJS web dashboard** — `pve-manager`, `proxmox-widget-toolkit`, `pve-docs` / `pve-doc-generator`, `proxmox-i18n` / `pve-i18n`, ExtJS, QR-code and logo assets, noVNC, xterm.js, and the termproxy companion.
2. **Browser console backends** — `spiceterm` and `vncterm`, plus the xterm.js/termproxy and noVNC pieces above. These are runtime console components rather than JavaScript compilation outputs.
3. **Mobile PVE web UI** — `pve-yew-mobile-gui` and `pve-yew-mobile-i18n`; compile the Rust/Yew application to WebAssembly, bundle its JavaScript with esbuild, and generate its CSS.

The exact source versions and commits are recorded in the dashboard plan and tested against the signed Proxmox source map. The classic build ordering is:
- `proxmox-widget-toolkit` before `pve-docs`, because the documentation source build depends on `proxmox-widget-toolkit-dev`;
- `pve-docs` before `pve-manager`, because `pve-manager` needs `pve-doc-generator` / `asciidoc-pve`;
- `proxmox-widget-toolkit` before `pve-manager`, because the `www/manager6` asset generation consumes its installed `proxmoxlib.js`.

The actual classic dashboard JS is emitted by `pve-manager/www/manager6/Makefile` during the package's install phase. It generates `OnlineHelpInfo.js` from the docs helper and toolkit library and concatenates it with the manager JS source list into `/usr/share/pve-manager/js/pvemanagerlib.js`. The no-op `www/Makefile all` target is not a dashboard build result; the final `.deb` asset must be checked.

The mobile UI is deliberately a separate artifact. Its exact package source Build-Depends add a Rust/wasm toolchain, `proxmox-wasm-builder`, `rust-llvm`, esbuild, rust-grass and Proxmox crate development packages. The 52 runtime-selected source set does not automatically close this extra build-only dependency graph.

The exact `proxmox-i18n 3.12.1` commit contains nine submodule gitlinks. The dashboard build plan records all nine paths and exact commit SHAs; the external clone helper now recursively clones and validates the `proxmox-i18n` submodules as well as the nested QEMU source. Relative `.gitmodules` URLs are recorded verbatim and must resolve against the exact clone origin; the cloned origin and each submodule remote/commit are captured in the workspace manifest.

After ARM64 source package builds, use `scripts/audit-proxmox-dashboard-debs.py` to verify exact package name/version/architecture, generated JS/WASM/CSS/help assets, and output hashes for the classic dashboard, console backends and mobile UI. The build `.dsc`, `.buildinfo`, `.changes`, source archives, toolchain manifest and logs remain mandatory separate provenance. No dashboard package has been compiled yet; source closure and actual builds remain open.


## 2026-12-05 — exact package-revision build worktrees

The root source workspace is for full-history inspection only. Building from a repository's default branch, or using the default branch's initialized submodules, would risk compiling source different from the authenticated package version.

`scripts/prepare-proxmox-build-worktrees.py` now creates a separate detached worktree for every mapped source package/version at the exact commit identified by the authenticated source plan. It checks origin, clean inspection checkout, commit availability, changelog header, Debian Source identity and package subdirectory. It then initializes and verifies the recursive gitlinks at that selected commit. It never checks out, resets or edits the inspection clone. Existing build worktrees are accepted only when they are linked to the expected clone and already at the exact selected commit.

Sequence after the retained source-build-plan artifact is available:
1. Clone the 50 root candidate repositories into an external full-history inspection workspace.
2. Run `scripts/prepare-proxmox-build-worktrees.py` into a separate external build-worktree workspace. Review the generated manifest; all 46 mapped source candidates should have exact detached worktrees, while six unresolved candidates remain blockers. Some exact source commits/submodule URLs may still fail to fetch and must remain failed, not be replaced with a default-branch snapshot.
3. Run the read-only Build-Depends inventory over the exact package commits in the inspection clones.
4. Use the selected detached worktrees, including their exact recursive submodules, as build inputs when solving the complete Build-Depends graph and invoking each repository's source-specific `make dsc` / `make deb` packaging targets.

This is source preparation only; no PVE .deb has been built. Dashboard classic/mobile targets remain separately tracked in `config/proxmox-dashboard-build-plan.json` and must use the exact pve-manager, PWT, pve-docs, i18n, terminal/VNC and Rust/WASM source worktrees, not default branch checkouts.


## 2026-12-05 — dashboard runtime/build boundary correction

The dashboard build plan is now explicit about the distinction between build
prerequisites and target runtime packages. The exact upstream
`proxmox-widget-toolkit` control file describes
`proxmox-widget-toolkit-dev` as development utilities; `pve-docs` declares
it in Build-Depends, while `pve-manager` depends on the runtime
`proxmox-widget-toolkit` package. Likewise, `pve-doc-generator` is a build
helper used to generate `OnlineHelpInfo.js` during pve-manager packaging; the
generated help index is shipped in `pve-manager`. Neither helper should be
installed in the final PVE runtime image by default. Keep their source-built
.deb outputs for the isolated build environment and mark them
`image_install: false` in the dashboard artifact plan. Regression tests must
preserve this boundary.

Next dashboard gate: resolve and pin the exact source revisions for the two
Proxmox-owned mobile build tools (`proxmox-biome` and
`proxmox-wasm-builder`) from authenticated Proxmox devel source metadata,
then include them and their own Build-Depends in the source build DAG. Do not
use their devel binary packages as build inputs. The package artifact auditor
remains a post-build check; no dashboard .deb has been built yet.


## 2026-12-05 — close dashboard build recipes and toolchain source inputs

The dashboard plan now records source-specific build commands and **all** main binary outputs from multi-package sources, while separately marking which outputs are installed in the PVE image.

- `proxmox-widget-toolkit`: `make deb` — emits `proxmox-widget-toolkit` and `proxmox-widget-toolkit-dev`.
- `pve-docs`: `make deb` — emits `pve-docs`, `pve-doc-generator`, and `pve-docs-mediawiki`.
- `pve-manager`: `make deb` — the debhelper install phase generates `pvemanagerlib.js` and `OnlineHelpInfo.js`; the empty `www/Makefile all` target is not a substitute.
- `proxmox-i18n`: `make deb` — emits six product translation packages. Only `pve-i18n` and `pve-yew-mobile-i18n` are PVE image inputs; PMG/PBS/PDM translation outputs are retained as build artifacts but marked `image_install: false`.
- `pve-xtermjs`: `make -C xterm.js deb` and `make -C termproxy deb` for the two separate source packages in that repository.
- `pve-yew-mobile-gui`: `make deb`, compiling WASM with `proxmox-wasm-builder`, bundling JS with esbuild, and compiling CSS with rust-grass.
- `spiceterm` and `vncterm`: `make deb` from their exact pinned source Makefiles.

The output audit also includes `pve-docs-mediawiki`, `pmg-i18n`, `pbs-i18n`, `pdm-i18n`, and `pmg-yew-quarantine-i18n` source outputs while marking them not for installation into the PVE image. The artifact report carries `image_install`, `build_source`, and explanatory reason fields.

Four classic dashboard package recipes remain unverified by remote-file inspection: `novnc-pve`, `libjs-extjs`, `libjs-qrcodejs`, and `fonts-font-logos`. Their exact detached worktrees must be inspected for `Makefile`/`debian/rules` before invoking a package target. The build manifest leaves their command unset and marks them `requires-exact-worktree-audit`.

### Additional Proxmox-owned build tools

The mobile UI and widget toolkit also require Proxmox-owned build tools outside the 52-source runtime APT set:

| Binary build tool | Source repository candidate | Observed public devel index version | Status |
| --- | --- | --- | --- |
| `proxmox-biome` | `https://git.proxmox.com/git/proxmox-biome.git` | `2.4.6-2` | Candidate only; signed source version and exact commit must be resolved |
| `proxmox-wasm-builder` | `https://git.proxmox.com/git/ui/proxmox-wasm-builder.git` | `0.3.0-2` | Candidate only; signed source version and exact commit must be resolved |

The observed versions are from the public Proxmox devel Trixie ARM64 package index listing. They are **not** approved build pins and are not accepted as evidence from the main PVE no-subscription source map. No prebuilt copies may be used as build inputs.

The clone helper now contains 50 root inspection candidates: 32 GitHub mirrors and 18 canonical Proxmox Git-service repositories, including these two build-only tools. Root clones retain full history and record branch-tip gitlinks without fetching submodules. Exact-version detached worktrees later initialize the `.gitmodules` graph at the selected source commits.

The snapshot workflow has an isolated Proxmox devel Trixie APT configuration with the signed `deb` binary index only; the devel repository does not publish a `Sources` index. It uses the Proxmox Trixie archive keyring and does not add these build tools to the runtime PVE APT simulation. `scripts/inventory-proxmox-build-tool-sources.py` reads authenticated package/source metadata, checks that the binary candidate resolves from the devel origin, resolves source package/version, and checks the matching exact Debian changelog commit and reads `debian/control` at that commit in the canonical Git inspection clone. It records source `Build-Depends`, index-file SHA-256 values, and a standard source-build-plan fragment for exact worktree preparation. It never downloads, installs or uses the build-tool `.deb`.

These two source pins remain blockers until the signed devel index and upstream changelog checks pass. Once verified, prepare their detached worktrees and include their Build-Depends in the complete dashboard source-build DAG.


The docs package has an additional payload gate: the pinned `pve-docs`
Makefile consumes `proxmox-widget-toolkit-dev/APIViewer.js` to generate
`api-viewer/apidoc.js`, then installs that generated file and
`api-viewer/index.html` into the `pve-docs` package. The dev toolkit package
is therefore build-only, but the generated API viewer is a runtime dashboard
asset. The package auditor requires both
`usr/share/pve-docs/api-viewer/apidoc.js` and
`usr/share/pve-docs/api-viewer/index.html` in the source-built docs .deb.


The Proxmox-owned `proxmox-biome` build tool is shared by the classic and
mobile dashboard paths. The exact toolkit and manager Debian controls list it
in Build-Depends, so the classic dashboard target explicitly records it as a
build-only source dependency required by both `proxmox-widget-toolkit` and
`pve-manager`. Its exact source revision must be resolved from the signed
Proxmox devel source index and changelog, and built from source; it must not be
installed from a devel binary package. Debian-owned tools such as Sass and
UglifyJS remain authenticated Debian build dependencies under the existing
policy.


## 2026-12-05 — combined runtime and dashboard source plan

`scripts/merge-proxmox-source-build-plans.py` now combines the authenticated PVE no-Recommends runtime source plan with the separately authenticated dashboard build-tool source fragment. It verifies the Trixie ARM64 targets and source-only policy, deduplicates identical package/version source records, rejects conflicting commit/origin/changelog metadata, merges binary outputs, and preserves unresolved source entries as blockers.

The Proxmox snapshot workflow runs this merger after it generates the 52-source runtime plan and the dashboard build-tool inventory, then retains `proxmox-complete-source-build-plan.json` as an artifact. Use this combined plan for exact-version detached worktree preparation and the full Build-Depends inventory; the runtime-only plan alone does not contain `proxmox-biome` or `rust-proxmox-wasm-builder`.

Local usage with the extracted snapshot files:

```bash
python3 scripts/merge-proxmox-source-build-plans.py \
  --runtime-source-plan /path/to/proxmox-source-build-plan.json \
  --dashboard-tool-inventory /path/to/proxmox-dashboard-build-tool-sources.json \
  --output /path/to/proxmox-complete-source-build-plan.json

python3 scripts/prepare-proxmox-build-worktrees.py \
  --source-build-plan /path/to/proxmox-complete-source-build-plan.json \
  --source-workspace /path/to/proxmox-source-workspace \
  --build-workspace /path/to/proxmox-build-worktrees \
  --output /path/to/proxmox-build-worktrees/proxmox-build-worktree-manifest.json
```

The merge step does not mark an unresolved build tool as ready. The two devel tool sources remain blocked unless their signed binary `Source` fields and exact upstream changelog/control checks pass. No source package is built by this step.


## Phase 7 — standalone default and heterogeneous accelerator workers

**Status: architecture decision recorded; a read-only RK3588 NPU discovery
probe and offline fixtures are implemented. Full standalone-worker and
backend integration, plus physical hardware qualification, remain outstanding.**

### 7.1 Complete the standalone product profile

1. Keep the current `carbide-studio.service` as a restricted integration
   template. Design a full-featured standalone profile retaining model
   management, JIT/model loading where supported, tracing, evaluation, job
   dispatch and other supported workbench capabilities.
2. Add a least-privilege local worker/agent contract for discovery, engine
   lifecycle, telemetry, job execution and capability reporting.
3. Run jobs through isolated worker processes with owner authorization, path
   confinement, resource limits, cancellation and audit records. Never run
   project/model code inside Studio or as root.
4. Make same-machine local UI access work by default. Keep listeners loopback;
   support remote browsers/clients through authenticated TLS or VPN without
   requiring a separate controller host.
5. Produce distinct manifests for standalone and optional Proxmox
   host/worker/management profiles.

### 7.2 Accelerator discovery and backend contracts

1. List MI50, RK3588 Mali, RK3588 NPU and CPU as distinct resources with
   driver/runtime/backend versions, memory, supported formats, operator
   coverage and health/thermal data where exposed.
2. Discover actual device nodes and permissions at runtime. Do not assume
   DRM render-node visibility proves NPU access or hard-code an unverified
   `/dev/rknpu*` path.
3. Do not aggregate MI50 VRAM, SoC memory or NPU allocations. If a device is
   shared by multiple guests, prove safe runtime concurrency first; otherwise
   use exclusive assignment or a serialized broker.
4. Add mocked tests for absent/inaccessible devices, runtime mismatch,
   unsupported quantization, partial offload, CPU fallback and worker restart.
5. Report fully accelerated, partially offloaded and CPU execution distinctly.
6. Use scripts/probe-rk3588-npu.py for read-only host inventory. Record the
   device-tree compatible, bound driver/module, associated sysfs class device,
   /dev node major/minor, ownership and effective access. The probe must not
   open devices, load a module or claim an inference runtime works.

### 7.3 RK3588 NPU LLM evaluation

Several read-only research paths have separate evidence levels. None is an
approved Carbide production backend or source pin:

- **Mainline Rocket:** Linux documents a mainline Rockchip accelerator-driver
  path. It is not interchangeable with Rockchip's rknpu kernel ABI or vendor
  RKLLM runtime. A rocket driver binding does not prove librkllmrt or
  librknnrt compatibility.
- **Rockchip RKLLM:** airockchip/rknn-llm tag release-v1.3.1 resolves to
  f7390530443bf84f0394255a449d7cbe81e69d1c. Conversion runs on a suitable
  workstation and the board executes target-specific .rkllm artifacts through
  the RKLLM C/C++ runtime. Rockchip's published RK3588 figures include Qwen3
  0.6B W8A8 at 32.91 tok/s and Qwen2.5 1.5B W8A8 at 16.69 tok/s under stated
  maximum-frequency conditions. These are vendor figures, not Carbide results.
  Review runtime/toolkit redistribution terms before packaging.
- **Community RKNPU2 llama.cpp:** Mojo24x7/rk-llama.cpp branch rknpu2-current
  was inspected at 712f4de2de8e75f0ce2193779144bee1a4e35447. It rebases a
  community RKNPU2 backend onto current llama.cpp. GGUF tensors are
  CPU-dequantized/calibrated/requantized into NPU-native pipelines; the input
  GGUF quantization therefore does not identify native NPU precision, and
  unsupported paths can fall back to CPU. The fork contains a vendored
  librknnrt.so whose license/provenance must be resolved before redistribution.
  It warns that multiple processes accessing configured RKNPU_DOMAINS can
  panic the kernel; begin with one serialized NPU owner. Its AGENTS.md prohibits
  autonomous contributions and submissions, so keep evaluation read-only.
- **Out-of-tree RKNN driver:** lurenJBD/rk3588-rknn-core is GPL-2.0 and names
  Orange Pi 5 Plus as its reference board. Inspected head:
  a6bcdb120b8a21255c6520f0504a13a5d37b9045 (2026-10-21), documenting Armbian
  Trixie, mainline Linux 7.2.5 and librknnrt 2.3.2. Its Ling-3.0-tiny W4A8
  report gives 829.875 ms median TTFT, 11.455 tok/s decode and 5767 MiB peak
  RSS with three NPU-core IRQs. These are third-party results, not Carbide or
  independent measurements; the score's driver revision predates the inspected
  head. They do not qualify RKLLM or the RKNPU2 llama.cpp backend.

The Orange Pi 5 Plus target is the **16 GB LPDDR4x model**. This is shared
system memory, not a 16 GB NPU VRAM pool. Linux, reserved memory, model
weights, runtime workspaces, KV/cache, Mali/display, Studio, workers and
host-side MI50 allocations compete for SoC DRAM. Use MemTotal and measured
peak RSS/allocator telemetry; do not budget all nominal memory to weights.

Keep kernel/userspace combinations distinct: mainline rocket with matching
mainline userspace; Rockchip rknpu with the matching RKNN/RKLLM runtime; or a
reviewed out-of-tree rknpu driver with its exact tested runtime ABI. Do not mix
librknnrt with librkllmrt, infer compatibility from a node name, or package a
vendored runtime before license/provenance review.

Next:
1. Run python3 scripts/probe-rk3588-npu.py on the Orange Pi 5 Plus and retain
   JSON, uname -a, image/kernel manifest and loaded-module information.
2. Match the actual driver and device-tree compatible to one runtime stack.
   Record exact library versions and hashes before building an engine.
3. Build one candidate from immutable sources; retain conversion/calibration
   inputs, model/tokenizer hashes, quantization, toolchain and binary hashes.
4. Prove NPU activity independently, correct output, operator offload,
   context/quantization support, memory headroom, cancellation and restart.
5. Compare CPU, RKLLM and RKNPU2 under matched prompts and contexts. Record
   TTFT, prompt/decode rates, peak RSS, utilization, power and thermals. Keep
   Mali graphics/display separate from any compute qualification.



#### NPU backend selection update (2026-12-05)

Prioritize an isolated official RKLLM feasibility test for the first language
model, starting with the documented Qwen3.5-0.8B W8A8 RK3588 conversion path,
after board/runtime ABI and SDK/model terms are verified. The official
`rknn-llm` workflow produces a target-specific `.rkllm` model; it is not a
GGUF backend. Keep the API demo behind Carbide's existing gateway rather than
treating its example listener as production-secure.

Keep community RKNPU2 llama.cpp as a separate, read-only research candidate
for direct GGUF serving. Its current reviewed branch is still based on a
llama.cpp snapshot 2,843 commits behind current master and bundles vendor
runtime files with unresolved provenance/redistribution rights. Published
fork benchmarks show meaningful quantization-dependent perplexity losses
and cases where decode is slower than CPU; parity must be measured per
checkpoint and quantization. Mainline Rocket/Teflon is not yet an evidenced
LLM path; the inspected Teflon delegate documentation covers TensorFlow Lite
CNN workloads.

No candidate is approved for product packaging. Preserve one NPU-owning
process and keep all board results separate from synthetic CI evidence.


#### NPU telemetry collection

A separate read-only sampler, `scripts/sample-rk3588-npu.py`, records
per-core RKNPU load, NPU devfreq load/frequency, available frequency steps,
NPU-labelled interrupt counters/deltas, CMA/available memory, and thermal
zones over a bounded interval. Operators run it alongside a workload; it
never starts an inference process or changes system state. Use it to correlate
NPU activity with the tested process and runtime. It is not operator-placement
proof, and a passing host fixture does not qualify a physical driver/runtime.
Keep Rockchip RKNPU sysfs/debugfs telemetry distinct from mainline Rocket.


### 7.4 Optional Proxmox mixed-accelerator profile

1. Keep kernel drivers on the PVE host and map only verified device nodes and
   matching runtime access into unprivileged execution guests. VFIO is not
   assumed on non-coherent RK3588 PCIe.
2. Use minimal worker guests with no Studio; preserve the gateway/private
   engine socket boundary.
3. Support a management guest on the same PVE host or a controller on another
   machine. Neither location is mandatory.
4. Use separate least-privilege PVE credentials for lifecycle management.
   Future Carbide PVE integration can use/link the official source-built
   dashboard/API without expanding the inference gateway.
5. Build and audit PVE manager, widget toolkit/themes, translations/help,
   xterm/noVNC console, terminal proxy and mobile PWA from reviewed sources
   for the Proxmox profile only.
6. Qualify device mapping, guest restart, concurrent-access policy, mixed
   MI50+NPU workload, thermals and sustained operation.

**Evidence boundary:** source inspection proves that RKLLM and a community
RKNPU2 llama.cpp backend exist and publish RK3588 measurements. It does not
prove either runtime works on the maintainer's exact board/kernel/LXC or mixed
MI50/NPU setup. No hardware qualification is claimed by this plan update.


## 2026-12-05 — dashboard source packages are part of the complete build plan

The dashboard build manifest is now converted into its own exact-source fragment by `scripts/plan-proxmox-dashboard-sources.py`. It checks every dashboard source version, repository, commit and package subdirectory against `config/proxmox-source-repository-map.json` and associates every expected binary output with the source package that emits it. A missing or mismatched source-map record remains a blocker.

The final merger (`scripts/merge-proxmox-source-build-plans.py`) now takes **three** inputs:
1. the signed PVE no-Recommends runtime source plan;
2. the dashboard source fragment covering classic ExtJS, browser consoles, translations, and mobile Yew/WASM;
3. the separately resolved Proxmox-owned build-tool fragment for `proxmox-biome` and `proxmox-wasm-builder`.

It deduplicates identical source package/version and binary package/version/architecture records, preserves all plan memberships, carries dashboard build recipes/target labels, and fails on conflicting exact source revisions or output metadata. The snapshot workflow runs this sequence and retains `proxmox-complete-source-build-plan.json`. Use this complete plan for detached package worktrees and the full Build-Depends inventory; do not prepare only the 52 runtime sources.

## 2026-12-05 — source-built Proxmox dashboard deployment boundary

The dashboard source-build plan now states its installation destination as
part of the machine-readable contract:

- `target.deployment_target` and every dashboard target must be
  `proxmox_ve_host`.
- `install_on_proxmox_ve_host` must be true.
- `include_in_carbide_standalone_image` and
  `include_in_proxmox_worker_image` must both be false.
- The package artifact auditor rejects an invalid destination and includes
  the destination in each target report.

The package plan covers the PVE manager frontend, toolkit, docs/help,
translations, JS libraries, noVNC/xterm clients, console backends and the
separate mobile/Yew frontend. They are source-build outputs for the PVE host,
not Carbide Studio and not dependencies of the default standalone product or
optional worker guests.

Exact-head CI run
[47518894782](https://github.com/HelaFaye/Carbide/actions/runs/47518894782)
passed on `d1171936e912d0b837e523e8387315677b37b4d5`, including the dashboard
destination contract tests, source-plan generation/merge, source tooling,
Go race tests, `go vet`, systemd provisioning checks and ARM64 gateway
cross-build.

This is a source-plan and test result only. No PVE source package, PVE
dashboard package, mobile WASM artifact, signed local repository, Proxmox
host image, standalone Carbide image or physical RK3588/MI50 qualification
has been produced. The authenticated package-source snapshot
[47518750690](https://github.com/HelaFaye/Carbide/actions/runs/47518750690)
was still running on earlier commit `d9e642fc7aa1acd071613ddd30070081931f39ac`
at the time of this handoff; inspect its final outcome before consuming its
artifact.

Next:
1. Continue exact upstream source-worktree preparation and complete the
   Build-Depends source DAG before any package build.
2. Keep PVE host packages, standalone product and worker/controller artifacts
   as separate installation manifests.
3. Require a browser login, navigation, JS asset load and terminal/VNC console
   smoke test on a built PVE host package set.
4. Build separate standalone/worker/controller profiles and audit their
   dependency and privilege boundaries.
5. Keep RKLLM, RKNPU2, Mali and MI50 runtime/correctness/performance tests as
   independent physical-hardware gates.

## Phase 8 — optional Proxmox management adapter

**Status: initial read-only API client implemented; live PVE and worker lifecycle
integration not yet qualified.**

The management adapter lives in server/proxmox, outside the inference gateway.
It is intended to run in a separate unprivileged management guest on the same
PVE host or on another machine. The first client supports only PVE version,
node, QEMU guest, LXC guest and node-storage inventory over HTTPS. It uses a
dedicated protected API-token secret, verifies TLS, rejects redirects and
bounds request time and response size.

Next:
1. Validate read-only endpoints and minimum ACLs against a disposable PVE 9.x
   host, retaining sanitized response fixtures.
2. Convert returned data into a typed inventory/capability model; never infer
   device assignment or backend readiness from guest inventory alone.
3. Define minimal CPU, MI50 and RK3588 NPU worker profiles, including host-owned
   drivers, explicit device mapping, runtime libraries, model access and
   gateway/engine socket placement.
4. Add fixed, owner-authorized lifecycle operations only after ACL, idempotency,
   task polling, cancellation, audit and reconciliation design is tested.
5. Keep management API, inference API and worker control credentials separate.

The client unit tests do not prove PVE ACL sufficiency, live API compatibility,
guest provisioning, device passthrough or hardware execution.


## Proxmox management adapter — implementation status

The first read-only client and one-shot inventory command are implemented. The command runs in the external management plane (same physical server in a separate guest, or another machine), not in the PVE host OS or GPU workers. Exact-head CI 47520528316 passed Go race tests, go vet and ARM64 cross-builds of the gateway and inventory command. Live PVE API/ACL validation is still required. Guest lifecycle and worker provisioning remain intentionally unimplemented until the live API and least-privilege boundary are verified.


## 2026-12-05 — unresolved source packages: build gate

The six Proxmox runtime source candidates now have package-version-specific
downstream-delta notes in `docs/PROXMOX-SOURCES.md`. Debian/upstream baselines
and several matching upstream commits are recorded as candidates, but the
complete PVE source trees/patch sets are not yet established. Keep those six
entries unresolved and do not begin their package builds.

Next execution order:

1. Obtain and reconcile complete source trees or reconstruct a reviewed,
   deterministic downstream patch series for each package. Require exact
   source-file diffs, Debian packaging changes, and checksums—not just an
   upstream version, changelog entry or nearby Git tag.
2. For LVM, test the `thin-provisioning-tools` Build-Depends/configuration
   change as a small reproducible packaging delta against Debian
   `2.03.31-2`.
3. For libtpms and swtpm, finish matching the PVE backports to upstream
   commits and verify the complete final trees. The individually identified
   commits are audit leads, not a substitute for patch-series reconciliation.
4. Recover the keyring repository object at the exact `SOURCE` SHA. If the
   advertised source remains unavailable, keep the package as a hard blocker
   and request an authoritative source export from Proxmox rather than
   reconstructing from its binary package.
5. Once all six are resolved, re-run exact detached worktree validation,
   recursive Build-Depends inventory and source DAG generation across the
   complete runtime + dashboard plan, then start isolated Trixie ARM64 builds.

No Proxmox package build is approved by this audit update.


#### Mainline-DT RKNPU module candidate

The preferred out-of-tree driver candidate for the current Orange Pi 5 Plus
image is GPL-2.0 `lurenJBD/rk3588-rknn-core` at immutable commit
`a6bcdb120b8a21255c6520f0504a13a5d37b9045`. The upstream OPI5+ DTS
enables all three `rknn_core` and IOMMU nodes with the resource/clock/reset/
power-domain names this driver expects. Armbian's pinned current kernel is
6.18 and sets Rocket as a module with Rockchip IOMMU enabled. Since Rocket
and the OOT driver bind the same DT compatible, select exactly one at boot;
do not allow concurrent driver binding or switch live during inference.

A CI cross-build against upstream v6.18 with the Armbian config is an API/ELF
compile gate only. It does not produce a module qualified for the Armbian
patched kernel or establish successful driver probe/IOMMU correctness. A
physical recovery-backed driver-binding test remains required before this
candidate is used in an image. Do not bundle RKNN runtime/model artifacts
until the exact SDK/runtime/model rights and versions are reviewed.


#### MODPOST validation follow-up (2026-12-05)

The RKNPU candidate's first compile job built the C objects and linked the
module, but did not have a full kernel `Module.symvers`. The follow-up now
builds upstream v6.18 `vmlinux` from the pinned Armbian config (with debug
info disabled only for CI resource limits), then runs external-module
MODPOST without warning suppression. This strengthens symbol validation,
but it remains upstream v6.18 rather than the exact Armbian patched kernel.


#### RKNPU MODPOST and exact Orange Pi 5 Plus current-kernel validation

After `make vmlinux`, Linux emits `vmlinux.symvers`, not the external
module build's `Module.symvers` filename. The current module workflow uses
the built-in export table for external-module MODPOST; its symbol scope
excludes exports from loadable in-tree modules.

**Correction to the earlier patch-source note:** Orange Pi 5 Plus
`current` selects `LINUXFAMILY=rockchip64` and
`KERNEL_MAJOR_MINOR=6.18` from the pinned Armbian framework. Its actual
kernel patch directory is `archive/rockchip64-6.18`, which at framework
commit `db15c9ea657a9723dfb62d0c862d17a33987d12a` contains 217 regular
`.patch` files plus bare `dt/` and `overlay/` inputs and no
`series.conf`. The previously cited 114-entry `rockchip-6.18` series is
a different patch directory and is not the Orange Pi 5 Plus current stack.

The exact-stack CI gate uses stable Linux
`gregkh/linux@2c7bb1d0212c23234a9f85123eb7a36eecc76776` (6.18.66) as an
explicit immutable test baseline and Armbian's own pinned
`lib/tools/patching.py` to apply `archive/rockchip64-6.18`. Armbian's
`linux-6.18.y` branch is rolling and had advanced to 6.18.68 by
2026-12-14; 6.18.66 is the reproducible validation pin, not an assertion
about a fresh floating-branch build. The new exact-stack workflow is pending.


#### Generic ARM64 QEMU module insertion/removal smoke test

The exact Armbian current-kernel candidate workflow builds the pinned Linux 6.18
kernel/vmlinux and external GPL RKNPU module with strict MODPOST, then boots
the kernel under generic QEMU `virt` with an initramfs that inserts and removes
the module. This validates module init/exit and ABI linkage only; it does not
emulate RK3588 NPU hardware or test physical IOMMU/DMA/runtime behavior.

The initramfs uses a serial console and no networking. The QEMU invocation
must pass `-nic none` to suppress QEMU's implicit default user-mode network
device; otherwise a runner without `efi-virtio.rom` fails before guest boot.
The updated exact-head run must confirm both insertion and unload PASS lines
before this smoke gate is marked complete. See
[QEMU network options](https://www.qemu.org/docs/master/system/qemu-manpage.html#network-options).

#### NPU physical-test policy

The candidate driver's sample `run-official-demo.sh` sets CPU and NPU
governors to `performance` without restoring their prior values. Do not run
it on the target unchanged. A Carbide-owned test wrapper must preserve and
restore all system settings. Keep Rocket and vendor RKNPU unbound from the
same NPU nodes simultaneously and retain one NPU owner until concurrency is
qualified.



## 2026-12-06 — MI50 platform pin and cached-prefix provenance

The Carbide `platform/mi50-arm` gitlink now points to
`2e85fe5a153a0744a468bc2de1173d66bc8147a5` on `feat/arm64-platform-image-build`. This is a reviewed,
immutable feature-branch commit from MI50 PR #5, not a floating branch
reference. It is 27 commits ahead of the previous pin
`5e3a328d34dfed43a975381967cc2d2a59d57e16` with no divergence. PR #5 remains open and unmerged; the exact
commit is pinned independently of its PR merge state.

Exact-head MI50 normal CI
[47684427612](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427612)
and gfx906 CI
[47684427578](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427578)
passed. The normal lane includes source regressions, Resolute ARM64 image
customizer and Linux 6.18 AMDGPU TTM compile. The gfx906 lane includes HSACO
generation, bitsandbytes HIP compilation and x86-64/AArch64 libdrm compiles.
The self-hosted MI50 runtime lane was skipped. These results do not prove a
local full ROCm prefix, an assembled image, or physical target operation.

The image-mode cache contract now checks all manifest identity fields:
ROCm version, cross-build script/patch input hash, exact MI50 repository SHA
and requested Armbian framework ref. The local cache's existing prefix must
therefore be recertified against this source commit before image mode can use
it. Continue with the builder CMake-cache and installed-prefix inspection,
then run the non-destructive ROCm preflight. If the workspace is consistent,
run ROCm mode to complete/verify the prefix and write its current manifest;
only then run image mode. Preserve physical Orange Pi boot, PCIe/KFD, HIP
correctness and inference soak as separate gates.


## 2026-12-06 — MI50 prefix certification and image-build source fix

Carbide now advances its immutable MI50 platform gitlink to
`59233334f4f34b291b4aec3fbd47120c4683b745`, a narrow follow-up to the
previously pinned `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. The update
resolves the MI50 source root from the preparation script's own checkout,
validates it with Git rather than assuming `.git` is a directory, and passes
`MI50_REPO` explicitly from the image runner. The separate-git-dir regression
test passes in exact-head normal CI
[47687290427](https://github.com/HelaFaye/mi50-arm/actions/runs/47687290427),
along with the Resolute customizer and ARM64 Linux 6.18 AMDGPU TTM compile.
MI50 PR #5 remains open and unmerged.

The local ROCm 6.3.3 ARM64 prefix was fully cross-built and verified under
the preceding MI50 commit `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. Its
manifest still records that earlier MI50 SHA; run ROCm mode once more after
syncing the new gitlink to refresh the exact-source provenance. The
build-script/patch input hash and Armbian framework ref remain unchanged. Verification audited 99 installed ELF
objects, 110 objects including dependencies, an AArch64 HIP smoke binary,
Noble ABI ceilings and QEMU loader startup. QEMU's inability to emulate the
KFD version ioctl is explicitly distinguished from a loader failure; this
does not qualify physical hardware.

The Resolute image build has not completed. Image-mode preflight passed with
126 GiB free on both builder and Docker filesystems, but the first attempt
stopped in preparation due to the `.git`-directory assumption. The
worktree-aware fix now passes its regression test. After the new pin is
synced locally, recertify the prefix against that exact commit, then resume
image mode. Do not claim a complete Carbide image, Orange Pi boot, MI50
PCIe/KFD, HIP correctness, model parity or inference soak until those gates
actually pass.


## 2026-12-06 — Armbian Docker temporary-mount compatibility

The Carbide `platform/mi50-arm` gitlink advanced to
`ed4fa7ee3a93e407b2991cbb9065237d8b430e73`, an immutable MI50 PR #5 feature commit. Exact-head normal MI50
CI [47690586532](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586532)
passed its full main workflow, including the Docker `.tmp` regression
fixture, Resolute ARM64 customizer and Linux 6.18 AMDGPU TTM compile. The
gfx906 lane [47690586187](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586187)
was still running at this update; physical MI50 CI is skipped.

The image build blocker was Armbian inheriting `nodev` from the external
ext4 filesystem into its anonymous Docker `/armbian/.tmp` volume. The
MI50 image builder now applies a version-checked patch only to the isolated
Armbian checkout, replacing the Linux anonymous volume with a bind mount
from a dedicated host tmpfs using `dev,exec,nosuid`. Both the host tmpfs
options and Armbian's in-container mount check are required. Cleanup
unmounts the tmpfs and reverses the Armbian patch; the external SSD and
Docker data-root remain mounted with their original flags.

The existing ROCm 6.3.3 prefix was built under MI50 commit
`59233334f4f34b291b4aec3fbd47120c4683b745`. Its manifest must be
recertified against `ed4fa7ee3a93e407b2991cbb9065237d8b430e73` before image mode. ROCm prefix inputs and the
pinned Armbian ref are unchanged. No image has yet completed or passed audit.


## 2026-12-06 — Image build blocker resolved; workspace reset

The Armbian `.tmp` patch blocker was corrected in the MI50 platform builder.
The patch targets only the complete `.tmp` assignment at the exact pinned
Armbian revision and uses `git apply --unidiff-zero`. Normal CI fetches the
real `mountpoints.sh` at the immutable Armbian ref, verifies uniqueness,
application, exact one-line output and reverse application. Exact-head normal
MI50 CI [47693312068](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312068)
passed this check, the ARM64 Resolute customizer and the Linux v6.18 AMDGPU
TTM object compile. The separate gfx906 job
[47693312028](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312028)
also passed its HSACO/bitsandbytes and x86-64/AArch64 libdrm jobs. The physical
MI50 job was skipped.

The maintainer removed the old MI50 builder root and the separate image
checkout. This also removed the certified ROCm prefix cache, so the next local
build must run `all`, not `image`. The original Carbide, MI50 and OmniCortex
source repositories and the external Docker/containerd directory were kept.
Before starting, confirm the retained source checkout state, verify Docker's
active data root rather than assuming it matches the retained directory, and
check the 120 GiB builder / 50 GiB separate Docker storage / 24 GiB RAM
requirements. No local image, image-integrity audit or physical hardware
qualification is claimed yet.


## 2026-12-06 — Build in retained source repositories

Do not create a second Carbide or MI50 checkout for image work. Use the
existing `$VOL/Carbide`, `$VOL/mi50-arm`, and `$VOL/OmniCortex`
repositories, with one repository-root `build/` directory per project.
MI50's and OmniCortex's tracked ignore rules already exclude `/build/`;
add only a clone-local `/build/` entry to Carbide's `.git/info/exclude`
to keep generated integration files out of the source tree.

For the current platform-base stage, set
`MI50_BUILDER_ROOT="$VOL/mi50-arm/build"` and invoke the Carbide adapter
with `--platform-source "$VOL/mi50-arm"`. The adapter enforces the exact
MI50 gitlink from Carbide HEAD. Inspect all retained checkout states before
updating refs; do not overwrite local work. Reserve
`$VOL/Carbide/build` for integration/product-image artifacts and
`$VOL/OmniCortex/build` for its independent workbench build. OmniCortex is
not a dependency of the MI50 platform-base stage.

The previous builder workspace and its certified ROCm prefix were deleted.
After the existing source repos are verified at the intended immutable pins,
run `all --check-only`, verify host RAM/storage and the actual Docker data
root, then run `all --no-publish`. The builder and Armbian working trees
remain under `$VOL/mi50-arm/build`. Do not use image-only mode or prune the
retained external containerd storage.


## Update — 2026-12-07: Correct RK3588 Armbian family override

The MI50 platform submodule is pinned to immutable commit 04a4c8037ee127054a9d2383a6b7547640589d16. This reviewed source update fixes the Orange Pi 5 Plus Armbian family override. Armbian constructs the family configuration path from the board's initial BOARDFAMILY=rockchip-rk3588 before the built-in family file changes LINUXFAMILY to rockchip64. The override must therefore be named rockchip-rk3588.conf, not rockchip64.conf. The pinned override selects Linux 6.18.67 at commit:18432203ad73e7a43af5a25973d8c8f0746a8121.

Exact-head MI50 normal CI [47786616936](https://github.com/HelaFaye/mi50-arm/actions/runs/47786616936) and gfx906 compile CI [47786616752](https://github.com/HelaFaye/mi50-arm/actions/runs/47786616752) passed. The physical-MI50 job was skipped. The local Armbian patch stack has not yet been rerun; the earlier direct invocation failed in Docker .tmp host preparation before patching.

The image builder now stages the correct family override, checks the Armbian log for the sourced file and selected immutable KERNELBRANCH, and records the kernel source ref and override hash in the image manifest. An existing ROCm prefix is eligible for image-only reuse when its ROCm version, PREFIX_INPUTS_SHA, and Armbian ref match. Its original MI50 source commit is retained in rocm_prefix_source_commit; it need not equal a newer image-builder-only commit. Inspect the local provenance marker before proceeding and do not rebuild ROCm unless an actual input mismatch requires it.

## Update — 2026-12-07: patch-only Armbian validation mode

MI50 image-builder commit `4b977d56ee1b7a2a322f1091d062e349a4f9678a` adds a dedicated `patch` mode. It applies the pinned Armbian `.tmp` bind-mount compatibility patch, uses the same checked `dev,exec,nosuid` host tmpfs as image mode, stages the correct `rockchip-rk3588.conf` family override, and runs only Armbian's `kernel-patch` action. It asserts the immutable Linux 6.18.67 ref, empty CAN override skip, retained `general-can-4/-5/-6` files, and no patch failures. It does not inspect or modify the ROCm prefix, compile the kernel, or build an image.

MI50 exact-head standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) passed all checks, including ShellCheck, the patch-mode policy tests, image preparation regression, ARM64 Resolute customizer and Linux 6.18 ARM64 AMDGPU TTM object compile. The separate gfx906 compile workflow [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) is still running at this documentation update; x86-64/AArch64 libdrm passed and the physical MI50 job was skipped.

Carbide's adapter now documents and tests forwarding `patch`. Use that mode before image-only assembly. Keep the existing ROCm prefix and require the local prefix manifest to match `ROCM_VER=6.3.3`, `PREFIX_INPUTS_SHA`, and pinned Armbian ref before running `image --no-publish`.

## Update — 2026-12-07: patch-mode CI and current source pins

The Carbide integration branch pins MI50 `4b977d56ee1b7a2a322f1091d062e349a4f9678a` and exposes the dedicated patch-only mode through `image/build-platform-base.sh`. Exact-head MI50 standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) and gfx906 CI [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) both passed; physical-MI50 validation was skipped.

Carbide PR CI [47792417773](https://github.com/HelaFaye/Carbide/actions/runs/47792417773) passed the gateway tests and ARM64 cross-build, including the exact-pin patch-mode adapter test. The separate offline RKNPU sanitizer job failed on the independent MEM_SYNC regression in cases 14–16 (`ret=-22`); invalid-input cases 17–18 pass. The Linux 6.18 RKNPU MODPOST build was still running when this note was written.

The local Armbian patch-only run has not yet been performed. Run adapter mode `patch`, then validate the existing ROCm prefix manifest and use `image --no-publish` only when `ROCM_VER`, `PREFIX_INPUTS_SHA` and `ARMBIAN_REF` match. Do not rebuild ROCm for this continuation.

## Update — 2026-12-07: canonical local build workflow and external containerd store

The maintainer's existing source checkouts are independent clones at `$VOL/Carbide`, `$VOL/mi50-arm` and `$VOL/OmniCortex`. A new authoritative runbook, `docs/LOCAL-BUILD.md`, records the source/build layout and repeatable command sequence. The new `scripts/build-local.sh` accepts all three paths and the MI50 builder root, validates that both independent source checkouts exactly match Carbide's immutable gitlinks, refuses dirty source trees, and keeps local build products in each repository's `build/` directory. Carbide's `build/` exclusion is clone-local in `.git/info/exclude`; the two component repositories already track their own `/build/` ignore rules.

The local launcher can optionally run `docker-armbian` and then verifies the containerd process selected by `dockerd` is actually using the requested external root before exporting `MI50_CONTAINERD_ROOT`. It also supports checking an already active root without switching. MI50's shared preflight now accounts for Docker's external containerd image/snapshot storage separately from Docker's metadata/data-root filesystem. No Docker daemon configuration, boot-time mount dependency or Docker store cleanup is part of this flow. Use `docker-normal` explicitly after the build to return to the normal profile.

The workflow does not build OmniCortex as a side effect of the MI50 platform-base image. `OmniCortex/build` is reserved for a later independent workbench build. The current `build` mode runs patch validation and then image-only assembly; it never rebuilds ROCm. A full ROCm rebuild remains an explicit lower-level MI50 `all` operation.

MI50 is now pinned at `1a3035d856c50733e3bc148da1ed978ff9333fb3`; exact-head standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812) passed. This includes ShellCheck, the containerd external-store capacity regression test, the ARM64 Resolute customizer and the Linux v6.18 ARM64 AMDGPU TTM object compile. The physical-MI50 job was skipped. No local host build, real docker-armbian store switch, Armbian patch run, image assembly, Orange Pi boot or MI50 runtime qualification is claimed by this repository change.


## Update — 2026-12-07: local launcher CI verification

Carbide commit `6400da0a5d9e66ee976df46071cb0e4c2ef89cc9` adds the canonical separate-clone local launcher and `docs/LOCAL-BUILD.md`. The exact-head Carbide CI run [47828839715](https://github.com/HelaFaye/Carbide/actions/runs/47828839715) has passed the Gateway tests and ARM64 cross-build job, including both new separate-clone/containerd tests and the existing MI50 adapter tests. The Linux v6.18 RKNPU MODPOST build remains in progress. The independent offline RKNPU sanitizer suite still fails on MEM_SYNC regression cases 14–16 (`ret=-22`); this is not a local-build launcher failure.

MI50's immutable pin is `1a3035d856c50733e3bc148da1ed978ff9333fb3`; exact-head standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812) passed. No local Docker profile switch, Armbian patch run, image assembly or physical hardware test has yet been carried out on the maintainer's workstation.


## Update — 2026-12-07: validate external-store path before switching

A final safety review tightened `scripts/build-local.sh`: when `--switch-docker-armbian` is requested, the supplied `--containerd-root` must already exist and resolve before the script invokes the host's `docker-armbian` command. A new regression test requires a missing path to fail without calling the switcher. This does not alter the selected MI50/OmniCortex source pins or the build phases. The exact-head Carbide CI for this final guard must be checked before reporting the new missing-path regression as passed. Actual host profile switching and local image work remain unverified.


## 2026-12-11 — ROCm discovery and runtime diagnostics

The MI50 platform gitlink in the current integration branch is now pinned to
`9f482a09924e13d764040b8a8df719044dd7f252`, the exact head of
[mi50-arm PR #9](https://github.com/HelaFaye/mi50-arm/pull/9). This is a
focused diagnostics change atop the reviewed Resolute image-builder feature
branch; it is not a claim that the physical MI50 ROCm runtime is repaired.

The updated `scripts/check-mi50.sh` preserves `rocminfo` exit status and
error output, probes with `HSA_USERPTR_FOR_PAGED_MEM=0`, and requires an
actual `gfx906` GPU agent. Its fake-hardware regressions passed in MI50
standard CI run [48907420216](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420216).
The separate gfx906 compile workflow [48907420274](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420274)
completed successfully for gfx906 HSACO/bitsandbytes and x86-64/AArch64
libdrm compile checks; its physical-MI50 job was skipped.

Carbide's systemd-layout test now checks the engine's KFD/render permissions,
closed device policy, non-coherent PCIe setting, selected-device visibility,
and MI50 environment file. This is a deterministic service-template test,
not a rootfs runtime test. The next qualification step is to collect the
complete updated diagnostic output from the target Orange Pi/MI50 host and
address the first confirmed failure layer before changing the kernel, firmware,
ROCm build or image contents.


## Update — 2026-12-11: exact MI50 diagnostics PR tip and CI result

The `platform/mi50-arm` gitlink is synchronized to MI50 PR #9's
current head `2515ec2c3ea9798711b679f977875a433a32165a`. The previous pin
`9f482a09924e13d764040b8a8df719044dd7f252` was one commit behind; the
intervening commit changes `TESTING.md` only, with no runtime-code delta.
The immutable pin now includes that final test-record update.

Exact-head MI50 standard CI [48909005884](https://github.com/HelaFaye/mi50-arm/actions/runs/48909005884)
and gfx906 compile CI [48909005891](https://github.com/HelaFaye/mi50-arm/actions/runs/48909005891)
both passed. The gfx906 lane compiled the HSACO/bitsandbytes backend and
x86-64/AArch64 libdrm checks; the self-hosted physical-MI50 job was skipped.

Carbide PR CI [48908907941](https://github.com/HelaFaye/Carbide/actions/runs/48908907941):
Gateway tests and ARM64 cross-build passed. The separate offline RKNPU
regression job failed only cases 14–16 in MEM_SYNC (`ret=-22`); the
Linux 6.18 RKNPU MODPOST job was still running when inspected. This is
independent of the MI50 ROCm/service changes.

The target Orange Pi/MI50 diagnostic output has not been collected. No
physical KFD/ROCm/HIP result or local image-build result is claimed.


## Update — 2026-12-11: MI50 diagnostic hardening and three-repository status

The Carbide `platform/mi50-arm` gitlink is
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the current MI50 PR #9 head.
Its diagnostic clears `HSA_OVERRIDE_GFX_VERSION` and requires `gfx906`
and `Device Type: GPU` to occur in the same rocminfo agent block. The
regression includes a gfx906 CPU agent plus an unrelated GPU agent to prove
the former independent-grep false positive is rejected. Both MI50 shell
scripts retain executable mode `100755`.

Exact-head MI50 standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed ShellCheck, all fake-sysfs diagnostics, the Resolute ARM64 customizer
and Linux 6.18 ARM64 AMDGPU TTM compilation. The gfx906 compile lane
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
has passed x86-64/AArch64 libdrm checks; gfx906 HSACO/bitsandbytes
compilation remains in progress. The self-hosted physical-MI50 job was
skipped.

OmniCortex PR #43 head
`1bba1c9db594d60fbe2604b5ed66e6da0827c275` adds explicit
ROCM_PATH precedence and HIP_PATH fallback regression coverage. Exact-head
CI [48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997)
has passed the native installer jobs, Godot, Kivy and llama.cpp integration;
pytest remains in progress. Its Browser UI/Playwright job failed and must be
inspected before treating the PR as fully green. The pinned mx CPU snapshot
job was skipped.

Carbide exact-head CI
[48912234197](https://github.com/HelaFaye/Carbide/actions/runs/48912234197)
is running on this integration head. Gateway/race tests and the Linux 6.18
RKNPU MODPOST build are in progress. The independent offline RKNPU
MEM_SYNC suite failed cases 14–16 (`ret=-22`), an existing issue separate
from MI50 ROCm.

Do not advance the `workbench/omnicortex` gitlink from
`c310dbcb5194d4208024ae04e85b53da75ee555b` as part of this focused MI50
change: OmniCortex PR #43 is 498 commits ahead of that pin. Review a broader
workbench update separately or backport the narrow resolver change after a
separate compatibility review.

Physical Orange Pi diagnostics, local Armbian patch execution, image
assembly/boot, physical PCIe/KFD, HIP parity and inference remain unverified.


## Update — 2026-12-11: final MI50 compile result and current integration CI

MI50 PR #9 head `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee` passed both
exact-head workflows:
- Standard checks [48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053):
  ShellCheck, fake-sysfs diagnostic regressions, ARM64 Resolute customizer,
  and Linux 6.18 ARM64 AMDGPU TTM compilation.
- gfx906 compile [48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039):
  gfx906 HSACO generation, bitsandbytes HIP backend, x86-64 and AArch64
  libdrm compile checks. The self-hosted physical MI50 job was skipped.

Carbide exact-head run
[48912366931](https://github.com/HelaFaye/Carbide/actions/runs/48912366931)
on `dd78f971a4c192f6d6719ac6de59f72d655ed1f3` passed Gateway/race/static
analysis, MI50 image adapter tests, ARM64 cross-build and Linux 6.18 RKNPU
MODPOST. Its independent offline RKNPU sanitizer suite failed MEM_SYNC cases
14–16 (`ret=-22`); therefore the overall workflow is failed, but the kernel
MODPOST result itself is successful. This is not a ROCm regression.

OmniCortex PR #43's initial follow-up browser run
[48913825520](https://github.com/HelaFaye/OmniCortex/actions/runs/48913825520)
showed that the first synchronization change parsed `Response.json()` in a
response-event callback, blocking the synchronous Playwright dispatcher.
Commit `2ea8665da49709e4696b9b079814322d79e99386` now stores the response
in the callback and parses it in the main test flow, while retaining the
exact schema-to-DOM wait. Exact-head CI is pending.

No physical Orange Pi diagnostic output, local Armbian patch run, image
assembly/boot, KFD/HIP/parity or inference qualification is established.


## 2026-12-11 — Build-integrated test gate for the next MI50 image

The next `image` or `build` invocation through
`scripts/build-local.sh` now runs `scripts/test-next-build.sh` after
non-building preflight/prefix validation and before patch/image writes. The
explicit `test` mode runs the same gate independently. Full test output is
retained in `Carbide/build/test-reports/`.

The gate spans MI50 ShellCheck and deterministic tests for fake-sysfs KFD/
rocminfo diagnostics, gfx906 build planning/source safety, ROCm ARM64
cross-build behavior, Resolute ELF closure/preparation/policy and containerd
storage; Carbide Gateway race/vet, linked-host credentials, systemd/GPU
device policy, source-pin, RK3588 probe/telemetry, image-adapter and
separate-clone tests; and the pinned OmniCortex accelerator/installer probes.
The launcher regression tests assert that the test gate runs before image
assembly. The existing CI workflow syntax-checks the new gate script.

Native Resolute ARM64 customizer execution, gfx906 HSACO/bitsandbytes compile
and Linux 6.18 ARM64 AMDGPU TTM object compile remain mandatory exact-head
MI50 CI checks. The image builder retains responsibility for real kernel/
rootfs compilation, AArch64 ELF closure, systemd/udev integration, compressed
and raw checksum/split integrity, and readiness-manifest validation.

This stage is still the core-only MI50 platform-base artifact. The complete
OmniCortex UI/llama.cpp suite is deferred until the workbench is part of the
full standalone product image. Physical promotion evidence remains tied to
the exact raw image SHA-256: 3/3 cold boots, 5/5 MI50 KFD cold starts,
10/10 HIP smoke runs, full GPU parity and a 30-minute inference soak. The
known RKNPU offline sanitizer MEM_SYNC failures 14–16 (`ret=-22`) keep
RKNPU disabled for the next core-only build and block later NPU inclusion.


## Follow-up — test gate fail-closed coverage

The pre-build gate now checks its host prerequisites before starting tests:
Git, Bash, Python/pytest, ShellCheck, Go, C compiler, readelf and non-interactive
sudo. The output report uses a per-process suffix so parallel or same-second
runs cannot overwrite one another. The MI50 image-policy test fetches only
the source file at the immutable Armbian commit under test; the other fixtures
remain local/synthetic.

A new launcher regression injects a failing test-gate result and asserts that
image assembly is not called and the failure transcript is retained. Exact
head CI is the acceptance check for this fail-closed path.


## Follow-up — image preflight ordering assertion corrected

The first fail-closed regression run exposed an incorrect test expectation:
the launcher correctly runs the non-writing `image --check-only` adapter
preflight before invoking the test gate. The regression had expected the
gate's event marker to be the first event. It now asserts the intended order:
read-only image preflight, test gate, then no image assembly when the gate
returns a failure. This does not weaken the build stop condition.


## Follow-up — keep standalone tests independent of Docker

The standalone `test` mode now rejects Docker profile-switch options and
does not inspect the active containerd root. Only the later build modes need
Docker/containerd verification. Added a regression proving combined `build`
mode performs patch/image read-only preflights, then the test gate, then the
actual patch and image operations in that order.


## Follow-up — retained-report fixture now emits stdout

The latest CI run confirmed the failure gate blocked the image stage and retained the report path. Its final assertion failed because the fake gate stub wrote only to the event-order file and emitted no stdout, so the captured transcript was correctly empty. The stub now prints a representative line to stdout; the test continues to assert the retained report contains it.


## Documentation repair — standalone test command

Restored the full local-build procedure from the last uncorrupted revision
and inserted the test-only command after its build-gate introduction. This
is a documentation-only repair; no build script or test behavior changed.


## Follow-up — close direct-adapter test-gate bypass

The image README now directs local builds through `scripts/build-local.sh`
and explicitly warns that the lower-level image adapter does not run the
cross-repository pre-build gate. The root README and image subtree guidance
point to the same enforced entry point. The documented sequence is standalone
`test`, then image-only assembly (or `build` when patch validation is
also required); build modes repeat the test gate automatically.


## Documentation and entry-point closure

Replaced the entire image README build section to eliminate remaining direct
adapter examples that could bypass the pre-assembly test gate. The root README,
image README, image AGENTS, local-build runbook and handoff now agree that
`scripts/build-local.sh` is the supported local entry point. The standalone
`test` command has no Docker side effects; `image`/ `build` rerun the gate
after read-only preflight and before patch/image writes.


## 2026-12-11 — Exact-head test gate and RKNPU result update

Carbide PR #3 exact-head workflow [48917887057](https://github.com/HelaFaye/Carbide/actions/runs/48917887057) on `46fcb143107c946b68fa946ceb7a410e5e781b18` completed. Gateway/race/static analysis, linked-host credentials, service and GPU-device policy, source pins, NPU discovery/telemetry, Proxmox planning, adapter/launcher regressions and the ARM64 cross-build passed. The independent Linux v6.18 RKNPU module build also passed: `vmlinux` built, the external AArch64 `rknpu.ko` passed MODPOST with zero warnings, and module SHA-256 was `df38db497c2cabb3250e93fa0b7154a8d2e6a77a8c34a08ea9ed7abc58db6db1`. The 7-file report is retained as [artifact 16591588555](https://github.com/HelaFaye/Carbide/actions/runs/48917887057/artifacts/16591588555).

The overall workflow remains failed because the offline ASan/UBSan MEM_SYNC model failed cases 14–16 (`ret=-22`); 16/19 cases passed. Source review located the mismatch between the zero-size rejection in the header validator and the later ioctl empty-range no-op. Prior RKNPU PR #8 and PR #12 history, plus an older stress-test expectation that conflicts with the extracted model, are recorded in [issue #4](https://github.com/HelaFaye/Carbide/issues/4). Do not waive this or describe the RKNPU candidate as hardware-qualified.

The actual three-clone `test` gate, local Armbian patch validation, image assembly/rootfs audit and physical qualification remain pending. The mounted SSD is unavailable in the GitHub-connected execution environment, so these local checks were not run here.


## 2026-12-11 follow-up — noninteractive kernel patch validation and prefix provenance

The local patch-only stage must use Armbian's `kernel-patches-to-git`
command, not the interactive `kernel-patch` authoring command. The MI50
runner now verifies the patch-only completion and fails closed on patch
errors despite Armbian's patch-to-Git exit-status behavior. The maintainer
host has not yet passed this corrected live patch stage.

The cached ROCm prefix's legacy fingerprint is now reproduced using the
historical initialized-submodule path label
`$VOL/Carbide/platform/mi50-arm`. The old MI50 build script and all nine
patch inputs are unchanged at the current MI50 pin, so this is a path-label
compatibility problem rather than evidence of stale ROCm inputs. Implement
and test safe legacy-manifest acceptance before image mode; preserve the
prefix and its manifest. Then complete the corrected patch-only run, recheck
the image preflight and only then proceed to image assembly/rootfs audit.


## 2026-12-11 — path-independent ROCm prefix provenance

MI50 PR #9 now uses `PREFIX_INPUTS_SHA_VERSION=2` for new prefixes, hashing
the cross-build script and its referenced patch files with repository-relative
labels. The verifier can also accept the specific existing unversioned prefix
only when its source commit is the original
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, ROCm/Armbian versions match, and
the current source bytes recreate the historical path-dependent hash using
the original `$CARBIDE/platform/mi50-arm` label. The compatibility path does
not rewrite the manifest or prefix.

Carbide's adapter now supplies that legacy label only after verifying the
selected MI50 checkout matches the gitlink. The label is always the path under
the Carbide checkout, even when the actual selected MI50 source is a detached
worktree elsewhere. Adapter regression tests check both the default submodule
and external-checkout cases.

The MI50 compatibility implementation is at commit
`e347392e6825520bc729c9bd8555486e1815054a` (PR #9); a static-policy check
correction is at `c6245ed1ab1f2d2d2b352650d25f2f60dc2b31ce`. The first CI run
on the implementation commit passed all nine new provenance fixtures and
failed only because the old static test still expected the removed shell
manifest parser; that assertion was corrected in the subsequent commit.
Exact-head CI for `c6245ed...` must be checked before treating it as green.

Next: update this repository's MI50 gitlink to the final MI50 PR head, let
Carbide exact-head CI complete, then run the corrected live MI50 `patch`
mode on the maintainer host. Only after patch validation and the live legacy
prefix check pass may image assembly proceed. The separate RKNPU sanitizer
issue remains unrelated.


## 2026-12-11 — legacy prefix verification implementation and final MI50 pin

MI50 PR #9's final current head is
`f568412efd74882b591b9eda670ec1e360b81943`. It introduces
`PREFIX_INPUTS_SHA_VERSION=2` for new prefixes and a strict compatibility
path for this one unversioned cached prefix. The old manifest is accepted only
when its original MI50 source SHA is
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, the ROCm and Armbian pins match,
and the current cross-build script plus referenced patch contents recreate
the historical v1 digest using the verified
`$CARBIDE/platform/mi50-arm` filename label. The compatibility check is
read-only; it does not alter the cached prefix or manifest. New final image
metadata records the digest version and digest.

The validated Carbide adapter now passes
`MI50_PREFIX_LEGACY_SOURCE_LABEL="$ROOT/platform/mi50-arm"` only after
confirming that the selected MI50 checkout's HEAD equals the immutable gitlink.
Adapter tests cover both the initialized submodule and an external detached
checkout, and assert that the label remains the historical path under Carbide
rather than the selected external source path.

The final MI50 standard CI run
[48940296587](https://github.com/HelaFaye/mi50-arm/actions/runs/48940296587)
has passed the complete checks job, the Linux 6.18 ARM64 AMDGPU TTM object
compile, and the native Resolute ARM64 customizer. The gfx906 run
[48940296584](https://github.com/HelaFaye/mi50-arm/actions/runs/48940296584)
has passed its AArch64 libdrm experiment; x86_64 libdrm and the gfx906
container-based HIP compile were still running at this note's update. The
self-hosted physical-MI50 build is skipped. These CI results are not physical
MI50 qualification.

The next exact MI50 pin for Carbide is
`f568412efd74882b591b9eda670ec1e360b81943`. The corrected noninteractive
Armbian patch-only mode still needs one live run on the maintainer host. The
previous `kernel-patch` log was only an interrupted interactive authoring
loop and is not accepted as validation. Keep image assembly blocked until
the corrected `kernel-patches-to-git` stage passes the fail-closed log
verifier on the live pinned Armbian cache and the legacy prefix verifier
accepts the existing prefix.


## 2026-12-11 — shared local and CI provenance fixtures

The local cross-repository test gate now also runs the seven Armbian patch-log
verifier fixtures and nine ROCm prefix-provenance fixtures from the pinned MI50
source. These were already part of MI50 CI; adding them to
`scripts/test-next-build.sh` ensures the host pre-assembly gate exercises the
same interactive-mode rejection, patch failure detection, v2 path independence,
and constrained legacy-prefix compatibility behavior. The next full local
test-gate run will include two additional groups (31 total relative to the
previous 29-group baseline). No local test run has yet been performed against
the new MI50 pin and this updated test-gate script.


## 2026-12-12 — final MI50 pin and Carbide adapter/gate CI

MI50 PR #9 is pinned at
`f568412efd74882b591b9eda670ec1e360b81943`. On that exact head, standard
workflow [48940296587](https://github.com/HelaFaye/mi50-arm/actions/runs/48940296587)
passed all checks, the Linux 6.18 ARM64 AMDGPU TTM object compile, and the
native Resolute ARM64 customizer. Gfx906 workflow
[48940296584](https://github.com/HelaFaye/mi50-arm/actions/runs/48940296584)
also completed successfully: gfx906 HSACO generation, bitsandbytes HIP backend
compilation, and x86-64/AArch64 libdrm experiments passed. The self-hosted
physical-MI50 job was skipped; no physical hardware qualification is claimed.

Carbide exact head
`b14f2cbb565cb158a4d5bd6ecde6cb931bb889b3` has completed its Gateway/ARM64
job successfully in workflow
[48940609138](https://github.com/HelaFaye/Carbide/actions/runs/48940609138).
This includes Gateway unit/race and static tests, credential/service/device
policy, NPU discovery/telemetry, Proxmox source-plan tests, the MI50 adapter
tests (including legacy-path-label propagation), separate-clone/containerd
launcher tests, and the ARM64 Linux cross-build. The separate offline RKNPU
sanitizer job failed MEM_SYNC cases 14–16 (`ret=-22`), as previously tracked
in issue #4; this is not part of the MI50 core image. The independent Linux
6.18 RKNPU MODPOST job was still running at this update, so the overall
workflow was not yet complete.

The Carbide local pre-assembly gate now also runs MI50's seven Armbian
patch-log fixtures and nine prefix-provenance fixtures. This extends the
previous 29-group host gate by two groups. The maintainer host has not yet
rerun that gate against the new MI50 pin, nor run the corrected live
`kernel-patches-to-git` patch-only stage. Keep image assembly blocked until
the updated pinned-source gate and live patch-log verifier pass, followed by
read-only legacy prefix acceptance. The original cache manifest/prefix remain
untouched.


## 2026-12-13 — MI50 platform branch reconciliation

MI50 platform PR #8 (Linux 6.18.67 RK3588 HDMI correction and disk-backed
Armbian `.tmp`) and PR #9 (runtime diagnostics, noninteractive patch-log
verification, and ROCm prefix provenance) have been integrated into MI50
`main`. The integration branch pins the immutable two-parent merge commit
`6810a56500001575faf5e8deee8e5e76aedd1774`, whose parents are the prior
MI50 `main` commit `7d5a2dd5d764bcd16cf96e10a40df37e3ac77455` and the
reconciled PR #9 head `c29b836813607673af683333d540754d360ad1f3`.

Exact-tree CI passed the standard regression suite, ARM64 Linux 6.18 AMDGPU
TTM object compile, Resolute ARM64 customizer, and x86-64/AArch64 libdrm
compiles. The candidate gfx906 HSACO/bitsandbytes job also passed; a separate
duplicate run on the main-push event remained in container initialization.
The self-hosted physical-MI50 job was skipped. These results do not qualify an
Orange Pi boot, PCIe/BAR/coherency, KFD, HIP execution, or inference.

The source pin is deliberately moved to the merged platform commit rather
than floating to a branch name. OmniCortex remains pinned to
`c310dbcb5194d4208024ae04e85b53da75ee555b`. Carbide PR #3 remains an open
integration change based on `feat/arm64-platform-image-build`; it is not
merged into Carbide `main` because the complete Carbide image/product
integration is still incomplete. The MI50 repository's GitHub default-branch
setting also remains unchanged; its explicit `main` branch now contains the
merged history.

The existing ROCm 6.3.3 prefix must be reused only after the current adapter
and MI50 image builder accept its read-only provenance. Do not rebuild ROCm
or treat compile CI as a physical hardware result. The local Armbian image
assembly and final image audit remain the next maintainer-host gates.

## OmniCortex pin-update gate — passed 2026-12-13

Focused Carbide PR #5 updated only the `workbench/omnicortex` gitlink and
current-state documentation from `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` to `adf932704803756dd7126d66b8dcafc95187be29`, then merged at
`da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`. Upstream exact-main workflow
[49092917875](https://github.com/HelaFaye/OmniCortex/actions/runs/49092917875),
Carbide PR-head CI
[49114792678](https://github.com/HelaFaye/Carbide/actions/runs/49114792678),
and post-merge CI
[49114979828](https://github.com/HelaFaye/Carbide/actions/runs/49114979828)
passed. The MI50 gitlink remains unchanged. No hardware qualification is implied.

## Phase 7 — licensing and source-provenance clearance

**Status: inventory started; no root license has been adopted.**

- Proposed Apache-2.0 scope is limited to clearly identified Carbide-owned integration code; MI50 and OmniCortex gitlinks retain separate licensing posture.
- Source pins, candidate GPL RKNPU patch, LittleBit research branch, Rockchip SDK boundary, and optional Proxmox source build are recorded in `docs/LICENSING.md` and `docs/THIRD_PARTY_INVENTORY.md`.
- Before adding SPDX/REUSE metadata or a root `LICENSE`, clear author/contributor rights and validate every affected source path.
- Before image release, produce an artifact-derived SBOM and notices for firmware, OS packages, ROCm, engine, dependencies, model assets and optional Proxmox packages.


## LittleBit factorized RKNPU proof of concept

**Current phase: CPU reference and safe one-layer extraction.** Work is isolated
on research/littlebit-rknpu-poc from main
9043749dd13d5e804a6d5bbeadf9f54cee7fb039; do not mix it into the RKNPU
driver/MEM_SYNC PR.

1. Implement and test official LittleBit packed-binary decoding and exact
   factor-scale folding with synthetic fixtures.
2. Extract one selected linear layer from a locally supplied Safetensors
   checkpoint without Hub download, model-code execution, or pickle loading.
3. Measure expanded factor and export sizes on the real checkpoint; compare
   folded output with the unfolded CPU reference.
4. Review approved RKNPU2/RKNN runtime and SDK provenance/licensing. Identify
   supported INT8 matmul shapes, quantization, intermediate activation scaling
   and memory/workspace constraints.
5. Only after those gates, implement a minimal NPU operator adapter and test on
   physical Orange Pi 5 Plus with numerical parity and process-specific NPU
   telemetry. Model-level decode/prefill and thermal tests are separate gates.

Do not include the checkpoint or its generated arrays in Carbide images or
release artifacts. The target model/code is CC BY-NC 4.0 and is research-only.
The first checkpoint is explicitly early 0.5-epoch training, so this work
measures backend feasibility rather than model quality.


## RKNN direct-MatMul feasibility gate

The LittleBit CPU operator parity gate passes. A direct RKNN MatMul C API is
documented for RK3588, with FP16/INT8/INT4 datatype combinations and an
AArch64 Linux SDK demo. This is a better research path than assuming the
standard RKLLM converter accepts LittleBit's custom packed checkpoint.

Do not assume B per-channel/per-group quantization works: public RKNN issue
#550 documents all-zero outputs on RK3588 runtime 2.3.2/2.4.2a2 and remains
open; v2.5.0 notes do not explicitly state a fix. Start with a minimal C/C++
conformance test using conservative per-layer settings and exact CPU parity.
Keep learned LittleBit scale vectors as explicit CPU operations until runtime
scale behavior is established.

The current airockchip MatMul header contains a Rockchip confidential/
proprietary notice, while the previous rockchip-linux mirror is archived and
unmaintained. Do not vendor the header/runtime or package the SDK until rights
for the exact current revision are confirmed. The next POC commit should add
only a test harness against a user-supplied SDK path, not vendor SDK assets.

Reference URLs:
- https://github.com/airockchip/rknn-toolkit2/blob/master/rknpu2/runtime/Android/librknn_api/include/rknn_matmul_api.h
- https://github.com/airockchip/rknn-toolkit2/issues/550
- https://github.com/airockchip/rknn-toolkit2/releases


## First RKNN MatMul conformance gate

The first direct-MatMul gate is encoded in the C++ harness under
scripts/research/littlebit_rknpu/cpp/. It uses a Carbide-owned ABI to load an
operator-built local adapter; no Rockchip headers or SDK binaries are vendored.

Test mode: INT8xINT8->INT32, normal row-major layout, symmetric per-layer
quantization, zero points 0. Shapes are M=4/K=128/N=128 and the LittleBit
two-stage M=4/input=128/rank=64/output=128. The harness compares both raw
accumulator matrices exactly with CPU references and requires at most 3.5%
relative RMS output error against the FP32 factorized LittleBit reference.

CI builds and tests a software-only mock and asserts that --require-rknn
rejects it. This validates the harness only. After express written SDK use
permission is verified, the hardware sequence is: build/run the official
v2.5.0 AArch64 Linux MatMul demo on RK3588, build the external adapter, run
the conformance harness, then collect independent process-specific NPU
execution evidence. Avoid per-channel/per-group quantization until issue
#550 is retested on the selected runtime.


## MatMul harness host CI passed; hardware runtime gate remains

The first Carbide-owned adapter/harness is implemented and passed exact-head
host CI. It tests INT8xINT8->INT32 per-layer symmetric quantization, raw
accumulator parity, and a deterministic LittleBit two-stage path. The mock
adapter is not NPU evidence and `--require-rknn` rejects it.

The next acceptance step is no longer more host-side harness scaffolding:
verify written permission and exact local SDK/runtime provenance, run the
official v2.5.0 RK3588 AArch64 Linux MatMul demo on the Orange Pi 5 Plus,
then build a local authorized adapter and perform physical-device parity.
Keep the POC out of the production image/runtime until those gates pass.


## Physical RK3588 MatMul smoke-test procedure

The SDK-independent C++ harness is implemented and its exact-head host tests
passed. Do not add more host scaffolding as a substitute for the first device
test. The next gate is the official Rockchip v2.5.0 AArch64 Linux MatMul demo
on the physical Orange Pi 5 Plus, following the operator procedure in
`scripts/research/littlebit_rknpu/README.md`.

Order:
1. Verify the SDK agreement and obtain the required written authorization for
   the exact MatMul header/API/runtime use. Keep the SDK checkout and build
   outputs outside Carbide.
2. Build the official demo for `rk3588` / `aarch64` using the documented
   `build-linux.sh -t rk3588 -a aarch64 -b Release` command.
3. Run the documented INT8xINT8->INT32 static smoke shape M=4/K=64/N=32 on
   the Orange Pi 5 Plus and retain its output, exit status, binary/runtime
   hashes, board/kernel and bound-driver/runtime versions.
4. Only after that succeeds, build an operator-maintained local adapter for
   the Carbide ABI, then run the existing harness with `--require-rknn`.
5. Require exact raw INT32 parity, the existing FP32-relative two-stage
   LittleBit threshold, and separate process-specific NPU execution evidence.
6. Extract one selected layer from an authorized local checkpoint only after
   the adapter gate passes; measure expanded memory and numerical parity.
7. Treat model-level prefill/decode, memory, power and thermal characterization
   as later independent gates.

Issue #550 still blocks relying on per-channel/per-group INT8 quantization.
Stay with symmetric per-layer quantization for this first experiment. No
physical-board test or vendor runtime call has yet been performed.


## Physical dual-accelerator qualification — Orange Pi 5 Plus + MI50

A single operator-run hardware test is now provided at
`scripts/research/littlebit_rknpu/run_hardware_qualification.py`, with the
gfx906 HIP kernel in `mi50_hip_qualification.cpp`. It is intentionally not
a routine CI test. It requires the official authorized Rockchip MatMul demo
and a working ARM64 HIP toolchain/runtime that can target gfx906. An
authorized external Carbide RKNPU adapter is optional for the first bring-up
and required only for the full LittleBit operator gate.

Acceptance is conjunctive:
1. Exact Orange Pi 5 Plus / ARM64 identity and >=12 GiB RAM.
2. Bound RK3588 NPU driver and inventory-associated character node.
3. Official Rockchip INT8xINT8->INT32 demo passes at M=4/K=64/N=32.
4. Official demo process opens the inventoried NPU character node.
5. If an authorized adapter is supplied, it passes raw INT32 parity and
   LittleBit two-stage <=3.5% relative RMS; the adapter process must open the
   inventoried NPU character node. Without it, report bring-up PARTIAL.
6. HIP compiles for gfx906, runtime identifies MI50 with >=28 GiB visible
   VRAM, standalone and LittleBit-shaped kernels pass exact INT32 CPU parity
   and <=3.5% FP32-relative RMS, and its process opens /dev/kfd plus a DRM
   render node.
7. Full logs, hashes, inventory and telemetry are retained.

The MI50 path is deliberately a direct HIP kernel test, not rocBLAS or a
full inference-engine test. AMD's current ROCm compatibility matrix marks
MI50/gfx906 unsupported in current official distributions; the project's
custom gfx906 ARM64 runtime is an experimental target and must be reported
as such. Do not promote this result to general ROCm compatibility.

The test is read-only with respect to system configuration. It does not
change PCIe, BAR, IOMMU, permissions, clocks, drivers or firmware. It does
not test concurrent accelerator contention or infer unified memory.


## RK3588 RKNPU QEMU SMP boundary

The current direct-kernel RKNPU smoke uses one QEMU vCPU with Linux `maxcpus=1 cpuidle.off=1`. The pinned RK3588 emulator does not supply a QEMU PSCI conduit or a direct-kernel secondary-core boot handler; its TF-A/PMU route is a separate firmware boot path. Keep this smoke explicitly single-core until that TF-A path is independently wired and tested. Do not raise `-smp` or claim SMP/PSCI/cpuidle qualification from the module-registration test.

Update 2026-12-22: the pinned emulator also supplies no PSCI conduit for the boot CPU in direct-kernel mode, so Linux's first PSCI SMC traps into empty EL3 vectors. The CI script now applies a labelled test-only patch that selects QEMU's built-in PSCI SMC conduit when `-kernel` is used without `-bios`. It also models PMU parent gating: npu gates nputop/npu1/npu2, and vcodec gates venc0/venc1/rkvdec0/rkvdec1. Both are emulator modelling assumptions, not RK3588 silicon or TF-A behaviour. The smoke stays single-core; QEMU's built-in PSCI is not a qualification of TF-A, SMP, CPU idle or suspend.


## 2026-12-21 — constrain RK3588 direct-kernel smoke to real low-RAM window

The pinned RK3588 QEMU machine maps low RAM below `0xF0000000`, reserves `0xF0000000–0xFFFFFFFF` for device apertures, and maps additional RAM at/above 4 GiB. Generic QEMU `arm_load_dtb()` replaces root memory nodes with a single contiguous range sized to `ram_size`. A 4 GiB direct-kernel configuration therefore gives Linux a DTB memory range that includes the low device hole.

The RKNPU smoke now limits the synthetic guest to 3,800 MiB (end-exclusive `0xED800000`), 40 MiB below the device aperture, and records that limited memory topology in the QEMU manifest. This is a test-only environment change. It does not modify the production kernel, Orange Pi DTB, image or upstream emulator, and it does not expose the RK3588 high-memory remap or prove the full 16 GiB memory topology.

Exact-head run [#50769756590](https://github.com/HelaFaye/Carbide/actions/runs/50769756590) is the validation gate for the experiment. Do not mark the QEMU boot issue resolved until the initramfs PASS marker, module registration and PCIe test evidence all appear at the exact head. The x0 value from the earlier `DC ZVA` fault is a virtual address and is not, by itself, proof of the physical address involved.
