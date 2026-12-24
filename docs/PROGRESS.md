# Progress

Updated: 2026-12-13

## Integration structure and source pins

Carbide is the destination monorepo. The root README, AGENTS policy,
architecture, plan, progress, handoff, security baseline, and engineering
reviews are maintained here. The source projects remain pinned git submodules
so their commit histories and component-specific instructions stay authoritative.

| Component | Gitlink revision | Current status |
| --- | --- | --- |
| `platform/mi50-arm` | `6810a56500001575faf5e8deee8e5e76aedd1774` | MI50 `main`; PRs #8/#9 merged; standard and gfx906 compile CI passed; physical MI50 job skipped |
| `workbench/omnicortex` | `adf932704803756dd7126d66b8dcafc95187be29` | Updated in Carbide PR #5 at `da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`; upstream exact-main and Carbide PR/post-merge CI passed |

## Golden branch consolidation — 2026-12-13

- Carbide PR #3 merged the platform image, runtime diagnostics, service/device
  policy, local launcher, Proxmox planning, and current linked-host endpoint
  helper into `main` at `6bb4408451ce7e2dd9e94fc317c5160000b04361`.
  Exact PR-head core workflow [49092252644](https://github.com/HelaFaye/Carbide/actions/runs/49092252644)
  passed. The former draft PR #1 is superseded.
- The external RK3588 RKNPU candidate is no longer part of core Carbide CI or
  the MI50 payload. It remains manually testable through
  `.github/workflows/rknpu-candidate.yml`; MEM_SYNC cases 14–16 still fail
  (`ret=-22`) and remain tracked in issue #4. Do not suppress or relabel this
  negative result as a pass.
- OmniCortex PR #42 (LittleBit Q6_K import) merged at
  `8c56762850a2718e3d312c921f5616924882f9ce`; real-file CPU workflow
  [49090973419](https://github.com/HelaFaye/OmniCortex/actions/runs/49090973419)
  passed the pinned 311-tensor Qwen3 import, BF16 safetensors round-trip and
  finite-logits CPU forward smoke.
- OmniCortex PR #41 (emotion registry/mapping) merged at
  `5b88eb652b23a78f3b5edd0f52dad953df2106b3`; exact software workflow
  [49091833704](https://github.com/HelaFaye/OmniCortex/actions/runs/49091833704)
  passed. Android APK and emulator workflow
  [49091833702](https://github.com/HelaFaye/OmniCortex/actions/runs/49091833702)
  also passed. Subsequent status/documentation commit
  `adf932704803756dd7126d66b8dcafc95187be29` passed tests in
  [49092917875](https://github.com/HelaFaye/OmniCortex/actions/runs/49092917875).
- Carbide's OmniCortex gitlink was advanced from `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` to `adf932704803756dd7126d66b8dcafc95187be29`
  in PR #5 at `da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`. The upstream exact-main full suite and Carbide's
  PR-head/post-merge CI passed; the MI50 source pin was not changed.
- MI50 stable `main` remains at `6810a56500001575faf5e8deee8e5e76aedd1774`.
  Selective HSA ABI/TheRock work is under review in PR #10; the TheRock native
  build is not yet performed and does not replace production ROCm 6.3.3.
  The unbuilt rocBLAS/Tensile/hipBLAS work remains deferred pending actual
  stage builds and ELF/dependency/ABI review.

No physical MI50 acceleration, Orange Pi boot, RKNPU hardware qualification,
or full Carbide image assembly is claimed. Existing source/worktrees and
divergent historical branches have been left intact; only reviewed changes
were promoted to their owning repository's `main`.


A local recursive clone/submodule checkout has not yet been performed; the
GitHub recursive tree was used to verify the two mode-`160000` gitlinks.

## Carbide service layout

Three distinct services are represented by systemd templates:

- **Gateway**: non-root `carbide-gateway:carbide-api`, loopback
  `127.0.0.1:7869`, client bearer token, strict route/method allowlist,
  request/body/concurrency limits, private Unix-socket backend, independent
  engine API token, credential/header stripping, and SSE preservation. It
  has `PrivateDevices=yes` and no GPU access.
- **Engine**: non-root `carbide-engine:carbide-api`, private socket
  `/run/carbide/engine.sock`, DRM/KFD access only through systemd device
  rules, `HSA_USERPTR_FOR_PAGED_MEM=0`, DirectIO and single-device target
  flags. Candidate MX server binary/model are not yet packaged or hardware
  qualified.
- **Studio**: non-root `carbide-studio:carbide-studio`, loopback
  `127.0.0.1:7870`, separate Studio token, no JIT/no jobs, no GPU devices,
  private state, and a linked-host file generated at service start. The helper
  loads the client token from a systemd credential, writes the link JSON into
  `/run/carbide-studio` mode `0600`, and never logs the secret.

The Studio linked-host helper and tests are in
`server/tools/configure-omnicortex-links.py` and
`server/tools/test_configure_omnicortex_links.py`. They are included in the
root workflow's existing Python test step.

## Systemd account and filesystem provisioning

Added for all three processes:

- `server/systemd/sysusers.d/carbide.conf` defines the API, model-read and
  Studio groups and non-login service users. Only `carbide-engine` is added
  to `carbide-models`; gateway and Studio are deliberately excluded.
- `server/systemd/tmpfiles.d/carbide.conf` creates
  `/etc/carbide` as `root:root 0700`, the state parent as `root:root 0755`,
  and model storage as `root:carbide-models 0750`.
- The engine cache is `0700`; engine runtime socket directory is `0750`
  and removed when the engine stops. Model files are installed as
  `root:carbide-models 0640` and directories `0750`.
- Studio state and runtime are configured separately with `0700` modes.
- Three independent runtime secrets are used: client API token, engine API
  token, and Studio token. Each is loaded with `LoadCredential=`; none is
  generated or embedded in the image.

The new `tests/test_systemd_layout.py` executes the real systemd-sysusers and
systemd-tmpfiles parsers against a temporary root. It checks service users,
primary groups, model-group isolation, credential-directory mode, and
model-directory ownership/mode. It is wired into the existing root CI
workflow rather than creating a separate workflow.

## Engine candidate review

`docs/ENGINE-REVIEW.md` records the initial review of
`mxxm-t/mx-llama.cpp`:

- Candidate head: `557a6068f4c5c8fb0ba9982d2a912eeeb2dcaa08`.
- Comparison upstream: `ggml-org/llama.cpp` at
  `ee4671584cbb7da8a281e7ee846c61083fb63f58`.
- Common base: `aaa807c568f2ffdb50d51455658ee91f5cbeedc1`.
- The fork has 217 commits since the base; upstream has 449. This is
  substantial divergence, so MX remains a candidate, not an accepted
  production dependency.
- The inspected source supports the template's Unix-socket listener,
  `--api-key-file`, `--no-ui`, `--no-ui-mcp-proxy`, `--offline`,
  `--split-mode none`, and `--load-mode dio` flags.
- The MX CORS/MCP proxy has a private-address debug override,
  `LLAMA_SERVER_DEBUG_PROXY_ALLOW_PRIVATE`; the engine template unsets it
  and disables the proxy. The gateway does not expose `/cors-proxy`.

The 217-commit fork-only delta, ARM64 build and physical HIP behaviour have
not been fully audited or qualified. Do not pin this revision as the release
engine yet.

## CI evidence

- Main CI run
  [47023158723](https://github.com/HelaFaye/Carbide/actions/runs/47023158723)
  completed successfully on commit `0b619eb80e3d75f49455b55387a021552d93bbfb`.
  It passed Go race tests, `go vet`, OmniCortex linked-host credential
  tests, systemd sysusers/tmpfiles provisioning tests, and the static ARM64
  Linux gateway cross-build. This does not prove engine/GPU runtime behaviour.
- Earlier local Go 1.23.2 validation also passed the gateway race suite,
  vet and static ARM64 cross-build.

## Other source and hardware findings

- MI50 PR #3 remains stale/non-mergeable against its older base. Do not merge
  it blindly; the replacement PR #5 contains the rebased builder changes.
- OmniCortex PR #12 merged on 2026-12-04. Carbide continues to pin its
  integration revision `c310dbcb5194d4208024ae04e85b53da75ee555b` because no
  stable release has been published and no update is currently required.
- The supplied rowhammer patch archive hash is verified:
  `e8dc329652b93265284ea6a01f32de851af91d84764bde33568ebf1f49595058`.
  Its RK3588 SPL refresh offsets/bitfields conflict with the extracted RK3588
  TRM. It was not applied; see `docs/HARDENING-REVIEW.md`. The PDF screenshot
  endpoint failed twice, so visual-PDF verification is not claimed.

## Not yet done

- No local recursive clone or submodule checkout verification.
- No complete MX fork-only audit, ARM64 ROCm/HIP build, real engine launch,
  engine-to-gateway integration, or GPU parity test.
- No enforced model allowlist/path confinement, immutable model/tokenizer
  hashes, completion-token limit, or engine-specific timeout.
- No locked ARM64 OmniCortex core/no-PyTorch environment or assembled image.
- No target-rootfs audit, physical RK3588 boot, MI50 enumeration, HIP
  correctness/parity, inference soak, memory/thermal qualification, or
  complete security assessment.

## 2026-12-04 — release pin automation and image build enablement

- Carbide HEAD before this work: `0b619eb80e3d75f49455b55387a021552d93bbfb`.
- Current work branch: `feat/arm64-platform-image-build`.
- Added `scripts/update-source-pins.py` and
  `.github/workflows/source-release-pins.yml`. The daily/manual check
  selects the latest published stable GitHub Release, resolves annotated or
  lightweight tags to exact commits, rejects downgrades/divergent histories,
  and stages eligible gitlink updates for a pull request. Deterministic policy
  tests were added to root CI.
- Current source release survey: neither
  [mi50-arm](https://github.com/HelaFaye/mi50-arm) nor
  [OmniCortex](https://github.com/HelaFaye/OmniCortex) has a published
  GitHub Release. Existing pins were therefore left unchanged.
- OmniCortex PR #12 merged on 2026-12-04. Current repository main is
  `50b6cfac0bb34229803904aeb24eb325d1436944`; Carbide continues to pin the
  previously validated integration commit until a stable release or an
  explicit compatibility-driven pin review justifies changing it.
- The current platform base revision before the image-builder feature was
  `52a37357d840fc19b8a9145d1bcde96322a4c88a`; Carbide now intentionally pins
  the tested feature commit `5e3a328d34dfed43a975381967cc2d2a59d57e16`.
- MI50 image-builder PR #3 is stale/non-mergeable and is superseded by
  [platform PR #5](https://github.com/HelaFaye/mi50-arm/pull/5), based on
  current platform tip. PR #5 head `5e3a328d34dfed43a975381967cc2d2a59d57e16`
  passed exact-head source CI `47408882866` and gfx906 compile CI `47408882865`.
  The self-hosted MI50 runtime build was skipped; no full image is produced.
- The proposed platform builder uses a local x86-64 host and Armbian's
  Docker build path, then audits and checksums an alpha (70/100) core
  Resolute image. It does not yet include Carbide server or Studio packaging.
- Carbide root CI at previous main head
  [47023158723](https://github.com/HelaFaye/Carbide/actions/runs/47023158723)
  passed gateway race tests, vet, Studio linked-host credential tests,
  systemd sysusers/tmpfiles layout tests, and the static ARM64 gateway build.
- No complete image build, ARM64 engine build, target-rootfs integration,
  Orange Pi boot, MI50 PCIe/KFD detection, HIP inference, parity, or soak has
  been performed.

## 2026-12-04 — exact platform builder pin

Carbide's `platform/mi50-arm` gitlink on this integration branch now points
to `5e3a328d34dfed43a975381967cc2d2a59d57e16` (MI50 platform PR #5, ready for review).
This is a reviewed feature pin required by Carbide's platform image adapter;
it is not a floating branch reference and it is not represented as a published
stable release. The pin was advanced only after the platform's exact-head
normal CI run `47408882866` completed successfully, including ShellCheck,
image preparation/rootfs fixtures, ROCm cross-build regression tests, the
native ARM64 Resolute customizer, and the ARM64 Linux 6.18 AMDGPU TTM compile.

The separate exact-head gfx906 compile workflow `47408882865` is still
in progress. Its self-hosted MI50 build is skipped because no compatible
self-hosted runner is available. No full ARM64 ROCm prefix, Armbian image,
physical board boot, MI50 runtime, HIP parity or soak has been completed.

Carbide image adapter paths are now present:
`image/build-platform-base.sh`, `image/README.md`, and
`image/AGENTS.md`. The wrapper calls the pinned platform builder and fails
closed if it is missing. It does not yet install Carbide's gateway, inference
engine, or OmniCortex Studio into the platform image.

The stable-release source pin workflow is in
`.github/workflows/source-release-pins.yml`; it now handles shallow
submodule history, refuses divergent or downgrade moves, suppresses duplicate
open pin-update PRs, and explicitly dispatches/waits for exact-head CI because
token-generated PRs do not reliably trigger the normal PR workflow.


## Final verification — 2026-12-04

Carbide PR #1 head `5a710b030a117d0690affa6c077688a0050a535a` passed exact-head
CI run [47411384805](https://github.com/HelaFaye/Carbide/actions/runs/47411384805).
All steps passed: Go race tests, `go vet`, OmniCortex linked-host credential
tests, real systemd sysusers/tmpfiles layout checks, and the static ARM64
Linux gateway cross-build. The release-pin and image-adapter policy tests are
included in that run.

The daily/manual stable-release pin workflow is now configured for
06:17 UTC daily. Both MI50 platform and OmniCortex currently have zero
published stable GitHub Releases; therefore no release-driven gitlink update
was due. The MI50 platform feature pin at `5e3a328d34dfed43a975381967cc2d2a59d57e16`
is a separate image-builder dependency from ready-for-review platform PR #5.

No local full ROCm prefix build or Resolute image assembly was run in this
turn. No physical Orange Pi boot or MI50 runtime qualification is claimed.


## 2026-12-04 — standalone MI50 checkout support

- Verified the remote `feat/resolute-image-local-build` branch in
  `HelaFaye/mi50-arm` resolves to
  `5e3a328d34dfed43a975381967cc2d2a59d57e16`.
- Verified Carbide branch `feat/arm64-platform-image-build` already records
  that exact SHA as its `platform/mi50-arm` gitlink. No gitlink change was
  necessary; the pin already matched the requested latest builder branch.
- Extended `image/build-platform-base.sh` to accept
  `--platform-source DIR` or `MI50_PLATFORM_SOURCE_DIR`. The default
  remains the pinned submodule. External paths must be the root of a Git
  checkout and their `HEAD` must exactly match Carbide's committed gitlink.
  All remaining arguments are forwarded to the selected platform builder.
- Added deterministic adapter tests for an uninitialized submodule with an
  external checkout, the environment-variable form, argument forwarding, and
  rejection of a mismatched external SHA. Added both image-adapter and source
  pin policy tests to the existing Carbide CI workflow.
- This supports using a separate local MI50 checkout without mutating it or
  weakening pin checks. The external checkout's worktree must still satisfy
  the platform builder's clean-checkout requirement before a real build.
- No local build was run in this environment: the maintainer's
  external build-volume mount is not exposed to this execution environment.
  Exact-head CI is required to validate the adapter changes.


## External MI50 source checkout verification — 2026-12-04

The remote MI50 branch `feat/resolute-image-local-build` and Carbide's
`platform/mi50-arm` gitlink both resolve to
`5e3a328d34dfed43a975381967cc2d2a59d57e16`. The pin was already current.
The Carbide adapter now supports `--platform-source DIR` and
`MI50_PLATFORM_SOURCE_DIR` while requiring the selected checkout's exact
`HEAD` to match the committed gitlink. No submodule initialization is needed
when an external checkout is supplied.

Exact-head Carbide CI
[47426980019](https://github.com/HelaFaye/Carbide/actions/runs/47426980019)
passed on `6fe115578931b20469072b8c8f01bb65407e0a48`, including:
Go race tests, `go vet`, Studio credential tests, systemd provisioning,
source-pin policy tests, standalone/pinned image-adapter tests, and the
static ARM64 gateway cross-build.

The external source-path tests cover CLI and environment-variable selection
with the nested submodule absent, argument forwarding, and rejection of an
external checkout whose SHA differs from the Carbide gitlink. The workstation
image preflight and full ROCm/Armbian build remain to be run locally.


## 2026-12-04 — Proxmox VE source-build inventory

Carbide's Proxmox direction is now explicitly an **Armbian image containing
source-built Proxmox VE ARM64 Debian packages**, not a Proxmox ISO installer.
Armbian continues to own the Orange Pi 5 Plus board, U-Boot, device trees and
host kernel. The Proxmox kernel and installer repositories are not in the
initial clone scope.

Created `docs/PROXMOX-SOURCES.md` on branch
`feat/arm64-platform-image-build`. It records source-head discovery SHAs,
package-control dependency relationships, provisional clone candidate set, deliberate
exclusions, unresolved source mirrors and the proposed build sequence.

Verified directly from upstream package metadata:
- `pve-manager` declares dependencies on the PVE cluster, container, QEMU,
  firewall, HA, documentation, UI, network, access-control and common modules.
- `pve-container` requires the Proxmox LXC package and
  `pve-lxc-syscalld`.
- `qemu-server` requires `pve-qemu-kvm` and declares
  `pve-edk2-firmware-aarch64` for ARM64.
- `pve-qemu` uses the nested `mirror_qemu` submodule and has a build
  dependency on `proxmox-backup-qemu`.
- `pve-docs` also produces `pve-doc-generator`; `proxmox-i18n` produces
  both PVE and mobile-Yew localization packages.
- The `proxmox-rs` repository is a large Rust workspace; ACME and apt crates
  should not be cloned as separate moved repositories. `pve-rs` and
  `proxmox-acme-rs` have moved to current successor repositories.

Important blockers:
- No Proxmox sources have been cloned yet. The previous approach depended on
  GitHub forks; that is no longer required. The local clone utility is now
  committed and targets the 33 upstream candidates directly.
- The GitHub `proxmox-backup` repository's observed default-branch head is
  from 2024-06-05; it is not approved as a current PVE 9.2 client source.
- The current pve-manager package metadata requires `proxmox-termproxy`,
  `proxmox-mini-journalreader`, and `novnc-pve`. Their Proxmox Git-service
  source URLs are now recorded as clone candidates; exact version/tag/commit
  matches remain pending. The public `proxmox/novnc` GitHub repository is empty.
- A combined latest-`master` snapshot is not a compatible release lock.
  Source versions must be reconciled against the signed PVE 9.2 Trixie package
  repository before creating the package DAG.
- No Proxmox package has been built, no Trixie image has been produced, and no
  MI50 ROCm compatibility or Orange Pi KVM/LXC hardware test has been run.

The complete repository-by-repository evidence and next actions are in
[PROXMOX-SOURCES.md](PROXMOX-SOURCES.md).



## 2026-12-04 — switch Proxmox source acquisition to local clones

The fork workflow has been dropped. Carbide now uses direct, full-history
clones from `https://github.com/proxmox`; no `HelaFaye` forks and no
GitHub CLI operation are part of this workflow.

Added:
- `scripts/clone-proxmox-sources.py` — clones 32 GitHub candidates plus three
  Proxmox Git-service repositories (35 source checkouts total) into
  a workspace outside the Carbide checkout, retains upstream as `origin`,
  recursively initializes the `pve-qemu/qemu` mirror submodule, and writes
  `proxmox-source-manifest.json` with exact commits and checkout state.
- `tests/test_clone_proxmox_sources.py` — offline coverage for all 33
  candidates, recursive QEMU submodule selection, upstream-origin validation,
  non-destructive reuse, workspace-outside-Carbide enforcement, and manifest
  content.
- A CI step that runs the source-clone unit tests and a no-network CLI dry run.
- `docs/PROXMOX-SOURCES.md` — replaces the former fork inventory with the
  clone workflow, source candidates, unresolved dependencies, and package
  build sequence.

The helper does not fetch or advance an existing clone, overwrite an existing
directory, change its remote, or push source to another account. It clones
the upstream's current default branch and records the exact resulting SHA;
those commits remain discovery inputs until reconciled against the signed
PVE 9.2/Trixie source package versions. The stale GitHub `proxmox-backup` head and
`proxmox-yew-widget-toolkit-assets` remain outside the clone set. The three
non-GitHub package sources are now included as Proxmox Git-service candidates:
`novnc-pve`, `proxmox-mini-journalreader`, and the `termproxy/`
subdirectory in `proxmox`.

No local Proxmox clone was completed in this turn: the isolated command
environment cannot resolve `github.com` and does not expose the maintainer's
large-volume workstation mount. The local clone tool is prepared for execution
from the Carbide checkout on that workstation. Exact-head Carbide CI run
[47483472539](https://github.com/HelaFaye/Carbide/actions/runs/47483472539)
passed on code commit `ac9827d7365022b8704810c6fd717013f6c1714f`. The run passed
Go race tests, static analysis, Studio credential tests, systemd provisioning,
source-pin policy tests, the new Proxmox clone utility unit tests and CLI dry
run, pinned/external MI50 image-adapter tests, and the static ARM64 gateway
cross-build.

No Proxmox source package has been built, no Trixie image has been produced,
and no MI50 ROCm compatibility or Orange Pi KVM/LXC hardware test has been
run.



## 2026-12-04 — Proxmox signed package-index source inventory

A repository inspection corrected the source-closure assumption: Proxmox's
public Trixie no-subscription component publishes binary indexes, not a
matching APT Sources index. Its official repository guide configures the PVE
repository with `Types: deb`, while the Debian base source uses
`Types: deb deb-src`. The live official Trixie directory listing inspected
on 2026-12-04 contains `binary-amd64` and `binary-arm64` beneath
`pve-no-subscription`; it has no `source/` directory. The no-subscription
feed is described by Proxmox as a testing/non-production repository with less
validation than enterprise, so it is a public version-discovery source, not
the final product release baseline.

Added `scripts/inventory-proxmox-package-index.py`. It:
- downloads the official InRelease over HTTPS and verifies its OpenPGP
  signature with the supplied Proxmox archive keyring;
- selects the ARM64 Packages.gz path from the signed Release SHA256 section;
- verifies the compressed package index's exact size and SHA-256 before parsing;
- groups ARM64 and architecture-independent binary records by the explicit
  Source package/version (or binary package identity when Source is omitted);
- retains dependency/provides and binary package hash/filename data in the
  generated JSON/Markdown inventory;
- preserves the signed InRelease and Packages.gz snapshot outside the Carbide
  checkout, without treating a Source field as a source archive or VCS URL.

Added `tests/test_inventory_proxmox_package_index.py` and wired unit tests plus
a CLI-help smoke test into the existing CI job. The generated inventory is
intended to be reconciled with Proxmox Git remotes, changelog versions, tags
and exact commits before any build pin is accepted. It is not a dependency DAG
yet, and it does not invent source URLs.

No online index snapshot was downloaded from this isolated session, and no
Proxmox source clone/package build or Trixie image build was performed. The
workstation-side inventory command is documented in
`docs/PROXMOX-SOURCES.md`. Source mapping for packages whose Git origin is
not represented by the 35 candidate checkouts remains open.


## 2026-12-04 — resolve Proxmox xterm.js and termproxy source mapping

Reviewed the current `proxmox/pve-xtermjs` GitHub mirror at commit
`57c1ad7c6937b7a6e42733c4938330866c36ba5c` (2026-11-30). Its root README
describes the xterm.js frontend and terminal helper, and its source tree has
two separately packaged subdirectories:

- `xterm.js/debian/control` (blob
  `71cf01f64790841cb396831d0d58c0fc97d96324`) declares Source
  `pve-xtermjs`, Vcs-Git `git://git.proxmox.com/git/pve-xtermjs.git`,
  and binary package `pve-xtermjs`. Its changelog blob
  `747f9d2c56503eab6736ae71c5d8fad033143f76` begins at
  `pve-xtermjs 6.0.0-4` for Trixie (2026-11-30).
- `termproxy/debian/control` (blob
  `1a26f1c17615d0acb3c6d967dff1457fe04bd540`) declares Source
  `proxmox-termproxy`, the same Vcs-Git URL, and binary package
  `proxmox-termproxy`. Its changelog blob
  `e689da5c0429056b81dfb80a061d6d42bc007131` begins at
  `proxmox-termproxy 2.1.0` for Trixie (2026-04-21). Its Cargo manifest
  is blob `0b696bff8db6b7f1f57d8f6f7a7b0cdbe19c2f40`.

This corrects the earlier provisional assumption that termproxy lived in a
separate `proxmox.git` monorepo. The actual package source is
`pve-xtermjs/termproxy/`; the xterm frontend is
`pve-xtermjs/xterm.js/`. The official upstream Vcs-Git URL is
`https://git.proxmox.com/git/pve-xtermjs.git`. The clone helper now uses this
canonical source, with these two subdirectory mappings recorded in its
manifest.

The clone workspace now contains 35 source checkouts: 32 GitHub candidates
and three official Proxmox Git-service repositories (`pve-xtermjs`,
`novnc-pve`, and `proxmox-mini-journalreader`). The previous
`https://git.proxmox.com/git/proxmox.git` candidate has been removed. The
source map `config/proxmox-source-repository-map.json` now contains 30
Debian Source package-to-repository mappings, with discovery commit/control
blob provenance and explicit statuses; it does not claim an exact PVE package
release commit until matched against the signed binary index.

The signed-index inventory tool now enriches each Debian Source package/version
with its candidate Git mapping, prints `UNMAPPED` where no mapping is present,
and records the source-map file SHA-256 in its JSON and Markdown output. This
keeps repository-name differences visible, including
`libpve-storage-perl -> pve-storage`,
`rust-proxmox-mail-forward -> proxmox-mail-forward`,
`rust-pxar -> pxar`, and
`rust-proxmox-websocket-tunnel -> proxmox-websocket-tunnel`.

Dependency review correction: `pve-manager`'s current direct runtime Depends
list does not itself name `pve-ha-manager`. The current `pve-container` and
`qemu-server` package metadata do depend on it, so HA appears in the selected
guest-management package closure transitively; do not describe it as a direct
pve-manager dependency.

Still outstanding: retrieve and verify the signed ARM64 binary index locally,
then compare the exact Source package versions against these source changelogs
and tags. `novnc-pve` and `proxmox-mini-journalreader` source URLs are
identified but their exact source-version/tag matches remain pending.
No source clones or PVE packages were built in this session.


## 2026-12-04 — conservative Proxmox package dependency closure

Extended `scripts/inventory-proxmox-package-index.py` beyond the binary-to-source
inventory. It now parses the runtime `Pre-Depends` and `Depends` relationship
syntax from the signed ARM64/all binary records, retaining comma-separated
clauses, OR alternatives, architecture qualifiers, version constraints,
architecture restrictions and build-profile text. It also reads virtual
package `Provides` and follows those provider records in the closure.

Default closure roots are `pve-manager`, `pve-container`, and
`qemu-server`; repeated `--seed-package` arguments allow the profile to
choose different roots. The JSON output contains the selected binary package
nodes, Debian Source names/versions, source-map status, clause alternatives,
available providers and clauses with no candidate in this Proxmox component.
The Markdown report lists the selected package nodes and candidate source
mapping. The package source inventory itself still records the complete index.

This is intentionally a **conservative component closure, not an APT solver**:
all alternatives found in the component are expanded, and the implementation
does not evaluate version constraints, architecture restrictions, Multi-Arch,
versioned Provides or build profiles. A clause with no candidate in this
component may be satisfied by Debian base repositories or another Proxmox
component. Do not use this graph as a final package lock or build DAG.

Added offline tests for relationship parsing (including `>=` and `<<`
version operators, architecture qualifiers and build profiles), malformed
groups, virtual Provides expansion, source-map propagation into closure nodes,
missing seed packages, and Markdown output. Exact-head CI verification for
this addition is pending; the preceding exact-head run
[47485752433](https://github.com/HelaFaye/Carbide/actions/runs/47485752433)
passed on `eb981f8f2a66639faadd28d4ee75e62bbb945486` before the dependency
closure changes.

No signed Proxmox index snapshot was downloaded in this session. No upstream
source repositories were cloned, and no Proxmox .deb package or Trixie image
was built.


Exact-head Carbide CI
[47486602343](https://github.com/HelaFaye/Carbide/actions/runs/47486602343)
passed on the current PR head
`68dbec82bda1ff08ddb2bf45bd6d17bbb61822d0`. The run passed the Go race
suite, static analysis, Studio credential and systemd provisioning tests,
source-pin policy, both Proxmox clone-tool tests and dry run, all Proxmox
package-index/source-map/dependency-closure tests, the CLI help smoke test,
pinned/external MI50 adapter tests, and the static ARM64 gateway cross-build.
This verifies the offline parser, manifest and renderer logic; the signed
online repository retrieval/signature path has not been run here because no
local Proxmox keyring or network-enabled workstation output is available in
this execution environment.


## 2026-12-04 — exact-head validation of Proxmox package closure

The Proxmox package inventory/dependency-closure implementation passed the
full Carbide PR CI workflow on exact branch head
`42ab3e456b7907699835a3da77be56cde564e540`:
[GitHub Actions run 47486792519](https://github.com/HelaFaye/Carbide/actions/runs/47486792519).

All steps passed:
- Go unit and race tests, plus `go vet`;
- OmniCortex linked-host credential tests;
- systemd identity/filesystem layout tests;
- release-driven source-pin policy tests;
- Proxmox clone inventory unit tests and dry-run CLI;
- Proxmox signed-index inventory/parser tests and CLI-help smoke test;
- pinned/standalone MI50 image adapter tests;
- static Linux ARM64 gateway cross-build.

The workflow's success validates the offline parser, clone-plan behavior and
ARM64 gateway artifact. It does not attest to a live Proxmox InRelease
signature/index fetch, any Proxmox source clone, a PVE .deb build, Trixie image
assembly, or physical Orange Pi/MI50 runtime qualification.

Current PR #1 remains open and draft, with mergeable=true. Exact head and PR
head both match the CI-tested SHA above. The 35-source clone workspace and
signed package inventory are still discovery/provenance tooling; the source
version pins, APT-resolved install/build graph, and package builds remain open.


## 2026-12-04 — authenticated live Trixie package snapshot and version reconciliation

Added a separate workflow, `.github/workflows/proxmox-source-snapshot.yml`, so
live archive retrieval does not make routine unit/compile CI nondeterministic.
The first run exposed a metadata-validation bug: the signed Release had
`Suite: stable` with `Codename: trixie`, but the validator treated Suite as
the codename. The inventory code now validates the explicit codename and
accepts the expected `stable` alias; regression tests cover both the valid
alias and wrong/missing codename cases.

Live snapshot workflow
[47487470891](https://github.com/HelaFaye/Carbide/actions/runs/47487470891)
passed. The workflow fetched the official Proxmox Trixie archive keyring and
checked its published SHA-256
`136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45` and
Trixie signing-key fingerprint
`24B30F06ECC1836A4E5EFECBA7BCD1420BFE778E`. It verified the InRelease
signature, then verified the compressed ARM64 Packages index size and SHA-256
against the signed Release metadata, and retained the complete snapshot
artifact (ID `15918946856`).

Snapshot:
- Release date: `Fri, 04 Dec 2026 01:29:30 +0000`
- Repository: `https://download.proxmox.com/debian/pve/dists/trixie`
- Suite/codename: `stable / trixie`
- Component/architecture: `pve-no-subscription / arm64`
- InRelease SHA-256: `435359365fb8eb22d94226c1d30157ab93a0ddc5b546554994eb35aed561e3a9`
- Packages.gz SHA-256: `152d478ad657dbef9eb9b61bc6764c513800681768f5eec09fe57747e9bbf667`
- Binary package records: `799`
- Source package/version pairs: `290`
- Unique source-package names: `80`
- Conservative component closure: `324` binary package/version nodes

Debian version ordering over the authenticated index shows that the PVE 9.2-only
target description was stale: highest source versions include
`pve-manager 9.3.1`, `proxmox-ve 9.3.0`, and `pve-docs 9.3.1`. This does
not approve PVE 9.3 as the final production set: this is the public
no-subscription/testing component, and the current closure is still an
over-approximation rather than an APT solver result.

The source map now has 33 mappings; 31 have:
- the highest source version present in the signed index;
- an exact immutable Git commit identified by changelog history;
- the exact `debian/changelog` path and first line fetched from that commit.

All 31 commit paths were checked against the expected package source name and
version. Added missing mappings for `qemu-server`, `spiceterm`, and
`vncterm`. The two Git-service-only cases still needing exact commit checks
are `novnc-pve 1.7.0-3` and
`proxmox-mini-journalreader 1.7`. The other 47 source names are not
automatically Proxmox source-clone gaps; many are Debian base, kernel,
firmware, toolchain, or optional package sources, and the actual APT-selected
profile must determine which are required.

The `pve-xtermjs` mirror head now shows xterm.js `6.0.0-4`, but the signed
index's highest `pve-xtermjs` version is `6.0.0-3`. The map records the
exact `6.0.0-3` changelog commit rather than blindly pinning the later mirror
head. `proxmox-termproxy 2.1.0` was independently matched to its
`termproxy/debian/changelog` version commit. The clone helper's layout
metadata is aligned with these signed-index versions.

Updated the package map validator to reject incomplete version evidence,
unsafe changelog paths and changelog lines that do not match the source name
and version. Tests now assert the additional source mappings and malformed
reconciliation evidence.

The standard Carbide CI run
[47487475797](https://github.com/HelaFaye/Carbide/actions/runs/47487475797)
passed all 14 substantive steps on commit
`3c09556d50036a563f54b7e04dc3e55ae27c8be3`, including inventory tests,
clone tests and ARM64 cross-build. That run predates the subsequent source-map
metadata validator, three map additions and documentation updates; exact-head
CI for the current branch must be checked before treating those newest changes
as validated.

No local source repositories were cloned, no full source diff/tag review or
APT solver run has been completed, and no Proxmox .deb package, Trixie image
or Orange Pi/MI50 hardware qualification has been performed.


## 2026-12-05 — APT-resolved ARM64 profile and source-workspace expansion

The live Proxmox snapshot workflow now does more than the signed binary-to-source
inventory. It uses a private APT state/cache with APT architecture fixed to
arm64 and no installed-package status, configures the authenticated Proxmox
Trixie no-subscription component plus Debian Trixie main/contrib/
non-free-firmware, Trixie updates and Trixie security, and simulates two
install profiles for the roots pve-manager, pve-container and qemu-server:
- no Recommends, with no removals;
- normal Recommends, with no removals.

Successful APT run:
[47489445120](https://github.com/HelaFaye/Carbide/actions/runs/47489445120).
The first retained APT result selected 531 binaries in the no-Recommends plan
(89 from the Proxmox repository) and 836 in the default-Recommends plan
(124 from Proxmox). The default-Recommends plan pulls the Proxmox host-kernel
family. Since the target image must retain the Armbian kernel, the
no-Recommends profile is the current candidate; the default-Recommends plan
is retained as a warning/reference and must not be applied unchanged.

The solver selects 52 distinct Proxmox Source names in the no-Recommends plan.
The current source map has 40 entries, 37 exact source-version/changelog-commit
matches overall. For the selected 52:
- 37 now have a map entry;
- 34 have exact immutable changelog-version commit evidence;
- three Git-service sources still need exact commit verification:
  novnc-pve 1.7.0-3, proxmox-mini-journalreader 1.7, and
  rust-proxmox-backup 4.2.14-1;
- 15 selected source names are still unmapped and must be classified through
  Debian packaging/Vcs evidence before deciding to source-build or consume
  signed binaries.

The map was expanded with exact version/commit evidence for Ceph
20.2.4-pve4, Corosync 3.2.0-pve1, Kronosnet 1.36-pve1,
libproxmox-rs-perl 0.4.4, libpve-rs-perl 0.16.8, and
proxmox-firewall-data 0.1. The two Perl/Rust packages live in the same
proxmox-perl-rs monorepo under common/pkg/ and pve-rs/ respectively. The
official Vcs-Git URLs for Corosync, Kronosnet and proxmox-perl-rs are now
recorded in the source map.

The local clone plan has expanded from 35 to 39 repositories: 32 GitHub
repositories and seven canonical Proxmox Git-service repositories. New
official Git-service clone candidates are corosync-pve, kronosnet,
proxmox-perl-rs and proxmox-backup. The last replaces the stale public
proxmox/proxmox-backup GitHub mirror; its exact Trixie changelog commit remains
pending until the canonical Git-service clone is inspected. The clone helper
now records the two nested proxmox-perl-rs package layouts, and tests assert
the additional URLs, inventory size and manifest layout records.

The APT workflow's push paths now include the source-map JSON and inventory
script, so changes to the source mapping trigger a fresh signed snapshot and
APT solve. The first successful APT artifact predates the latest map
expansion; its mapping counts must not be reused as current. A newer exact-map
artifact is required and is being checked against the current branch head.

No Proxmox source workspace has been cloned in this environment, no PVE .deb
has been built, and no Trixie image or Orange Pi/MI50 hardware qualification
has been performed. The 37 changelog commit matches remain source-version
evidence, not approved immutable build pins: full source-diff review, tag
review, build-system guidance and source Build-Depends solves remain open.


## 2026-12-05 — final 49-source reconciliation and APT/tag audit

The authenticated Trixie snapshot remains the discovery baseline. It verified
the official Proxmox archive keyring, InRelease signature and ARM64 Packages.gz
size/digest. The Release identifies `Codename: trixie` under the moving
`Suite: stable` alias. It contains 799 binary records, 290 source/version
pairs and 80 Source names. The package index includes `pve-manager 9.3.1`
and `proxmox-ve 9.3.0`; the old PVE 9.2-only target description is stale.

The source map contains **49 Debian Source-to-upstream mappings**, all with
exact immutable commits whose first Debian changelog line matches the signed
index source name/version. The 49 commits include the three canonical
Git-service-only source matches:
- `novnc-pve 1.7.0-3`: `25ef2ee4a26e6aa2c1c91e7b644c7297cc17894a`;
- `proxmox-mini-journalreader 1.7`:
  `a5dca1a3044226df598b24aaec73f3fc707f4302`;
- `rust-proxmox-backup 4.2.14-1`:
  `b6aa2aa4f45c9bc5aa25b5239604e258bf0ab4cb`.

The selected-source probe found nine more exact source-version/changelog
matches and added their canonical origins to the map and clone plan:
`apparmor`, `fonts-font-logos`, `ifupdown2`, `libjs-extjs`,
`libjs-qrcodejs`, `libproxmox-acme`, `librados2-perl`, `lxcfs`,
and `smartmontools`. AppArmor's matching commit has the exact tag
`proxmox/4.1.1-pmx1`. Three changelog distribution labels differ from
Trixie despite exact signed-index package name/version matches: AppArmor
reports `unstable`, fonts-font-logos reports `bookworm`, and qrcodejs
reports `stable`. Preserve these caveats for source compatibility review.

The final 49-entry snapshot/tag/probe workflow
[47492933490](https://github.com/HelaFaye/Carbide/actions/runs/47492933490)
passed every stage. Its retained artifact is
`proxmox-trixie-arm64-source-inventory` (artifact ID `15921676782`,
SHA-256 `4efc804fb3e0d5159ac7354c8fbfa59981525eb586a0119d389d55ea8aa7bc95`).
The artifact's APT source-map SHA-256 is
`36d0b915fe37321b0f550908055b46b84953a8627309587c4b41f3e84d16811f`.

APT simulated the ARM64 installation of `pve-manager`, `pve-container`
and `qemu-server` against Debian Trixie main/contrib/non-free-firmware,
updates/security, and the authenticated Proxmox no-subscription component:
- no Recommends: 531 binaries, 89 from Proxmox, 52 distinct Proxmox Source
  names; 46 mapped and all 46 exact-version matched, six unresolved, and
  zero mapped source-version mismatches;
- normal Recommends: 836 binaries, 124 from Proxmox, 71 Proxmox Source names;
  this profile pulls the Proxmox host-kernel family.

Because Carbide retains the Armbian kernel, keep the no-Recommends simulation
as the install-profile candidate; do not apply the normal-Recommends plan
unchanged. The simulations do not install packages or resolve source
Build-Depends. The conservative 324-node closure remains an over-approximation,
not the APT-selected install plan or a source build DAG.

The complete tag audit checked all 49 mapped source commits across 46 unique
Git remotes. All lookups completed without error. **One exact tag match** was
found: AppArmor `proxmox/4.1.1-pmx1`. The other 48 commits have no tag
resolving exactly to the selected changelog-version commit. The Proxmox Backup
remote advertised 77 tag refs, none pointing at its `4.2.14-1` commit.
This result does not establish that those commits lack tagged ancestors or
that their repositories contain no other releases; ancestry review remains
required.

Six Source names selected by the no-Recommends APT plan remain unresolved:
`libcrypt-openssl-rsa-perl`, `libtpms`, `lvm2`,
`proxmox-enterprise-support-keyring`, `rrdtool`, and `swtpm`.
The candidate probe did not find three proposed Proxmox Git-service origins;
two third-party candidate repositories were reachable without an exact
package changelog match, and the LVM candidate likewise did not contain the
exact signed package changelog. Determine their Debian Vcs, package history,
provenance and license before choosing source builds versus signed binaries.
Do not invent repository URLs or assume all six are PVE-owned.

The clone helper now plans **50 unique upstream checkouts**: 32 GitHub
repositories and 18 canonical Proxmox Git-service repositories, including
`proxmox-biome` and `proxmox-wasm-builder` for dashboard build tooling. No local
source workspace has been cloned in this environment. No source diff/ancestry
review has approved the 49 commit candidates as build pins, no source
Build-Depends graph has been resolved, no PVE .deb package has been built, and
no Trixie image or Orange Pi/MI50 hardware qualification has been completed.


## 2026-12-05 — source-only Proxmox build plan

- Starting exact-head: `7d5bb1a6efa5ead7f21a1ccedfe3a28990333708`; both exact-head workflows passed: Carbide CI [47493766817](https://github.com/HelaFaye/Carbide/actions/runs/47493766817) and Proxmox snapshot [47493761886](https://github.com/HelaFaye/Carbide/actions/runs/47493761886).
- Confirmed package policy: all Proxmox Source packages selected by the Trixie ARM64 no-Recommends APT plan are to be built from source. Prebuilt Proxmox `.deb` files are not a fallback. Authenticated Debian Trixie binary packages remain acceptable for non-Proxmox build/runtime dependencies.
- Verified from the latest retained APT artifact: 531 selected binaries total, 89 from Proxmox, 52 selected Proxmox Source package/version pairs; 46 have exact version/changelog commit mappings, and six source origins remain unresolved.
- Added `scripts/plan-proxmox-source-builds.py`. It ties the APT-selected Proxmox source set to the authenticated InRelease inventory and source-map SHA-256, rejects mismatched source versions, records exact mapped source commits, and leaves unresolved sources as blockers rather than selecting binaries.
- Added `tests/test_plan_proxmox_source_builds.py` covering source selection, no-binary-fallback policy, unsigned-inventory rejection, source-map digest drift and selected-version mismatches.
- Integrated the planner into the snapshot workflow artifact and root CI test suite. The planner output is an inventory/provenance plan, not a source build result.
- Corrected the source clone manifest's stale count/selection note: it now describes 32 GitHub plus 18 canonical Proxmox Git-service candidates (50 total); `proxmox-backup` is no longer incorrectly listed as pending clone.
- Updated `docs/PROXMOX-SOURCES.md` with the source-build requirement and latest unresolved-source probe evidence. Six sources remain blocked: `libcrypt-openssl-rsa-perl`, `libtpms`, `lvm2`, `proxmox-enterprise-support-keyring`, `rrdtool`, and `swtpm`.

No Proxmox package has been built from source yet. No source checkout workspace has been cloned in this environment, no full source diff/license/ancestry audit is complete, no Build-Depends graph or source-build DAG exists, no ARM64 `.deb` has been produced, and no Trixie rootfs or physical board/GPU qualification has been completed. The next task is provenance resolution and exact-commit packaging review, then isolated Trixie Build-Depends resolution and staged ARM64 builds.


## 2026-12-05 — source provenance and Build-Depends tooling

- Exact-head Carbide CI [47513313680](https://github.com/HelaFaye/Carbide/actions/runs/47513313680) passed on code head `5b3729a561217a2410474dfd7be8c3ef4ed1b949`. This includes all new source-plan, binary-provenance, embedded SOURCE-hint and exact-revision Build-Depends inventory tests, existing gateway/systemd/source-pin/image-adapter tests, and the ARM64 gateway cross-build.
- Proxmox snapshot workflow [47513108788](https://github.com/HelaFaye/Carbide/actions/runs/47513108788) passed. Artifact `15930270437`, SHA-256 `261d8e59a6c7266ed7c2179281206d32e17ccaca89604a1dcfe16aeded6adf3f`, retains the signed InRelease/Packages index, APT resolution, source-only plan and source provenance artifacts.
- The plan covers 52 selected Proxmox Source package/version entries and 89 Proxmox binary outputs. Forty-six mapped source entries have exact changelog-version commits across 44 upstream repositories; six still lack accepted exact source revisions.
- The six selected sources' 15 binary artifacts were downloaded only as provenance evidence after matching their signed ARM64 Packages-index filename, exact size and SHA-256. Their documentation was extracted only; none was installed or used as a source input. One binary included a SOURCE pointer for `proxmox-enterprise-support-keyring 1.1` at commit `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`, but both git:// and HTTPS access failed. It remains unresolved.
- Confirmed PVE-specific changes from the authenticated binary changelogs for libcrypt/OpenSSL PSS padding, libtpms security/correctness backports, LVM thin-provisioning build dependency, RRDtool socket permissions/Breaks, and swtpm live-migration state handoff. These deltas must be reproduced in source builds.
- Added `scripts/verify-proxmox-source-hints.py` and offline tests. It validates a package SOURCE hint only after the canonical remote, full commit SHA, and Debian changelog source/version all match; it did not promote the inaccessible keyring source.
- Added `scripts/inventory-proxmox-build-depends.py` and tests. With an external full-history clone workspace, it reads exact selected commits without modifying them, verifies origin/cleanliness/commit/changelog/Source identity, and records Build-Depends fields, parsed alternatives, preliminary selected-PVE-source edges, metadata hashes/previews and submodule gitlinks. It does not solve APT Build-Depends or build packages.
- Manually checked 22 exact-revision `debian/control` files. The results show build-only PVE dependencies, substantial Rust/wasm crates, docs generators, EDK2 cross-compilers and differing source conventions; the actual full source build DAG must be solved separately.
- Updated `docs/PROXMOX-SOURCES.md`, `docs/PLAN.md` and `docs/HANDOFF.md` with the latest provenance result, unresolved keyring blocker, exact-revision Build-Depends inventory procedure and ordered next steps.

**Build status is unchanged: no Proxmox package has been built from source.** The external workspace has not been cloned in this environment, only 22 of 52 package controls have been manually inspected so far, the machine-generated full Build-Depends inventory has not been run against the 48 clones, no source-build DAG exists, no ARM64 .deb has been emitted, and no Trixie image or physical hardware test has been completed.


## 2026-12-05 — Proxmox dashboard build scope and artifact gates

- Inspected the exact selected source commits for `pve-manager 9.3.1`, `proxmox-widget-toolkit 5.2.23`, `pve-docs 9.3.1`, `proxmox-i18n 3.12.1`, `pve-yew-mobile-gui 0.8.0`, `pve-xtermjs 6.0.0-3`, and their static frontend/console packages.
- Confirmed the classic UI build chain from exact upstream Makefiles: widget toolkit builds `proxmoxlib.js`/minified JS and theme/style assets; pve-docs produces `pve-doc-generator` and `/usr/bin/asciidoc-pve`; pve-manager uses both to generate `OnlineHelpInfo.js` and `pvemanagerlib.js` in `www/manager6` during `make install`.
- Confirmed `pve-manager/www/Makefile all` is empty, so a no-op `make -C www all` is not evidence of compilation. The packaged `pve-manager` .deb must contain `/usr/share/pve-manager/js/pvemanagerlib.js`.
- Confirmed the mobile web UI is separate: its exact Makefile invokes `proxmox-wasm-builder`, esbuild and rust-grass to produce the JS bundle, WASM binary and CSS files. Its Rust/wasm Build-Depends graph extends beyond the runtime-selected 52 source packages.
- Added `config/proxmox-dashboard-build-plan.json`: classic dashboard, browser-console backend and mobile PWA targets; exact source revisions/versions; dependency order; nine pinned `proxmox-i18n` submodule gitlinks; expected output .deb names/versions/architectures; and required generated assets.
- Added `scripts/audit-proxmox-dashboard-debs.py` to check built artifact package metadata, required assets, file sizes and SHA-256 without installing or trusting upstream prebuilt Proxmox binaries.
- Added `tests/test_proxmox_dashboard_build_plan.py` for source-map pin consistency, dashboard dependency ordering, mobile WASM outputs, console backend separation, fallback prohibition and artifact auditor logic.
- Added the dashboard tests and CLI help smoke check to Carbide CI.
- Updated `scripts/clone-proxmox-sources.py` to clone full-history root repositories only and record branch-tip gitlink SHAs/declared URLs without fetching submodules from a moving default branch. `scripts/prepare-proxmox-build-worktrees.py` now initializes and verifies recursive submodules at each selected package-version commit. Its fixture tests prove exact pinned gitlinks are populated in the detached worktree while the inspection clone remains untouched.

**No Proxmox dashboard or mobile UI package has been compiled yet.** The package-content auditor has not been run against source-built artifacts because none exist. The actual 52-source clone/build graph, full source review, extra mobile Rust/wasm crate closure, source-built ARM64 .deb set, local APT repo, and image assembly remain open.


## 2026-12-05 — exact source-version build worktree preparation

- Added `scripts/prepare-proxmox-build-worktrees.py`. It prepares a detached linked Git worktree for each mapped source package/version at its exact changelog-version commit, validates the source origin, selected changelog line, Debian Source field and package subdirectory, and initializes/verifies that commit's recursive submodule gitlinks.
- The preparation tool refuses dirty inspection clones, absent commits, wrong origins, changed build worktrees, non-worktree destination directories and mismatched/conflicted/dirty submodules. It does not check out or reset the source inspection clones; failed worktrees remain present for inspection.
- Added `tests/test_prepare_proxmox_build_worktrees.py` covering exact detached revisions, untouched source clone HEAD, selected-commit submodule initialization, rejection of unrelated existing destination clones and bad origins.
- Added the worktree-preparation test and CLI smoke check to Carbide CI.
- Updated the source procedure to distinguish full-history inspection clones from exact-version build worktrees. This matters for `proxmox-i18n` (nine gitlinks) and `pve-qemu` (nested QEMU): submodules at a default branch commit must not be used to build an older signed package source version.

This tool is implemented and CI coverage is pending. It has not been run against the real 48-repository source workspace because that external workspace does not exist in this environment. No Proxmox source package or dashboard package has been compiled.


## 2026-12-05 — dashboard build-only package boundary

Reviewed the exact pinned upstream Debian controls before finalizing the
classic-dashboard install set:

- `proxmox-widget-toolkit-dev` is described upstream as development utilities
  and is a Build-Depends of `pve-docs`; the runtime dashboard uses
  `proxmox-widget-toolkit`. The dev package remains a source-built output for
  the isolated build environment but is not installed into the target image.
- `pve-doc-generator` is a build helper. `pve-manager` uses
  `/usr/bin/asciidoc-pve` while generating `OnlineHelpInfo.js` during its
  package install phase; the generated JavaScript is shipped in the
  `pve-manager` package. The generator is therefore not a target runtime
  dependency and is not installed by default.
- Confirmed these facts against exact source revisions:
  `proxmox-widget-toolkit` `9aa9f1f9d0541dd4aafe0196e3beeaafb30ff037`,
  `pve-docs` `fd588bc4d0273d6b1ea387254c6522acac433e11`, and
  `pve-manager` `4cbab754a7da645d3da52ceb5f5276f03d38a126`.

Updated `config/proxmox-dashboard-build-plan.json` to set
`image_install: false` for both build helpers and record why. Updated
`tests/test_proxmox_dashboard_build_plan.py` to enforce that the development
and docs-generator packages stay out of the runtime image while the actual
widget toolkit, docs and manager packages remain installable. Updated the
integration plan with the corrected boundary and next gate.

The mobile build still has two explicit Proxmox-owned build-tool blockers:
`proxmox-biome` and `proxmox-wasm-builder`. Their binary versions seen in the
devel index are discovery evidence only; exact signed source-version,
changelog commit and Build-Depends closure must be verified before they can
enter the immutable build plan. The current source snapshot workflow now
attempts this provenance resolution without downloading or installing their
binary packages.

No Proxmox or dashboard .deb was built. The latest exact-head Carbide CI
workflow was running when this update was made; verify its final result before
claiming the new assertions passed. The authenticated snapshot/source audit
and source-build readiness remain distinct from an actual ARM64 package build.


### Dashboard artifact gate refinement — PVE documentation API viewer

A second exact-source inspection refined the build/runtime boundary. The
pinned `pve-docs` Makefile lists
`/usr/share/javascript/proxmox-widget-toolkit-dev/APIViewer.js` as an input to
the generated `api-viewer/apidoc.js`, then installs only the generated
`api-viewer/index.html` and `api-viewer/apidoc.js` into the docs package.
Thus `proxmox-widget-toolkit-dev` is correctly a build-only input: its needed
JavaScript is bundled into `pve-docs`, and the development package itself is
not needed at runtime.

The dashboard artifact plan now requires both
`usr/share/pve-docs/api-viewer/index.html` and
`usr/share/pve-docs/api-viewer/apidoc.js` in the built `pve-docs` package.
The dashboard plan tests enforce these payload checks in addition to keeping
`proxmox-widget-toolkit-dev` and `pve-doc-generator` out of the runtime image.
This prevents the runtime package list from being reduced at the cost of
silently omitting the API viewer.

The prior exact-head CI run `47517054814` was cancelled after subsequent
branch updates; it does not validate the corrected artifact checks. No local
test execution was possible because the execution container could not resolve
`github.com`. A fresh exact-head CI run is still required.


## 2026-12-05 — dashboard recipes and signed build-tool source discovery

- Updated `config/proxmox-dashboard-build-plan.json` with exact source Makefile commands and output packages for toolkit, docs generator, manager, i18n, xterm.js, termproxy, mobile Yew, SPICE and VNC builds. The recipe is not invented for `novnc-pve`, `libjs-extjs`, `libjs-qrcodejs`, or `fonts-font-logos`; those remain `requires-exact-worktree-audit`.
- Recorded the extra packages emitted by `pve-docs` and `proxmox-i18n`. The artifact audit checks those outputs and marks the non-PVE product translations and `pve-docs-mediawiki` as `image_install: false`.
- Added `proxmox-biome` and `proxmox-wasm-builder` to the root clone candidate set, raising it to 50 roots (32 GitHub + 18 canonical Proxmox Git-service). Both are build-only source inputs, not part of the 52 runtime-selected Source set.
- Added `scripts/inventory-proxmox-build-tool-sources.py` and offline tests. It selects only versions whose APT policy candidate is from the Proxmox devel origin, takes source package/version from the signed binary `Source` field, verifies the canonical clone origin and exact Debian changelog-version commit, and records source Build-Depends plus APT index-file SHA-256s. It produces a source-build-plan fragment for detached worktree preparation. It does not download/install .debs.
- Updated the snapshot workflow with a separate signed Proxmox devel Trixie APT configuration using the signed binary `deb` index only; the devel repository does not publish a `Sources` index. It does not alter the existing PVE no-subscription runtime solve or install devel packages. APT update or source clone failures are preserved as blocker entries and the tool-source report is retained.
- Added CI for build-tool inventory unit tests and CLI smoke test, plus focused source clone CLI dry-run for the two tool repositories.

**Not yet done:** latest head CI/snapshot still needs verification. The two build-only tools have no approved source pins until the signed devel index resolver finds their exact source revisions. No build-tool, server, classic dashboard, or mobile dashboard package has been compiled. No target rootfs has been composed.


### Shared Biome build-tool dependency mapped to classic dashboard

The exact `proxmox-widget-toolkit` and `pve-manager` Debian controls both
list `proxmox-biome` in Build-Depends. The dashboard plan previously
identified Biome as a mobile build-tool blocker but did not explicitly attach
it to the classic target. Added a classic-dashboard
`build_tool_source_dependencies` entry identifying both consumers and
requiring the same exact signed devel source/changelog pin. The regression
test now enforces that dependency relationship and its unresolved status.

This is build-only: build the Proxmox-owned Biome source package from the
verified revision in the isolated build root. Do not install its Proxmox devel
binary package in the target image or use it as a build input. Ordinary Debian
build tools remain eligible for authenticated Debian binary dependencies.


### Exact-head CI finding and test correction — 2026-12-05

Carbide CI run [47517281101](https://github.com/HelaFaye/Carbide/actions/runs/47517281101)
ran on code head `71ae062db87a7c6b0182e8b1c403f772e19aa6c2`. The Go race
suite, static analysis, OmniCortex linked-host tests, systemd provisioning
tests, source-pin tests and dashboard build-tool source inventory tests passed.
The dashboard plan/auditor test step then failed with a `KeyError:
'pve-yew-mobile-gui'`: the recipe test constructed its source lookup from the
classic dashboard target, then incorrectly attempted to read the mobile
frontend source from that classic-only dictionary. The plan correctly keeps
the mobile PWA in its own `mobile_web_ui` target.

Fixed `tests/test_proxmox_dashboard_build_plan.py` to build a separate source
lookup from `targets.mobile_web_ui.source_packages` before asserting the
mobile Makefile recipe. This is a test-target selection correction; no package
plan pin, build recipe or runtime package was changed. Fix commit:
`04653c600816a20b01712b19e00daafbca7ba07b`.

The failed run skipped the later CLI smoke, source-worktree, Build-Depends,
source provenance, clone and ARM64 cross-build steps because the dashboard
unit test failed under the workflow's fail-fast sequence. A fresh exact-head
run on the fix commit is required to verify those remaining steps. No Proxmox
package or dashboard artifact has been built.


### Snapshot APT isolation correction — 2026-12-05

The dashboard-test repair was followed by two branch updates while CI was
running. Run `47517410270` on the test-fix head was cancelled after a newer
workflow change arrived; the subsequent run `47517436664` on
`afb54c4fdd628da6824b63e1e42a298c346d78d2` was also cancelled when the
snapshot workflow was corrected.

Reviewed the new workflow commit and found its APT sourceparts isolation was
wired to the wrong step variable: the runtime package-index step referenced
`tools_root`, which is local to the later dashboard-tool step. This could
expand to `/sourceparts` and fail or use the wrong APT config. Corrected
`.github/workflows/proxmox-source-snapshot.yml` so the runtime package index
uses a created `$apt_root/sourceparts` directory and the dashboard devel
index uses its own created `$tools_root/sourceparts` directory. Each APT
configuration is now isolated within its own step-specific workspace.

The dashboard recipe test fix remains in commit
`04653c600816a20b01712b19e00daafbca7ba07b`; the APT workflow isolation fix
is `59a2d4aafa4d60a65dd8a96256de0d6ea8699948`. Neither has a completed
exact-head CI result yet. No Proxmox/dashboard package has been built.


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


## 2026-12-05 — standalone-first deployment and RK3588 accelerator research

Feature branch: `feat/arm64-platform-image-build`.
Parent head before this documentation commit: `e129a47b6ffda88b73a540ff25f8f680090dfe9d`.

Pinned gitlinks unchanged:
- MI50 platform: `5e3a328d34dfed43a975381967cc2d2a59d57e16`.
- OmniCortex: `c310dbcb5194d4208024ae04e85b53da75ee555b`.

**Deployment decision:** standalone is the default complete product. Studio,
control plane, local worker, gateway and selected engines run on one machine;
the browser may be on that same machine. Another client/controller machine is
optional. Proxmox is an optional topology for mixing/isolation of multiple
GPU/NPU devices on one physical host. Control/Studio stays outside execution
guests but may run in a separate management guest on the same PVE host or on
another machine. PVE host/dashboard packages are not standalone dependencies.

The current `carbide-studio.service` is restricted
(`--no-jit --no-jobs --max-workers=1`) and is not the final full-featured
standalone service profile. Preserve model management, evaluation, tracing,
orchestration and job capabilities with isolated workers, authorization and
sandboxing.

### RK3588 NPU/Mali source findings

- Rockchip `airockchip/rknn-llm` commit
  `f7390530443bf84f0394255a449d7cbe81e69d1c`, release v1.3.1: model
  conversion on a build workstation into target `.rkllm` files; board runtime
  uses Rockchip's C/C++ API. Vendor docs list RK3588 support and publish small
  model results. Example vendor data: Qwen3 0.6B W8A8 32.91 tok/s and Qwen2.5
  1.5B W8A8 16.69 tok/s under maximum CPU/NPU frequencies, sequence 128,
  64 new tokens. Not our measurements.
- `Mojo24x7/rk-llama.cpp` branch `rknpu2-current` inspected at
  `712f4de2de8e75f0ce2193779144bee1a4e35447`: community current-upstream
  llama.cpp fork with RKNPU2 backend and vendored runtime. Its ROCK 5B+ bench
  says selected matmul ops execute on NPU, with other operations on CPU.
  Candidate only; complete diff, build, runtime, operator coverage, source
  provenance and license audit required before pinning.
- Its root `AGENTS.md` prohibits autonomous contributions/PRs. No code,
  commit or PR was made to that upstream.
- The community branch's earlier Mali OpenCL LLM enablement measured 22-32x
  slower than CPU on its test board and was not carried forward. This is not
  evidence against Mali graphics/display use; it is a reason not to schedule
  LLM compute there without our own measured benefit.

Architecture target: MI50 HIP, RK3588 RKNPU/RKLLM, Mali graphics/optional
benchmarked compute and CPU are separate backends. No unified memory or
transparent model-format conversion/offload is assumed. Routing must report
full acceleration, partial offload or CPU fallback.

No RKLLM/RKNPU2 runtime was built or tested; no NPU device node/ABI has been
validated on our target; no Mali compute experiment, Orange Pi boot, MI50 HIP
run or physical mixed-device qualification is claimed. No Proxmox source
package/dashboard artifact has yet been produced.



## 2026-12-05 — dashboard source packages are part of the complete build plan

The dashboard build manifest is now converted into its own exact-source fragment by `scripts/plan-proxmox-dashboard-sources.py`. It checks every dashboard source version, repository, commit and package subdirectory against `config/proxmox-source-repository-map.json` and associates every expected binary output with the source package that emits it. A missing or mismatched source-map record remains a blocker.

The final merger (`scripts/merge-proxmox-source-build-plans.py`) now takes **three** inputs:
1. the signed PVE no-Recommends runtime source plan;
2. the dashboard source fragment covering classic ExtJS, browser consoles, translations, and mobile Yew/WASM;
3. the separately resolved Proxmox-owned build-tool fragment for `proxmox-biome` and `proxmox-wasm-builder`.

It deduplicates identical source package/version and binary package/version/architecture records, preserves all plan memberships, carries dashboard build recipes/target labels, and fails on conflicting exact source revisions or output metadata. The snapshot workflow runs this sequence and retains `proxmox-complete-source-build-plan.json`. Use this complete plan for detached package worktrees and the full Build-Depends inventory; do not prepare only the 52 runtime sources.

## 2026-12-05 — PVE dashboard destination gate and exact-head CI

The dashboard build manifest/auditor now enforces an explicit deployment
destination. Every target is marked `proxmox_ve_host`; the plan requires
installation on the PVE host and rejects inclusion in either the standalone
Carbide image or Proxmox worker images. The auditor emits this destination in
its target report. Regression tests verify the policy and reject a standalone
image inversion.

The first exact-head run on the new policy exposed a test-fixture omission:
the synthetic artifact-auditor target did not set its destination. The
production plan/auditor checks were valid; the fixture was corrected to
include `deployment_target=proxmox_ve_host`.

Exact-head Carbide CI
[47518894782](https://github.com/HelaFaye/Carbide/actions/runs/47518894782)
passed on `d1171936e912d0b837e523e8387315677b37b4d5`. It passed the Go race
suite, `go vet`, linked-host credential tests, systemd identity/filesystem
tests, dashboard source-plan generation and merge, dashboard plan/artifact
audit tests, source inventory/worktree/Build-Depends/provenance tests, CLI
smoke checks and static ARM64 gateway cross-build.

The optional Proxmox source snapshot
[47518750690](https://github.com/HelaFaye/Carbide/actions/runs/47518750690)
was still in progress on previous code head
`d9e642fc7aa1acd071613ddd30070081931f39ac`. Its status/artifact must be
checked separately; it is not the same as the PR CI run.

No package build has occurred: no PVE .deb, PVE dashboard package, mobile
WASM bundle, signed local APT repository, complete standalone image or
Proxmox worker/controller image exists from this work. No RK3588 NPU/Mali
runtime, physical MI50 HIP, model correctness, performance, power or thermal
qualification is claimed. Source pins remain unchanged.

## 2026-12-05 — initial Proxmox management API client

The management integration has started as a separate read-only Go package at
server/proxmox, not as routes in the inference gateway. It supports PVE
version, node, QEMU guest, LXC guest and node-storage inventory. The client
requires HTTPS with certificate validation, a dedicated PVE API token ID and
a protected token-secret file; it rejects redirects, symlinked or permissive
credential files, non-JSON responses and oversized responses. Its API surface
is GET-only.

Added TLS-fixture tests for the inventory endpoints, token-header isolation,
unsafe configuration rejection, redirect rejection and node-name validation.
The existing server go test ./... and go vet ./... jobs cover this package;
the ARM64 workflow build now also compiles all Go packages.

This is an initial API client only. It has not been tested against a live PVE
host, exact ACLs have not been verified, and it cannot create or manage guests.
No worker provisioning, accelerator mapping, or hardware qualification is
claimed. The full implementation and next gates are documented in
docs/PROXMOX-CONTROL-PLANE.md.


## 2026-12-05 — authenticated dashboard source plan and current-head CI repair

Feature branch: `feat/arm64-platform-image-build`.
Verified branch head for this update: `40b37c5484ba4ec15030fff5f32ea9f44ff0b8a2`.

The Proxmox snapshot workflow [47519312497](https://github.com/HelaFaye/Carbide/actions/runs/47519312497) completed successfully on source-inventory head `ffe5de6c71c15cfbecd4c4e45e69c81b93ce8469`. All 15 substantive steps passed, including authenticated Trixie ARM64 index verification, signed devel-index resolution, runtime source-plan generation, dashboard source-plan generation, and combined-plan merge. Retained artifact `15932890312`, SHA-256 `25cae65138007b69e9503765db53d2d3ca8534e6b1022e9b7057dc5319253e0d`.

The downloaded artifact was inspected. Its combined source plan contains:
- 52 runtime source package/version entries;
- 13 dashboard/console/mobile source entries, all exact-map matched;
- two separate dashboard build-only tool sources;
- 54 deduplicated source package/version entries and 98 binary package records;
- 48 exact source revisions mapped and six unresolved runtime source origins.

The dashboard fragment reports 21 binary outputs, 13 exact source matches and zero dashboard source blockers. The build-only source pins are:
- `proxmox-biome 2.4.6-2`: `82dcf88a737c72a1d71fd196b6beaddbdd6834f0`;
- `rust-proxmox-wasm-builder 0.3.0-2`: `3f9346fbf64866cd4989f131c09959d5c7081d47`.

All dashboard outputs remain explicitly assigned to `proxmox_ve_host`, not the standalone Carbide image or Proxmox worker images.

The new read-only Proxmox API client initially caused exact-head CI [47520147255](https://github.com/HelaFaye/Carbide/actions/runs/47520147255) to fail because production `server/proxmox/client.go` imported `encoding/pem` without using it. Removed that import in commit `8d8e39aa279b2f6bb863c9a6720497ef24e77c6b`; the PEM package remains correctly imported by the test file that creates the TLS fixture certificate.

Exact-head Carbide CI [47520258691](https://github.com/HelaFaye/Carbide/actions/runs/47520258691) passed on branch head `40b37c5484ba4ec15030fff5f32ea9f44ff0b8a2` (PR merge checkout `baaaa74`). Go race tests, `go vet`, service/credential checks, dashboard source-plan and auditor tests, source worktree/Build-Depends/provenance tests, CLI smoke tests, image-adapter tests and ARM64 Linux cross-build all passed.

**Build boundary:** this validates the source-plan and tooling paths only. No Proxmox source package, dashboard .deb, mobile WASM bundle, source-build DAG, signed local APT repository or PVE host image has been produced. The six runtime source origins remain blockers. No browser smoke test or physical PVE/RK3588/MI50 qualification has run.

## 2026-12-05 — read-only Proxmox inventory command

The separate Proxmox management adapter now includes a one-shot inventory command at server/cmd/carbide-proxmox-inventory. It runs outside the PVE host OS, refuses root, reads the PVE token secret from a protected file or systemd credential directory, and emits JSON inventory for version, nodes, QEMU guests, LXC guests and storage. Offline or partially unavailable nodes remain visible with per-node errors. The client and command expose no guest lifecycle, shell, file, console or arbitrary API proxy operations.

Exact-head CI 47520528316 passed on code head 7fe5506ede3fb8d505adf1d9221882e33f527599. This includes Go race tests, go vet, all existing Python/systemd/source-plan tests, and ARM64 Linux cross-builds of both carbide-gateway and carbide-proxmox-inventory, followed by a compile of all Go packages.

The inventory command has not yet been exercised against a live PVE API. Exact ACLs, TLS trust deployment, live response schema, cluster permissions and partial-failure behavior still require validation against a disposable PVE 9.x host. No guest provisioning or accelerator assignment is implemented.


## 2026-12-05 — GitHub connector access and six-source follow-up

Corrected the previous handoff's overly broad statement about GitHub access. The GitHub connector can retrieve public repository metadata, file contents, changelogs, and commit history. The local chat-side shell's DNS/network limitation only prevents a local `git clone`; it does not prevent GitHub inspection. Full-history clones, detached worktrees and builds should run on a connected GitHub Actions/build runner.

Additional direct GitHub checks did not yet resolve the six remaining sources:
- `stefanberger/libtpms` current HEAD `49284ed738df59ef25716a084d57e9d97c4a2702`; upstream changelog starts at `0.10.0`, not `0.10.2+pve1`.
- `stefanberger/swtpm` current HEAD `90bf06667ef5de2446da604c08a8baa93f8824ed`; upstream changelog starts at `0.10.0`, not `0.10.2+pve3`.
- `proxmox/lvm` GitHub mirror has only its 2020 master history; `changelog.Debian` tops out at `2.03.02-pve4`, not `2.03.31-2+pmx1`.
- A third-party `PVforge` workspace contains a custom `0.35-1.1+veforge1` package and points to Debian Salsa Vcs-Git; this is not the selected Proxmox `0.35-1.1` source and was rejected.
- No authoritative GitHub source pin was found for the selected `rrdtool` or `proxmox-enterprise-support-keyring` versions.

Do not promote these candidates. Continue resolving the exact source archives and canonical VCS revisions from authenticated package metadata. Run full-history clone/worktree/build operations on a connected runner rather than treating local shell DNS as a blocker.


## 2026-12-05 — six-source downstream-delta audit

Reviewed the six unresolved runtime entries in the downloaded, authenticated
source snapshot artifact `15932890312`, including the embedded Debian
changelogs and SOURCE metadata. The signed-index package versions and
Proxmox-specific deltas are now recorded in `docs/PROXMOX-SOURCES.md`.

Additional evidence established:

- `libcrypt-openssl-rsa-perl 0.35-1.1`: Debian's exact `0.35-1` source
  tag is `d9ec15377fef057bcd860cfe0d172c8c95350f9b`. The PVE delta is
  explicitly described as PSS padding support, forwarding only explicit
  padding modes, and reverting the broken PKCS#1 v1.5 disable patch. The
  actual Proxmox source delta remains unavailable.
- `lvm2 2.03.31-2+pmx1`: exact Debian base tag
  `b684a064ab893d03220ca180ab1a1fa8dc64434b`. The PVE changelog describes
  a rebuild with an added `thin-provisioning-tools` build dependency so LVM
  selects the `--clear-needs-check-flag` option. The complete downstream
  packaging tree and resulting `lvmconfig` output still need verification.
- `libtpms 0.10.2+pve1`: Debian packaging baseline
  `13220dc515e2e4a1c1e40c5f221f8b118cac83b3`, upstream 0.10.2 import
  `a4a35bdec0d6788cad2f2b83cb99ce4635a967c5`. Identified relevant upstream
  commits for CBC block-size validation, negotiated response-size handling,
  and CVE-2026-6726/-6727; the PVE changelog's complete profile/state
  hardening patch set remains unverified. SignedCompareB is already listed
  in upstream 0.10.0 release history.
- `swtpm 0.10.2+pve3`: Debian packaging baseline
  `183fe90056b1b8c9f7e125028d06d37089435032`. Matching upstream commits
  include state-header length validation
  `dc5f5ee3d8261a4d9814ad5da69164a118822401`, and the handover shutdown
  fix `ae67c413023bd0e1ce427eed6d741df0d36f702f` plus its test
  `2c0800e847b58d1f9b00618f9c456089b1bb6652`. Complete final tree matching
  remains outstanding.
- `rrdtool 1.7.2-4.2+pve5`: Debian's Trixie 1.7.2-4.2 source package is
  available; PVE's changelog documents package-unit, socket, permissions and
  Breaks changes through pve5. Exact Salsa tag and final `debian/` delta
  have not yet been recovered.
- `proxmox-enterprise-support-keyring 1.1`: the package SOURCE file records
  commit `7fd29dcfaa137b2ab927bacd7c6d2407a3f492aa`, but the canonical git
  origin rejects both git and HTTPS retrieval. The source object/tree cannot
  yet be verified.

No source-map entry was promoted. All six remain hard blockers. Existing
exact-head CI validates the tooling but does not prove these sources are
buildable, and no Proxmox source package has been built.

Changed in this turn: `docs/PROXMOX-SOURCES.md` and `docs/PLAN.md`
(the detailed audit and explicit build gate). Focused source-package
builds remain deferred until each source tree or local patch series is
reproducibly established.


## 2026-12-05 — additional TPM patch ancestry

Follow-up upstream issue/commit inspection provides stronger traceability for
two downstream TPM changelog items:

- libtpms issue [#626](https://github.com/stefanberger/libtpms/issues/626)
  precisely reproduces persistent owner objects surviving `TPM2_Clear` when
  a non-null profile is active. Upstream PR
  [#627](https://github.com/stefanberger/libtpms/pull/627) merged as
  `f0fecfdc931264354190507e9958851f91f815b1` on 2026-09-15 and fixes
  `NvFlushHierarchy` by obtaining attributes through `ANY_OBJECT_Unmarshal`.
  This directly matches the Proxmox clear/hierarchy behavior entry.
- Upstream libtpms commit
  `77104fbfbdaf61ac1a8bc0c676493471baeb4a1f` uses the marshalled OBJECT
  size to decide if it fits NVRAM; it is a candidate for the PVE
  “many persistent objects” issue, but exact inclusion is not yet proven.
- Additional upstream swtpm header-size/overflow candidates were identified:
  `15b6e592647b9b688d4caa74c789506b220af15a`,
  `c559659eb940bc608d4fd2ba8a458feb9a96fa9f`,
  `8a91320d422d00c2a5cea639173f1d7bc57dd9cc`,
  `9d9a3ca26e079294399b0655c8fb8b67362291c5`, and
  `dc5f5ee3d8261a4d9814ad5da69164a118822401`.
  These are audit candidates; no complete source tree reconciliation has
  been completed.

The source-map status is unchanged: all six packages remain unresolved and
blocked. These upstream commit references are not substitutes for the full
PVE source patch series.


## 2026-12-05 — exact LVM2 and RRDtool patch anchors

The six-source audit now has exact Proxmox downstream references for additional
LVM2 and RRDtool changelog entries:

- LVM2: Debian bug [#1110994](https://bugs.debian.org/cgi-bin/bugreport.cgi?bug=1110994),
  filed by Proxmox, identifies the missing configure-time
  `THIN_CHECK_NEEDS_CHECK` feature probe and points to Proxmox
  `package-rebuilds` commit
  `2605288fbbbc78a4511996f10bd840bdf86b2fe0`. Debian Salsa
  [MR !22](https://salsa.debian.org/lvm-team/lvm2/-/merge_requests/22)
  shows the exact `Build-Depends-Arch: thin-provisioning-tools` addition.
  A final comparison with the Proxmox repo commit/tree and a built
  `lvmconfig` output assertion remain required.
- RRDtool pve2: applied Proxmox `package-rebuilds` commit
  `2b3eaa79e7b51fc71910c806e25384a5503454cf` adds
  `/var/lib/rrdcached/db` and `/var/lib/rrdcached/journal`.
- RRDtool pve4: applied commit
  `879a230da9c2451ecaec76421529eb3dd5147c5e` changes the socket from
  `/var/run/rrdcached.sock` to `/run/rrdcached.sock`.
- RRDtool pve1 references short commit `7bf2117` for the systemd unit
  conversion. pve3 and pve5 exact commit IDs remain unlocated. The pve4
  build mail reports hermetic-build/test issues (`list1`, `rpn2`, and
  host-installed librados affecting `dh_missing`), which must be
  investigated in a clean sbuild rather than papered over.

These patch references have been added to `docs/PROXMOX-SOURCES.md`.
They do not close the source blockers: no complete Proxmox package-rebuilds
tree has yet been fetched, compared, or built.


## 2026-12-05 — RRDtool pve5 security implications

The exact package changelog in the authenticated Proxmox source-evidence
artifact records pve5 as a change to systemd socket activation permissions
(`SocketMode=0644`) plus a `Breaks` relation against older `pmg-api`
versions whose `pmg-smtp-filter` process writes to rrdcached.

Proxmox advisory PSA-2026-00108-1 (published 2026-11-26) identifies
`rrdcached < 1.7.2-4.2+pve5` as vulnerable to local arbitrary file writes
through a world-writable socket combined with the privileged daemon lacking
a basepath restriction. This upgrades the RRDtool audit from package
compatibility to a security-critical acceptance gate. The detailed validation
requirements are now in `docs/PROXMOX-SOURCES.md`: inspect the actual service
and socket units; test unprivileged socket denial; test authorized Proxmox
writer behavior; constrain and test filesystem write paths; and verify the
Breaks relationship. Do not infer that pve5 adds `-B` from its changelog;
the exact Proxmox source tree must establish the service configuration.

CI #400 passed on prior exact head
`0a167c626fbde89261cd97dd5dc81ec78e2f902f`; the current docs change requires
its own exact-head CI run. RRDtool source remains unresolved until the complete
pve1–pve5 packaging tree and final build outputs are reconciled.


## 2026-12-05 — RK3588 NPU discovery implementation

Implementation commit: cc3e2cde532e1a757f832e831cdf95f6a03e9b1e
Base branch head: 2ad97572f3fcad9096191eac657372c2c7999c03 (feat/arm64-platform-image-build).

Added a read-only scripts/probe-rk3588-npu.py inventory helper for device-tree
NPU nodes, bound driver/module, associated accel/DRM/misc interfaces and
device-node metadata. Added offline fixtures for vendor RKNPU, mainline
Rocket, unbound/no NPU and unrelated device nodes. These tests validate
discovery logic, not NPU execution.

Added docs/NPU-REVIEW.md and updated docs/PLAN.md, README.md and root
AGENTS.md. The review separates mainline Rocket, Rockchip RKLLM/RKNPU, the
community RKNPU2 llama.cpp fork and an out-of-tree RKNN driver. It records
runtime/license/concurrency gates and the Orange Pi 5 Plus 16 GB shared-memory
constraint. The existing CI workflow now runs offline tests and a CLI smoke
check without requiring hardware.

The helper has not been run on the physical board. No kernel driver, runtime,
model or accelerator backend was added to the image. No NPU inference,
correctness, throughput, power or thermal qualification is claimed.


## 2026-12-05 — expanded TPM source patch map

The upstream history review now identifies an expanded candidate patch set for
the two TPM sources. Details and full SHAs are in
`docs/PROXMOX-SOURCES.md`.

For `libtpms 0.10.2+pve1`, exact candidates now include:
- `29165b530070de264d9659c87111812c4f994663`: remove incomplete NVRAM
  restoration in `TPM2_ValidateState`;
- `06b700260103747e1d593581d69327ff2848b498`: bounds checks against
  illegal buffer access;
- `07fdef62f6fc1721f863f257138a329fc4057ee3`: 32 KiB runtime profile
  cap;
- `083321663c04180f3860c25a6501ad75c0bf2189`: bound unmarshalled array
  sizes;
- `4f590ef9cc7b711636eb8726d4e474ec42bd9576`: reject zero-sized
  unmarshalled arrays;
- `9fe2092424f3a9ab672afe9a13ebb0f5b646f99a`: clear partially restored
  objects after unmarshal failure;
- `115e82df31b06e6ffbd72994f7270e0fd65a5801`: validate hash-context
  fields;
- `95b0f1d946a7779ad2cb86693ce1a1e0617c3db1`: validate orderly RAM-entry
  sizes;
- previously recorded exact candidates for CBC input, hierarchy clear,
  negotiated response limits and both CVEs.

The upstream `903b831f13510d4a9a3a1b635decfd30f657eea3` committer
timestamp is 2026-10-21, after the PVE pve1 changelog timestamp on
2026-10-20. Do not attribute it to pve1; check a later PVE revision.

For `swtpm 0.10.2+pve1`, five upstream header-validation commits are
identified and all predate the PVE 2026-10-20 pve1 changelog. The handover
fix `ae67c413023bd0e1ce427eed6d741df0d36f702f` and test
`2c0800e847b58d1f9b00618f9c456089b1bb6652` were committed upstream later
on 2026-11-12 than the PVE pve2 changelog time that day. They are strong
pve3 candidates because pve3 (2026-11-18) explicitly follows the revised
upstream fix; they are not treated as exact pve2 commits.

These are upstream patch candidates, not verified inclusion in PVE source.
No source map status changed and both packages remain blocked.


## 2026-12-05 — inspectable libcrypt RSA baseline and delta

Debian Sources exposes the complete `libcrypt-openssl-rsa-perl 0.35-1`
tree. The packaging patch series contains only the Makefile linker patch;
the PKCS#1 v1.5 disable is directly in `RSA.xs` and the `RSA.pm`
documentation. The exact relevant baseline behaviors are recorded in
`docs/PROXMOX-SOURCES.md` with source links.

The PVE changelog's three changes now have a concrete reconstruction target:
restore explicit `RSA_PKCS1_PADDING` in `use_pkcs1_padding()`; preserve PSS;
and avoid passing a key object's implicit OAEP encryption default into
OpenSSL 3 signing/verifying unless the caller explicitly selected that
padding. The source-level details explain why the fix cannot be represented
as a packaging-only `debian/patches` change.

Still do not map this to an official Proxmox revision: the final PVE
`0.35-1.1` source tree or immutable Proxmox patch is not yet available.
A Carbide-owned overlay on the exact Debian tag is possible only after
reviewed patch content, regression tests and transparent downstream
reconstruction provenance are committed.


## 2026-12-05 — RKNPU2 source, SDK and runtime inventory audit

Audited the active Carbide PR branch `feat/arm64-platform-image-build`.
The exact pre-audit head was `93b48ff4d29dd40401e53ac2af2f500093f4c8f7`;
its `Carbide CI` run
[47525465642](https://github.com/HelaFaye/Carbide/actions/runs/47525465642)
completed successfully. This covered the existing probe fixtures and ARM64
cross-build, not physical NPU hardware.

Changes in this work turn:
- Extended `scripts/probe-rk3588-npu.py` to inventory `librknnrt.so*`
  and `librkllmrt.so*` candidates in standard system library roots and
  repeatable `--runtime-search-dir` locations.
- The helper reports candidate paths, resolved target, file size and SHA-256.
  It does not load vendor libraries or call RKNN/RKLLM APIs; runtime SDK and
  driver versions remain a separate hardware check.
- Added offline tests for both runtime families, symlink aliases, file hashes
  and explicit SDK search paths.
- Updated `docs/NPU-REVIEW.md` and `docs/PLAN.md` with the current source,
  upstream-delta, operator-placement and licensing findings.

Source audit:
- `Mojo24x7/rk-llama.cpp:rknpu2-current` head:
  `712f4de2de8e75f0ce2193779144bee1a4e35447` (2026-07-30).
- Fork base: `f5b9bd39b56c7a7839a9795a100b6a00b84ac961` (2026-07-29).
- `ggml-org/llama.cpp:master` inspected head:
  `489b7443e8611f256bef3bdd0d3344ec4510060` (2026-12-05), 2,837 commits
  after the fork base; fork is 16 commits after its base.
- The fork's backend primarily executes eligible `MUL_MAT` and opt-in
  `MUL_MAT_ID`; optional `RKNPU_GLUE` runs selected operations on CPU.
  `RKNPU_MM_TIME` is not the per-operation NPU/fallback telemetry Carbide
  requires.
- Vendored Rockchip API headers include confidential/proprietary notices;
  the checked-in runtime binary has no established release provenance or
  redistribution grant. Do not import or package either until the exact SDK
  license and binary terms are cleared. The fork's own AGENTS rules keep our
  evaluation read-only.

No Orange Pi 5 Plus probe output has been supplied. No runtime ABI,
inference, numerical correctness, performance, power, thermal or NPU
concurrency result is claimed. The new probe change requires exact-head CI
verification; actual hardware qualification remains a separate gate.


## 2026-12-05 — runtime inventory symlink follow-up

The first runtime-inventory commit
`7433670bd4a605905e5386db3d87e047b4aebdfd` passed
[Carbide CI #47526429968](https://github.com/HelaFaye/Carbide/actions/runs/47526429968).
All 34 job steps succeeded, including all eight RK3588 probe tests and the
ARM64 Linux cross-build. The job used synthetic runtime files and did not
access Orange Pi hardware.

A final probe review tightened the inventory:
- Resolve symlinked standard/custom SDK search roots while constraining all
  resolved paths to the inspected `--root`.
- Add an offline test for a symlinked SDK root.
- Correct the module docstring to describe both kernel enumeration and
  runtime-file inventory.

The symlink follow-up is now verified at exact code/test head
`01b9cda814311a87ba999b213d12121a5e2a2481` by
[Carbide CI #47526661584](https://github.com/HelaFaye/Carbide/actions/runs/47526661584).
All 34 job steps succeeded, including all nine RK3588 probe tests, the CLI
smoke test and ARM64 Linux cross-build. This remains synthetic/software
evidence only; it does not query SDK versions or prove the runtime ABI.


## 2026-12-05 — read-only RK3588 NPU telemetry sampler

Added `scripts/sample-rk3588-npu.py`, a bounded, read-only sampler for
operator-run RK3588 NPU experiments. It captures driver/per-core load from
vendor RKNPU debugfs when exposed, NPU-named devfreq load/frequencies,
NPU-labelled IRQ counter deltas, available/CMA memory and thermal-zone
readings. It deliberately launches no workload and performs no writes.

Added `tests/test_rk3588_npu_telemetry.py` for the vendor load format,
devfreq load formats, IRQ filtering/deltas, memory units, thermal readings,
zero-duration sampling and missing-interface behavior. Wired the suite and
CLI help smoke test into the existing Carbide CI workflow.

Evidence boundary: this is source-level and synthetic-fixture coverage.
No Orange Pi output, actual NPU execution, per-operator placement, correctness,
performance, power or thermal qualification has been obtained. Nonzero system
counters must be correlated with a controlled single-workload run; they do
not prove that Carbide or a specific model caused the activity.


## 2026-12-05 — NPU telemetry CI and source refresh

The initial sampler commit `253ea1c65fcd6c935aacb40e27d84f630e156836`
was intentionally tested before acceptance. CI
[47558135308](https://github.com/HelaFaye/Carbide/actions/runs/47558135308)
caught incorrectly escaped parser regular expressions: the new per-core,
devfreq and memory parser fixtures failed. The fix in
`7d34db52f435009ce23329e6a1899290662b4d41` corrected the regex escaping and
made `--require-telemetry` require activity/frequency/IRQ data rather than a
driver-version string alone.

Exact-head Carbide CI
[47558204211](https://github.com/HelaFaye/Carbide/actions/runs/47558204211)
passed on `7d34db52f435009ce23329e6a1899290662b4d41`: all 34 workflow steps
succeeded, including the eight NPU telemetry unit tests, both NPU CLI smoke
tests, all nine NPU discovery tests, and the ARM64 Linux cross-build. These
are host/fixture and cross-build results, not physical NPU validation.

The source review was refreshed:
- Current llama.cpp master inspected at
  `7f6ead10de4fdc3ddd5028db4de6d1dd3d8694b2`, 2,843 commits after the
  RKNPU2 fork base.
- The `nobuddhy/rk-llama.cpp:rknpu2-current` branch resolves to the same
  backend commit `712f4de2de8e75f0ce2193779144bee1a4e35447` already reviewed
  via Mojo24x7. Its current README publishes Qwen3.5 9B/Gemma4 results with
  quantization-dependent quality losses; these remain third-party claims.
- Official `airockchip/rknn-llm` main at
  `f7390530443bf84f0394255a449d7cbe81e69d1c` now documents a Qwen3.5-0.8B
  W8A8 RK3588 `.rkllm` example and an OpenAI-compatible server demo. The
  vendor demo is not a production security boundary. SDK agreement and model
  rights remain preconditions to packaging.
- Mesa Teflon remains a TFLite CNN delegate in its current documentation,
  not an evidenced LLM path.

The telemetry hardening is complete. Exact-head CI
[47558851736](https://github.com/HelaFaye/Carbide/actions/runs/47558851736)
passed all 36 step rows, including 12 telemetry tests and all nine NPU
discovery tests.

No board probe, runtime ABI, model inference, operator placement, numerical
correctness, performance, power, thermal or concurrency result is claimed.


## 2026-12-05 — out-of-tree RKNPU driver cross-build gate

Added `scripts/ci/build-rk3588-rknpu-module.sh` and an independent job in
the existing Carbide CI workflow. It pins:
- Linux v6.18 commit `7d0a66e4bb9081d75c82ec4957c50034cb0ea449`;
- Armbian framework/config source commit
  `db15c9ea657a9723dfb62d0c862d17a33987d12a`;
- GPL-2.0 `lurenJBD/rk3588-rknn-core` commit
  `a6bcdb120b8a21255c6520f0504a13a5d37b9045`.

The job runs `olddefconfig`, `modules_prepare`, then cross-compiles the
external `rknpu.ko` for AArch64 with `KBUILD_MODPOST_WARN=1`. It verifies
the expected Rocket/IOMMU config survived `olddefconfig`, module ELF
architecture and GPL module metadata. The report explicitly records that a
complete `Module.symvers` is unavailable and unresolved symbols are not
resolved by this fast compile lane.

Evidence boundary: source-level OPI5+ DT compatibility and CI compile only.
This does not prove module loading into Armbian's exact patched kernel,
kernel taint/recovery, IOMMU isolation, SDK ABI, model execution or board
performance. Driver binding remains an operator-run hardware acceptance gate.


## 2026-12-05 — RKNPU v6.18 compile diagnosis and MODPOST upgrade

The first driver-CI attempt [47559904803](https://github.com/HelaFaye/Carbide/actions/runs/47559904803)
compiled all nine external-driver C translation units, linked `rknpu.ko`,
and passed the AArch64 ELF and GPL module metadata checks. The job then
failed at a report-script defect: `build.log` was already in the report
directory and the script attempted to copy it onto itself. This was not a
C compiler failure, but the run did not complete as a passing check.

The first run used `modules_prepare` only, which left the kernel
`Module.symvers` unavailable. MODPOST warnings were therefore deliberately
allowed and did not establish symbol compatibility. The revised job builds
full `vmlinux` first, verifies the generated `Module.symvers`, then builds
the external module with normal MODPOST error handling. The CI job timeout
is raised to 45 minutes. This still uses upstream v6.18 with the pinned
Armbian config, not the exact Armbian-patched kernel source. Its next exact
head run is pending.


## 2026-12-05 — RKNPU CI symbol-table correction and fast regression job

Run [47560457425](https://github.com/HelaFaye/Carbide/actions/runs/47560457425)
built upstream Linux v6.18 `vmlinux` successfully, but the script then
failed because it expected `Module.symvers`. Linux generated
`vmlinux.symvers` at that stage. This was a build-script filename
assumption; the external-module MODPOST did not run in that attempt.

The corrected script verifies `vmlinux.symvers`, copies its built-in export
table to `Module.symvers`, then compiles the external module with normal
MODPOST error handling. The symbol scope is explicitly limited to built-in
vmlinux exports; exports from every in-tree loadable module are not included.
Any RKNPU import not provided by the built-in kernel remains a strict MODPOST
error. This is a kernel API/export check, not a complete in-tree modules build
or physical load test.

Added a separate fast `rk3588-rknpu-offline-tests` workflow job pinned to
driver commit `a6bcdb120b8a21255c6520f0504a13a5d37b9045`. It runs seven
source-extraction tests for GEM range geometry/token lifetime, per-FD IOMMU
domain reclaim, job reset/timeout, mmap import and MEM_SYNC. It retains a
test log/hash artifact independently of the vmlinux build.

Armbian provenance follow-up: framework pin
`db15c9ea657a9723dfb62d0c862d17a33987d12a` resolves current kernel to stable
branch `linux-6.18.y`, immutable commit
`2c7bb1d0212c23234a9f85123eb7a36eecc76776` (Linux 6.18.66). Its
`rockchip-6.18/series.conf` has 114 active patch entries; the patch directory
also contains two root-level patch files. The current vmlinux job is an
upstream v6.18 tag baseline with Armbian config, not yet that exact patched
source. A dedicated follow-up must build against the pinned Armbian stable
commit and apply its selected series before claiming exact image-kernel
compatibility.


## 2026-12-06 — MI50 pin update and provenance gate

Advanced the Carbide `platform/mi50-arm` gitlink from
`5e3a328d34dfed43a975381967cc2d2a59d57e16` to immutable commit `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. The source compare is
27 commits ahead with no divergence. MI50 PR #5 remains open/unmerged; the
gitlink deliberately records the exact tested commit instead of tracking its
branch.

Exact-head MI50 normal CI
[47684427612](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427612)
passed, including regression tests, ARM64 Resolute image customizer and Linux
6.18 AMDGPU TTM compile. Gfx906 CI
[47684427578](https://github.com/HelaFaye/mi50-arm/actions/runs/47684427578)
passed gfx906 HSACO generation, bitsandbytes HIP compilation and x86-64 /
AArch64 libdrm builds. The self-hosted MI50 runtime job was skipped.

The image builder now rejects cached prefixes whose manifest does not match
the current MI50 commit and requested Armbian ref, in addition to the existing
ROCm version and build-input hash. The local builder worktree is clean at
`2e85fe5a153a0744a468bc2de1173d66bc8147a5`. The persistent workspace has the expected ROCm 6.3.3 tags in
all six source repositories, and all eight compatibility patches were
confirmed applied using reverse-apply checks against the correct
`patches/` directory.

The 2.9 GiB installed prefix is present, but its certification manifest was
not present in the observed cache listing. CMake cache values, installed ELF
inventory, image staging state and final prefix verification remain pending.
No image assembly or physical Orange Pi/MI50 test is claimed.


## 2026-12-06 — MI50 prefix certification and image-preparation fix

Advanced the Carbide `platform/mi50-arm` gitlink to immutable MI50 platform
commit `59233334f4f34b291b4aec3fbd47120c4683b745`. This follows the previously
pinned `2e85fe5a153a0744a468bc2de1173d66bc8147a5` with a narrow fix for source
discovery in Git worktrees and a regression fixture using a separate Git
directory. MI50 PR #5 remains open and unmerged.

Exact-head normal MI50 CI
[47687290427](https://github.com/HelaFaye/mi50-arm/actions/runs/47687290427)
passed, including the worktree regression, source tests, ARM64 Resolute image
customizer and Linux 6.18 AMDGPU TTM compile. The separate gfx906 compile run
[47687290356](https://github.com/HelaFaye/mi50-arm/actions/runs/47687290356)
was still in progress at this documentation update; the physical-MI50 job is
skipped.

The local ROCm 6.3.3 ARM64 prefix completed successfully under the preceding
MI50 commit `2e85fe5a153a0744a468bc2de1173d66bc8147a5`. Its existing manifest
therefore records that older source SHA, while the cross-build input SHA
`b76f2aad31ac557cf3f009e01d8b550c945663edd139397c2bbc2a0cb649a95e` and Armbian
commit `db15c9ea657a9723dfb62d0c862d17a33987d12a` remain unchanged. Run ROCm
mode again to recertify the cached prefix against the new gitlink before image
mode. The audit checked
99 installed ELF objects and 110 total objects including resolved
dependencies; the HIP smoke executable linked as AArch64 and passed the same
dependency/ABI audit. QEMU rocminfo reached KFD initialization; its expected
unemulated `AMDKFD_IOC_GET_VERSION` ioctl returned `ENOTTY`, which the
verification explicitly recognizes. This is not physical MI50 validation.

The EGL development overlay was also recovered without weakening its
provenance checks: both original EGL headers were reconstructed from the
SHA-256-pinned Ubuntu Noble `libegl-dev` archive and the overlay marker now
records their original and installed hashes. Image-mode resource preflight
passed with 126 GiB free on both builder and Docker storage and 30 GiB host
RAM. The first image attempt stopped at preparation because the prior script
incorrectly required `.git` to be a directory. The new source commit validates
worktrees through Git, passes the regression fixture and explicitly supplies
`MI50_REPO` from the CI runner. The actual Armbian image has not yet been
assembled; physical Orange Pi boot, PCIe/KFD, HIP runtime correctness and soak
remain separate gates.


## 2026-12-06 — Armbian Docker temporary-mount compatibility

Advanced the Carbide MI50 gitlink to `ed4fa7ee3a93e407b2991cbb9065237d8b430e73`, keeping it as an immutable
feature-branch commit while MI50 PR #5 remains open. Exact-head MI50 normal CI
[47690586532](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586532)
passed, including the new Armbian `.tmp` mount fixture and in-container
mount-check assertion, the Resolute ARM64 customizer and the Linux 6.18
AMDGPU TTM object compile. The gfx906 compile workflow
[47690586187](https://github.com/HelaFaye/mi50-arm/actions/runs/47690586187)
is still running; x86-64 and AArch64 libdrm jobs passed, the HSACO/bitsandbytes
job is in progress, and the physical-MI50 job is skipped.

The first local image attempt stopped before kernel or rootfs compilation:
the external ext4 volume and Docker data root have `nodev,nosuid` mount
flags, which the pinned Armbian framework inherited for its anonymous
`/armbian/.tmp` volume. The MI50 image builder now applies a one-line,
version-checked Armbian patch in the isolated checkout, maps Linux `.tmp`
from a dedicated host tmpfs mounted with `dev,exec,nosuid`, verifies its
options, and requires Armbian's in-container mount check to pass. Cleanup
unmounts the tmpfs and reverses the patch. The external filesystem and Docker
data root are not remounted or weakened.

The current persistent ROCm prefix and its manifest still name the previous
MI50 commit `59233334f4f34b291b4aec3fbd47120c4683b745`. Refresh that exact
source provenance in ROCm mode before image mode. The ROCm version, prefix
input hash `b76f2aad31ac557cf3f009e01d8b550c945663edd139397c2bbc2a0cb649a95e`
and Armbian ref `db15c9ea657a9723dfb62d0c862d17a33987d12a` remain unchanged.
Image assembly and physical Orange Pi/MI50 qualification remain outstanding.


## 2026-12-06 — Fresh MI50 image-builder workspace and exact-source patch fix

The maintainer reports deleting the previous external MI50 builder workspaces
and the separate Carbide image-build checkout, while retaining the original
Carbide, MI50 and OmniCortex repositories and the external Docker/containerd
storage root. The deleted builder root also held the previously verified
ROCm 6.3.3 ARM64 prefix and its provenance manifest. That cache is therefore
not available for reuse. The next local attempt must use the MI50 runner's
`all` mode to rebuild the prefix and then assemble the platform image; image
mode alone is not valid for this clean workspace.

The prior image attempt failed at the Armbian `.tmp` compatibility patch,
before kernel/rootfs compilation. The earlier synthetic CI fixture had masked
that failure. The corrected MI50 patch is a one-line zero-context diff, applied
with `git apply --unidiff-zero`. CI now fetches
`lib/functions/host/mountpoints.sh` from the exact pinned Armbian commit
`db15c9ea657a9723dfb62d0c862d17a33987d12a`, requires the complete removed
line to occur exactly once, applies the patch, proves only that line changed,
and reverses it back to the byte-identical source.

MI50 PR #5 remains open/unmerged and Carbide now pins immutable feature commit
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`. Exact-head normal MI50 CI
[47693312068](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312068)
passed, including the exact-source patch test, ARM64 Resolute customizer and
Linux v6.18 ARM64 AMDGPU TTM object compile. The separate gfx906 compile run
[47693312028](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312028)
also passed the gfx906 HSACO/bitsandbytes and x86-64/AArch64 libdrm jobs. The
self-hosted physical-MI50 job is skipped.

No local ROCm rebuild, Armbian image assembly, image audit, Orange Pi boot,
MI50 PCIe/KFD test or HIP workload has been completed in this fresh workspace.
The retained Docker/containerd directory has not yet been confirmed as the
active Docker data root. Before a build, inspect `docker info`, mount flags,
free space on both the builder and Docker filesystems, and host RAM. Use the
retained Carbide, MI50 and OmniCortex source checkouts with per-repository
`build/` directories; do not create replacement clones, reset source repos,
or prune the retained container storage.


## 2026-12-06 — Build-directory layout in retained source repositories

The build handoff has been corrected to use the maintainer's existing
`$VOL/Carbide`, `$VOL/mi50-arm` and `$VOL/OmniCortex` source checkouts.
No second integration or platform checkout is required. Each project uses
its own repository-root `build/` directory. MI50 and OmniCortex already
ignore that directory in their tracked `.gitignore`; Carbide's local
`build/` path is excluded in the clone-local `.git/info/exclude` so
generated files do not become source changes.

For the current MI50 platform-base build, the actual builder root is
`$VOL/mi50-arm/build`. This location is intentionally inside the MI50
source directory and passes the runner's clean-tree policy because
`/build/` is ignored. `$VOL/Carbide/build` is reserved for integration
manifests/logs and later product-image composition. `$VOL/OmniCortex/build`
is reserved for its independent build; OmniCortex is not needed for this
platform-base stage.

Before building, inspect all three existing repository heads and working
trees, fetch/update only by a verified fast-forward or exact clean checkout,
and require Carbide's gitlink and the separate MI50 checkout to match
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`. Use the Carbide adapter with
`--platform-source "$VOL/mi50-arm"` and
`MI50_BUILDER_ROOT="$VOL/mi50-arm/build"`. Since the former builder root and
its ROCm prefix were deleted, use `all --check-only` followed by
`all --no-publish`; do not use image-only mode. The active Docker data root
must be read from `docker info`; the retained `$VOL/containerd-root` is not
assumed to be active storage.

No local rebuild or image assembly has been run yet under this directory
layout.


## 2026-12-07 — Local Armbian patch validation stopped before patching

The maintainer attempted a direct Armbian invocation in the isolated
`build-mi50-clean` worktree:

```bash
./compile.sh BOARD=orangepi5-plus BRANCH=current RELEASE=resolute \
  KERNEL_GIT=shallow kernel-patch PREFER_DOCKER=yes
```

It exited with status 43 during Armbian host preparation. The container's
`/armbian/.tmp` was backed by a Docker anonymous volume whose mount options
included `nodev` and/or `noexec`. The failure occurred in
`check_dir_for_mount_options()`, before the kernel source patch stack ran.
This attempt is not evidence that the MI50 kernel patch or patch overrides
pass, and it did not rebuild the separate ROCm prefix.

The pinned MI50 builder already contains the narrowly scoped fix for this
host condition. Its image path applies
`armbian/patches/0001-armbian-docker-tmp-bind-tmpfs.patch` to the isolated
Armbian checkout, changing Linux `.tmp` from an anonymous volume to a bind
mount. It mounts the host-side `.tmp` as a dedicated tmpfs with
`dev,exec,nosuid`, checks the options, and reverses the source patch and
unmounts the tmpfs during cleanup. It leaves the external builder and Docker
filesystem mount flags unchanged. The direct `compile.sh kernel-patch`
invocation bypassed that wrapper.

A second issue is visible in the same output: after late family configuration,
Armbian had selected
`KERNELBRANCH=branch:linux-6.18.y`, not the intended immutable
`commit:18432203ad73e7a43af5a25973d8c8f0746a8121`. The latter was independently
verified against the Armbian Linux mirror as Linux 6.18.67. At the pinned
Armbian framework revision, `source_family_config_and_arch()` sources the
built-in family configuration and then
`userpatches/config/sources/families/${LINUXFAMILY}.conf`; the common
mainline default hook only selects a rolling branch when `KERNELBRANCH`
remains empty. Thus the framework supports the override, but this runtime log
proves that it was not active in this invocation. The root cause is now established: Armbian initially resolves LINUXFAMILY
from BOARDFAMILY=rockchip-rk3588 and constructs the family configuration
paths before the built-in family file changes LINUXFAMILY to rockchip64.
The user override named rockchip64.conf is therefore not read for this
board; the correct name is rockchip-rk3588.conf.

The pinned MI50 update now tracks the correct family override at
armbian/config/sources/families/rockchip-rk3588.conf. Its preparation
script installs it to the corresponding userpatches path idempotently and
fails closed if a different local file already exists. The image builder
requires the Armbian log to show this exact file being sourced and the pinned
KERNELBRANCH surviving late defaults.

The pinned MI50 source CI remains green on exact commit
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`: normal CI
[47693312068](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312068)
and gfx906 compile checks
[47693312028](https://github.com/HelaFaye/mi50-arm/actions/runs/47693312028).
These cover source/static tests, patch applicability and ARM64 TTM
translation-unit compilation; the physical-MI50 job was skipped. They do
not replace the outstanding local Armbian patch-stack run.

The maintainer's instruction is to preserve the already verified ROCm prefix
and continue with an image-only build after the patch/configuration checks
pass. The local prefix state and manifest have not been inspected in this
chat; image mode must be used only if the existing prefix manifest matches
the ROCm version, exact PREFIX_INPUTS_SHA, and Armbian ref. The
manifest's MI50_REPO_SHA must be a valid full commit and is preserved as
the original source provenance; it need not equal the current image-builder
source commit. Do not choose `all` or `rocm` merely to get past a stale or
missing manifest without first reporting that mismatch.


## 2026-12-07 — Dedicated patch-only Armbian validation

MI50 image-builder commit `a032e311951ba13aa4c9249d63cc054ef2106a44` introduced a dedicated `patch` mode; follow-up commits `6e40661b7d17d8a06ffdab2e3d8e0d564f900a5e` and `4b977d56ee1b7a2a322f1091d062e349a4f9678a` made its log guards ShellCheck-clean and preserved executable mode `100755` on both shell entry points.

The patch mode reuses the exact checked Armbian `.tmp` compatibility patch and `dev,exec,nosuid` host tmpfs path used by image assembly, stages the tracked `rockchip-rk3588.conf` override without overwriting a conflict, and invokes only `kernel-patch`. It verifies the commit pin, the empty CAN override skip, the three remaining CAN patches, and no patch failures. It exits before ROCm-prefix provenance checks and does not build a kernel or image.

Carbide's adapter usage and regression test now cover forwarding `patch` through the exact MI50 gitlink. The retained workspace command is `sudo -v` followed by `MI50_BUILDER_ROOT="$VOL/mi50-arm/build" bash image/build-platform-base.sh --platform-source "$VOL/mi50-arm" patch` from the Carbide repository root.

Exact-head MI50 standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) passed ShellCheck, patch-mode policy checks, image-preparation tests, the native ARM64 Resolute customizer and Linux 6.18 ARM64 TTM compile. The gfx906 workflow [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) was still in progress at this update; x86-64 and AArch64 libdrm jobs passed. Physical-MI50 runtime remained skipped.

The next local action is patch-only validation through the Carbide adapter. Do not rebuild the already verified ROCm prefix. After the Armbian patch stack passes, inspect the existing prefix manifest and run `image --no-publish` only if `ROCM_VER`, `PREFIX_INPUTS_SHA`, and `ARMBIAN_REF` match.

## 2026-12-07 — Latest pin and CI status

Carbide now pins MI50 `4b977d56ee1b7a2a322f1091d062e349a4f9678a`. Exact-head MI50 standard CI [47791817058](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817058) and gfx906 CI [47791817066](https://github.com/HelaFaye/mi50-arm/actions/runs/47791817066) both passed; the physical-MI50 workflow was skipped.

Carbide PR CI [47792417773](https://github.com/HelaFaye/Carbide/actions/runs/47792417773) passed the gateway tests and ARM64 cross-build, including the patch-mode adapter forwarding test. The offline RKNPU sanitizer job failed on cases 14–16 of the separate MEM_SYNC regression (`ret=-22`); invalid-input cases 17–18 passed. The Linux 6.18 RKNPU MODPOST build was still in progress at this update.

The local Armbian patch-only validation has not yet run. After fast-forwarding the retained Carbide and MI50 source checkouts and verifying their gitlink equality, run adapter mode `patch`. Do not rebuild ROCm; inspect the existing prefix marker and use image-only mode only when `ROCM_VER`, `PREFIX_INPUTS_SHA`, and `ARMBIAN_REF` match.

## Update — 2026-12-07: canonical local build workflow and external containerd store

The maintainer's existing source checkouts are independent clones at `$VOL/Carbide`, `$VOL/mi50-arm` and `$VOL/OmniCortex`. A new authoritative runbook, `docs/LOCAL-BUILD.md`, records the source/build layout and repeatable command sequence. The new `scripts/build-local.sh` accepts all three paths and the MI50 builder root, validates that both independent source checkouts exactly match Carbide's immutable gitlinks, refuses dirty source trees, and keeps local build products in each repository's `build/` directory. Carbide's `build/` exclusion is clone-local in `.git/info/exclude`; the two component repositories already track their own `/build/` ignore rules.

The local launcher can optionally run `docker-armbian` and then verifies the containerd process selected by `dockerd` is actually using the requested external root before exporting `MI50_CONTAINERD_ROOT`. It also supports checking an already active root without switching. MI50's shared preflight now accounts for Docker's external containerd image/snapshot storage separately from Docker's metadata/data-root filesystem. No Docker daemon configuration, boot-time mount dependency or Docker store cleanup is part of this flow. Use `docker-normal` explicitly after the build to return to the normal profile.

The workflow does not build OmniCortex as a side effect of the MI50 platform-base image. `OmniCortex/build` is reserved for a later independent workbench build. The current `build` mode runs patch validation and then image-only assembly; it never rebuilds ROCm. A full ROCm rebuild remains an explicit lower-level MI50 `all` operation.

MI50 is now pinned at `1a3035d856c50733e3bc148da1ed978ff9333fb3`; exact-head standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812) passed. This includes ShellCheck, the containerd external-store capacity regression test, the ARM64 Resolute customizer and the Linux v6.18 ARM64 AMDGPU TTM object compile. The physical-MI50 job was skipped. No local host build, real docker-armbian store switch, Armbian patch run, image assembly, Orange Pi boot or MI50 runtime qualification is claimed by this repository change.


## 2026-12-07 — Carbide local launcher CI result

At Carbide head `6400da0a5d9e66ee976df46071cb0e4c2ef89cc9`, workflow run [47828839715](https://github.com/HelaFaye/Carbide/actions/runs/47828839715) passed the complete Gateway/ARM64 build job. This includes `bash -n scripts/build-local.sh`, separate-clone launcher tests, synthetic containerd-root resolution tests and the existing MI50 adapter tests. The pinned Linux v6.18 RKNPU MODPOST job remains in progress at this update. The separate offline RKNPU sanitizer job failed on the known MEM_SYNC cases 14–16 (`ret=-22`); it is independent of the local build changes.

MI50 commit `1a3035d856c50733e3bc148da1ed978ff9333fb3` passed standard CI [47827109970](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109970) and gfx906 CI [47827109812](https://github.com/HelaFaye/mi50-arm/actions/runs/47827109812). Neither proves local Docker/containerd behavior; actual external-store switching, local Armbian patch validation, image assembly, and hardware qualification remain outstanding.


## Update — 2026-12-07: validate external-store path before switching

A final safety review tightened `scripts/build-local.sh`: when `--switch-docker-armbian` is requested, the supplied `--containerd-root` must already exist and resolve before the script invokes the host's `docker-armbian` command. A new regression test requires a missing path to fail without calling the switcher. This does not alter the selected MI50/OmniCortex source pins or the build phases. The exact-head Carbide CI for this final guard must be checked before reporting the new missing-path regression as passed. Actual host profile switching and local image work remain unverified.


## ROCm runtime diagnostics and Carbide service contract — 2026-12-11

Carbide's `platform/mi50-arm` gitlink now points to the exact source head
`9f482a09924e13d764040b8a8df719044dd7f252` from
[mi50-arm PR #9](https://github.com/HelaFaye/mi50-arm/pull/9). That PR
corrects `scripts/check-mi50.sh` so it retains `rocminfo` output and its
exit status, runs the probe with `HSA_USERPTR_FOR_PAGED_MEM=0`, and rejects
a zero-exit result that has no `gfx906` GPU agent.

Exact-head MI50 standard CI
[48907420216](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420216)
passed the fake-sysfs diagnostic tests, ShellCheck, ROCm cross-build
regressions, the native ARM64 Resolute image customizer, and the Linux 6.18
ARM64 AMDGPU TTM object compile. Separate gfx906 compile CI
[48907420274](https://github.com/HelaFaye/mi50-arm/actions/runs/48907420274)
passed gfx906 HSACO/bitsandbytes and x86-64/AArch64 libdrm compilation;
the full self-hosted MI50 hardware job was skipped.

Carbide's systemd-layout regression now asserts that the engine unit retains
the MI50 ROCm environment file, the non-coherent-host setting, explicit
single-device visibility, a closed device policy, and KFD/render-node access.
This is service-template policy coverage only; it does not execute
`rocminfo` in a built rootfs or establish physical KFD access.

The failure observed by the operator remains undiagnosed because no full
target-host `rocminfo` output has yet been collected. `lspci` visibility
only establishes PCI enumeration. Next, run the updated
`sudo ./scripts/check-mi50.sh` on the Orange Pi/MI50 host and inspect the
driver binding, firmware/BAR result, `/dev/kfd`, render node, KFD topology,
kernel log and exact `rocminfo` failure output before changing kernel,
firmware or ROCm binaries.


## 2026-12-11 — MI50 source pin and exact-head CI refresh

Carbide's `platform/mi50-arm` gitlink is now `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the current
head of MI50 PR #9. The prior pin
`9f482a09924e13d764040b8a8df719044dd7f252` was one commit behind; the
only intervening change is a `TESTING.md` documentation update, not a
runtime-code change.

MI50 exact-head standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
and gfx906 compile CI
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
both passed. The gfx906 job completed HSACO/bitsandbytes and x86-64/AArch64
libdrm builds; the physical self-hosted MI50 job was skipped.

Carbide exact-head CI
[48908907941](https://github.com/HelaFaye/Carbide/actions/runs/48908907941)
passed Gateway tests and the ARM64 cross-build. Its separate offline RKNPU
regression suite failed MEM_SYNC cases 14–16 (`ret=-22`); the Linux 6.18
RKNPU MODPOST build was still running when inspected. These results are
independent of the ROCm/service integration.

No target-host diagnostic output has yet been collected. The root cause of
the reported KFD/rocminfo failure remains open; no physical MI50 runtime or
local image build is claimed.


## 2026-12-11 — Exact integration-head status refresh

Carbide pin-sync commit `a4bc3bef879c78974389790ed3718521a3542882`
updates the MI50 gitlink to `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`.
Exact-head run
[48910006770](https://github.com/HelaFaye/Carbide/actions/runs/48910006770)
passed Gateway unit/race tests, static analysis, service/device policy,
source pin and ARM64 cross-build checks. The independent offline RKNPU suite
failed MEM_SYNC cases 14–16 (`ret=-22`); Linux 6.18 RKNPU MODPOST remains
in progress. Do not report the whole workflow as green.

OmniCortex PR #43's current head is
`af16c5bb938af5bf0dc5591854fb3bc2f69d0e1d`. Its exact-head run
[48910594664](https://github.com/HelaFaye/OmniCortex/actions/runs/48910594664)
is queued. The resolver, regression tests, `AGENTS.md` and `docs/STATUS.md`
now share the environment-isolated PATH contract.

No target-host `check-mi50.sh` output, local Armbian patch run, image assembly,
Orange Pi boot, physical KFD/HIP/parity test or inference soak is established.


## 2026-12-11 — Follow-up CI status after handoff refresh

The tested pin-sync commit remains
`a4bc3bef879c78974389790ed3718521a3542882`, with MI50 gitlink
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`. Carbide run
[48910006770](https://github.com/HelaFaye/Carbide/actions/runs/48910006770)
passed Gateway/race/static-analysis/device-policy and ARM64 cross-build checks;
the independent offline RKNPU MEM_SYNC suite failed cases 14–16
(`ret=-22`). Its Linux 6.18 MODPOST job was cancelled when the next
documentation-only commit superseded the run, so no MODPOST conclusion exists.

Latest Carbide head before this status refresh was
`dab6e0c643696e93fdab1398c19bca038a927be6`; exact-head run
[48910741676](https://github.com/HelaFaye/Carbide/actions/runs/48910741676)
is running after that docs-only update.

OmniCortex PR #43 head
`af16c5bb938af5bf0dc5591854fb3bc2f69d0e1d` has exact-head run
[48910594664](https://github.com/HelaFaye/OmniCortex/actions/runs/48910594664)
in progress. Native installer jobs, Kivy and Godot have passed; pytest,
llama.cpp integration and Browser UI remain in progress.

Physical target-host diagnostics, local image construction, board boot,
KFD/HIP parity and inference qualification are still outstanding.


## 2026-12-11 — MI50 diagnostic physical-identity guard and current CI

The Carbide MI50 gitlink is now `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the exact MI50 PR #9 head.
The diagnostic clears `HSA_OVERRIDE_GFX_VERSION` and correlates
`gfx906` and `Device Type: GPU` within a single rocminfo agent block.
The added regression would reject a CPU gfx906 agent paired with an unrelated
GPU agent; it also verifies the override is absent from the probe process.

Exact-head standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed. The gfx906 compile lane
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
has passed x86-64/AArch64 libdrm checks; gfx906 HSACO/bitsandbytes compilation
remains in progress. The self-hosted physical-MI50 job was skipped.

OmniCortex PR #43 head `1bba1c9db594d60fbe2604b5ed66e6da0827c275` has prefix-priority/HIP fallback tests;
its exact-head workflow
[48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997)
is in progress. The previous exact-head OmniCortex run
[48910594664](https://github.com/HelaFaye/OmniCortex/actions/runs/48910594664)
passed all non-skipped jobs.

No Orange Pi diagnostic output, local Armbian patch execution, image assembly,
physical PCIe/KFD, HIP parity or inference qualification is established.


## 2026-12-11 — Latest Carbide pin and CI status

The current MI50 gitlink is `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the head of MI50 PR #9. Its
exact-head standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed; gfx906 compile CI
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
has passed x86-64/AArch64 libdrm checks and is still compiling gfx906
HSACO/bitsandbytes. The physical self-hosted MI50 job was skipped.

Carbide integration head `d8dffc144970b3447e707f8f93f28bf3c26bc662` has exact-head CI
[48912054328](https://github.com/HelaFaye/Carbide/actions/runs/48912054328)
in progress. The Gateway/ARM64 job is running its MI50 source adapter tests;
the Linux 6.18 RKNPU MODPOST build is in progress. The independent offline
RKNPU regression suite failed MEM_SYNC cases 14–16 (`ret=-22`) again.
That failure is not part of the MI50 ROCm path.

OmniCortex PR #43 head
`1bba1c9db594d60fbe2604b5ed66e6da0827c275` has prefix-precedence/HIP
fallback tests under run
[48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997).
The workbench gitlink remains at `c310dbcb5194d4208024ae04e85b53da75ee555b`:
the candidate PR head is 498 commits ahead, so it is not being advanced as
part of this focused ROCm fix.

No target-host diagnostic output, local Armbian patch execution, image
assembly, Orange Pi boot, physical KFD/HIP/parity or inference qualification
is established.


## 2026-12-11 — Final MI50 compile and latest cross-repository CI

MI50 PR #9 head `49580a30c2e8a1b023e280c080cb1d21ee3ab7ee` passed both
standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
and gfx906 compile CI
[48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039).
The gfx906 lane compiled HSACO/bitsandbytes and libdrm for x86-64/AArch64.
The self-hosted physical-MI50 job was skipped.

Carbide exact-head run
[48912366931](https://github.com/HelaFaye/Carbide/actions/runs/48912366931)
on `dd78f971a4c192f6d6719ac6de59f72d655ed1f3` passed Gateway/race/static
analysis, MI50 adapter, ARM64 cross-build and Linux 6.18 RKNPU MODPOST.
Its separate offline RKNPU sanitizer suite failed MEM_SYNC cases 14–16
(`ret=-22`); the overall workflow is not green. This remains separate from
the MI50 ROCm changes.

OmniCortex PR #43's last browser workflow
[48913825520](https://github.com/HelaFaye/OmniCortex/actions/runs/48913825520)
failed inside the test harness: the response-event callback consumed
`Response.json()` and raised `TargetClosedError` during teardown after the
schema wasn't available to the main test flow. Commit
`2ea8665da49709e4696b9b079814322d79e99386` moves body parsing into the main
test flow and keeps the exact options-to-DOM wait. Its exact-head workflow
is pending.

The MI50 source and Carbide source checks remain software/compile evidence.
Physical KFD/ROCm diagnosis, PCIe, HIP parity, image assembly and inference
are not qualified.


## 2026-12-11 — Required tests wired into next image build

Added `scripts/test-next-build.sh` and build-local `test` mode. Both
`image` and `build` execute this test gate after non-building preflight/
prefix checks and before the first image write. Reports are retained under
`Carbide/build/test-reports/`.

The gate runs MI50 ShellCheck, diagnostic fixtures, gfx906 build-plan and
source-safety tests, ROCm ARM64 cross-build regressions, Resolute image
preparation/ELF/policy tests and containerd storage fixtures; Carbide Go
race/vet, linked-host credentials, systemd/device-policy, source-pin,
RK3588 probe/telemetry, adapter and local-build tests; and the exact pinned
OmniCortex accelerator/installer probes. The local launcher tests verify
test-gate ordering, and existing CI now syntax-checks the gate script.

The gate is committed but has not yet run on the maintainer's three local
source clones. Exact-head CI is the validation step before using it. The
native ARM64 customizer and target kernel compile remain required separate
CI checks. Physical Orange Pi boot, MI50 PCIe/KFD/HIP, parity and inference
soak remain hardware-only gates. RKNPU sanitizer MEM_SYNC cases 14–16
(`ret=-22`) remain a blocker to any future NPU-enabled image, not this
core-only MI50 artifact.


## 2026-12-11 — Build gate fail-closed regression added

The gate now verifies prerequisites (Git, Bash, Python/pytest, ShellCheck,
Go, C compiler, readelf and non-interactive sudo) before running. Report
filenames include the launcher process ID. A new local-launcher test makes
the test gate return a nonzero exit and checks that the only MI50 adapter call
is the non-building image preflight; image assembly is blocked, and the failure
report is preserved.

The first implementation's exact-head Carbide CI on
[48915839204](https://github.com/HelaFaye/Carbide/actions/runs/48915839204)
passed Gateway/race/static-analysis/source adapter/device policy and the
local launcher test step, including the source pin and image-order regressions.
The new fail-closed test and prerequisite checks are on head
`f3de6ecdd49594b15d4fad96769ee4abe3311f58`; exact-head CI
[48916133978](https://github.com/HelaFaye/Carbide/actions/runs/48916133978)
was queued at the last check.


## 2026-12-11 — Fail-closed gate test assertion correction

Exact-head Carbide run
[48916133978](https://github.com/HelaFaye/Carbide/actions/runs/48916133978)
failed the new failure-path test because the assertion expected the test
marker before the initial non-building `image --check-only` call. The
observed order was correct: image preflight first, then the failing test gate.
The test is corrected to assert that order, that no later adapter invocation
occurs, and that the failed gate report is retained.


## 2026-12-11 — Standalone test mode isolated from Docker

The standalone `test` mode now has no Docker/containerd side effects and
rejects Docker profile options. The combined `build` mode also has an
explicit regression for patch/image preflight → test gate → patch → image
ordering. This complements the failed-gate regression that proves image
assembly is blocked after a test failure.


## 2026-12-11 — Build-gate report assertion corrected

Run [48916501265](https://github.com/HelaFaye/Carbide/actions/runs/48916501265) verified that the build path invokes the gate between both preflights and the patch/image stages. It also verified that a failing gate blocks the assembly adapter and retains the report file. The only failure was that the fake test-gate stub emitted no stdout, while the test asserted that its transcript contained a line. The fake now prints the representative `test-gate` line so the retained-report assertion tests real tee behavior.


## 2026-12-11 — Local-build procedure restored after insertion error

A documentation-only edit duplicated the local-build procedure while adding
the standalone test command. Restored the complete page from the preceding
verified revision and reapplied the command with a single insertion. The
resulting page is being checked for its original length/structure and the
new test command before the next CI result is recorded.


## 2026-12-11 — Documentation now directs all local builds through gate

Updated root README, image README and image subtree AGENTS guidance. The
lower-level `image/build-platform-base.sh` adapter can bypass the new
cross-repository test gate, so it is now explicitly documented as an internal
adapter rather than a supported local build command. The canonical command
sequence uses `scripts/build-local.sh test`, then `image` or `build`;
both build modes rerun the gate automatically. PR descriptions and docs now
distinguish the exact source pin, tests and physical acceptance boundaries.


## 2026-12-11 — Image README direct-build bypass removed

Replaced the full image README build section after review found historical
direct-adapter examples later in the same section. The entire section now
uses the supported `scripts/build-local.sh test` then `image` or `build`
sequence, identifies the focused test suite and CI prerequisites, and keeps
hardware qualification separate. Root README and image AGENTS point to the
same tested entry point.


## 2026-12-11 — Exact-head Carbide CI and RKNPU diagnosis

Carbide exact-head workflow [48917887057](https://github.com/HelaFaye/Carbide/actions/runs/48917887057) completed on `46fcb143107c946b68fa946ceb7a410e5e781b18`. The Gateway/ARM64 job passed: Go race/unit tests, `go vet`, linked-host credentials, systemd/service identity and GPU-device policy, source-pin policy, RK3588 NPU discovery/telemetry, Proxmox source planning, image-adapter and separate-clone launcher tests, fail-closed report-retention regressions, and the ARM64 cross-build. The Linux v6.18 RKNPU MODPOST job passed too: full `vmlinux` build, external AArch64 module link/MODPOST, zero MODPOST warnings. The module SHA-256 is `df38db497c2cabb3250e93fa0b7154a8d2e6a77a8c34a08ea9ed7abc58db6db1`; report artifact [16591588555](https://github.com/HelaFaye/Carbide/actions/runs/48917887057/artifacts/16591588555), uploaded ZIP SHA-256 `60db908e0cb125438e1c8443d7c4be628bd7dcfe3cc7cfd6e0bf834a603e2680`.

The overall workflow is failed only by the independent offline RKNPU ASan/UBSan MEM_SYNC regression. Cases 14, 15 and 16 return `-EINVAL` (`ret=-22`); the other 16 extracted cases pass. The current `rknpu_gem_sync_is_valid()` inline helper in the pinned external candidate rejects every zero-size range, but `rknpu_gem_sync_ioctl()` contains a no-op path specifically for validated empty ranges. This looks like a regression from the strict-range PR that also removed the earlier zero-size allowance; the earlier stress test and the newer extracted model disagree about the end-of-object zero-size case. Track source/API reconciliation and a mechanically source-tied regression in [Carbide issue #4](https://github.com/HelaFaye/Carbide/issues/4). Do not include this RKNPU candidate in the MI50 core image or call it hardware-qualified.

The test-gate implementation and launcher enforcement are CI-validated, but the standalone test gate has not been run on the maintainer's actual three clones. The SSD mount is absent in the GitHub-connected environment. Local patch validation, image assembly, rootfs audit, Orange Pi boot, MI50 KFD/HIP/parity and inference soak remain pending.

The recorded external containerd path is `$VOL/containerd-root`, not `$VOL/docker-root`. The runbook now requires independent verification with `scripts/inspect-containerd-root.py`; this tool checks the daemon selected by `dockerd`, while `docker info` reports the separate Docker data-root.


## 2026-12-11 — Maintainer-host pre-assembly gate completed

The maintainer pulled Carbide PR #3 branch `fix/rocminfo-runtime-integration`
to `68dea4e798ef7acc68988a17aad9d27dea8719eb`. The ordinary MI50
development checkout was dirty at `9f914dc40cf9bde2c99e839d32997ca0289c796c`
and contained an uncommitted change to
`scripts/build-rocm-arm64-cross.sh`; it was preserved. A detached worktree
was created at the exact Carbide MI50 gitlink
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`. A second detached worktree
was created at the exact OmniCortex gitlink
`c310dbcb5194d4208024ae04e85b53da75ee555b`. Both pinned worktrees were
clean.

The maintainer-host `scripts/build-local.sh test` completed successfully:
**29 test groups passed, zero failed**. The conditional CLR version-script
ABI test skipped because `MI50_CLR_SOURCE` is not populated before the later
HIP build stage. Full transcript:
`Carbide/build/test-reports/next-build-20261212T042240Z-415723.log`.
No image preflight, patch validation, ROCm rebuild or image assembly was
started by this test-only invocation.

The successful gate exposed a hygiene defect: Python tests emitted untracked
`__pycache__` directories under Carbide's `scripts/`, `server/tools/`
and `tests/`, so the subsequent strict clean-tree check correctly refused
to proceed. The test runner now exports
`PYTHONDONTWRITEBYTECODE=1` (commit
`0bb06b131c25e66f6819ef56488e9abb14af439f`) so Python-based tests should not
pollute source checkouts. Exact-head CI and a repeated maintainer-host gate
must verify this correction before proceeding.

The existing ROCm prefix was located under
`$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross`.
Its manifest records ROCm 6.3.3, Armbian ref
`db15c9ea657a9723dfb62d0c862d17a33987d12a`,
`MI50_REPO_SHA=bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, and
`PREFIX_INPUTS_SHA=1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
Both `target-rocm/bin/hipcc` and `target-rocm/bin/rocminfo` exist. The first
manual comparison command mistakenly used an over-escaped patch suffix
regex (`\\.patch`); its computed hash `332e99...` is invalid evidence and
must be discarded. Recompute with the correct ERE suffix `\.patch` or let
the MI50 image runner perform its authoritative prefix-input check.

Still pending: inspect/remove only the three known generated bytecode
directories after reviewing their contents; pull the test-hygiene commit;
rerun the local test gate and verify all three checkouts remain clean; verify
the active containerd root; run read-only patch/image preflights and the
authoritative full prefix-input-hash check. Do not rebuild ROCm unless that
check proves the cached prefix inputs differ.


## 2026-12-11 — Bytecode-safe gate verified on maintainer host

After pulling Carbide head `a928c7f7c1b097acaa454cb93afbac81fdeb5fde`,
the maintainer removed only the three inspected `__pycache__` directories
(their contents were exclusively `.pyc` files) and reran the full pinned
source gate. Result: **29 groups passed, zero failed**. The second transcript
is `Carbide/build/test-reports/next-build-20261212T050242Z-430430.log`.
The post-run `git status --short --untracked-files=all` output showed no
Python bytecode or other untracked test output. Carbide still reports
`M platform/mi50-arm` for its initialized submodule checkout; the separate
external MI50 and OmniCortex pinned worktrees were clean and matched their
gitlinks. The local test-only invocation made no Docker/containerd changes,
patch validation, ROCm rebuild or image assembly.

The existing ROCm prefix is present at
`$VOL/mi50-arm/build/ArmbianOPi5P/build/cache/mi50-arm64-cross`. Its
manifest records ROCm 6.3.3, Armbian ref
`db15c9ea657a9723dfb62d0c862d17a33987d12a`, original source
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, and legacy input fingerprint
`1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
Both `hipcc` and `rocminfo` exist and are AArch64 ELF executables.

Remote comparison of MI50 `bb2bcf5` to the Carbide pin `49580a3` shows
22 intervening commits and no change to
`scripts/build-rocm-arm64-cross.sh` (same blob SHA
`3406007f7d48ad4fbc6a96825ea6c94e24a7e24d`). The
`prefix_inputs_sha()` implementation in
`scripts/ci-build-mi50-resolute-image.sh` is also identical at both refs,
and the compare file list contains no referenced patch files. The remaining
compatibility problem is that the legacy hash includes absolute file paths;
the detached pin worktree path differs from the original source-root path.
Do not rebuild or discard the prefix. Reconstruct the legacy hash from the
two Git refs using the original path label (candidate roots include
`$VOL/mi50-arm` and the earlier MI50 image worktree names), compare it to
the manifest, and then implement/review a path-independent compatibility
fix in the MI50 image runner before preflight.

Current Carbide exact-head CI on `a928c7f7...`, run
[48933668380](https://github.com/HelaFaye/Carbide/actions/runs/48933668380):
Gateway/ARM64 passed; offline RKNPU sanitizer remains failed only on cases
14–16; Linux 6.18 MODPOST was still in progress at the latest inspection.


## 2026-12-11 — daemon-owned containerd root and MI50 pin update

The maintainer's live Docker inspection confirmed Docker's data root is
`$VOL/docker-root` and the containerd daemon selected by dockerd uses
`$VOL/containerd-root` (PID 409610). The external root is on the mounted
ext4 SSD. Carbide's launcher then failed while attempting to `cd` into the
containerd root. The path existed, but daemon-owned store permissions may
intentionally deny search access to the ordinary build user; path
canonicalization must not require entering the store.

Carbide commit `c3682d2c2217578cd924f200bf8778652d8a3692` switches the
launcher to Python `os.path.realpath()` for canonicalization, and
`7d0746dd94f04d333c27f2dbd629ed27919562eb` adds a regression with a
non-searchable mock containerd root. On exact-head CI run
[48934789013](https://github.com/HelaFaye/Carbide/actions/runs/48934789013),
the Gateway tests / ARM64 cross-build job passed, including all nine
local-build launcher tests and all three containerd root discovery tests.
The independent offline RKNPU MEM_SYNC sanitizer job still fails cases
14–16; the Linux 6.18 RKNPU MODPOST job was still running at the time this
entry was written. The MEM_SYNC failure remains isolated in issue #4 and is
not part of the MI50 core-image payload.

MI50 PR #9 now includes the same non-chdir path handling in
`scripts/mi50-docker-storage.sh` (`e4bbfc44e99758ac983cb393326eb3689b7bd34e`)
and a regression in `tests/test-mi50-containerd-storage.sh`
(`869820ec8d86703932b70bba48bc86e854b5738e`). Exact-head standard CI
[48934775978](https://github.com/HelaFaye/mi50-arm/actions/runs/48934775978)
passed all three jobs: the check suite, patched Linux 6.18 ARM64 AMDGPU TTM
object compile, and Ubuntu Resolute ARM64 image customizer. The containerd
storage regression passed and verified both the external image/snapshot
capacity checks and separate Docker metadata-root checks. Exact-head gfx906
workflow
[48934775963](https://github.com/HelaFaye/mi50-arm/actions/runs/48934775963)
also passed the gfx906 HSACO/bitsandbytes HIP compile and x86-64/AArch64
libdrm experiments. Its physical-MI50 job was skipped; no physical MI50
runtime qualification is implied.

Carbide's immutable MI50 gitlink is updated to
`869820ec8d86703932b70bba48bc86e854b5738e`, the exact reviewed MI50 PR #9
head, after its standard and gfx906 CI completed successfully. The
non-searchable-root handling is now present in both layers. Local patch-only
validation has not yet been rerun against this updated pin.

The cached ROCm prefix remains unchanged and must not be discarded or
rebuilt. Its path-sensitive legacy input fingerprint still has not been
reproduced. The earlier candidates omitted the initialized submodule's
historical absolute source path:
`$VOL/Carbide/platform/mi50-arm`. Test that path as the next historical
label against the manifest value before designing any compatibility override.
Do not begin image assembly until the authoritative prefix input digest is
validated.


## 2026-12-11 — local test gate stopped at sudo precondition

The maintainer updated the existing Carbide checkout to
`62e8feb96c62dcb9e2ad2c90b7c53cb32da3542e`, the MI50 detached source
worktree to `869820ec8d86703932b70bba48bc86e854b5738e`, and verified
OmniCortex at `c310dbcb5194d4208024ae04e85b53da75ee555b`. The local
launcher accepted all three paths and exact gitlinks.

The standalone test gate then stopped immediately at its prerequisite check:
`sudo -n true` failed because the interactive sudo ticket had not been
refreshed. No test groups ran and no source/image build operations were
started. This is an invocation prerequisite, not a failed systemd assertion
or regression in the new containerd-root handling. Run `sudo -v` followed
by `sudo -n true`, then rerun test mode. The local runbook's standalone
test command now includes this refresh explicitly.

Carbide exact-head workflow [48935369398](https://github.com/HelaFaye/Carbide/actions/runs/48935369398)
has Gateway/ARM64 cross-build passed, the known independent offline RKNPU
MEM_SYNC sanitizer failure, and Linux 6.18 RKNPU MODPOST still in progress
at the last check. The RKNPU result is tracked in issue #4 and does not
affect the MI50 core-only image payload.

Next local steps remain: rerun the 29-group test gate after refreshing sudo,
then retry patch-only validation with the external containerd root. Preserve
the ROCm prefix and do not enter image mode until its legacy fingerprint has
been reproduced and accepted by a fail-closed compatibility check.


## 2026-12-11 — exact pinned-source test gate passes on maintainer host

The maintainer refreshed sudo and reran the standalone test-only mode against
the exact Carbide, MI50 and OmniCortex gitlinks. Result: **29 test groups
passed, zero failed**. The report is
`Carbide/build/test-reports/next-build-20261212T052556Z-435520.log`.

Exact source inputs:

- Carbide: `62e8feb96c62dcb9e2ad2c90b7c53cb32da3542e`
- MI50: `869820ec8d86703932b70bba48bc86e854b5738e`
- OmniCortex: `c310dbcb5194d4208024ae04e85b53da75ee555b`

The CLR version-script regression was conditionally skipped because
`MI50_CLR_SOURCE` is not set before the later HIP build stage. The two
OmniCortex pytest groups passed with an upstream AnyIO deprecation warning.
All 29 groups passed; there were no test failures. Test-only mode explicitly
did not inspect or change Docker/containerd and did not run patch validation,
ROCm compilation or image assembly.

MI50 PR #9 is still open at exact head
`869820ec8d86703932b70bba48bc86e854b5738e`. Its exact-head standard CI
`48934775978` and gfx906 compile CI `48934775963` both passed. The
self-hosted physical-MI50 job was skipped; these results are not hardware
qualification.

Carbide documentation-inclusive exact-head workflow
[48936060532](https://github.com/HelaFaye/Carbide/actions/runs/48936060532)
has the Gateway/ARM64 job passed, including the integration, Proxmox source
plan and cross-build tests. Its independent offline RKNPU sanitizer job
still fails MEM_SYNC cases 14–16; Linux 6.18 RKNPU MODPOST remained in
progress at the latest inspection. Keep that issue separate from the MI50
core-only image; it is tracked in Carbide issue #4.

Next: run the wrapper's patch-only mode with the verified active
`$VOL/containerd-root`. Patch mode performs `patch --check-only` followed
by the Armbian kernel-patch action; it does not rerun the standalone test
gate, compile the kernel, rebuild ROCm or assemble the image. After patch
validation, reproduce the cached ROCm prefix's legacy
`PREFIX_INPUTS_SHA=1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`
using the initialized submodule's historical path label
`$VOL/Carbide/platform/mi50-arm`. Do not enter image mode until that
fingerprint is reconciled with the pinned source inputs.

## 2026-12-11 — Armbian patch validation correction and prefix fingerprint reconstruction

The first maintainer-host `patch` attempt reached Armbian's interactive
`kernel-patch` authoring prompt. Repeated `No changes detected` messages
followed by Ctrl-C are not a patch-stack pass or failure report. MI50 PR #9
now uses Armbian's noninteractive `kernel-patches-to-git` command instead,
explicitly clears `PUSH_TO_GITHUB` and `PUSH_TO_REPO`, and validates the
resulting ANSI log with
`scripts/verify-armbian-kernel-patch-log.py`. The verifier requires the
pinned kernel/family and patch-only completion markers, and rejects
individual failure messages, Armbian's failed-patch summary and the former
interactive authoring prompts. Seven synthetic success/failure/ANSI
regression fixtures run in the normal MI50 CI workflow.

The exact MI50 PR #9 head is now
`46664ce4673380a3769e8a6312a70e5d61eeae7e`. Exact-head standard CI run
[48939049535](https://github.com/HelaFaye/mi50-arm/actions/runs/48939049535)
passed its full checks job, Linux 6.18 ARM64 AMDGPU TTM compile and native
Resolute ARM64 customizer. The gfx906 compile workflow
[48939049536](https://github.com/HelaFaye/mi50-arm/actions/runs/48939049536)
was still initializing its container job at the time of this update; the
self-hosted physical-MI50 job remains skipped. These are build/test results,
not physical hardware qualification.

The legacy prefix digest has now been independently reconstructed. For
original MI50 source commit
`bb2bcf53f050b7adf52b3c5dbab5717b949ca95b`, hashing the build script and
its nine referenced patch files with the historical source-path label
`$VOL/Carbide/platform/mi50-arm` reproduces exactly
`PREFIX_INPUTS_SHA=1618131bceac213eb64fc629db9b94f96b59c70263f8f27f15f943030f67051c`.
The original-to-current comparison spans 27 commits and reports no changes
to the build script or any of those nine patch files. Therefore the recorded
hash is explained by its historical absolute path; the source inputs
themselves remain byte-identical at MI50 pin
`46664ce4673380a3769e8a6312a70e5d61eeae7e`.

Carbide's MI50 gitlink is advanced to that exact MI50 PR head. Do not enter
image mode yet: the MI50 runner must first gain a tested, fail-closed way to
validate this legacy path-sensitive manifest from the detached source
worktree without rewriting the prefix manifest or rebuilding ROCm. The
corrected noninteractive patch-only run must also complete on the maintainer
host before image assembly.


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


## 2026-12-12 — live Armbian patch-only result and cleanup hardening

The maintainer-host Armbian run completed with the noninteractive
`kernel-patches-to-git` command against framework commit
`db15c9ea657a9723dfb62d0c862d17a33987d12a`. Its retained log is
`output/logs/log-kernel-patches-to-git-cdff9771-d0a7-45e2-97a1-4f1f10e6cf2d.log.ans`
under the dedicated clean Armbian workspace. The user-provided inspection
shows 273/273 patches applied, the exact Linux 6.18.67 source commit
`18432203ad73e7a43af5a25973d8c8f0746a8121`, the expected RK3588 family
override, the empty CAN override skipped, and the
`PATCH_ONLY is set, stopping.` / `Done patching kernel` completion markers.
No individual patch-application failure indicators were found.

Armbian reports 11 `needs_rebase` entries (offset/fuzz warnings), plus
`not_mbox` and `archeology_failed` metadata warnings on the MI50 GTT
patch. These are not failed applications. The full patch-log verifier still
needs to be run against this retained host log using the updated MI50
checkout before image assembly. The temporary `.tmp` tmpfs was subsequently
unmounted successfully after refreshing sudo; the Armbian compatibility
source patch had already been reversed.

MI50 PR #9 now includes cleanup hardening at
`bb0945d771e8903025744ffed429bd932cf70f3d`: interactive image builds refresh
sudo before starting, cleanup can refresh an expired ticket and retry the
unmount when a terminal is available, and the Armbian source compatibility
patch is not reversed while its tmpfs remains mounted. Exact-head MI50 CI is
queued; do not use this new pin for image assembly until that CI passes.

The Carbide MI50 gitlink is advanced to this exact MI50 revision. The existing
ROCm 6.3.3 prefix remains unchanged and must pass the strict read-only legacy
provenance verifier. The next host sequence is: update the local pinned
worktree, rerun the expanded 31-group cross-repository gate, verify the
retained Armbian log, run image-mode preflight and prefix verification, then
assemble and audit the image. Do not rebuild ROCm or start another patch
stack run merely to validate the wrapper changes.


### Cleanup regression correction — current MI50 pin

The first cleanup-hardening commit exposed an incorrect variable name in
its new static regression assertion. That assertion has been corrected in
MI50 commit `1b9d132ca02089ed0f4c887a32fdbbf750e3eaa2`; the MI50 PR head
is now this exact revision. The correction changes only the test assertion.
MI50 standard and gfx906 checks have restarted on this head. Carbide's MI50
gitlink is updated to this corrected exact SHA; hold the local image build
until both source CI runs have finished successfully.


## 2026-12-13 — MI50 PRs reconciled and merged to platform main

MI50 branch analysis found that the previous GitHub default branch was
`claude/wonderful-mendel-d4h4r7`, not `main`. A new explicit `main` branch
was created from that already-integrated base. The default-branch setting was
not changed.

The compatible image-build and runtime-diagnostics work was integrated in
two steps:

- MI50 PR #8 merged as `7d5a2dd5d764bcd16cf96e10a40df37e3ac77455`. It adds
  the 6.18.67 HDMI follow-up patch
  `rk3588-1302-mi50-drm-rockchip-dw-hdmi-qp-attach-hdmi-connector.patch`,
  which changes the stale connector argument to `hdmi->connector` while
  preserving the 6.18.67 `drm_connector_attach_encoder()` call. It also
  retains the sparse ext4 disk-backed Armbian `.tmp` default, early loop
  device creation, long-build sudo keepalive, and exact kernel-package build
  log provenance.
- MI50 PR #9 was reconciled with PR #8 and merged as the two-parent commit
  `6810a56500001575faf5e8deee8e5e76aedd1774`. Its parents are the PR #8
  merge `7d5a2dd5d764bcd16cf96e10a40df37e3ac77455` and reconciled PR #9 head
  `c29b836813607673af683333d540754d360ad1f3`. The reconciliation preserves
  the disk-backed workspace and kernel evidence checks, fail-closed
  `kernel-patches-to-git` verifier, ANSI-stripped log checks, privileged
  daemon-owned containerd path resolution, path-independent prefix
  provenance, rocminfo/KFD diagnostics, and sudo cleanup protections.

On the exact reconciled source head, hosted standard CI passed the complete
checks suite; the ARM64 AMDGPU TTM object, native Resolute ARM64 customizer,
and x86-64/AArch64 libdrm builds passed. The gfx906 HSACO and bitsandbytes
HIP backend compile passed on the reconciled PR head and on the candidate
merge tree; a duplicate main-push instance was still in container
initialization at the last check. Physical-MI50 CI was skipped.

Carbide's `platform/mi50-arm` gitlink is now synchronized to
`6810a56500001575faf5e8deee8e5e76aedd1774`. OmniCortex remains at
`c310dbcb5194d4208024ae04e85b53da75ee555b`. Carbide PR #3 remains open
against `feat/arm64-platform-image-build`; its integration work is not
promoted to Carbide `main` because the full standalone image/product
composition is not complete.

No local image build, image checksum/audit, Orange Pi boot, MI50 PCIe/KFD
probe, HIP workload, parity run, or inference soak is claimed by these
source/CI merges. Preserve the existing ROCm 6.3.3 prefix and validate its
provenance read-only before image-only assembly; do not rebuild ROCm merely
because the image-builder commit changed.


## 2026-12-13 — final merged MI50 CI and Carbide integration status

The MI50 two-parent merge `6810a56500001575faf5e8deee8e5e76aedd1774`
is now on the explicit `main` branch. Its main-push CI completed successfully:
the standard regression suite, Linux 6.18 ARM64 AMDGPU TTM object, Resolute
ARM64 image customizer, x86-64 and AArch64 libdrm compiles, and gfx906 HSACO
plus bitsandbytes HIP backend compile all passed. The self-hosted physical
MI50 workflow was skipped.

Carbide PR #3 has been updated at
`f1fc9f48f3b35e1de245a9fdcdd7316592ece8c6`, with the MI50 gitlink set to the
merged platform commit and OmniCortex unchanged. Its Gateway/ARM64 cross-build
job passed. The independent offline RKNPU regression job still fails only
MEM_SYNC cases 14–16 (`ret=-22`); the pinned Linux 6.18 RKNPU MODPOST job
was still running at this final check. Keep that driver issue separate from
the MI50 image fix; PR #3 remains open against its feature base branch and is
not merged into Carbide `main`.

No local image assembly, final rootfs audit, Orange Pi boot, or physical MI50
PCIe/KFD/HIP qualification has been performed by these GitHub source/CI
updates.

## 2026-12-13 — consolidated integration candidate

The candidate tree combines the full Carbide diagnostics/platform-image integration stack with the OpenAI-compatible linked-host helper and exact-key tests from current `main`. Source gitlinks are MI50 `6810a56500001575faf5e8deee8e5e76aedd1774` and OmniCortex `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829`. The candidate does not claim a physical image build, Orange Pi boot, or MI50/KFD/HIP runtime qualification.

Exact-head run `49087882821`: Gateway/ARM64 cross-build passed; Linux 6.18 RKNPU candidate MODPOST passed; the separate ASan/UBSan offline RKNPU regression failed cases 14–16 (`ret=-22`) as tracked in issue #4. The failure is an unresolved empty-range MEM_SYNC contract mismatch, not an MI50 regression. Preserve the failed evidence and do not mark the overall workflow green.


## RKNPU candidate CI isolation — 2026-12-13

The pinned external RK3588 RKNPU driver candidate is not part of the MI50 core image. Its Linux 6.18 AArch64 module/MODPOST build and extracted offline sanitizer tests now run through the manual-only `.github/workflows/rknpu-candidate.yml` workflow rather than the core Carbide CI gate. This keeps the validation runnable and its failures visible without making an unrelated external driver block the Carbide product integration. The offline MEM_SYNC model still fails cases 14–16 (`ret=-22`) on pinned source `a6bcdb120b8a21255c6520f0504a13a5d37b9045`; issue [#4](https://github.com/HelaFaye/Carbide/issues/4) remains open. Do not describe this candidate as approved or hardware-qualified.

## OmniCortex pin update — merged 2026-12-13

Carbide PR #5 advanced `workbench/omnicortex` from `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` to
`adf932704803756dd7126d66b8dcafc95187be29` (88 commits ahead, zero behind) and merged at `da52af1f6e1e1ef0b9be9d84c9884d73de3bc843`.
OmniCortex exact-main workflow [49092917875](https://github.com/HelaFaye/OmniCortex/actions/runs/49092917875),
Carbide PR-head workflow [49114792678](https://github.com/HelaFaye/Carbide/actions/runs/49114792678),
and Carbide post-merge workflow [49114979828](https://github.com/HelaFaye/Carbide/actions/runs/49114979828)
passed. The change preserves the submodule boundary and leaves the MI50
gitlink untouched. No physical accelerator or complete image qualification
is claimed.


## 2026-12-16 — MEM_SYNC empty-range regression fix candidate

Carbide issue #4 was traced to a contract regression in the pinned GPL
candidate `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`.
PR #8 documents successful no-op semantics for valid zero-length ranges,
including the exact object end. PR #12 removed the oversize compatibility
fallback that also handled zero-length requests, but the inline validator
continued to reject `size == 0`. The source's ioctl early return for a
validated empty range was therefore unreachable. The older stress test marks
the end-boundary zero-length case informational, not as an expected failure.

Added a Carbide-owned patch candidate:
`patches/rknpu/0001-memsync-allow-empty-in-range.patch`. It removes only the
`!size` condition from `rknpu_gem_sync_is_valid()`, preserving the
overflow-safe offset/range checks and strict rejection of nonempty over-range
requests. No third-party driver branch or commit was changed.

Added `scripts/ci/test-rknpu-mem-sync.py`, which extracts the production
ioctl function, production range validator and sync/memory enums from the
pinned source. It replaces only kernel/DRM service dependencies with test
doubles and runs 19 original ioctl cases, one added strict-overrange ioctl case, and eight direct validator boundary cases
under ASan/UBSan. The focused candidate workflow applies the patch before
the offline test suite; the separate Linux 6.18 AArch64 module/MODPOST script
applies the same patch and records its SHA-256 in the build manifest.
The candidate workflow now runs on focused pull requests touching these
files, while remaining outside routine core-image CI.

At this documentation update, the exact-head candidate workflow has not yet
completed. Do not report the 28-case sanitizer harness, module build, or
MODPOST as passing until their logs confirm it. No module load, NPU runtime
API, model execution, numerical correctness, performance, thermal, or
physical Orange Pi qualification is claimed.


## 2026-12-17 — correct Armbian current-kernel patch source and add exact-stack CI

A source audit found that the previous follow-up referenced the wrong
Armbian patch directory. For Orange Pi 5 Plus `current`, pinned framework
`armbian/build@db15c9ea657a9723dfb62d0c862d17a33987d12a` maps
`rockchip-rk3588` to `LINUXFAMILY=rockchip64` and
`KERNEL_MAJOR_MINOR=6.18`. The actual patch directory is
`patch/kernel/archive/rockchip64-6.18`. Its pinned contents are 217
non-empty root-level `.patch` files, no `series.conf`, plus
`dt/` and `overlay/` directories. Armbian's patcher applies regular
patches in filename order and processes the bare device-tree inputs from
`0000.patching_config.yaml`.

The earlier reference to `rockchip-6.18/series.conf` and 114 active
patches applies to another directory and is not the OPI5+ current target.
That earlier reference is superseded for this target; old logs/results remain
historical and are not silently re-labelled.

The immutable base chosen for the reproducible exact-stack test is
`gregkh/linux@2c7bb1d0212c23234a9f85123eb7a36eecc76776` (Linux 6.18.66,
2026-11-30). The stable `linux-6.18.y` branch had advanced to 6.18.68 by
2026-12-14; a build manifest must therefore record the resolved kernel SHA
rather than imply the framework's branch name is itself an immutable pin.

Added `scripts/ci/build-rk3588-rknpu-armbian-current.sh` and
`.github/workflows/rknpu-armbian-current.yml`. The script checks out the
pinned Armbian framework, stable kernel and external candidate; invokes
Armbian's actual `lib/tools/patching.py` for
`archive/rockchip64-6.18`; applies the Carbide MEM_SYNC patch to the
external driver; resolves the pinned Armbian current config; then builds
`vmlinux`, checks built-in symbol exports and compiles the external module
with strict MODPOST. The report will hash the framework, root patch files,
patch configuration, bare DT/overlay inputs, patcher transcript, config,
kernel, driver, Carbide patch and module.

At this note the exact-stack workflow has started on the latest PR head,
but its patcher/build result is not yet known. The prior sanitizer result
remains 28/28 passing; that does not substitute for this kernel build or
hardware qualification.


## 2026-12-17 — strict single-owner NPU discovery preflight

Extended `scripts/probe-rk3588-npu.py` to report aggregate NPU driver
ownership across all detected platform devices. The summary distinguishes
`single-owner`, `mixed`, `partially-bound`, `unbound` and
`not-detected`, and records the owner names, unbound count and device count.

Added `--require-driver-owner rknpu|rocket` and
`--expect-device-count N`. For the OPI5+ RK3588 three-core topology, the
vendor-driver preflight is:

```bash
python3 scripts/probe-rk3588-npu.py \
  --require-driver-owner rknpu --expect-device-count 3
```

It returns 3 when the requested single driver does not own every detected
NPU core and 4 when the detected NPU platform-device count differs. The
probe remains read-only; it does not bind/unbind or load either driver.
Offline tests cover all three cores bound to RKNPU, mixed RKNPU/Rocket plus
an unbound core, and an incomplete core count. CI on this newest change is
pending. This gives the future board smoke test a fail-closed ownership
check; it does not itself prove the driver works.


## RKNPU Armbian validation harness follow-up — 2026-12-17

The latest exact-stack run [49984343289](https://github.com/HelaFaye/Carbide/actions/runs/49984343289) completed the pinned Armbian patch stack, kernel build, RKNPU external module build and MODPOST. It then failed in the auxiliary ARM64 QEMU initramfs helper compilation: the workflow installed the cross compiler but omitted `libc6-dev-arm64-cross`, so the compiler fell back to incomplete host headers and could not find `bits/wordsize.h`.

Added `libc6-dev-arm64-cross` to the workflow's explicit dependencies. The updated workflow is committed at the current PR head; a new exact-head run is required before claiming QEMU module smoke success. The previous run does **not** demonstrate a MODPOST failure: its RKNPU module reached `LD [M] rknpu.ko` and MODPOST successfully. It also does not establish RK3588 NPU emulation; QEMU uses generic ARM64 `virt`.

## 2026-12-17 — QEMU default-NIC ROM dependency removed
 The exact QEMU argument vector is also retained as `qemu-command.txt`; `build-manifest.json` records its SHA-256 so the no-network invocation is part of the reproducible report.

The exact Armbian current-kernel run [50010547940](https://github.com/HelaFaye/Carbide/actions/runs/50010547940) completed:
- pinned Armbian patch-stack application;
- Linux 6.18.66 kernel/vmlinux build;
- external RKNPU module link and both MODPOST passes;
- ARM64 Image generation.

It then failed when QEMU tried to open `efi-virtio.rom`. The smoke command had specified no networking configuration. QEMU's current command-line manual documents that, when no networking option is supplied, it creates a default user-mode network backend and NIC; `-nic none` explicitly disables that default. The initramfs test only uses a serial console and no networking, so `scripts/ci/test-rknpu-qemu-module.sh` now passes `-nic none` and the build manifest records that no network devices are configured.

Reference: https://www.qemu.org/docs/master/system/qemu-manpage.html#network-options

A new exact-head run is required. Until that run passes, the QEMU module insertion/removal test remains pending. This is generic ARM64 QEMU `virt` testing only; it does not emulate an RK3588 NPU or validate physical NPU operation.

## 2026-12-17 — licensing scope and source register

Reviewed Carbide `main@22e7b54505882eabc915bf516d6f801cd512cdea`, the current MI50/OmniCortex gitlinks, and open RKNPU/LittleBit candidate PRs. Added `docs/LICENSING.md` and `docs/THIRD_PARTY_INVENTORY.md` on a documentation-only branch.

The proposed Apache-2.0 scope is limited to cleared Carbide-owned integration code. The MI50 gitlink remains `6810a56500001575faf5e8deee8e5e76aedd1774`; OmniCortex remains `adf932704803756dd7126d66b8dcafc95187be29`. Neither is re-licensed by Carbide. PR #6's driver patch remains GPL-derived; PR #7's LittleBit research POC and model/checkpoint provenance are separate unresolved release gates.

No root `LICENSE`, SPDX tags, `.reuse/dep5`, model files, SDK files or firmware were added. No full image SBOM or artifact notice bundle has been generated. The licensing/provenance follow-up PR #9 was merged to `main` at `bce650b4e8456cba669b502f423704e740f067c5`; exact-head CI run [50036067090](https://github.com/HelaFaye/Carbide/actions/runs/50036067090) passed. Implementation PRs #6 and #7 remain separate, open work. Next: complete rights clearance, then generate machine-readable SPDX/REUSE metadata only for files with verified scope.


## 2026-12-17 — refreshed licensing baseline and PR references

Refreshed `docs/LICENSING.md` and `docs/THIRD_PARTY_INVENTORY.md` to identify current `main@22e7b54505882eabc915bf516d6f801cd512cdea`. Corrected the open RKNPU PR #6 head to `f415d08af61239a1355e0ca695ad8e1632ede985`; PR #7 remains separately classified as a LittleBit CPU/operator research candidate. The Apache-2.0 proposal remains limited to rights-cleared Carbide-owned code. No root license, SPDX/REUSE headers, model/SDK assets, SBOM or notice bundle was added. PR #9 merged at `bce650b4e8456cba669b502f423704e740f067c5`; exact-head CI run `50036067090` passed. No project-wide license grant was created.


## 2026-12-17 — separate license conditions and CI closeout

The licensing closeout branch now makes the boundary between Carbide-owned candidate code and independently licensed inputs explicit in `docs/LICENSING.md`. It distinguishes the MI50 and OmniCortex gitlinks, GPL-2.0 RKNPU driver work, LittleBit CC BY-NC source/checkpoint, Qwen3 base-model terms, Rockchip vendor material, and image/package/firmware conditions. It also records the current Anthropic Consumer, Commercial and Service Specific Terms cross-check; Git attribution does not prove the applicable service contract or copyrightable human authorship.

The documentation branch head `3dbd790b9da6ea85adaaaca1adc0419f0ef02f76` passed Carbide CI run [50040006799](https://github.com/HelaFaye/Carbide/actions/runs/50040006799), including gateway tests and the ARM64 cross-build.

Carbide PR #7's LittleBit README was separately clarified on head `c6e519df51a7d5f93c53b7d07d3510a58c004840`: upstream source and checkpoint CC BY-NC conditions are distinct from the local POC source, which has no operative license grant at this baseline. The PR remains draft. GitHub reported it not mergeable against current main at this check; no rebase or merge was performed. No root license or SPDX/REUSE metadata has been added.


## 2026-12-16 — LittleBit factorized RKNPU CPU POC opened

Created isolated research branch research/littlebit-rknpu-poc from Carbide
main 9043749dd13d5e804a6d5bbeadf9f54cee7fb039, separate from RKNPU driver
PR #6. The first implementation contains:

- NumPy decoding for official LSB-first packed ±1 factors.
- Scale-folding for the main and optional residual LittleBit paths.
- Unfolded, folded two-matmul, and dense diagnostic CPU references.
- A local single-layer Safetensors extractor with no Hub downloader,
  Transformers model-code execution, or pickle loading.
- Synthetic CPU parity tests and a dedicated lightweight GitHub Actions job.

This stage does not run the actual checkpoint, create a quantized RKNN
artifact, call an NPU runtime, or prove hardware execution. The target model
is a non-commercial CC BY-NC 4.0 research checkpoint, described by its card as
an early 0.5-epoch artifact. Do not bundle it into any Carbide release.

Pending evidence: exact-head CI, real checkpoint extraction on an authorized
local copy, working-set measurements, runtime/SDK licensing, INT8 operator
mapping, and physical Orange Pi 5 Plus validation.


## 2026-12-16 — LittleBit POC CI and RKNN MatMul review

Exact LittleBit POC workflow run 49987242788 passed on head
33a5e1d733cbac99df7734b7e4cbc8b556d2e0f2. Exact Carbide Core CI run
49987242775 also passed, including all gateway regression tests, NPU
discovery/probe/telemetry tests, Proxmox tests and ARM64 cross-build.

Additional API review found a direct RKNN MatMul C API with RK3588 support
and documented FP16/INT8/INT4 variants. This supports proceeding to a minimal
C/C++ conformance harness after runtime version and licensing are verified.
However, public issue #550 is still open and reports all-zero per-channel
and per-group INT8 quantized outputs on RK3588 runtime 2.3.2/2.4.2a2. Do not
depend on those modes yet. The current vendor header is explicitly marked
confidential/proprietary; it must not be vendored or bundled without explicit
permission. No direct MatMul runtime or board execution has occurred.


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


Host CI for the harness is pending at this commit. The mock adapter is
software-only; no SDK or physical NPU evidence is inferred.


## 2026-12-16 — SDK-external MatMul harness host gate passed

Carbide PR #7 head `2b022605b7535e01f0b8354332f44d8c38c24bcc` passed the
focused LittleBit workflow [49989437777](https://github.com/HelaFaye/Carbide/actions/runs/49989437777)
and full Carbide Core CI [49989437807](https://github.com/HelaFaye/Carbide/actions/runs/49989437807).

The focused job compiled the Python POC and C++ adapter harness with
`g++ -std=c++17 -O2 -Wall -Wextra -Werror -pedantic`, built the CPU-only
mock shared library, and passed all seven tests: five packed-factor/
factorization tests and two adapter conformance tests. The C++ tests check
standalone INT8xINT8->INT32 raw accumulator equality with CPU, the
two-stage LittleBit-shaped path against the FP32 reference under its 3.5%
relative RMS gate, and rejection of host mock metadata by `--require-rknn`.

An earlier focused attempt on commit `e05419f` failed during C++ compilation.
Its Python subprocess wrapper had captured compiler stderr without reporting
it, so the exact compiler diagnostic was not retained in the job log. The
test wrapper now includes the full command/stdout/stderr in any future
compile failure, and adjacent unbraced loops were rewritten as separate
blocks. The subsequent exact-head compile and runtime tests passed.

The full Core CI on `2b022605` passed, including Gateway/race tests, static
analysis, systemd/source-pin/NPU probe/telemetry and Proxmox source-plan
coverage, image/launcher checks and ARM64 cross-build.

This evidence validates the Carbide adapter ABI, CPU mock, and deterministic
numerical fixtures only. No Rockchip SDK was linked, no runtime call was
made, no device node or NPU driver was accessed, and no Orange Pi hardware
was tested. The next gate remains an authorized local SDK/runtime, official
v2.5.0 Linux ARM64 demo, local vendor bridge and independent physical NPU-use
evidence.


## 2026-12-16 — PR #7 exact-head validation and hardware runbook

Carbide PR #7 remains open and draft on branch
`research/littlebit-rknpu-poc`, head
`c62f73a2d79b2fd085ca06e6ff64ac6f989e1b1f`, based on main
`9043749dd13d5e804a6d5bbeadf9f54cee7fb039`.

Exact-head GitHub Actions:
- Focused LittleBit RKNPU operator POC
  [49989716433](https://github.com/HelaFaye/Carbide/actions/runs/49989716433):
  completed successfully.
- Carbide Core CI
  [49989716429](https://github.com/HelaFaye/Carbide/actions/runs/49989716429):
  completed successfully.

The branch remains separate from driver/MEM_SYNC PR #6. No main-branch,
MI50 or OmniCortex pin change was made by this POC. The 7 focused tests
exercise packed-factor CPU references, C++ host-adapter conformance and
mock rejection; the Core workflow includes the existing ARM64 cross-build.
These are host/CI results only.

The LittleBit README now records the exact official v2.5.0 Linux MatMul demo
build and Orange Pi 5 Plus INT8xINT8->INT32 smoke commands, plus the minimum
runtime/driver/hash/log evidence to retain. SDK material remains external.
The official MatMul header's confidentiality notice and SDK agreement remain
a hard authorization gate. A successful vendor demo would still not qualify
the Carbide adapter or prove process-specific NPU placement.

No SDK-backed test, physical Orange Pi run, LittleBit checkpoint extraction,
NPU correctness/performance, power or thermal result is claimed.


## 2026-12-16 — physical dual-accelerator qualification test authored

Added a combined operator-run qualification harness on PR #7:
- `scripts/research/littlebit_rknpu/run_hardware_qualification.py`
- `scripts/research/littlebit_rknpu/mi50_hip_qualification.cpp`
- `scripts/research/littlebit_rknpu/test_hardware_qualification.py`

The runner requires Orange Pi 5 Plus ARM64 identity and >=12 GiB visible RAM,
a bound RK3588 NPU driver, the official authorized Rockchip INT8xINT8->INT32
demo, and optionally an externally built authorized Carbide RKNPU adapter. The
official vendor demo itself is monitored for process-specific NPU device
descriptors. When the adapter is supplied, the runner also compiles and runs
the existing Carbide MatMul/LittleBit conformance harness and samples that
process's NPU descriptors. Without an adapter, it can still complete the
vendor-demo plus MI50 bring-up and reports PARTIAL rather than claiming
LittleBit adapter qualification.

It separately compiles an ARM64 HIP kernel for gfx906. The HIP program checks
that the runtime identifies an MI50 with >=28 GiB VRAM, executes standalone
INT8 MatMul and both LittleBit-shaped MatMuls on the GPU, and compares raw
INT32 accumulators exactly against CPU references. It also checks the
dequantized two-stage output against the FP32 reference at <=3.5% relative
RMS. The runner requires the HIP process to open /dev/kfd and a DRM render
node. No rocBLAS dependency is introduced.

The runner records board/kernel inventory, NPU probe and telemetry, runtime
and binary hashes, command/compiler logs, optional rocminfo/rocm-smi/lspci
output, and a JSON qualification report. It does not change device settings,
driver state, permissions, firmware, or boot configuration. It does not
claim simultaneous accelerator operation, unified memory, full model
performance, or thermal qualification.

Important compatibility caveat checked against AMD's current ROCm system
requirements: MI50/gfx906 is listed unsupported by current official ROCm
distributions. The custom gfx906 ARM64 build remains experimental. The
physical HIP test can establish only that the exact installed local stack
executes this kernel correctly on this card.

No physical hardware has been run from this environment. The test is
authored, not hardware-qualified; its CI/helper tests are pending.


## 2026-12-16 — dual-accelerator test host CI validation

The combined Orange Pi 5 Plus + MI50 qualification runner is implemented on
PR #7. Its source/test implementation head was
`0a021e388769ab0a91d915105ccf669a82fe57d4`.

Exact-head CI:
- LittleBit RKNPU operator POC
  [49998108003](https://github.com/HelaFaye/Carbide/actions/runs/49998108003):
  passed. All 9 tests passed: five packed-factor tests, two C++ adapter/mock
  tests, and two hardware-runner helper tests. Python compilation and
  extractor CLI checks passed.
- Carbide Core CI
  [49998107934](https://github.com/HelaFaye/Carbide/actions/runs/49998107934):
  passed, including the ARM64 Linux cross-build.

These are host CI results. CI does not compile the HIP source with an
ARM64 gfx906 ROCm toolchain and does not execute the runner on hardware.
The MI50 HIP source, Rockchip demo, and real-adapter process remain
operator-run physical gates. No physical board result is claimed.

The first hardware run can omit `--rknn-adapter`; if the vendor demo and
MI50 HIP checks pass it reports `PARTIAL`, explicitly leaving the Carbide
LittleBit adapter unqualified. Full `PASS` requires an authorized external
adapter and process-specific NPU descriptor evidence.


## 2026-12-16 — six-character hardware test command

Added `cbtest` and `install-cbtest.sh` under
`scripts/research/littlebit_rknpu/`. One-time setup on the Orange Pi:

```sh
bash scripts/research/littlebit_rknpu/install-cbtest.sh /path/to/rknn_matmul_api_demo_Linux
```

Thereafter invoke `cbtest` (6 characters) from any terminal/current
directory. The installer records the demo path in the user's config,
installs the command under `~/.local/bin`, and reports if PATH setup is
needed. The launcher accepts normal runner flags, including
`--rknn-adapter`. It does not rebuild Carbide or the vendor demo; it
compiles only the small HIP qualification kernel and, optionally, the
adapter harness. GitHub Actions syntax-checks both shell scripts.


## 2026-12-16 — hardware test repeat-run and gate hardening

PR #7 follow-up: the MI50 HIP executable now uses an external content-addressed
cache keyed by compiler identity/version, flags and source SHA-256. Matching
binaries are reused; changed inputs rebuild. The NPU telemetry default is
reduced from 90 to 10 seconds and is awaited only after accelerator work, so
it no longer serializes MI50 compilation/execution. The runner requires
exactly three RK3588 NPU platform devices, all bound to `rknpu`, and at least
14 GiB visible system RAM for the requested 16 GB board configuration. The
JSON report records Git dirty state/diff hash, helper script hashes, HIP cache
status and binary hash. A cache-reuse unit test was added. These are code
changes only; exact-head CI and physical board testing remain required.


## 2026-12-19 — RK3588 RKNPU QEMU boot ROM collision diagnosis

The pinned `clanker-rkqemu` direct-kernel boot path sets `rk3588_bootinfo.loader_start = 0`, leaves `smp_loader_start` zero-initialized, and does not configure QEMU's PSCI conduit or a board-specific secondary boot handler. Generic QEMU ARM boot code therefore writes both the primary `bootloader` and default `smpboot` blobs at address zero when `-smp 8` is requested. The ROM-overlap error occurs before guest execution; the initramfs, patched kernel and RKNPU module had already been built.

The smoke test is now explicitly single-vCPU: QEMU uses `-smp 1`, Linux receives `maxcpus=1 cpuidle.off=1`, and the initramfs verifies `_SC_NPROCESSORS_ONLN == 1` before testing RKNPU module registration and VirtIO PCI enumeration. This avoids asking the fork to synthesize an SMP/PSCI path it does not provide in direct-kernel mode. It does **not** validate RK3588 SMP, PSCI, CPU idle, physical NPU compute, DMA execution, or physical hardware. The production DTB and RK3588 CPU model are unchanged.

The board DTB declares eight CPU nodes using `enable-method = "psci"`; the pinned emulator's own source comments state TF-A is the PSCI provider and that its PMU model handles secondary wakeup. The separate SMP/TF-A firmware path remains a follow-up qualification task; do not infer it from this single-core smoke.


## 2026-12-19 — exact-head single-vCPU RK3588 QEMU result

The single-vCPU rerun on Carbide integration candidate
`bb5b2b20a9a40c24c014a7ccea0731c8f4bd0c30`, workflow run
[50513748864](https://github.com/HelaFaye/Carbide/actions/runs/50513748864),
resolved the earlier QEMU boot-ROM overlap: QEMU started the guest and
Linux emitted early UART printk output. The Armbian Linux 6.18.66 kernel,
Orange Pi 5 Plus DTB, initramfs, and external RKNPU module were built;
the module reached `MODPOST` and linked as `rknpu.ko`.

The new boot attempt still failed before initramfs execution. Linux panicked
during `paging_init()` in `clear_page()`, with ESR syndrome
`0x96000050` and a synchronous external abort. The available log does not
establish the underlying emulator/kernel cause. The failure occurs before
the guest can inspect its NPU platform devices, load the RKNPU module,
or enumerate the VirtIO PCI test endpoint.

Therefore this run validates the build/MODPOST path only. It does **not**
validate kernel/userspace boot, module insertion, NPU binding, PCIe
enumeration, NPU compute/DMA, SMP/PSCI, or physical RK3588 hardware.
Treat this as an RK3588 QEMU/kernel boot blocker, not as evidence of an
RKNPU driver runtime defect. Keep the candidate out of production pending
a diagnosed boot fix and a fresh exact-head run.


## 2026-12-19 — repeat Armbian Linux 6.18.66 / RK3588 QEMU validation

Armbian's pinned Linux 6.18.66 kernel build, DTBs, initramfs and external
RKNPU module completed compilation in
[Carbide workflow #50520419701](https://github.com/HelaFaye/Carbide/actions/runs/50520419701)
against candidate `4f3f816cc0989832a70fbfb098100faf97701492`. The guest
started far enough to emit early UART printk and identify the Orange Pi 5
Plus device tree, then failed before initramfs execution with:

`Internal error: synchronous external abort: 0000000096000050 [#1] SMP`

The initramfs PASS marker was not reached. This repeats the earlier
single-vCPU `paging_init()/clear_page()` panic. QEMU also identifies its
RK3588 PCIe model as experimental with INTx, migration and reset not yet
validated. The log does not prove whether the abort is caused by the
emulated memory/device model, kernel handoff or some other early-boot
interaction.

This validates the source/kernel/module build path only. The boot failure
occurs before RKNPU module insertion or PCIe enumeration and must not be
described as a driver-runtime result. It is not evidence of physical RK3588
failure. Keep RKNPU out of the production Carbide image until a diagnosed
emulator/kernel fix reaches the initramfs marker and the physical board
qualification path is complete.


## 2026-12-21 — integration candidate synchronized with current main

Carbide PR #15 branch `integration/all-open-prs-20261219` was forward-synchronized with current `main` by a two-parent merge commit:

- Previous candidate first parent: `047341a5233e6b82c636872de96c25b1e88cd761`.
- Current `main` second parent: `c2723d29d868efcab112512f919e36419839eef4`.
- New exact head: `ebbcb12c72976c9bebad66432ecb8ea7227d0bc7`.
- Compare against current `main`: 43 commits ahead, zero behind. No production `main` or component gitlink was changed.
- Merged the latest root `AGENTS.md` tool/cost-control guidance without dropping the RKNPU and integration-specific repository instructions.
- Corrected stale MI50 pin references in this README: Carbide's actual gitlink is `6ba8629ca3b32f0c9fbafc56a79c9eb2625786b5`, not `6810a565...`. The MI50 and OmniCortex pin-update decisions remain separate review items.

Exact-head checks on the synchronized candidate:
- [Carbide CI #50765874319](https://github.com/HelaFaye/Carbide/actions/runs/50765874319): passed.
- [LittleBit RKNPU operator POC #50765874408](https://github.com/HelaFaye/Carbide/actions/runs/50765874408): passed CPU parity.
- [RKNPU candidate validation #50765874316](https://github.com/HelaFaye/Carbide/actions/runs/50765874316): in progress at this update.
- [Armbian current-kernel validation #50765874522](https://github.com/HelaFaye/Carbide/actions/runs/50765874522): in progress at this update.

The preceding Armbian run [#50524372368](https://github.com/HelaFaye/Carbide/actions/runs/50524372368) compiled Linux 6.18.66 and linked `rknpu.ko`, then failed before initramfs with a synchronous external abort at `clear_page+0x30`, called from `__create_pgd_mapping_locked` during `paging_init()`. This is an RK3588 QEMU/kernel boot blocker before module insertion or device inspection; it is not an RKNPU runtime result and does not establish physical-board failure.

Keep PR #15 draft. Preserve the production MI50 core-only path, resolve issue #4's MEM_SYNC contract, diagnose the QEMU fault, and complete physical NPU/MI50 qualification separately.


## 2026-12-21 — RK3588 direct-kernel DTB memory-range diagnosis

The preceding Armbian/QEMU run [#50524372368](https://github.com/HelaFaye/Carbide/actions/runs/50524372368) failed in early ARM64 page-table initialization, before initramfs. The saved register dump identifies `clear_page+0x30` executing `DC ZVA`, called from `__create_pgd_mapping_locked` during `paging_init()`. The destination pointer in x0 is a **virtual address** (`0xffffffffff32d000`); its suffix is not a decoded physical address and must not be reported as one.

Source inspection established a concrete memory-map hypothesis:

- Pinned RK3588 QEMU machine source `petabyt/clanker-rkqemu@fd08bc046c7ec1871d2928fef91aa062cef8f326` maps low RAM below `0xF0000000`, reserves `0xF0000000–0xFFFFFFFF` for devices, and maps any remaining RAM from `0x100000000` upward.
- The same machine's direct-kernel boot calls generic QEMU `arm_load_dtb()`.
- Pinned QEMU source `qemu/qemu@f9587d4045c67cd0d8d8bdcd5d0bb5b6b395b63c`, `hw/arm/boot.c`, removes root `/memory*` nodes and, without NUMA, creates one contiguous `/memory@0` range sized to `binfo->ram_size`.
- With `-m 4G`, that generic DTB describes a contiguous 4 GiB bank even though the RK3588 machine has the 256 MiB low device aperture. This can let Linux's early memblock/page-table allocator choose a page from the hole, producing the observed external abort. The trace does not independently prove the physical address, so this remains a tested hypothesis rather than a confirmed root cause.

The test-only RK3588 QEMU smoke now requests 3,800 MiB, which is a single contiguous low bank ending at `0xED800000`, 40 MiB below the `0xF0000000` device aperture. The machine and generic DTB loader therefore describe the same low RAM range. The QEMU manifest now retains the requested byte count, range end, aperture start, headroom and explicit limitation: high RK3588 remapped RAM is not exposed to Linux in this smoke. The production kernel, Armbian DTB, image and emulator source are unchanged.

Exact-head validation after this correction:
- Carbide core CI [#50769756459](https://github.com/HelaFaye/Carbide/actions/runs/50769756459): queued at this update.
- LittleBit RKNPU operator POC [#50769756456](https://github.com/HelaFaye/Carbide/actions/runs/50769756456): queued at this update.
- RKNPU candidate validation [#50769756340](https://github.com/HelaFaye/Carbide/actions/runs/50769756340): queued at this update.
- Armbian current-kernel/RK3588 boot [#50769756590](https://github.com/HelaFaye/Carbide/actions/runs/50769756590): pending at this update.

Do not call the change a fix until the exact-head guest reaches its initramfs PASS marker and the manifest reports the constrained memory layout. Even then this validates only the limited synthetic single-core boot/module-registration path, not full 16 GiB RK3588 memory topology, hardware NPU compute/DMA, SMP/PSCI or physical-board behavior.


## 2026-12-22 — RK3588 direct-kernel PSCI stall and PMU parent gating

The exact-head Armbian/QEMU run [#50769756590](https://github.com/HelaFaye/Carbide/actions/runs/50769756590) at `0d6ad3865be6ae87f0dd9dcd54eb13d88421fbab` got past the earlier `paging_init()` external abort. It then printed no serial output after `printk: legacy bootconsole [uart8250] enabled` until the 300 s harness timeout. The follow-up runs at `36ade4e2eaedc9770f8671f007025adf9b7c4664` were cancelled, apart from the RK3588 RKNPU candidate validation, which passed.

Local reproduction (emulation only, same pinned kernel, driver and emulator; x86-64 container):

- **Stall:** a QEMU monitor register dump at the stall showed the CPU at EL3 PC `0x200` with `X0=0x84000000` (PSCI_VERSION) and `X30` resolving to `__invoke_psci_fn_smc+0x40`. With no TF-A in direct-kernel mode, Linux's first PSCI SMC traps into empty EL3 vectors.
- **Fix 1, PSCI (test-only):** when `-kernel` is given without `-bios`, set `rk3588_bootinfo.psci_conduit = QEMU_PSCI_CONDUIT_SMC`. QEMU's `arm_load_kernel()` then boots below EL3 and provides its built-in PSCI. The guest then proceeds to device probe.
- **Next failure, pm-domain probe:** the guest reported `npu failed to add subdomain nputop: -22`, then `vcodec failed to add subdomain rkvdec0: -22`. Linux 6.18.66's Rockchip pm-domain driver powers off the regulator-backed npu and vcodec domains at probe. The pinned PMU stub derives each child's repair status (`0x8290`) from the child's own power bit only, so the children read as on. genpd rejects an on child under an off parent, the power controller fails to probe, and the dependent PCIe host never enumerates the VirtIO endpoint.
- **Fix 2, PMU parent gating (test-only):** while npu (word 0 bit 1) is off, report nputop/npu1/npu2 (bits 2–4) off. While vcodec (bit 2) is off, report venc0/venc1/rkvdec0/rkvdec1 (bits 5–8) off. **This is an emulator modelling assumption, not a measured RK3588 register behaviour.**
- **Diagnostics:**
  - A harness timeout now appends the QEMU `-d` log tail plus a monitor register dump. PC, X30 and ELR_EL1/2/3 are mapped through `System.map` into `rk3588-qemu-stall-registers.txt`.
  - The initramfs drains the console at exit, so its `FAIL:` line is no longer lost at panic.
  - Two literal `\\n` escapes in the generated init program were corrected.
- **Shutdown race (latent harness bug, first reached now that the guest passes):** after the PASS marker, init exits, Linux panics, `panic=-1` resets at once and `-no-reboot` makes QEMU exit, which removes the monitor socket before the harness can send `quit`. The harness now accepts QEMU exiting on its own after the marker, still requiring status 0; otherwise it quits through the monitor as before.
- **Saved patch:** the CI emulator patch is now saved as `rk3588-ci-emulator.patch`, covering `src/rk3588.c` and `src/rk3588-stubs.c`, and its SHA-256 is recorded in `emulator-pins.txt`.

Local result with both fixes, hand-applied first: the guest reached the PASS marker in about 6 s with `RK3588_QEMU_ONLINE_CPUS=1`, `RK3588_RKNPU_PLATFORM_DEVICES=3`, `RK3588_RKNPU_MODULE=loaded`, `RK3588_RKNPU_BOUND_CORES=0/3`, `RK3588_VIRTIO_PCI_ENDPOINTS=1` and `RK3588_MI50_1002_66A1_ENDPOINTS=0`. `Failed to enable supply: -517` lines are probe deferrals.

Full CI-script rerun (fresh `RUNNER_TEMP`, fresh emulator clone and build, same local kernel/driver build): exit 0. All three `PASS: test-only` patch lines printed. The guest reached the initramfs PASS marker, and the script printed `PASS: RK3588 QEMU guest reached the NPU/PCIe initramfs evidence marker` and its final completion line. Emulator patch SHA-256 `04b4fa0472607c24332bc669be5986db8f6b8ef024b55f1ee59b6ac9139ebfaa`. Exact-head GitHub Actions run [#50944459621](https://github.com/HelaFaye/Carbide/actions/runs/50944459621) at `efb1c0efcd3cc3acdc336d4973ef3ee6bca8ba8a` passed. The Armbian/RK3588 job printed all three test-only patch lines, the same emulator patch SHA-256 `04b4fa04…`, the guest PASS marker and the final completion line. The other four exact-head checks (offline RKNPU driver tests, gateway tests/ARM64 cross-build, LittleBit CPU parity, GPL RKNPU candidate MODPOST) also passed.

Scope: this validates only the single-core synthetic boot, RKNPU module registration and emulated PCIe enumeration in QEMU. The three RKNPU cores are not bound (`0/3`). QEMU's built-in PSCI is not TF-A. Nothing here qualifies SMP, CPU idle, suspend, NPU compute/DMA, real PMU power sequencing or physical Orange Pi 5 Plus behaviour. The production kernel, DTB, image and upstream emulator checkout are unchanged.

## 2026-12-22 — RKNPU 0/3 core binding in RK3588 QEMU; board-side `./check`

Emulation-only diagnosis. A local copy of the CI init dumped `/sys/kernel/debug/devices_deferred` after the PASS marker. The QEMU and DTB were unchanged from the passing CI script (UART9, PSCI and PMU parent-gating patches). Findings:

- **Regulator:** `fdab0000.npu`, `fdac0000.npu` and `fdad0000.npu` are all deferred with `platform: supplier 1-0042 not ready`. `1-0042` is the RK8602 `vdd_npu_s0` regulator on i2c1 (`npu-supply`/`sram-supply`, DTB phandle `0x37`). The `fan53555-regulator` driver logs `error -ENXIO: Failed to get chip ID!`, because the pinned emulator models the i2c1 controller but no device at `0x42`.
- **SCMI clock:** the NPU `npu` clock is SCMI clock `protocol@14` (`arm,scmi-smc`, `arm,smc-id = <0x82000010>`). In direct-kernel mode nothing answers that SMC: the CI PSCI patch handles PSCI IDs only. The SCMI probe fails with `-EOPNOTSUPP`, so the SCMI clock provider is a second missing dependency after the regulator.
- **Decision:** binding the cores in QEMU would require an RK8602 I2C model and an SCMI clock server. Both are emulator behaviour not taken from a hardware reference, so no such patch was added. The QEMU smoke keeps reporting `RK3588_RKNPU_BOUND_CORES=0/3` as a known emulation limitation; it is not a pass for binding.
- **Board-side check:** new repository-root command `./check`. `sudo ./check npu` requires 3/3 cores bound. When cores are unbound it prints each core's deferred-probe reason, the NPU supply regulator and whether `arm-scmi` is bound. `sudo ./check mi50` runs the pinned `platform/mi50-arm/scripts/check-mi50.sh`, and `sudo ./check` runs both and saves a timestamped log. The checks are read-only.
  - `scripts/probe-rk3588-npu.py` gained an additive `binding_diagnosis` field (schema version unchanged) and `--format text`.
  - Tests: 5 new cases in `tests/test_rk3588_npu_probe.py` (17 pass) and 7 in the new `tests/test_check_entrypoint.py` (7 pass), using fake sysfs roots. CI runs both.

Not verified: physical binding, the real RK8602/SCMI path, and NPU execution. These are for `sudo ./check npu` on an Orange Pi 5 Plus after the full image build.

## 2026-12-22 — Issue #4 MEM_SYNC: upstream state, test-suite patch, `./test memsync`

- **Upstream state (checked 2026-12-22):** `lurenJBD/rk3588-rknn-core` default branch is still the pinned `a6bcdb120b8a21255c6520f0504a13a5d37b9045`, and `rknpu_gem_sync_is_valid()` still rejects `size == 0`. The zero-length regression is live upstream; Carbide's `patches/rknpu/0001-memsync-allow-empty-in-range.patch` remains the only fix. On PR #15 head `b710440` it passes 28/28 ASan/UBSan cases in CI.
- **Contract:** upstream's own `test-suite/src/mem_sync_stress_test.c` requires `zero-length (offset 0)` to succeed (`must=1`), which matches upstream `6ba570b` (closes upstream issue #6) and the Carbide patch. The same test is stale in another way:
  - its three over-range rows still require success, and its worker loop counts an over-range rejection as a failure, though `a6bcdb1` deliberately returns `-EINVAL` there;
  - it opens the first openable `renderD128`/`renderD129`, which on RK3588 can be the Mali GPU rather than the NPU.
- **New `patches/rknpu/0002-test-suite-mem-sync-strict-expectations.patch` (test-suite only; not applied to either module build):**
  - over-range syncs are expected to fail;
  - `offset == object size` is a required no-op for size 0 and a required rejection for size > 0;
  - the worker flags an unexpected over-range success;
  - the test selects the render node whose DRM driver name is `rknpu`.

  Applied on top of the pin, it is identical to the prepared upstream branch. `rknpu-candidate.yml` applies it and builds the test with `-Werror`.
- **Upstream contribution:** superseded; see the next section for the pushed branch.
- **`./test memsync` (new active test command, separate from read-only `./check`):**
  - **Precheck:** requires bound RKNPU cores, else points to `./check npu`.
  - **Build:** fetches the pinned driver source, applies 0001 and 0002, and builds the stress test with `gcc`.
  - **Run:** runs it against the loaded module and writes `carbide-test-memsync-<UTC>.log`.
  - **Drift check:** `tests/test_test_entrypoint.py` (7 pass) requires its driver commit to equal every other `DRIVER_COMMIT` pin.
  - **Local run without NPU hardware:** both patches applied, the test compiled and ran, then failed as designed with `no rknpu render node found`.

Not verified: MEM_SYNC behaviour on hardware, cache-coherency and numerical correctness. Run `sudo ./check npu`, then `sudo ./test memsync`, on the Orange Pi 5 Plus after the full image build. Issue #4 stays open until that passes.

## 2026-12-22 — MEM_SYNC upstream branch verification; probe owner-case fix

- **Upstream branch:** `HelaFaye/rk3588-rknn-core` `memsync-zero-length-noop` at `d092d87`, on `a6bcdb1`. It has three commits: `5509331` (validator fix, identical to patch 0001), `c6bb115` (stress-test update) and `d092d87` (`test-mem-sync-identity-empty.py` now extracts the production validator). The upstream PR is opened by the account owner from the compare page; no PR exists yet.
- **Regression evidence:** upstream's unmodified `test-mem-sync-identity-empty.py` gives 19/19 at `6ba570b` and at `a743c1d` (parent of `a6bcdb1`), and 16/19 at `a6bcdb1`.
- **Patch 0002 regenerated** from `5509331..c6bb115`. The stress-test comment now cites `6ba570b` and says the no-op contract applies to cacheable or imported mapped objects; the earlier "PR #8" reference could not be verified. It applies after 0001 on the pin, and the stress test builds with `-Wall -Wextra -Werror`.
- **Host verification of the branch (no hardware):**
  - validator differential under clang ASan/UBSan: 20,016,848 cases, 0 failures, and 5 injected mutants caught;
  - randomized ioctl-model fuzz, 2M operations: 0 invariant violations on the branch versus 160,399 on `main` (all the zero-length contract);
  - `sparse` and `W=1` module builds against 6.18.66: no new warnings.
- **QEMU runtime (emulation only, test-only DTB, not committed):**
  - Setup: the DTB replaces the board's `vdd_npu_s0` with a fixed 750 mV regulator and the SCMI NPU clock with a fixed 200 MHz clock. With it, `rknpu.ko` binds 3/3 cores in the pinned gated emulator. This only bypasses the two dependencies diagnosed above and does not change the emulator.
  - Patched module: `memsync_stress` passes all edge cases, with 10,000 operations and an 8×4000 soak (160,000 operations), and 0 failures.
  - Unpatched module: fails exactly the two zero-length edge cases (2002 failed operations).
  - Six other upstream test-suite binaries give identical output on both. Their `SUBMIT` cases fail because the emulator executes no NPU jobs.
  - The CI smoke keeps the board DTB, so its `0/3` limitation still stands.
- **Bug fix:** `probe-rk3588-npu.py --require-driver-owner rknpu` compared raw platform driver names case-sensitively. `rknpu.ko` registers its platform driver as `RKNPU`, so the documented board command would have exited 3 on a correctly bound board. The comparison is now case-insensitive. A new test with an `RKNPU` fixture fails before the fix and passes after; `tests/test_rk3588_npu_probe.py` has 18 passing tests. `./check npu` was unaffected.

Not verified: hardware MEM_SYNC behaviour and cache maintenance (QEMU does not model coherency), and the owner check on a real board.

## 2026-12-22 — MEM_SYNC: vendor-driver compatibility evidence

- Rockchip's vendor `rknpu` 0.9.8 `rknpu_gem_sync_ioctl()` (`rockchip-linux/kernel` `drivers/rknpu/rknpu_gem.c`; same code on `develop-6.1` @ `77168c8d5ab8` and `develop-5.10` @ `95a3ad83f7f9`) never checks `size`. A zero-length sync on a cacheable object returns 0, and a non-cacheable object gets `-EINVAL`. This matches the patched candidate's behaviour.
- The vendor driver has no range checks, so `a6bcdb1`'s over-range rejection is hardening beyond the vendor behaviour; the patch keeps it.
- Recorded in `docs/upstream/rknpu-memsync-pr.md`. It is source reading only; `librknnrt`'s actual use of zero-length syncs is still not established.
- Driver history (local clone of `lurenJBD/rk3588-rknn-core`):
  - `892d403` (2026-10-02) added the MEM_SYNC tolerance after a live capture showed `librknnrt` 2.3.2 syncing 0x40000 bytes of a 0x20000-byte cacheable object, which broke an embedding API. That commit also made zero-length syncs succeed.
  - `a6bcdb1` (2026-10-21) removed the tolerance because `librknnrt` 2.5.0 no longer sends over-range syncs (98k syncs checked). Its message mentions only over-range, so dropping the zero-length allowance was a side effect.
  - Consequence for Carbide: with `librknnrt` 2.3.2, over-range syncs fail on the current driver with or without patch 0001. `docs/HARDWARE-TESTS.md` now asks for 2.5.0 or later and for the runtime version to be recorded.

## 2026-12-22 — MI50 pin moved to the 6.18.68 rebuild line (separate pin-update branch)

- **Change:** `platform/mi50-arm` moves from `6ba8629ca3b3` (Linux 6.18.67) to `448b0c8347d6` on MI50 branch `rebuild/6.18.68-rocm-6.3.3-pins` (Linux 6.18.68, ROCm 6.3.3). `448b0c8` contains `6ba8629` plus 34 commits (hipBLAS Fortran and Noble sysroot link fixes and tests). It is the exact commit of the 2026-12-18 local 6.18.68 image build. The branch head (`bbd058e`) is not used.
- **Why:** the local image build from Carbide PR #15 (`878be00`) passed the pre-build gate (31/31). The MI50 builder then stopped before image assembly: `build-mi50-clean` still held the 6.18.68 family config from that rebuild, and the builder refuses to overwrite a config that differs from the pin. The maintainer chose to build the 6.18.68 line.
- **Policy:** a separate pin-update branch (`pin/mi50-arm-448b0c8-20261222`), stacked on PR #15, as the README requires for MI50 pin changes.
- **Not verified yet:** the local image build at this pin, CI on this branch, and any physical MI50 or Orange Pi qualification.

## 2026-12-22 — Local image build at this pin (maintainer laptop)

- **Sources:** Carbide `82ddf02` (PR #15 plus this pin), mi50-arm `448b0c8`, OmniCortex `adf9327`, Armbian `db15c9ea6`. Linux v6.18.68 (`a3c82e3f`), with the same kernel package hash as the 2026-12-18 build (`Sa3c8-D7c7d-P5aca-…`). ROCm 6.3.3 prefix reused, inputs digest v2 `eb328134…`. Docker and containerd on the external `docker-armbian` store.
- **Results, in order:**
  1. Launcher pre-build gate: 31 passed, 0 failed.
  2. Armbian `kernel-patches-to-git` validation passed (14:05 local).
  3. Image assembled at 14:27, report written at 14:35 (`mi50-image-report-local-20261222T220504Z-1714640`).
- **Image:** `Armbian-unofficial_26.11.0-trunk_Orangepi5-plus_resolute_current_6.18.68_kde-plasma_desktop.img`
  - `.img` SHA-256 `bf7c221679316c308eea92b491e71a0f5cf954568c4e74e88886dc7898284f8c`
  - `.img.zst` SHA-256 `07f097fe2ce005124eb70a81da7be1aecb24d0ee781fd43b90a6ebf8f2a4a943`
- **Manifest readiness:** alpha, 70/100.
  - `included_source_component_compile` passed: ROCm/HIP core, rocBLAS, hipBLAS, gfx906 Tensile kernels and the MI50 amdgpu module.
  - `image_integrity` passed, 14 checks: GPT/ext4, Resolute identity, AArch64 ELF and dependency closure, ROCm symlinks, MI50 systemd/udev integration, amdgpu module, zstd, SHA-256 and split reassembly, Docker `.tmp` mount.
  - `orangepi5_plus_boot` (0/3 cold boots), `mi50_pcie_driver_kfd` (0/5) and the HIP workload gates are `not_tested`.
- **Not in the image:** `rknpu.ko`, by design. Follow `docs/HARDWARE-TESTS.md` step 0b on the board.
- **Fixes found during the build:** the launcher called `docker-armbian` without sudo (fixed in `878be00`); the builder refused the stale 6.18.68 family config under the 6.18.67 pin (resolved by this pin change).
- **Not verified:** board boot, MI50 PCIe/KFD/HIP, NPU binding and MEM_SYNC on hardware.
## 2026-12-22 — Board NPU driver selection added to the hardware test page

- **Finding:** the pinned Armbian current config (`db15c9ea6`) builds Rocket as `CONFIG_DRM_ACCEL_ROCKET=m`. Rocket and the RKNPU candidate both match `rockchip,rk3588-rknn-core`, and the image ships no `rknpu.ko`. So on a fresh board, Rocket is expected to own the NPU cores, the strict owner probe would exit 3, and `./test memsync` would find no `rknpu` node. `docs/NPU-REVIEW.md` already required a single explicit owner, but `docs/HARDWARE-TESTS.md` had no step for it.
- **Change:** new step 0b, test-only and reversible:
  - a modprobe blacklist file for Rocket, then a reboot;
  - a check that Rocket is not loaded;
  - a `vermagic` check, then `insmod` of a `rknpu.ko` built against the image's own `linux-headers` package;
  - recovery: delete the file and reboot.
- **Not done yet:** building that `rknpu.ko` for the 6.18.68 image kernel. It needs the headers package from the running local image build.

## 2026-12-22 — Plan: Rocket compiler/scheduler research option

- Added to `docs/PLAN.md` as a planned research option alongside the vendor RKNPU path: a Carbide-owned compiler and scheduler on the mainline Rocket interface (four ioctls; Mesa Teflon as the CNN-only reference). It covers ordered work items, a Rocket-only boot profile, and the shared NPU qualification gates. Nothing implemented.

## 2026-12-23 — OmniCortex pin moved to `2eac309` (separate pin-update branch)

- **Change:** `workbench/omnicortex` moves from `adf932704803` to `2eac3096261695051538b2dd29f40ec64caa7312`, OmniCortex `main` at the merge of OmniCortex PR #56. The range has 118 files changed. It brings the licensing source register and contributor-rights audit (#52/#53), the paired SWE-bench Lite prediction pilot (#57), the macOS native-tool architecture fix (#59), the audit fixes (#58: cross-site guard, real sandbox, scikit-learn 1.10, Studio live-stat test race) and the LittleBit GGUF CPU throughput A/B (#56). OmniCortex licence files are unchanged, so `docs/LICENSING.md` keeps its status text.
- **Evidence before the pin:** OmniCortex `main` CI passed at the #58 and #56 merges, except that the #56 macOS ARM64 installer job never got a runner (cancelled three times). Local suites: 1,265 passed on the #58 merge tree; 1,276 passed and ruff passed on the #56 + #58 tree.
- **Policy:** a separate pin-update branch (`pin/omnicortex-2eac309-20261223`), stacked on the MI50 pin branch `pin/mi50-arm-448b0c8-20261222`. The HANDOFF current-pin list also now names the MI50 pin `448b0c8` (it still showed `6810a56`).
- **Not verified yet:** Carbide CI on this branch, an image build at this pin (the 2026-12-22 image used `adf9327`), and any hardware run.


## 2026-12-23 — Board clone instructions point at `main` again

- PRs #15, #16 and #17 merged, so `main` pins `platform/mi50-arm` at `448b0c8`, the MI50 commit of the 2026-12-22 image. The board clone commands in `README.md` and `docs/HARDWARE-TESTS.md` no longer need `-b pin/mi50-arm-448b0c8-20261222`.

## 2026-12-23 — MI50 pin aligned with VexRock at mi50-arm `main` `71efc86` (separate pin-update branch)

- **Change:** `platform/mi50-arm` moves from `448b0c8347d6` to `71efc86f96f71ccf0111afc75b8e862789069aad`, mi50-arm `main` after PR #23 (combined platform candidate, Linux 6.18.68) and PR #24 (hash-verified downstream payloads) merged on 2026-12-23. `448b0c8` is an ancestor. VexRock pins the same commit (VexRock PR #22).
- **Image-relevant difference:** no kernel, kernel-config or patch change. The image customizer changes one log message. New build-time pieces are SBOM/notice-bundle generation and the downstream hook/payload contracts, which Carbide does not configure. `scripts/tune-rk3588-pcie.sh` is opt-in and dry-run by default. The ROCm prefix is reused when its input digest matches.
- **Why:** the maintainer chose to align both distributions on one MI50 core and rebuild both images.
- **Also:** `docs/LICENSING.md` still named an older MI50 pin (`b4a122a`); it now names this one.
- **Not verified yet:** a Carbide image build at this pin, and any physical MI50 or Orange Pi qualification. The 2026-12-22 local image was built from `448b0c8`.

## 2026-12-23 — OmniCortex pin moved to `a5068a7` (separate pin-update branch)

- **Change:** `workbench/omnicortex` moves from `2eac30962616` to `a5068a7868a135c96f6ce073d2ade8cdf9d69ff0`, OmniCortex `main` at the merge of OmniCortex PR #62. The range brings #60 (MI50 coding-model SWE-bench runbook, docs only), #61 (Godot `.uid` files, virtualenv test fix, subprocess-race test fix) and #62 (BSL scope inventory and licensing closeout, docs only; no license applied). OmniCortex licence files are unchanged.
- **Evidence before the pin:** OmniCortex CI passed on each PR head; the #60 and #62 merges went in with only the macOS ARM64 installer job still queued for a runner. Local full suites: 1,277 passed on the #61 and #62 heads.
- **Why:** the laptop's OmniCortex checkout is at this commit, and the local launcher requires component HEADs to equal the Carbide gitlinks.
- **Not verified yet:** Carbide CI on this branch, an image build at this pin, and any hardware run.


## 2026-12-23 — MI50 pin moved to mi50-arm `main` `48c9b33` after a local build failure (separate pin-update branch)

- **Observed:** the local Carbide build at `71efc86` (Carbide `10d277e`) built the image and passed the image audit (raw SHA-256 `9d915c24839c…`, kernel package reused), then failed in the mi50-arm SBOM/notice step: `no Armbian kernel source worktree matches manifest commit a3c82e3…`.
- **Cause:** the Armbian kernel worktree is created as root inside Docker, so the host user's git refused it, and Armbian's patch commits put its HEAD 278 commits after `kernel_source_ref`.
- **Change:** mi50-arm PR #25 fixed the lookup and merged at `48c9b33288070cfda133851d18bb1c9cd6cc845b`. `platform/mi50-arm` moves there from `71efc86` (an ancestor). No kernel, kernel config, patch or image content changes; VexRock pins the same commit.
- **Not verified yet:** a successful local build at this pin, and any hardware run.

## 2026-12-24 — OmniCortex pin moved to `ec667e3` (separate pin-update branch)

- **Change:** `workbench/omnicortex` moves from `a5068a7` to `ec667e3de409375dc2a8f978cf38b7bae16bbfeb`, OmniCortex `main` at the merge of PR #64. The range brings #63 (reading quantized GGUF matrices stored with trailing unit dims, which fixed the llama.cpp `b13681` compatibility failure) and #64 (installer `--deploy standalone|proxmox`). OmniCortex licence files are unchanged.
- **Evidence:** OmniCortex CI passed on both PR heads apart from the queued macOS ARM64 installer job; the llama.cpp compatibility workflow passed on #63's branch against `b13681`; the full suite passed (1,299). `scripts/check-omnicortex-in-image.sh` (Carbide PR #22) ran the installer at `cce9d0c` (#64's head, same tree) inside the 2026-12-24 Carbide image's ARM64 userland: 5/5 passed (Studio install without PyTorch, core imports, Studio answering on loopback, `--deploy proxmox` failing closed without Proxmox VE). It also found that the image lacks `python3-venv`; Carbide PR #22's image layer installs it.
- **Why:** the next Carbide image is to include this OmniCortex and its installer.

## 2026-12-24 — OmniCortex and its installer in the Carbide image (Carbide image layer)

- **Change:** image builds now add Carbide's own layer through the MI50 core's downstream hook and payload contract. `image/build-platform-base.sh` archives the `workbench/omnicortex` gitlink commit as the payload `carbide-omnicortex-src.tar` and exports `MI50_DOWNSTREAM_*`. `image/carbide-customize-image.sh` runs in the image chroot. It installs that OmniCortex tree at `/opt/carbide/omnicortex`, builds `/opt/carbide/venv-omnicortex` from `requirements-core.txt`, and adds `omnicortex-setup`, which runs OmniCortex's installer from a per-user copy, including `--deploy standalone|proxmox`. The launcher passes its OmniCortex clone to the adapter. A Carbide tree with uncommitted or untracked files is refused (the MI50 core requires the same), so `/build/` and `__pycache__/` are now ignored and the 34 committed `.pyc` files are untracked.
- **Tests:** `tests/test_carbide_customize_image.py` runs the hook on a fixture rootfs (install, missing payload, non-git-archive tar, path traversal, existing install). `tests/test_image_build_entrypoint.py` checks the exported layer, payload SHA-256 and tar commit, that `patch` mode stages nothing, and that a dirty tree is refused.
- **Image check:** `scripts/check-omnicortex-in-image.sh` runs the installer inside a built image's ARM64 userland with systemd-nspawn and a throwaway overlay.
- **Not verified yet:** the image check on the 2026-12-24 image, a full image build with this layer, and any board boot.

## 2026-12-24 — OmniCortex version shown by the image layer

- `image/carbide-customize-image.sh` now reads OmniCortex's `VERSION` file, which v0.1.2 added. It refuses one that is not a regular `X.Y.Z` file. Older pins are logged as `unversioned`.
- The build log line now reads `Installed OmniCortex <version> (<commit>)`.
- `omnicortex-setup --version` prints `OmniCortex <version> (commit <sha>)`, and the first-run copy message names the version too.
- Tests: `tests/test_carbide_customize_image.py` adds the version-display and malformed-version cases. The full suite passes (170). Not yet seen in a built image.

## 2026-12-24 — MI50 pin moved to mi50-arm `main` `667cc20` (separate pin-update branch)

- **Change:** `platform/mi50-arm` moves from `48c9b33` (an ancestor) to `667cc20f3a75e3758e1f6edda0d14addd14319f5`, mi50-arm `main` after PRs #26 and #27.
  - PR #26: Armbian framework `db15c9e` → `3342199`, and Linux 6.18.68 → 6.18.70. It retires the empty CAN override and the `rk3588-1302` HDMI fix; the core's preparation step removes the exact copies an earlier build staged.
  - PR #27: a cached ROCm prefix whose manifest records `db15c9e` is reused when its full input digest matches. The cross-build reads nothing from Armbian.
- **Launcher:** `scripts/build-local.sh` hard-coded `db15c9e` as the only accepted prefix Armbian ref. It now accepts the pinned core's `3342199` or the prior `db15c9e`, or exactly `MI50_ARMBIAN_REF` when that is set. Image mode still runs the core's authoritative digest check. `tests/test_local_build_launcher.py` covers both accepted refs and an unknown one.
- **Checked here:** the full Carbide suite passes. In mi50-arm: the 6.18 patch series applies to 6.18.70; the watchdog, Rockchip DRM, amdgpu and TTM objects cross-compile; all fast checks pass; and the laptop's real prefix manifest (inputs `eb328134…`, MI50 source `448b0c8`, Armbian `db15c9e`) verifies against `667cc20`.
- **Not yet run:** a full image build at this pin, and any physical MI50 test.

## 2026-12-24 — OmniCortex pin moved to `7995db0` (v0.1.2 preparation; separate pin-update branch)

- **Change:** `workbench/omnicortex` moves from `ec667e3` (an ancestor) to `7995db0932ceb1a0b03f8a4990b1e3144785830c`, OmniCortex `main` after PR #65.
- **What the range adds:** the root `VERSION` file (`0.1.2`); Buildozer and the browser extensions read it; the Android workflow checks the APK manifest's `versionName`; the release gate requires the tag to match `VERSION`; and the v0.1.2 release notes.
- **In the image:** the image layer (PR #24) reads `VERSION`, logs `Installed OmniCortex 0.1.2 (<commit>)`, and `omnicortex-setup --version` prints it.
- **Checked:** PR #65's exact-head CI ran without failures. Its Android job built `omnicortex-0.1.2-arm64-v8a_armeabi-v7a-debug.apk` and checked its manifest `versionName` 0.1.2 against `VERSION` with `aapt`.
- **Not part of this pin:** the best-effort `linux-armv7` binary was still running, and the `macos-x64` binary job was cancelled before it got a runner; neither affects the ARM64 image. The `v0.1.2` tag and its release assets come separately.

## 2026-12-24 — MI50 gitlink corrected to `667cc20` (regression from PRs #24/#25)

- **Found:** after PR #26 merged, `platform/mi50-arm` on `main` was `6ba8629`, a mi50-arm commit from 2026-12-17, not `667cc20`.
  - PR #24, the version display, staged with `git add -A` from a checkout whose submodule sat at `6ba8629`, so it moved the gitlink back by accident.
  - PR #25's `git add -A` then re-staged that commit over the intended `667cc20`.
  - The README, HANDOFF, LICENSING and PROGRESS already named `667cc20`, and CI had no check comparing them.
- **Fix:** the gitlink is now `667cc20f3a75e3758e1f6edda0d14addd14319f5`. New `tests/test_pinned_gitlinks.py` requires the README status line and the LICENSING row for each submodule to name the index gitlink. It fails on `0ca32e8` and passes here.
- **Image impact:** none so far. No image was built from `main` between those merges and this fix.

## 2026-12-24 — MI50 pin moved to mi50-arm `main` `860b28c` (separate pin-update branch)

- `platform/mi50-arm` moves from `667cc20` (an ancestor) to `860b28c9b6d26568b7688f8132d7f7f566206b2d`, mi50-arm `main` after PR #28 and PR #29.
  - PR #28: patch mode retires the exact empty CAN override and `rk3588-1302` HDMI fix an earlier build staged. The first local `build` at `667cc20` stopped on that override in patch mode; it was unblocked by moving the same two exact files aside by hand.
  - PR #29: no machine-specific default `MI50_VOLUME`.
- No kernel, config, patch or image-content change; VexRock pins the same commit (VexRock PR #28). The local Carbide image build that was in progress uses `667cc20`.

