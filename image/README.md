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

The default source is the pinned `platform/mi50-arm` submodule:

```bash
git submodule update --init platform/mi50-arm
bash image/build-platform-base.sh all --check-only
bash image/build-platform-base.sh all
```

A separate local checkout can be selected without initializing that submodule.
Pass its repository root explicitly:

```bash
bash image/build-platform-base.sh \
  --platform-source /absolute/path/to/mi50-arm \
  all --check-only

bash image/build-platform-base.sh \
  --platform-source /absolute/path/to/mi50-arm \
  all
```

The environment-variable equivalent is:

```bash
MI50_PLATFORM_SOURCE_DIR=/absolute/path/to/mi50-arm \
  bash image/build-platform-base.sh all --check-only
```

Both modes enforce the same immutable source policy: the selected checkout's
`HEAD` must exactly match the `platform/mi50-arm` gitlink recorded by the
current Carbide `HEAD`. A separate path is a source-location override, not a
pin override. The adapter fails closed on a mismatched SHA, a non-Git path, a
repository subdirectory, or a missing builder. It forwards all other arguments
to the selected platform builder.

Set `MI50_BUILDER_ROOT` to a persistent volume with at least 120 GiB free.
The build host must be x86-64 Linux with at least 24 GiB RAM, Docker, the
documented Clang/LLVM AMDGPU toolchain, QEMU AArch64 user-mode support, sysroot
bootstrap tools, and read-only image-audit mount privileges. If Docker storage
is on a separate filesystem, it needs at least 50 GiB free as well.

The platform build emits its logs, manifests, hashes, and image assets under
the external builder root, not inside the Git checkout. It creates an MI50
**platform base image** with the core ROCm/HIP runtime. It does not yet install
Carbide's Go gateway, the pinned MX inference engine, or OmniCortex Studio.
Consequently, this is not a complete Carbide release.

The current Carbide integration branch pins
`platform/mi50-arm` to `ed4fa7ee3a93e407b2991cbb9065237d8b430e73`, an immutable exact-head revision of
MI50 platform PR #5. Exact-head normal CI
[47690586532](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586532)
passed, including the Armbian Docker `.tmp` mount compatibility checks,
ARM64 Resolute customizer and Linux 6.18 AMDGPU TTM compile. The gfx906
compile workflow
[47690586187](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586187)
is still running; x86-64 and AArch64 libdrm compile jobs passed, while the
gfx906 HSACO/bitsandbytes job is pending. The physical-MI50 job is skipped.

The first image build stopped before kernel/rootfs compilation because the
external ext4 filesystem and Docker data root are mounted `nodev,nosuid`.
The new MI50 builder patch changes only Armbian's Linux `.tmp` Docker
mountpoint to a host bind mount backed by a dedicated `dev,exec,nosuid`
tmpfs. It checks the tmpfs options before launch and requires Armbian's
in-container `.tmp` mount check to pass in the build log. The temporary
mount and patch are cleaned up after compilation. The SSD and Docker
data-root mount flags remain unchanged.

The local ROCm 6.3.3 ARM64 prefix was successfully built and verified under
the preceding MI50 source pin `59233334f4f34b291b4aec3fbd47120c4683b745`.
Its manifest still names that preceding commit, so run ROCm mode once more
to refresh exact-source provenance for the current gitlink before image mode.
The cross-build input hash and Armbian framework ref are unchanged. No MI50
hardware lane is claimed. The PR remains open and unmerged; this gitlink
records the reviewed commit without following the branch head.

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
