# Local build workflow (separate source clones)

This document is the operational record for the maintainer's local build host.
It deliberately uses the three existing source repositories as independent
Git clones. Do not create another Carbide or MI50 clone for image building.
The build launcher accepts each source path explicitly and verifies the
component commits against Carbide's immutable gitlinks before it starts.

## Source and build layout

The maintained source roots are:

| Component | Source checkout | Local build output |
| --- | --- | --- |
| Carbide integration | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/Carbide` | `Carbide/build/` |
| MI50 platform | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm` | `mi50-arm/build/` (Armbian worktrees, ROCm prefix, image and reports) |
| OmniCortex workbench | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/OmniCortex` | `OmniCortex/build/` |
| External Docker/containerd store | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/docker-root` | Managed by the host's `docker-armbian` / `docker-normal` profile switchers |

MI50 and OmniCortex already ignore their repository-root `/build/` directories.
Carbide's root build directory is excluded through that clone's
`.git/info/exclude`, so the local output policy does not add generated files or
machine-specific paths to tracked source. The launcher creates the three
`build/` directories, but does not build OmniCortex as an incidental part of the
MI50 platform-base build. Its build remains independently scoped.

The source clones remain independent. Carbide records MI50 and OmniCortex as
exact gitlinks. The launcher rejects a separate source checkout whose `HEAD`
differs from the corresponding gitlink, and rejects dirty component source
checkouts. It does not fetch, clone, switch branches, stash, reset, clean, or
rewrite any of the three repositories.

## One launcher for the local host

Run the launcher from any working directory; it resolves the three repositories
from the command-line arguments. The defaults are the paths in the table
above. Equivalent environment overrides are also available.

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
CARBIDE_SOURCE="$VOL/Carbide"
MI50_SOURCE="$VOL/mi50-arm"
OMNICORTEX_SOURCE="$VOL/OmniCortex"
CONTAINERD_ROOT="$VOL/docker-root"

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" \
  --switch-docker-armbian status
```

`status` checks that the three paths are Git repository roots, that all source
checkouts are clean, and that the MI50 and OmniCortex `HEAD` commits equal the
Carbide gitlinks. It prepares the ignored `build/` layout. With the containerd
options shown above, it also runs `docker-armbian`, waits for Docker to become
available, and verifies the active containerd daemon selected by `dockerd` is
using exactly `$VOL/docker-root`. A different active root causes a hard failure.

Use '--switch-docker-armbian' only when the external profile should be activated
now. Supplying `--containerd-root` without that switch verifies the profile
already active; it does not change the daemon. To return to the normal Docker
store after the build, run the host's `docker-normal` command. Neither the
launcher nor the MI50 builder writes `/etc/fstab`, creates a boot-time mount
dependency, changes the external filesystem's mount flags, or prunes either
Docker store.

## Build sequence and modes

First refresh the sudo ticket and run the non-building preflight:

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" preflight
```

The supported modes are:

| Mode | Action |
| --- | --- |
| `status` | Verify the three clones and pins; no Docker build action |
| `preflight` | Run MI50 `patch --check-only` and `image --check-only`; verify the ROCm prefix manifest exists |
| `test` | Run deterministic tests for the pinned sources; do not patch or assemble |
| `patch` | Run Armbian's kernel patch-stack validation only; no kernel compile, ROCm rebuild or image assembly |
| `image` | Reuse the validated ROCm prefix, run the test gate, then assemble and audit the platform image |
| `build` | Run the test gate, patch validation and image-only assembly; never rebuilds ROCm |

The recommended continuation with an already built ROCm prefix is:

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" patch

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" image
```

The `build` mode combines those last two operations. The lower-level MI50
builder validates the complete `PREFIX_INPUTS_SHA`, ROCm version, and Armbian
revision before reusing the prefix; the launcher performs an early manifest
shape/version check but does not replace that authoritative validation. If
prefix provenance does not match, stop and inspect the exact mismatch. Do not
silently rebuild ROCm to get around a cache error.

A deliberate full ROCm-plus-image rebuild is a separate, explicit operation:
run the MI50 builder's `all` mode only after confirming that the old prefix is
not suitable or has intentionally been retired. `all` has a 120 GiB builder
filesystem requirement; the current `build` mode reuses the existing prefix
and uses image-mode capacity requirements.

## External containerd storage profile

The host supports an on-demand Docker/containerd storage switch. Use
`--containerd-root "$VOL/docker-root" --switch-docker-armbian` to invoke the
installed `docker-armbian` profile switcher. The launcher then resolves the
containerd process serving `dockerd`, reads its `--root` argument or effective
containerd configuration, and requires the active root to match the requested
path before forwarding `MI50_CONTAINERD_ROOT` to the MI50 runner.

With Docker's containerd image store, image layers and snapshots can live under
the containerd root while Docker's data-root still holds daemon metadata and
volumes. The MI50 preflight therefore checks these separately: at least
50 GiB on an external containerd image/snapshot filesystem and at least 10 GiB
on a distinct Docker data-root. Patch-only mode requires 10 GiB on the external
containerd path. When either storage path shares the builder filesystem, the
builder-space requirement accounts for it. Without `MI50_CONTAINERD_ROOT`,
the original default remains: a separate Docker storage filesystem must have
50 GiB available for image mode.

The builder still uses Armbian's supported `PREFER_DOCKER=yes` path. Its
version-checked `.tmp` compatibility patch and dedicated host tmpfs avoid
changing the external volume's `nodev`/`noexec` mount options. The active
external profile is a runtime selection, not a permanent system configuration.

## Responsibilities and evidence boundaries

- `Carbide/build/` is reserved for integration manifests, cross-component
  assembly and later complete-product image outputs.
- `mi50-arm/build/` is the MI50 builder root for the current platform-base
  image. It stores its own Armbian worktrees, ROCm cross-build prefix, build
  logs, manifests, image and audit reports.
- `OmniCortex/build/` is reserved for OmniCortex's independent workbench build.
  It is not a dependency of the current MI50 platform-base stage and is not
  built by this launcher.
- The current MI50 platform-base image does not yet constitute the complete
  standalone Carbide product image. Gateway, pinned inference engine,
  OmniCortex Studio/workbench and the other integration layers remain separate
  composition work.

A successful source preflight, patch-stack application, cross-compile, image
assembly or filesystem audit is not physical Orange Pi boot, MI50 PCIe/KFD,
HIP correctness, NPU inference or performance qualification. Report each
qualification level separately. Keep the source commits and the final image
hash tied together in the generated manifests and logs.


## Test gate for the next build

Before running the image mode, the launcher now executes
`scripts/test-next-build.sh` against the three exact source clones. The
explicit `test` mode runs the same tests independently. Both `image` and
`build` require a passing gate after non-building builder/prefix checks and
before patch/image writes. A complete transcript is saved under
# Local build workflow (separate source clones)

This document is the operational record for the maintainer's local build host.
It deliberately uses the three existing source repositories as independent
Git clones. Do not create another Carbide or MI50 clone for image building.
The build launcher accepts each source path explicitly and verifies the
component commits against Carbide's immutable gitlinks before it starts.

## Source and build layout

The maintained source roots are:

| Component | Source checkout | Local build output |
| --- | --- | --- |
| Carbide integration | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/Carbide` | `Carbide/build/` |
| MI50 platform | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm` | `mi50-arm/build/` (Armbian worktrees, ROCm prefix, image and reports) |
| OmniCortex workbench | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/OmniCortex` | `OmniCortex/build/` |
| External Docker/containerd store | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/docker-root` | Managed by the host's `docker-armbian` / `docker-normal` profile switchers |

MI50 and OmniCortex already ignore their repository-root `/build/` directories.
Carbide's root build directory is excluded through that clone's
`.git/info/exclude`, so the local output policy does not add generated files or
machine-specific paths to tracked source. The launcher creates the three
`build/` directories, but does not build OmniCortex as an incidental part of the
MI50 platform-base build. Its build remains independently scoped.

The source clones remain independent. Carbide records MI50 and OmniCortex as
exact gitlinks. The launcher rejects a separate source checkout whose `HEAD`
differs from the corresponding gitlink, and rejects dirty component source
checkouts. It does not fetch, clone, switch branches, stash, reset, clean, or
rewrite any of the three repositories.

## One launcher for the local host

Run the launcher from any working directory; it resolves the three repositories
from the command-line arguments. The defaults are the paths in the table
above. Equivalent environment overrides are also available.

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
CARBIDE_SOURCE="$VOL/Carbide"
MI50_SOURCE="$VOL/mi50-arm"
OMNICORTEX_SOURCE="$VOL/OmniCortex"
CONTAINERD_ROOT="$VOL/docker-root"

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" \
  --switch-docker-armbian status
```

`status` checks that the three paths are Git repository roots, that all source
checkouts are clean, and that the MI50 and OmniCortex `HEAD` commits equal the
Carbide gitlinks. It prepares the ignored `build/` layout. With the containerd
options shown above, it also runs `docker-armbian`, waits for Docker to become
available, and verifies the active containerd daemon selected by `dockerd` is
using exactly `$VOL/docker-root`. A different active root causes a hard failure.

Use '--switch-docker-armbian' only when the external profile should be activated
now. Supplying `--containerd-root` without that switch verifies the profile
already active; it does not change the daemon. To return to the normal Docker
store after the build, run the host's `docker-normal` command. Neither the
launcher nor the MI50 builder writes `/etc/fstab`, creates a boot-time mount
dependency, changes the external filesystem's mount flags, or prunes either
Docker store.

## Build sequence and modes

First refresh the sudo ticket and run the non-building preflight:

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" preflight
```

The supported modes are:

| Mode | Action |
| --- | --- |
| `status` | Verify the three clones and pins; no Docker build action |
| `preflight` | Run MI50 `patch --check-only` and `image --check-only`; verify the ROCm prefix manifest exists |
| `test` | Run deterministic tests for the pinned sources; do not patch or assemble |
| `patch` | Run Armbian's kernel patch-stack validation only; no kernel compile, ROCm rebuild or image assembly |
| `image` | Reuse the validated ROCm prefix, run the test gate, then assemble and audit the platform image |
| `build` | Run the test gate, patch validation and image-only assembly; never rebuilds ROCm |

The recommended continuation with an already built ROCm prefix is:

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" patch

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" \
  --containerd-root "$CONTAINERD_ROOT" image
```

The `build` mode combines those last two operations. The lower-level MI50
builder validates the complete `PREFIX_INPUTS_SHA`, ROCm version, and Armbian
revision before reusing the prefix; the launcher performs an early manifest
shape/version check but does not replace that authoritative validation. If
prefix provenance does not match, stop and inspect the exact mismatch. Do not
silently rebuild ROCm to get around a cache error.

A deliberate full ROCm-plus-image rebuild is a separate, explicit operation:
run the MI50 builder's `all` mode only after confirming that the old prefix is
not suitable or has intentionally been retired. `all` has a 120 GiB builder
filesystem requirement; the current `build` mode reuses the existing prefix
and uses image-mode capacity requirements.

## External containerd storage profile

The host supports an on-demand Docker/containerd storage switch. Use
`--containerd-root "$VOL/docker-root" --switch-docker-armbian` to invoke the
installed `docker-armbian` profile switcher. The launcher then resolves the
containerd process serving `dockerd`, reads its `--root` argument or effective
containerd configuration, and requires the active root to match the requested
path before forwarding `MI50_CONTAINERD_ROOT` to the MI50 runner.

With Docker's containerd image store, image layers and snapshots can live under
the containerd root while Docker's data-root still holds daemon metadata and
volumes. The MI50 preflight therefore checks these separately: at least
50 GiB on an external containerd image/snapshot filesystem and at least 10 GiB
on a distinct Docker data-root. Patch-only mode requires 10 GiB on the external
containerd path. When either storage path shares the builder filesystem, the
builder-space requirement accounts for it. Without `MI50_CONTAINERD_ROOT`,
the original default remains: a separate Docker storage filesystem must have
50 GiB available for image mode.

The builder still uses Armbian's supported `PREFER_DOCKER=yes` path. Its
version-checked `.tmp` compatibility patch and dedicated host tmpfs avoid
changing the external volume's `nodev`/`noexec` mount options. The active
external profile is a runtime selection, not a permanent system configuration.

## Responsibilities and evidence boundaries

- `Carbide/build/` is reserved for integration manifests, cross-component
  assembly and later complete-product image outputs.
- `mi50-arm/build/` is the MI50 builder root for the current platform-base
  image. It stores its own Armbian worktrees, ROCm cross-build prefix, build
  logs, manifests, image and audit reports.
- `OmniCortex/build/` is reserved for OmniCortex's independent workbench build.
  It is not a dependency of the current MI50 platform-base stage and is not
  built by this launcher.
- The current MI50 platform-base image does not yet constitute the complete
  standalone Carbide product image. Gateway, pinned inference engine,
  OmniCortex Studio/workbench and the other integration layers remain separate
  composition work.

A successful source preflight, patch-stack application, cross-compile, image
assembly or filesystem audit is not physical Orange Pi boot, MI50 PCIe/KFD,
HIP correctness, NPU inference or performance qualification. Report each
qualification level separately. Keep the source commits and the final image
hash tied together in the generated manifests and logs.


## Test gate for the next build

Before running the image mode, the launcher now executes
`scripts/test-next-build.sh` against the three exact source clones. The
explicit `test` mode runs the same tests independently. Both `image` and
`build` require a passing gate after non-building builder/prefix checks and
before patch/image writes. A complete transcript is saved under

The gate covers:

- MI50 ShellCheck, fake-sysfs KFD/rocminfo diagnostics, CPU and GPU CLI
  fixtures, Armbian/ROCm integration, gfx906 build-plan/source-safety,
  ARM64 cross-build regression fixtures, Resolute ELF dependency closure,
  image preparation/idempotency, rebuild policy and containerd storage.
- Carbide Go race/unit tests and `go vet`, linked-host credential tests,
  systemd identity and MI50 device policy, source-pin policy, RK3588 NPU
  discovery/telemetry, image adapter and local-build/containerd tests.
- The exact pinned OmniCortex accelerator inventory and installer GPU probe.
  The entire workbench is not built in this platform-base stage.

The native Resolute ARM64 customizer, gfx906 HSACO/bitsandbytes compiler, and
Linux 6.18 ARM64 AMDGPU TTM compile are still mandatory exact-head MI50 CI
jobs. The builder itself runs the full Armbian kernel/rootfs build and audits
the final mounted image, including AArch64 ELF dependency closure,
systemd/udev integration, raw/compressed hashes, split reassembly and alpha
readiness policy.

The current core-only image remains alpha 70/100 until physical evidence is
collected against the exact image SHA-256: 3/3 Orange Pi cold boots, 5/5 MI50
PCIe/driver/KFD cold starts, 10/10 HIP smoke passes, GPU parity and a
30-minute inference soak. The existing offline RKNPU MEM_SYNC failures in
cases 14–16 (`ret=-22`) block any future NPU-enabled product image; RKNPU is
not included in this MI50 core-only artifact.


### Build-gate host prerequisites

The test gate fails early unless the host has `git`, `bash`, `python3`
with `pytest`, `shellcheck`, Go, `cc`, `readelf`, and non-interactive
`sudo`. The service-layout test also requires `systemd-sysusers` and
`systemd-tmpfiles`. Refresh sudo authentication with `sudo -v` before
running the gate. The MI50 image-policy test makes one read-only request for
the exact Armbian source file at the pinned commit; the other fixtures use
local sources and synthetic hardware.


The standalone `test` mode does not inspect, start or switch Docker/containerd.
Do not pass `--containerd-root` or `--switch-docker-armbian` to this mode;
those options belong to the later image/patch build stages.
