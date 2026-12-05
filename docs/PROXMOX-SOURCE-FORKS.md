# Proxmox VE source-fork and ARM64 package-build inventory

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

**Fork status: inventory only. No Proxmox repositories have been forked yet.**
This work is being carried out through GitHub's web interface, not GitHub CLI.
The connected GitHub integration available to this session does not expose the
Create Fork operation, so forks must be created using the upstream repository's
GitHub **Fork** page. Do not represent a source mirror as a completed fork.
The intended fork owner is `HelaFaye`; each fork must preserve upstream
history and license metadata.

## Create forks in GitHub's web interface

For each selected repository below, open its **create fork** link, choose
`HelaFaye` as the owner, keep the repository name unchanged, and create the
fork with the default branch only. Do not rename the fork or add changes during
creation. Keep the fork's default branch aligned with upstream; use a separate
Carbide branch for later patches. After creation, verify that GitHub labels it
as `forked from proxmox/<name>` and that its default-branch commit matches the
upstream snapshot recorded below.

There is no GitHub CLI or terminal-authentication step in this workflow.
The GitHub web UI may take a short time to finish creating a fork. Do not
attempt to create a duplicate while GitHub is still processing it.

## Rules for source forks

1. Create a GitHub fork of each selected `proxmox/<name>` repository under
   `HelaFaye/<name>` using the web interface; retain the original Proxmox
   repository as the upstream parent. Do not import source into Carbide.
2. Initially leave the fork's default branch byte-for-byte aligned with its
   upstream. Put Carbide changes on a dedicated branch such as
   `carbide/arm64-trixie`, with small, reviewable commits and explicit
   upstream commit ancestry.
3. Record an immutable upstream SHA, fork SHA, package version, license,
   patch-set SHA-256, and build result in the package manifest. Do not build
   from a moving `master` ref.
4. Preserve the upstream Debian packaging as the baseline. Prefer packaging
   fixes and narrowly scoped architecture support patches over downstream
   source rewrites. Keep every patch in a reviewed, named patch series.
5. Do not fork every repository in the Proxmox organization. Do not fork
   Proxmox Backup Server, Mail Gateway, Datacenter Manager, installers,
   archived projects or unrelated mirrors unless a concrete Carbide package
   dependency requires them.
6. Do not fork the large `mirror_qemu` repository by default. The
   `pve-qemu` repository uses it as a relative submodule (`../mirror_qemu`).
   When building from a forked `pve-qemu`, explicitly rewrite that nested
   submodule URL to the read-only upstream
   `https://github.com/proxmox/mirror_qemu.git`, or deliberately fork and
   pin the mirror if Carbide later needs to patch QEMU itself. Never allow the
   relative URL to silently resolve to a nonexistent `HelaFaye/mirror_qemu`.
7. The x86-64 workstation is the build orchestrator/cache host, not an
   implicit target ABI. Build ARM64 Debian packages in isolated Trixie build
   roots. Cross-build only packages whose Debian rules and toolchain support
   it; use native ARM64 builders or validated ARM64 emulation for packages
   with architecture-sensitive build/test steps. Verify every .deb's control
   metadata and ELF architecture before publishing it to the local APT repo.

## Initial fork candidates

Each source link is followed by a GitHub web link that opens that repository's
fork-creation page. Create these only after the source-closure review below
confirms the package is needed for the chosen image profile.

The following source heads were read from each GitHub repository's default
`master` branch on 2026-12-04. These are **discovery snapshots, not approved
build pins**. Before forking/building, compare each GitHub mirror with the
matching source package and current PVE 9.2/Trixie package metadata on
`git.proxmox.com` and in the signed Proxmox repository. Do not assume every
GitHub mirror is current.

### Required Proxmox VE control-plane and common components

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [pve-manager](https://github.com/proxmox/pve-manager) · [create fork](https://github.com/proxmox/pve-manager/fork) | `e14bdc9a7d367b9e73dbec9456b4cd46f4f90753` | Main PVE management/API package; hard-depends on multiple components below |
| [pve-cluster](https://github.com/proxmox/pve-cluster) · [create fork](https://github.com/proxmox/pve-cluster/fork) | `c19303618e7078f7edc144bd6b4231b594538f29` | pmxcfs and cluster API packages; required by manager and guest tooling |
| [pve-common](https://github.com/proxmox/pve-common) · [create fork](https://github.com/proxmox/pve-common/fork) | `54925b0ac565c164355f154b7f97d9cc031005cc` | Common Perl modules |
| [pve-access-control](https://github.com/proxmox/pve-access-control) · [create fork](https://github.com/proxmox/pve-access-control/fork) | `7596eb2310938e19cb64b61e1d0544f5eaeab264` | Authentication, RBAC and access-control package |
| [pve-storage](https://github.com/proxmox/pve-storage) · [create fork](https://github.com/proxmox/pve-storage/fork) | `3ac027fd9fcd8fdfe6bb3acb1e4b58e8cd1cfde8` | PVE storage management library |
| [pve-http-server](https://github.com/proxmox/pve-http-server) · [create fork](https://github.com/proxmox/pve-http-server/fork) | `c6685e4b195ea4ea8ebefee0cd9f03472770636d` | API/web server base |
| [pve-guest-common](https://github.com/proxmox/pve-guest-common) · [create fork](https://github.com/proxmox/pve-guest-common/fork) | `17c2695a747051d10641392c3608046046197d13` | Shared VM/container functionality |
| [pve-network](https://github.com/proxmox/pve-network) · [create fork](https://github.com/proxmox/pve-network/fork) | `024540f0a61c90d4a39045c1ebbb3e5883a30e84` | Network and SDN integration |
| [pve-ha-manager](https://github.com/proxmox/pve-ha-manager) · [create fork](https://github.com/proxmox/pve-ha-manager/fork) | `c86bca477f4e10763c470526ca33f8e2d656593b` | Current pve-manager package has a hard dependency; a single-node profile may leave HA unconfigured but cannot omit the package without a deliberate dependency patch |
| [pve-apiclient](https://github.com/proxmox/pve-apiclient) · [create fork](https://github.com/proxmox/pve-apiclient/fork) | `c202fe1b9dcdd68b7f1701118d1294f8db69c010` | Perl API client library |

### Guest execution, container and firewall components

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [pve-container](https://github.com/proxmox/pve-container) · [create fork](https://github.com/proxmox/pve-container/fork) | `44a1c931b6e66ce55b75e49b0daf0028d8426e88` | PVE container management package |
| [qemu-server](https://github.com/proxmox/qemu-server) · [create fork](https://github.com/proxmox/qemu-server/fork) | `2f13e34784c5e0fee0df5d7e9669e732f57ef359` | PVE VM orchestration |
| [pve-qemu](https://github.com/proxmox/pve-qemu) · [create fork](https://github.com/proxmox/pve-qemu/fork) | `cd343f6d593756a0b3d80663f0c8ac7ca7d4b8fe` | PVE-patched QEMU/KVM Debian source package |
| [pve-firewall](https://github.com/proxmox/pve-firewall) · [create fork](https://github.com/proxmox/pve-firewall/fork) | `8381d964b9f1f546a6df59fe4f9975f8eca148ef` | Firewall compatibility/package integration; required by current PVE container/network packages |
| [proxmox-firewall](https://github.com/proxmox/proxmox-firewall) · [create fork](https://github.com/proxmox/proxmox-firewall/fork) | `a69a9b8902d9ea1cbb28dfb898508adbb87b665c` | Newer nftables-based firewall package |
| [lxc](https://github.com/proxmox/lxc) · [create fork](https://github.com/proxmox/lxc/fork) | `680dfc7595269dff54d7d262f3cb7dc4b5297f3d` | Proxmox's `lxc-pve` source; current pve-container requires it |
| [pve-lxc-syscalld](https://github.com/proxmox/pve-lxc-syscalld) · [create fork](https://github.com/proxmox/pve-lxc-syscalld/fork) | `410afbcbd5d629533ccb407072517dbe9525f5b2` | Syscall daemon required by pve-container |
| [pve-edk2-firmware](https://github.com/proxmox/pve-edk2-firmware) · [create fork](https://github.com/proxmox/pve-edk2-firmware/fork) | `f37039e52d228a7844a90aa2aaf1e161ebd04fcd` | AArch64 guest UEFI firmware package; qemu-server declares an ARM64 dependency |
| [proxmox-backup-qemu](https://github.com/proxmox/proxmox-backup-qemu) · [create fork](https://github.com/proxmox/proxmox-backup-qemu/fork) | `c8ac375670d24d8b84778d3fe0f0ea574b67e9a3` | QEMU backup integration library; pve-qemu build dependency |
| [pxar](https://github.com/proxmox/pxar) · [create fork](https://github.com/proxmox/pxar/fork) | `091a8a382d0d6fc71025351fb35c51b1f3b0074d` | Proxmox archive-format Rust crate used by backup-related package builds |

### Management UI, documentation and localization

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [proxmox-widget-toolkit](https://github.com/proxmox/proxmox-widget-toolkit) · [create fork](https://github.com/proxmox/proxmox-widget-toolkit/fork) | `9aa9f1f9d0541dd4aafe0196e3beeaafb30ff037` | ExtJS UI toolkit; pve-manager dependency |
| [pve-yew-mobile-gui](https://github.com/proxmox/pve-yew-mobile-gui) · [create fork](https://github.com/proxmox/pve-yew-mobile-gui/fork) | `0889b25b46b2a9a5d883f7550dfb9748767a58f0` | Current pve-manager dependency |
| [pve-xtermjs](https://github.com/proxmox/pve-xtermjs) · [create fork](https://github.com/proxmox/pve-xtermjs/fork) | `57c1ad7c6937b7a6e42733c4938330866c36ba5c` | Web terminal frontend package |
| [pve-docs](https://github.com/proxmox/pve-docs) · [create fork](https://github.com/proxmox/pve-docs/fork) | `a253d3b3f2488a87286ff0e4b444b75ef9c2a970` | Produces `pve-docs` and `pve-doc-generator`; latter is a build dependency for many PVE packages |
| [proxmox-i18n](https://github.com/proxmox/proxmox-i18n) · [create fork](https://github.com/proxmox/proxmox-i18n/fork) | `5741a3c46a2645f8eae3ba666276eb2ffedd6321` | Produces `pve-i18n` and `pve-yew-mobile-i18n` |
| [proxmox-yew-widget-toolkit](https://github.com/proxmox/proxmox-yew-widget-toolkit) · [create fork](https://github.com/proxmox/proxmox-yew-widget-toolkit/fork) | `e4af828ec21e19c639739367ad0a0a8bf48143b8` | Rust/Yew UI component toolkit used by the mobile GUI |

### Rust/Perl shared code and helper services

| Upstream repository | Observed upstream SHA | Why it is in scope |
| --- | --- | --- |
| [proxmox-rs](https://github.com/proxmox/proxmox-rs) · [create fork](https://github.com/proxmox/proxmox-rs/fork) | `cd1bb77a4bd944ee6af3877b954992e0ae0ff0b7` | Large Rust workspace containing shared crates including ACME, apt, API, auth, notify, schema, system and storage helpers |
| [proxmox-perl-rs](https://github.com/proxmox/proxmox-perl-rs) · [create fork](https://github.com/proxmox/proxmox-perl-rs/fork) | `34cfa65acf5176fb54d6042acb1f732bc7e48c0f` | Product/common Perl bindings; required by PVE Perl packages |
| [perlmod-rs](https://github.com/proxmox/perlmod-rs) · [create fork](https://github.com/proxmox/perlmod-rs/fork) | `3a667956097b361a9ef40fa8a2f6c0e26711b025` | Rust-to-Perl binding/build macros |
| [proxmox-websocket-tunnel](https://github.com/proxmox/proxmox-websocket-tunnel) · [create fork](https://github.com/proxmox/proxmox-websocket-tunnel/fork) | `111d6efc5268100a7c8a2a44871c5158849b6826` | Helper service used by guest terminal tooling |
| [proxmox-mail-forward](https://github.com/proxmox/proxmox-mail-forward) · [create fork](https://github.com/proxmox/proxmox-mail-forward/fork) | `3d51c307d7a61d5487007366f2e237b548580e0d` | Produces mail-forwarder and PVE notification worker packages |
| [spiceterm](https://github.com/proxmox/spiceterm) · [create fork](https://github.com/proxmox/spiceterm/fork) | `ed0cf40080ad190adf9b396c07fd33d50340cdc6` | Terminal helper package used by PVE manager |
| [vncterm](https://github.com/proxmox/vncterm) · [create fork](https://github.com/proxmox/vncterm/fork) | `b8d28ad764934edf3f32721dcbbcfc301a5ded93` | VNC terminal helper package |

### Conditional source input: Proxmox Backup client

| Upstream repository | Observed upstream SHA | Status |
| --- | --- | --- |
| [proxmox-backup](https://github.com/proxmox/proxmox-backup) · [create fork](https://github.com/proxmox/proxmox-backup/fork) | `4940514b0f05d6cd6a5f711edfdd47c1fa41b537` | **Do not fork/pin from this GitHub head yet.** It was last updated 2024-06-05, which is visibly older than the current PVE package metadata. Establish the matching Trixie/PVE source package and current upstream Git URL first. The PVE storage package depends on backup-client and file-restore binaries; decide whether to build the matched client subset from source or consume the signed PVE package. Do not build the full Backup Server just to satisfy this client dependency. |

### Items deliberately excluded or unresolved

- `pve-kernel`: excluded because the host kernel, modules, device trees and boot integration remain Armbian/MI50 platform responsibilities.
- `pve-installer`: excluded because Armbian builds the image; Carbide is not making a Proxmox ISO installer.
- `pve-rs`: its GitHub repository says it moved to `proxmox-perl-rs`; do not create a second fork.
- `proxmox-acme-rs`: its repository says it moved into `proxmox-rs`; use that workspace.
- `pve-doc-generator`: produced by `pve-docs`; do not fork as a separate repository.
- `proxmox/novnc`: its GitHub repository is empty at the time of inspection. The required `novnc-pve` package's authoritative source and patch series must be located before deciding whether to create a Carbide mirror.
- `proxmox-termproxy` and `proxmox-mini-journalreader`: pve-manager's current package metadata depends on them, but their source repositories were not found in the public GitHub organization search. Locate their authoritative source Git URLs or confirm a supported signed binary package source before claiming a fully source-built package set.
- `proxmox-yew-widget-toolkit-assets`: repository exists but no root `debian/control` was found; determine whether it is build-time asset input or a packaged dependency before forking.
- `mirror_qemu`: nested QEMU source mirror; use as a read-only upstream submodule unless Carbide has a specific QEMU core patch to carry.
- Debian/Armbian dependencies such as systemd, corosync, Ceph, LVM2, Open vSwitch, nftables, Perl, Rust toolchain and ordinary libraries are not Proxmox source forks. Pin and consume their signed Trixie packages unless a separate hardware or security requirement calls for a source build.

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
Generate the final package DAG from the exact signed PVE 9.2 Trixie repository
and the selected source commits; compare all source versions and dependency
constraints before building.

## Proposed implementation sequence

1. **Source closure:** obtain the signed PVE 9.2 Trixie package index and
   source metadata; enumerate every PVE-maintained source package needed by
   the selected install profile. Resolve the three unavailable GitHub-source
   cases above. Decide whether Proxmox Backup Client and the optional UI
   assets are source-built or consumed from signed upstream packages.
2. **Fork creation:** create the selected upstream forks under HelaFaye with
   no initial patches. Confirm every fork default branch SHA equals the
   upstream SHA; record repository IDs/URLs, license and ancestry.
3. **Pinned build graph:** select one mutually compatible PVE 9.2 source
   snapshot (do not blindly combine each repository's newest `master`
   commit). Pin Debian Trixie package sources, build dependencies, Rust
   toolchain, Node/WASM tooling and the Armbian kernel ABI.
4. **ARM64 package factory:** build in clean Trixie chroots/container roots;
   produce signed local APT metadata; retain `.dsc`, source archives,
   `.buildinfo`, `.changes`, .deb hashes, toolchain and logs. Cross-build
   only after per-package validation; use native/emulated ARM64 where needed.
5. **Compatibility and feature profile:** preserve Armbian kernel packages;
   verify KVM, cgroups v2, namespaces, AppArmor, bridge/networking, nftables,
   storage, ARM64 guest firmware, LXC, pveproxy and web UI. Keep HA unconfigured
   on a single-node host unless the user later asks for clustering.
6. **MI50 integration:** validate PCIe/amdgpu/KFD and ROCm on Trixie before
   switching the current Resolute MI50 image base. Do not weaken the existing
   non-coherent PCIe constraints to get a green build.
7. **Image variants:** install the exact same Proxmox package repository and
   runtime foundation into the headless SSH-enabled server image and the KDE
   Plasma desktop image. Keep desktop packages out of the server flavor.
8. **Hardware gates:** physical Orange Pi 5 Plus boot, Proxmox UI/API,
   KVM and LXC, network/firewall, storage, reboot/persistence, MI50 visibility
   and HIP tests must be recorded separately. A successful package build or
   rootfs assembly is not hardware qualification.

## Validation still required

- No forks have been created.
- No PVE source package has been built by Carbide.
- The package list is not yet a closed dependency graph; several package
  sources are unavailable or unverified on the GitHub organization.
- No Trixie MI50 ROCm compatibility result exists.
- No Orange Pi KVM/LXC, Proxmox UI/API, firewall, storage or MI50 runtime
  qualification exists.
