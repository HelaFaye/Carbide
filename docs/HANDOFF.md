# Engineering handoff

Updated: 2026-12-02

## Repository state

Carbide is the integration monorepo. The initial commit creates its policy and
source-component structure. The two component directories are git submodules;
initialize them using:

```bash
git submodule update --init --recursive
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

1. Confirm the initial Carbide tree and both gitlinks on GitHub. Clone with
   `--recurse-submodules` and verify the exact checked-out SHAs.
2. Review OmniCortex PR #12's full diff and tests against the current branch
   state; decide whether to merge it upstream or keep the exact tested pin.
3. Rebase/review MI50 PR #3 against the current platform head or port its
   image-builder improvements into Carbide-owned image code. It is currently
   non-mergeable and its current CI run list for the PR head was empty.
4. Lock the target engine commit and its exact build flags. OmniCortex's
   `docs/MX_LLAMA.md` documents the mx-llama.cpp fork and gfx906 build
   options, but a physical MI50 HIP build/runtime remains unverified.
5. Implement the Carbide systemd service and API security tests before enabling
   any non-loopback access.
6. Add OmniCortex's core/no-PyTorch runtime to the image with a hash-locked
   ARM64 dependency set, a separate service identity, and a distinct Studio
   exposure policy.
7. Correct and test the RK3588 refresh register design before adding the
   U-Boot patch to any image build.
8. Add image-integrity and target-rootfs tests to an existing Carbide workflow;
   keep the long image build and physical hardware gates separate.

## Safety and evidence boundaries

Do not flash U-Boot, change DDR timings, enable the optional memory guard
overlay, or run destructive hardware tests from a cloud environment. These
require the physical board, a captured original bootloader/recovery method,
correct UART access, and an explicitly reviewed test procedure.

The submitted patch's SHA-256 is verified, not its hardware correctness. Its
RK3588 register programming is not safe to apply as submitted. See
`docs/HARDENING-REVIEW.md` for the exact mismatches.

No Carbide image, running server, successful Orange Pi boot, MI50 HIP runtime,
or security qualification has yet been produced by the integration bootstrap.
