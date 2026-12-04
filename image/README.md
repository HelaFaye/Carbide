# Carbide image composition

This directory owns the integration layer that turns the pinned MI50 platform
base into a Carbide image. The platform builder remains in the
`platform/mi50-arm` submodule; this repository intentionally uses a small
adapter rather than copying its Armbian/ROCm build scripts.

## Build the current platform base

Initialize the exact source pins first:

```bash
git submodule update --init --recursive
```

Run a read-only preflight:

```bash
bash image/build-platform-base.sh all --check-only
```

Build the ARM64 ROCm/HIP core prefix and Resolute Orange Pi 5 Plus image:

```bash
bash image/build-platform-base.sh all
```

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
`platform/mi50-arm` to `5e3a328d34dfed43a975381967cc2d2a59d57e16`, which includes
the reviewed local builder from MI50 platform PR #5, now ready for review.
Its exact-head source CI passed: shell/static regression suite, image/rootfs
fixtures, native ARM64 Resolute customizer, and ARM64 Linux 6.18 AMDGPU TTM
compile. The separate gfx906 compile lane also passed. The self-hosted MI50
runtime job was skipped. The adapter also verifies that the checked-out submodule SHA matches the gitlink in the current Carbide commit; it fails closed on a missing builder or mismatched source pin.

## Remaining image integration

1. Compile and install the static ARM64 Carbide gateway.
2. Build and pin the ARM64 HIP inference engine; audit CLI/socket/API behaviour.
3. Create a hash-locked ARM64 core/no-PyTorch OmniCortex environment.
4. Install the three systemd units, sysusers/tmpfiles policy, device rules,
   independent runtime credentials, and protected model/cache paths.
5. Audit ELF dependencies, ownership/modes, systemd syntax, startup ordering,
   model-path policy, API bind/auth defaults, and secret absence in the final
   rootfs.
6. Produce the complete component/provenance manifest and image SHA-256.
