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
| MI50 platform | [HelaFaye/mi50-arm](https://github.com/HelaFaye/mi50-arm) | `5e3a328d34dfed43a975381967cc2d2a59d57e16` | Reviewed Resolute local image builder from PR #5; exact-head source and gfx906 compile CI passed |
| OmniCortex | [HelaFaye/OmniCortex](https://github.com/HelaFaye/OmniCortex) | `c310dbcb5194d4208024ae04e85b53da75ee555b` | Tested PR #12 integration pin; PR merged 2026-12-04; pin unchanged pending a stable release or integration need |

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

- The repository began as an integration skeleton. The MI50 platform pin now includes the reviewed local Resolute image-builder path; the OmniCortex pin remains unchanged because neither source project has published a stable GitHub Release.
- The OmniCortex PR #12 head passed its exact-head CI run
  [47003800221](https://github.com/HelaFaye/OmniCortex/actions/runs/47003800221).
  That is software/CPU integration evidence, not MI50/HIP qualification.
- MI50 image-builder PR #3 was stale and non-mergeable; its replacement, [PR #5](https://github.com/HelaFaye/mi50-arm/pull/5), is based on the current platform tip and has passed exact-head source and gfx906 compile CI. Carbide pins its exact builder commit. The expensive full ROCm/image build and physical hardware tests remain outstanding.
- Carbide CI run [47023158723](https://github.com/HelaFaye/Carbide/actions/runs/47023158723)
  passed Go race tests, `go vet`, Studio linked-host credential tests, systemd
  provisioning tests, and the static ARM64 Linux gateway cross-build. This is
  software/compile evidence, not an engine or GPU runtime test.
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


## Build entry point

Carbide's thin platform-base adapter is
[`image/build-platform-base.sh`](image/build-platform-base.sh), with its
requirements and scope documented in [`image/README.md`](image/README.md).
Once the reviewed local builder is present in the pinned MI50 platform
submodule, run:

```bash
git submodule update --init --recursive
sudo -v
export MI50_BUILDER_ROOT=/path/to/large-volume/mi50-builder
bash image/build-platform-base.sh all --check-only
bash image/build-platform-base.sh all
```

This first builds the MI50/Resolute platform base, not the finished Carbide
product image. The gateway, separately pinned inference engine, and
OmniCortex Studio still need to be packaged and audited in the target rootfs.
