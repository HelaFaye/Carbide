# Progress

Updated: 2026-12-02

## Current integration state

Carbide `main` contains the initial integration tree. Its bootstrap tree commit
is `11b49ab610e997db81382ffe99817a9329034d79`; subsequent commits update the
README, progress, and handoff. Always resolve the live `main` ref before
starting work rather than treating a hash in an older status entry as the
current head.

The latest recursive GitHub tree inspection verified the root docs,
`.gitmodules`, and two mode-`160000` gitlinks. The GitHub API confirms the
gitlink object IDs below. A local recursive clone was not performed in this
environment.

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
- Created the initial Carbide README and integration documentation on `main`.
- Added `platform/mi50-arm` and `workbench/omnicortex` as gitlinks, with
  `.gitmodules` recording their source URLs.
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
  blocked and has not been applied. The extracted text gives
  `DDRCTL_STAT=0x10014`, `RFSHSET1TMG0_FREQ0=0x0600`,
  `RFSHSET1TMG1_FREQ0=0x0604`, `RFSHCTL0=0x10208`,
  `SWCTL=0x10C80`, and `SWSTAT=0x10C84`; `refresh_update_level` is bit 4
  of RFSHCTL0, not bit 1 of a register at 0x0060.
- Tried the TRM PDF screenshot endpoint on two mirrors; both returned access
  errors. The register review cites extracted TRM text and is not described as
  visual-PDF verification.

## Carbide gateway milestone

Added and committed the initial Go gateway under `server/`:
- `server/gateway/gateway.go` and `gateway_test.go`;
- `server/cmd/carbide-gateway/main.go`;
- `server/systemd/carbide-gateway.service`;
- `server/AGENTS.md`, `server/README.md`, and `server/go.mod`;
- root workflow `.github/workflows/ci.yml` (the first draft was mistakenly
  placed below `server/.github` and was removed because GitHub only discovers
  repository-root workflows).

Local validation from `server/` using Go 1.23.2:
```bash
go test -race ./...
go vet ./...
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags='-s -w' \
  -o /tmp/carbide-gateway-arm64 ./cmd/carbide-gateway
```
All completed successfully. `file` and `readelf` identify the output as a
static 64-bit AArch64 ELF. `systemd-analyze verify
server/systemd/carbide-gateway.service` also passed with a temporary expected
`ExecStart` binary present in the validation environment.

The root CI workflow was triggered on commit
`5a02fb9170da29eb99c8e3c13690939729d1759b`: run
[47019380770](https://github.com/HelaFaye/Carbide/actions/runs/47019380770).
At the last check the job was in progress at Go setup; race tests, vet, and the
CI-side ARM64 cross-build had not yet reported results. Do not mark this
commit's CI green until the run completes.

## Not yet done

- No recursive local clone or git-submodule checkout verification has run.
- The inference engine itself is not yet packaged or supervised. The gateway
  expects a loopback backend at `127.0.0.1:8081`; this is a provisional port,
  not a verified mx-llama.cpp contract.
- The exact mx-llama.cpp revision and CLI/API route compatibility remain to be
  pinned and tested on ARM64.
- Model-directory confinement, model allowlists, artifact hash enforcement,
  completion-token limits, and engine-specific timeouts remain unimplemented.
- No locked ARM64 OmniCortex runtime dependency set or Studio systemd service
  exists yet.
- No image composition, rootfs audit, or Carbide image build has been run.
- No physical RK3588 boot, MI50 detection, HIP execution, inference soak, or
  security qualification has been run from Carbide.
