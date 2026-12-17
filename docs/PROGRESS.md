# Progress

Updated: 2026-12-07

## Integration structure and source pins

Carbide is the destination monorepo. The root README, AGENTS policy,
architecture, plan, progress, handoff, security baseline, and engineering
reviews are maintained here. The source projects remain pinned git submodules
so their commit histories and component-specific instructions stay authoritative.

| Component | Gitlink revision | Current status |
| --- | --- | --- |
| `platform/mi50-arm` | `52a37357d840fc19b8a9145d1bcde96322a4c88a` | Default branch head inspected; image-builder PR #3 remains open and non-mergeable |
| `workbench/omnicortex` | `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` | OmniCortex `main` after PR #39 (2026-12-07); CPU/x86 CI only, see below |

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

## OmniCortex pin and Studio link type (2026-12-07)

**Changes:**
- `workbench/omnicortex`: `c310dbcb5194d4208024ae04e85b53da75ee555b` → `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` (OmniCortex `main`).
- `server/tools/configure-omnicortex-links.py` writes `"kind": "openai"` in the link. Without it, OmniCortex
  treats the gateway as another OmniCortex Studio (`link:Carbide`). With it, OmniCortex treats the gateway as an
  OpenAI-compatible inference endpoint (`openai:Carbide`), used for inference only. That is the endpoint kind
  OmniCortex PR #38 added.

**Why the pin moved:**
- The old pin is on no OmniCortex branch: PR #12's branch was rewritten before it merged.
- PR #12's final head `8a6bc48` is an ancestor of `dfdd97c`.
- Between the two pins, 357 commits changed 119 files. `requirements.txt` and `requirements-core.txt` did not
  change.

**OmniCortex CI on `dfdd97c`:**
- 8 checks passed.
- The macOS ARM64 installer check was cancelled twice without a runner and has been re-run.
- `dfdd97c` has the same tree as PR #39's head `a4d5ff7`, where every check passed, macOS ARM64 included.
- All of this is CPU/x86 software evidence, not MI50/HIP.

**Checked locally against `dfdd97c` (x86 Linux, Python 3, no ARM64, no GPU):**
- **Studio flags:** every option `carbide-studio.service` passes is in `viz/studio.py --help`.
- **The link end to end:**
  - A fake OpenAI-compatible gateway listened on `127.0.0.1:7869` and checked the bearer token.
  - This helper wrote `links.json`.
  - Studio ran with the service's flags and a Studio token.
  - `/v1/models` listed `Carbide:mi50-test-model` owned by `openai:Carbide`.
  - A `/v1/chat/completions` request reached the gateway and returned its answer.
- **The same check without `kind`:** the model was owned by `link:Carbide`.
- **Logs:** the gateway token appeared in none of them.
- **Tests:** `python3 -m unittest discover -s tools -p 'test_*.py'` (6 tests) passed. They now assert the
  link's exact keys and kind.

**Not verified:**
- the ARM64 OmniCortex environment;
- the systemd sandbox with the new pin;
- the real gateway and engine;
- MI50/HIP.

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

- Exact-head run
  [47022397609](https://github.com/HelaFaye/Carbide/actions/runs/47022397609)
  completed successfully on commit `91630ad23c1352b5c8bfcb40fdf26583a6de0be9`.
  It passed Go race tests, `go vet`, OmniCortex linked-host credential
  tests, and the ARM64 Linux cross-build.
- The systemd provisioning regression and expanded service-group changes
  were added after that run. The next exact-head run must complete before
  those additions are marked CI-verified.
- Earlier local Go 1.23.2 validation also passed the gateway race suite,
  vet and static ARM64 cross-build.

## Other source and hardware findings

- MI50 PR #3 remains open and non-mergeable against its recorded base. Its
  head is `af3b4e1f57c5011fde5a749b05d52ebe06f8ebcb`; do not merge it
  blindly. Port or rebase image-builder improvements after review.
- OmniCortex PR #12 merged in a revised form. The old pin `c310dbc` is not an ancestor of its
  final head and is on no OmniCortex branch, so the gitlink moved (next section).
- The supplied rowhammer patch archive hash is verified:
  `e8dc329652b93265284ea6a01f32de851af91d84764bde33568ebf1f49595058`.
  Its RK3588 SPL refresh offsets/bitfields conflict with the extracted RK3588
  TRM. It was not applied; see `docs/HARDENING-REVIEW.md`. The PDF screenshot
  endpoint failed twice, so visual-PDF verification is not claimed.

## Not yet done

- No local recursive clone or submodule checkout verification (the 2026-12-07 pin update edited the gitlink
  without checking the submodule out; its tree was inspected in a separate OmniCortex clone).
- No complete MX fork-only audit, ARM64 ROCm/HIP build, real engine launch,
  engine-to-gateway integration, or GPU parity test.
- No enforced model allowlist/path confinement, immutable model/tokenizer
  hashes, completion-token limit, or engine-specific timeout.
- No locked ARM64 OmniCortex core/no-PyTorch environment or assembled image.
- No target-rootfs audit, physical RK3588 boot, MI50 enumeration, HIP
  correctness/parity, inference soak, memory/thermal qualification, or
  complete security assessment.
