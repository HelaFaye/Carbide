# Integration plan

Updated: 2026-12-04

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


## Phase 6 — Proxmox VE ARM64 source-built host stack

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
for the 39 candidate upstream checkouts (32 GitHub candidates plus seven
official Proxmox Git-service repositories), 40 Debian Source-to-Git mappings,
40 exact signed-version/changelog-commit matches, no unresolved canonical
Git-service commit matches, discovery SHAs, exclusions and remaining source gaps.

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

The source map now covers 40 package names; all 40 have the highest source
version from this index, the exact immutable Git commit whose Debian
changelog begins with that source/version, and the matching changelog path
and line. The no-Recommends APT install plan selects 52 distinct Proxmox
Source names: 37 are mapped and all 37 have exact matching commits. Fifteen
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

The current upstream clone plan is 48 checkouts: 32 GitHub repositories and
16 canonical Proxmox Git-service repositories. In addition to pve-xtermjs,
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

The exact-tag audit checked 40 source-package commits across 37 unique
Git remotes. All lookups succeeded; no tag resolved exactly to those 40
commits. The subsequent candidate probe found an exact tag on AppArmor's new
version commit (`proxmox/4.1.1-pmx1`); the eight other new source commits had
no exact tag. The Proxmox Backup remote advertised 77 tags, none at the
selected `4.2.14-1` commit. A full tag audit of all 49 map entries is required;
exact tag-to-commit absence does not imply that a commit has no tagged ancestor.
 
The latest successful APT/tag-audit snapshot is workflow run
[47491717897](https://github.com/HelaFaye/Carbide/actions/runs/47491717897),
artifact `15921165482`, SHA-256
`f75f4404a3743cc319978aaee25f58a528173b715412c602175fed00cc927ee3`.
Its APT source-map digest is
`12265d9242ce920b12090247fae398dd0352331fc6a170aca88d418a99e59a77`.

The source map now has 40 entries with 40 exact changelog commit matches. Of
the 52 Proxmox source names selected by the no-Recommends APT simulation, 37
are mapped and all 37 have exact commits; the other six remain unmapped pending
Debian Vcs/packaging and licensing classification. This closes source
version-to-commit matching for the currently mapped install-profile sources,
not source diff review, build-Depends resolution, package builds or hardware
qualification.
