# Progress

Updated: 2026-12-02

## Current integration head

Carbide was an empty Git repository when this work began. The initial
integration commit establishes the root architecture, governance, progress,
handoff, hardening review, security baseline, and source-component pins.

## Source revisions

| Component | Gitlink revision | Evidence/state |
| --- | --- | --- |
| `platform/mi50-arm` | `52a37357d840fc19b8a9145d1bcde96322a4c88a` | Current default branch head inspected; MI50 PR #3 remains open and non-mergeable |
| `workbench/omnicortex` | `c310dbcb5194d4208024ae04e85b53da75ee555b` | OmniCortex PR #12 head; exact-head CI 47003800221 completed successfully |

The original repositories remain unchanged by the Carbide bootstrap. Their own
AGENTS files and project-specific test suites remain the source of component
engineering rules.

## Work completed this turn

- Verified Carbide's GitHub repository was empty before the initial commit.
- Inspected MI50 platform `AGENTS.md`, README, Armbian image guide and image
  CI workflow.
- Confirmed MI50 PR #3 changes 12 files, is open, and is currently
  non-mergeable; its current head is
  `af3b4e1f57c5011fde5a749b05d52ebe06f8ebcb`.
- Inspected OmniCortex `AGENTS.md`, README, compatibility matrix, ARM gfx906
  profile, Studio guide, MX-LLAMA guide, and no-PyTorch core requirements.
- Confirmed OmniCortex PR #12 is open, its current head is
  `c310dbcb5194d4208024ae04e85b53da75ee555b`, and exact-head workflow
  `47003800221` completed successfully. The run is CPU/x86 evidence, not
  gfx906/HIP hardware qualification.
- Decoded the supplied rowhammer patch and verified its decompressed size is
  56,171 bytes and SHA-256 is
  `e8dc329652b93265284ea6a01f32de851af91d84764bde33568ebf1f49595058`.
- Reviewed the RK3588 TRM Part 2 extracted register tables. The proposed SPL
  patch uses offsets/fields that do not match the RK3588 register map; it is
  blocked and has not been applied.
- Tried the TRM PDF screenshot endpoint; it returned an access error. The
  register review therefore cites extracted TRM text and has not been described
  as visual-PDF verification.

## Not yet done

- No image has been built by Carbide.
- No Carbide inference daemon, systemd service, or rootfs integration scripts
  exist yet.
- No locked ARM64 OmniCortex runtime dependency set exists.
- No ARM64 cross-build or target-rootfs validation has run from Carbide.
- No physical RK3588 boot, MI50 detection, HIP execution, inference soak, or
  security test has been run from Carbide.
