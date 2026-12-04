# Image subtree guidance

Root `AGENTS.md` applies. These rules govern Carbide-owned image composition.

- Read the pinned platform submodule's own `AGENTS.md` and
  `docs/MI50-IMAGE-CI.md` before changing the base-image build.
- Keep the Armbian/ROCm platform source in `platform/mi50-arm`. Invoke its
  validated builder through the Carbide adapter; do not copy the platform
  build system or patch collections into this subtree.
- The adapter defaults to the pinned submodule. A separate local MI50 checkout may be selected with `--platform-source DIR` or `MI50_PLATFORM_SOURCE_DIR`; it must resolve to the exact gitlink SHA in Carbide `HEAD`. This changes source location only, never the pin.
- Carbide owns the target-rootfs additions for the gateway, inference engine,
  OmniCortex Studio, service identities, credentials, policy, and manifest.
  Preserve separate service users, credentials, ports, and device access.
- Do not put credentials, private model files, unlicensed firmware, or local
  build outputs in the repository or image layers.
- Pin every image input and record gitlinks, Armbian/kernel/ROCm/toolchain
  versions, patch and payload hashes, package versions, and artifact SHA-256.
- Keep source compile, rootfs audit, physical board boot, MI50 driver/KFD,
  HIP correctness, and performance/soak evidence separate.
- The MI50 platform base image is not a complete Carbide image until Carbide's
  gateway, independently pinned engine, and Studio environment are installed
  and audited in the target root filesystem.
