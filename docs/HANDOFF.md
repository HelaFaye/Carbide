# Engineering handoff

Updated: 2026-12-02

## Repository state

Carbide is the integration monorepo. Its current `main` commit is
`11b49ab610e997db81382ffe99817a9329034d79`. The recursive GitHub tree has
been verified and contains the root integration docs, `.gitmodules`, and two
gitlinks. A local recursive clone has not yet been run in this environment.

Initialize the source components with:

```bash
git clone --recurse-submodules https://github.com/HelaFaye/Carbide.git
# Or, inside an existing clone:
git submodule update --init --recursive
git submodule status
```

The integration pins are:

- `platform/mi50-arm`: `52a37357d840fc19b8a9145d1bcde96322a4c88a`
- `workbench/omnicortex`: `c310dbcb5194d4208024ae04e85b53da75ee555b`

Inspect `git submodule status` before changing either pin. The workbench pin
is the head of open OmniCortex PR #12; exact-head CI run 47003800221 succeeded.
The MI50 image-builder PR #3 head is
`af3b4e1f57c5011fde5a749b05d52ebe06f8ebcb`, but that PR is currently
non-mergeable against the base recorded on the PR. Do not silently substitute
its branch for the platform pin.

## Authoritative files

- `AGENTS.md` — Carbide integration rules and security/hardware boundaries.
- `docs/ARCHITECTURE.md` — component ownership and runtime boundaries.
- `docs/PLAN.md` — ordered integration plan.
- `docs/PROGRESS.md` — current source and validation state.
- `docs/SECURITY-BASELINE.md` — server and workbench exposure rules.
- `docs/HARDENING-REVIEW.md` — why the submitted RK3588 SPL refresh patch
  is blocked.

Read the component-level guidance before working inside a submodule:
`platform/mi50-arm/AGENTS.md` and `workbench/omnicortex/AGENTS.md`.

## Immediate next steps

1. Clone Carbide with submodules and verify both checked-out commits against
   the gitlinks. Keep the source working trees clean before editing.
2. Complete a file-level review of OmniCortex PR #12 and its documentation/
   benchmark changes; decide whether to merge it upstream or retain the
   already-tested PR-head pin.
3. Rebase/review MI50 PR #3 against the current platform head or port its
   image-builder improvements into Carbide-owned image code. It is currently
   non-mergeable and its PR head had no associated pull-request workflow run
   in the check performed for this handoff.
4. Lock the target engine repository and commit, then specify a minimal
   command/health/API contract for the Carbide daemon. OmniCortex's
   `docs/MX_LLAMA.md` documents the mx-llama.cpp fork and gfx906 build
   options, but the physical MI50 HIP build/runtime remains unverified.
5. Continue the gateway work from `server/`. The initial authenticated API
   front door is implemented and locally tested; run 47019380770 to completion
   before treating CI as green.
6. Pin the exact mx-llama.cpp revision, compile the ARM64 HIP backend, confirm
   its supported endpoints/flags, then add a separate `carbide-engine.service`
   with only the required MI50 device access. Keep the gateway unprivileged and
   independent from GPU access.
7. Add model-path confinement, an explicit model allowlist, verified model
   artifact hashes, prompt/completion limits, and engine-specific timeouts.
8. Add OmniCortex's core/no-PyTorch runtime to the image with a hash-locked
   ARM64 dependency set, a separate service identity, and a distinct Studio
   exposure policy. Do not install research/training dependencies by default.
7. Correct and test the RK3588 refresh-register design before adding a
   U-Boot patch to any image build.
8. Add image-integrity and target-rootfs tests to a Carbide workflow; keep the
   long image build and physical hardware gates separate.

## Safety and evidence boundaries

Do not flash U-Boot, change DDR timings, enable the optional memory guard
overlay, or run destructive hardware tests from a cloud environment. These
require the physical board, a captured original bootloader/recovery method,
correct UART access, and an explicitly reviewed test procedure.

The submitted patch's SHA-256 is verified, not its hardware correctness. Its
RK3588 register programming is not safe to apply as submitted. See
`docs/HARDENING-REVIEW.md` for the exact register mismatches and redesign
requirements.

No Carbide image, running server, successful Orange Pi boot, MI50 HIP runtime,
or security qualification has yet been produced by the integration bootstrap.
