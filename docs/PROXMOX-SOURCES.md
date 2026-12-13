# Proxmox VE source-clone inventory and ARM64 package-build plan

Updated: 2026-12-04

## Purpose and boundary

Carbide will build a Proxmox VE 9 ARM64 package set for the Orange Pi 5 Plus,
then install that package set into **Armbian** images. Armbian remains the
image builder, bootloader, board configuration, device-tree and host-kernel
owner. This is not a Proxmox ISO/installer port and must not replace the
Armbian kernel with `pve-kernel`.

The initial Debian target candidate is Debian 13 Trixie because Armbian's
documented Proxmox VE integration targets Trixie and retains the Armbian
kernel. This is a compatibility starting point, not proof that Trixie is
better than Ubuntu Resolute for MI50 ROCm. The MI50 ROCm toolchain and runtime
must pass a Trixie compatibility audit before changing the existing Resolute
image baseline.

**Clone status: inventory and tooling only. No Proxmox repositories have
been cloned by this session.** We will use full local clones of upstream
repositories, not GitHub forks. The source checkouts will live outside the
Carbide Git working tree on a large local volume. Each clone keeps
`https://github.com/proxmox/<name>.git` as `origin`; no source is pushed to
`HelaFaye`, and no fork is required.

## Clone the upstream sources locally

The 32 GitHub candidates plus sixteen canonical Proxmox Git-service repositories form the candidate set for a separate external workspace. The clone helper does not create or update checkouts in CI.
The helper preserves full Git history and records each resulting HEAD SHA,
branch, origin, dirty state, and nested submodule revision in
`proxmox-source-manifest.json`. It does not fetch, reset, checkout, or overwrite
an existing clone. An existing directory with a different origin is rejected.

Run this from a Carbide checkout on the workstation, choosing a destination
on the large-volume drive rather than inside the Carbide repository:

```bash
python3 scripts/clone-proxmox-sources.py --destination /path/on/large-volume/proxmox-sources --dry-run
python3 scripts/clone-proxmox-sources.py --destination /path/on/large-volume/proxmox-sources
```

The full-history clone of `pve-qemu` recursively initializes its upstream
`qemu` submodule. Git resolves the relative `../mirror_qemu` URL against
`proxmox/pve-qemu`, so the nested checkout should retain
`https://github.com/proxmox/mirror_qemu.git` as its origin. The script
verifies that rather than creating a separate mirror clone.

The generated manifest is a local workspace record; it is not automatically
committed to Carbide. Review it against the authenticated 2026-12-04 Trixie binary-to-source inventory and
each source repository's changelog/packaging metadata before treating any
recorded commit as a build pin. The source heads
listed below are discovery snapshots, not the revisions that the helper will
force checkout. The helper clones each upstream's current default branch and
records the exact commit it receives.

## Signed package-index inventory and source-code provenance

The public Proxmox Trixie no-subscription repository is a **binary package
repository**, not a matching source-package archive. Proxmox's own repository
guide configures it with `Types: deb`; the Debian base sources are configured
with `Types: deb deb-src`. The live Trixie distribution index inspected on
2026-12-04 exposed `pve-no-subscription/binary-amd64` and
`pve-no-subscription/binary-arm64`, with no `source/` directory. Do not
expect a Proxmox `Sources.gz` from this component.

The binary `Packages` records still contain source-package identity through
the optional `Source` field (or the binary package name/version when that
field is absent), as well as binary versions and dependency metadata. These
records are sufficient to build a **binary-to-source version inventory**, not
to locate source archives or prove a Git commit.

Carbide now has
`scripts/inventory-proxmox-package-index.py`. It downloads the signed
`InRelease`, verifies it with `gpgv` and the Proxmox archive keyring, extracts
the ARM64 Packages.gz path from the signed SHA256 section, checks the
compressed index's exact size and SHA-256, then groups binary package records
by source package/version. It saves the original signed InRelease, verified
Packages.gz, JSON, and Markdown report outside the Carbide checkout.

Example on a Trixie workstation with the official keyring installed:

```bash
python3 scripts/inventory-proxmox-package-index.py \
  --keyring /usr/share/keyrings/proxmox-archive-keyring.gpg \
  --output-dir /path/on/large-volume/proxmox-index
```

The output files are
`proxmox-pve-trixie-arm64-package-source-inventory.json` and
`proxmox-pve-trixie-arm64-package-source-inventory.md`. The generated report
is an index snapshot, not a build lock. The Source field is not treated as a
VCS URL: the generator joins it to the explicit
`config/proxmox-source-repository-map.json` map and records the map file SHA-256.
Unmapped names stay labelled `UNMAPPED`. For every mapped source package,
resolve the signed-index version to an exact upstream tag/commit and compare
the checkout's Debian changelog and packaging metadata before approving a pin.


### Conservative package dependency closure

The same inventory generator now creates a machine-readable dependency closure
from the selected ARM64/all binary package records. Its default seed packages
are `pve-manager`, `pve-container`, and `qemu-server`; override or extend the
seed set by repeating `--seed-package`:

```bash
python3 scripts/inventory-proxmox-package-index.py \
  --keyring /usr/share/keyrings/proxmox-archive-keyring.gpg \
  --output-dir /path/on/large-volume/proxmox-index \
  --seed-package pve-manager \
  --seed-package pve-container \
  --seed-package qemu-server
```

The closure retains every dependency clause and OR alternative, expands all
alternatives whose package or virtual `Provides` record exists in this one
PVE component, and follows their transitive dependencies. Each selected
binary node carries its Debian Source package/version and the candidate VCS
mapping/status. Clauses with no candidate in this component are recorded as
`not-present-in-this-component`; many of these may be provided by Debian base
repositories or a different signed Proxmox component, so they are not treated
as proof of missing source code.

**This is a conservative over-approximation, not an APT solver.** It does not
evaluate version constraints, architecture restrictions, Multi-Arch rules,
versioned Provides or build profiles, and it does not decide which OR branch
APT would select. It is useful for source-closure review and spotting packages
whose VCS mappings are absent. It is not a final install plan, a source build
DAG, or proof that the selected versions are mutually compatible. The JSON
report contains the full clause-level graph; the Markdown includes the seed
set, closure package list and source mapping.

The no-subscription repository is explicitly described by Proxmox as suitable
for testing/non-production and as less extensively validated than the
enterprise repository. Use it here as a publicly inspectable version-discovery
input, not as a declaration that those binary packages are the production
release baseline. The final source set and package versions still need
enterprise/release alignment or an explicitly accepted source snapshot.

Primary upstream references:
- Proxmox repository configuration and SecureApt:
  https://github.com/proxmox/pve-docs/blob/master/pve-package-repos.adoc
- Signed Trixie repository distribution:
  https://download.proxmox.com/debian/pve/dists/trixie/
- Public ARM64 binary package index:
  https://download.proxmox.com/debian/pve/dists/trixie/pve-no-subscription/binary-arm64/

### Additional official Proxmox Git-service sources

The current pve-manager package metadata at commit
`e14bdc9a7d367b9e73dbec9456b4cd46f4f90753` (2026-12-03) declares runtime
minimums of `novnc-pve >= 1.6.0-4~`,
`proxmox-mini-journalreader >= 1.7`, and
`proxmox-termproxy >= 2.1.0~`. The `pve-xtermjs` source repository contains
the terminal frontend and the separate `proxmox-termproxy` Debian source
package in different subdirectories.

| Git checkout | Official Git URL | Debian source package(s) | Evidence and status |
| --- | --- | --- | --- |
| `pve-xtermjs` | `https://git.proxmox.com/git/pve-xtermjs.git` | `pve-xtermjs` in `xterm.js/`; `proxmox-termproxy` in `termproxy/` | Both nested control files identify the same Vcs-Git repository. The mirror head `57c1ad7c6937b7a6e42733c4938330866c36ba5c` (2026-11-30) has advanced to xterm.js `6.0.0-4`, while the signed 2026-12-04 index contains `pve-xtermjs 6.0.0-3`. Exact version commits: xterm.js `83a17e9c32aa2e6a795b26f5412ca7256e115e1c`; termproxy `2.1.0`, `e1ab45d3d60239e4ee3ba5058258ccdc34d6e43b`. |
| `novnc-pve` | `https://git.proxmox.com/git/novnc-pve.git` | `novnc-pve` | Signed Trixie `1.7.0-3` matches changelog commit `25ef2ee4a26e6aa2c1c91e7b644c7297cc17894a`; no exact tag points to the commit |
| `proxmox-mini-journalreader` | `https://git.proxmox.com/git/proxmox-mini-journalreader.git` | `proxmox-mini-journalreader` | Signed Trixie `1.7` matches changelog commit `a5dca1a3044226df598b24aaec73f3fc707f4302`; no exact tag points to the commit |
| `corosync-pve` | `https://git.proxmox.com/git/corosync-pve.git` | `corosync` | `3.2.0-pve1` changelog exact-match commit `7c144feb3a7bdce9fb2f5a5fb87cf1bee15e60a2` |
| `kronosnet` | `https://git.proxmox.com/git/kronosnet.git` | `kronosnet` | `1.36-pve1` changelog exact-match commit `628257e5aa3c1f7cd211536a4a458ea6658cb89d` |
| `proxmox-perl-rs` | `https://git.proxmox.com/git/proxmox-perl-rs.git` | `libproxmox-rs-perl` in `common/pkg/`; `libpve-rs-perl` in `pve-rs/` | Exact changelog commits `7b0d1c06e24ca85148b7ae2dfd464b8772483a31` (`0.4.4`) and `34cfa65acf5176fb54d6042acb1f732bc7e48c0f` (`0.16.8`) |
| `proxmox-backup` | `https://git.proxmox.com/git/proxmox-backup.git` | `rust-proxmox-backup` | Signed Trixie `4.2.14-1` matches canonical changelog commit `b6aa2aa4f45c9bc5aa25b5239604e258bf0ab4cb`; no exact tag points to the commit |

The nested packaging evidence for `pve-xtermjs` is at
[`xterm.js/debian/control`](https://github.com/proxmox/pve-xtermjs/blob/57c1ad7c6937b7a6e42733c4938330866c36ba5c/xterm.js/debian/control)
and
[`termproxy/debian/control`](https://github.com/proxmox/pve-xtermjs/blob/57c1ad7c6937b7a6e42733c4938330866c36ba5c/termproxy/debian/control).
The two entries both declare
`Vcs-Git: git://git.proxmox.com/git/pve-xtermjs.git`. Their changelog blobs
and control-file blob SHAs are retained in
`config/proxmox-source-repository-map.json`. The GitHub repository is a
read-only mirror; the clone tool now uses the canonical Proxmox Git-service
URL for `pve-xtermjs`.

The upstream GitHub repository `proxmox/novnc` is empty; it is not the source
for `novnc-pve`. The canonical Git-service changelogs for `novnc-pve` and
`proxmox-mini-journalreader` now match the signed Trixie versions at exact
commits. Neither commit has a tag pointing to it. Retain the immutable commit
SHA plus changelog line as the provenance evidence; do not invent a tag or
claim full source-diff/build review is complete.

The clone helper now includes **32 GitHub repositories plus eighteen canonical
Proxmox Git-service repositories, 50 candidate checkouts total**. The `pve-xtermjs`
checkout exposes both source package layouts in its manifest:
`xterm.js/` and `termproxy/`. The `proxmox-perl-rs` checkout exposes both
`common/pkg/` and `pve-rs/` package layouts. The canonical Proxmox Backup
checkout replaces the stale public GitHub mirror as the source candidate.

## Rules for local source checkouts

1. Clone each source from its canonical upstream URL in this inventory. Keep
   that upstream as `origin`; do not create or require `HelaFaye` forks.
2. Keep these source working trees outside the Carbide repository. Carbide
   records the final, reviewed package source revisions in a separate
   immutable build manifest after release alignment.
3. Preserve complete Git history and tags for ancestry, release and provenance
   review. Do not use a shallow clone for the package-source workspace.
4. Do not let a helper silently advance existing working trees. The clone
   utility only reuses a valid checkout with the expected upstream origin and
   records its current SHA; it does not fetch or change it.
5. Do not clone every repository in the Proxmox organization. The 39 listed
   repositories are a provisional inspection set, not a claim that all are
   required in the final image. Do not clone Proxmox Backup Server, Mail
   Gateway, Datacenter Manager, installers, archived projects or unrelated
   mirrors unless a concrete package dependency requires them.
6. Do not clone `mirror_qemu` as a separate top-level source by default. The
   `pve-qemu` checkout recursively includes its QEMU source submodule. Keep
   that nested origin on the Proxmox upstream unless Carbide later has a
   specific QEMU core patch to carry.
7. The x86-64 workstation is the build orchestrator/cache host, not an
   implicit target ABI. Build ARM64 Debian packages in isolated Trixie build
   roots. Cross-build only packages whose Debian rules and toolchain support
   it; use native ARM64 builders or validated ARM64 emulation for packages
   with architecture-sensitive build/test steps. Verify every .deb's control
   metadata and ELF architecture before publishing it to the local APT repo.

## Initial clone candidates

These rows identify the 32 GitHub mirror repositories and their observed
default-branch commits. The clone helper uses each repository's canonical
source URL from the inventory (including all sixteen canonical Proxmox
Git-service URLs); it does not create web forks or mirror repositories. This list
remains a provisional source-inspection set until the package closure review
confirms which packages are needed for the selected image profile.

The following source heads were read from each GitHub repository's default
`master` branch on 2026-12-04. These are **discovery snapshots, not approved
build pins**. Before pinning/building, compare each GitHub mirror with the
matching source package and current signed Trixie package metadata on
`git.proxmox.com` and in the signed Proxmox repository. Do not assume every
GitHub mirror is current.

### Required Proxmox VE control-plane and common components

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [pve-manager](https://github.com/proxmox/pve-manager) | `e14bdc9a7d367b9e73dbec9456b4cd46f4f90753` | Main PVE management/API package; hard-depends on multiple components below |
| [pve-cluster](https://github.com/proxmox/pve-cluster) | `c19303618e7078f7edc144bd6b4231b594538f29` | pmxcfs and cluster API packages; required by manager and guest tooling |
| [pve-common](https://github.com/proxmox/pve-common) | `54925b0ac565c164355f154b7f97d9cc031005cc` | Common Perl modules |
| [pve-access-control](https://github.com/proxmox/pve-access-control) | `7596eb2310938e19cb64b61e1d0544f5eaeab264` | Authentication, RBAC and access-control package |
| [pve-storage](https://github.com/proxmox/pve-storage) | `3ac027fd9fcd8fdfe6bb3acb1e4b58e8cd1cfde8` | PVE storage management library |
| [pve-http-server](https://github.com/proxmox/pve-http-server) | `c6685e4b195ea4ea8ebefee0cd9f03472770636d` | API/web server base |
| [pve-guest-common](https://github.com/proxmox/pve-guest-common) | `17c2695a747051d10641392c3608046046197d13` | Shared VM/container functionality |
| [pve-network](https://github.com/proxmox/pve-network) | `024540f0a61c90d4a39045c1ebbb3e5883a30e84` | Network and SDN integration |
| [pve-ha-manager](https://github.com/proxmox/pve-ha-manager) | `c86bca477f4e10763c470526ca33f8e2d656593b` | Transitive runtime dependency: current `pve-container` and `qemu-server` packaging depend on it; verify against the chosen source/package versions |
| [pve-apiclient](https://github.com/proxmox/pve-apiclient) | `c202fe1b9dcdd68b7f1701118d1294f8db69c010` | Perl API client library |

### Guest execution, container and firewall components

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [pve-container](https://github.com/proxmox/pve-container) | `44a1c931b6e66ce55b75e49b0daf0028d8426e88` | PVE container management package |
| [qemu-server](https://github.com/proxmox/qemu-server) | `2f13e34784c5e0fee0df5d7e9669e732f57ef359` | PVE VM orchestration |
| [pve-qemu](https://github.com/proxmox/pve-qemu) | `cd343f6d593756a0b3d80663f0c8ac7ca7d4b8fe` | PVE-patched QEMU/KVM Debian source package |
| [pve-firewall](https://github.com/proxmox/pve-firewall) | `8381d964b9f1f546a6df59fe4f9975f8eca148ef` | Firewall compatibility/package integration; required by current PVE container/network packages |
| [proxmox-firewall](https://github.com/proxmox/proxmox-firewall) | `a69a9b8902d9ea1cbb28dfb898508adbb87b665c` | Newer nftables-based firewall package |
| [lxc](https://github.com/proxmox/lxc) | `680dfc7595269dff54d7d262f3cb7dc4b5297f3d` | Proxmox's `lxc-pve` source; current pve-container requires it |
| [pve-lxc-syscalld](https://github.com/proxmox/pve-lxc-syscalld) | `410afbcbd5d629533ccb407072517dbe9525f5b2` | Syscall daemon required by pve-container |
| [pve-edk2-firmware](https://github.com/proxmox/pve-edk2-firmware) | `f37039e52d228a7844a90aa2aaf1e161ebd04fcd` | AArch64 guest UEFI firmware package; qemu-server declares an ARM64 dependency |
| [proxmox-backup-qemu](https://github.com/proxmox/proxmox-backup-qemu) | `c8ac375670d24d8b84778d3fe0f0ea574b67e9a3` | QEMU backup integration library; pve-qemu build dependency |
| [pxar](https://github.com/proxmox/pxar) | `091a8a382d0d6fc71025351fb35c51b1f3b0074d` | Proxmox archive-format Rust crate used by backup-related package builds |

### Management UI, documentation and localization

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [proxmox-widget-toolkit](https://github.com/proxmox/proxmox-widget-toolkit) | `9aa9f1f9d0541dd4aafe0196e3beeaafb30ff037` | ExtJS UI toolkit; pve-manager dependency |
| [pve-yew-mobile-gui](https://github.com/proxmox/pve-yew-mobile-gui) | `0889b25b46b2a9a5d883f7550dfb9748767a58f0` | Current pve-manager dependency |
| [pve-docs](https://github.com/proxmox/pve-docs) | `a253d3b3f2488a87286ff0e4b444b75ef9c2a970` | Produces `pve-docs` and `pve-doc-generator`; latter is a build dependency for many PVE packages |
| [proxmox-i18n](https://github.com/proxmox/proxmox-i18n) | `5741a3c46a2645f8eae3ba666276eb2ffedd6321` | Produces `pve-i18n` and `pve-yew-mobile-i18n` |
| [proxmox-yew-widget-toolkit](https://github.com/proxmox/proxmox-yew-widget-toolkit) | `e4af828ec21e19c639739367ad0a0a8bf48143b8` | Rust/Yew UI component toolkit used by the mobile GUI |

### Rust/Perl shared code and helper services

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [proxmox-rs](https://github.com/proxmox/proxmox-rs) | `cd1bb77a4bd944ee6af3877b954992e0ae0ff0b7` | Large Rust workspace containing shared crates including ACME, apt, API, auth, notify, schema, system and storage helpers |
| [proxmox-perl-rs](https://github.com/proxmox/proxmox-perl-rs) | `34cfa65acf5176fb54d6042acb1f732bc7e48c0f` | Product/common Perl bindings; required by PVE Perl packages |
| [perlmod-rs](https://github.com/proxmox/perlmod-rs) | `3a667956097b361a9ef40fa8a2f6c0e26711b025` | Rust-to-Perl binding/build macros |
| [proxmox-websocket-tunnel](https://github.com/proxmox/proxmox-websocket-tunnel) | `111d6efc5268100a7c8a2a44871c5158849b6826` | Helper service used by guest terminal tooling |
| [proxmox-mail-forward](https://github.com/proxmox/proxmox-mail-forward) | `3d51c307d7a61d5487007366f2e237b548580e0d` | Produces mail-forwarder and PVE notification worker packages |
| [spiceterm](https://github.com/proxmox/spiceterm) | `ed0cf40080ad190adf9b396c07fd33d50340cdc6` | Terminal helper package used by PVE manager |
| [vncterm](https://github.com/proxmox/vncterm) | `b8d28ad764934edf3f32721dcbbcfc301a5ded93` | VNC terminal helper package |

### Conditional source input: Proxmox Backup client

| Upstream repository | Observed upstream SHA | Status |
| --- | --- | --- |
| [proxmox-backup](https://github.com/proxmox/proxmox-backup) | `4940514b0f05d6cd6a5f711edfdd47c1fa41b537` | Stale GitHub mirror; do not use as a source pin. The signed Trixie source `rust-proxmox-backup 4.2.14-1` has a canonical Proxmox Git-service changelog commit, and the canonical repository is in the 48-checkout inspection set. Build only the selected client/file-restore package outputs, not the full Backup Server. |

### Items deliberately excluded or unresolved

- `pve-kernel`: excluded because the host kernel, modules, device trees and boot integration remain Armbian/MI50 platform responsibilities.
- `pve-installer`: excluded because Armbian builds the image; Carbide is not making a Proxmox ISO installer.
- `pve-rs`: its GitHub repository says it moved to `proxmox-perl-rs`; do not create a second fork.
- `proxmox-acme-rs`: its repository says it moved into `proxmox-rs`; use that workspace.
- `pve-doc-generator`: produced by `pve-docs`; do not clone as a separate repository.
- `proxmox/novnc`: its GitHub repository is empty. The source candidate is the Proxmox Git-service repository `novnc-pve.git` listed above, pending exact version/tag matching.
- `pve-xtermjs`: the canonical Git-service repository contains `xterm.js/` and `termproxy/` package subdirectories; both are now mapped. Their current changelog versions are discovery evidence, not proof of the signed repository package versions.
- `proxmox-mini-journalreader`: its Proxmox Git-service repository URL is in the clone set; exact source version/tag matching remains pending.
- `proxmox-yew-widget-toolkit-assets`: repository exists but no root `debian/control` was found; determine whether it is build-time asset input or a packaged dependency before cloning.
- `mirror_qemu`: nested QEMU source mirror; use as a read-only upstream submodule unless Carbide has a specific QEMU core patch to carry.
- Ordinary Debian/Armbian dependencies are consumed from authenticated Debian Trixie binaries unless a separate requirement calls for a source build. This exception does **not** apply to source packages selected from the Proxmox APT component: even when they share names with Debian packages (for example Ceph, Corosync, LVM2, RRDtool, libtpms or swtpm), the selected Proxmox source revision must be built from reviewed source.

## Build dependency facts verified from current Debian packaging

The following relationships were confirmed from upstream `debian/control`
files on 2026-12-04:

- `pve-manager` Build-Depends on `pve-cluster`, `pve-container`,
  `qemu-server`, `pve-doc-generator`, `proxmox-widget-toolkit`,
  `libpve-* ` packages, and other Proxmox helpers. Its runtime Depends also
  includes `pve-ha-manager`, `pve-firewall`, `pve-yew-mobile-gui`,
  `pve-xtermjs`, `pve-docs`, `pve-i18n`, and the mail/terminal helpers.
- `pve-container` requires `lxc-pve`, `pve-lxc-syscalld`,
  `libpve-storage-perl`, `pve-firewall` and `pve-ha-manager`.
- `qemu-server` requires `pve-qemu-kvm`; on ARM64 it also declares
  `pve-edk2-firmware-aarch64`.
- `pve-qemu` builds against `proxmox-backup-qemu` headers/libraries and
  its source tree has a `qemu` submodule pointing to
  `../mirror_qemu`.
- `pve-docs` produces both `pve-docs` and `pve-doc-generator`.
- `proxmox-i18n` produces both `pve-i18n` and
  `pve-yew-mobile-i18n`.
- `proxmox-mail-forward` produces `pve-notify-worker` as well as the
  mail-forward helper.

This is an initial dependency map, not a complete generated build graph.
Generate the final package DAG from the signed binary Packages index plus the
exact source commits selected for the build; compare every binary Source
package/version and dependency constraint. Do not look for a Proxmox Sources
index in the no-subscription component: its published Trixie component is
binary-only.

## Proposed implementation sequence

1. **Clone the candidate workspace:** run
   `scripts/clone-proxmox-sources.py` for the 39 listed upstream repositories
   on a large local volume. Keep the workspace outside Carbide and preserve the
   generated commit manifest. This is an inspection step, not yet a closed
   source set or package pin.
2. **Binary-to-source inventory:** run
   `scripts/inventory-proxmox-package-index.py` with the Proxmox archive
   keyring and save the signed ARM64 Packages snapshot outside the checkout.
   Use its Source fields and dependency metadata to enumerate source
   package/version pairs; this is not a source archive index.
3. **Source closure:** map each required source package/version to an
   authoritative VCS URL, tag and exact commit. Compare Debian changelogs and
   packaging metadata, and resolve the missing source cases above. Decide
   whether Proxmox Backup Client and optional UI assets are source-built or
   consumed from signed upstream packages.
4. **Pinned build graph:** select one mutually compatible source snapshot
   from the local clones, aligned to the signed Trixie package set. The
   2026-12-04 index contains `pve-manager 9.3.1` and `proxmox-ve 9.3.0`, so
   the earlier PVE 9.2-only target assumption is stale. Do not combine each
   repository's newest independent `master` commit. Pin Debian Trixie package sources, build
   dependencies, Rust toolchain, Node/WASM tooling and the Armbian kernel ABI.
5. **ARM64 package factory:** build in clean Trixie chroots/container roots;
   produce signed local APT metadata; retain `.dsc`, source archives,
   `.buildinfo`, `.changes`, .deb hashes, toolchain and logs. Cross-build
   only after per-package validation; use native/emulated ARM64 where needed.
6. **Compatibility and feature profile:** preserve Armbian kernel packages;
   verify KVM, cgroups v2, namespaces, AppArmor, bridge/networking, nftables,
   storage, ARM64 guest firmware, LXC, pveproxy and web UI. Keep HA unconfigured
   on a single-node host unless the user later asks for clustering.
7. **MI50 integration:** validate PCIe/amdgpu/KFD and ROCm on Trixie before
   switching the current Resolute MI50 image base. Do not weaken the existing
   non-coherent PCIe constraints to get a green build.
8. **Image variants:** install the exact same Proxmox package repository and
   runtime foundation into the headless SSH-enabled server image and the KDE
   Plasma desktop image. Keep desktop packages out of the server flavor.
9. **Hardware gates:** physical Orange Pi 5 Plus boot, Proxmox UI/API,
   KVM and LXC, network/firewall, storage, reboot/persistence, MI50 visibility
   and HIP tests must be recorded separately. A successful package build or
   rootfs assembly is not hardware qualification.

## Validation still required

- No local Proxmox source workspace has been cloned yet; the clone utility
  is committed, but was not run from this session.
- No PVE source package has been built by Carbide.
- The current source map has 49 entries with exact immutable changelog-version commits. The no-Recommends APT plan selects 52 Proxmox Source names; 46 are mapped and six remain unresolved. The nine additional canonical sources and the six remaining candidates are documented below. Do not infer the six unresolved VCS URLs or assume they must be source-built.
- No Trixie MI50 ROCm compatibility result exists.
- No Orange Pi KVM/LXC, Proxmox UI/API, firewall, storage or MI50 runtime
  qualification exists.


## Verified signed Trixie snapshot and source-version reconciliation

A separate GitHub Actions workflow now fetches and authenticates the live
Proxmox Trixie no-subscription index. Snapshot run
[47487470891](https://github.com/HelaFaye/Carbide/actions/runs/47487470891)
passed every step: the official Trixie archive keyring SHA-256 and signing-key
fingerprint were checked, the InRelease signature was verified, and the ARM64
Packages.gz size and digest matched the signed Release metadata. The retained
artifact is `proxmox-trixie-arm64-source-inventory` (artifact ID
`15918946856`).

Snapshot identity:

- Release date: `Fri, 04 Dec 2026 01:29:30 +0000`
- Suite / codename: `stable / trixie`
- Component / architecture: `pve-no-subscription / arm64`
- InRelease SHA-256: `435359365fb8eb22d94226c1d30157ab93a0ddc5b546554994eb35aed561e3a9`
- Packages.gz SHA-256: `152d478ad657dbef9eb9b61bc6764c513800681768f5eec09fe57747e9bbf667`
- Binary records (ARM64 plus architecture-independent): `799`
- Source package/version pairs: `290`
- Distinct source-package names: `80`

The Release uses the moving `Suite: stable` alias but explicitly identifies
`Codename: trixie`. The inventory validator now checks the codename rather
than rejecting valid Trixie metadata because of the suite alias. The index
confirms that the earlier PVE 9.2 target description is stale: highest source
versions include `pve-manager 9.3.1`, `proxmox-ve 9.3.0`, and
`pve-docs 9.3.1`. This is a live no-subscription snapshot, not an approved
enterprise production baseline or a mutually compatible source lock.

The initial signed-snapshot source-map revision contained 33 package-name mappings; the early reconciliation pass matched 31. Subsequent selected-source analysis expanded the map to 49 entries, all of which now have exact source/version changelog commits. Each `index_max_source_version` is the highest version for that Debian Source identity in the authenticated index under dpkg version ordering. Matching the changelog line is source-version evidence, not approval of a build pin or proof that a tagged release exists.

The later 2026-12-05 continuation resolved the canonical changelog commits for `novnc-pve 1.7.0-3`, `proxmox-mini-journalreader 1.7`, and `rust-proxmox-backup 4.2.14-1`. Nine more previously unmapped selected Source names were matched in their canonical Proxmox Git-service repositories; their exact commits and changelog headers are in the source map and in the selected-source audit below. The no-Recommends APT profile now has 46 mapped of 52 Source names. Six still need provenance classification.

The conservative inventory closure contains 324 binary package/version nodes.
It remains explicitly **not an APT solver result**: it expands available
alternatives and does not evaluate version constraints, architecture
restrictions, Multi-Arch or versioned Provides. No package build or image
baseline has been approved from this graph.

The current source map records 49 exact version/changelog commits. The latest
APT, tag-audit and candidate-probe artifact is recorded below with its exact
source-map digest; the authenticated index and artifact remain immutable.


### Solver-validated ARM64 install-plan snapshot

A separate workflow now runs APT itself against an isolated Trixie repository
configuration. It includes Debian Trixie main/contrib/non-free-firmware,
Trixie updates, Trixie security, and the authenticated Proxmox
pve-no-subscription component. It performs simulation-only installs of
pve-manager, pve-container, and qemu-server, once with
--no-install-recommends and once with normal Recommends. It records each
selected binary's version, architecture, repository origin, Debian Source
name/version, mapping, and selected-versus-index version result. This is an
APT-selected install plan, not a Debian source-build dependency graph; source
Build-Depends still need a separate solve for each source package.

The first successful APT run
[47489445120](https://github.com/HelaFaye/Carbide/actions/runs/47489445120)
selected 531 binaries in the no-Recommends plan, including 89 from the Proxmox
repository and 52 distinct Proxmox Source names. The Recommends plan selected
836 binaries, including 124 Proxmox binaries and the Proxmox kernel package
family. The latest 49-entry map-triggered snapshot is run
[47492933490](https://github.com/HelaFaye/Carbide/actions/runs/47492933490),
artifact `15921676782` (SHA-256
`4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`). It
resolves 46 of the 52 selected Proxmox sources, with six unresolved and zero
mapped version mismatches. For the Armbian-kernel target, the no-Recommends
plan remains the candidate; the default-Recommends plan must not be installed
unchanged because it pulls the Proxmox host kernel.

## Additional selected-source mapping audit (2026-12-05)

A discovery-only workflow first probed candidate upstreams for the 15 Source
names then unmapped in the ARM64 no-Recommends install profile. Nine exact
source/version matches were verified and promoted to map entries. The final
49-entry snapshot repeated the probe and retained its result in run
[47492933490](https://github.com/HelaFaye/Carbide/actions/runs/47492933490),
artifact `15921676782` (SHA-256
`4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`).
It checked 15 candidate remotes, found 12 reachable, and confirmed nine exact
source-name/version changelog matches. The probe did not add map entries
automatically: each exact match was reviewed and then promoted into the map.

New verified canonical Proxmox Git-service mappings:

| Debian Source | Signed Trixie version | Immutable commit | Changelog first line |
| --- | --- | --- | --- |
| `apparmor` | `4.1.1-pmx1` | `19278ed4a27e40a05b052db6e856daf4ae12fe6e` | `apparmor (4.1.1-pmx1) unstable; urgency=medium` |
| `fonts-font-logos` | `1.0.1-3` | `063091d1a7ea70eba36c5684d20428ba215cb769` | `fonts-font-logos (1.0.1-3) bookworm; urgency=medium` |
| `ifupdown2` | `3.3.0-1+pmx14` | `af9424ab03726b035721f6bb71192ed0b071f7e6` | `ifupdown2 (3.3.0-1+pmx14) trixie; urgency=medium` |
| `libjs-extjs` | `7.0.0-9` | `5dee2e81b7b2275a9cf69131142fd46160d38c5b` | `libjs-extjs (7.0.0-9) trixie; urgency=medium` |
| `libjs-qrcodejs` | `1.20230525-pve1` | `4a28dec7f15ac06e0505a4c2c4fb899a1f45845e` | `libjs-qrcodejs (1.20230525-pve1) stable; urgency=medium` |
| `libproxmox-acme` | `1.7.3` | `1d4f7d227db8c8b7eeedb7a312aa6e809de0aa17` | `libproxmox-acme (1.7.3) trixie; urgency=medium` |
| `librados2-perl` | `1.5.1` | `a9f0d562b20b47d51e2271f05541da494eb39e36` | `librados2-perl (1.5.1) trixie; urgency=medium` |
| `lxcfs` | `7.0.0-pve1` | `45bcd28af8aa11df7b8523e447d507d5911af435` | `lxcfs (7.0.0-pve1) trixie; urgency=medium` |
| `smartmontools` | `7.5-pve2` | `bb3b89be6a6783e0e79107ecf77a27810fbd4b3a` | `smartmontools (7.5-pve2) trixie; urgency=medium` |

Eight of these nine have no exact tag at the matched commit. AppArmor does
have the exact tag `proxmox/4.1.1-pmx1`. Three changelog distribution labels
are not `trixie` despite exact signed-index source name/version matches:
AppArmor says `unstable`, fonts-font-logos says `bookworm`, and
libjs-qrcodejs says `stable`. Keep these distinctions visible during the
subsequent full source/diff and build review; matching a source/version does
not by itself prove that its changelog was authored specifically for Trixie.

The source map now contains **49 entries, all 49 with exact immutable
source-version/changelog commits**. The latest APT simulation selected 52
Proxmox Source names; 46 are mapped and all 46 have exact matching changelog
commits, with zero mismatches. Six remain unresolved. The retained final
49-entry artifact is ID `15921676782`, SHA-256
`4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`.
Its APT source-map digest is
`36d0b915fe37321b0f550908055b46b84953a8627309587c4b41f3e84d16811f`.

The six unresolved Source names and probe results are:

| Source | Selected version | Latest probe evidence | Required action |
| --- | --- | --- | --- |
| `libcrypt-openssl-rsa-perl` | `0.35-1.1` | Salsa HEAD reports `0.41-3`; the bounded historical probe timed out. The authenticated PVE .deb changelog confirms a PVE packaging revision that enables explicit PSS padding and reverts the earlier PKCS#1 v1.5 restriction. No embedded `SOURCE` pointer. | Recover the exact Debian packaging commit/delta for `0.35-1.1`; do not build stock Debian `0.35-1` unchanged |
| `libtpms` | `0.10.2+pve1` | Debian Salsa HEAD is `0.10.2-5`; the bounded probe found no PVE changelog match. The authenticated PVE .deb changelog identifies the PVE 0.10.2 update and additional stable-branch security/correctness backports. No embedded `SOURCE` pointer. | Recover the exact packaging/source revision and backport set for `0.10.2+pve1` |
| `lvm2` | `2.03.31-2+pmx1` | Debian Salsa HEAD is `2.03.31-2`; the historical probe timed out. The PVE .deb changelog says `+pmx1` is a rebuild adding `thin-provisioning-tools` to Build-Depends so LVM enables the `--clear-needs-check-flag` default. No embedded `SOURCE` pointer. | Verify the exact source packaging revision and reproduce the required Build-Depends change; do not use a plain Debian build |
| `proxmox-enterprise-support-keyring` | `1.1` | The SHA-256-verified PVE .deb contains `/usr/share/doc/proxmox-enterprise-support-keyring/SOURCE`, naming `git://git.proxmox.com/git/proxmox-enterprise-support-keyring.git` at `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`. Exact commit/changelog verification is pending. | Verify the repository commit and `1.1` changelog at that exact SHA, then add the canonical source pin |
| `rrdtool` | `1.7.2-4.2+pve5` | Salsa HEAD is `1.9.0-2.1`; the bounded historical probe found no PVE `1.7.2-4.2+pve5` changelog. The authenticated PVE .deb changelog identifies the PVE 5 revision: socket activation mode `0644` and a Breaks constraint for older pmg-api. No embedded `SOURCE` pointer. | Recover the exact `1.7.2-4.2+pve5` Debian packaging revision and PVE patch set |
| `swtpm` | `0.10.2+pve3` | Debian Salsa HEAD is `0.10.2-2`; the bounded probe found no PVE changelog match. The PVE .deb changelog identifies a later live-migration fix that prevents the source TPM from overwriting state after handoff. No embedded `SOURCE` pointer. | Recover the exact PVE source revision/patches for the live-migration fix and `0.10.2+pve3` |

These six remain source-build blockers, not permission to fall back to the published Proxmox `.deb` files. The probe statuses are discovery evidence only; a reachable Git URL is not an approved source pin.

The clone helper now plans **50 unique upstream checkouts**: 32 GitHub
repositories plus 18 canonical Proxmox Git-service repositories, including the
build-only `proxmox-biome` and `proxmox-wasm-builder` tool repositories. The nine
new Git-service checkouts are `apparmor`, `fonts-font-logos`,
`ifupdown2`, `extjs`, `libjs-qrcodejs`, `proxmox-acme`,
`librados2-perl`, `lxcfs`, and `smartmontools`. This is an inspection
workspace only; none of these repositories has been cloned in this session.

No source has been promoted to an approved build pin. Review full source
diffs, changelog ancestry, tags, Debian component guidance, license terms,
architecture constraints and source Build-Depends before constructing the
ARM64 package build graph.


## 2026-12-05 — Proxmox packages are source-build requirements

The agreed package policy is now explicit: **every Proxmox Source package selected by the authenticated ARM64 Trixie no-Recommends APT plan must be built from source**. Do not silently substitute the repository's prebuilt Proxmox `.deb` files. Debian Trixie base-repository packages remain acceptable as authenticated binary dependencies; this does not change the Proxmox source build requirement.

The latest exact-head source snapshot and APT solver runs are:

- Carbide CI: [47493766817](https://github.com/HelaFaye/Carbide/actions/runs/47493766817)
- Proxmox source snapshot: [47493761886](https://github.com/HelaFaye/Carbide/actions/runs/47493761886)
- APT install candidate: 531 total binaries, including 89 Proxmox binaries, produced by 52 selected Proxmox Source package/version pairs.
- 46 of the 52 selected Source packages have exact changelog-version commit mappings. Six remain unresolved as listed above.

`scripts/plan-proxmox-source-builds.py` now converts the authenticated APT-selected set and the checked-in source map into a machine-readable source-build plan. It verifies the APT/source-map digest, the signed InRelease evidence, the ARM64/Trixie target, and every mapped selected source version. The snapshot workflow retains this plan as an artifact. The plan intentionally reports the six unresolved source origins and does not claim that a package has been built.

A build is not ready merely because a changelog line maps to a Git commit. For each exact revision, the next stage must inspect the full source delta, license and submodule provenance, confirm the selected changelog line, identify the source package's actual build entry point, solve `Build-Depends`, and add its output relationships to the source-build DAG. The package build entry point is source-specific: Proxmox projects use a mixture of `make dsc`, `make deb`, generated build directories and per-crate helpers. Do not assume one generic `dpkg-buildpackage` invocation works for all repositories. Examples of the upstream build conventions are documented in [pve-common's developer README](https://github.com/proxmox/pve-common/blob/master/README.dev), the [pve-manager Makefile](https://github.com/proxmox/pve-manager/blob/master/Makefile), and the [proxmox-rs Makefile](https://github.com/proxmox/proxmox-rs/blob/master/Makefile); confirm each convention at the exact package commit before using it.

The eventual ARM64 build should run in isolated Debian Trixie build roots, with Build-Depends resolved per source package. Use native ARM64 builders or validated ARM64 emulation/cross-building according to each package's build and test requirements. Retain `.dsc`, original-source and Debian packaging archives, `.buildinfo`, `.changes`, package SHA-256 values, build logs and toolchain manifests. Audit every produced `.deb` for expected package name, version and architecture, then inspect ELF machine types and package contents. Do not install packages into the target image until the source build set and its dependency DAG pass those checks.

**Build status:** no Proxmox source package has been built yet. The current planner is inventory/provenance validation only. The source checkout workspace, full 52-source provenance review, Build-Depends DAG, ARM64 builds, local APT repository, and target image assembly remain outstanding.


## 2026-12-05 — source provenance recovered from signed package artifacts

Snapshot workflow [run 47512611517](https://github.com/HelaFaye/Carbide/actions/runs/47512611517) passed the additional source-binary evidence stage. It selected all 15 binary packages belonging to the six unresolved Proxmox Source names from the authenticated ARM64 no-Recommends APT plan, downloaded each by its signed-index `Filename`, and verified the exact `Size` and `SHA256` before extracting documentation. None of the packages was installed or used as a source/build input. Artifact ID `15929746284`, SHA-256 `7a83f96dcb5cf93703b08c39e637e1b32280c9292cb490606f2892f1c74a3d07`.

Only one of the 15 binary packages contained a `SOURCE` file: `proxmox-enterprise-support-keyring 1.1`. It points to canonical Proxmox Git service repository `git://git.proxmox.com/git/proxmox-enterprise-support-keyring.git` at commit `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`. This is a discovery pointer, not yet a verified source pin. A follow-up workflow stage now clones that origin, fetches the exact SHA and checks the source package changelog before promotion.

The embedded PVE changelogs provide concrete source-delta requirements for the other five packages: `libcrypt-openssl-rsa-perl` has PSS-padding changes and reverts an earlier PKCS#1 v1.5 restriction; `libtpms` includes the PVE 0.10.2 update plus stable-branch security/correctness backports; `lvm2` adds `thin-provisioning-tools` as a build dependency to enable `--clear-needs-check-flag`; `rrdtool` changes the systemd socket activation mode to `0644` and records compatibility breaks; and `swtpm` includes a live-migration state-handoff fix. These exact changelog entries came from the hash-verified package archives; they are not a substitute for locating and reviewing the corresponding source patches.

The provenance extractor is `scripts/probe-proxmox-source-binaries.py`; the exact Git commit verifier is `scripts/verify-proxmox-source-hints.py`. The next snapshot run adds the commit/changelog validation step. The source-build plan has not yet promoted the keyring hint, and all six packages remain blocked until their exact source revisions and build recipes are validated.


## 2026-12-05 — exact source-build dependency inventory

Carbide CI [run 47513313680](https://github.com/HelaFaye/Carbide/actions/runs/47513313680) passed on head 5b3729a561217a2410474dfd7be8c3ef4ed1b949. It includes the source-plan, signed-binary provenance, embedded SOURCE-hint verifier, exact-revision Build-Depends inventory, clone helper, package index, and ARM64 gateway cross-build tests.

The latest completed authenticated package snapshot is [workflow run 47513108788](https://github.com/HelaFaye/Carbide/actions/runs/47513108788), artifact 15930270437, SHA-256 261d8e59a6c7266ed7c2179281206d32e17ccaca89604a1dcfe16aeded6adf3f. It retains:
- the signed InRelease and hash-verified ARM64 Packages.gz;
- the APT no-Recommends install simulation;
- the source-only package build plan;
- SHA-256-verified documentation provenance extracted from 15 selected binaries across the six unresolved Source names;
- verified/failed embedded SOURCE pointer checks and the source/tag candidate probes.

The machine-readable source plan contains **52 Proxmox Source package/version entries**, representing 89 Proxmox binary packages. Forty-six source entries have exact changelog-version commit mappings spanning 44 unique upstream repositories. Six remain unresolved. The keyring package's embedded SOURCE pointer is not sufficient to close its gap: both advertised Git transports failed in the follow-up verifier, so proxmox-enterprise-support-keyring 1.1 remains unresolved. The other five lack an exact source revision despite the version-specific PVE changelog changes recorded above.

### Build-Depends inventory after cloning sources

The runtime APT plan is not a source-build dependency closure. The exact source revisions have their own Build-Depends, including build-only PVE libraries, Rust/wasm compilers and crates, QEMU/EDK2 cross-toolchains, documentation generators and native build tools.

The first 22 exact-revision debian/control spot-checks confirm that these constraints are material. For example:
- pve-manager builds against PVE Perl libraries, pve-doc-generator, proxmox-widget-toolkit, pve-container and qemu-server;
- pve-yew-mobile-gui requires a substantial Rust/wasm crate set, proxmox-wasm-builder and rust-llvm;
- pve-edk2-firmware declares AArch64 and RISC-V cross-compilers;
- pve-qemu-kvm, Ceph and LXC have their own source-specific build trees/submodules and build conventions.

A read-only exact-revision inventory tool is now available:

```bash
python3 scripts/clone-proxmox-sources.py \
  --destination /path/on/large-volume/proxmox-sources --dry-run
python3 scripts/clone-proxmox-sources.py \
  --destination /path/on/large-volume/proxmox-sources

python3 scripts/inventory-proxmox-build-depends.py \
  --source-build-plan /path/to/proxmox-source-build-plan.json \
  --source-workspace /path/on/large-volume/proxmox-sources \
  --output /path/on/large-volume/proxmox-build-depends.json
```

The second command requires the full-history upstream clones to exist already. It performs no network fetch, checkout, reset, source modification, build or install. For every mapped selected source it checks the canonical origin, clean worktree, exact commit object, exact selected changelog line and Debian Source field; then records Build-Depends/Build-Depends-Arch/Build-Depends-Indep, parsed alternatives/build profiles, selected-PVE-source dependency edges, source metadata hashes/previews and gitlink submodules. It deliberately reports unresolved sources as blockers.

This is an **inventory**, not yet a Build-Depends APT solve or source-build DAG. It cannot choose OR alternatives based on repository availability, validate versioned virtual Provides, include architecture/profile semantics fully, or infer a safe build order. Resolve the extracted relations in isolated Debian Trixie build roots and extend the graph with all required non-runtime build tools and source packages before building.

**Build status:** no Proxmox source package has been compiled or emitted as a .deb. No source workspace has been cloned in this environment. The 52-source exact diff/license/ancestry review, complete Build-Depends solve, ARM64 build DAG, ARM64 package builds, local APT repo and image assembly remain open.


## 2026-12-05 — explicit Proxmox dashboard and mobile UI build targets

The dashboard is now a first-class source-build deliverable, not an assumed side effect of building the Proxmox server packages. The exact source versions and package acceptance contract are in `config/proxmox-dashboard-build-plan.json`.

### Classic ExtJS web dashboard

The classic dashboard is assembled from the following source-built components:

| Source package | Version | Role |
| --- | --- | --- |
| `pve-manager` | `9.3.1` | Main ExtJS management interface and generated `pvemanagerlib.js` |
| `proxmox-widget-toolkit` | `5.2.23` | Shared JS library, minified library, CSS, images and themes |
| `pve-docs` | `9.3.1` | Produces `pve-doc-generator` / `asciidoc-pve` for online-help indexing |
| `proxmox-i18n` | `3.12.1` | Produces `pve-i18n` translation assets |
| `libjs-extjs` | `7.0.0-9` | ExtJS framework assets |
| `libjs-qrcodejs` | `1.20230525-pve1` | QR-code JavaScript library |
| `fonts-font-logos` | `1.0.1-3` | Proxmox logo font |
| `novnc-pve` | `1.7.0-3` | Browser VNC console client |
| `pve-xtermjs` | `6.0.0-3` | Browser terminal assets (the `xterm.js/` source subdirectory) |
| `proxmox-termproxy` | `2.1.0` | Rust terminal proxy (the `termproxy/` subdirectory of the same source repository) |

The `pve-manager` build dependency chain is explicit:

1. Build `proxmox-widget-toolkit` first. Its `src/Makefile` uses `proxmox-biome`, `libjs-marked`, `sassc` and `uglifyjs` to produce `proxmoxlib.js`, `proxmoxlib.min.js`, and the toolkit styles/themes.
2. Build `pve-docs` next. Its binary outputs include `pve-doc-generator`, which installs `/usr/bin/asciidoc-pve`; `pve-docs` Build-Depends on `proxmox-widget-toolkit-dev`.
3. Build `pve-manager` after both. The `www/manager6/Makefile` consumes `/usr/share/javascript/proxmox-widget-toolkit/proxmoxlib.js` and `/usr/bin/asciidoc-pve scan-extjs` to generate `OnlineHelpInfo.js`, then concatenates that with the declared JavaScript source list into `pvemanagerlib.js`.

Important build detail: `www/Makefile` has an empty `all` target. The actual dashboard asset generation occurs in `www/manager6`'s `install` target, which is reached by the `pve-manager` debhelper install phase (`make install`). Do not call the successful no-op `make -C www all` a dashboard build. The final package must contain `/usr/share/pve-manager/js/pvemanagerlib.js`.

The terminal and VNC clients are static browser packages, while `proxmox-termproxy` is a compiled Rust companion. `spiceterm` and `vncterm` are separate ARM64 console backends and are tracked in the `browser_console_backends` target; they are required for a usable full PVE console experience but are not frontend JavaScript assets.

### Separate PVE mobile web UI

The PVE mobile UI is a second frontend target, not part of the classic ExtJS bundle. `pve-yew-mobile-gui 0.8.0` is a Rust/Yew application built through `proxmox-wasm-builder`, then bundled with `esbuild`; styles are generated by `rust-grass`. The expected ARM64 package must contain:
- `usr/share/pve-yew-mobile-gui/js/pve-yew-mobile-gui_bundle.js`
- `usr/share/pve-yew-mobile-gui/js/pve-yew-mobile-gui_bg.wasm`
- `usr/share/pve-yew-mobile-gui/css/mobile-yew-style.css`
- `usr/share/pve-yew-mobile-gui/css/crisp-yew-style.css`

Its build dependencies include `cargo:native`, `rustc:native`, `dh-cargo`, `proxmox-wasm-builder`, `rust-llvm`, `esbuild`, `rust-grass`, and Proxmox Rust crate development packages. This is a separate Rust/wasm build graph; the runtime-selected 52-source APT set is not sufficient to prove its Build-Depends closure.

The `proxmox-i18n 3.12.1` source has nine pinned Git submodules in its exact commit tree. They are now recorded as exact gitlink commits in the dashboard plan, including `proxmox-yew-comp`, `proxmox-yew-widget-toolkit`, the Yew mobile translation source, PVE manager and other product translation sources. The `pve-yew-mobile-gui` gitlink used by the translation repository is deliberately distinguished from the separately source-version-matched `pve-yew-mobile-gui 0.8.0` package commit. Do not substitute a submodule's newer gitlink for the signed package source pin.

The source clone helper now creates full-history root inspection clones without fetching submodules from a moving branch tip. It records the observed tip's direct gitlink SHAs and raw `.gitmodules` URLs. `scripts/prepare-proxmox-build-worktrees.py` then creates detached worktrees at the selected package-version commits and initializes/verifies those exact commits' recursive submodules. This ensures `pve-qemu` uses the QEMU gitlink at the selected PVE-QEMU source commit, and `proxmox-i18n` uses the nine gitlinks at the selected i18n source commit, not default-branch submodule revisions.

### Dashboard artifact acceptance

After the `.deb` builds, run the package content auditor against the directory containing only the Carbide source-build outputs:

```bash
python3 scripts/audit-proxmox-dashboard-debs.py \
  --artifact-dir /path/to/carbide-proxmox-debs \
  --target classic_web_dashboard \
  --output /path/to/classic-dashboard-audit.json

python3 scripts/audit-proxmox-dashboard-debs.py \
  --artifact-dir /path/to/carbide-proxmox-debs \
  --target mobile_web_ui \
  --output /path/to/mobile-dashboard-audit.json

python3 scripts/audit-proxmox-dashboard-debs.py \
  --artifact-dir /path/to/carbide-proxmox-debs \
  --target all \
  --output /path/to/proxmox-dashboard-audit.json
```

The auditor verifies exact package name, version and architecture, checks required generated assets inside each `.deb`, and records file size and SHA-256. It does not install packages and does not claim that the package was built from the declared commit; source-build `.dsc`, `.buildinfo`, `.changes`, build logs and source/toolchain manifest must be retained and checked separately.

CI now tests the dashboard plan, its exact-source-map alignment, source submodule pins and the artifact auditor's acceptance logic. No dashboard `.deb` has been compiled yet. The next build milestone is a full-history external source workspace, exact Build-Depends/source closure resolution (including the mobile Rust/wasm toolchain), and actual classic/mobile ARM64 package outputs.


## 2026-12-05 — exact package-revision build worktrees

A full-history inspection clone at its default branch is not itself a reproducible package build input. Each selected Debian source package must be built from the exact commit whose changelog line matches the authenticated Trixie source version, and that commit may have a different `.gitmodules` tree from the clone's default branch.

`scripts/prepare-proxmox-build-worktrees.py` now creates a detached worktree per mapped Proxmox source package/version under a separate build workspace. It validates the inspection clone's canonical origin and clean state, verifies the exact commit object and changelog header, verifies the Debian `Source` field at the selected commit, then creates a detached worktree at that exact SHA. It initializes the exact commit's recursive submodules and verifies every submodule's gitlink SHA, checked-out HEAD, origin and cleanliness. The inspection clone's current branch/working tree is not checked out, reset or modified. Existing build directories are only reused when they are already linked worktrees of the correct inspection clone at the exact expected commit; unrelated directories or mismatched revisions are rejected and left untouched.

Use it after cloning the 50 root candidate repositories and obtaining the retained source-build plan:

```bash
python3 scripts/clone-proxmox-sources.py \
  --destination /path/on/large-volume/proxmox-source-workspace

python3 scripts/prepare-proxmox-build-worktrees.py \
  --source-build-plan /path/to/proxmox-source-build-plan.json \
  --source-workspace /path/on/large-volume/proxmox-source-workspace \
  --build-workspace /path/on/large-volume/proxmox-build-worktrees \
  --output /path/on/large-volume/proxmox-build-worktrees/proxmox-build-worktree-manifest.json
```

The manifest records exact source package/version/commit, detached worktree and package subdirectory paths, original source origin, and every recursive submodule path/commit/origin. The six unresolved sources remain explicit blockers. A failed submodule fetch is recorded as a failure and the partially-created worktree is retained for inspection; it is never silently advanced or cleaned.

This is source preparation, not a Build-Depends solve or compilation. Run `scripts/inventory-proxmox-build-depends.py` against the full-history inspection clones to collect exact control metadata, then solve all Build-Depends/Build-Conflicts in isolated Trixie roots. Use the detached worktrees (not the default-branch inspection clones) as inputs to each source's own source-package build recipe. For multi-package repositories such as `pve-xtermjs` and `proxmox-perl-rs`, the selected package commit and package subdirectory are recorded separately.


### Root source-clone/submodule policy clarification

Root inspection clones are full-history repositories only. The clone helper does not fetch submodules from the current default branch: it records the current root commit's gitlinks and declared URLs as discovery metadata. Submodules are fetched only after the exact signed package commit has been selected and placed in a separate detached build worktree. This avoids downloading unrelated branch-tip submodules and avoids accidentally using newer nested source when compiling a package built from an older changelog-version commit.


## 2026-12-05 — dashboard package recipes and build-only tool sources

The dashboard build manifest now distinguishes **a source build command**, **all binary packages emitted by that source**, and **which outputs are installed in the PVE image**.

Verified exact-source recipe commands include:
- `proxmox-widget-toolkit`: `make deb` — emits `proxmox-widget-toolkit` and `proxmox-widget-toolkit-dev`.
- `pve-docs`: `make deb` — emits `pve-docs`, `pve-doc-generator`, and `pve-docs-mediawiki`.
- `pve-manager`: `make deb` — the debhelper install phase generates `pvemanagerlib.js` and `OnlineHelpInfo.js`; the empty `www/Makefile all` target is not a substitute.
- `proxmox-i18n`: `make deb` — emits six product translation packages. Only `pve-i18n` and `pve-yew-mobile-i18n` are PVE image inputs; PMG/PBS/PDM translation outputs are still retained as build artifacts but marked `image_install: false`.
- `pve-xtermjs`: `make -C xterm.js deb` and `make -C termproxy deb` for the two separate source packages in that repository.
- `pve-yew-mobile-gui`: `make deb`, compiling WASM with `proxmox-wasm-builder`, bundling JS with esbuild, and compiling CSS with rust-grass.
- `spiceterm` and `vncterm`: `make deb` from their exact pinned source Makefiles.

The output audit now includes the additional `pve-docs-mediawiki`, `pmg-i18n`, `pbs-i18n`, `pdm-i18n`, and `pmg-yew-quarantine-i18n` source outputs while marking them not for installation into the PVE image. The artifact report carries `image_install`, `build_source`, and explanatory reason fields so publishing and installation can apply the correct subset.

Four classic dashboard package recipes remain explicitly unverified by remote-file inspection: `novnc-pve`, `libjs-extjs`, `libjs-qrcodejs`, and `fonts-font-logos`. Their exact detached worktrees must be inspected for `Makefile`/`debian/rules` before invoking a package target. The build manifest leaves their command unset and marks them `requires-exact-worktree-audit`; do not assume a generic build command for them.

### Additional Proxmox-owned build tools

The mobile UI and widget toolkit also require Proxmox-owned build tools outside the 52-source runtime APT set:

| Binary build tool | Source repository candidate | Observed public devel index version | Status |
| --- | --- | --- | --- |
| `proxmox-biome` | `https://git.proxmox.com/git/proxmox-biome.git` | `2.4.6-2` | Candidate only; signed source version and exact commit must be resolved |
| `proxmox-wasm-builder` | `https://git.proxmox.com/git/ui/proxmox-wasm-builder.git` | `0.3.0-2` | Candidate only; signed source version and exact commit must be resolved |

The observed versions above are from the public Proxmox devel Trixie ARM64 package index listing. They are **not** approved build pins and are not accepted as evidence from the main PVE no-subscription source map. No prebuilt copies may be used as build inputs under the source-build policy.

The clone helper now contains 50 root inspection candidates: 32 GitHub mirrors and 18 canonical Proxmox Git-service repositories, including these two build-only tools. Root clones retain full history and record branch-tip gitlinks without fetching submodules. Exact-version detached worktrees later initialize the `.gitmodules` graph at the selected source commits.

The snapshot workflow has an isolated Proxmox devel Trixie APT configuration with the signed `deb` binary index only; the devel repository does not publish a `Sources` index. It uses the Proxmox Trixie archive keyring and does not add those build tools to the runtime PVE APT simulation. `scripts/inventory-proxmox-build-tool-sources.py` reads only the authenticated package/source metadata, checks that the binary candidate resolves from the devel repository, resolves its source package/version, and checks the matching exact Debian changelog commit and reads `debian/control` at that commit in the canonical Git inspection clone. It records source `Build-Depends`, index-file SHA-256 values, and a standard source-build-plan fragment for exact worktree preparation. It never downloads, installs or uses the build-tool `.deb`.

These two source pins remain blockers until the signed devel index and upstream changelog checks pass. Once verified, prepare their detached build worktrees and include their Build-Depends in the complete dashboard source-build DAG.


## 2026-12-05 — combined runtime and dashboard source plan

`scripts/plan-proxmox-dashboard-sources.py` converts every source target in the classic dashboard, console backend and mobile UI manifest into an exact-source-plan fragment by checking each version/repository/commit/subdirectory against the signed Proxmox source map. All dashboard binary outputs are mapped to their producing source package, including non-image outputs that must still be built and retained.

`scripts/merge-proxmox-source-build-plans.py` combines three inputs: the authenticated PVE no-Recommends runtime plan, the dashboard source fragment, and the separately authenticated dashboard build-tool source fragment. It verifies the Trixie ARM64/source-only policies, deduplicates package/version entries and binary outputs, rejects conflicting commits/origins/changelog metadata, and preserves unresolved origins or dashboard-pin mismatches as blockers.

The snapshot workflow retains `proxmox-complete-source-build-plan.json`. Use that combined plan—not the runtime-only 52-source plan—to prepare exact detached worktrees and inventory the complete Build-Depends set for PVE runtime packages, classic/mobile dashboard sources and Proxmox-owned build tools.

Local usage with extracted snapshot files:

```bash
python3 scripts/plan-proxmox-dashboard-sources.py \
  --dashboard-plan config/proxmox-dashboard-build-plan.json \
  --source-map config/proxmox-source-repository-map.json \
  --output /path/to/proxmox-dashboard-source-build-plan.json

python3 scripts/merge-proxmox-source-build-plans.py \
  --runtime-source-plan /path/to/proxmox-source-build-plan.json \
  --dashboard-source-plan /path/to/proxmox-dashboard-source-build-plan.json \
  --dashboard-tool-inventory /path/to/proxmox-dashboard-build-tool-sources.json \
  --output /path/to/proxmox-complete-source-build-plan.json

python3 scripts/prepare-proxmox-build-worktrees.py \
  --source-build-plan /path/to/proxmox-complete-source-build-plan.json \
  --source-workspace /path/to/proxmox-source-workspace \
  --build-workspace /path/to/proxmox-build-worktrees \
  --output /path/to/proxmox-build-worktrees/proxmox-build-worktree-manifest.json
```

The merge step does not mark an unresolved build tool as ready. The two devel tool sources remain blocked unless their signed binary `Source` fields and exact upstream changelog/control checks pass. No source package is built by this step.


## 2026-12-05 — dashboard source packages are part of the complete build plan

The dashboard build manifest is now converted into its own exact-source fragment by `scripts/plan-proxmox-dashboard-sources.py`. It checks every dashboard source version, repository, commit and package subdirectory against `config/proxmox-source-repository-map.json` and associates every expected binary output with the source package that emits it. A missing or mismatched source-map record remains a blocker.

The final merger (`scripts/merge-proxmox-source-build-plans.py`) now takes **three** inputs:
1. the signed PVE no-Recommends runtime source plan;
2. the dashboard source fragment covering classic ExtJS, browser consoles, translations, and mobile Yew/WASM;
3. the separately resolved Proxmox-owned build-tool fragment for `proxmox-biome` and `proxmox-wasm-builder`.

It deduplicates identical source package/version and binary package/version/architecture records, preserves all plan memberships, carries dashboard build recipes/target labels, and fails on conflicting exact source revisions or output metadata. The snapshot workflow runs this sequence and retains `proxmox-complete-source-build-plan.json`. Use this complete plan for detached package worktrees and the full Build-Depends inventory; do not prepare only the 52 runtime sources.


## 2026-12-05 authenticated combined dashboard/runtime snapshot

Snapshot workflow 47519312497 passed and retained artifact 15932890312 with SHA-256 25cae65138007b69e9503765db53d2d3ca8534e6b1022e9b7057dc5319253e0d. The downloaded artifact was inspected. The combined source plan contains 54 deduplicated source package/version entries and 98 binary package records: 52 runtime entries, 13 dashboard source entries and two dashboard build-only tool entries (with overlaps deduplicated). Forty-eight exact source revisions are mapped; six runtime source origins remain unresolved.

The dashboard fragment contains 13 exact source-map matches, 21 binary outputs and zero dashboard source blockers. Its two build-only tools now have exact changelog-matched source commits:
- proxmox-biome 2.4.6-2: 82dcf88a737c72a1d71fd196b6beaddbdd6834f0
- rust-proxmox-wasm-builder 0.3.0-2: 3f9346fbf64866cd4989f131c09959d5c7081d47

The six unresolved runtime origins remain libcrypt-openssl-rsa-perl 0.35-1.1, libtpms 0.10.2+pve1, lvm2 2.03.31-2+pmx1, proxmox-enterprise-support-keyring 1.1, rrdtool 1.7.2-4.2+pve5 and swtpm 0.10.2+pve3. No source package has yet been built. The full exact-revision Build-Depends solve/source-build DAG, ARM64 .deb outputs, signed local APT repository, PVE image and dashboard browser smoke test remain outstanding.


## 2026-12-05 — six unresolved runtime sources: downstream-delta audit

The six unresolved entries are no longer treated as unknown project names. The
authenticated package artifacts expose their Proxmox changelog entries, and
several Debian/upstream baselines or individual upstream changes are now
identified. **None of these findings is promoted to a source-map pin yet**:
the build input must reproduce the complete Proxmox source package, not merely
an upstream release or a nearby Debian version.

### Candidate baselines and remaining deltas

| Proxmox source package/version | Candidate baseline or source evidence | Remaining proof before mapping |
| --- | --- | --- |
| `libcrypt-openssl-rsa-perl 0.35-1.1` | Debian `debian/0.35-1` tag at `d9ec15377fef057bcd860cfe0d172c8c95350f9b` in [Debian Salsa](https://salsa.debian.org/perl-team/modules/packages/libcrypt-openssl-rsa-perl/-/commit/d9ec15377fef057bcd860cfe0d172c8c95350f9b). | Proxmox changelog adds modern PSS padding support, only forwards explicitly selected padding modes to sign/verify, and reverts the broken PKCS#1 v1.5 disable patch. The actual source diff and package revision are not in the Debian tag; keep blocked. |
| `libtpms 0.10.2+pve1` | Debian packaging baseline `debian/0.10.2-5` at `13220dc515e2e4a1c1e40c5f221f8b118cac83b3`; upstream `0.10.2` import at `a4a35bdec0d6788cad2f2b83cb99ce4635a967c5`. | PVE changelog adds a signed-comparison behavior note and backports fixes for TPM 1.2 CBC context sizes, profiled TPM 2.0 state restoration/clearing, corrupted state/profile validation, negotiated response sizes, and CVE-2026-6726/-6727. Some upstream commits are identified below, but the complete patch set and package tree are not. |
| `lvm2 2.03.31-2+pmx1` | Debian `debian/2.03.31-2` tag at `b684a064ab893d03220ca180ab1a1fa8dc64434b` in [Debian Salsa](https://salsa.debian.org/lvm-team/lvm2/-/commit/b684a064ab893d03220ca180ab1a1fa8dc64434b). | Proxmox changelog says this is a rebuild adding `thin-provisioning-tools` as a build dependency so the generated LVM config selects the compatible `--clear-needs-check-flag` default. Need compare the full Debian and Proxmox packaging metadata, reproduce the `+pmx1` source changelog/build dependency delta, and prove the built config. |
| `proxmox-enterprise-support-keyring 1.1` | The hash-verified package's embedded `SOURCE` file records `git://git.proxmox.com/git/proxmox-enterprise-support-keyring.git` at `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`. | Both git and HTTPS clone attempts were rejected by the advertised origin (repository not exported/not found). The exact revision string is evidence, but its object, tree and build metadata have not been retrieved. Do not reconstruct from the binary package. |
| `rrdtool 1.7.2-4.2+pve5` | Debian Trixie source package `rrdtool 1.7.2-4.2` is available from [Debian Sources](https://sources.debian.org/src/rrdtool/1.7.2-4.2/) and [Debian package metadata](https://packages.debian.org/trixie/rrdtool). | PVE changelog describes packaging changes across pve1–pve5: systemd units replacing SysV init, rrdcached state directories, socket location, `/run` path, socket activation mode 0644, and a Breaks relation for older pmg-api. The exact Salsa commit and complete Proxmox `debian/` delta remain unverified. |
| `swtpm 0.10.2+pve3` | Debian `debian/0.10.2-2` packaging tag at `183fe90056b1b8c9f7e125028d06d37089435032`; upstream 0.10.2 is tagged in Debian Salsa. | PVE pve1 backports state-header bounds validation; pve2 fixes shared-storage migration state handover; pve3 refines the shutdown-after-handover case. Upstream commits matching two parts are identified below, but the complete PVE patch series and exact final source tree still need reconciliation. |

### Individually identified upstream changes

These commits are leads to compare against the PVE source package, not
independent proof that the Proxmox package contains exactly the same patch:

- libtpms:
  - `70f3a0a00b2e3156373f8e1d10fc5016664a1982`: rejects TPM 1.2 CBC input
    that is not block-aligned.
  - `f85abd2d1197a3707d57889eee1f82ef0c7d2ca1`: limits TPM 2.0 response
    buffer-size indicators to the negotiated size.
  - `ef2762830558aa94e74db3a59d3dff5a4c159687`: CVE-2026-6726 ObjectFlush
    handling.
  - `0356d4339bcb1c8f309d99658ba604c35f7f2894`: CVE-2026-6727 OAEP
    constant-time handling (the author date is 2025-06-16 and committer date
    is 2026-08-12; preserve both rather than infer a single date).
  - Upstream libtpms 0.10.0 already records the SignedCompareB fix affecting
    PolicyNV and PolicyCounterTimer; do not misclassify that behavior fix as
    uniquely Proxmox-authored. See [upstream CHANGES](https://github.com/stefanberger/libtpms/blob/master/CHANGES).
- swtpm:
  - `dc5f5ee3d8261a4d9814ad5da69164a118822401`: fixes the state-header length
    check described by the Proxmox pve1 entry.
  - `ae67c413023bd0e1ce427eed6d741df0d36f702f`: avoids TPM2_Shutdown after
    state has been handed over, corresponding to the pve3 migration refinement.
  - `2c0800e847b58d1f9b00618f9c456089b1bb6652`: upstream test verifies the
    state is not modified after handover.

### Source-resolution policy for these candidates

1. Keep all six source origins unresolved in
   `config/proxmox-source-repository-map.json` and in generated source plans.
2. For a Debian baseline, record the tag/archive checksum separately from the
   Proxmox overlay; never relabel the Debian version as the Proxmox version.
3. Reconcile every PVE changelog item with a concrete source-file/package
   diff. Where the change is only packaging/build configuration, preserve it
   as an explicit downstream patch to `debian/control`, `debian/rules`,
   systemd units, or package relationships as applicable.
4. Retrieve the final source tree or create a reviewed, deterministic local
   downstream patch series with a new Carbide-owned revision. In either case,
   retain patch hashes, source baselines, build metadata and licensing.
5. Only then promote a source revision and enable worktree preparation/build.
   No selected Proxmox binary may be used as a source build input.

The source-provenance snapshot remains a discovery artifact; no source package
from these six has been built.


### Follow-up: libtpms profile-object fixes and swtpm header-validation commits

Further upstream issue/PR inspection narrowed additional Proxmox changelog items:

- libtpms issue [#626](https://github.com/stefanberger/libtpms/issues/626)
  reproduces `TPM2_Clear` retaining owner-persistent objects when a
  non-null profile is active. Upstream PR
  [#627](https://github.com/stefanberger/libtpms/pull/627) was merged as
  `f0fecfdc931264354190507e9958851f91f815b1` on 2026-09-15. It changes
  `NvFlushHierarchy` to obtain object attributes through
  `ANY_OBJECT_Unmarshal`, rather than using an offset from the old raw
  object layout. This is a direct upstream match for the Proxmox changelog
  item about clearing TPM/disabling a hierarchy with profiled states.
- libtpms commit
  `77104fbfbdaf61ac1a8bc0c676493471baeb4a1f` (2026-03-09) uses the
  marshalled object size to decide whether an object fits in NVRAM. It is a
  candidate to compare against the Proxmox “many persistent objects” state
  loading failure, but the source-level correspondence and whether this
  exact commit is included in `0.10.2+pve1` remain unverified.
- swtpm's file-based state-header validation has several relevant upstream
  commits in addition to the previously recorded check:
  - `15b6e592647b9b688d4caa74c789506b220af15a`: reject file/store sizes
    greater than `UINT32_MAX`.
  - `c559659eb940bc608d4fd2ba8a458feb9a96fa9f`: detect integer overflow
    caused by a user-provided size.
  - `8a91320d422d00c2a5cea639173f1d7bc57dd9cc`: validate very large blob
    lengths.
  - `9d9a3ca26e079294399b0655c8fb8b67362291c5`: handle zero length for
    the ancient v1 state header.
  - `dc5f5ee3d8261a4d9814ad5da69164a118822401`: correct the
    `SWTPM_NVRAM_CheckHeader()` length check.
  These are individually verified upstream commits; compare the complete
  code diff and patch ancestry against the PVE pve1 source before recording
  them as the exact PVE patch series.

These findings improve patch-level traceability, but do not change the
six source-map states: the complete Proxmox source trees/patch series are
still not reproduced, so all six remain blocked.


### Further exact downstream patch references: LVM2 and RRDtool

A Proxmox-authored Debian bug report and the Proxmox development mailing list
now expose additional exact patch provenance. These are stronger than
changelog-only leads, but the complete `package-rebuilds` source checkout
and final package trees still need to be retrieved and compared.

#### LVM2 2.03.31-2+pmx1

- Debian bug [#1110994](https://bugs.debian.org/cgi-bin/bugreport.cgi?bug=1110994)
  was filed by Proxmox developer Fiona Ebner against Debian `lvm2/2.03.31-2`.
  It documents that the Debian build lacks `THIN_CHECK_NEEDS_CHECK` because
  `thin-provisioning-tools` was absent at configure time, leaving
  `lvmconfig --typeconfig full global/thin_check_options` at
  `["-q"]` rather than including `--clear-needs-check-flag`.
- The bug report explicitly links Proxmox `package-rebuilds` commit
  `2605288fbbbc78a4511996f10bd840bdf86b2fe0` as the fix.
- Fiona's Debian Salsa [MR !22](https://salsa.debian.org/lvm-team/lvm2/-/merge_requests/22)
  exposes the precise one-line packaging change in its plain diff:
  add `thin-provisioning-tools` to `Build-Depends-Arch`. The MR description
  says this permits the configure-time feature probe to resolve the flag.
- The PVE changelog for `2.03.31-2+pmx1` describes the same rebuild and
  behavior. That establishes a very strong match between the selected PVE
  package and the exact build-dependency delta, but the Proxmox
  `package-rebuilds` commit object/tree has not yet been fetched to compare
  byte-for-byte with the Debian MR.
- Reproducible validation for a Carbide reconstruction must build with the
  exact Trixie `thin-provisioning-tools` package present, then assert:
  `lvmconfig --typeconfig full global/thin_check_options` contains
  `--clear-needs-check-flag`. Keep the LVM source entry blocked until the
  final Debian packaging tree, exact delta, and resulting binary outputs are
  reconciled.

References:
- [Debian bug #1110994](https://bugs.debian.org/cgi-bin/bugreport.cgi?bug=1110994)
- [Debian Salsa lvm2 MR !22](https://salsa.debian.org/lvm-team/lvm2/-/merge_requests/22)
- [Proxmox package-rebuilds commit 2605288f](https://git.proxmox.com/?p=package-rebuilds.git;a=commitdiff;h=2605288fbbbc78a4511996f10bd840bdf86b2fe0)

#### RRDtool 1.7.2-4.2+pve5

The Proxmox changelog entries now have two matching exact commit IDs from
the public Proxmox development list:

- pve2 directory creation:
  `2b3eaa79e7b51fc71910c806e25384a5503454cf` adds
  `pkgs/rrdtool/rrdtool-1.7.2/debian/rrdcached.dirs` containing
  `/var/lib/rrdcached/db` and `/var/lib/rrdcached/journal`.
  The [patch email](https://lore.proxmox.com/pve-devel/20250723141619.613947-1-s.ivanov%40proxmox.com/)
  explains that these directories had previously been created by
  `validate_prestart()` in the SysV init script.
- pve4 socket-path cleanup:
  `879a230da9c2451ecaec76421529eb3dd5147c5e` updates the existing socket
  patch from `/var/run/rrdcached.sock` to `/run/rrdcached.sock`, avoiding
  a systemd warning. See the
  [patch submission](https://lore.proxmox.com/pve-devel/20251110151607.1067136-1-f.ebner%40proxmox.com/)
  and [applied reply](https://www.mail-archive.com/pve-devel%40lists.proxmox.com/msg32373.html).
- pve1's systemd-unit conversion is referenced by the pve4 patch as
  `7bf2117` ("rrdtools: replace rrdcached sysv init script with systemd
  units"); only the abbreviated hash is currently available.
- pve3's return to `/var/run/rrdcached.sock` and pve5's socket permission
  mode `0644` plus Breaks relation against older `pmg-api` are still
  lacking matching exact full commit IDs.
- The pve4 patch mail also records source-build complications: `list1`
  fails in its sbuild environment due to rrdcached/socket startup, `rpn2`
  differs outside sbuild, and an unrelated installed librados caused
  `dh_missing` to see `rrdrados.1`. This is a warning to keep the build
  environment minimal and hermetic; do not simply disable tests without
  reproducing and documenting the failures.

These exact commit references improve the downstream patch ledger but do not
yet provide an immutable complete `rrdtool` source package tree at pve5.
RRDtool remains unresolved until the Debian base source, all five PVE deltas,
and final packaging outputs have been reconciled.


### RRDtool pve5 is a security gate, not merely packaging polish

The authenticated Proxmox changelog in snapshot #56 states that
`rrdtool 1.7.2-4.2+pve5`:
- changes systemd socket activation permissions to `0644`;
- records a `Breaks` relationship against older `pmg-api` versions, whose
  `pmg-smtp-filter` process writes to rrdcached.

Proxmox's security advisory PSA-2026-00108-1, published 2026-11-26,
describes the vulnerability as the combination of a local-user-writable
rrdcached socket and a daemon with no basepath restriction, permitting
arbitrary host-path writes by the privileged daemon. Proxmox identifies
`rrdcached >= 1.7.2-4.2+pve5` as fixed:
[advisory summary](https://www.proximity-cve.com/security-advisories/PSA-2026-00108-1-rrdcached-arbitrary-file-write-by-local-users).
The underlying RRDtool option documentation confirms that `-B` restricts
writes to the directory selected by `-b`, and that socket modes control
access to the UNIX socket:
[rrdcached documentation](https://www.rrdtool.org/rrdtool/doc/rrdcached.en.html).

For the source reconstruction, the pve5 validation must inspect the exact
`rrdcached.socket` and `rrdcached.service` payloads and verify the final
unit has the intended socket mode, service restrictions and allowed data
directory. Test that an unprivileged local user cannot connect/write through
the socket, that Proxmox's own authorized writer still works, and that
rrdcached cannot create or update a path outside its configured RRD base.
Also verify the `Breaks` metadata and the minimum compatible `pmg-api`
version. Do not assert that pve5 adds `-B` solely from the changelog: the
advisory discusses the missing basepath restriction, but the changelog's
explicit pve5 delta names socket mode and Breaks. Resolve the actual service
unit and patch content from the exact Proxmox package-rebuilds tree before
recording the complete fix.

This makes RRDtool an especially important security blocker: a build that
merely produces a syntactically valid package but omits the socket and
service hardening is not acceptable.


### libtpms pve1: broader upstream state/profile-hardening candidate set

The upstream `stefanberger/libtpms` history was inspected for 2026-08-01
through the Proxmox pve1 changelog date (2026-10-20). The following exact
upstream commit objects are now identified as candidates for the PVE
`0.10.2+pve1` stable-branch backport set:

| Upstream commit | Upstream change | PVE changelog area it may explain |
| --- | --- | --- |
| `29165b530070de264d9659c87111812c4f994663` | Remove incomplete NVRAM restoration in `TPM2_ValidateState` | state restoration / many persistent objects |
| `06b700260103747e1d593581d69327ff2848b498` | Compare size values to avoid illegal buffer accesses | corrupted state/profile input |
| `07fdef62f6fc1721f863f257138a329fc4057ee3` | Cap runtime profile size at `MAX_PROFILE_SIZE` (32 KiB) | corrupted/oversized profile input |
| `083321663c04180f3860c25a6501ad75c0bf2189` | Bound unmarshalled array size to a reasonable maximum | corrupted state/profile input |
| `4f590ef9cc7b711636eb8726d4e474ec42bd9576` | Reject zero-sized arrays from an unmarshalled byte stream | corrupted state/profile input |
| `9fe2092424f3a9ab672afe9a13ebb0f5b646f99a` | Clear partially restored objects after unmarshal failure | state restore failure / TPM failure mode |
| `115e82df31b06e6ffbd72994f7270e0fd65a5801` | Validate hash-context `num` and `md_len` on unmarshal | corrupted state/profile input |
| `95b0f1d946a7779ad2cb86693ce1a1e0617c3db1` | Validate orderly RAM-entry sizes before marshalling | state size validation |
| `f0fecfdc931264354190507e9958851f91f815b1` | Read object attributes from the correct NVRAM offset during hierarchy clear | persistent objects surviving TPM clear with a non-null profile |
| `70f3a0a00b2e3156373f8e1d10fc5016664a1982` | Reject non-block-aligned TPM 1.2 CBC input | TPM 1.2 context-blob bounds fix |
| `f85abd2d1197a3707d57889eee1f82ef0c7d2ca1` | Limit TPM 2.0 response buffer-size indicators to negotiated size | negotiated TPM 2.0 response limit |
| `ef2762830558aa94e74db3a59d3dff5a4c159687` | Fix ObjectFlush handling (CVE-2026-6726) | explicit CVE-2026-6726 backport |
| `0356d4339bcb1c8f309d99658ba604c35f7f2894` | Improve OAEP decode constant-time behavior (CVE-2026-6727) | explicit CVE-2026-6727 backport |

The signed package changelog is dated 2026-10-20. Upstream commit
`903b831f13510d4a9a3a1b635decfd30f657eea3` ("Only update NV index entry
size on success in USER_NVRAM_Unmarshal") has a committer timestamp of
2026-10-21T18:37:09Z, after the PVE pve1 changelog timestamp
(2026-10-20T17:13:36+02:00). It is therefore **not** assumed to be in
pve1; check later PVE package revisions before considering it.

Likewise, these upstream commits are patch candidates, not proof of PVE
inclusion. The official PVE package source/patch queue is still needed to
establish exact ancestry, whether additional commits were backported, and
the final order/content of the patch series. In particular:
- compare each candidate commit's patch ID and final-tree diff with the
  exact Proxmox source;
- inspect the target stable branch ancestry and any PVE-local commits;
- replay the complete series onto the exact upstream 0.10.2 source import;
- run tests for TPM 1.2 CBC malformed sizes, TPM 2.0 profile restore with
  many persistent objects, hierarchy clear, corrupted profile/state inputs,
  negotiated response limits, ObjectFlush and OAEP constant-time behavior.

Do not mark `libtpms 0.10.2+pve1` as resolved from this list alone.


### swtpm pve1–pve3: temporal matching of header and migration fixes

The upstream `stefanberger/swtpm` history confirms these exact header
validation commits before the PVE pve1 package timestamp (2026-10-20
17:13:56+02:00):

| Upstream commit | Date (UTC) | Change | PVE pve1 match |
| --- | --- | --- | --- |
| `dc5f5ee3d8261a4d9814ad5da69164a118822401` | 2026-08-14 | Fix length check in `SWTPM_NVRAM_CheckHeader()` | Direct header-length candidate |
| `15b6e592647b9b688d4caa74c789506b220af15a` | 2026-09-05 | Check `st_size` and backing-store size for values above `UINT32_MAX` | Direct file-state size validation candidate |
| `c559659eb940bc608d4fd2ba8a458feb9a96fa9f` | 2026-09-05 | Check integer overflow from user-provided size | Direct header/size validation candidate |
| `9d9a3ca26e079294399b0655c8fb8b67362291c5` | 2026-09-05 | Handle zero length in ancient v1 state header | Direct header validation candidate |
| `8a91320d422d00c2a5cea639173f1d7bc57dd9cc` | 2026-09-08 | Validate a very large blob length | Direct file-state size validation candidate |

The PVE pve2 migration changelog timestamp is 2026-11-12
12:48:54+01:00. Upstream commit
`ae67c413023bd0e1ce427eed6d741df0d36f702f` ("Do not send TPM2_Shutdown
after the state was handed over") is timestamped 2026-11-12T22:37:48Z,
later on the same day than the pve2 changelog. Upstream test commit
`2c0800e847b58d1f9b00618f9c456089b1bb6652` is timestamped
2026-11-12T23:14:31Z. These commits are therefore not assumed to be the
exact pve2 source commits. They are strong candidates for the revised
behavior explicitly named by PVE pve3, dated 2026-11-18
00:18:36+01:00 ("follow the revised upstream version of the live-migration
fix from 0.10.2+pve2"). The original pve2 patch may have been local or
submitted upstream later; its exact patch identity remains unverified.

For a complete reconstruction, compare the pve1 header series and pve2/pve3
handover series against the exact Debian `0.10.2-2` source baseline and
the actual final PVE package source. Test corrupt/truncated headers,
integer-overflow lengths, v1 zero-length headers, live migration with shared
state storage, state immutability after handover, QEMU stopping the TPM before
source exit, and source reset while paused. Keep the final patch series
ordered and hash-recorded. These findings do not resolve `swtpm` yet.


### libcrypt-openssl-rsa-perl: inspectable Debian source baseline and exact code-level PVE delta

Debian Sources exposes the complete `0.35-1` source tree. The
`debian/patches/series` file lists only
`Makefile.PL-no-ssl-in-LIBS.patch`; the PKCS#1 v1.5 disable is not a
Debian packaging patch. It is directly in the upstream source:

- `RSA.xs` `use_pkcs1_padding()` now unconditionally croaks:
  `PKCS#1 1.5 is disabled as it is known to be vulnerable to marvin attacks.`
- `RSA.pm` documents version 0.35 as making PKCS#1 v1.5 a fatal error.
- `make_rsa_obj()` initializes the per-key padding to
  `RSA_PKCS1_OAEP_PADDING`.
- On OpenSSL 3, both `sign()` and `verify()` unconditionally pass that
  per-key padding to `EVP_PKEY_CTX_set_rsa_padding()`. OAEP is not a
  signature padding mode; Proxmox's changelog says the PVE patch only passes
  explicitly-selected padding modes to these calls, rather than forwarding
  the constructor's implicit encryption default.

This provides an auditable file-level target for the exact downstream delta:
1. Restore `use_pkcs1_padding()` to set `RSA_PKCS1_PADDING` rather than
   throwing, and update the API documentation/tests consistently.
2. Track whether the caller explicitly chose a padding mode; in the
   OpenSSL 3 signature and verification paths, only call
   `EVP_PKEY_CTX_set_rsa_padding()` when the mode was explicitly selected.
   Keep encryption/decryption's default OAEP behavior intact.
3. Verify PSS remains supported and that PKCS#1 v1.5 works for the PVE
   compatibility use case. Add regression coverage for default OAEP
   encryption/decryption, default signing/verifying, explicit PSS signing/
   verification, explicit PKCS#1 v1.5, and invalid padding combinations.

References:
- [Debian 0.35-1 patch series](https://sources.debian.org/src/libcrypt-openssl-rsa-perl/0.35-1/debian/patches/series)
- [Debian 0.35-1 RSA.xs](https://sources.debian.org/src/libcrypt-openssl-rsa-perl/0.35-1/RSA.xs), especially `use_pkcs1_padding` and the OpenSSL 3 sign/verify code
- [Debian 0.35-1 RSA.pm](https://sources.debian.org/src/libcrypt-openssl-rsa-perl/0.35-1/RSA.pm), security notes
- [Proxmox package changelog evidence](https://github.com/HelaFaye/Carbide/blob/feat/arm64-platform-image-build/docs/PROXMOX-SOURCES.md)

The Proxmox changelog and code-level behavior align strongly with this
reconstruction target, but the exact `0.35-1.1` Proxmox final source tree
or immutable PVE patch is still unavailable. Therefore this package remains
unresolved in the source map. The exact Debian tag plus a Carbide-maintained,
reviewed patch series is a possible future source build, but it must be
labelled a reconstruction, not represented as an upstream PVE commit.
