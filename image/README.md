# Carbide image composition

This directory owns the integration layer that turns the pinned MI50 platform
base into a Carbide image. The platform builder remains in the
`platform/mi50-arm` submodule; this repository intentionally uses a small
adapter rather than copying its Armbian/ROCm build scripts.

## Product image profiles

The finished **standalone Carbide image is the default product**. It must
include the full local Studio/workbench and control plane, worker integration,
authenticated gateway and selected hardware-specific engine/runtime set.
The current MI50 platform builder emits only a platform base; it is not yet a
complete standalone Carbide image.

The optional **Proxmox host profile** adds reviewed source-built PVE runtime
and Proxmox web dashboard packages for an Armbian-based PVE host. Keep kernel,
firmware and driver ownership with the platform integration. Do not replace
the Armbian kernel with Proxmox's kernel or install prebuilt Proxmox .debs as
a fallback. Classic dashboard, widget toolkit, translations/help, noVNC/xterm
console and mobile PWA remain explicit source-build/artifact-audit targets.

The optional **Proxmox worker guest profile** is smaller: worker agent,
assigned inference backends, gateway, model access and exact runtime
libraries/device nodes only. It does not install Studio. A separate management
guest may run on the same physical PVE host, or Studio may live on another
machine; neither requires a dedicated separate server.

The standalone image must not depend on PVE packages, PVE API credentials or
a Proxmox host. Conversely, a Proxmox worker guest must not carry the full
workbench dependency tree merely to keep management features available.

## Build the current platform base

For the three retained source clones and the optional external containerd store,
use the canonical [local build runbook](../docs/LOCAL-BUILD.md). It documents
`scripts/build-local.sh`, source-path arguments, immutable pin checks, per-repo
build directories, and explicit `docker-armbian` activation. The steps below
remain the lower-level adapter and MI50 builder reference.

The lower-level `image/build-platform-base.sh` adapter does not invoke the
cross-repository pre-build test gate. For a local image build, use
`scripts/build-local.sh`; its `image` and `build` modes enforce the gate
after non-building preflight and prefix validation. Do not use the direct
adapter examples below to bypass the gate.

First run the pinned-source tests independently (no Docker/containerd action):

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
bash "$VOL/Carbide/scripts/build-local.sh" \
  --carbide-source "$VOL/Carbide" \
  --mi50-source "$VOL/mi50-arm" \
  --omnicortex-source "$VOL/OmniCortex" \
  --builder-root "$VOL/mi50-arm/build" test
```

Then build the image using the already validated ROCm prefix:

```bash
bash "$VOL/Carbide/scripts/build-local.sh" \
  --carbide-source "$VOL/Carbide" \
  --mi50-source "$VOL/mi50-arm" \
  --omnicortex-source "$VOL/OmniCortex" \
  --builder-root "$VOL/mi50-arm/build" \
  --containerd-root "$VOL/docker-root" image
```

The `image` mode repeats the test gate automatically before invoking the
MI50 image builder. It reuses the ROCm prefix only when its manifest and full
`PREFIX_INPUTS_SHA` match. Use `build` instead of `image` when you also
need the explicit Armbian patch-validation stage; both modes run the gate.
Neither mode rebuilds ROCm implicitly.  bash image/build-platform-base.sh all --check-only
```

Both modes enforce the same immutable source policy: the selected checkout's
`HEAD` must exactly match the `platform/mi50-arm` gitlink recorded by the
current Carbide `HEAD`. A separate path is a source-location override, not a
pin override. The adapter fails closed on a mismatched SHA, a non-Git path, a
repository subdirectory, or a missing builder. It forwards all other arguments
to the selected platform builder.

Set `MI50_BUILDER_ROOT` to a persistent directory with at least 120 GiB
free. The build host must be x86-64 Linux with at least 24 GiB RAM, Docker,
the documented Clang/LLVM AMDGPU toolchain, QEMU AArch64 user-mode support,
sysroot bootstrap tools, and read-only image-audit mount privileges. If
Docker storage is on a separate filesystem, it needs at least 50 GiB free.

### Use the retained source repositories and their own build directories

A second clone is not required. For a maintainer who already has the Carbide,
MI50 and OmniCortex repositories on the same volume, use those exact source
directories and keep generated output under each repository's `build/`:

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
CARBIDE_SOURCE="$VOL/Carbide"
MI50_SOURCE="$VOL/mi50-arm"
OMNI_SOURCE="$VOL/OmniCortex"

CARBIDE_BUILD="$CARBIDE_SOURCE/build"
MI50_BUILDER_ROOT="$MI50_SOURCE/build"
OMNI_BUILD="$OMNI_SOURCE/build"
```

MI50 and OmniCortex already ignore their root `/build/` directories. Carbide's
generated integration directory should be excluded locally through
`.git/info/exclude` (not by adding build artifacts to tracked source).
Inspect branch, HEAD and `git status --short` in all three existing
repositories before changing refs. The MI50 checkout must match the exact
`platform/mi50-arm` gitlink in Carbide HEAD. The Carbide adapter enforces that
equality when given `--platform-source "$MI50_SOURCE"`.

The platform builder stores its Armbian worktrees, ROCm cross-build prefix,
manifests, reports, logs and image assets under `$MI50_BUILDER_ROOT`. For
this platform-base stage, OmniCortex is not built; `$OMNI_BUILD` is reserved
for its own later build. `$CARBIDE_BUILD` is reserved for integration
manifests and full Carbide image-composition outputs.

With the retained Carbide source tree at the pinned integration revision,
run from that repository root:

```bash
cd "$CARBIDE_SOURCE"
MI50_BUILDER_ROOT="$MI50_BUILDER_ROOT" \\
  bash image/build-platform-base.sh \\
    --platform-source "$MI50_SOURCE" all --check-only

MI50_BUILDER_ROOT="$MI50_BUILDER_ROOT" \\
  bash image/build-platform-base.sh \\
    --platform-source "$MI50_SOURCE" all --no-publish
```

For the current continuation, preserve the already verified ROCm prefix.
Run `patch` mode first. Then inspect the existing prefix manifest and use
`image` mode only when ROCm version, `PREFIX_INPUTS_SHA`, and Armbian ref
match. Do not use `all` or `rocm` merely to get past a missing or mismatched
manifest; report the exact provenance failure before considering a rebuild.
The platform build creates an MI50 **platform base image** with the core
ROCm/HIP runtime. It does not yet install Carbide's Go gateway, the pinned MX
inference engine, or OmniCortex Studio. Consequently, it is not a complete
Carbide release.

The current Carbide integration branch pins
`platform/mi50-arm` to `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the exact
head of MI50 diagnostics PR [#9](https://github.com/HelaFaye/mi50-arm/pull/9),
based on the reviewed Resolute image-builder branch from PR #5. Exact-head
standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed ShellCheck, cross-agent rocminfo diagnostics (including override
clearing and same-agent gfx906/GPU matching), ROCm cross-build regressions,
the ARM64 Resolute customizer and Linux v6.18 ARM64 AMDGPU TTM object
compilation. The separate gfx906 compile workflow
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
passed gfx906 HSACO/bitsandbytes compilation and x86-64/AArch64 libdrm checks;
its self-hosted physical MI50 job was skipped.

The prior local image attempt stopped before Armbian kernel/rootfs compilation
because the contextual patch failed against the exact pinned
`mountpoints.sh` source; the previous synthetic fixture had not caught it.
The corrected regression downloads the real file at
`db15c9ea657a9723dfb62d0c862d17a33987d12a`, requires the complete removed
line to occur exactly once, and verifies application, one-line-only change
and reverse application. The builder uses the resulting zero-context patch
with `git apply --unidiff-zero`. Armbian's Linux `.tmp` is a bind mount
backed by a host tmpfs with `dev,exec,nosuid`; external filesystem and
Docker data-root mount flags are not changed.

A previous attempt stopped before Armbian kernel/rootfs compilation because
the contextual patch did not match the exact pinned `mountpoints.sh` source.
The corrected patch is verified against the pinned Armbian revision and is
exposed as the dedicated `patch` mode. Do not infer current builder-cache
availability from that historical attempt: the local build runbook's
`preflight` checks the actual prefix marker, and the MI50 image builder
verifies the full `PREFIX_INPUTS_SHA` before reuse. Local Armbian patch
validation, image assembly, and physical hardware qualification remain
unperformed until run on the maintainer's host. Physical Orange Pi boot,
MI50 PCIe/KFD, HIP correctness, parity and inference soak remain separate
gates. MI50 image-builder PR #5 remains open and unmerged; diagnostics PR #9 is also open against the image-builder feature branch.

Before image mode reuses a cached ROCm prefix, the MI50 builder validates the
manifest's ROCm version, cross-build input hash, exact MI50 source commit and
Armbian framework ref. A cache created from another MI50 commit or Armbian
ref must be recertified with ROCm mode first. The adapter verifies the selected
source SHA against the Carbide gitlink. It defaults to the submodule, but also
accepts `--platform-source DIR` or `MI50_PLATFORM_SOURCE_DIR` for a separate
local checkout; this does not bypass or change the pin.

## Remaining image integration

1. **Standalone default:** compile/install the gateway and pinned engine,
   package the complete core/no-PyTorch Studio/workbench, and retain the
   separate service identities, credentials, state, worker and device policy.
2. Add capability-selected backends for CPU, MI50, RK3588 NPU and Mali only
   after each driver's userspace, model format, operator coverage and physical
   correctness/performance gates are satisfied.
3. **Optional Proxmox host:** install the source-built PVE runtime and dashboard
   package set on the PVE host. The dashboard build plan explicitly targets
   `proxmox_ve_host`; do not copy PVE UI/console packages into standalone or
   worker images.
4. **Optional Proxmox worker:** package only its worker agent, selected engine
   runtime, gateway as needed, model access and exact device nodes/libraries.
   Exclude Studio and general workbench dependencies.
5. **Optional Proxmox controller:** package Studio separately for a
   management LXC/VM on the same physical PVE machine or for another host.
   It does not need GPU passthrough; use a separately scoped PVE API identity
   for guest lifecycle operations.
6. Audit each artifact separately for ELF/Python dependencies, package
   destinations, ownership/modes, systemd syntax, API bind/auth defaults and
   secret absence. Produce separate standalone, PVE-host, worker and
   controller manifests/hashes.


The exact-head Carbide CI run
[47426980019](https://github.com/HelaFaye/Carbide/actions/runs/47426980019)
passed on `6fe115578931b20469072b8c8f01bb65407e0a48`. This includes the
standalone-checkout adapter regression tests and the static ARM64 gateway
build. It does not constitute a ROCm prefix build, image assembly, or physical
GPU qualification.


## Latest CI status — 2026-12-11

MI50 PR #9's exact-head standard CI [48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
and gfx906 compile CI [48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
both passed. The self-hosted physical MI50 job was skipped.

Carbide exact-head run [48912366931](https://github.com/HelaFaye/Carbide/actions/runs/48912366931)
passed Gateway tests/ARM64 cross-build and Linux 6.18 RKNPU MODPOST. Its
independent offline RKNPU sanitizer suite failed MEM_SYNC cases 14–16
(`ret=-22`); this does not affect the ROCm diagnostic path.

OmniCortex PR #43's browser test needed two follow-up fixes: synchronizing the
advanced-option DOM with the API schema, and parsing Playwright response bodies
outside response-event callbacks. The latest test commit is
`2ea8665da49709e4696b9b079814322d79e99386`; its exact-head CI is pending.
