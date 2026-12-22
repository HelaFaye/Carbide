# AGENTS.md

These rules govern the Carbide integration repository. Read the relevant source
component's own `AGENTS.md` before changing files in that component. This root
file governs integration code, cross-component contracts, image composition,
security policy, and qualification.

## 1. Establish the real repository state

- Read this file, `README.md`, `docs/ARCHITECTURE.md`, `docs/PLAN.md`,
  `docs/PROGRESS.md`, and `docs/HANDOFF.md` before substantial work.
- Inspect the active branch, exact commit, submodule status, staged and
  unstaged changes, untracked/generated files, and current CI. Do not assume
  that a source repository's default branch is the integration revision.
- Treat the MI50 platform and OmniCortex gitlinks as immutable source pins.
  Do not update a submodule just to follow its branch head. Review the source
  diff, its AGENTS guidance, upstream provenance, tests, and hardware status
  before changing the gitlink.
- Preserve user and contributor work. Never reset, clean, force-checkout,
  force-push, or rewrite shared history to simplify integration.

## 2. Keep component boundaries explicit

- `platform/mi50-arm` owns board enablement: kernel/amdgpu/KFD, firmware,
  PCIe/BAR/coherency, ROCm/HIP build inputs, Armbian board integration, and
  MI50 diagnostics.
- `workbench/omnicortex` owns model/workbench UX, evaluation, orchestration,
  model analysis, and its own Studio/API-client features.
- Carbide-owned `server/` code owns the hardened inference service, service
  lifecycle, API exposure/authentication, model path policy, and runtime
  sandboxing.
- Carbide-owned `image/` code owns composition of those pieces into a
  reproducible ARM64 root filesystem and release artifact.
- Do not copy or fork whole source components into Carbide when a pinned
  submodule or a small integration adapter is sufficient. If a future subtree
  migration is chosen, preserve upstream commit provenance and licensing.
- OmniCortex Studio is not the inference engine. The serving backend is a
  separately pinned llama.cpp-compatible implementation; Carbide owns the
  policy around its process and API.
- Standalone is the default Carbide product profile. The local control plane,
  Studio/workbench and execution workers can run on the same machine; a
  separate management server is optional.
- Proxmox VE is an optional execution-host profile for mixed/pooled devices.
  Keep the management plane outside GPU worker guests; it may run on the same
  physical PVE host in a separate management guest or on another machine.
  Do not install the complete workbench into every worker or the PVE host OS.
- Treat RK3588 Mali, RK3588 RKNPU and AMD MI50 as distinct accelerator
  backends. Do not infer NPU support from Mali/DRM/Vulkan detection or assume
  unified memory, interchangeable model formats, or transparent cross-device
  placement. Schedule only on verified backend/model capabilities.

## 3. Security invariants

- The inference API binds to loopback by default. A non-loopback listener
  requires a high-entropy bearer token and TLS, unless an explicit deployment
  profile documents a trusted VPN or TLS-terminating proxy boundary.
- Never embed API keys, bearer tokens, private keys, passwords, or other
  credentials in source, image layers, command lines, logs, manifests,
  benchmark artifacts, or CI output. Use protected runtime files or secret
  injection.
- The serving process must not run as root. Grant only the model, cache,
  runtime, and device access it requires. Do not add broad capabilities or
  privileged containers as a convenience.
- Do not trust remote model code by default. Pin model/tokenizer revisions,
  verify hashes, constrain model paths, and reject path traversal and
  unapproved symlinks in upload/download or model-selection paths.
- Separate inference from administrative and workbench operations. Do not
  expose model download, shell, file, MCP, or project-management controls on
  the inference API.
- Multi-session serving, JIT model loading, remote binds, and other expanded
  attack surfaces remain disabled until their own isolation and abuse tests
  pass.
- Record the threat model and exceptions in `docs/SECURITY-BASELINE.md`.

## 4. Target hardware and compatibility evidence

- Primary target: ARM64 RK3588 host (especially Orange Pi 5 Plus) with an AMD
  Instinct MI50 32 GiB / gfx906 attached through PCIe 3.0 x4 / OCuLink.
- RK3588 PCIe is non-coherent. Do not enable `HSA_FORCE_FINE_GRAIN_PCIE=1`.
  The MI50 platform work documents `HSA_USERPTR_FOR_PAGED_MEM=0` for the
  experimental non-coherent-host path; preserve that constraint unless
  hardware evidence supersedes it.
- Vulkan/RADV is a bring-up/fallback path. HIP on gfx906 requires an explicitly
  compatible ROCm build and an MI50 runtime qualification. Do not infer HIP
  support from an x86 CPU build, ARM64 compile, or image assembly.
- RK3588 Mali graphics/compute and Rockchip RKNPU/RKLLM are independent
  drivers/runtimes. RKLLM converted artifacts and RKNPU2 GGUF artifacts need
  separate provenance and capability checks. NPU inference remains
  experimental until a physical board test proves actual NPU use and correct
  output. Mali LLM offload must be justified by measured benefit, not device
  enumeration.
- Check BAR sizing, firmware, PCIe link, driver probe, KFD, render nodes, and
  device permissions separately. A 32 GiB GPU does not imply that its BAR fits
  the RK3588 PCIe aperture.
- Treat the RK3588 mainline 'rocket' accelerator path, Rockchip 'rknpu'/RKNN/
  RKLLM stacks, and out-of-tree 'rknpu' drivers as distinct ABI combinations.
  Device-tree enumeration or a device node does not prove RKLLM or RKNPU2
  compatibility. Record the bound driver/module, sysfs association, exact
  runtime/library versions and node permissions before selecting a backend.
  Never run competing NPU engine processes until concurrency is qualified.
- Separate host-only tests, x86 CI, cross-builds, emulation, image audits,
  physical board boot, GPU detection, HIP correctness, and performance results.
  State exactly which level each result proves.
- Hardware, timing, thermal, PCIe, DMA/coherency, and GPU stability claims
  remain unverified until tested on the actual target.
- Board-side checks must run from a fresh install with short commands:
  `sudo ./check` (all), `sudo ./check npu`, `sudo ./check mi50` from the
  repository root. Keep `./check` read-only, add new hardware gates as
  subcommands, and cover them with fake-root tests in
  `tests/test_check_entrypoint.py`. Tests that open device nodes or allocate
  driver buffers go in `./test <name>` instead (tests in
  `tests/test_test_entrypoint.py`); never load/unload modules or flash there. When an emulator cannot model a path,
  state the limitation and route its verification to `./check` on the
  board after the full image build; do not invent emulator behaviour.
- `docs/HARDWARE-TESTS.md` is the single on-hardware run sequence. When a
  board-side command, hardware gate or pass criterion is added or changed,
  update it in the same change.

## 5. Image and runtime reproducibility

- The maintainer's separate local source-clone workflow is documented in
  `docs/LOCAL-BUILD.md` and driven by `scripts/build-local.sh`. It must verify
  both immutable gitlinks and clean source checkouts, preserve one `build/`
  directory per repository, and never clone/reset/stash the source trees.
  A supplied containerd root must be verified against the daemon selected by
  `dockerd`; only an explicit `docker-armbian` option may switch the profile.

- Pin the Armbian framework, kernel branch/version, U-Boot revision, ROCm
  revision, llama.cpp-compatible backend revision, Python dependency set,
  and all patches used for each candidate image.
- Keep build-host tools and target-rootfs packages separate. Do not execute
  target binaries on the builder unless the execution method is explicitly
  validated for that binary and architecture.
- Build the image from pinned source inputs. Generate a manifest containing
  component revisions, patch hashes, package versions, model/runtime
  configuration, and image SHA-256.
- Verify the final root filesystem read-only where practical: ELF architecture,
  DT_NEEDED dependencies, service users/permissions, systemd unit syntax,
  device rules, model/cache paths, API bind/auth defaults, and absence of
  secrets.
- A reproducible image build is not a physical boot or runtime qualification.
- Maintain a complete default standalone product profile and a separate
  optional Proxmox profile. The source-built Proxmox VE dashboard belongs to
  the Proxmox profile; it is not a dependency of the standalone image or each
  worker guest.

## 6. Engineering and CI discipline

- Inspect existing workflows before adding another. Prefer adding focused
  jobs or steps to the existing workflow when the trigger and lifecycle match.
  Keep expensive full-image builds and hardware qualification separate from
  fast deterministic source tests.
- Use mocks/fixtures for PCIe, DRM/KFD, systemd, network, and hardware paths in
  ordinary CI. Do not make routine CI depend on live services or attached GPUs.
- Run focused tests first, then all affected suites, syntax/lint/static checks,
  packaging checks, and a final diff/status review. Inspect exit codes and
  output; a queued workflow is not a pass.
- Preserve benchmark provenance: exact model/checkpoint and tokenizer hashes,
  quantization, prompt set, backend/build commit, context, flags, device,
  warm-up, preload, session layout, per-run timings, and output/parity results.
- For A/B performance work, use controlled order, fresh processes, repeated
  trials, spread/noise, and answer/output fidelity checks. Do not promote an
  isolated microbenchmark win as a model-level win.
- Prefer short sequential terminal commands with visible output. Avoid opaque
  command chains and unnecessary `set -e`, `exec`, or `exit` wrappers that
  hide intermediate failures. Never force-push.

## 7. Plans, progress, and handoffs

- For substantial work, continue the existing plan/progress/handoff documents;
  do not create competing status files.
- Update `docs/PLAN.md` when scope, dependencies, priority, or sequence changes.
  Update `docs/PROGRESS.md` and `docs/HANDOFF.md` at the end of every work
  turn that advances the integration.
- Record date, exact branch/commit and gitlink revisions, changed paths,
  commands/tests, CI run links, observed results, blockers, risks, and what
  remains unverified.
- A handoff must work without chat history and must order the next steps.
- When a workstream reveals a durable path, command, hardware constraint,
  upstream dependency, security rule, or recurring failure, update this file
  or the narrowest relevant nested AGENTS file in the same workstream. Keep
  instructions actionable and verified; do not put volatile status here.

## 8. Upstream and licensing

- Check relevant upstream commits, release notes, supported architectures,
  advisories, and compatibility notes before changing Linux, U-Boot, TF-A,
  ROCm, Mesa, llama.cpp/mx-llama.cpp, or OmniCortex integrations.
- Preserve source licenses, attribution, patch provenance, and exact pins.
  Do not commit proprietary VBIOS/firmware, private model files, credentials,
  or generated model artifacts that are not licensed for redistribution.
- Distinguish upstream facts from local assumptions, experimental patches,
  derived estimates, and physical measurements.

## 9. Release-driven source pin maintenance

- Treat the MI50 platform and OmniCortex gitlinks as intentional immutable pins between updates, not as permanently frozen revisions.
- Check both source repositories for newly published stable releases on the scheduled release-pin workflow and before image candidate builds. Ignore drafts and prereleases unless the integration plan explicitly opts into them.
- When a new stable release is published, resolve its tag to the exact commit SHA, inspect the full change range from the current gitlink, read the component's current `AGENTS.md` and release notes, and review build/runtime/security compatibility.
- Open a focused Carbide pin-update PR for release commits that advance the current pin. Never downgrade a pin to an older release tag, and do not update automatically across divergent histories; flag those cases for manual review.
- The pin-update PR must run the relevant Carbide CI and component-level source/build checks. Merge only after the exact candidate pin passes review. Record the release tag, commit SHA, source diff, test evidence, and any deferred changes in `docs/PROGRESS.md` and `docs/HANDOFF.md`.
- A release notification or tag alone is not evidence of ARM64 buildability, MI50 compatibility, or physical hardware qualification.

## Tool economy and cost control

- Before choosing a tool or external service, assess whether it consumes a finite quota, metered credits, paid compute, or other billable resources. Prefer methods that avoid recurring or finite usage costs when they can achieve the same result reliably.
- Prefer existing local capabilities, cached artifacts, built-in integrations, direct APIs, and free/public resources where appropriate. Use metered browser automation or paid external services only when the required interaction or capability is genuinely unavailable through lower-cost methods.
- Do not use a costly or quota-limited capability for routine work when an equivalent lower-cost method is available. Batch related read operations, avoid redundant polling and searches, reuse verified results, and keep test matrices and validation runs proportionate to the question being answered.
- Do not incur charges, purchase credits, enable paid services, start paid compute, or change billing plans without the repository owner's explicit approval. If a required operation has a material or uncertain cost, stop and explain the cost/benefit before proceeding.
- Never trade away correctness, security, provenance, or required validation merely to save cost. Record when a lower-cost check is only partial, synthetic, or otherwise weaker than the required qualification.
