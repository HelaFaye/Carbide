# Image subtree guidance

Root `AGENTS.md` applies. These rules govern Carbide-owned image composition.

- Read the pinned platform submodule's own `AGENTS.md` and
  `docs/MI50-IMAGE-CI.md` before changing the base-image build.
- Keep the Armbian/ROCm platform source in `platform/mi50-arm`. Invoke its
  validated builder through the Carbide adapter; do not copy the platform
  build system or patch collections into this subtree.
- The adapter defaults to the pinned submodule. A separate local MI50 checkout may be selected with `--platform-source DIR` or `MI50_PLATFORM_SOURCE_DIR`; it must resolve to the exact gitlink SHA in Carbide `HEAD`. This changes source location only, never the pin.
- The default standalone image contains the complete Studio/workbench,
  gateway, worker integration and selected backend runtimes, while preserving
  separate identities and exact device permissions.
- The optional Proxmox host image contains source-built PVE packages and its
  native dashboard. Optional Proxmox worker guests contain only their worker
  agent, selected engine/runtime, gateway as required, model access and exact
  devices; they must not contain Studio or PVE UI packages.
- On a Proxmox deployment Studio/control runs in a separate management guest
  on the same physical PVE host or elsewhere. It does not require GPU access.
- Do not put credentials, private model files, unlicensed firmware, or local
  build outputs in the repository or image layers.
- Pin every image input and record gitlinks, Armbian/kernel/ROCm/toolchain
  versions, patch and payload hashes, package versions, and artifact SHA-256.
- Keep source compile, rootfs audit, physical board boot, MI50 driver/KFD,
  HIP correctness, and performance/soak evidence separate.
- The MI50 platform base is not a complete standalone Carbide image until
  the gateway, independently pinned engine, full Studio/workbench profile,
  selected runtimes, identities and policies are installed and audited.
  A Proxmox worker guest is a separate, intentionally smaller deliverable;
  PVE host packages/dashboard and the management guest are also separate.

- Use `docs/LOCAL-BUILD.md` as the canonical local build procedure for the
  independent Carbide, MI50 and OmniCortex clones. Invoke
  `scripts/build-local.sh` with those source paths; it validates both
  gitlinks, keeps the three build directories separate, and does not build
  OmniCortex during MI50 platform-base assembly.
- When using the external Docker/containerd store, verify the active root
  against the daemon selected by `dockerd` and pass it as
  `--containerd-root`. The `--switch-docker-armbian` option is explicit; do
  not reconfigure Docker or add boot-time mount dependencies as part of a build.


- Every local `image` or `build` invocation through
  `scripts/build-local.sh` must pass `scripts/test-next-build.sh` after
  read-only preflight/prefix validation and before patch or image writes.
  Retain the report under `Carbide/build/test-reports/`.
- Keep this core-only build's test scope explicit: MI50 source tests,
  Carbide service/build contracts, and focused tests from the pinned
  OmniCortex revision. Full OmniCortex UI/llama.cpp validation is for the
  later complete workbench composition; physical boot/KFD/HIP remains
  post-build qualification.


- The lower-level `image/build-platform-base.sh` is not the supported local
  image-build entry point because it does not run the cross-repository test
  gate. Use `scripts/build-local.sh test`, then `image` or `build`; both
  build modes enforce the gate automatically after preflight and before
  patch/image writes.

- Patch-only validation must use the MI50 runner's noninteractive Armbian
  `kernel-patches-to-git` command, never the interactive `kernel-patch`
  authoring command. Require the log verifier to confirm the pinned kernel
  source/family and patch-only completion, and to reject all reported patch
  failures before declaring the stack validated.

- When invoking the MI50 builder, pass
  `MI50_PREFIX_LEGACY_SOURCE_LABEL="$ROOT/platform/mi50-arm"` only after
  confirming the selected MI50 source HEAD matches the immutable gitlink.
  This is the historical filename label for legacy ROCm prefix verification;
  source bytes must still be hashed from the selected pinned checkout.

- Keep the MI50 Armbian patch-log verifier and ROCm prefix-provenance
  regression fixtures in `scripts/test-next-build.sh` as well as MI50 CI;
  the local pre-assembly gate must exercise the same fail-closed checks.
