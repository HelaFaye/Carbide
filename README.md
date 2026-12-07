# Carbide

Carbide is the integration repository for a hardened, ARM-first LLM serving
platform. Its initial target is an AMD Instinct MI50 (Vega 20, gfx906) attached
to an ARM64 RK3588 host such as the Orange Pi 5 Plus.

The project brings three workstreams together without erasing their provenance:

- **MI50 platform enablement** — kernel/amdgpu/KFD, firmware, PCIe/BAR and
  coherency work, ARM64 ROCm/HIP, Vulkan fallback, and Armbian image support.
- **Carbide serving** — the authenticated Go API gateway is the first
  executable component; Carbide also owns the separate inference engine
  service, deployment defaults, image integration, and end-to-end qualification.
- **OmniCortex workbench** — model/library management, evaluation, orchestration,
  and its Studio interface. OmniCortex is a workbench and API client layer;
  it is not a substitute for Carbide's independently hardened inference
  service.

## Initial source pins

The first integration commit records these source repositories as git
submodules, retaining their independent histories and root-level engineering
guidance:

| Component | Pinned source | Revision | State |
| --- | --- | --- | --- |
| MI50 platform | [HelaFaye/mi50-arm](https://github.com/HelaFaye/mi50-arm) | `52a37357d840fc19b8a9145d1bcde96322a4c88a` | Default branch head at integration review |
| OmniCortex | [HelaFaye/OmniCortex](https://github.com/HelaFaye/OmniCortex) | `dfdd97cfd1757ac85f1c73b04240a4d08fe9c829` | `main` after PR #39; contains PR #12 and the OpenAI-compatible endpoint links of PR #38 |

Clone with submodules:

```bash
git clone --recurse-submodules https://github.com/HelaFaye/Carbide.git
```

To initialize or refresh the pinned components in an existing clone:

```bash
git submodule update --init --recursive
```

Submodule revisions are intentional pins, not floating branch tracking.
Updates require reviewing the source diff, its own `AGENTS.md`, CI evidence,
and hardware/runtime claims before changing the gitlink in Carbide.

## Target architecture

```text
ARM64 RK3588 host
  ├─ Linux + amdgpu/KFD + Vega20 firmware
  ├─ AMD MI50 (gfx906, 32 GiB) over PCIe 3.0 x4 / OCuLink
  ├─ Carbide inference service
  │    └─ pinned llama.cpp-compatible backend
  │         ├─ HIP / gfx906 (preferred after qualification)
  │         └─ Vulkan / RADV (bring-up and fallback path)
  └─ OmniCortex Studio and evaluation tools
       └─ OpenAI-compatible API pointed at Carbide
```

The target is experimental. The MI50/RK3588 combination has known integration
constraints: PCIe coherency, BAR sizing, kernel-driver support, KFD device
access, gfx906 runtime coverage, and the non-coherent-host memory policy.
Compilation and image assembly do not prove that the physical GPU is stable or
that HIP inference works.

## Carbide gateway

The initial gateway source is in `server/`. It provides a loopback-only
OpenAI-compatible front door, client bearer authentication, TLS-required
remote binds, and a private Unix-domain engine socket with a separate engine
API key. The engine runs as a separate unprivileged, GPU-enabled service.
See [server/README.md](server/README.md) and
[docs/ENGINE-REVIEW.md](docs/ENGINE-REVIEW.md).

## Security baseline

- Carbide's serving API defaults to loopback-only exposure.
- A non-loopback listener requires a high-entropy bearer token and TLS, unless
  an explicit, documented VPN or TLS-terminating proxy boundary is configured.
- The inference process must not run as root. Systemd/device permissions must
  grant only the required access to the GPU and model directories.
- Model and tokenizer downloads must be revision-pinned and hash-verified.
  Remote model code is not trusted by default.
- Secrets never enter command logs, benchmark reports, manifests, or image
  artifacts.
- Multi-session serving stays disabled by default until per-session isolation,
  fairness, memory headroom, and hardware performance gates pass.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/SECURITY-BASELINE.md](docs/SECURITY-BASELINE.md), and
[docs/PLAN.md](docs/PLAN.md).

## Current status

- The repository was empty at the start of integration; this commit establishes
  the monorepo structure and source pins.
- OmniCortex is pinned to its `main` at `dfdd97c` (2026-12-07). The previous pin, `c310dbc`, was a PR #12
  head that is no longer on any OmniCortex branch after that PR was revised and merged. CI on the pinned tree is
  software/CPU evidence, not MI50/HIP qualification.
- MI50 image PR #3 is open but currently non-mergeable against its stated base.
  Carbide does not silently depend on that unmerged branch.
- Gateway source tests, `go vet`, and the static ARM64 Linux cross-build pass
  in GitHub CI run [47020892546](https://github.com/HelaFaye/Carbide/actions/runs/47020892546).
  This run validates the gateway source and cross-build, not an engine/GPU runtime.
- `carbide-engine.service` is an integration template for a Unix-socket,
  API-key-protected MX llama-server. The MX fork is a reviewed candidate, not
  yet an accepted release dependency; see [ENGINE-REVIEW.md](docs/ENGINE-REVIEW.md).
- The locked ARM64 engine binary/model, image composition, OmniCortex target
  dependencies, and Studio service are not yet built.
- The supplied RK3588 SPL refresh patch is blocked by register-map mismatches
  against the Rockchip RK3588 TRM. See
  [docs/HARDENING-REVIEW.md](docs/HARDENING-REVIEW.md).
- No physical RK3588/MI50 boot, PCIe/KFD, ROCm/HIP inference, soak, or security
  penetration result is claimed.

The ordered engineering plan and handoff are maintained in `docs/`.
