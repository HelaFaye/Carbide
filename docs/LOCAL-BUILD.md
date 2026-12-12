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
| MI50 platform pin | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm-carbide-pin` (detached, exact gitlink) | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm/build/` (Armbian worktrees, ROCm prefix, image and reports) |
| OmniCortex workbench | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/OmniCortex` | `OmniCortex/build/` |
| External Docker/containerd store | `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/containerd-root` | Managed by the host's `docker-armbian` / `docker-normal` profile switchers |

MI50 and OmniCortex already ignore their repository-root `/build/` directories.
Carbide's root build directory is excluded through that clone's
`.git/info/exclude`, so the local output policy does not add generated files or
machine-specific paths to tracked source. The launcher creates the three
`build/` directories, but does not build OmniCortex as an incidental part of the
MI50 platform-base build. Its build remains independently scoped.

The source clones remain independent. Carbide records MI50 and OmniCortex as
exact gitlinks. Keep the ordinary MI50 developer checkout at `$VOL/mi50-arm`
separate; use the existing detached Git worktree at
`$VOL/mi50-arm-carbide-pin` for the exact Carbide pin. Its builder output can
still be directed to the existing `$VOL/mi50-arm/build` directory. The launcher rejects a separate source checkout whose `HEAD`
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
MI50_SOURCE="$VOL/mi50-arm-carbide-pin"
OMNICORTEX_SOURCE="$VOL/OmniCortex"
CONTAINERD_ROOT="$VOL/containerd-root"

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
using exactly `$VOL/containerd-root`. A different active root causes a hard failure.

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
| `patch` | Run Armbian's noninteractive `kernel-patches-to-git` patch-stack validation with fail-closed log inspection; no kernel compile, ROCm rebuild or image assembly |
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
shape/version check but does not replace that authoritative validation. New
prefixes use path-independent v2 input digests. The one existing unversioned
prefix is accepted only through the validated Carbide adapter, with the exact
original MI50 source commit, pinned ROCm/Armbian versions, historical
`$CARBIDE_SOURCE/platform/mi50-arm` label, and a freshly recomputed matching
v1 digest. The verifier reads the manifest and source inputs without modifying
the cache. If any check fails, stop and inspect the exact mismatch. Do not
silently rebuild ROCm to get around a cache error.

A deliberate full ROCm-plus-image rebuild is a separate, explicit operation:
run the MI50 builder's `all` mode only after confirming that the old prefix is
not suitable or has intentionally been retired. `all` has a 120 GiB builder
filesystem requirement; the current `build` mode reuses the existing prefix
and uses image-mode capacity requirements.

## External containerd storage profile

The host supports an on-demand Docker/containerd storage switch. Use
`--containerd-root "$VOL/containerd-root" --switch-docker-armbian` to invoke the
installed `docker-armbian` profile switcher. The launcher then resolves the
containerd process serving `dockerd`, reads its `--root` argument or effective
containerd configuration, and requires the active root to match the requested
path before forwarding `MI50_CONTAINERD_ROOT` to the MI50 runner. The
expected external store in the current host layout is `$VOL/containerd-root`;
a directory name alone is not proof that Docker selected it. After profile
activation, independently inspect the live daemon:

```bash
python3 "$CARBIDE_SOURCE/scripts/inspect-containerd-root.py" \
  --proc-root /proc \
  --containerd-bin "$(command -v containerd)"
```

The command prints the selected containerd PID and canonical root. Compare
that root with `$CONTAINERD_ROOT`; do not confuse it with the distinct path
reported by `docker info --format '{{.DockerRootDir}}'`. The launcher runs
this read-only process inspection through `sudo -n`, because root-owned
daemon command lines may be protected by procfs/ptrace permissions; refresh
the sudo ticket with `sudo -v` before preflight. The daemon-owned
containerd directory may not be searchable by the ordinary build user. The
launcher and MI50 storage helper therefore canonicalize it without changing
into it; privileged `stat`/`df` checks perform the capacity inspection.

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


## Test gate and current maintainer-host result

The standalone pinned-source test gate has now passed on the maintainer's
Arch host. Its test-only invocation deliberately omitted Docker/containerd
options; it did not inspect or change either Docker storage profile.

Before running the image mode, the launcher now executes
`scripts/test-next-build.sh` against the three exact source clones. The
explicit `test` mode runs the same tests independently. Both `image` and
`build` require a passing gate after non-building builder/prefix checks and
before patch/image writes. A complete transcript is saved under
`Carbide/build/test-reports/`.

Run the gate independently before reserving image-build resources:

```bash
sudo -v
sudo -n true

bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$MI50_SOURCE/build" test
```

The launcher still verifies all three source trees are clean and that both
component HEADs exactly match the Carbide gitlinks. This test-only invocation
does not inspect or switch Docker/containerd.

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

### Latest maintainer-host result (2026-12-11)

The exact pinned-source run completed with **29 test groups passed, 0 failed**.
The CLR version-script regression was conditionally skipped because
`MI50_CLR_SOURCE` is unset until the later HIP build stage. Both pinned
OmniCortex pytest groups passed; pytest emitted an upstream AnyIO deprecation
warning, not a test failure.

Source revisions used:

- Carbide: `62e8feb96c62dcb9e2ad2c90b7c53cb32da3542e`
- MI50: `869820ec8d86703932b70bba48bc86e854b5738e`
- OmniCortex: `c310dbcb5194d4208024ae04e85b53da75ee555b`

Full transcript:
`$VOL/Carbide/build/test-reports/next-build-20261212T052556Z-435520.log`.

The next operation is patch-only validation, not image assembly. Refresh sudo,
then pass the already-active external containerd root so the launcher verifies
the daemon's actual root before invoking the MI50 runner:

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_SOURCE" \
  --omnicortex-source "$OMNICORTEX_SOURCE" \
  --builder-root "$VOL/mi50-arm/build" \
  --containerd-root "$VOL/containerd-root" patch
```

Patch mode performs the non-building patch preflight and then invokes
Armbian's noninteractive `kernel-patches-to-git` command through the pinned
MI50 runner. Do not use Armbian's `kernel-patch` command for this purpose:
that command opens an interactive patch-authoring loop. The runner explicitly
disables Armbian's optional remote-push settings and parses its ANSI log,
requiring source/family and patch-only completion markers while rejecting
reported patch failures. Armbian creates local patch commits only in its
isolated kernel worktree. Patch mode does not rerun the standalone test gate,
compile the kernel, rebuild ROCm, or assemble an image.

The existing ROCm prefix's legacy `PREFIX_INPUTS_SHA` has now been
reproduced with its original source-path label, and the build script plus all
nine referenced patch files are unchanged between the original manifest
source and the reviewed MI50 pin. The image runner still needs a tested,
fail-closed compatibility path for that historical absolute-path hash before
image mode can reuse the prefix. Do not rebuild, rewrite or discard the
existing prefix to bypass that provenance check.


### Source-tree cleanliness during Python tests

The pinned-source gate executes Python tests from the source worktrees.
It sets `PYTHONDONTWRITEBYTECODE=1` so those tests do not create untracked
`__pycache__` directories that would make the subsequent clean-source
preflight fail. Keep the clean-tree check enabled; do not work around test
artifacts by weakening that check or by cleaning arbitrary untracked files.


The platform adapter also supplies the historical
`$CARBIDE_SOURCE/platform/mi50-arm` path label needed to revalidate the
existing unversioned ROCm prefix manifest. It passes this label only after
confirming the selected MI50 checkout's HEAD equals the immutable gitlink.
The MI50 provenance verifier recomputes the digest from the selected checkout's
actual build script and patch bytes; the label is only a compatibility input
for the old path-dependent digest, not a path from which files are read.
Newly built prefixes use a path-independent v2 digest.

The cross-repository test gate also runs the pinned MI50 patch-log verifier
and ROCm prefix-provenance fixtures. These must pass before image/build modes
may proceed, matching the regression checks required by MI50 CI.
