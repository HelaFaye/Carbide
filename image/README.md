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


## OmniCortex in the image

Image builds (`all`, `image`) add Carbide's own layer through the MI50 core's
hash-verified downstream contract. `build-platform-base.sh` archives the
`workbench/omnicortex` gitlink commit (`git archive`) as the payload, and
`carbide-customize-image.sh` runs in the image chroot after the MI50 core
customizer. It:

- installs that exact OmniCortex tree read-only at `/opt/carbide/omnicortex`
  and records its commit in `.carbide-omnicortex-commit`. It checks the tree's
  `VERSION` file (OmniCortex v0.1.2 and later) is `X.Y.Z`; older pins show as
  `unversioned`;
- builds the no-PyTorch core environment at `/opt/carbide/venv-omnicortex`
  from OmniCortex's `requirements-core.txt`, the path `carbide-studio.service`
  expects;
- installs `omnicortex-setup`, which copies that tree to the user's home and
  runs OmniCortex's own installer (`--profile`, `--deploy standalone|proxmox`).
  `omnicortex-setup --version` prints the version and commit in the image.

The MI50 image manifest records the Carbide commit, hook SHA-256 and payload
SHA-256. Services stay disabled until the gateway and engine are in the image.
The build refuses an uncommitted Carbide tree.

`scripts/check-omnicortex-in-image.sh` runs the OmniCortex installer inside an
already-built image's own ARM64 userland (systemd-nspawn with a throwaway
overlay and QEMU user emulation) without booting or modifying the image.

## Build the current platform base

This deliverable is the MI50/Resolute **platform base**, not yet the complete
standalone Carbide image or the optional Proxmox host/worker profiles. Use the
canonical [local build runbook](../docs/LOCAL-BUILD.md) and
`scripts/build-local.sh`. It validates the three separate source clones
against the exact Carbide gitlinks and keeps each project's generated output
in its own `build/` directory.

### Mandatory pre-build test gate

Do not invoke the lower-level `image/build-platform-base.sh` adapter directly
for a local image build: that internal adapter does not execute the
cross-repository test gate. The supported sequence is:

1. Run the standalone test gate. It does not inspect or switch Docker.
2. Run `image` to reuse an existing validated ROCm prefix, or `build` when
   Armbian patch validation must also be performed. Both modes run the gate
   again after read-only preflight and prefix-manifest validation, before any
   patch or image writes.
3. Inspect the retained transcript under `Carbide/build/test-reports/` and
   the MI50 image report under the MI50 builder root.

Example using the retained source clones:

```bash
VOL=/path/to/build-volume   # the external drive holding the Carbide, mi50-arm and OmniCortex clones
CARBIDE_SOURCE="$VOL/Carbide"
MI50_SOURCE="$VOL/mi50-arm"
OMNICORTEX_SOURCE="$VOL/OmniCortex"

sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \\
  --carbide-source "$CARBIDE_SOURCE" \\
  --mi50-source "$MI50_SOURCE" \\
  --omnicortex-source "$OMNICORTEX_SOURCE" \\
  --builder-root "$MI50_SOURCE/build" test

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \\
  --carbide-source "$CARBIDE_SOURCE" \\
  --mi50-source "$MI50_SOURCE" \\
  --omnicortex-source "$OMNICORTEX_SOURCE" \\
  --builder-root "$MI50_SOURCE/build" \\
  --containerd-root "$VOL/containerd-root" image
```

The gate requires Git, Bash, Python/pytest, ShellCheck, Go, a C compiler,
`readelf`, and non-interactive sudo. Its systemd fixture also needs
`systemd-sysusers` and `systemd-tmpfiles`. It runs the MI50 fake-sysfs
KFD/rocminfo, gfx906 build-plan/source-safety, ARM64 cross-build regression,
image-preparation/ELF/release-policy and Docker/containerd fixtures; Carbide
Gateway/service identity/device-policy/source-pin/NPU discovery and telemetry,
adapter and local-build tests; and accelerator inventory/installer tests
against the exact pinned OmniCortex workbench revision. The MI50
image-policy test makes one read-only fetch of the pinned Armbian source file
to prove the temporary-directory patch applies and reverses exactly.

The gate checks the separate source clones are clean and the MI50/OmniCortex
HEADs equal the immutable gitlinks before invoking tests. A failing test
prevents the actual patch/image adapter calls. The test log is retained
outside all three source trees.

### Separate exact-head CI requirements

For the MI50 gitlink
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, exact-head standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed ShellCheck, fake-sysfs diagnostics, image customizer fixtures and the
Linux 6.18 ARM64 AMDGPU TTM object compile. The separate gfx906 compile
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
passed gfx906 HSACO/bitsandbytes and x86-64/AArch64 libdrm checks; physical
MI50 CI was skipped.

OmniCortex resolver PR #43's code head
`2ea8665da49709e4696b9b079814322d79e99386` passed exact-head workflow
[48914114665](https://github.com/HelaFaye/OmniCortex/actions/runs/48914114665):
1,065 pytest tests, Browser UI, llama.cpp integration, Godot, Kivy and all
native installers passed. The pinned workbench remains at
`c310dbcb5194d4208024ae04e85b53da75ee555b`; advancing to PR #43 would import
500 commits and is a separate dependency review. The pre-build gate tests
the current pin, not the unpinned PR branch.

Carbide exact-head run
[48917887057](https://github.com/HelaFaye/Carbide/actions/runs/48917887057)
on `46fcb143107c946b68fa946ceb7a410e5e781b18` passed the
Gateway/race/static-analysis/source-pin/systemd/device-policy, NPU
discovery/telemetry, Proxmox planning, launcher and ARM64 cross-build job.
Its Linux 6.18 external RKNPU AArch64 module also passed MODPOST with zero
warnings (module SHA-256
`df38db497c2cabb3250e93fa0b7154a8d2e6a77a8c34a08ea9ed7abc58db6db1`;
[retained build report](https://github.com/HelaFaye/Carbide/actions/runs/48917887057/artifacts/16591588555)).
The separate offline RKNPU sanitizer suite failed MEM_SYNC cases 14–16
(`ret=-22`), tracked in [Carbide issue #4](https://github.com/HelaFaye/Carbide/issues/4).
The overall workflow is failed; the RKNPU candidate remains outside this
MI50 core-only artifact and is not represented as hardware-qualified.

### Image-integrity and hardware gates

The MI50 image builder reuses the existing ROCm prefix only when the manifest
and complete `PREFIX_INPUTS_SHA`, ROCm version and Armbian ref match. It then
builds the pinned Armbian kernel/rootfs and audits the mounted rootfs/image:
AArch64 ELF dependency closure and in-root symlinks, systemd/udev integration,
AMDGPU module presence, GPT/ext4 and Resolute identity, zstd integrity,
raw/compressed SHA-256, split reassembly and the alpha readiness manifest.
The core-only image may be alpha 70/100 after component compile and all image
integrity checks pass. It does not include the full OmniCortex Studio UI,
llama.cpp integration, or the experimental RKNPU candidate.

Physical promotion remains tied to the exact raw image SHA-256:
- Beta: 3/3 cold boots on the Orange Pi 5 Plus.
- Release candidate: 5/5 MI50 PCIe/driver/KFD cold starts, 10/10 HIP smokes,
  full GPU parity and a 30-minute inference soak.

Mock, x86, cross-compile and CI success are not physical boot or GPU
qualification. No direct image-adapter command is a substitute for the
supported `build-local.sh` path or its test gate.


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

MI50 PR #9 exact-head standard CI [48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
and gfx906 compile CI [48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
passed. The self-hosted physical MI50 job was skipped.

Carbide PR #3 exact-head workflow
[48917887057](https://github.com/HelaFaye/Carbide/actions/runs/48917887057)
completed with Gateway/ARM64 and Linux v6.18 RKNPU MODPOST jobs passing.
The RKNPU module linked with zero MODPOST warnings; SHA-256
`df38db497c2cabb3250e93fa0b7154a8d2e6a77a8c34a08ea9ed7abc58db6db1`.
The report is retained as
[artifact 16591588555](https://github.com/HelaFaye/Carbide/actions/runs/48917887057/artifacts/16591588555).
The independent offline ASan/UBSan MEM_SYNC suite failed cases 14–16
(`ret=-22`), so the overall workflow is failed. This RKNPU issue is tracked
separately in [Carbide issue #4](https://github.com/HelaFaye/Carbide/issues/4)
and does not qualify or block the MI50 core-only image.

OmniCortex PR #43 code head
`2ea8665da49709e4696b9b079814322d79e99386` passed exact-head workflow
[48914114665](https://github.com/HelaFaye/OmniCortex/actions/runs/48914114665).
The Carbide workbench pin remains unchanged pending a separate compatibility
review.

The maintainer's actual three-clone test gate, local Armbian patch validation,
image assembly/rootfs audit and physical boot/GPU qualification remain
pending. Hosted CI is not a substitute for those local and hardware gates.
