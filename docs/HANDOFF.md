# Engineering handoff

Updated: 2026-12-13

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

- `platform/mi50-arm`: `71efc86f96f71ccf0111afc75b8e862789069aad` (mi50-arm `main` after PRs #23/#24, Linux 6.18.68; same core pin as VexRock; pin-update branch `pin/mi50-arm-71efc86-20261223`; previous pin `448b0c8`, from which the 2026-12-22 local image was built; physical MI50 not tested)
- `workbench/omnicortex`: `2eac3096261695051538b2dd29f40ec64caa7312` (OmniCortex `main` at the PR #56 merge; pin-update branch `pin/omnicortex-2eac309-20261223`, stacked on the MI50 pin branch; previous pin `adf932704803756dd7126d66b8dcafc95187be29` from Carbide PR #5)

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

Carbide PR [#3](https://github.com/HelaFaye/Carbide/pull/3) was merged into
`main` at [`6bb4408`](https://github.com/HelaFaye/Carbide/commit/6bb4408451ce7e2dd9e94fc317c5160000b04361).
Its exact PR-head workflow
[49092252644](https://github.com/HelaFaye/Carbide/actions/runs/49092252644)
passed the Gateway/ARM64 integration checks. The former draft PR #1 is
superseded by this aggregate integration.

The optional external RK3588 RKNPU candidate was moved to the manual-only
`.github/workflows/rknpu-candidate.yml` workflow. Its pinned Linux 6.18 module
build passed MODPOST, but its offline MEM_SYNC sanitizer still fails cases
14–16 (`ret=-22`) and remains tracked in
[issue #4](https://github.com/HelaFaye/Carbide/issues/4). This failure is not
represented as a core Carbide or MI50 failure, and the candidate is not approved
or hardware-qualified.

The Studio linked-host helper is
`server/tools/configure-omnicortex-links.py`; it emits an OpenAI-compatible
inference endpoint (`kind: "openai"`) pointing at the Carbide gateway. Its
exact-key and credential tests are part of the core integration gate. The
helper does not print or persist its bearer token outside its private generated
runtime configuration.

Historical (before the 2026-12-22/23 pin-update branches): the MI50 source pin was
`6810a56500001575faf5e8deee8e5e76aedd1774`. The OmniCortex pin
`adf932704803756dd7126d66b8dcafc95187be29` was adopted in Carbide PR #5,
merged at [`da52af1`](https://github.com/HelaFaye/Carbide/commit/da52af1f6e1e1ef0b9be9d84c9884d73de3bc843).
Upstream exact-main workflow
[49092917875](https://github.com/HelaFaye/OmniCortex/actions/runs/49092917875),
Carbide PR-head workflow
[49114792678](https://github.com/HelaFaye/Carbide/actions/runs/49114792678),
and Carbide post-merge workflow
[49114979828](https://github.com/HelaFaye/Carbide/actions/runs/49114979828)
all passed.

## Ordered next steps

1. Keep the merged Carbide `main` as the integration base. Preserve the optional RKNPU MEM_SYNC failure record in issue #4 and use the manual-only candidate workflow when changing that external driver.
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

After each build and flash, run the on-hardware sequence in
`docs/HARDWARE-TESTS.md` (read-only checks, NPU owner, PMU domains,
`./test memsync`, MI50 parity) and record the results.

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
submodule pin updates. The updater and daily/manual workflow are in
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
3. Run the local non-destructive preflight through Carbide's pinned adapter:
   `bash image/build-platform-base.sh all --check-only`. The build host needs
   x86-64, at least 24 GiB RAM, 120 GiB free persistent storage, Docker, and
   the documented LLVM/Clang, QEMU, sysroot, mount and image tools.
4. If preflight passes, run `bash image/build-platform-base.sh all` on that
   host. Preserve builder logs, manifest, raw/compressed image hashes and
   rootfs audit results. This is a platform base image, not yet a full Carbide
   image.
5. Integrate the Carbide gateway, separately pinned inference engine, and
   no-PyTorch OmniCortex Studio into the target rootfs; build and hash-lock the
   ARM64 Python environment and engine; run target-rootfs security/service
   audits before claiming a Carbide alpha.
6. Perform physical Orange Pi cold boots, MI50 PCIe/driver/KFD checks,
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


## Final verification — 2026-12-04

Carbide PR #1 exact head
`5a710b030a117d0690affa6c077688a0050a535a` passed
[CI run 47411384805](https://github.com/HelaFaye/Carbide/actions/runs/47411384805).
All checks passed: gateway race tests, `go vet`, OmniCortex linked-host
credential tests, systemd sysusers/tmpfiles provisioning tests, and the ARM64
Linux gateway cross-build. The release-pin policy tests and exact platform
gitlink adapter tests (including mismatched submodule SHA rejection) were
executed as part of this run.

The source pin watcher runs daily at 06:17 UTC and remains manually
dispatchable. At the last release survey neither source repository had a
published stable GitHub Release, so no release-driven pin update was due.
Carbide's MI50 feature gitlink is `5e3a328d34dfed43a975381967cc2d2a59d57e16`;
OmniCortex remains pinned to the tested integration commit
`c310dbcb5194d4208024ae04e85b53da75ee555b`.

The platform's exact-head source and gfx906 compile workflows both passed
(`47408882866` and `47408882865`); its self-hosted MI50 job was skipped.
The full ROCm core-prefix build and Armbian image assembly have not yet been
run. The next action is to run the documented Carbide image adapter
preflight on a qualifying local x86-64 Linux builder, then perform the full
platform-base build if the preflight passes. This will still not be a complete
Carbide product image until gateway, engine, Studio, and rootfs integration
are completed.


## 2026-12-04 — separate MI50 checkout build option

The requested MI50 branch, `feat/resolute-image-local-build`, currently
resolves to `5e3a328d34dfed43a975381967cc2d2a59d57e16`. Carbide's current
`platform/mi50-arm` gitlink already points to this exact commit; no additional
gitlink update is necessary.

The adapter `image/build-platform-base.sh` now supports:
- `--platform-source /path/to/mi50-arm`
- `MI50_PLATFORM_SOURCE_DIR=/path/to/mi50-arm`

The default remains `platform/mi50-arm`. In either mode, the selected
checkout must be a repository root whose `HEAD` exactly matches the
gitlink in Carbide's current committed `HEAD`. The override does not accept
a different source revision; update the gitlink in a separate reviewed
Carbide commit before using a different pin. Remaining builder arguments,
including `all --check-only`, are forwarded unchanged.

Example using the requested external checkout:

```bash
MI50_PLATFORM_SOURCE_DIR=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm \
  bash image/build-platform-base.sh all --check-only
```

The image-adapter test suite now covers CLI and environment-variable source
selection without an initialized submodule, exact gitlink enforcement,
mismatched external revision rejection, and builder argument forwarding.
The existing CI workflow runs these tests alongside source-pin policy tests.

Exact-head Carbide CI
[47426980019](https://github.com/HelaFaye/Carbide/actions/runs/47426980019)
passed on `6fe115578931b20469072b8c8f01bb65407e0a48`. It passed the Go race
suite, `go vet`, Studio credential tests, systemd provisioning tests,
source-pin policy tests, pinned/external image-adapter tests, and the static
ARM64 gateway cross-build.

The current execution environment still does not expose the maintainer's
`/run/media/hela/...` mount. The workstation checkout has not been inspected
or built from this environment. Next: run the documented preflight on the
workstation with the external source-path command above, then start the
platform build only after that preflight passes.


## 2026-12-04 — Proxmox VE source-build continuation

Carbide feature branch: `feat/arm64-platform-image-build`.

The Proxmox package-source inventory and local clone procedure are in
[`docs/PROXMOX-SOURCES.md`](PROXMOX-SOURCES.md). The previous GitHub-fork
approach has been dropped: clone the public upstream repositories directly.
No HelaFaye mirrors are required.

### Local clone workspace

The tool `scripts/clone-proxmox-sources.py` now handles 35 checkouts:
32 GitHub candidates plus three official Proxmox Git-service sources. It
preserves full history and upstream `origin`, records exact commits in a
manifest, and recursively initializes `pve-qemu`'s `qemu` submodule from
`proxmox/mirror_qemu`. The three Git-service URLs are
`pve-xtermjs.git`, `novnc-pve.git`, and
`proxmox-mini-journalreader.git`. The `pve-xtermjs` checkout contains both
the `xterm.js/` frontend package and the `termproxy/` source package. The
stale public `proxmox-backup` mirror and
`proxmox-yew-widget-toolkit-assets` are excluded pending source/version review.

Run from the Carbide checkout on the workstation, using a directory on the
large external volume and keeping the checkouts outside the Carbide tree:

```bash
python3 scripts/clone-proxmox-sources.py --destination /path/on/large-volume/proxmox-sources --dry-run
python3 scripts/clone-proxmox-sources.py --destination /path/on/large-volume/proxmox-sources
```

The helper does not update or overwrite existing directories. It reuses an
existing repository only when its `origin` matches the expected Proxmox URL,
and records its current HEAD without fetching. The resulting
`proxmox-source-manifest.json` is local workspace metadata, not a Carbide
gitlink or approved PVE release lock. Review the exact SHAs against the signed
PVE 9.2/Trixie package metadata before selecting a mutually compatible source
snapshot.

### Signed Proxmox package index

The official no-subscription component is binary-only. Proxmox's repository
guide uses `Types: deb` for the PVE repository, and the public Trixie index
lists only the amd64 and arm64 binary package directories. Do not expect a
Proxmox Sources index from this feed.

The new script is `scripts/inventory-proxmox-package-index.py`. It verifies
the InRelease signature with the installed archive keyring, verifies the
ARM64 Packages.gz digest/size against the signed Release file, and writes a
source-package/version inventory enriched from
`config/proxmox-source-repository-map.json`. The map records source package
names, candidate Git URLs, nested package directories and provenance blobs;
unmapped source packages remain explicitly labelled. The report includes the
map's SHA-256 so the mapping revision is traceable.

Run it from the Carbide checkout with the official Proxmox keyring:

```bash
python3 scripts/inventory-proxmox-package-index.py \
  --keyring /usr/share/keyrings/proxmox-archive-keyring.gpg \
  --output-dir /path/on/large-volume/proxmox-index
```

It saves the signed InRelease, Packages.gz, JSON and Markdown output in the
external output directory. Proxmox's official repository/keyring documentation:
https://github.com/proxmox/pve-docs/blob/master/pve-package-repos.adoc

The inventory generator also builds a conservative dependency closure by
default from `pve-manager`, `pve-container`, and `qemu-server`. Repeat
`--seed-package PACKAGE` to select a different root set. It retains
`Pre-Depends`/`Depends` clauses, OR alternatives, version constraints,
architecture qualifiers/restrictions and build profiles; it expands every
alternative present in this component and follows virtual `Provides` records.
Each closure node contains its Debian Source name/version and candidate Git
mapping.

This is not an APT solver. It does not evaluate version constraints,
architecture restrictions, Multi-Arch, versioned Provides or build profiles.
A missing alternative means only that it is absent from this component; it may
come from Debian base repositories or another Proxmox component. Use this to
review source closure and missing mapping evidence, not as a final package
lock or build dependency DAG.

### Next actions, in order

1. Generate and retain the signed ARM64 package-index snapshot using the new
   inventory script. Record its Release date and both SHA-256 values.
2. Clone the 35 provisional source checkouts into the external workspace with
   `scripts/clone-proxmox-sources.py`; review the exact-commit manifest and
   keep all source checkouts outside Carbide. The source map is
   `config/proxmox-source-repository-map.json`; inventory output includes its
   SHA-256 and keeps unmapped Source package names visible.
3. Match each binary Source package/version to its upstream Git repository,
   Debian changelog, tag and commit. The `pve-xtermjs` source has separately
   packaged `xterm.js/` and `termproxy/` subdirectories; compare their
   changelog versions to the signed index. Resolve exact tags/commits for
   `novnc-pve` and `proxmox-mini-journalreader`. Resolve Proxmox Backup
   client from a current source rather than its stale public GitHub mirror.
4. Review the new conservative component dependency closure, reconcile
   unresolved clauses with Debian base packages and other signed Proxmox
   components, then generate a solver-validated single-node install/build
   dependency DAG and immutable source/build manifest from the selected
   profile. Do not combine unrelated latest branch heads or treat binary
   Source fields as VCS provenance.
5. Build isolated ARM64 Debian packages and publish a signed local APT
   repository with .dsc, .buildinfo, .changes, package hashes,
   compiler/toolchain versions and logs.
6. Validate Armbian KVM, LXC, web UI, storage, firewall and networking on
   Orange Pi 5 Plus while retaining the Armbian kernel.
7. Test MI50 ROCm/HIP compatibility on Trixie before migrating away from the
   currently configured Resolute base. Then use the same PVE package set in
   headless-server and KDE Plasma desktop variants.

### Verification limits

The isolated execution container cannot access the maintainer's workstation
volume, so no local source clone, package build, Trixie image build, or
physical hardware qualification has been completed. The clone and package
inventory tooling has been exercised through offline tests and CI; the live
signed repository fetch still needs to run with the official archive keyring.

Exact-head Carbide CI run
[47486792519](https://github.com/HelaFaye/Carbide/actions/runs/47486792519)
passed on commit `42ab3e456b7907699835a3da77be56cde564e540`, which matches the
current PR #1 head. It passed the Go race suite, static analysis, OmniCortex
credential tests, systemd layout checks, source-pin policy tests, Proxmox
clone tool tests and dry-run, signed-index parser/closure tests and CLI smoke
test, MI50 image adapter tests, and the ARM64 gateway cross-build.

This is CI validation of code and its synthetic fixtures, **not** evidence
that the Proxmox archive metadata was fetched/verified in the workstation
environment, or that upstream PVE sources were cloned or built. The release
version-to-tag/commit reconciliation, full solver-validated APT dependency
graph, ARM64 Debian package builds, Trixie MI50 ROCm compatibility and Orange
Pi KVM/LXC/UI/storage qualification remain outstanding.


## 2026-12-04 — current Proxmox source-inventory handoff

The live Proxmox Trixie snapshot is no longer outstanding. The separate
snapshot workflow
[47487470891](https://github.com/HelaFaye/Carbide/actions/runs/47487470891)
successfully verified the official Trixie signing key, InRelease signature,
and ARM64 Packages.gz digest/size, then retained artifact
`proxmox-trixie-arm64-source-inventory` (artifact ID `15918946856`).

The authenticated index is dated `Fri, 04 Dec 2026 01:29:30 +0000`,
`Suite: stable`, `Codename: trixie`, component
`pve-no-subscription`. It contains 799 ARM64/architecture-independent
binary records, 290 source package/version pairs and 80 distinct Source names.
Its current highest source versions include `pve-manager 9.3.1`,
`proxmox-ve 9.3.0` and `pve-docs 9.3.1`; the older PVE 9.2-only target
description must not be reused as a current release statement.

Verified snapshot hashes:
- InRelease: `435359365fb8eb22d94226c1d30157ab93a0ddc5b546554994eb35aed561e3a9`
- Packages.gz: `152d478ad657dbef9eb9b61bc6764c513800681768f5eec09fe57747e9bbf667`

The source map has 33 source-package mappings. 31 include the highest source
version in this signed index and an exact immutable Git commit whose
`debian/changelog` first line matches the source package and version.
Additional mappings for `qemu-server`, `spiceterm` and `vncterm` were
added. The exact changelog commit SHAs and paths are in
`config/proxmox-source-repository-map.json`. The two still-pending
Git-service sources are `novnc-pve 1.7.0-3` and
`proxmox-mini-journalreader 1.7`. The other 47 Source names need filtering
through a real APT-selected image profile before deciding whether they require
Proxmox source checkouts.

Current branch: `feat/arm64-platform-image-build`.
PR: [Carbide #1](https://github.com/HelaFaye/Carbide/pull/1), still open and
draft at the start of this work continuation. The exact source-validation CI
run `47487475797` passed all 14 substantive steps on
`3c09556d50036a563f54b7e04dc3e55ae27c8be3`. Later commits added the
version-evidence map validator, three mapping entries, xterm layout alignment
and updated docs, so verify new exact-head CI before reporting a fully green
current head.

### Next actions, in order

1. Verify exact-head PR CI on the latest branch SHA; correct any regression
   from the version-evidence validator and new source map entries.
2. Use an isolated Debian Trixie APT configuration with the signed Proxmox
   component and Debian Trixie base repositories to resolve
   `pve-manager`, `pve-container`, and `qemu-server` for ARM64. Record the
   actual selected binary versions and dependency clauses; replace the
   conservative 324-node over-approximation with an APT-solver result. Keep
   the resolver's status distinct from the source build-dependency graph.
3. Clone the 35 already-inventoried upstream repositories into the maintainer's
   chosen external workspace, preserving full history, tags, origins and the
   `pve-qemu` nested submodule. Do not put clones inside Carbide and do not
   force checkout the version commits until origin, ancestry, tags and full
   source diffs are reviewed.
4. Verify exact changelog/commit evidence for `novnc-pve` and
   `proxmox-mini-journalreader` in their canonical Git-service clones.
5. Reconcile all source packages actually selected by APT, plus the Debian
   Build-Depends of each chosen source commit. Distinguish source repositories
   to build from signed binary dependencies to consume; do not clone every
   source name merely because it occurs somewhere in the index.
6. Build a mutually compatible source snapshot only after all source diffs,
   Debian packaging guidance, release/tag evidence and package tests pass.
   Then build ARM64 .deb packages in isolated Trixie environments.
7. Validate MI50 ROCm/HIP on Trixie before changing the current Resolute base;
   do not claim Orange Pi/MI50 qualification before physical tests.

The current conservative closure is not an APT solver result. The source
version/changelog matches are evidence, not build pins. No Proxmox upstream
workspace was cloned, no .deb package or Trixie image was built, and no
hardware qualification was performed in this session.


## 2026-12-05 — current Proxmox APT and source-provenance handoff

The signed Trixie snapshot authenticated the official Proxmox archive keyring,
verified the InRelease signature, and checked the ARM64 Packages.gz size/hash.
The captured Release is dated `Fri, 04 Dec 2026 01:29:30 +0000`, with
`Suite: stable`, `Codename: trixie`, component `pve-no-subscription`,
architecture `arm64`. It contains 799 binary records, 290 source package /
version pairs and 80 Source names. It includes `pve-manager 9.3.1` and
`proxmox-ve 9.3.0`; the earlier PVE 9.2-only description is stale. This is
a public no-subscription version-discovery snapshot, not an approved
enterprise production baseline.

The latest successful 49-entry workflow is
[47492933490](https://github.com/HelaFaye/Carbide/actions/runs/47492933490).
It passed signature/index verification, real APT simulation, canonical
Git-service source/version matching, exact-tag audit, and the six-candidate
probe. Retained artifact `proxmox-trixie-arm64-source-inventory` is
artifact ID `15921676782`, SHA-256
`4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`.
The resolver used source-map SHA-256
`36d0b915fe37321b0f550908055b46b84953a8627309587c4b41f3e84d16811f`.

The APT simulation resolved ARM64 `pve-manager`, `pve-container` and
`qemu-server` against Debian Trixie main/contrib/non-free-firmware,
updates/security, and authenticated Proxmox no-subscription:
- no Recommends: 531 binary packages, 89 from Proxmox, 52 distinct Proxmox
  Source names; 46 mapped and exact version-matched, six unresolved, and zero
  mapped version mismatches;
- normal Recommends: 836 binary packages, 124 from Proxmox, 71 Source names,
  including the Proxmox host-kernel family.

Because Carbide retains the Armbian kernel, the no-Recommends simulation is
the candidate install profile; do not apply normal Recommends unchanged.
Neither simulation installs packages or solves source Build-Depends.

The source map contains 49 Debian Source mappings. All 49 have exact
immutable commits whose first Debian changelog line matches the signed-index
source name/version. The canonical Git-service mappings include
`novnc-pve 1.7.0-3`,
`proxmox-mini-journalreader 1.7`, and
`rust-proxmox-backup 4.2.14-1`. Nine additional selected source names were
resolved to canonical Git-service origins: `apparmor`, `fonts-font-logos`,
`ifupdown2`, `libjs-extjs`, `libjs-qrcodejs`, `libproxmox-acme`,
`librados2-perl`, `lxcfs`, and `smartmontools`. AppArmor has the exact
tag `proxmox/4.1.1-pmx1`; its selected changelog labels `unstable`,
while fonts-font-logos says `bookworm` and libjs-qrcodejs says `stable`
despite matching the signed package name/version. Treat those labels as
compatibility review flags, not as proof of a Trixie rebuild.

The complete exact-tag audit covers all 49 commits across 46 unique Git
remotes. All lookups succeeded; one exact tag matched (AppArmor), and 48
commits have no tag resolving exactly to the selected changelog-version
commit. The Proxmox Backup remote advertised 77 tags, none at the
`4.2.14-1` commit. This does not establish the absence of tagged ancestors
or other releases; ancestry review remains required.

Six Source names remain unmapped:
`libcrypt-openssl-rsa-perl`, `libtpms`, `lvm2`,
`proxmox-enterprise-support-keyring`, `rrdtool`, and `swtpm`.
Three proposed Proxmox Git-service URLs were not found; three candidate
remotes were reachable but did not contain the exact signed Debian changelog
version. Review Debian Vcs fields, package history, provenance and licensing
before deciding whether to consume signed binaries or build from a verified
source. Do not invent origins or automatically treat the six as PVE-owned.

The current clone helper plans **50 unique upstream checkouts** (32 GitHub
candidates and 18 canonical Proxmox Git-service repositories), including the
build-only `proxmox-biome` and `proxmox-wasm-builder` tool sources. No local source
workspace has been cloned.

### Next actions, in order

1. Verify exact-head Carbide CI after the latest mapping/test changes; the two
   recently corrected stale assertions were the expected clone remote count
   and expected source-map count. Do not call the head green until the latest
   run passes all 14 substantive steps, including ARM64 cross-build.
2. Classify the six unresolved selected Source names from Debian
   `Vcs-Git`, `Vcs-Browser`, source packaging, provenance and licensing.
3. Clone the 50 candidate repositories on the maintainer's workstation into
   the chosen external workspace. Preserve full history, canonical origins,
   nested submodules and exact fetched SHAs; do not force-checkout matched
   version commits before ancestry/full-diff review.
4. Review all 49 changelog-version commits, their ancestry, the single exact
   AppArmor tag, full source diffs and per-component Debian build guidance.
   These are source-version candidates, not approved build pins.
5. Solve Build-Depends for each source selected for rebuilding in isolated
   Trixie build roots. Generate a real source-build DAG and immutable manifest;
   the APT install plan is not that DAG.
6. Build ARM64 .deb packages in isolated Trixie environments, retaining
   source archives, `.dsc`, `.buildinfo`, `.changes`, hashes, toolchain
   manifests and logs. No package build has been performed.
7. Preserve the Armbian kernel/DT/U-Boot; validate MI50 ROCm/HIP on Trixie
   before changing the Resolute base. Keep Orange Pi KVM/LXC/network/storage/UI
   and physical MI50 qualification as separate hardware gates.

No local Proxmox source workspace has been cloned, no PVE package has been
built, no Trixie image has been assembled, and no Orange Pi or MI50 hardware
qualification has been completed in this continuation.


## 2026-12-05 — source-build handoff

**Current work branch:** `feat/arm64-platform-image-build`.

The package decision is explicit: build every Proxmox Source package selected by the signed ARM64 Trixie APT no-Recommends plan from its reviewed source. Do not install the Proxmox repository's prebuilt `.deb` as a fallback. Continue using authenticated Debian Trixie binary dependencies where appropriate; the exception applies only to Debian base dependencies, not Proxmox source packages.

The last verified APT plan selects 531 binaries (89 Proxmox binaries) and 52 Proxmox source package/version pairs. Forty-six selected sources have exact changelog-version commits in `config/proxmox-source-repository-map.json`; six source origins are unresolved. The 46 exact matches are source candidates, not approved pins: tag ancestry, full diffs, licensing, package recipes, and Build-Depends remain to be reviewed.

The new planner `scripts/plan-proxmox-source-builds.py` creates a machine-readable `proxmox-source-build-plan.json` from the APT result, signed inventory and current source map. The snapshot workflow retains the plan. Root CI tests it. It does not clone, package, compile or publish source packages.

### Next actions, in order

1. Check the newest exact-head Carbide CI and snapshot workflow after the planner changes. Inspect the retained `proxmox-source-build-plan.json`, confirm it contains 52 source entries, 46 exact mappings and six unresolved sources, and verify the signed inventory/source-map digest linkage.
2. Resolve the six source origins and exact revisions: `libcrypt-openssl-rsa-perl 0.35-1.1`, `libtpms 0.10.2+pve1`, `lvm2 2.03.31-2+pmx1`, `proxmox-enterprise-support-keyring 1.1`, `rrdtool 1.7.2-4.2+pve5`, and `swtpm 0.10.2+pve3`. RRDtool's last broad Git-history scan timed out; rerun a bounded scan instead of calling it absent.
3. Clone the candidate upstream repositories into the chosen external workspace using `scripts/clone-proxmox-sources.py`. Preserve full history, canonical origins, `pve-qemu`'s nested QEMU submodule, and the generated workspace manifest. Do not place these clones inside Carbide.
4. For each of the 52 selected source packages, verify its exact commit and changelog header; inspect the full diff from the relevant upstream baseline, tags/ancestry, license, source layout, nested submodules and package architecture. Confirm build instructions against the exact commit, not a floating branch head.
5. Extract or generate each source package (`.dsc` plus orig/debian source archives) using that repository's own packaging target. Resolve `Build-Depends` in isolated Debian Trixie ARM64 build roots and compute a real source-build DAG, including PVE-only build dependencies not in the runtime install plan.
6. Build ARM64 `.deb` outputs in dependency order. Use native ARM64 builders or validated QEMU/cross-build paths by package. Retain `.dsc`, source archives, `.buildinfo`, `.changes`, hashes, build logs and toolchain manifest; audit package names/versions/architectures and ELF machine types.
7. Publish the successful source-built PVE packages to a versioned local APT repository. Only then integrate those packages into the Armbian-derived target rootfs and run the existing target-rootfs policy audit.
8. Keep the MI50 ROCm/Trixie compatibility check separate from package source preparation. Do not replace the Resolute base or claim physical RK3588/MI50 qualification until the relevant build and hardware gates pass.

**Not done:** no PVE `.deb` has been built from source, no source workspace has been cloned in this environment, no source-build DAG exists, no complete target image has been assembled, and no physical Orange Pi or MI50 test has been run.


## 2026-12-05 — latest exact source-build status

**Feature branch:** `feat/arm64-platform-image-build`

### Verified CI and source inventory

- Carbide CI [47513313680](https://github.com/HelaFaye/Carbide/actions/runs/47513313680) passed on code head `5b3729a561217a2410474dfd7be8c3ef4ed1b949`. New tests cover the source-only planner, SHA-verified binary provenance extraction, embedded source-hint validation, and exact-revision Build-Depends inventory; existing tests and ARM64 gateway cross-build passed as well.
- Proxmox snapshot [47513108788](https://github.com/HelaFaye/Carbide/actions/runs/47513108788) passed and retained artifact `15930270437` (SHA-256 `261d8e59a6c7266ed7c2179281206d32e17ccaca89604a1dcfe16aeded6adf3f`).
- The selected ARM64 Trixie no-Recommends APT profile represents 531 binaries overall, including 89 Proxmox binaries from 52 Proxmox Source package/version entries. Forty-six have exact changelog-version commits, six remain unresolved.
- The 15 selected binaries for the six unresolved sources were downloaded only to inspect documentation after their exact signed-index size/SHA-256 were verified. No Proxmox package binary was installed or used as source input.
- The keyring package's embedded SOURCE pointer resolves to commit `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`, but the advertised Proxmox Git-service repository is inaccessible through both git:// and HTTPS in CI. Keep `proxmox-enterprise-support-keyring 1.1` unresolved.
- Exact PVE changelog evidence exists for five other unresolved packages; see `docs/PROXMOX-SOURCES.md`. Recover their matching Debian packaging revisions/patches rather than using stock Debian version candidates.
- Twenty-two exact-commit `debian/control` files have been manually inspected. The source Build-Depends graph contains PVE build-only dependencies, Rust/wasm crates, docs generators and architecture-specific cross-compilers.

### New tools

- `scripts/plan-proxmox-source-builds.py`: converts authenticated APT source selection + source-map evidence to a source-only plan; prohibits fallback to Proxmox binaries.
- `scripts/probe-proxmox-source-binaries.py`: downloads selected unresolved-package binaries only for source-provenance documentation, checking signed-index size/hash first.
- `scripts/verify-proxmox-source-hints.py`: verifies embedded Git repository/commit/changelog references; SOURCE text by itself is not accepted as a source pin.
- `scripts/inventory-proxmox-build-depends.py`: read-only exact-commit Build-Depends inventory. It requires existing full-history clones in an external source workspace. It validates remote origin, clean status, exact commit object, changelog first line and Debian Source identity; then records Build-Depends fields, parsed alternatives, preliminary source-to-source edges, source metadata file hashes/previews and gitlinks. It does not fetch, modify, build or install.

### Next actions, in order

1. On the maintainer's large-volume workstation, run the full-history clone helper into an external workspace outside the Carbide checkout. It has 48 candidate repositories, including canonical Proxmox Git-service repositories and the pve-qemu nested QEMU submodule.
2. Obtain the retained `proxmox-source-build-plan.json` from snapshot artifact `15930270437`; run the new Build-Depends inventory command from `docs/PROXMOX-SOURCES.md` against the external clones.
3. Review all exact commit/control/rules metadata, close missing source objects, and recover source for the six unresolved package names. The keyring commit is currently inaccessible through the advertised repository URL and requires authoritative recovery from Proxmox.
4. Complete full source diffs, tag/ancestry, licensing, source-specific recipe and submodule review for all 52 sources.
5. Solve Build-Depends / Build-Conflicts in isolated Debian Trixie build roots; resolve OR alternatives, architecture qualifiers and build profiles; include source/build-only dependencies outside runtime APT selection. Compute and review the actual source build DAG.
6. Build ARM64 packages in that DAG order. Use native ARM64 workers or validated QEMU/cross-build paths per package. Retain source archives, `.dsc`, `.buildinfo`, `.changes`, checksums, logs and toolchain manifest. Audit package names/version/architecture, ELF machine and contents.
7. Publish only the reviewed source-built Proxmox outputs to a local signed/versioned APT repository; then integrate into the Armbian rootfs and perform the image/rootfs audit.

**No Proxmox source package has been built yet.** No external source workspace has been created in this environment, no complete Build-Depends solve/DAG exists, no ARM64 Proxmox .deb has been produced, and no Trixie image or physical Orange Pi/MI50 test has been completed.


## 2026-12-05 — dashboard compilation handoff

The user explicitly requires compiling the Proxmox dashboard as part of preparing the planned package set. This is now a first-class build target, described in `config/proxmox-dashboard-build-plan.json`.

### Dashboard scopes

1. **Classic ExtJS web UI:** source-build `pve-manager`, `proxmox-widget-toolkit`, `pve-docs` / `pve-doc-generator`, `proxmox-i18n` / `pve-i18n`, `libjs-extjs`, `libjs-qrcodejs`, `fonts-font-logos`, `novnc-pve`, `pve-xtermjs` and `proxmox-termproxy`.
2. **Browser consoles:** also source-build `spiceterm` and `vncterm`; these are runtime backends, not frontend JS assets.
3. **Mobile UI:** source-build `pve-yew-mobile-gui 0.8.0` and `pve-yew-mobile-i18n 3.12.1`. The PWA needs a distinct Rust/WASM dependency solve.

### Build facts from exact source revisions

- `proxmox-widget-toolkit 5.2.23` `src/Makefile` compiles `proxmoxlib.js`, its minified form and CSS/themes. It is a prerequisite of both the docs generator and pve-manager.
- `pve-docs 9.3.1` produces `pve-doc-generator` and `/usr/bin/asciidoc-pve`; it Build-Depends on `proxmox-widget-toolkit-dev`.
- `pve-manager 9.3.1` `www/manager6/Makefile` consumes the installed widget library and `asciidoc-pve scan-extjs`, generates `OnlineHelpInfo.js`, and concatenates the JS source files into `pvemanagerlib.js` at its install phase. `www/Makefile all` is empty; do not count `make -C www all` as a dashboard build.
- `pve-yew-mobile-gui 0.8.0` uses `proxmox-wasm-builder`, then esbuild, and rust-grass. The .deb must include its JS bundle, WASM file and mobile CSS.
- The `proxmox-i18n 3.12.1` commit has nine exact gitlink submodules. The dashboard plan records all nine paths/SHAs and raw `.gitmodules` URL declarations. Relative URLs must be resolved using the actual `proxmox-i18n` clone origin, and the actual submodule remotes must be retained in the clone manifest.

### Build and acceptance

The classic package build DAG starts with widget toolkit, then pve-docs, then pve-manager. Vendor assets, translations and noVNC/xterm packages are also source-built at their manifest pins. `pve-yew-mobile-gui` is a separate Rust/wasm build target; add all extra crate/source providers required by its Build-Depends to the full source-build graph before running it.

After package builds, run:

```bash
python3 scripts/audit-proxmox-dashboard-debs.py \
  --artifact-dir /path/to/carbide-proxmox-debs \
  --target all \
  --output /path/to/proxmox-dashboard-audit.json
```

It validates package name, version and architecture, checks mandatory generated JS/WASM/CSS/help assets and records hashes. It does not establish source provenance; also retain .dsc, source archives, .buildinfo, .changes, source commit/submodule manifest, toolchain inputs and logs.

**Not done:** no classic dashboard .deb or mobile PWA .deb has been compiled, no browser smoke test has run, and no PVE package build has been performed. The next milestone is to clone the 50 root source candidates (including recursive i18n inputs), run the exact Build-Depends inventory, close the extra mobile Rust/wasm source dependency graph, and then build the dashboard packages in the documented order in isolated ARM64 Trixie roots.


## 2026-12-05 — exact-version Proxmox source worktrees

New tool: `scripts/prepare-proxmox-build-worktrees.py`.

The source clone helper creates full-history inspection clones on the current advertised branch tip. Those inspection clones are not valid build inputs by themselves. The new helper creates detached linked worktrees per source package/version at the exact commit selected by the authenticated APT/source map, then initializes and verifies recursive submodules at that exact commit.

The tool checks:
- canonical inspection clone origin and clean working tree;
- presence of exact 40-character source commit;
- exact selected changelog header and Debian `Source` field at that commit;
- safe package subdirectory (including monorepos such as `pve-xtermjs`);
- destination is a detached linked worktree of the expected inspection clone;
- exact SHA and clean state of every recursive submodule.

It does not checkout/reset or modify inspection clones. It leaves failed/partial worktrees in place for diagnosis. A standalone clone already at the right SHA is not accepted as a build worktree because it is not linked to the verified inspection clone.

Run it after the 50 root inspection clones and retained source-build plan are available:

```bash
python3 scripts/prepare-proxmox-build-worktrees.py \
  --source-build-plan /path/to/proxmox-source-build-plan.json \
  --source-workspace /path/to/proxmox-source-workspace \
  --build-workspace /path/to/proxmox-build-worktrees \
  --output /path/to/proxmox-build-worktrees/proxmox-build-worktree-manifest.json
```

The `proxmox-i18n` selected source commit must initialize its own nine `.gitmodules` gitlinks; the mobile frontend's Yew/i18n inputs must not silently use the default branch versions. Likewise `pve-qemu` must use its selected source commit's QEMU gitlink. The worktree manifest records these exact nested revisions and remote origins.

Next steps remain:
1. Clone the root repositories in the external full-history workspace.
2. Prepare exact source worktrees with the new tool; review the manifest and all failed submodule fetches.
3. Run `scripts/inventory-proxmox-build-depends.py` against the exact source map/commits and solve complete Build-Depends / Build-Conflicts in isolated ARM64 Trixie roots.
4. Build packages with each source's own recipe, including the dashboard build DAG and mobile Rust/WASM dependency closure.
5. Audit .deb metadata, payloads, ELF architecture and generated frontend assets; retain .dsc, orig/debian archives, .buildinfo, .changes, hashes, logs and toolchain manifests.

No Proxmox source or dashboard package has yet been compiled.


## 2026-12-05 — dashboard build-plan correction

Current branch: `feat/arm64-platform-image-build`.
Latest documented feature-branch head before this handoff refresh: `5d6e382f6705005d4fc91edf3ee7c8991b0c7db0`.

This continuation corrected a packaging boundary in
`config/proxmox-dashboard-build-plan.json`:

- `proxmox-widget-toolkit-dev` is a development-helper package. The exact
  toolkit control file describes its contents as development utilities, and
  `pve-docs` lists it in Build-Depends. Keep its source-built .deb available
  to the build roots, but do not install it in the target runtime image.
- `pve-doc-generator` supplies `asciidoc-pve` for generating
  `OnlineHelpInfo.js` during `pve-manager` packaging. The generated help
  index is included in the manager package, so the generator is a build-time
  dependency rather than a default runtime package.
- The runtime packages remain `proxmox-widget-toolkit`, `pve-docs`,
  `pve-manager`, and their actual UI/runtime dependencies.

The correction is backed by the exact upstream control files at:
- `proxmox-widget-toolkit`:
  `9aa9f1f9d0541dd4aafe0196e3beeaafb30ff037`
- `pve-docs`:
  `fd588bc4d0273d6b1ea387254c6522acac433e11`
- `pve-manager`:
  `4cbab754a7da645d3da52ceb5f5276f03d38a126`

Changed paths in this continuation:
- `config/proxmox-dashboard-build-plan.json`
- `tests/test_proxmox_dashboard_build_plan.py`
- `docs/PLAN.md`
- `docs/PROGRESS.md`
- `docs/HANDOFF.md`

Commits created sequentially on the feature branch:
- `ba7ab3ce7df62e11521d3317d07a63cb92fea0b6` — dashboard build helpers
  excluded from runtime image plan.
- `70b24ed89caa4488f211a5b56c928773b9c9f0df` — regression assertions.
- `48d0527341cc133f442b137960a362ce0cd2d7f2` — integration plan.
- `09cd1454bad57d2154a69fb2cd336bbb249e69d7` — progress record.

### Ordered next steps

1. Verify the exact-head CI for the updated branch. The run observed before
   these edits (`47517054814`) was cancelled on the earlier head
   `1fbfb36736801a3763326218003a2f9752c37281`; it does not cover these commits.
   GitHub did not return a workflow run for the contents-API commits. A
   container-side shallow clone was attempted but DNS resolution for
   `github.com` failed, so local tests could not be run here. From the
   maintainer checkout, push a normal branch commit or manually dispatch the
   existing Carbide CI workflow, then wait for completion and inspect every job.
2. Review the current snapshot artifact and signed devel source metadata for
   `proxmox-biome` and `proxmox-wasm-builder`. Accept only exact source
   package/version/changelog commit matches from authenticated metadata; keep
   both blocked if the devel source index or canonical source checkout cannot
   be verified. Do not consume their binary packages as build inputs.
3. Add those build tools and their complete source Build-Depends to the
   mobile UI source-build DAG, including their source submodules and build
   recipes. Keep runtime and build-only dependencies in separate sets.
4. Finish the source checkout workspace on the maintainer's large-volume
   builder, validate all selected package worktrees and gitlinks, and run the
   exact-revision Build-Depends inventory across the complete selected set.
5. Resolve the six still-unmapped Proxmox Source entries and complete the
   APT-solver-backed package/build DAG. The conservative runtime closure is
   not a solver and cannot drive package builds by itself.
6. Build packages in isolated Debian Trixie ARM64 roots. Build the widget
   toolkit, docs generator/docs, translations, and manager in dependency
   order; build browser console components and the mobile WASM frontend as
   separate targets. Capture .dsc/.buildinfo/.changes, logs, exact source and
   toolchain manifests, and SHA-256 values.
7. Run `scripts/audit-proxmox-dashboard-debs.py` on the actual source-built
   .deb output directory. Confirm `pvemanagerlib.js`, widget JS/themes,
   translations, noVNC/xterm assets, terminal helper and mobile JS/WASM/CSS
   assets. Do not treat synthetic unit fixtures as artifact evidence.
8. Publish a signed local ARM64 APT repository from the audited source-built
   packages and integrate the same package set into the headless server and
   KDE Plasma image profiles.

### Evidence boundary

Carbide CI run `47517054814` was cancelled on earlier head
`1fbfb36736801a3763326218003a2f9752c37281` after subsequent branch updates.
It was not a completed result for the correction commits. No exact-head CI run
was available for commit `3cc385b8845e93883f10a83f75841b478f58ce07`. No Proxmox source package,
dashboard package, mobile WASM bundle, Trixie image, or physical target
qualification has been produced in this continuation. The source map,
package plan and artifact auditor remain planning/verification tools until
run against real exact-source builds.


### Follow-up: preserve the PVE documentation API viewer

Exact `pve-docs` Makefile inspection showed that the docs build consumes
`/usr/share/javascript/proxmox-widget-toolkit-dev/APIViewer.js` to generate
`api-viewer/apidoc.js`; its install rule packages `api-viewer/index.html`
and the generated `api-viewer/apidoc.js` under
`/usr/share/pve-docs/api-viewer/`. This confirms the widget toolkit dev
package itself is build-only, but the generated API viewer is part of the
runtime dashboard. The package plan now requires both files in the source-built
`pve-docs` .deb and the regression test checks both paths.

Latest commits after the first correction:
- `9680b84fca6d776c7a85cec58a0ac588f9080048` — require API viewer payload in
  the dashboard artifact plan.
- `d4f65ca95586c09e6867417f26ec47fc4c4df2f4` — enforce API viewer paths in
  the plan test.
- `11e4be75525d6534346824e1c2195d5d93a7fc33` — progress record.
- `300689935e9ccf685a65ad6a36952129425e113e` — plan update.

The previous CI run `47517054814` was cancelled on the earlier code head;
there is no exact-head result for these changes. The container cannot resolve
GitHub DNS, so run the full existing Carbide CI workflow from a connected
maintainer checkout and inspect the test jobs before treating these checks as
verified.


## 2026-12-05 — signed devel source pins for dashboard build tools

Two additional Proxmox-owned source packages are required to build the frontends and are not part of the 52-source runtime PVE plan:
- `proxmox-biome` for the toolkit JavaScript build
- `proxmox-wasm-builder` for the Rust/Yew mobile PWA

The source clone inventory now contains 50 root repositories (32 GitHub + 18 Proxmox Git-service), including:
- `https://git.proxmox.com/git/proxmox-biome.git`
- `https://git.proxmox.com/git/ui/proxmox-wasm-builder.git`

The versions seen in the public devel directory listing (2.4.6-2 and 0.3.0-2) are **not accepted pins**. The source snapshot workflow now builds a separate APT configuration with only the signed Proxmox devel Trixie binary `deb` index, using the Proxmox Trixie archive keyring. This does not modify the runtime APT simulation and does not install or download the build-tool binaries.

New `scripts/inventory-proxmox-build-tool-sources.py`:
- requires the binary candidate to come from the devel APT origin;
- reads the signed binary stanza's `Source` mapping and source version;
- checks the candidate Git origin against the pinned canonical source URL;
- requires exactly one matching Debian changelog commit in the root inspection clone;
- records the source Build-Depends and SHA-256 of the local APT index files;
- emits a `source_build_plan_fragment` suitable for `prepare-proxmox-build-worktrees.py`.

The snapshot artifact now retains `proxmox-dashboard-build-tool-sources.json`, devel APT index/update evidence, the focused root clone manifest, and the source-plan fragment. If the signed index, clone or exact changelog verification is unavailable, the report leaves the tool unresolved; do not use the prebuilt Proxmox binary as a build dependency.

### Latest validation expected

PR CI is being rerun on the current branch head after adding the source-tool inventory unit tests/CLI smoke test and signed devel index snapshot step. Verify exact-head CI and the Proxmox source snapshot before treating the build-tool source pins as resolved. No source package has been compiled yet.


### Follow-up: shared Biome source build input

The exact `proxmox-widget-toolkit` and `pve-manager` Debian control files
both declare `proxmox-biome` in Build-Depends. The dashboard plan now
explicitly attaches this Proxmox-owned build tool to the classic dashboard
path, required by both source packages. It remains a build-only source
prerequisite and must be pinned from the authenticated devel source index and
exact Debian changelog commit. The mobile Yew build also consumes Biome, so
one reviewed source build can satisfy both targets. Do not use the devel
binary package as a build input or install it in the target runtime image.

Changed in this follow-up:
- `config/proxmox-dashboard-build-plan.json` — explicit classic target
  Biome dependency and consumers.
- `tests/test_proxmox_dashboard_build_plan.py` — enforce the relationship.
- `docs/PLAN.md` and `docs/PROGRESS.md` — record the shared build-only input.

The exact-head CI for the earlier handoff commit must be treated as stale once
this branch advances; verify the new run on the final branch head before
calling the regression tests green.


### Exact-head CI failure and repair — 2026-12-05

Run [47517281101](https://github.com/HelaFaye/Carbide/actions/runs/47517281101)
on head `71ae062db87a7c6b0182e8b1c403f772e19aa6c2` failed in
`test_dashboard_build_recipes_match_exact_upstream_outputs`. The test built
its `sources` dictionary from `classic_web_dashboard.source_packages`, then
looked up `pve-yew-mobile-gui`, which correctly belongs to the separate
`mobile_web_ui.source_packages` list. The actual plan was correctly
partitioned; the test referenced the wrong target.

Fixed the assertion to use a separate `mobile_sources` dictionary from the
mobile target. Fix commit: `04653c600816a20b01712b19e00daafbca7ba07b`.

The same CI run passed Go race tests, static analysis, Studio credential
tests, systemd provisioning tests, release-pin policy tests and the dashboard
build-tool source inventory tests before the dashboard plan test failed. Its
later CLI smoke, source-worktree, Build-Depends, source provenance, clone and
ARM64 cross-build steps were skipped. Do not describe the run as green.

Next: wait for and inspect a fresh exact-head CI run after the test fix and
this handoff update. If the dashboard tests pass, confirm the CLI smoke and
all remaining jobs complete. No Proxmox/dashboard .deb was built by run
47517281101.


### Follow-up: snapshot APT sourceparts isolation

A newer workflow commit `afb54c4fdd628da6824b63e1e42a298c346d78d2`
attempted to give the runtime APT config an empty `sourceparts` directory,
but referenced `$tools_root` in the earlier package-index step. That
variable exists only in the later dashboard-build-tools step. Corrected the
workflow so each APT step creates and uses its own directory:

- Runtime package index: `$apt_root/sourceparts`.
- Dashboard devel source index: `$tools_root/sourceparts`.

Fix commit: `59a2d4aafa4d60a65dd8a96256de0d6ea8699948`.

CI run `47517410270` on the test-fix head was cancelled after the workflow
change arrived. Run `47517436664` on the intervening workflow head was also
cancelled by the APT isolation correction. The current branch therefore still
needs a fresh exact-head run covering the mobile-source test fix and both APT
sourceparts paths. Do not treat either cancelled run as validation.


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


## 2026-12-05 — standalone-first deployment and RK3588 NPU

Branch: `feat/arm64-platform-image-build`.
Parent head for this docs update: `e129a47b6ffda88b73a540ff25f8f680090dfe9d`.
PR #1 remains open/draft; do not merge without explicit instruction.

### Product contract

Standalone is default: complete Studio/workbench, control plane, worker,
gateway and selected engines on one machine. The local browser works on that
machine; remote clients and a separate controller host are optional.

Proxmox is an optional execution topology for mixed accelerator hosts. Keep
the full Studio/control plane outside worker guests, but allow a management
guest on the same physical PVE server or another machine. Do not install the
full workbench in each LXC or put it into the privileged PVE host OS. The PVE
dashboard build is a Proxmox-profile artifact, distinct from Carbide Studio.
Carbide may later integrate PVE lifecycle management through a separate
least-privilege PVE API identity. Keep the inference gateway inference-only.

The current Studio systemd unit disables JIT/jobs and caps workers; treat it
as a restricted integration template, not the complete standalone default.
Preserve supported product features through isolated, authorized workers.

### NPU/Mali research

- Rockchip RKLLM source: `airockchip/rknn-llm` v1.3.1 at
  `f7390530443bf84f0394255a449d7cbe81e69d1c`. Convert models on a build
  workstation into target-specific `.rkllm` files; board runs C/C++ runtime.
  Vendor RK3588 benchmarks are published but are not our measurements.
- RKNPU2 llama.cpp candidate:
  `Mojo24x7/rk-llama.cpp` `rknpu2-current` at
  `712f4de2de8e75f0ce2193779144bee1a4e35447`. Fork, not upstream. Audit
  full delta/runtime/license/operator support before an immutable pin.
- Candidate's earlier Mali OpenCL LLM path measured 22-32x slower than CPU
  on its ROCK 5B+ test setup and was not carried forward. Keep Mali graphics
  useful; do not assume its compute path helps LLMs.
- The external candidate's `AGENTS.md` prohibits autonomous contributions;
  no external repo changes/PRs were made.

### Ordered next actions

1. Review this docs commit and run exact-head CI.
2. Verify the latest successful signed PVE package snapshot and preserve its
   artifact/hash; do not conflate source inventory with actual source .deb
   builds or dashboard artifacts.
3. Design a full standalone Studio/service profile, replacing the restricted
   template only after job isolation/authorization exists.
4. Implement per-device capability discovery for MI50, RKNPU/RKLLM, Mali and
   CPU. Discover actual RKNPU nodes/permissions/ABI on target.
5. Build/test RKLLM first or review/pin RKNPU2 if GGUF compatibility is
   required. Verify nonzero NPU utilization, output correctness, offloaded
   operators, memory/context, fallback reporting and stable restart.
6. Benchmark CPU, RKLLM and RKNPU2 under matched conditions. Record model and
   tokenizer hashes, conversion/calibration provenance, runtime/driver,
   prompt/context, output quality, TTFT/decode, utilization, power and thermals.
7. Evaluate Mali graphics/display and any compute path separately.
8. Implement optional Proxmox workers with host-owned drivers, minimal guest
   packages, exact device mapping, gateway near the private engine socket and
   management in a same-host management guest or another machine. Prove safe
   device sharing; default to exclusive assignment/broker until then.
9. Finish source-only PVE build DAG, source-build packages, dashboard artifact
   audit and optional Proxmox host image work.

No NPU/Mali/MI50 physical qualification or Proxmox/dashboard build is claimed.


## 2026-12-05 — dashboard source packages are part of the complete build plan

The dashboard build manifest is now converted into its own exact-source fragment by `scripts/plan-proxmox-dashboard-sources.py`. It checks every dashboard source version, repository, commit and package subdirectory against `config/proxmox-source-repository-map.json` and associates every expected binary output with the source package that emits it. A missing or mismatched source-map record remains a blocker.

The final merger (`scripts/merge-proxmox-source-build-plans.py`) now takes **three** inputs:
1. the signed PVE no-Recommends runtime source plan;
2. the dashboard source fragment covering classic ExtJS, browser consoles, translations, and mobile Yew/WASM;
3. the separately resolved Proxmox-owned build-tool fragment for `proxmox-biome` and `proxmox-wasm-builder`.

It deduplicates identical source package/version and binary package/version/architecture records, preserves all plan memberships, carries dashboard build recipes/target labels, and fails on conflicting exact source revisions or output metadata. The snapshot workflow runs this sequence and retains `proxmox-complete-source-build-plan.json`. Use this complete plan for detached package worktrees and the full Build-Depends inventory; do not prepare only the 52 runtime sources.

## 2026-12-05 — PVE host dashboard destination and CI correction

Current branch: `feat/arm64-platform-image-build`.
Verified code head for this record:
`d1171936e912d0b837e523e8387315677b37b4d5`.
PR #1 remains open and draft. Do not merge without explicit instruction.

The Proxmox dashboard package plan now identifies all outputs as
`deployment_target=proxmox_ve_host`. Its policy requires host installation
and forbids bundling those PVE UI/console packages in either the standalone
Carbide image or Proxmox worker images. The package auditor rejects invalid
destinations and includes the target in its report.

A test fixture initially omitted the new destination field; that caused the
first CI run on `d9e642fc7aa1acd071613ddd30070081931f39ac` to fail only in
`test_target_audit_accepts_exact_package_metadata_and_assets`. The fixture
was corrected in `d1171936e912d0b837e523e8387315677b37b4d5`.

Exact-head Carbide CI
[47518894782](https://github.com/HelaFaye/Carbide/actions/runs/47518894782)
passed: Go race tests, `go vet`, OmniCortex linked-host credential tests,
systemd provisioning, dashboard source-plan generation/merge, dashboard
source/tool inventory and package auditor tests, Proxmox source worktree,
Build-Depends and provenance tests, CLI smoke tests, and the static ARM64
gateway cross-build.

The Proxmox signed package snapshot
[47518750690](https://github.com/HelaFaye/Carbide/actions/runs/47518750690)
was still running on previous head `d9e642fc7aa1acd071613ddd30070081931f39ac`
when this note was written. Verify its final conclusion and inspect its
retained artifacts separately.

### Ordered next actions

1. Inspect the snapshot result/artifact. Do not treat it as a PVE source build.
2. Clone and audit the upstream Proxmox source workspace on the maintainer's
   large-volume machine, preserve exact origins/commits, prepare detached
   source worktrees and complete the full Build-Depends DAG.
3. Build the PVE host package set from its exact source revisions in isolated
   Trixie roots; audit package metadata/assets, then create a signed local APT
   repository.
4. Require a PVE host browser smoke test: login, dashboard navigation,
   JS/CSS/theme/translation/help load, terminal/noVNC/xterm and SPICE/VNC
   console flows. Source compilation alone is not runtime proof.
5. Keep the standalone default complete. Build the optional PVE worker as a
   minimal execution guest; put Studio/control in a separate management guest
   on the same physical PVE node or on another host.
6. Implement actual RK3588 device/driver discovery for CPU, Mali and NPU before
   claiming Proxmox LXC passthrough. Select only exact driver-owned device
   nodes; keep the NPU's RKLLM and RKNPU2 formats/runtimes distinct.
7. Physically qualify RKLLM/RKNPU2, Mali workloads and MI50 HIP independently
   with output correctness, actual device-use telemetry, matched benchmarks,
   power, thermals and stability.
8. Preserve separate PVE host, standalone product, worker guest and controller
   manifests and hashes. No Proxmox merge/release until those build/qualification
   gates and the user explicitly authorizes it.

No PVE source package/dashboard package, signed repository, full Carbide image,
worker/controller image or physical accelerator qualification is claimed.

## 2026-12-05 — Proxmox management API adapter

A first read-only PVE API client now exists in server/proxmox, separate from
server/gateway. It queries version, nodes, QEMU guests, LXC guests and node
storage. It requires HTTPS certificate validation, a dedicated token ID and
a protected token-secret file; it rejects redirects, unsafe credential files,
non-JSON responses and responses over 4 MiB. It exposes GET-only methods and
does not support guest mutation, shell, arbitrary API paths, file or console
access.

The client is covered by the existing Go test/race and vet jobs. The CI ARM64
build now also compiles all Go packages. Exact-head CI must still be checked
after this code is committed. Do not claim the client is formatted, tested,
or live-PVE qualified until the corresponding job output is inspected.

### Ordered next steps

1. Inspect the exact-head Go race, vet and ARM64 build logs; fix compilation,
   test, formatting or static-analysis findings before extending the client.
2. Validate the read-only API calls and minimum ACLs on a disposable PVE 9.x
   host using a dedicated privilege-separated API token; retain sanitized
   response fixtures and API version.
3. Add a typed capability inventory that distinguishes node hardware,
   guest assignment, device nodes, driver/runtime and actual worker health.
4. Define minimal CPU, MI50 and RK3588 NPU worker profiles. Keep host-owned
   drivers on PVE and grant only explicit guest device access.
5. Add fixed, owner-authorized lifecycle operations only after policy,
   idempotency, task polling, cancellation, audit and reconciliation tests.
6. Keep PVE management credentials, worker credentials and inference
   credentials independent. Never add PVE routes to the inference gateway.

The latest PVE package snapshot is run
[47519312497](https://github.com/HelaFaye/Carbide/actions/runs/47519312497)
on pre-adapter head ffe5de6c71c15cfbecd4c4e45e69c81b93ce8469; it is separate
from this Go API client work. Its earlier predecessor failed in dashboard
source-plan generation, and must not be treated as a usable artifact.


## 2026-12-05 — verified dashboard source snapshot and CI repair

**Current feature branch:** `feat/arm64-platform-image-build`  
**Verified branch head:** `40b37c5484ba4ec15030fff5f32ea9f44ff0b8a2`  
**PR:** Carbide #1 remains open/draft; do not merge without explicit instruction.

### Authenticated source-plan artifact

Proxmox snapshot workflow [47519312497](https://github.com/HelaFaye/Carbide/actions/runs/47519312497) passed all 15 substantive steps on snapshot head `ffe5de6c71c15cfbecd4c4e45e69c81b93ce8469`. Artifact `proxmox-trixie-arm64-source-inventory` is artifact ID `15932890312`, SHA-256 `25cae65138007b69e9503765db53d2d3ca8534e6b1022e9b7057dc5319253e0d`.

The artifact was downloaded and its JSON plans inspected:
- runtime plan: 52 source package/version entries, 46 exact mappings, six unresolved;
- dashboard plan: 13 source packages, 21 binary outputs, all 13 exact source-map matches, zero dashboard blockers;
- dashboard build-tool fragment: two exact source commits;
- combined plan: 54 deduplicated source package/version entries, 98 binary package records, 48 mapped exact source revisions and six unresolved runtime origins.

The dashboard tool pins are confirmed from the signed Proxmox devel ARM64 package metadata and matching Debian changelog lines:
- `proxmox-biome 2.4.6-2`, source commit `82dcf88a737c72a1d71fd196b6beaddbdd6834f0`;
- `rust-proxmox-wasm-builder 0.3.0-2`, source commit `3f9346fbf64866cd4989f131c09959d5c7081d47`.

Both are build-only inputs. Dashboard packages remain a PVE-host deployment target; do not install them in the standalone Carbide image or worker guests.

### Current-head CI

CI [47520147255](https://github.com/HelaFaye/Carbide/actions/runs/47520147255) exposed an unused `encoding/pem` import in `server/proxmox/client.go`. It was removed in fix commit `8d8e39aa279b2f6bb863c9a6720497ef24e77c6b`. The test-only import in `client_test.go` remains required to encode the fixture CA certificate.

Exact-head CI [47520258691](https://github.com/HelaFaye/Carbide/actions/runs/47520258691) passed on branch head `40b37c5484ba4ec15030fff5f32ea9f44ff0b8a2` (PR merge checkout `baaaa74`). This includes Go race tests, `go vet`, service/credential and source-pin tests, all dashboard/source-plan and package-auditor tests, exact worktree and Build-Depends inventory tests, provenance checks, CLI smoke tests, MI50 image-adapter tests and ARM64 Linux cross-build.

### Next actions

1. Resolve the six selected runtime Source origins using authoritative source archives, canonical VCS metadata and exact packaging revisions. Do not accept an upstream repository merely because it is reachable or has the same upstream version.
2. Create the full-history source inspection workspace outside the Carbide checkout, including the 50 root repositories and required exact nested submodules. GitHub connector access is available and has been used to inspect repository metadata, files, changelogs and commit history. The limitation is narrower: the chat-side local shell cannot create a persistent full Git clone or execute package builds. Do not treat that shell limitation as a GitHub-access blocker. Run full-history clones, detached worktree preparation and build commands on a GitHub Actions runner (or another connected build runner), then retain manifests/logs/artifacts.
3. Use artifact `15932890312`'s `proxmox-complete-source-build-plan.json` as the input to exact detached worktree preparation. Include all runtime, dashboard and build-only source entries.
4. Inventory exact-revision `Build-Depends`, `Build-Depends-Arch`, `Build-Depends-Indep` and `Build-Conflicts`; solve them in isolated Trixie ARM64 roots and generate/review the real source-build DAG. The current runtime APT install plan is not a Build-Depends solve.
5. Build the PVE runtime and dashboard source packages in dependency order. Build classic ExtJS, widget toolkit/themes, docs/help/API viewer, translations, noVNC/xterm and terminal backends, plus the separate mobile Yew/WASM frontend.
6. Audit actual .deb payloads and provenance, then run the PVE-host browser smoke test: login, dashboard navigation, JavaScript/CSS/themes/translations/help/API viewer, terminal, noVNC, SPICE and VNC.
7. Publish only reviewed source-built outputs into a signed/versioned local APT repository. Keep standalone, PVE-host and worker image manifests separate.

**Not done:** no PVE source package or dashboard .deb has been built; no mobile WASM bundle or real Build-Depends DAG exists; no complete source workspace, signed local APT repository, PVE image or browser smoke result exists; no physical hardware qualification has been performed.

## 2026-12-05 — read-only Proxmox inventory command

Code head: 7fe5506ede3fb8d505adf1d9221882e33f527599
Exact-head CI: 47520528316 — passed.

The Proxmox management adapter is now a separate standard-library Go package (server/proxmox) plus a one-shot management-side command (server/cmd/carbide-proxmox-inventory). The command refuses root, reads only the token secret from a protected file or systemd CREDENTIALS_DIRECTORY, and emits a JSON snapshot of PVE version, nodes, QEMU guests, LXC guests and storage. It reports offline/partial nodes rather than discarding the whole snapshot. It has no mutation, shell, file, console or arbitrary API proxy capabilities. It is intended to run in an unprivileged management guest on the same physical PVE host or on another machine; nothing needs to be installed in the PVE host OS for this read-only stage.

CI passed Go race tests, go vet, all existing repository checks, and ARM64 cross-builds of both the gateway and inventory command. The source snapshot artifact and exact dashboard tool pins are recorded in the preceding handoff section.

### Next implementation and validation order

1. Run carbide-proxmox-inventory against a disposable PVE 9.x test host using a dedicated privilege-separated, revocable API token. Verify the minimum ACLs for version, node, guest and storage inventory; do not use root@pam.
2. Retain sanitized live response fixtures and confirm API schema/version compatibility. Test TLS using the actual CA/certificate deployment.
3. Extend the inventory with explicit host device and driver evidence. Never infer accelerator assignment from QEMU/LXC guest metadata alone.
4. Define immutable worker profiles for CPU, MI50 and RK3588 NPU. Keep host-owned kernel drivers on the PVE host and map only exact device nodes into unprivileged worker guests.
5. Design a separate worker agent/control protocol and owner-authorized, typed lifecycle operations. Add idempotency, task polling, cancellation, audit events, rate limits and reconciliation before enabling guest create, clone, start, stop or delete.
6. Keep PVE API credentials, worker credentials, engine credentials and client inference tokens independent. Do not add PVE administration to the OpenAI inference gateway.
7. In parallel, resolve the six outstanding runtime source origins, inspect full-history source checkouts, solve exact Build-Depends, and build the PVE runtime/dashboard packages from source. No .deb has yet been built.

Live PVE API validation, lifecycle control, worker images, accelerator passthrough, source-built PVE packages, signed local APT repository, PVE host image and physical MI50/RK3588 qualification remain outstanding.


## 2026-12-05 — GitHub access correction and unresolved-source audit

GitHub connector access is available. It was used directly to retrieve source files, repository metadata, changelogs, and commit history; local shell DNS failure is not a GitHub access limitation. The chat-side connector does not itself create a persistent local clone or run package builds, so the correct execution path for those operations is a connected GitHub Actions/build runner.

### Six unresolved source candidates: additional GitHub evidence

- `libtpms 0.10.2+pve1`: the accessible upstream repository `stefanberger/libtpms` has current HEAD `49284ed738df59ef25716a084d57e9d97c4a2702`; its current Debian changelog starts at upstream `0.10.0` and does not establish the selected Proxmox-patched version. Do not promote the upstream HEAD.
- `swtpm 0.10.2+pve3`: `stefanberger/swtpm` has current HEAD `90bf06667ef5de2446da604c08a8baa93f8824ed`; its current Debian changelog starts at upstream `0.10.0`, not the selected Proxmox-patched version. Do not promote the upstream HEAD.
- `lvm2 2.03.31-2+pmx1`: `proxmox/lvm` exists on GitHub, but its only branch is `master` at `fd50e84054cf6f3c13c874c2b5a66071b39e81a1` (2020). Its `changelog.Debian` blob `5db4261835967378cab44ce182b0e252076ed38b` tops out at `2.03.02-pve4`. This is a stale historical mirror, not the required source revision.
- `libcrypt-openssl-rsa-perl 0.35-1.1`: an unrelated third-party GitHub workspace exposes Debian `debian/control` metadata whose Vcs-Git points to the Debian Perl team's Salsa repository. Its local changelog is `0.35-1.1+veforge1`, a custom fork version, not the selected Proxmox source. It is explicitly rejected as a source pin.
- `rrdtool 1.7.2-4.2+pve5`: GitHub search surfaced generic upstream RRDTool repositories, but no authoritative Proxmox packaging commit matching the selected source version. Remains unresolved.
- `proxmox-enterprise-support-keyring 1.1`: no authoritative GitHub source repository/commit matching the selected source package was established. Remains unresolved.

These checks narrow the discovery space but do not close any of the six source-origin blockers. The exact source archives and canonical VCS metadata must still be retrieved and matched to the authenticated Trixie ARM64 source versions. A repository's existence, an upstream version, a third-party fork, or a nearby changelog entry is not sufficient evidence.

### Correct next execution path

1. Continue source-origin research using GitHub connector retrieval where the canonical source is mirrored there, and authenticated source archive/VCS metadata for Salsa and Proxmox Git-service origins.
2. Do not try to create a persistent clone through the chat connector. Add/use a GitHub Actions runner job to execute `scripts/clone-proxmox-sources.py` in a temporary workspace and retain its manifest and logs.
3. After exact origins and revisions are resolved, use the same runner (or a suitably sized self-hosted runner) for `scripts/prepare-proxmox-build-worktrees.py`, recursive submodule verification and exact-revision Build-Depends inventory.
4. Keep package compilation blocked until the six origins are resolved and the complete source-build DAG is reviewed.


## 2026-12-05 — six unresolved runtime source packages: downstream audit handoff

The latest source evidence artifact is snapshot run
[47519312497](https://github.com/HelaFaye/Carbide/actions/runs/47519312497),
artifact `15932890312`. It is the source of the selected Proxmox package
versions and package-embedded changelogs used in this audit.

The six source entries are still unresolved in the source map and are hard
build blockers. Do not replace them with current Debian package versions,
upstream HEADs, community forks, or the six binary artifacts.

### New candidate anchors

- libcrypt: Debian source tag `debian/0.35-1`,
  `d9ec15377fef057bcd860cfe0d172c8c95350f9b`. PVE's changelog describes
  three RSA padding changes; obtain the actual source diff.
- lvm2: Debian source tag `debian/2.03.31-2`,
  `b684a064ab893d03220ca180ab1a1fa8dc64434b`. Inspect the exact base
  `debian/control`, add and verify the PVE-required build dependency,
  regenerate the `2.03.31-2+pmx1` source package, and test the generated
  `thin_check_options` value with the target `thin-provisioning-tools`.
- libtpms: Debian packaging tag `debian/0.10.2-5`,
  `13220dc515e2e4a1c1e40c5f221f8b118cac83b3`, upstream 0.10.2 import
  `a4a35bdec0d6788cad2f2b83cb99ce4635a967c5`. Reconcile every PVE
  backport against the upstream commit history; in particular, identify the
  full profiled-state restoration/clearing and malformed-state validation
  series, not just the already identified CBC, negotiated-size and CVE fixes.
- swtpm: Debian packaging tag `debian/0.10.2-2`,
  `183fe90056b1b8c9f7e125028d06d37089435032`. Check the PVE pve1 header
  validation and pve2/pve3 shared-storage migration deltas against upstream
  commits `dc5f5ee3d8261a4d9814ad5da69164a118822401` and
  `ae67c413023bd0e1ce427eed6d741df0d36f702f`, plus migration test
  `2c0800e847b58d1f9b00618f9c456089b1bb6652`.
- rrdtool: Debian Trixie source version `1.7.2-4.2` is available at
  [Debian Sources](https://sources.debian.org/src/rrdtool/1.7.2-4.2/).
  Recover an exact Salsa commit or pin the original source archive by its
  SHA-256, then reproduce each Proxmox pve1–pve5 packaging change, especially
  the socket activation mode and older pmg-api Breaks relation.
- enterprise support keyring: package SOURCE metadata gives
  `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`, but
  `git.proxmox.com` returns repository-not-exported/not-found for git and
  HTTPS. Seek an authoritative source export or access to the exact object;
  do not rebuild from the .deb.

### Next steps

1. Use a connected runner or a retrievable official source export to obtain
   full history for the five public Debian/upstream origins and the keyring
   repository.
2. Compare all source content, including `debian/control`, `debian/rules`,
   quilt patches, maintainer scripts, systemd units, and build flags against
   the PVE changelog entries. Preserve exact patch order and source checksums.
3. For any package with unavailable authoritative PVE source, decide whether
   to produce a Carbide-maintained downstream source tree from an identified
   Debian baseline and a fully reviewed patch series. Such a tree must have
   its own immutable Carbide commit and must be labelled a reconstruction,
   not misrepresented as the original PVE source revision.
4. Keep the source map unchanged until a complete final tree is immutable and
   verified. Then run detached worktree checks and recursive Build-Depends
   inventory for the complete runtime+dashboard plan.
5. Only after the source DAG is closed, begin isolated Debian Trixie ARM64
   source builds and retain .dsc/.orig/.debian archives, .buildinfo, .changes,
   .deb hashes and complete logs.

### Current validation boundary

The latest exact PR-head CI before these documentation-only commits was
[CI #392](https://github.com/HelaFaye/Carbide/actions/runs/47521255323)
and passed. The source snapshot passed. The documentation changes still need
their own exact-head CI check. No Proxmox .deb has been built; no dashboard
package or WASM artifact has been built; no signed local package repository
or PVE host image exists.


## 2026-12-05 — exact TPM fix follow-up

The detailed audit in `docs/PROXMOX-SOURCES.md` has been extended with
upstream PR and commit ancestry:

- libtpms [issue #626](https://github.com/stefanberger/libtpms/issues/626)
  reports persistent objects surviving `TPM2_Clear` with a non-null
  profile. [PR #627](https://github.com/stefanberger/libtpms/pull/627)
  merged as `f0fecfdc931264354190507e9958851f91f815b1`; this is an exact
  behavioral match to the PVE clear/hierarchy changelog item.
- libtpms `77104fbfbdaf61ac1a8bc0c676493471baeb4a1f` is a candidate for
  the NVRAM capacity/many-persistent-objects state issue, not yet proven to
  be included in the PVE patch set.
- swtpm header validation candidates now include commits
  `15b6e592647b9b688d4caa74c789506b220af15a`,
  `c559659eb940bc608d4fd2ba8a458feb9a96fa9f`,
  `8a91320d422d00c2a5cea639173f1d7bc57dd9cc`,
  `9d9a3ca26e079294399b0655c8fb8b67362291c5`, and
  `dc5f5ee3d8261a4d9814ad5da69164a118822401`.

Next operator action is not to supply generic upstream project URLs; those
are already known. The outstanding requirement is complete, version-matched
PVE source export or a reviewed reconstruction based on the exact Debian
baseline plus the full downstream patch series. In particular, the
Proxmox-hosted keyring repository is inaccessible at the exact SOURCE SHA,
so an authoritative source export/permissions from Proxmox would be useful.
Keep all six source map entries unresolved until the final trees are
reproducible and their changelogs, packaging and patch hashes reconcile.


## 2026-12-05 — LVM2/RRDtool package-rebuilds anchors

Additional references in `docs/PROXMOX-SOURCES.md`:

- LVM2 PVE source fix: Proxmox package-rebuilds commit
  `2605288fbbbc78a4511996f10bd840bdf86b2fe0`, linked from
  [Debian bug #1110994](https://bugs.debian.org/cgi-bin/bugreport.cgi?bug=1110994).
  Debian Salsa [MR !22](https://salsa.debian.org/lvm-team/lvm2/-/merge_requests/22)
  supplies the exact one-line `Build-Depends-Arch: thin-provisioning-tools`
  change. Fetch the Proxmox commit and prove its package tree/diff matches
  before treating a reconstruction as source-complete.
- RRDtool pve2: `2b3eaa79e7b51fc71910c806e25384a5503454cf`.
- RRDtool pve4: `879a230da9c2451ecaec76421529eb3dd5147c5e`.
  Both are applied `package-rebuilds` commits with their patch bodies
  documented in the linked Proxmox mailing-list messages. pve1 is referenced
  only by short hash `7bf2117`; pve3 and pve5 need exact commit identities.

Do not promote LVM2 or RRDtool to mapped-source status yet. The exact
Proxmox package-rebuilds repo and final pve5 tree are still unavailable for
full content reconciliation. Reproduce the documented LVM feature probe
and RRDtool packaging outputs after source retrieval. Also reproduce the
RRDtool test issues in an isolated sbuild so host-installed librados cannot
contaminate package contents.


## 2026-12-05 — RRDtool pve5 security acceptance gate

The signed artifact's exact PVE changelog states pve5 sets systemd socket
activation permissions to `0644` and adds a `Breaks` relation for older
`pmg-api` because its `pmg-smtp-filter` process writes to rrdcached.
Proxmox PSA-2026-00108-1 (2026-11-26) identifies
`rrdcached < 1.7.2-4.2+pve5` as allowing local arbitrary-file writes via a
writable socket and a daemon without a basepath restriction.

When the exact source tree is available, inspect both systemd units and test:
1. an unprivileged local user cannot connect/write over the socket;
2. the expected PVE writer still works under the new socket permissions;
3. daemon write commands cannot escape the configured RRD data directory;
4. the generated package metadata contains the intended `Breaks` relation
   and rejects incompatible old `pmg-api`.

Do not assume pve5 itself adds `-B`: its changelog explicitly lists socket
mode and Breaks; validate `-b`/`-B` and the actual final unit files from the
complete Proxmox source tree. Keep RRDtool unresolved and blocked until
pve1–pve5 and final package outputs are reconciled.


## 2026-12-05 — RK3588 NPU discovery handoff

Branch: feat/arm64-platform-image-build
Implementation commit: cc3e2cde532e1a757f832e831cdf95f6a03e9b1e
Base: 2ad97572f3fcad9096191eac657372c2c7999c03
PR #1 remains open and draft.

Run on the Orange Pi 5 Plus:
    python3 scripts/probe-rk3588-npu.py
Retain its JSON, uname -a, image/kernel manifest, device-tree compatibles,
modinfo for the bound NPU driver and the installed runtime/library versions.
The command is read-only and does not require root for its reported checks.

Read docs/NPU-REVIEW.md before choosing an engine. Mainline rocket, Rockchip
rknpu with RKNN/RKLLM, and the out-of-tree RKNN driver are separate driver/
runtime tuples. Device enumeration does not prove inference compatibility.
Do not mix librknnrt with librkllmrt. Resolve redistribution rights for the
community fork's vendored librknnrt.so before packaging it. That fork's own
AGENTS.md requires evaluation to remain read-only for autonomous agents.

Start with one NPU-owning process. Prove actual utilization/IRQ activity,
operator placement, deterministic output, memory headroom, cancellation,
restart, cold boot, power and thermals before implementing a worker. Keep
the gateway device-free and grant exact device permissions only to the
separate unprivileged engine identity.

Verification boundary: CI covers synthetic discovery fixtures and software
builds only. The subsequent exact-head run
[47525465642](https://github.com/HelaFaye/Carbide/actions/runs/47525465642)
passed on PR head `93b48ff4d29dd40401e53ac2af2f500093f4c8f7`. No
physical-board runtime, inference, performance, power or thermal result is
claimed.


## 2026-12-05 — TPM patch chronology for source reconstruction

The full candidate commit lists and matching behaviors have been added to
`docs/PROXMOX-SOURCES.md`. Preserve the package-version cutoffs:

- libtpms pve1 changelog is dated 2026-10-20 17:13:36+02:00. Upstream
  commit `903b831f13510d4a9a3a1b635decfd30f657eea3` was committed on
  2026-10-21, so do not include it in a pve1 reconstruction absent direct
  PVE source evidence. Candidates before the cutoff cover NVRAM restore,
  state-array/profile bounds, partial object cleanup, CBC, hierarchy clear,
  negotiated response size and CVE fixes.
- swtpm pve1 changelog is dated 2026-10-20 17:13:56+02:00; five exact
  upstream header validation commits from 2026-08-14 through 2026-09-08
  predate it.
- swtpm pve2 changelog is dated 2026-11-12 12:48:54+01:00. Upstream
  `ae67c413023bd0e1ce427eed6d741df0d36f702f` and
  `2c0800e847b58d1f9b00618f9c456089b1bb6652` have later timestamps on
  2026-11-12. Treat them as strong pve3 candidates (pve3 changelog is
  2026-11-18), not as established pve2 source commits.

A source reconstruction must compare these commits and patches against the
actual PVE final tree, including any local changes or cherry-pick conflicts.
Do not promote `libtpms` or `swtpm` based only on this candidate list.


## 2026-12-05 — libcrypt RSA source-level delta

Debian Sources provides the `0.35-1` baseline files:
- `debian/patches/series` has only `Makefile.PL-no-ssl-in-LIBS.patch`.
- `RSA.xs` line `use_pkcs1_padding()` croaks instead of setting
  `RSA_PKCS1_PADDING`.
- `make_rsa_obj()` defaults to `RSA_PKCS1_OAEP_PADDING`.
- OpenSSL 3 `sign()`/`verify()` unconditionally forward the stored
  padding mode; the PVE changelog says only explicitly selected padding
  modes should be forwarded there.

This is a concrete patch reconstruction target, not the authoritative PVE
source tree. To close the package, locate the actual 0.35-1.1 PVE source or
make an explicitly Carbide-maintained and independently reviewed patch
overlay. Test default OAEP encrypt/decrypt, sign/verify without explicit
padding, explicit PSS and explicit PKCS#1 v1.5. Keep the official source
map unresolved until this provenance distinction is reflected in the build
manifest.


## 2026-12-05 — RKNPU2 source and runtime audit follow-up

The default PR branch is still `feat/arm64-platform-image-build`; do not
switch to `main` for this work. The prior exact-head CI run
[47525465642](https://github.com/HelaFaye/Carbide/actions/runs/47525465642)
passed on `93b48ff4d29dd40401e53ac2af2f500093f4c8f7`. A follow-up change
extends the read-only probe and has a new CI run to verify.

Run on the Orange Pi 5 Plus and retain the JSON:
```sh
python3 scripts/probe-rk3588-npu.py
```
For a runtime/SDK stored outside standard paths, add one or more
`--runtime-search-dir /target/path/to/lib-or-sdk` arguments. The inventory
reports `librknnrt.so*` and `librkllmrt.so*` candidate paths, file sizes,
resolved paths and SHA-256 hashes. It does not load those files or query their
SDK versions. Also capture `uname -a`, `cat /etc/os-release`, the image/kernel
manifest and `modinfo` for the bound driver. Use a vendor sample with a valid
RKNN context to obtain the RKNN SDK/driver versions; do not infer the version
from the filename or device-tree compatible.

Important source findings:
- `Mojo24x7/rk-llama.cpp:rknpu2-current` is pinned for evaluation at
  `712f4de2de8e75f0ce2193779144bee1a4e35447`, based on upstream
  `f5b9bd39b56c7a7839a9795a100b6a00b84ac961`. Upstream master inspected on
  2026-12-05 is `489b7443e8611f256bef3bdd0d3344ec4510060`, 2,837 commits
  beyond that base; the fork has 16 commits after its base. Reconcile only
  backend-specific changes and dependencies, not the whole fork delta.
- Its backend executes eligible matrix multiplies, optionally MoE
  `MUL_MAT_ID`; `RKNPU_GLUE` operations use CPU kernels. Existing timing
  output is not a full per-op offload/fallback counter. Carbide must instrument
  true NPU execution, CPU glue and scheduler fallback before it reports an
  accelerated operation.
- The fork vendors Rockchip headers with confidential/proprietary notices
  and a `librknnrt.so` binary without a provenanced release/hash/redistribution
  grant. The Rockchip RKNN SDK has its own agreement; Carbide's MIT license
  is not a substitute. Do not copy or redistribute vendor files until rights
  for the exact headers, runtime and distribution model are established.
- The fork's own `AGENTS.md` prohibits autonomous contributions/submissions.
  Continue source evaluation read-only and do not interact with that project.

After receiving the board report, choose the exact driver/runtime ABI tuple,
then resolve SDK rights. Only then prepare a pinned isolated ARM64 candidate
build. Keep one NPU-owning process; no multi-process NPU concurrency. The
gateway remains device-free. Actual inference must compare deterministic
outputs with CPU and record operator placement, TTFT, prompt/decode speed,
peak RSS/shared-memory headroom, utilization, power and temperature.


## 2026-12-05 — probe symlink handling and validation follow-up

The first runtime-inventory commit
`7433670bd4a605905e5386db3d87e047b4aebdfd` passed
[Carbide CI #47526429968](https://github.com/HelaFaye/Carbide/actions/runs/47526429968):
all 34 steps succeeded, including eight NPU probe tests and the ARM64 Linux
cross-build. The tests use synthetic fixtures only.

A follow-up resolves standard and explicit SDK search roots inside the
probed filesystem root, rejects any resolution outside that root, adds a
regression fixture for a symlinked SDK path, and corrects the probe's module
description. The exact code/test head
`01b9cda814311a87ba999b213d12121a5e2a2481` passed
[Carbide CI #47526661584](https://github.com/HelaFaye/Carbide/actions/runs/47526661584):
all 34 steps succeeded, including nine NPU probe tests, the CLI smoke test,
and the ARM64 Linux cross-build. This is not a physical-board qualification.

The Orange Pi still needs to run:
```sh
python3 scripts/probe-rk3588-npu.py
```
The result includes runtime library aliases, resolved file paths, sizes and
SHA-256 values. For SDK locations not covered by the default scan, repeat
`--runtime-search-dir /target/path`. The probe does not load runtime binaries
or report their SDK version.


## 2026-12-05 — RK3588 NPU telemetry sampler

Branch: `feat/arm64-platform-image-build`
Base commit: `3606465e4f4f0b5edba0e15a30eccf902c2ef91f`

New read-only utility:
```sh
python3 scripts/sample-rk3588-npu.py --duration 30 --interval 1
```

Run the intended NPU inference workload separately during that window. The
report samples vendor RKNPU debugfs version/per-core load (when exposed),
NPU-named devfreq load/current/min/max/available frequencies, NPU-labelled
`/proc/interrupts` counters and deltas, `MemAvailable`, CMA total/free and
thermal zones. It does not open a device node, load an SDK, change frequency
or governor, mount debugfs, launch a model, or alter device state. Use
`--require-telemetry` to return status 2 when no supported telemetry metric
is available; absence is not a hardware failure by itself.

Interpretation:
- Nonzero values show system-level NPU activity in the sampling window.
- IRQ deltas and driver load are not per-process or per-operator attribution.
- Another process can produce nonzero activity; use an otherwise idle board
  and one workload owner for the controlled test.
- Mainline Rocket and Rockchip vendor RKNPU interfaces are separate; a missing
  `/sys/kernel/debug/rknpu` tree does not invalidate Rocket.
- No output from the physical Orange Pi has been collected yet. CI fixtures
  validate parser/report behavior only.

CI adds `test_rk3588_npu_telemetry.py` and a `--help` smoke test to the
existing workflow. Await exact-head CI before relying on this utility. The
next hardware session should retain both the inventory JSON from
`probe-rk3588-npu.py` and the timed telemetry JSON alongside the model
hashes, runtime/driver versions, stdout/stderr, temperatures and memory
measurements.


## 2026-12-05 — NPU telemetry CI and backend source refresh

Current Carbide NPU work is on `feat/arm64-platform-image-build`. The
read-only sampler implementation/fix is at
`7d34db52f435009ce23329e6a1899290662b4d41`. Exact-head CI
[47558204211](https://github.com/HelaFaye/Carbide/actions/runs/47558204211)
passed all 34 steps, including:
- eight `test_rk3588_npu_telemetry.py` tests;
- the sampler `--help` smoke test;
- nine existing NPU discovery tests and probe `--help`;
- the ARM64 gateway/inventory cross-build and the remaining Carbide checks.

The first sampler revision's run
[47558135308](https://github.com/HelaFaye/Carbide/actions/runs/47558135308)
failed the new parser fixtures due to over-escaped regular expressions. This
was corrected in `7d34db5`; the exact-head run above is green.

### Refreshed NPU path selection

- **First feasibility candidate:** official Rockchip RKLLM, after physical
  driver/runtime and license verification. The current
  `airockchip/rknn-llm` main README includes a documented Qwen3.5-0.8B W8A8
  RK3588 `.rkllm` example. Conversion happens off-board; board execution uses
  the RKLLM C/C++ runtime. Start language-only, without the vision encoder.
- **Alternative for direct GGUF:** community RKNPU2 llama.cpp, read-only
  evaluation only. Its current `rknpu2-current` SHA is still
  `712f4de2de8e75f0ce2193779144bee1a4e35447`; the branch is 16 commits
  beyond its base while current llama.cpp master is 2,843 commits beyond
  that base. Its repo publishes Qwen3.5 9B/Gemma4 numbers, but shows
  quantization-dependent perplexity losses and some decode regressions. It
  still bundles Rockchip runtime/header material with unresolved provenance
  and redistribution rights.
- **Defer for LLM:** mainline Rocket/Teflon. Current Teflon docs cover a
  TensorFlow Lite CNN delegate; they do not establish LLM/transformer support.

The official RKLLM demo's OpenAI-compatible server is a sample, not a
production-secure gateway. Keep it loopback/private behind Carbide's existing
gateway if evaluated. The RKNN Toolkit2 license is a separate SDK agreement;
the `rknn-llm` code license does not grant blanket rights to redistribute
all toolkit/runtime binaries or third-party components. Review exact SDK,
runtime, model and derived-artifact rights before packaging.

### Next physical-board test

1. Run `python3 scripts/probe-rk3588-npu.py`, retaining JSON, `uname -a`,
   `/etc/os-release`, kernel/image manifest, driver binding/module info,
   runtime paths and SHA-256.
2. Run `python3 scripts/sample-rk3588-npu.py --duration 30 --interval 1`
   while a single NPU workload is running. Retain JSON. It samples system
   counters, not process attribution or operator placement.
3. Query the actual SDK/driver version with a vendor sample using a valid
   runtime context. Do not infer this from filenames/DT/device nodes.
4. Only after ABI and rights are clear, test the Qwen3.5-0.8B W8A8 RKLLM
   example. Compare against the same checkpoint/tokenizer on CPU with matched
   prompts/context and deterministic output. Record TTFT, prompt/decode,
   PPL/output parity, peak RSS, memory/CMA, temperatures and power.
5. Keep stock clocks/governors first; a fixed-frequency run is a separate A/B
   with full setup/provenance. Preserve the single-NPU-owner rule.

Current code/test results remain software/synthetic only. No Orange Pi
hardware report or successful NPU model run exists yet.


## 2026-12-05 — mainline-DT RKNPU driver candidate

Current driver candidate:
- `lurenJBD/rk3588-rknn-core` at
  `a6bcdb120b8a21255c6520f0504a13a5d37b9045` (GPL-2.0).
- Linux v6.18 baseline:
  `7d0a66e4bb9081d75c82ec4957c50034cb0ea449`.
- Armbian config provenance:
  `armbian/build` commit
  `db15c9ea657a9723dfb62d0c862d17a33987d12a`,
  `config/kernel/linux-rockchip64-current.config`.

The upstream Orange Pi 5 Plus DTS includes the shared OPI5 DTSI, which
enables all three RKNPU core and IOMMU nodes. The resources, clocks, resets,
power domains and IOMMU binding match the OOT driver. The pinned Armbian
current config builds `rocket` as `m` and enables Rockchip IOMMU.

**Critical exclusivity rule:** mainline Rocket and this OOT RKNPU driver both
match `rockchip,rk3588-rknn-core`. They compete for the same platform nodes.
Never let both bind; do not perform live driver swaps while inference is
running. First use the CI cross-build to catch source/API breakage. Only then
prepare a recovery-backed physical test that boots with one selected driver
and retains serial/log/recovery details.

The new CI script performs a cross-compile API/ELF smoke check, not full
kernel symbol validation: it runs `modules_prepare` without a complete
`Module.symvers` and sets `KBUILD_MODPOST_WARN=1`. It does not install or
load the resulting module. If that job passes, the following remain separate:
1. Build against the exact Armbian patched kernel source and matching config
   with complete Module.symvers.
2. Physical OPI5+ boot with one selected driver; verify the exact binding,
   3 core probes, IOMMU group/domain behavior, devfreq/debugfs and runtime API
   version. Preserve a reboot/recovery path.
3. Run upstream RKNN demos, then a small language model only after runtime,
   model conversion and rights are pinned.
4. Run the sampler during a single workload, record correctness, latency,
   memory, IRQ/load, temperatures and power. Keep Rocket and RKNPU tests in
   mutually exclusive boot profiles until a real isolation/concurrency study.


## 2026-12-05 — RKNPU module CI diagnosis and stronger MODPOST gate

First CI attempt:
[47559904803](https://github.com/HelaFaye/Carbide/actions/runs/47559904803).

Observed:
- The pinned Linux v6.18 and OOT driver cloned successfully.
- `modules_prepare` completed.
- All nine driver C translation units compiled and linked into an AArch64
  `rknpu.ko`; ELF architecture and GPL `modinfo` checks passed.
- MODPOST printed unresolved-symbol warnings because the fast
  `modules_prepare` route does not generate full `Module.symvers`.
- The job's final failure was a report-script self-copy
  (`cp build.log build.log`), not a driver source compile error.

Follow-up:
- disable debug-info generation only for the hosted kernel build's resource
  budget; keep the relevant Armbian config (DRM, accel framework, Rocket
  module, Rockchip IOMMU);
- build full `vmlinux` to create the kernel export/symbol table;
- require `Module.symvers`;
- build the external module with default MODPOST error handling;
- keep the build report/log and effective config, but do not publish the
  resulting module as a deployable artifact.

This new lane checks unresolved kernel imports against the upstream v6.18
export table. It still does not generate a module for the exact Armbian
kernel (which carries additional patches), module probe on the OPI5+, or
NPU execution. Those remain separate integration/hardware gates.


## 2026-12-05 — RKNPU export-table fix, fast regressions and board-test safety

### CI symbol-table diagnosis

Run [47560457425](https://github.com/HelaFaye/Carbide/actions/runs/47560457425)
completed the upstream v6.18 `vmlinux` build successfully. The script then
failed because the vmlinux stage creates `vmlinux.symvers`, not
`Module.symvers`. It stopped before external-module MODPOST.

The script now verifies `vmlinux.symvers`, copies built-in exports to
`Module.symvers`, and runs external-module MODPOST without
`KBUILD_MODPOST_WARN`. Its manifest explicitly limits the table to built-in
vmlinux exports; it does not include all exports from loadable in-tree kernel
modules. If the driver imports a symbol only provided by a loadable module,
strict MODPOST will fail.

### Fast offline driver regressions

A separate 15-minute CI job fetches the exact GPL driver commit
`a6bcdb120b8a21255c6520f0504a13a5d37b9045` and runs seven host-only
production-helper extraction tests: GEM geometry/lifetime, IOMMU domain
reclaim, job reset/timeout, mmap/import and MEM_SYNC. The log and SHA-256 are
retained as an artifact. These tests do not load the kernel module or touch
an NPU device.

### Exact Armbian kernel source remains a separate gate

Armbian framework pin `db15c9ea657a9723dfb62d0c862d17a33987d12a`
selects stable `linux-6.18.y`; its mirrored source currently resolves to
`2c7bb1d0212c23234a9f85123eb7a36eecc76776` (6.18.66). The pinned
`rockchip-6.18/series.conf` contains 114 active patches plus two
top-level patch files. The current vmlinux lane remains upstream v6.18 with
the Armbian config, not the exact patched image kernel. Next, apply the
pinned Armbian series to the immutable stable source and build there.

### Board-test governor warning

Do not run `test-suite/run-official-demo.sh` from the candidate driver
repository unchanged. It changes CPU frequency policies and the NPU devfreq
governor to `performance` and does not restore the original settings.
Before any physical test, create/review a Carbide-owned wrapper that captures
the original state and restores it on success, failure, signal and timeout.
No such test has been run. Keep Rocket and RKNPU mutually exclusive and use
one NPU owner with a recovery path.


## 2026-12-06 — MI50 platform pin and local cache handoff

Carbide branch: `feat/arm64-platform-image-build`.
Pinned platform gitlink: `2e85fe5a153a0744a468bc2de1173d66bc8147a5`.
Previous pin: `5e3a328d34dfed43a975381967cc2d2a59d57e16`.
The MI50 compare is 27 commits ahead, with no divergence. MI50 PR #5 remains
open and unmerged; do not describe it as merged. The selected exact commit is
pinned independently.

Exact-head source CI:
[47684427612](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427612)
passed its regular suite, ARM64 Resolute customizer and Linux 6.18 AMDGPU TTM
compile. Exact-head gfx906 CI:
[47684427578](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427578)
passed gfx906 HSACO, bitsandbytes HIP and x86-64/AArch64 libdrm compile.
The physical-MI50 job was skipped.

The MI50 image builder's image mode now requires a matching cached manifest
for ROCm version, build-script/patch hash, exact MI50 source SHA and Armbian
framework ref. The existing prefix predates the current manifest certification
and must not be used in image mode until ROCm mode successfully verifies or
rebuilds it and writes a manifest.

### Maintainer workstation state observed

- Carbide build checkout:
  `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/Carbide-mi50-image-build`,
  detached at the pre-gitlink-update base `e59d198ebb89b1e920695a2b958ccdf99510faa8`.
- Isolated MI50 build checkout:
  `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm-image-build-e3c1d2a`,
  clean detached at `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. Directory name retains its earlier `e3c1d2a`
  label; the actual HEAD is authoritative.
- Persistent cross-build workspace:
  `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-builder/ArmbianOPi5P/build/cache/mi50-arm64-cross`.
  The target prefix occupies approximately 2.9 GiB.
- Cached source checkouts `rocm-cmake`, `llvm-project`, `ROCR-Runtime`,
  `rocminfo`, `HIP` and `clr` report exact tag `rocm-6.3.3` and ROCm
  upstream origins. Expected local modifications are present.
- Compatibility patches 0001 through 0007 and 0011 all returned
  `APPLIED` using `git apply --reverse --check` with patch paths under
  `$PLATFORM_BUILD/patches/`.
- Armbian build framework checkout was at
  `db15c9ea657a9723dfb62d0c862d17a33987d12a`, clean detached; the Noble
  sysroot completion marker exists.
- The prefix provenance manifest was not visible in the earlier
  `ls -la "$WORK"` output. CMake cache configuration, installed target
  executable/ELF inventory, image staging state and the final `verify`
  stage remain to be checked. No image-mode run has been authorized by a
  valid manifest.

### Next actions

1. Fetch the updated Carbide feature branch in both local Carbide clones and
   confirm the gitlink resolves to `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. Do not update to branch HEAD
   implicitly; use the exact committed gitlink.
2. Inspect CMake caches for host/target compiler, sysroot, toolchain file and
   install-prefix consistency. Check the installed AArch64 `hipcc`,
   `rocminfo`, target Clang/Clang++ executables and their ELF headers.
3. Inspect the existing `mi50-resolute-stage` before ROCm mode, because a
   successful prefix recertification invalidates that generated staging tree.
   Preserve unrelated data; do not manually delete or clean build directories.
4. Run `bash image/build-platform-base.sh rocm --check-only` from the updated
   Carbide checkout with the isolated MI50 source path and configured builder
   root. If preflight passes and the caches are consistent, run ROCm mode.
   Its completion must verify the prefix and write the current manifest.
5. Confirm the manifest fields equal the current MI50 commit and Armbian ref.
   Only then run image mode and retain the raw image, compressed image,
   checksums, manifest, rootfs audit and Armbian build log.
6. The resulting artifact is only the MI50/Resolute platform base. Carbide
   gateway, engine, Studio/workbench packaging and their rootfs/security audit
   remain separate. Physical Orange Pi boot, MI50 PCIe/KFD, HIP correctness,
   parity and soak are not proven by the CI or cross-build.

Avoid running image mode with the old prefix marker absent. Do not reset the
original MI50 checkout or delete the persistent ROCm build cache.


## 2026-12-06 — MI50 image build continuation (previous pin snapshot)

At this handoff snapshot, the Carbide feature gitlink was
`platform/mi50-arm` → `59233334f4f34b291b4aec3fbd47120c4683b745`.
This snapshot is superseded by the latest update at the end of this file.
MI50 PR #5 remains open/unmerged. This exact-head update fixes image-preparation
source discovery for Git worktrees and passes normal CI
[47687290427](https://github.com/HelaFaye/mi50-arm/actions/runs/47687290427),
including the separate-git-dir regression, Resolute customizer and Linux 6.18
ARM64 AMDGPU TTM compile. Gfx906 compile workflow
[47687290356](https://github.com/HelaFaye/mi50-arm/actions/runs/47687290356)
was still running at the time of this handoff. Its self-hosted MI50 job is
skipped.

The local ROCm prefix was successfully built and verified under the previous
MI50 commit. The existing manifest still records that older SHA; rerun ROCm
mode to refresh exact-source provenance for the current gitlink. Expected
manifest values after that recertification:
- `ROCM_VER=6.3.3`
- `PREFIX_INPUTS_SHA=b76f2aad31ac557cf3f009e01d8b550c945663edd139397c2bbc2a0cb649a95e`
- `MI50_REPO_SHA=59233334f4f34b291b4aec3fbd47120c4683b745`
- `ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a`

The actual local prefix manifest was created at the previous MI50 source
revision `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. Because image mode checks
the exact source commit, it must be recertified with ROCm mode after syncing
the new platform source revision. The cross-build script and patch inputs did
not change, but the runner intentionally refuses stale source provenance.

The latest image-mode preflight passed with 126 GiB free on the builder
filesystem, 126 GiB free on Docker storage and 28 GiB RAM. The first image
attempt cloned and pinned both Armbian worktrees, then stopped before the
Armbian build at the source-path validation defect. No full image has been
created. After syncing Carbide and MI50 to the new exact pins, run the
ROCm-only preflight and ROCm mode to refresh the manifest, then image-mode
preflight and image mode. Publication remains opt-in.

Keep the certified ROCm cache, original MI50 checkout and external Armbian
build checkout intact. Physical Orange Pi boot, MI50 PCIe/KFD, HIP parity and
inference soak remain outstanding.


## 2026-12-06 — Latest MI50 image-builder pin and next steps

Current Carbide feature commit: `bf8007546f4c0f6a7b68f4456e2a101d450c15c0`.
Current `platform/mi50-arm` gitlink:
`ed4fa7ee3a93e407b2991cbb9065237d8b430e73`. MI50 PR #5 remains open and unmerged.

Exact-head MI50 normal CI
[47690586532](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586532)
passed its full main workflow, including the Armbian Docker `.tmp` regression
fixture and in-container mount assertion, Resolute ARM64 customizer and
Linux 6.18 AMDGPU TTM compile. The gfx906 workflow
[47690586187](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586187)
has its x86-64 and AArch64 libdrm jobs green; gfx906 HSACO/bitsandbytes was
still running at this update. The self-hosted physical-MI50 job is skipped.

The local build's first Armbian container run failed before kernel/rootfs
compilation because the external ext4 volume and Docker data root are mounted
`nodev,nosuid`. The builder now uses a dedicated host tmpfs for Armbian's
Linux `.tmp` bind mount with `dev,exec,nosuid`, verifies the mount options,
and checks the in-container Armbian mount audit in the build log. It retains
the original external filesystem and Docker mount flags.

Next steps:
1. Fetch and check out the Carbide feature commit and the exact MI50 gitlink
   above in the two isolated local build checkouts. Keep the original
   `$VOL/mi50-arm` checkout untouched.
2. Run ROCm mode once more. The prefix manifest still records the previous
   MI50 SHA; it must be refreshed to `ed4fa7ee3a93e407b2991cbb9065237d8b430e73` before image mode. Expected
   values are `ROCM_VER=6.3.3`,
   `PREFIX_INPUTS_SHA=b76f2aad31ac557cf3f009e01d8b550c945663edd139397c2bbc2a0cb649a95e`,
   `MI50_REPO_SHA=ed4fa7ee3a93e407b2991cbb9065237d8b430e73`, and
   `ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a`.
3. Re-run image-mode preflight and then image mode with publication disabled.
   Verify that the tmpfs mount passes both host and in-container checks before
   accepting any kernel/rootfs work.
4. Preserve physical Orange Pi boot, MI50 PCIe/KFD, HIP correctness, GPU
   parity and inference soak as separate image-specific qualification gates.

Carbide CI on this gitlink update is still running. The offline RKNPU regression
job repeats the independent zero-length MEM_SYNC failures in cases 14–16
(`ret=-22`); invalid-input cases 17–18 remain correctly rejected. RKNPU
MODPOST and gateway/ARM64 cross-build checks remain separate from this MI50
image task.


## 2026-12-06 — Build in the retained source repositories

Use the existing source directories. Do not clone a second Carbide checkout
or a second MI50 checkout. The maintainer's retained paths are:

- Carbide: `$VOL/Carbide`
- MI50 platform: `$VOL/mi50-arm`
- OmniCortex: `$VOL/OmniCortex`
- external Docker/containerd root: `$VOL/containerd-root`

Each source project gets its own ignored `build/` subdirectory. The MI50
runner already ignores the repository-root `/build/` path, so the runner's
clean-checkout guard permits `MI50_BUILDER_ROOT="$VOL/mi50-arm/build"`.
OmniCortex also ignores `/build/`. Carbide has no root `.gitignore` at this
revision, so exclude only its local build directory through that clone's
`.git/info/exclude`; do not add generated artifacts to the tracked tree.

The current pinned revisions expected by the remote Carbide feature branch
are:
- Carbide feature branch head: `20e2e8de5b3ca1756444cdc9b4b17d28bd2c9bac`
  (the branch head may advance when the handoff is edited)
- MI50 gitlink: `bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`
- OmniCortex gitlink: `c310dbcb5194d4208024ae04e85b53da75ee555b`

The MI50 platform builder and its Armbian/ROCm working trees live under
`$VOL/mi50-arm/build`. `$VOL/Carbide/build` is reserved for integration
manifests/logs and later Carbide composition outputs. `$VOL/OmniCortex/build`
is reserved for OmniCortex's own build outputs; OmniCortex is not needed for
the current MI50 platform-base build and must not be rebuilt as an incidental
step.

### 1. Inspect the retained checkouts before changing any refs

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
CARBIDE_SOURCE="$VOL/Carbide"
MI50_SOURCE="$VOL/mi50-arm"
OMNI_SOURCE="$VOL/OmniCortex"

for REPO in "$CARBIDE_SOURCE" "$MI50_SOURCE" "$OMNI_SOURCE"; do
  printf '\\n===== %s =====\\n' "$REPO"
  git -C "$REPO" rev-parse --show-toplevel
  git -C "$REPO" branch --show-current
  git -C "$REPO" rev-parse HEAD
  git -C "$REPO" status --short
done

printf '\\n===== Carbide MI50 gitlink =====\\n'
git -C "$CARBIDE_SOURCE" ls-tree HEAD -- platform/mi50-arm

printf '\\n===== Existing build ignore rules =====\\n'
git -C "$MI50_SOURCE" check-ignore -v build
git -C "$OMNI_SOURCE" check-ignore -v build
git -C "$CARBIDE_SOURCE" check-ignore -v build
```

Do not switch, reset, stash, or overwrite a checkout with uncommitted changes.
Fetch the feature refs only after inspecting the local status. The local Carbide
HEAD must contain the MI50 gitlink above, and the separate MI50 source checkout
must be exactly at that SHA before invoking the adapter. The adapter verifies
this relationship and will fail closed otherwise.

### 2. Prepare only local build directories

After confirming all retained repositories are clean and at the intended refs:

```bash
CARBIDE_EXCLUDE=$(git -C "$CARBIDE_SOURCE" rev-parse --git-path info/exclude)
grep -qxF '/build/' "$CARBIDE_EXCLUDE" || printf '/build/\\n' >> "$CARBIDE_EXCLUDE"

mkdir -p "$CARBIDE_SOURCE/build"
mkdir -p "$MI50_SOURCE/build"
mkdir -p "$OMNI_SOURCE/build"

MI50_BUILDER_ROOT="$MI50_SOURCE/build"
```

The `/build/` rule in MI50's tracked `.gitignore` prevents its generated
Armbian/ROCm trees from tripping the runner's clean-source check. The local
Carbide exclude keeps integration staging artifacts out of `git status`;
OmniCortex's own `.gitignore` already excludes its build directory. No
project source files or Git history are deleted by this layout.

### 3. Verify actual Docker storage and preflight

```bash
DOCKER_ROOT=$(docker info --format '{{.DockerRootDir}}')
printf 'Docker data root: %s\\n' "$DOCKER_ROOT"

df -h "$VOL" "$DOCKER_ROOT"
findmnt -T "$VOL"
findmnt -T "$DOCKER_ROOT"
free -h
sudo -v
```

Do not assume `$VOL/containerd-root` is the active Docker data root; `docker info`
is authoritative. The builder filesystem needs at least 120 GiB free, a
separate Docker filesystem at least 50 GiB free, and the host at least 24 GiB
RAM. Do not prune Docker/containerd data.

Run the adapter from the retained Carbide source root, explicitly selecting
the retained MI50 repository and its own build directory:

```bash
cd "$CARBIDE_SOURCE"
MI50_BUILDER_ROOT="$MI50_SOURCE/build" \
  bash image/build-platform-base.sh \
    --platform-source "$MI50_SOURCE" all --check-only
```

Proceed only when Carbide's HEAD gitlink and MI50's HEAD match exactly, both
source repositories are clean (the ignored build directory is exempt), and
the full preflight passes.

### 4. Run the full platform-base build in MI50/build

```bash
cd "$CARBIDE_SOURCE"
MI50_BUILDER_ROOT="$MI50_SOURCE/build" \
  bash image/build-platform-base.sh \
    --platform-source "$MI50_SOURCE" all --no-publish
```

Because the previous builder root was deleted, `all` is mandatory: it
rebuilds the ROCm 6.3.3 ARM64 prefix and then assembles and audits the
MI50/Resolute platform base. Do not use `image` mode. Publication remains
disabled.

The output, source caches, Armbian working trees, provenance manifest and
image report remain under `$VOL/mi50-arm/build`. Keep the finished platform
image there until its checksums and audit report have been reviewed. The full
standalone Carbide image is a later composition stage; OmniCortex has its own
build directory but is not part of this platform-base build.

Exact pinned-Armbian patch verification, normal MI50 CI, ARM64 kernel-object
compilation, Resolute customizer and gfx906 compile checks passed on MI50
commit `bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`. No local rebuild, image
assembly, image audit or physical Orange Pi/MI50 qualification has yet
occurred. The self-hosted physical-MI50 CI job was skipped.


## 2026-12-07 — Armbian patch-only validation recovery

Current Carbide feature branch after the progress update:
`feat/arm64-platform-image-build` at `9599e9d74bfe155be6c359181377ab7644354a71`.
Pinned MI50 source remains
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`; OmniCortex remains
`c310dbcb5194d4208024ae04e85b53da75ee555b`.

### Observed result

The maintainer's direct `./compile.sh ... kernel-patch PREFER_DOCKER=yes`
invocation exited 43 because Docker mounted Armbian's `/armbian/.tmp`
from an anonymous volume with restrictive mount options. This happened in
host preparation before kernel patch application. The same output reported
`KERNELBRANCH=branch:linux-6.18.y`, so the intended family override did not
take effect in that run.

The intended kernel ref
`commit:18432203ad73e7a43af5a25973d8c8f0746a8121` is verified in
`armbian/linux` as Linux 6.18.67. At Armbian framework commit
`db15c9ea657a9723dfb62d0c862d17a33987d12a`, the family loader reads
`$SRC/config/sources/families/$LINUXFAMILY.conf` and then
`$USERPATCHES_PATH/config/sources/families/$LINUXFAMILY.conf`. The common
mainline default only chooses a branch when `KERNELBRANCH` is empty. The
runtime output therefore means the intended override was not loaded or did
not set that variable; determine which from the actual local file and Armbian
configuration log. Do not treat the previous framework-source inspection as
proof that the local override was active.

### Ordered recovery

1. Preserve the existing ROCm prefix. Inspect, without deleting or resetting
   anything, the local MI50 and Armbian states:
   `$VOL/mi50-arm/build/ArmbianOPi5P/build`,
   `$VOL/mi50-arm/build/ArmbianOPi5P/build-mi50-clean`, and
   `$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross`.
   Confirm the Armbian clean worktree is at
   `db15c9ea657a9723dfb62d0c862d17a33987d12a`, and inspect existing
   `userpatches` overrides before any wrapper that refreshes its tracked
   Armbian checkout.
2. Inspect the exact family file under the effective
   `USERPATCHES_PATH/config/sources/families/`. Require the Armbian log to
   show that exact file being sourced. Then require the late-family
   change-tracking output to retain
   `KERNELBRANCH=commit:18432203ad73e7a43af5a25973d8c8f0746a8121`.
   If it still reports `branch:linux-6.18.y`, stop before accepting patch
   results or compiling the image.
3. Do not repeat the direct Armbian command unchanged. The pinned MI50
   runner's compatibility patch is
   `$VOL/mi50-arm/armbian/patches/0001-armbian-docker-tmp-bind-tmpfs.patch`.
   It changes the isolated Armbian Linux `.tmp` mapping from an anonymous
   Docker volume to a host bind mount. The builder mounts
   `$CLEAN/.tmp` as a temporary tmpfs with `dev,exec,nosuid`, verifies
   its options and then reverses the patch and unmounts it. This is the
   validated route for the Docker mount condition. The current runner has
   only `rocm` and `image` modes in
   `scripts/ci-build-mi50-resolute-image.sh`; it does not expose a
   patch-only mode. A patch-only run therefore needs that exact compatibility
   setup around the Armbian `kernel-patch` command, with cleanup on success
   and failure. Do not claim the full `image` mode is patch-only.
4. Before image-only mode, inspect
   `$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest`.
   Require its `MI50_REPO_SHA` to equal
   `bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, `ROCM_VER` to equal
   `6.3.3`, `ARMBIAN_REF` to equal
   `db15c9ea657a9723dfb62d0c862d17a33987d12a`, and its
   `PREFIX_INPUTS_SHA` to match the current cross-build inputs. The image
   runner independently enforces all four checks.
5. Only when that manifest is valid, invoke the existing MI50 image-only
   path through Carbide:
   `MI50_BUILDER_ROOT="$VOL/mi50-arm/build" bash image/build-platform-base.sh --platform-source "$VOL/mi50-arm" image --no-publish`.
   Do not use `all` or `rocm` for this continuation. If the manifest is
   missing or stale, stop and report the precise mismatch before rebuilding
   or recertifying the prefix.
6. Preserve the raw image, compressed image, checksums, build manifest,
   Armbian log, and rootfs audit. No physical Orange Pi boot, MI50
   PCIe/KFD, HIP correctness, GPU parity or inference soak is established
   by the source CI or image build.

### Evidence boundary

MI50 exact-head normal CI
[47693312068](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312068)
passed source/static checks, patch applicability, ARM64 TTM object
compilation and the native ARM64 Resolute customizer. Gfx906 compile run
[47693312028](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312028)
passed compile/code-generation checks; the self-hosted MI50 job was skipped.
The failed local command adds no kernel patch application evidence and does
not invalidate the separately verified ROCm prefix.


## 2026-12-07 — Current handoff: corrected kernel family override

This section supersedes the earlier 2026-12-07 recovery note where it conflicts with the corrected Armbian family path or the updated MI50 pin.

Current Carbide branch: feat/arm64-platform-image-build. Current base before this handoff commit: 0bb7923c5942bf89570c233bda669b5be3509718. Updated MI50 gitlink: platform/mi50-arm -> 04a4c8037ee127054a9d2383a6b7547640589d16. OmniCortex remains pinned at c310dbcb5194d4208024ae04e85b53da75ee555b. MI50 PR #5 remains open and unmerged; this is a deliberate immutable feature-branch pin.

Exact-head MI50 normal CI [47786616936](https://github.com/HelaFaye/mi50-arm/actions/runs/47786616936) and gfx906 compile CI [47786616752](https://github.com/HelaFaye/mi50-arm/actions/runs/47786616752) passed. The physical-MI50 job was skipped. No local Armbian patch-stack pass, image assembly, image audit, Orange Pi boot, PCIe/KFD test, or HIP runtime qualification is claimed.

### Correct family override

For orangepi5-plus, the initial BOARDFAMILY is rockchip-rk3588. Armbian constructs the user family-file path from that value before the built-in family configuration changes LINUXFAMILY to rockchip64. The correct override is userpatches/config/sources/families/rockchip-rk3588.conf, not rockchip64.conf.

MI50 source 04a4c8037ee127054a9d2383a6b7547640589d16 tracks this file at armbian/config/sources/families/rockchip-rk3588.conf. The preparation script installs it without overwriting a conflicting local file. It pins Linux 6.18.67 at commit:18432203ad73e7a43af5a25973d8c8f0746a8121. The image builder requires the Armbian log to prove the user override was sourced and that the same immutable KERNELBRANCH survived late defaults. The image manifest records the kernel source ref, family config path and SHA-256.

### Ordered next steps

1. Inspect local source status before updating. Fast-forward the retained MI50 source checkout to 04a4c8037ee127054a9d2383a6b7547640589d16 and the retained Carbide checkout to the committed feature head. Do not clone replacement repositories or overwrite existing local work. Confirm the separate MI50 checkout and Carbide gitlink match exactly.
2. Inspect the existing Armbian clean worktree and userpatches directory. Keep the Armbian framework at db15c9ea657a9723dfb62d0c862d17a33987d12a. Preserve local patch overrides, especially the zero-byte CAN override. Leave the obsolete rockchip64.conf file untouched; it is not loaded for this board.
3. Re-run patch-only kernel-patch validation with the MI50 builder's .tmp workaround. Apply armbian/patches/0001-armbian-docker-tmp-bind-tmpfs.patch to the isolated Armbian checkout, bind its .tmp from a dedicated tmpfs mounted with dev,exec,nosuid, and reverse/unmount during cleanup. Do not repeat the direct Docker-backed command unchanged. The regular image mode performs a full image build; it is not patch-only.
4. Accept patch validation only when the log shows userpatches/config/sources/families/rockchip-rk3588.conf being sourced, KERNELBRANCH=commit:18432203ad73e7a43af5a25973d8c8f0746a8121, the zero-byte CAN override being skipped, the remaining general-can-4, general-can-5, and general-can-6 patches retained, and no failed patches.
5. Preserve the verified ROCm prefix. Inspect $VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest. Require ROCM_VER=6.3.3, the exact PREFIX_INPUTS_SHA for the current cross-build inputs, and ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a. The stored MI50_REPO_SHA must be a valid full commit and remains the source provenance of the cached prefix; it need not equal the new image-builder commit. Image mode enforces these values and retains the original source SHA as rocm_prefix_source_commit.
6. Once patch-only validation passes and the prefix marker matches, run this command from the Carbide checkout:

   MI50_BUILDER_ROOT="$VOL/mi50-arm/build" bash image/build-platform-base.sh --platform-source "$VOL/mi50-arm" image --no-publish

   This reuses the verified ROCm prefix and builds/audits the platform base. If the marker is missing or stale, stop and report the exact mismatch; do not switch to all or rocm without review.

7. Retain the raw image, compressed image, checksums, manifest, Armbian log, and rootfs audit. Keep physical Orange Pi boot, MI50 PCIe/KFD, HIP parity and inference soak as independent qualification gates.

## 2026-12-07 — Current handoff: patch-only runner available

This section supersedes the earlier recovery steps that called for manually constructing the Armbian tmpfs workaround. The pinned MI50 builder now provides `patch` mode and Carbide's adapter forwards it.

Current Carbide base before this handoff update: `7d74003966b6dc95623c8b96f07f8aafcf43a899`. The MI50 gitlink is being advanced to `4b977d56ee1b7a2a322f1091d062e349a4f9678a`; OmniCortex remains pinned at `c310dbcb5194d4208024ae04e85b53da75ee555b`. MI50 PR #5 remains open/unmerged.

MI50 standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) passed all checks: ShellCheck, source/policy tests including the new patch-mode guard tests, Armbian temp-mount regression, ARM64 Resolute customizer, and Linux 6.18 ARM64 TTM compile. Gfx906 compile workflow [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) was still running at this note; x86-64/AArch64 libdrm jobs passed. The physical MI50 job was skipped.

### Run patch-only validation

After verifying `git status --short` in the retained Carbide and MI50 repositories, fetch/fast-forward the existing MI50 checkout and Carbide feature branch. Confirm the separate MI50 HEAD equals the new Carbide `platform/mi50-arm` gitlink; do not clone replacement repositories or overwrite local work. Then, from the Carbide repo root:

```bash
VOL=/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7
sudo -v
MI50_BUILDER_ROOT="$VOL/mi50-arm/build" \
  bash image/build-platform-base.sh \
    --platform-source "$VOL/mi50-arm" patch
```

This is a true patch-only run. It updates the dedicated Armbian framework worktrees at the pinned Armbian commit, installs the tracked `userpatches/config/sources/families/rockchip-rk3588.conf` override, applies the version-checked `.tmp` bind-mount patch to the isolated Armbian checkout, and uses a host tmpfs with `dev,exec,nosuid`. It runs Armbian `kernel-patch` only. It does not rebuild/inspect the ROCm prefix, compile the kernel, create rootfs, or assemble an image. It preserves the existing zero-byte CAN override and other untracked userpatches; tracked modifications in the Armbian worktrees or a conflicting family file cause a fail-closed stop.

Accept the result only if the log proves the correct family override was sourced, `KERNELBRANCH=commit:18432203ad73e7a43af5a25973d8c8f0746a8121`, the empty CAN override was skipped, `general-can-4`, `general-can-5`, and `general-can-6` remain in the patch series, and there are no patch failures. The runner also checks its in-container `.tmp` mount condition.

### Then reuse the ROCm prefix

Do not use `all` or `rocm` for this continuation. After patch validation, inspect `$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest`. Require `ROCM_VER=6.3.3`, the exact `PREFIX_INPUTS_SHA` for the current cross-build inputs, and `ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a`. Its `MI50_REPO_SHA` must be a valid full SHA and remains the original prefix provenance; it need not equal the newer image-builder commit. If valid, run:

```bash
MI50_BUILDER_ROOT="$VOL/mi50-arm/build" \
  bash image/build-platform-base.sh \
    --platform-source "$VOL/mi50-arm" image --no-publish
```

If the prefix manifest is absent or mismatched, stop and report the precise mismatch before considering any ROCm rebuild. Preserve raw/compressed image outputs, checksums, manifest, Armbian logs and rootfs audit. Physical Orange Pi boot, MI50 PCIe/KFD, HIP correctness/parity and inference soak remain separate qualification gates.

## 2026-12-07 — Latest verified source and CI state

Current Carbide feature branch commit before this documentation correction: `5cdf285535d597f9cd221ac8f55dc4caf5584d15`. Current MI50 gitlink: `4b977d56ee1b7a2a322f1091d062e349a4f9678a`. OmniCortex remains at `c310dbcb5194d4208024ae04e85b53da75ee555b`.

Exact-head MI50 standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) and gfx906 CI [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) both passed. Physical-MI50 validation was skipped. Carbide PR CI [47792417773](https://github.com/HelaFaye/Carbide/actions/runs/47792417773) passed gateway tests and the ARM64 cross-build, including the adapter test for forwarding `patch` through the exact gitlink.

The separate offline RKNPU sanitizer job failed on cases 14–16 in MEM_SYNC (`ret=-22`); invalid-input cases 17–18 passed. This is unrelated to the MI50 image-builder change. The Linux 6.18 RKNPU MODPOST build was still in progress at this update.

**The local Armbian kernel-patch stack remains unvalidated.** The earlier direct command exited 43 before patch application because Docker's anonymous `.tmp` mount inherited restrictive flags. The new `patch` mode is the supported retry path; it prepares the dedicated `.tmp` tmpfs and runs only `kernel-patch`. After it passes, inspect the existing ROCm prefix manifest and use `image --no-publish` only if its ROCm version, `PREFIX_INPUTS_SHA`, and Armbian ref match. Do not use `all` or `rocm` for this continuation.

## 2026-12-07 — Separate-clone local build runbook and verified containerd switch

The current Carbide source branch is `feat/arm64-platform-image-build`. The MI50 gitlink is advanced to immutable commit `1a3035d856c50733e3bc148da1ed978ff9333fb3`; OmniCortex remains pinned at `c310dbcb5194d4208024ae04e85b53da75ee555b`. MI50 PR #5 remains open/unmerged. Exact-head MI50 standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812) both passed; physical-MI50 validation was skipped.

Read `docs/LOCAL-BUILD.md` before using the local launcher. Canonical source paths:

- Carbide: `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/Carbide`
- MI50: `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/mi50-arm`
- OmniCortex: `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/OmniCortex`
- External containerd root requested by maintainer: `/run/media/hela/19c7eeb5-52f1-4c37-8483-e37745655fc7/docker-root`

The new `scripts/build-local.sh` accepts `--carbide-source`, `--mi50-source`, `--omnicortex-source`, `--builder-root` and optional `--containerd-root`. It compares independent clone HEADs with the two Carbide gitlinks, refuses dirty source checkouts, creates each separate `build/` directory and never fetches/clones/updates/reset/stashes any source repository. It does not build OmniCortex during the MI50 platform-base stage.

For the external store, run the launcher with `--containerd-root "$VOL/containerd-root" --switch-docker-armbian` only when switching profiles. It waits for Docker and inspects the containerd daemon selected by `dockerd`, requiring its effective `--root` to equal the requested directory. Without the switch option, the same argument only verifies the already-active profile. MI50 receives the verified root as `MI50_CONTAINERD_ROOT`; storage preflight checks the external containerd image/snapshot filesystem separately from the Docker data-root metadata/volume filesystem. No daemon configuration rewrite, fstab edit, boot dependency or storage prune occurs. Use `docker-normal` explicitly to switch back after building.

Recommended continuation: `sudo -v`, then run `scripts/build-local.sh preflight`, followed by `patch`, followed by `image`. The `build` mode combines patch and image-only assembly. The launcher never rebuilds ROCm: if the existing prefix manifest is missing or mismatched, stop and inspect it; a full MI50 `all` build is a separate deliberate operation. The local Armbian patch run and image assembly remain unperformed until executed on the maintainer's host. No host Docker/containerd root or free-space claim has been independently observed in this session.

Carbide CI still has a distinct known issue: the last verified run [47793234678](https://github.com/HelaFaye/Carbide/actions/runs/47793234678) passed gateway/ARM64 tests and the Linux v6.18 RKNPU MODPOST job, but the separate offline RKNPU sanitizer suite failed on MEM_SYNC regression cases 14–16. The new launcher tests are added to the next Carbide CI run; no result should be claimed until that run finishes.


## 2026-12-07 — Latest local build workflow CI evidence

Current Carbide feature head: `6400da0a5d9e66ee976df46071cb0e4c2ef89cc9`. Current MI50 pin: `1a3035d856c50733e3bc148da1ed978ff9333fb3`; OmniCortex remains `c310dbcb5194d4208024ae04e85b53da75ee555b`. Read `docs/LOCAL-BUILD.md` and use `scripts/build-local.sh` for the separate-clone workflow.

Carbide PR CI [47828839715](https://github.com/HelaFaye/Carbide/actions/runs/47828839715): **Gateway tests and ARM64 cross-build passed**, including the new launcher tests and synthetic containerd-root selection checks. The Linux v6.18 RKNPU MODPOST build was still running at this update. The independent offline RKNPU sanitizer suite failed on MEM_SYNC regression cases 14–16 (`ret=-22`); do not report the entire Carbide workflow as green while that job remains failed.

MI50 exact-head standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812) passed. The physical-MI50 check was skipped.

On the maintainer's host, the next safe action is to update the existing clones by fast-forward only after inspecting their status, then run `sudo -v` and `scripts/build-local.sh status`. Only after pin equality is confirmed should the external Docker profile be activated with `--containerd-root "$VOL/containerd-root" --switch-docker-armbian`, followed by `preflight`, `patch`, and `image`. The launcher never rebuilds ROCm. The actual host storage root, free-space and mount state, Armbian patch application, image output and physical hardware state remain unverified here.


## 2026-12-07 — Final guard before Docker profile switch

Carbide head before this documentation refresh: `a4234a97b5c71d9c7746a281ab001dd0a8dc8c53`. MI50 remains pinned at `1a3035d856c50733e3bc148da1ed978ff9333fb3`; OmniCortex remains `c310dbcb5194d4208024ae04e85b53da75ee555b`.

The latest launcher refinement checks that the requested `--containerd-root` exists and resolves before it invokes `docker-armbian`. A regression test asserts that an invalid path fails without triggering a profile switch. Inspect the latest Actions run for the branch before treating this last test as green. The previous exact-head run confirmed the main launcher tests, but predates this additional missing-path guard.

The next local procedure remains in `docs/LOCAL-BUILD.md`. Start with `status`; explicitly activate the external root with `--containerd-root "$VOL/containerd-root" --switch-docker-armbian` only after verifying the source clones are clean and the pins match. Then run `preflight`, `patch`, and `image` with the same root passed on each invocation. No local command, real Docker switch, Armbian kernel patch, image assembly or physical hardware test has been performed in this session.


## 2026-12-11 — MI50 rocminfo diagnosis handoff

**Working Carbide branch:** `fix/rocminfo-runtime-integration`  
**Carbide commit:** the current branch head; inspect its gitlink before building.  
**MI50 pin:** `9f482a09924e13d764040b8a8df719044dd7f252`  
**MI50 source PR:** [#9](https://github.com/HelaFaye/mi50-arm/pull/9), based on
`feat/resolute-image-local-build`.

The MI50 diagnostic in `scripts/check-mi50.sh` no longer loses errors
through a `grep | head` pipeline. It preserves the command exit status and
complete stdout/stderr, sets the documented non-coherent-host environment for
the diagnostic process, and requires a `gfx906` GPU agent to count as success.
The fake-sysfs suite covers a successful MI50 agent, a KFD/HSA failure and a
zero-exit/no-GPU false-success.

Exact-head MI50 standard CI
[48907420216](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420216)
passed. Its standard checks included ShellCheck, the new ROCm diagnostic
fixtures, existing ROCm cross-build regression tests, the ARM64 Resolute image
customizer and the Linux 6.18 ARM64 AMDGPU TTM object build. The separate
gfx906 compile run
[48907420274](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420274)
completed successfully; gfx906 HSACO/bitsandbytes and x86-64/AArch64
libdrm compile checks passed. The self-hosted physical MI50 job was skipped.

Carbide's `tests/test_systemd_layout.py` now asserts that the engine unit
retains `/etc/mi50-rocm.env`, `HSA_USERPTR_FOR_PAGED_MEM=0`, single-device
HIP/ROCR visibility, `DevicePolicy=closed`, and both `/dev/kfd` and DRM
render-node access. This validates the service template only; it is not
evidence that the assembled rootfs, service sandbox or target GPU works.

**Root cause is still open.** The operator's report that `lspci` sees the
MI50 does not distinguish amdgpu binding, firmware/BAR/probe failure, absent
KFD, missing device nodes/permissions, or a userspace loader/runtime error.
Run the updated `sudo ./scripts/check-mi50.sh` on the target and retain its
full output, especially driver binding, firmware/BAR status, `/dev/kfd`,
render nodes, KFD topology, kernel messages and the actual `rocminfo` exit
and error text.

Ordered next steps:

1. Complete exact-head gfx906 CI and record its conclusion; do not treat the
   skipped self-hosted hardware job as a pass.
2. Run the updated read-only MI50 diagnostic on the Orange Pi/MI50 system.
3. Fix the first demonstrated failed layer only (kernel/firmware/BAR/driver,
   KFD/node permissions, or ROCm ELF/dependency/runtime) and add a focused
   fixture where applicable.
4. Rebuild only the image component required by the verified change. Preserve
   the existing ROCm prefix unless its recorded version or
   `PREFIX_INPUTS_SHA` proves an actual input mismatch.
5. Keep physical ROCm/HIP correctness, backend parity, inference soak and
   performance qualification separate from CI.


## 2026-12-11 — Current handoff: cross-repository MI50 ROCm fix

**Working Carbide branch:** `fix/rocminfo-runtime-integration`  
**MI50 gitlink:** `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`  
**Last source-pin integration commit:** `517dc7e3e86365ec4b7ad43fcb47d64598f766e8`  
**Carbide head at the last CI refresh:** `d8dffc144970b3447e707f8f93f28bf3c26bc662`  
**MI50 source PR:** [#9](https://github.com/HelaFaye/mi50-arm/pull/9)  
**OmniCortex discovery PR:** [#43](https://github.com/HelaFaye/OmniCortex/pull/43), head `1bba1c9db594d60fbe2604b5ed66e6da0827c275`

### Verified source changes

MI50 PR #9's diagnostic now preserves the actual `rocminfo` exit status and
error text, applies `HSA_USERPTR_FOR_PAGED_MEM=0`, unsets
`HSA_OVERRIDE_GFX_VERSION`, and requires `Name: gfx906` and
`Device Type: GPU` within the same agent block. The regression includes a
false-positive fixture with a gfx906 CPU agent and a different GPU agent.
Both diagnostic shell scripts retain their original executable mode
(`100755`).

Carbide's engine template loads the MI50 EnvironmentFile, grants its unprivileged
engine service KFD and DRM access under `DevicePolicy=closed`, and explicitly
selects the intended HIP/ROCR device. The pinned MI50 Resolute customizer
installs the matching ROCm environment and ldconfig files. These are source
and packaging-contract checks, not a test of the final rootfs or live service.

### Current CI

MI50 standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed ShellCheck, all fake-sysfs diagnostics, ARM64 Resolute customizer and
Linux 6.18 ARM64 AMDGPU TTM compilation. Gfx906 compile CI
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
has passed both libdrm architectures; gfx906 HSACO/bitsandbytes compilation
remains in progress. Physical-MI50 validation was skipped.

Carbide exact-head CI
[48912054328](https://github.com/HelaFaye/Carbide/actions/runs/48912054328)
is running on `d8dffc144970b3447e707f8f93f28bf3c26bc662`. Gateway/ARM64 source tests and the
Linux 6.18 RKNPU MODPOST job are in progress. Its independent offline RKNPU
MEM_SYNC regression fails cases 14–16 (`ret=-22`); keep this separate from
the ROCm investigation.

OmniCortex PR #43's exact-head CI
[48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997)
is testing explicit prefix precedence and HIP_PATH fallback. The previous
exact-head run
[48910594664](https://github.com/HelaFaye/OmniCortex/actions/runs/48910594664)
passed all non-skipped jobs.

### Dependency decision

Do not advance `workbench/omnicortex` from
`c310dbcb5194d4208024ae04e85b53da75ee555b` to PR #43's current head as
part of this fix. The exact commit comparison shows 498 commits of
forward history. That is a broader workbench upgrade; do it only after a
separate compatibility audit, or backport the narrowly required resolver
change in a separate reviewed integration.

### Ordered next steps

1. Complete the current MI50 gfx906 and OmniCortex resolver CI jobs.
2. Read the complete output of `sudo ./scripts/check-mi50.sh` from the
   Orange Pi/MI50 host. Preserve driver binding, firmware/BAR,
   `/dev/kfd`, render node, KFD topology, kernel messages and actual
   `rocminfo` output/exit status.
3. Fix only the first demonstrated failure layer. Do not change the ROCm
   prefix unless `ROCM_VER`, `PREFIX_INPUTS_SHA` or Armbian-ref
   provenance proves it is stale.
4. Run gfx906 backend-op parity before inference, followed by physical
   correctness, long-context allocation, soak and performance qualification.

**Still unverified:** Orange Pi host diagnosis, physical PCIe/BAR and KFD,
HIP execution/parity, Armbian patch-stack execution, image assembly/boot,
and inference. No hardware qualification is claimed from hosted CI.


## 2026-12-11 — Final compile checks and Playwright follow-up

**Carbide pin:** `platform/mi50-arm` = `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`  
**Last Carbide CI head:** `dd78f971a4c192f6d6719ac6de59f72d655ed1f3`  
**Last OmniCortex PR #43 head:** `2ea8665da49709e4696b9b079814322d79e99386`

### MI50 evidence

Exact-head standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
and gfx906 compile CI
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
both passed. The standard lane covered fake-sysfs diagnostics, ShellCheck,
the Resolute ARM64 customizer and Linux 6.18 ARM64 AMDGPU TTM compilation.
The gfx906 lane covered HSACO/bitsandbytes plus x86-64/AArch64 libdrm. The
self-hosted physical MI50 job was skipped.

### Carbide evidence

Exact-head run
[48912366931](https://github.com/HelaFaye/Carbide/actions/runs/48912366931)
passed the Gateway/race/static-analysis/MI50 adapter/ARM64 cross-build job
and the separate Linux 6.18 RKNPU MODPOST build. Its offline RKNPU sanitizer
suite failed MEM_SYNC cases 14–16 (`ret=-22`). The overall workflow is
therefore failed; keep this independent RKNPU issue separate from ROCm.

### OmniCortex follow-up

The first browser-test synchronization change failed because
`Response.json()` was called inside a Playwright `page.on("response")`
callback. The sync dispatcher blocked while waiting for the body; the main
test then reported no parsed options schema, and browser teardown surfaced
`TargetClosedError`. Commit
`2ea8665da49709e4696b9b079814322d79e99386` now stores the Response in the
callback and reads its body in the main test flow. It still waits for the
returned ordered advanced-option flags to match the rendered controls and
the details hidden state before clicking. Exact-head CI is pending.

### Next steps

1. Wait for OmniCortex exact-head CI on `2ea8665d`; inspect the browser job
   and the full pytest result, not just the overall workflow status.
2. Let the Carbide documentation-only update run finish; verify Gateway,
   source pin/adapter checks and the now-passing MODPOST without conflating
   the existing RKNPU sanitizer failure.
3. On the physical Orange Pi/MI50 host, collect full output from
   `sudo ./scripts/check-mi50.sh` before changing kernel, firmware or ROCm.
4. Preserve the existing ROCm prefix unless its ROCm version, input hash or
   Armbian-ref provenance proves it stale.
5. Perform physical KFD/HIP/parity, image boot and inference qualification
   separately from CI.

**Still unverified:** physical MI50 PCIe/BAR, KFD and HIP runtime, Orange Pi
image assembly/boot, backend parity, and model inference/soak.


## 2026-12-11 — Next build test gate handoff

**Build gate:** `scripts/test-next-build.sh`  
**Launcher mode:** `scripts/build-local.sh test`  
**Automatic enforcement:** `image` and `build` modes  
**Reports:** `Carbide/build/test-reports/next-build-*.log`

The gate runs against the exact, clean source clones already validated by
`build-local.sh`. It executes the MI50 deterministic CI tests, Carbide
Gateway/service/device-policy/adapter tests, and the pinned OmniCortex
accelerator/installer probe tests. Failure in any required command blocks
patch/image assembly. The report is persisted outside the source trees.

The image remains the MI50 core-only platform base. Native ARM64 Resolute
customizer and gfx906/ARM64 kernel compilation must be green on exact-head
MI50 CI before building; they are not faked on x86. The final MI50 builder
then compiles the pinned sources and runs the authoritative read-only rootfs/
ELF/systemd/udev/checksum/split-reassembly/readiness audits.

The full OmniCortex UI and llama.cpp suite belongs to the later complete
workbench-containing standalone image, not the current core-only image. The
physical gates remain 3/3 Orange Pi cold boots, 5/5 MI50 PCIe/driver/KFD cold
starts, 10/10 HIP smoke, complete GPU parity and a 30-minute inference soak
against the exact image SHA-256. Known RKNPU MEM_SYNC sanitizer cases 14–16
(`ret=-22`) block an eventual NPU-enabled image and are not silently waived.

**Not yet verified:** the new test gate has not yet been run on the maintainer's
actual source clones; current exact-head CI must validate the launcher tests
and shell syntax first.


## 2026-12-11 — Fail-closed build test gate follow-up

The pre-assembly test runner now checks for Git, Bash, Python/pytest,
ShellCheck, Go, `cc`, `readelf` and non-interactive sudo before invoking
the source test suites. The systemd policy test also depends on
`systemd-sysusers` and `systemd-tmpfiles`. The single upstream network read
is the exact Armbian `mountpoints.sh` at the immutable pinned ref, used to
prove the temporary-directory patch still applies and reverses exactly.

The retained test transcript uses a per-process suffix. The new fail-closed
test injects exit status 17 and verifies the image adapter is never invoked
past `image --check-only`, with the failed gate log retained.

Exact-head workflow
[48916133978](https://github.com/HelaFaye/Carbide/actions/runs/48916133978)
is the acceptance gate for this commit. No local image build or physical
hardware qualification has been performed.


## 2026-12-11 — Fail-closed test assertion correction

The initial regression run failed because the test expected the test-gate
event before the image `--check-only` preflight. The implementation correctly
performs the read-only preflight first. The corrected test requires:
`image --check-only` → test gate → failure exit, with no
`image --no-publish` invocation and a retained failed-test report.


## 2026-12-11 — Standalone test and combined build ordering

The `test` mode now runs without Docker/containerd inspection or profile
switching; omit `--containerd-root` and `--switch-docker-armbian`. The
combined `build` mode's regression checks that both non-building preflights
complete before the gate, and that the real patch and image stages run only
after it passes.


## 2026-12-11 — Test-gate transcript fixture fix

Exact-head run [48916501265](https://github.com/HelaFaye/Carbide/actions/runs/48916501265) confirmed both combined-build ordering and fail-closed image behavior. The remaining failure was limited to the fake gate not printing to stdout, which left the correctly captured report empty. The stub now emits a representative line; the next exact-head CI run must verify the retained transcript assertion.


## 2026-12-11 — Local-build document repair

The local-build procedure was restored from the prior verified commit after
a malformed insertion duplicated the document. The standalone `test` mode
command is now inserted once at the documented gate location. This repair
does not alter the launcher or tests.


## 2026-12-11 — Supported image entry point and test enforcement

The root README and image README now send maintainers through
`scripts/build-local.sh`. Direct calls to `image/build-platform-base.sh`
bypass the pre-build test gate and are not the recommended local image-build
route. Run `test` independently, then `image` (reuse prefix) or `build`
(patch validation plus image); each actual build mode enforces the gate again
after preflight.


## 2026-12-11 — Final build-entry documentation alignment

The image README's whole build section has been rewritten to remove legacy
direct adapter examples. For the next local artifact, use
`scripts/build-local.sh test`, then `image` to reuse the validated ROCm
prefix or `build` to validate the Armbian patch stack plus image. Both
assembly modes enforce the gate again. Test reports stay in
`Carbide/build/test-reports/`; the MI50 builder retains the final image
manifest and integrity report.


## 2026-12-11 — Exact-head CI result and current operator handoff

**Carbide PR:** [#3](https://github.com/HelaFaye/Carbide/pull/3)  
**Exact head tested:** ``46fcb143107c946b68fa946ceb7a410e5e781b18``  
**Workflow:** [48917887057](https://github.com/HelaFaye/Carbide/actions/runs/48917887057)  
**Result:** overall failure from the independent RKNPU offline sanitizer job; Gateway/ARM64 and Linux v6.18 RKNPU MODPOST jobs passed.

### CI detail

Gateway/ARM64 passed Go unit/race tests, ``go vet``, linked-host credential tests, service/systemd and GPU-device policy, immutable source-pin tests, NPU discovery/telemetry, Proxmox planning, adapter/local-launcher tests, failed-gate report retention and ARM64 cross-build.

The RKNPU Linux v6.18 module build passed. The pinned source is Linux `7d0a66e4bb9081d75c82ec4957c50034cb0ea449`, Armbian config `db15c9ea657a9723dfb62d0c862d17a33987d12a`, and driver `a6bcdb120b8a21255c6520f0504a13a5d37b9045`. AArch64 `rknpu.ko` passed MODPOST against built-in `vmlinux` exports with **zero warnings**. Module SHA-256: `df38db497c2cabb3250e93fa0b7154a8d2e6a77a8c34a08ea9ed7abc58db6db1`. Retained report: [artifact 16591588555](https://github.com/HelaFaye/Carbide/actions/runs/48917887057/artifacts/16591588555); artifact ZIP digest: `60db908e0cb125438e1c8443d7c4be628bd7dcfe3cc7cfd6e0bf834a603e2680`. This is build/link evidence only, not module installation or hardware qualification.

The offline sanitizer suite passed 16/19 cases and failed MEM_SYNC cases 14–16 with `ret=-22`. Source review found that `rknpu_gem_sync_is_valid()` rejects size zero, even though the ioctl contains a validated-empty-range no-op. Earlier PR #8 documented empty syncs as no-op, while the later strict-range PR #12 appears to have removed that allowance together with over-range tolerance. The old stress test's expected result for `offset == object_size, size == 0` conflicts with the new extracted test. See [Carbide issue #4](https://github.com/HelaFaye/Carbide/issues/4). Keep this separate from the MI50 core image and resolve the intended UAPI contract before changing the candidate.

### Local next-build gate — passed; patch validation next

The maintainer ran the standalone gate on the Arch host after refreshing
sudo. It passed **29 test groups, zero failures**, using these exact source
revisions:

- Carbide: `62e8feb96c62dcb9e2ad2c90b7c53cb32da3542e`
- MI50 detached pin: `869820ec8d86703932b70bba48bc86e854b5738e`
- OmniCortex detached pin: `c310dbcb5194d4208024ae04e85b53da75ee555b`

Transcript:
`$VOL/Carbide/build/test-reports/next-build-20261212T052556Z-435520.log`.
The CLR version-script regression was conditionally skipped because
`MI50_CLR_SOURCE` is unset until the later HIP build stage. Both OmniCortex
pytest groups passed with a third-party AnyIO deprecation warning.

Test-only mode did not inspect or change Docker/containerd, apply Armbian
patches, compile the kernel, rebuild ROCm or assemble the image.

### Next local action — patch-only validation

Preserve the existing cached ROCm prefix and use the current external
containerd root. The wrapper verifies the daemon-selected root against the
requested path, runs MI50 `patch --check-only`, then runs Armbian's
kernel-patch action. It does not rerun the standalone gate and does not
compile the kernel, rebuild ROCm or assemble an image.

```bash
sudo -v
bash "$CARBIDE_SOURCE/scripts/build-local.sh" \
  --carbide-source "$CARBIDE_SOURCE" \
  --mi50-source "$MI50_PIN" \
  --omnicortex-source "$OMNI_PIN" \
  --builder-root "$VOL/mi50-arm/build" \
  --containerd-root "$VOL/containerd-root" patch
```

After patch validation, reproduce the existing prefix's legacy
`PREFIX_INPUTS_SHA` using the initialized submodule's historical path label
`$VOL/Carbide/platform/mi50-arm`. The manifest expects
`1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
Do not start image mode until the path-sensitive hash is reproduced and the
pinned source inputs are proven compatible. Do not rebuild or discard ROCm
to work around an unexplained fingerprint mismatch.

**Still pending:** Armbian patch-only validation; authoritative ROCm prefix
fingerprint reconciliation; image assembly and rootfs audit; Orange Pi boot;
MI50 PCIe/KFD/HIP/parity; inference soak. The RKNPU sanitizer failure
remains separately tracked in issue #4 and is not part of the MI50 core
image payload. Keep PR #3 open while these validation steps remain.

## 2026-12-11 — Maintainer-host test gate and prefix handoff

### Exact source inputs

Carbide PR #3 branch `fix/rocminfo-runtime-integration` was pulled to
`68dea4e798ef7acc68988a17aad9d27dea8719eb`.

The clean integration inputs used for the maintainer-host test gate were:

- Carbide: `68dea4e798ef7acc68988a17aad9d27dea8719eb`
- MI50 detached pin worktree: `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`
- OmniCortex detached pin worktree: `c310dbcb5194d4208024ae04e85b53da75ee555b`

The normal MI50 development checkout remains on
`feat/cross-rocblas-hipblas` at
`9f914dc40cf9bde2c99e839d32997ca0289c796c` with an uncommitted
`scripts/build-rocm-arm64-cross.sh` change. Preserve it. The immutable MI50
pin and OmniCortex pin are separate detached worktrees:
`$VOL/mi50-arm-carbide-pin` and `$VOL/OmniCortex-carbide-pin`.

### Local gate result

`scripts/build-local.sh test` passed **29 groups, zero failures** on the
maintainer's Arch host. The CLR version-script ABI test was conditionally
skipped because `MI50_CLR_SOURCE` is not set until the later HIP build
stage. Transcript:
`$VOL/Carbide/build/test-reports/next-build-20261212T042240Z-415723.log`.

No Armbian patch validation, image assembly, or ROCm rebuild was started.

The gate did expose an implementation bug: Python wrote untracked bytecode
directories under Carbide `scripts/`, `server/tools/`, and `tests/`.
The next test-runner commit
`0bb06b131c25e66f6819ef56488e9abb14af439f` exports
`PYTHONDONTWRITEBYTECODE=1` to prevent that side effect. This needs exact-head
CI and a repeated local gate before it is treated as verified. After pulling
that commit, inspect the three generated directories and remove only those
verified generated `__pycache__` directories; then rerun the gate and check
that Carbide, the MI50 pin worktree and OmniCortex pin worktree remain clean.

### Cached ROCm prefix

The existing prefix is under:

`$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross`

Manifest values:

- `ROCM_VER=6.3.3`
- `ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a`
- `MI50_REPO_SHA=bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`
- `PREFIX_INPUTS_SHA=1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`

The cached `target-rocm/bin/hipcc` and `target-rocm/bin/rocminfo`
executables exist. A hand-calculated comparison returned
`332e99f92f490de8c6c9e16580a4cf7cd623455668395bbe9d7ef6ef868f4a28`,
but that command mistakenly used `\\.patch` rather than the correct
single-backslash ERE `\.patch`, likely omitting patch files. Discard that
comparison; it does not establish a stale prefix. The canonical image
runner's `prefix_inputs_sha()` and manifest comparison are authoritative.
The recorded original MI50 source SHA is allowed to differ from the current
image-builder source SHA when the ROCm build script and its referenced patch
contents are unchanged.

### Next steps — strict order

1. Pull `fix/rocminfo-runtime-integration` to the newest PR head.
2. Inspect the three named untracked `__pycache__` directories, then remove
   only those generated directories if their contents are Python bytecode.
3. Rerun `scripts/build-local.sh test` with the exact three pinned inputs.
   Verify that all source checkouts remain clean afterward.
4. Recalculate the fingerprint using the correct regex
   `patches/[[:alnum:]_.-]+\.patch`, or proceed directly to the wrapper's
   read-only `preflight`, which invokes the MI50 runner's authoritative
   image check and prefix-input hash check.
5. Verify the live containerd root selected by dockerd is
   `$VOL/containerd-root`.
6. Proceed to `image` only if test, containerd, storage, builder preflight
   and exact ROCm prefix-input validation all pass. Image mode does not
   rebuild ROCm; a mismatch must be diagnosed before choosing any rebuild.

The RKNPU MEM_SYNC cases 14–16 remain an independent open issue and are not
in the MI50 core-image payload. Physical Orange Pi boot, MI50 PCIe/KFD/HIP,
GPU parity and inference soak are still unverified.


## 2026-12-11 — Bytecode fix verified; ROCm prefix fingerprint handoff

### Maintainer-host gate

The maintainer pulled Carbide PR #3 to
`a928c7f7c1b097acaa454cb93afbac81fdeb5fde`. The initial
`__pycache__` pollution was inspected; all files were Python `.pyc` files,
and only those three generated directories were removed. The updated gate
exports `PYTHONDONTWRITEBYTECODE=1`.

The repeated exact-source gate passed **29 groups, zero failures**. Report:
`$VOL/Carbide/build/test-reports/next-build-20261212T050242Z-430430.log`.
Afterward Carbide had no untracked test output; its only short-status entry
was `M platform/mi50-arm` (initialized submodule checkout state). The
external detached MI50 and OmniCortex pin worktrees were clean at
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee` and
`c310dbcb5194d4208024ae04e85b53da75ee555b` respectively.

### Prefix evidence and next diagnostic

Existing prefix:
`$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross`.

Manifest:
- ROCm: `6.3.3`
- Armbian ref: `db15c9ea657a9723dfb62d0c862d17a33987d12a`
- Original MI50 source: `bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`
- Legacy `PREFIX_INPUTS_SHA`:
  `1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`

The cached `target-rocm/bin/hipcc` and `rocminfo` both exist and
`file` identifies them as AArch64 ELF executables. Their hashes were
recorded in the maintainer's terminal output.

Remote MI50 comparison `bb2bcf5...49580a3` is 22 commits ahead.
`scripts/build-rocm-arm64-cross.sh` is byte-identical at both commits
(blob SHA `3406007f7d48ad4fbc6a96825ea6c94e24a7e24d`); the
`prefix_inputs_sha()` function at the old and new refs is also identical.
The compare lists image preparation/runner/docs changes but no referenced
ROCm patch paths. The legacy algorithm hashes absolute filenames in
addition to contents, so a different worktree root can produce a different
fingerprint even with identical build inputs. The first manual hash command
also used an over-escaped patch regex and must not be used.

**Next:** reconstruct the old manifest digest from Git blobs at
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, using the source-root path
label that was used when the prefix was built. Check candidate roots
`$VOL/mi50-arm`, `$VOL/mi50-arm-image-build`, and
`$VOL/mi50-arm-image-build-e3c1d2a`. Compute the same digest for pin
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee` with the same path label.
Proceed only if the reconstructed old hash equals the manifest and the
pinned hash is identical. Then fix the path-sensitive legacy fingerprint
handling in the MI50 runner in a reviewed MI50 PR, update Carbide's gitlink
to that reviewed commit, and verify the migrated/reused prefix before image
assembly. Do not rebuild or rewrite the prefix manifest speculatively.

Latest Carbide run on head `a928c7f7...` is
[48933668380](https://github.com/HelaFaye/Carbide/actions/runs/48933668380):
Gateway/ARM64 passed, offline RKNPU MEM_SYNC cases 14–16 failed, and
Linux 6.18 MODPOST was still running at the latest inspection. Keep that
independent RKNPU issue out of the MI50 core-only image qualification.


## 2026-12-11 — current local image-build handoff

The local host confirmed dockerd uses the external containerd root
`$VOL/containerd-root`; Docker's distinct data root is `$VOL/docker-root`.
The containerd directory is daemon-owned, so the unprivileged maintainer
process must not need to `cd` into it just to canonicalize its path.

Carbide PR #3 now resolves the expected root with Python
`os.path.realpath()` and covers a mode-000 test directory. The test passed
in exact-head Gateway/ARM64 CI. MI50 PR #9 applies the same no-chdir rule in
the storage capacity helper, with a shell regression that makes `cd` fail.
MI50 exact-head standard and gfx906 CI both passed; the self-hosted physical
MI50 job remains skipped. The current Carbide gitlink is advanced to MI50
`869820ec8d86703932b70bba48bc86e854b5738e`.

The user's separate developer MI50 checkout must remain untouched. Use the
existing detached pin worktree `$VOL/mi50-arm-carbide-pin` as the MI50 source
and `$VOL/mi50-arm/build` as the builder root. OmniCortex remains at its
existing exact detached pin.

Next, pull the updated Carbide branch and move only the detached MI50 pin
worktree to the gitlink above. Rerun the patch-only launcher command in the
local build runbook. It will validate the daemon root and Armbian patch stack,
but will not rebuild ROCm or assemble an image.

The ROCm prefix manifest still records
`PREFIX_INPUTS_SHA=1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
Previous Git-blob reconstructions proved the recipe script and listed patch
contents are identical at the original manifest source and reviewed pin, but
the absolute path label has not been identified. Test
`$VOL/Carbide/platform/mi50-arm` as the likely original submodule source
path. Do not rewrite the manifest or launch image mode until its legacy
fingerprint is reproduced and compatibility is implemented fail-closed.

The current Carbide CI's offline RKNPU sanitizer still reports the known
MEM_SYNC cases 14–16 failure (issue #4), a separate driver-candidate problem
that does not affect this MI50 image build. No local patch validation,
image assembly, Orange Pi boot or physical MI50 test is yet claimed.


## 2026-12-11 — latest workstation continuation

The maintainer fast-forwarded the existing Carbide checkout to
`62e8feb96c62dcb9e2ad2c90b7c53cb32da3542e` and advanced only the detached
MI50 pin worktree to `869820ec8d86703932b70bba48bc86e854b5738e`.
The original MI50 development checkout was not touched. OmniCortex remains
at its exact pin `c310dbcb5194d4208024ae04e85b53da75ee555b`.

The local launcher passed source-root, clean-tree and gitlink validation.
The standalone test gate exited before executing any test group because its
initial `sudo -n true` prerequisite failed: the sudo ticket had not been
refreshed. No tests, patch checks or image writes were performed by that
attempt. Run `sudo -v`, verify `sudo -n true`, and rerun the standalone test
mode. The local runbook's test command now puts the sudo refresh directly
above the invocation.

Exact-head Carbide CI run
[48935369398](https://github.com/HelaFaye/Carbide/actions/runs/48935369398)
has Gateway/ARM64 passed; the offline RKNPU sanitizer failed its known
MEM_SYNC cases 14–16; Linux 6.18 RKNPU MODPOST was still running at the last
inspection. Keep issue #4 separate from the MI50 image payload.

After the test gate passes, retry the patch-only launcher mode. The external
containerd root was identified as `$VOL/containerd-root`, with Docker's
separate data root at `$VOL/docker-root`. The no-chdir root canonicalization
and privileged procfs inspection fixes are included in current Carbide/MI50
pins. Do not begin image assembly until the existing ROCm prefix's legacy
path-sensitive fingerprint is reproduced and safely validated.


## 2026-12-11 — patch command correction and prefix fingerprint finding

The previous local command invoked Armbian's `kernel-patch`, which is an
interactive patch-authoring workflow. The log repeatedly reported
`No changes detected`, waited for edits and was then interrupted with
Ctrl-C. That run did **not** validate the patch stack.

MI50 PR #9 now replaces that command with noninteractive
`kernel-patches-to-git`, blanks both optional remote-push parameters and
validates the ANSI log using a fail-closed Python checker. Seven focused
fixtures passed in the exact-head standard CI. Current MI50 pin:
`46664ce4673380a3769e8a6312a70e5d61eeae7e`.
Standard CI run
[48939049535](https://github.com/HelaFaye/mi50-arm/actions/runs/48939049535)
passed its checks, Linux 6.18 ARM64 TTM compile and Resolute ARM64
customizer. Gfx906 workflow
[48939049536](https://github.com/HelaFaye/mi50-arm/actions/runs/48939049536)
was still running its container initialization at this note's creation;
self-hosted physical-MI50 testing is skipped.

The cached prefix's historical hash has been reproduced exactly from
MI50 source `bb2bcf53f050b7adf52b3c5dbab5717b949ca95b` by using
`$VOL/Carbide/platform/mi50-arm` as the path label:
`1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
The original-to-current MI50 compare is 27 commits ahead and contains no
changes to the cross-build script or any of its nine referenced patch
files. This establishes that the recorded digest is path-sensitive and
that those recipe/patch inputs remain identical at the new pin.

### Next steps

1. Fast-forward the existing Carbide checkout to PR #3's new exact-head
   commit and move only the detached MI50 pin worktree to
   `46664ce4673380a3769e8a6312a70e5d61eeae7e`. Do not alter the separate
   MI50 developer checkout or the OmniCortex pin.
2. Run `scripts/build-local.sh patch` through Carbide. The MI50 runner must
   use `kernel-patches-to-git`; confirm the log checker passes on the live
   Armbian cache. This is patch validation only, not kernel compilation.
3. Implement and test fail-closed legacy fingerprint compatibility using
   the verified historical path label. Do not rewrite the prefix manifest
   or rebuild ROCm to bypass the check.
4. Only after patch validation and prefix reuse are both accepted, run
   image-only assembly and the rootfs/image integrity audit.
5. Keep Orange Pi boot, MI50 PCIe/KFD/HIP/parity and inference soak as
   separate physical qualification gates. The offline RKNPU sanitizer
   issue #4 remains separate and RKNPU stays out of this core-only image.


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


## 2026-12-12 — live patch-only success; image build handoff

### Verified maintainer-host evidence

Armbian framework: `db15c9ea657a9723dfb62d0c862d17a33987d12a`.
Linux source: `commit:18432203ad73e7a43af5a25973d8c8f0746a8121`.
Run UUID: `cdff9771-d0a7-45e2-97a1-4f1f10e6cf2d`.

Retained ANSI log:
`$VOL/mi50-arm/build/ArmbianOPi5P/build-mi50-clean/output/logs/log-kernel-patches-to-git-cdff9771-d0a7-45e2-97a1-4f1f10e6cf2d.log.ans`.

Maintainer inspection found 273/273 patches applied; the expected
`userpatches/config/sources/families/rockchip-rk3588.conf` override and
kernel SHA were selected; the empty CAN override was skipped; CAN patches
4–6 were retained; both patch-only completion markers were present; and
there were no individual failed-application indicators. Eleven patches were
tagged `needs_rebase` for offset/fuzz, while `not_mbox` and
`archeology_failed` on the MI50 GTT patch are formatting/description
metadata warnings. The tmpfs mount was removed with an ordinary sudo
unmount after refreshing authorization. The source compatibility patch was
reversed. No kernel compilation or image assembly occurred in this run.

The formal `verify-armbian-kernel-patch-log.py` command has not yet been
recorded as run against this log; run it before image assembly and retain its
exit status.

### Current source pins

- Carbide PR #3 candidate: this handoff commit, with
  `platform/mi50-arm` pinned to
  `bb0945d771e8903025744ffed429bd932cf70f3d`.
- MI50 PR #9 candidate: same exact SHA; cleanup retry/sudo refresh hardening
  is included. Exact-head standard CI is pending.
- OmniCortex remains at
  `c310dbcb5194d4208024ae04e85b53da75ee555b`.

### Ordered next actions on the maintainer host

1. Fetch the current Carbide PR branch and MI50 PR branch. Preserve all
   existing developer worktrees; update only the dedicated pinned MI50
   worktree to the exact Carbide gitlink if it is clean and fast-forwardable.
2. Confirm the three source checkouts are clean and match Carbide's gitlinks.
3. Rerun `scripts/build-local.sh test`; the expanded gate contains 31 groups
   and must pass before image writes.
4. Run `scripts/verify-armbian-kernel-patch-log.py` against the retained
   `cdff9771-...` log with the RK3588 family path, kernel SHA and exact empty
   CAN override filename.
5. Run `scripts/build-local.sh image`, not `build`: the live patch-only
   stage has already run. Image mode performs read-only preflight and strict
   cached-prefix provenance validation, runs the 31-group gate, then builds,
   audits, compresses and stages the MI50 Resolute platform-base image without
   rebuilding ROCm. Keep publication disabled.
6. Review the exact image SHA-256, source/patch manifest, kernel build log,
   `amdgpu_ttm.o` compile evidence, rootfs ELF/dependency audit and all image
   integrity checks before considering a flash.

The result is a core-only MI50 Resolute platform-base image, not yet the
complete Carbide standalone product. Successful image assembly is not proof
of an Orange Pi boot or MI50 PCIe/KFD/HIP operation. Reflash only after the
full read-only image audit passes and a recoverable backup/boot path is ready.


### Current MI50 cleanup-hardened candidate pin

The current MI50 PR #9 head and Carbide gitlink are both
`1b9d132ca02089ed0f4c887a32fdbbf750e3eaa2`. This includes the interactive
sudo refresh/retry and safe tmpfs cleanup behavior plus the corrected static
regression assertion. Exact-head MI50 standard and gfx906 CI have started;
do not begin the image build until those checks pass.


## 2026-12-13 — Current handoff after MI50 platform merge

### Current immutable source pins

- Carbide branch: `fix/rocminfo-runtime-integration` (PR #3 remains open
  against `feat/arm64-platform-image-build`; not merged to Carbide `main`).
- MI50 `main` and Carbide `platform/mi50-arm` gitlink:
  `6810a56500001575faf5e8deee8e5e76aedd1774`.
- MI50 merge commit parents:
  `7d5a2dd5d764bcd16cf96e10a40df37e3ac77455` (PR #8) and
  `c29b836813607673af683333d540754d360ad1f3` (reconciled PR #9).
- OmniCortex remains pinned at
  `c310dbcb5194d4208024ae04e85b53da75ee555b`.

The MI50 repository's explicit `main` branch now contains the compatible
merged source history, but GitHub's default-branch setting is still
`claude/wonderful-mendel-d4h4r7`; do not assume the default has changed.

### Source and CI evidence

PR #8 fixed the Linux 6.18.67 RK3588 HDMI connector compile break with the
ordered `rk3588-1302-mi50-...` follow-up patch. It also integrated a
disk-backed sparse ext4 `.tmp` workspace, pre-created the Docker-visible
loop device, sudo keepalive, and kernel-package-specific build-log retention.

PR #9 adds fail-closed noninteractive Armbian patch-only verification,
ANSI-stripped log checks, strict path-independent ROCm prefix provenance,
daemon-owned containerd path handling, and more reliable rocminfo/KFD
diagnostics. Shared image-builder changes were manually reconciled so cleanup
never reverses the Armbian `.tmp` compatibility patch while its mount is
live and cached kernels must be accompanied by the log that built the exact
installed package.

Exact merged-tree/candidate CI results:
- complete standard `checks` suite: passed;
- Linux 6.18 ARM64 AMDGPU TTM object: passed;
- native Resolute ARM64 image customizer: passed;
- x86-64 and AArch64 libdrm builds: passed;
- gfx906 HSACO plus bitsandbytes HIP backend: passed on the reconciled PR #9
  head and on the merge-candidate run;
- physical-MI50 job: skipped.

The main-push workflow re-ran the same checks and the standard suite, TTM
object, customizer, and both libdrm targets passed. Its gfx906 container
startup was still in progress at the last status check; the identical source
workflow already passed on the exact reconciled source head and candidate
tree. No physical hardware execution is implied.

### Ordered maintainer-host actions

1. Update only the existing dedicated MI50 pin worktree
   `$VOL/mi50-arm-carbide-pin` to `6810a56500001575faf5e8deee8e5e76aedd1774`
   after checking that it is clean and the update is a fast-forward. Preserve
   the ordinary MI50 developer checkout; do not reclone or force-checkout.
2. Confirm the Carbide branch's gitlink, the dedicated MI50 worktree, and the
   unchanged OmniCortex worktree are clean and match their exact pins.
3. Re-run `scripts/build-local.sh test` from the existing Carbide checkout;
   the expanded pre-assembly gate must pass before image writes.
4. Run the formal Armbian patch-log verifier against the retained
   `cdff9771-d0a7-45e2-97a1-4f1f10e6cf2d` log using the exact RK3588 family
   config, Linux 6.18.67 SHA, and empty CAN override name. Do not repeat the
   live patch-stack run unless this verification fails and diagnosis requires
   it.
5. Preserve the existing ROCm 6.3.3 prefix. Use image-only mode through the
   Carbide adapter after the exact v1 legacy or v2 provenance check passes.
   Do not run `all` or `rocm` and do not rewrite the prefix manifest.
   Publication stays disabled.
6. Inspect the final image audit, raw and compressed SHA-256, manifest,
   exact kernel build log, rootfs ELF/dependency closure, and zstd integrity
   before considering any flash. Keep an explicit recovery/backup path.

Before launching another image command, inspect the existing terminal/process
state: the prior local image invocation had reached a sudo prompt. Do not start
a duplicate while that invocation may still be active.

The resulting artifact is only the MI50/Resolute platform base image. Carbide
gateway, inference engine, and OmniCortex Studio composition are still
unfinished. No local image assembly, final audit, Orange Pi boot, MI50
PCIe/BAR/driver/KFD, HIP correctness/parity, inference soak, thermal, or
physical qualification has been completed in this handoff. Do not flash or
describe hardware as qualified.


## 2026-12-13 — final source pin and CI handoff

Current Carbide branch head:
`f1fc9f48f3b35e1de245a9fdcdd7316592ece8c6`. Its MI50 gitlink points to
`6810a56500001575faf5e8deee8e5e76aedd1774`, the two-parent MI50 main merge
of PRs #8 and #9. OmniCortex remains unchanged at
`c310dbcb5194d4208024ae04e85b53da75ee555b`.

The merged MI50 main-push CI is green for the standard checks, ARM64 TTM
object, Resolute ARM64 customizer, x86-64/AArch64 libdrm and gfx906 HSACO/
bitsandbytes backend compile. The physical-MI50 job was skipped.

Carbide PR #3 Gateway/ARM64 CI passed on this updated pin. The separate RKNPU
offline regression still fails MEM_SYNC cases 14–16 (`ret=-22`), and its
Linux 6.18 MODPOST build was still running at the last check. This is not an
MI50 image-build regression. PR #3 remains open and based on
`feat/arm64-platform-image-build`; do not merge the incomplete Carbide
product-image integration to Carbide `main` solely to complete the MI50
source-pin synchronization.

Next on the maintainer workstation: update the clean dedicated MI50 detached
pin worktree to `6810a56500001575faf5e8deee8e5e76aedd1774`, confirm it matches
the Carbide submodule, and run the existing 31-group local pre-assembly gate.
Then verify the retained Armbian patch log and the cached ROCm 6.3.3 prefix
provenance read-only before image-only assembly. Inspect whether the earlier
image command is still active before starting another invocation. Keep
publication disabled and do not flash without a complete image audit and a
recoverable backup/boot path.

No local image, Orange Pi boot, physical MI50 driver/KFD/HIP execution,
parity or inference-soak evidence is claimed.

## 2026-12-13 golden-branch consolidation

Carbide PR #3 merged the platform/runtime integration into `main` at
`6bb4408451ce7e2dd9e94fc317c5160000b04361`. It retained the newer
OpenAI-compatible linked-host helper/tests and fixed the MI50 gitlink at
`6810a56500001575faf5e8deee8e5e76aedd1774`. The OmniCortex gitlink was
subsequently advanced from `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829`
to `adf932704803756dd7126d66b8dcafc95187be29` in PR #5. No local submodule
checkout was changed to produce the remote integration tree.

The exact-head Carbide CI run `49087882821` passed Gateway tests/ARM64 cross-build and the pinned Linux 6.18 RKNPU MODPOST build, but the separate offline RKNPU sanitizer job failed MEM_SYNC cases 14–16 (`ret=-22`). The known zero-length/empty-range contract mismatch remains tracked in issue #4 and is not evidence of an MI50 failure. Do not describe the overall workflow as green. No physical Orange Pi boot or MI50/KFD/HIP qualification is claimed.

## OmniCortex source pin update — merged 2026-12-13

Carbide PR #5 advanced `workbench/omnicortex` from
`dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` to
`adf932704803756dd7126d66b8dcafc95187be29` (88 commits, zero behind) and
merged at `da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`. The new head
includes the reviewed emotion registry/mapping, LittleBit Q6_K import,
operator-controlled MCP trust, deferred tool discovery, and tool-call
benchmark integrations. OmniCortex exact-main workflow
[49092917875](https://github.com/HelaFaye/OmniCortex/actions/runs/49092917875),
Carbide PR-head workflow
[49114792678](https://github.com/HelaFaye/Carbide/actions/runs/49114792678),
and Carbide post-merge workflow
[49114979828](https://github.com/HelaFaye/Carbide/actions/runs/49114979828)
all passed. The update changes only the gitlink and synchronized current-state
docs; it does not vendor OmniCortex into Carbide. No MI50/ARM64 hardware
qualification is inferred.


## 2026-12-16 — RKNPU MEM_SYNC candidate patch

### Branch and source pins

- Carbide branch: `fix/rknpu-memsync-empty-range`, based on main
  `9043749dd13d5e804a6d5bbeadf9f54cee7fb039`.
- Candidate driver remains pinned to
  `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`.
- The third-party repository was not modified. The only source workaround is
  the Carbide-owned patch
  `patches/rknpu/0001-memsync-allow-empty-in-range.patch`.

### Changes

- The patch permits `size == 0` only when flags are valid and the offset is
  within the closed object boundary. It keeps the subtraction-based bounds
  check, and therefore keeps rejecting nonempty ranges that extend past the
  object. It does not restore the former oversize-clamping behavior.
- `scripts/ci/test-rknpu-mem-sync.py` compiles the extracted production ioctl
  and the actual patched validator/UAPI enums, with deterministic test doubles
  only for kernel services. It runs the 19 upstream ioctl cases, one added strict-overrange ioctl case,
  and eight additional validator edge cases under ASan/UBSan.
- `.github/workflows/rknpu-candidate.yml` applies the patch to the exact
  fetched driver commit before the offline suite and runs for focused PRs as
  well as manual dispatch.
- `scripts/ci/build-rk3588-rknpu-module.sh` applies that same patch before
  the Linux v6.18 external-module build. Its manifest records the patch path
  and SHA-256.

### Validation state

The PR-head candidate workflow and exact ARM64 module/MODPOST job are pending.
The sanitizer source extraction is not equivalent to a loaded kernel module.
Even if both CI jobs pass, the remaining gates are: exact Armbian-patched
kernel compatibility, module installation/load/bind, RKNN runtime ABI query,
a controlled model execution with process-specific NPU evidence, output
correctness, CPU-fallback accounting, and sustained thermal/performance
qualification. Keep the candidate out of the MI50 core image and do not
advertise RK3588 NPU inference support yet.


## 2026-12-17 — exact Armbian current-kernel patch-stack validation

### Correct source mapping

For the Orange Pi 5 Plus `current` branch, the pinned Armbian framework
`db15c9ea657a9723dfb62d0c862d17a33987d12a` resolves:
- board family: `rockchip-rk3588`;
- Linux family: `rockchip64`;
- kernel major/minor: `6.18`;
- kernel patch directory: `patch/kernel/archive/rockchip64-6.18`.

That directory at the pinned framework revision contains 217 non-empty
root-level `.patch` files, no `series.conf`, and bare `dt/` and
`overlay/` trees. The earlier reference in this handoff to
`rockchip-6.18/series.conf` with 114 active patches described a different
patch directory; it is not the Orange Pi 5 Plus current source stack.

The stable Linux commit selected for this reproducible check is
`gregkh/linux@2c7bb1d0212c23234a9f85123eb7a36eecc76776` (6.18.66).
The rolling stable branch had advanced to 6.18.68 by 2026-12-14. Keep the
fixed SHA in the test manifest and resolve/record the kernel commit again
when preparing a new image; do not treat `linux-6.18.y` as a fixed pin.

### New exact-stack check

- Script: `scripts/ci/build-rk3588-rknpu-armbian-current.sh`.
- Workflow: `.github/workflows/rknpu-armbian-current.yml`.
- The script checks out Armbian at `db15c9e`, stable Linux 6.18.66 at
  `2c7bb1d`, and driver
  `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`.
- It uses Armbian's pinned `lib/tools/patching.py` and the board's
  `archive/rockchip64-6.18` patch path rather than independently guessing
  patch application order.
- It applies the Carbide-owned empty-MEM_SYNC patch, resolves the actual
  `linux-rockchip64-current.config`, builds `vmlinux`, and runs strict
  external-module MODPOST/build. The manifest retains source and patch hashes.

The exact-stack workflow has started on PR #6's current head; do not call it
passed until the patcher, kernel build and MODPOST steps all succeed. It is
still compile/source validation only: no module load, device binding, RKNN
runtime ABI query, NPU inference, numerical correctness, performance or
thermal qualification.


## 2026-12-17 — strict NPU owner diagnostic

The read-only probe now provides aggregate NPU driver-ownership status and
strict CLI assertions. On the Orange Pi 5 Plus RK3588, require the three cores
to be present and all bound to vendor RKNPU with:

```bash
python3 scripts/probe-rk3588-npu.py \
  --require-driver-owner rknpu --expect-device-count 3
```

The equivalent `rocket` owner is selectable for a Rocket test profile.
Mixed, partially-bound, unbound, and incorrect-device-count outcomes fail.
The probe does not load/unload drivers or alter device state. Synthetic
three-core fixtures test the strict check; exact-head core CI is pending.


## RKNPU validation harness correction — 2026-12-17

The exact Armbian current-kernel run completed the kernel build and RKNPU module MODPOST, then failed only when compiling the static ARM64 initramfs helper because the workflow omitted the target libc development headers. The workflow now explicitly installs `libc6-dev-arm64-cross`. Await a new exact-head run before claiming the QEMU insert/unload smoke test. This is not a physical RK3588 NPU test.

## 2026-12-17 — QEMU smoke-test follow-up
 The script records the exact QEMU argument vector in `qemu-command.txt`; the build manifest records that file's SHA-256 alongside the machine/network configuration.

The current Armbian patch-stack build and RKNPU module compile/MODPOST passed on exact-stack run [50010547940](https://github.com/HelaFaye/Carbide/actions/runs/50010547940), but its generic ARM64 QEMU module test failed before boot because QEMU could not find `efi-virtio.rom`.

Root cause in the test invocation: the serial-only QEMU command omitted a network setting, allowing QEMU's default user-mode network device/NIC to be created. The test does not need networking. Its command now includes `-nic none`, which QEMU documents as suppressing the default NIC, and the JSON build manifest records the network-free configuration. See [QEMU network options](https://www.qemu.org/docs/master/system/qemu-manpage.html#network-options).

Next: run PR #6's exact-head `RKNPU Armbian current-kernel validation` workflow; require kernel build, module build/MODPOST and QEMU insert/unload to pass. Do not report QEMU success until the log contains both module insertion and removal PASS lines. Even a pass remains generic AArch64 QEMU only, not RK3588 NPU emulation, a physical-device driver load, RKNN runtime ABI validation, inference, accuracy or performance qualification.

## 2026-12-17 — licensing/source-provenance handoff

Documentation PR [#9](https://github.com/HelaFaye/Carbide/pull/9) merged at `bce650b4e8456cba669b502f423704e740f067c5`. Its exact-head CI run `50036067090` passed. The licensing records describe the reviewed source baseline `22e7b54505882eabc915bf516d6f801cd512cdea`; the merge itself adds documentation only. The source inventory is in `docs/LICENSING.md` and `docs/THIRD_PARTY_INVENTORY.md`.

Do not add a root Apache license or bulk SPDX tags yet. Confirm the human/legal rights holder and contributor chain for Carbide-owned paths; preserve the two source gitlinks and their exact pins; retain GPL terms for PR #6's kernel-derived driver patch; keep PR #7 checkpoint/model terms separate; and resolve Rockchip SDK redistribution before packaging. The optional Proxmox build requires its own package-level license inventory.

The inventory is not an SBOM and does not qualify the eventual rootfs. Before publishing, generate notices and an SBOM from the exact image artifact and include OS firmware/package metadata, ROCm/LLVM components, engine, Python/Go dependencies, model/tokenizer/dataset assets and any Proxmox-only packages. No source, image or hardware qualification is claimed by this documentation update.


The December 17 licensing refresh changes documentation only. Keep the Apache-2.0 scope limited to cleared Carbide-owned files; preserve the MI50/OmniCortex gitlinks and their independent license posture; keep RKNPU kernel-derived material GPL-2.0; and keep LittleBit checkpoint, Qwen3 base model, Rockchip SDK and Proxmox/package obligations separately classified. No root `LICENSE` or complete image SBOM/notices are ready.


## 2026-12-16 — LittleBit RKNPU operator POC

Branch: research/littlebit-rknpu-poc, based on Carbide main
9043749dd13d5e804a6d5bbeadf9f54cee7fb039. Kept separate from the RKNPU
driver/MEM_SYNC PR #6.

The first implementation is under
scripts/research/littlebit_rknpu/:

- littlebit_linear.py: packed-factor decode, exact scale fold, unfolded
  reference, folded two-matmul reference, and dense diagnostic reconstruction.
- extract_layer.py: local Safetensors single-layer extractor. Requires
  config.json, littlebit_config.json, and model.safetensors; does not download,
  execute remote code, invoke Transformers, or deserialize pickle.
- test_littlebit_linear.py: deterministic synthetic packing, residual,
  scale-folding and parity tests.
- README.md: reproduction commands, NPU feasibility gates and licensing.

Run the offline CPU gate:

    python3 -m pip install 'numpy>=1.26,<3'
    python3 -m unittest discover -s scripts/research/littlebit_rknpu -p 'test_*.py' -v
    python3 -m py_compile scripts/research/littlebit_rknpu/*.py

To inspect/extract the real model, first obtain the locally licensed
LittleBitLLM/littlebit-qwen3-8b-0.55bpw checkpoint (about 3 GB), then:

    python3 scripts/research/littlebit_rknpu/extract_layer.py --model-dir /path/to/checkpoint --list-modules
    python3 scripts/research/littlebit_rknpu/extract_layer.py --model-dir /path/to/checkpoint --module model.layers.0.self_attn.q_proj --output ./littlebit-qwen3-8b-layer0-qproj.npz

The exporter requires PyTorch and Safetensors in its dedicated environment.
It hashes the full weights file by default; use --skip-model-sha256 to skip
that pass. The float32 NPZ is a research export, not an RKNN model.

No checkpoint was downloaded, no actual layer extracted, and no NPU
runtime/operator/hardware test was run in this stage. The checkpoint/code are
CC BY-NC 4.0; keep all use non-commercial and do not bundle/redistribute the
weights. The published Qwen3-8B weights are an early 0.5-epoch checkpoint.
Next: exact-head CI, real checkpoint extraction, working-set measurements,
runtime/SDK licensing and INT8 matmul mapping, then a physical-board operator
test.


## 2026-12-16 — RKNN MatMul follow-on finding

Two exact-head CI workflows passed on PR #7 head
33a5e1d733cbac99df7734b7e4cbc8b556d2e0f2:
- LittleBit packed-factor CPU parity: run 49987242788.
- Carbide Core CI and ARM64 cross-build: run 49987242775.

Rockchip's direct MatMul API offers a possible two-stage route on RK3588.
The candidate one-path sequence is X*v2, MatMul with Vᵀ, intermediate
rank scaling v1*u2, MatMul with Uᵀ, output scaling u1, bias. The API
contains FP16/INT8/INT4 variants and documents AArch64 Linux usage. Yet
per-channel/per-group INT8 quantization is a known risk: open RKNN issue #550
reports all-zero results on RK3588 Linux with runtime 2.3.2/2.4.2a2. Treat
this as an explicit negative test case; do not assume fixed in v2.5.0 without
running the exact demo on hardware.

The latest public airockchip MatMul header is marked confidential/proprietary.
Do not copy it into Carbide or redistribute runtime libraries until exact
current SDK/runtime permissions are clear. The next coding stage should be a
minimal host-built AArch64 C/C++ conformance harness referencing SDK headers
and libraries supplied externally, with per-layer quantization first and
CPU-reference comparison. No such harness or physical-board execution has
been done yet.


## SDK-external RKNN MatMul conformance harness (2026-12-16)

The first runtime operator gate is now represented by a Carbide-owned C ABI
under scripts/research/littlebit_rknpu/cpp/. It loads a locally built adapter
shared object. The repository does not include Rockchip declarations, headers
or runtime libraries. The local bridge must only be built by an operator who
has verified express written permission for the exact SDK material.

The tested contract is signed INT8 x INT8 -> INT32, normal row-major layout,
symmetric per-layer quantization and zero points 0. It covers standalone
M=4/K=128/N=128 and a LittleBit-shaped two-stage path
M=4/input=128/rank=64/output=128. Each raw INT32 accumulator is checked
exactly against CPU dot products. The resulting quantized path is checked
against the FP32 LittleBit reference with a 3.5% relative RMS threshold.

The host CI adapter is a software mock only. It reports the HOST_MOCK flag,
prints that it is not NPU evidence, and is rejected by the executable's
--require-rknn guard. A real adapter must report exact runtime/target
metadata and handle vendor context, scalar qparams, I/O buffer binding,
synchronization and cleanup. Even real-adapter metadata is not independent
proof of process-specific hardware execution.

Upstream source was rechecked on 2026-12-16. The official airockchip/rknn-toolkit2
v2.5.0 tag resolves to 2c723177a94fac65cbc036d722907ddbc91980cf. Its Linux
ARM64 MatMul demo documents the RK3588 build target and INT8xINT8->INT32 mode.
The matching Linux header path is
rknpu2/runtime/Linux/librknn_api/include/rknn_matmul_api.h; Git blob
7a321b32cf652582f52be51c533b7fbae7db953b. That header explicitly describes
its contents as confidential/proprietary and prohibits use without express
written permission. Do not copy it into Carbide or bundle the runtime.

The first conformance mode uses symmetric per-layer quantization only. The
header says A/C quantization is per-layer only and supports per-layer B
quantization. Public issue #550 remains open, with zero comments, and reports
broken per-channel/per-group B quantization on RK3588 runtime 2.3.2/2.4.2a2.
The v2.5.0 release notes do not say that issue is fixed. We exclude these
quantization modes from the first gate.

No authorized bridge, runtime call or physical-board execution is included.
The mock only validates ABI/harness logic.


Ordered next actions:
1. Pass C++ harness compile/run and mock-rejection tests in exact-head CI.
2. Verify local SDK/runtime provenance and express written permission for the
   exact proprietary MatMul header/API.
3. Build/run the official v2.5.0 AArch64 Linux MatMul demo on Orange Pi 5 Plus.
4. Have the authorized operator build a local adapter implementing the
   Carbide ABI with per-layer symmetric quantization, I/O buffer binding,
   synchronization and cleanup.
5. Run the LittleBit two-stage fixture and retain raw accumulators, output
   parity, runtime metadata and independent process-specific NPU evidence.

The host mock does not qualify an RKNN runtime, device binding, NPU dispatch,
full model execution, performance, power or thermals.


## 2026-12-16 — MatMul host conformance result

PR #7 current validated source head:
`2b022605b7535e01f0b8354332f44d8c38c24bcc`.

Exact-head CI:
- Focused LittleBit/MatMul POC run [49989437777](https://github.com/HelaFaye/Carbide/actions/runs/49989437777): passed, 7 tests.
- Carbide Core run [49989437807](https://github.com/HelaFaye/Carbide/actions/runs/49989437807): passed, including the ARM64 Linux cross-build.

The POC compiled the new C++ adapter harness and software mock with warnings
as errors, tested standalone INT8xINT8->INT32 exact CPU accumulator parity,
tested the LittleBit-shaped two-stage quantized path against its FP32 CPU
reference (3.5% relative RMS limit), and verified `--require-rknn` rejects
the mock. The latest test wrapper preserves compiler diagnostics on future
build failures. The preceding C++ build attempt failed before tests; it was
not treated as a pass.

Next:
1. Do not vendor SDK headers or binaries. Obtain explicit use permission and
   local SDK/runtime provenance for the exact Rockchip MatMul API.
2. Run the official v2.5.0 AArch64 Linux MatMul demo on the Orange Pi 5 Plus.
3. Build an operator-maintained local adapter implementing the Carbide ABI,
   using symmetric per-layer quantization only.
4. Run the conformance harness with `--require-rknn`, retaining raw outputs,
   runtime/driver versions and process-specific NPU-use evidence.
5. Only after the standalone adapter passes, extract one licensed local
   LittleBit checkpoint layer and compare model-layer outputs.

No SDK-backed test, model checkpoint extraction, actual NPU execution,
correctness on the board, full LLM serving, performance or thermal evidence
has been produced.


## 2026-12-16 — current PR #7 head and next physical RK3588 gate

Current research branch state:
- PR: https://github.com/HelaFaye/Carbide/pull/7 (open, draft).
- Branch: `research/littlebit-rknpu-poc`.
- Head: `c62f73a2d79b2fd085ca06e6ff64ac6f989e1b1f`.
- Base: `main` at `9043749dd13d5e804a6d5bbeadf9f54cee7fb039`.
- Focused POC CI [49989716433](https://github.com/HelaFaye/Carbide/actions/runs/49989716433):
  success.
- Carbide Core CI [49989716429](https://github.com/HelaFaye/Carbide/actions/runs/49989716429):
  success, including the existing ARM64 Linux cross-build.

The new operator recipe is in
`scripts/research/littlebit_rknpu/README.md`. It follows the upstream
airockchip/rknn-toolkit2 v2.5.0 MatMul demo instructions at immutable commit
`2c723177a94fac65cbc036d722907ddbc91980cf`:
- AArch64 cross-build:
  `./build-linux.sh -t rk3588 -a aarch64 -b Release`.
- Board smoke:
  `./rknn_matmul_api_demo 2 4 64 32` with `LD_LIBRARY_PATH=./lib`.
- Capture demo exit/log, board/kernel, bound driver, exact runtime version,
  binary and library hashes, plus a concurrent NPU telemetry sample.

Do not run the SDK build or demo until the exact SDK use is authorized. The
public v2.5.0 MatMul header has an express-written-permission confidentiality
notice. Do not commit SDK headers, libraries, generated SDK build output or
the LittleBit checkpoint to Carbide. Keep all SDK work in an operator-owned
external directory.

Ordered next actions:
1. Operator verifies applicable SDK agreement and obtains the required
   authorization for the exact header/API/runtime.
2. Operator builds and runs the official demo on the Orange Pi 5 Plus; this
   environment cannot access that physical board.
3. Review the complete log and provenance before proceeding. A successful
   vendor demo is only the vendor runtime/device baseline, not proof of the
   Carbide adapter or LittleBit factorized operator.
4. Build the external authorized adapter and run the existing conformance
   executable with `--require-rknn`.
5. Require CPU/raw-accumulator parity, LittleBit two-stage error threshold,
   and independent evidence of NPU use by the test process.
6. Only then extract one authorized local checkpoint layer and move toward
   model-level tests. Keep per-channel/per-group B quantization excluded while
   issue #550 remains unresolved.

The host C++ mock and all current CI remain non-hardware evidence. PR #7 is
still draft/unmerged; PR #6 and main are unchanged.


## 2026-12-16 — combined Orange Pi 5 Plus + MI50 test

PR #7 branch `research/littlebit-rknpu-poc` now includes the combined
physical hardware runner:
`scripts/research/littlebit_rknpu/run_hardware_qualification.py`.
Its MI50 HIP source is `mi50_hip_qualification.cpp`; helper tests are in
`test_hardware_qualification.py`.

Run from the Carbide checkout on the actual Orange Pi 5 Plus after preparing
the authorized Rockchip demo. The Carbide adapter is optional for the first
bring-up:

```sh
python3 scripts/research/littlebit_rknpu/run_hardware_qualification.py \
  --rknn-demo-dir /userdata/rknn_matmul_api_demo_Linux \
  --output-dir "$HOME/carbide-hwqual-$(date -u +%Y%m%dT%H%M%SZ)"
```

The runner checks board identity, NPU driver/node, official Rockchip MatMul
and the demo process NPU fd, then builds and runs the MI50 HIP source. The
first run does not require a Carbide adapter and reports PARTIAL. After an
authorized external adapter is available, rerun with
`--rknn-adapter "$HOME/lib/libcarbide-rknn-adapter.so"` to execute the
additional Carbide real-adapter conformance path and process NPU fd check.
The MI50 HIP source runs for gfx906 with exact CPU parity, LittleBit
two-stage error threshold and process /dev/kfd + DRM render-node evidence. It saves
logs, hashes, probe/telemetry, optional ROCm and PCIe diagnostics and a
machine-readable report.

Prerequisites and the full acceptance contract are in
`scripts/research/littlebit_rknpu/README.md`. The test requires the exact
Rockchip SDK use to be authorized; vendor files remain external. AMD's
current ROCm matrix marks MI50/gfx906 unsupported in current official
distributions, so this tests the user's custom local ARM64 gfx906 runtime
only. No hardware result is claimed until the operator runs it.

The runner is diagnostic-only if invoked on another RK3588 or without
process-specific device descriptor evidence; those overrides cannot yield
overall PASS. It does not alter device settings and does not test
simultaneous accelerator contention, unified memory, full LLM inference,
power or thermal stability.


## 2026-12-16 — hardware runner validated by host CI

PR #7's combined hardware runner and its helper tests are in
`scripts/research/littlebit_rknpu/`. Implementation source head:
`0a021e388769ab0a91d915105ccf669a82fe57d4`.

Exact-head results:
- Focused POC [49998108003](https://github.com/HelaFaye/Carbide/actions/runs/49998108003):
  success, 9 unit tests, Python compilation and CLI check.
- Carbide Core [49998107934](https://github.com/HelaFaye/Carbide/actions/runs/49998107934):
  success, including ARM64 Linux cross-build.

These workflows do not compile the HIP kernel for gfx906 or run on the
Orange Pi/MI50. They validate the Python runner and existing software-only
adapter harness. The physical test remains unrun.

First run (no Carbide adapter required):
```sh
python3 scripts/research/littlebit_rknpu/run_hardware_qualification.py \
  --rknn-demo-dir /userdata/rknn_matmul_api_demo_Linux \
  --output-dir "$HOME/carbide-hwqual-$(date -u +%Y%m%dT%H%M%SZ)"
```

This must pass board identity, bound NPU inventory, vendor demo/process
device evidence, MI50 HIP build/execution, exact CPU parity and the
LittleBit-shaped 3.5% relative-RMS gate to produce a bring-up
`PARTIAL` (adapter not yet supplied). Full `PASS` additionally requires
the authorized external adapter via `--rknn-adapter`, adapter conformance
and its process-specific NPU fd evidence.

AMD's current official ROCm matrix lists MI50/gfx906 unsupported; the local
custom ARM64 gfx906 stack remains experimental. Do not claim general ROCm
support or production LLM readiness from this microtest.


## Short command for physical testing

The Orange Pi operator only needs to run this once from the Carbide checkout:

```sh
bash scripts/research/littlebit_rknpu/install-cbtest.sh /path/to/rknn_matmul_api_demo_Linux
```

Then `cbtest` (six characters) runs from any terminal and any working
directory. The demo and checkout locations are saved in
`~/.config/carbide/hwtest.conf` (or the XDG config directory). The
launcher passes through flags such as `--rknn-adapter` and writes a fresh
timestamped evidence report. It does not rebuild Carbide or the Rockchip
demo. The only per-run compilation is the small gfx906 HIP test kernel and,
when requested, the adapter conformance executable.


## 2026-12-16 — hardware qualification runner hardening handoff

PR #7 adds content-addressed MI50 HIP build caching, a 10-second default NPU
telemetry sample that overlaps accelerator work, strict three-core `rknpu`
ownership, a 14 GiB visible RAM floor for the 16 GB board variant, and expanded
report provenance. A cache-reuse unit test was added. Await exact-head CI
before calling this revision validated. The physical board, MI50 and
authorized real adapter remain operator-run gates.


## 2026-12-19 — RKNPU QEMU boot ROM overlap handoff

- Exact candidate branch: `integration/all-open-prs-20261219`; source baseline before this fix: `9b1b177810a6885b726d82df7cf9525f50f2681d`.
- Failure: pinned RK3588 QEMU with `-smp 8` wrote generic `bootloader` and `smpboot` ROM blobs to address zero. Root cause: `rk3588_bootinfo.loader_start = 0`, `smp_loader_start` remains zero, and no QEMU PSCI conduit/custom secondary boot hook is supplied for direct-kernel mode.
- The guest never ran; kernel/DTB, initramfs and module artifacts were built. This is an emulator boot configuration problem, not an RKNPU MODPOST or module compilation failure.
- Candidate fix: constrain this module/PCIe smoke to one QEMU vCPU, pass `maxcpus=1 cpuidle.off=1`, assert the guest sees exactly one online CPU, and add an explicit limitation to the generated manifest. Production image/DTB and QEMU's RK3588 model remain unchanged.
- Exact-head workflow must rerun before claiming the revised QEMU smoke passed. This validation is not SMP, PSCI, cpuidle, physical RKNPU compute, DMA, MI50 or hardware qualification.
- Next: run the exact candidate workflow, inspect guest serial output and manifest, then separately design a firmware-backed TF-A/PSCI secondary-core test if SMP coverage is required.


## 2026-12-21 — synchronized aggregate candidate handoff

**Exact candidate:** `integration/all-open-prs-20261219@ebbcb12c72976c9bebad66432ecb8ea7227d0bc7` (Carbide PR #15).

The branch now includes current `main` at `c2723d29d868efcab112512f919e36419839eef4` as its second merge parent. Compare reports 43 ahead / 0 behind. MI50 and OmniCortex gitlinks were not changed. The README pin mismatch was corrected to the actual MI50 gitlink `6ba8629ca3b32f0c9fbafc56a79c9eb2625786b5`.

**Exact-head evidence:** Carbide CI [#50765874319](https://github.com/HelaFaye/Carbide/actions/runs/50765874319) passed; LittleBit CPU operator POC [#50765874408](https://github.com/HelaFaye/Carbide/actions/runs/50765874408) passed; RKNPU candidate [#50765874316](https://github.com/HelaFaye/Carbide/actions/runs/50765874316) and Armbian current-kernel validation [#50765874522](https://github.com/HelaFaye/Carbide/actions/runs/50765874522) were still running at handoff.

### Next steps

1. Inspect the completed exact-head RKNPU and Armbian workflow jobs and artifacts. MODPOST and offline sanitizer success do not prove module load, NPU binding, DMA or compute.
2. Diagnose the QEMU external abort: the prior Linux 6.18.66 guest faulted at `clear_page+0x30` from `__create_pgd_mapping_locked` during `paging_init()`, before initramfs. Compare emulator memory/translation behavior against a known-good RK3588 kernel handoff; do not change production kernel or DTB based on an unlocalized guess.
3. Resolve Carbide issue #4 against the actual upstream MEM_SYNC contract and legacy stress-test expectations. Keep the patch GPL-scoped and the RKNPU module out of the production MI50 image.
4. Review MI50 gitlink `6ba8629...` and OmniCortex gitlink `adf93270...` in separate pin-update reviews. Do not move them to branch heads merely to reduce commit counts.
5. Keep physical Orange Pi boot, MI50 PCIe/BAR/AMDGPU/KFD/HIP, Rockchip NPU, LittleBit adapter and inference qualification as separate hardware gates.


## 2026-12-21 — RK3588 QEMU direct-boot memory-map investigation

**Current candidate:** `integration/all-open-prs-20261219@0d6ad3865be6ae87f0dd9dcd54eb13d88421fbab` (Carbide PR #15).

### Diagnosis

The last failed boot [#50524372368](https://github.com/HelaFaye/Carbide/actions/runs/50524372368) faulted at `clear_page+0x30` executing `DC ZVA`, called from `__create_pgd_mapping_locked` during `paging_init()`. The x0 value is a virtual pointer (`0xffffffffff32d000`), not a physical address. Do not infer a physical location by truncating it.

The pinned emulator maps RAM below `0xF0000000`, reserves `0xF0000000–0xFFFFFFFF` for devices, and maps any remaining RAM above 4 GiB. Its direct-kernel boot hands off to generic QEMU `arm_load_dtb()`, which drops the DTB root memory nodes and creates one contiguous memory bank of `ram_size`. A 4 GiB QEMU configuration therefore advertises the low device hole as RAM even though the emulator does not map it as RAM. This is the leading cause of the early allocation fault; the physical address of the failed ZVA has not been independently decoded.

### Candidate experiment

The RKNPU QEMU smoke now uses `-m 3800M` (3,800 MiB), so the generated contiguous DTB range ends at `0xED800000`, 40 MiB below the `0xF0000000` device aperture. This is intentionally a limited low-RAM boot test. High RK3588 remapped RAM and the full 16 GiB board memory topology are not advertised. The candidate also retains a JSON memory-layout record in the QEMU evidence manifest. No production kernel, DTB, image, or upstream QEMU source was changed.

Exact-head runs to inspect:
- [Carbide CI #50769756459](https://github.com/HelaFaye/Carbide/actions/runs/50769756459)
- [LittleBit POC #50769756456](https://github.com/HelaFaye/Carbide/actions/runs/50769756456)
- [RKNPU candidate #50769756340](https://github.com/HelaFaye/Carbide/actions/runs/50769756340)
- [Armbian current-kernel/QEMU #50769756590](https://github.com/HelaFaye/Carbide/actions/runs/50769756590)

These were queued/pending at handoff. Inspect the serial log, QEMU command, memory-layout JSON and exact image/kernel/DTB/module hashes. Count the test as successful only if it reaches the initramfs PASS marker and the expected module/device evidence is present. If it advances past `paging_init()` but later fails, diagnose the next earliest failure independently; do not loosen the gate.

### Next steps

1. Review exact-head run #50769756590 and artifact before any follow-up change.
2. If boot passes, retain the limitation that only 3,800 MiB low contiguous RAM is visible; do not claim full RK3588 memory or SMP/PSCI qualification.
3. If boot still faults, decode the virtual x0 through the active early page-table mapping before proposing another memory change.
4. Keep the RKNPU module out of the production MI50 image until physical NPU runtime and hardware gates pass.


## 2026-12-22 — RK3588 QEMU PSCI stall and PMU parent gating

**Candidate:** `integration/all-open-prs-20261219` (Carbide PR #15), on top of `36ade4e2eaedc9770f8671f007025adf9b7c4664`. Details are in `docs/PROGRESS.md` under the same date.

- **Root cause of the post-earlycon stall in run [#50769756590](https://github.com/HelaFaye/Carbide/actions/runs/50769756590):** the PSCI SMC traps into empty EL3 vectors because direct-kernel mode has no TF-A. The CI script now patches the pinned emulator, test-only, to use QEMU's built-in PSCI SMC conduit.
- **Next failure:** genpd `-EINVAL` on npu and vcodec sub-domains, because the PMU stub doesn't model parent gating. The CI script now patches the stub, test-only, so a gated parent reports its children's repair status as off. This is a modelling assumption, not measured silicon behaviour.
- **Local emulation result:** the edited CI script passed end to end locally (exit 0, guest PASS marker, `RK3588_VIRTIO_PCI_ENDPOINTS=1`, patch SHA-256 `04b4fa04…`). Exact-head CI run [#50944459621](https://github.com/HelaFaye/Carbide/actions/runs/50944459621) at `efb1c0e` passed with the same patch SHA-256.

### Next steps

1. Done: exact-head Armbian/QEMU run #50944459621 passed. Re-check the same evidence after any later emulator, kernel or harness change.
2. `RK3588_RKNPU_BOUND_CORES=0/3` is diagnosed (2026-12-22, `docs/PROGRESS.md`): the cores defer on the RK8602 `vdd_npu_s0` regulator at i2c1 `0x42`, which the emulator does not model, and their SCMI clock has no SCMI server in direct-kernel mode. It stays a known emulation limitation. Verify binding on the board with `sudo ./check npu` after the full image build.
3. Keep the smoke single-core. Do not claim TF-A, SMP, PSCI, CPU-idle or physical-NPU qualification.
4. Physical Orange Pi 5 Plus verification of real PMU parent-gating behaviour remains open. On the board, `probe-rk3588-npu.py --require-driver-owner rknpu` now matches the `RKNPU` platform driver name.
5. Issue #4 (MEM_SYNC): fixed in Carbide by patch 0001 (28/28 CI) with test-suite patch 0002; upstream unchanged at `a6bcdb1`. The upstream branch is pushed to the fork at `d092d87` and verified on the host and in QEMU (see `docs/PROGRESS.md`); the PR draft is `docs/upstream/rknpu-memsync-pr.md`. Decision (2026-12-22): submit it upstream only after board verification. On the board, run `sudo ./check npu`, then `sudo ./test memsync`; when both pass, add the board result to the draft's verification table, have the account owner open the PR from the compare link in the draft, and close issue #4.
