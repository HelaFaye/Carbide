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
| MI50 platform | [HelaFaye/mi50-arm](https://github.com/HelaFaye/mi50-arm) | `860b28c9b6d26568b7688f8132d7f7f566206b2d` | mi50-arm `main` after PRs #23–#29 (Armbian `3342199`, Linux 6.18.70, ROCm 6.3.3); same core pin as VexRock; physical MI50 qualification remains outstanding |
| OmniCortex | [HelaFaye/OmniCortex](https://github.com/HelaFaye/OmniCortex) | `7995db0932ceb1a0b03f8a4990b1e3144785830c` | OmniCortex `main` after PRs #60–#65 (v0.1.2 preparation); full software suite passed; hardware qualification remains external |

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

For the maintainer's existing independent Carbide, MI50 and OmniCortex clones,
use [docs/LOCAL-BUILD.md](docs/LOCAL-BUILD.md) and `scripts/build-local.sh`.
The runbook documents the three repository paths, exact gitlink checks, separate
`build/` directories, and the optional `docker-armbian` containerd-store switch.

## Default product and optional Proxmox deployment

**Standalone is the default.** The standard Carbide installation is a complete
all-in-one product on one machine: Studio/workbench, control plane, worker,
authenticated inference gateway and the selected local execution runtimes.
Open the browser on that same machine; another client or a separate management
machine is optional, not required.

```text
Standalone Carbide host (default)
  ├─ Linux + hardware drivers
  ├─ Carbide Studio / control plane / worker
  ├─ authenticated gateway
  └─ capability-selected execution backends
       ├─ AMD MI50 (gfx906): ROCm/HIP, Vulkan separately qualified
       ├─ RK3588 NPU: RKLLM or reviewed RKNPU2 backend
       ├─ RK3588 Mali: graphics/display; compute only if benchmarked
       └─ CPU fallback and control workloads
```

Proxmox VE is an optional profile when multiple GPUs/accelerators share a host
and should be isolated into different LXC workers. Keep the PVE host focused
on virtualization, storage/networking and kernel drivers; put only the worker
agent, selected engine(s), gateway and required model/runtime/device access in
each execution guest. Run Studio/control in a separate management guest on
the same physical host or on another machine. The browser may be local to
either one.

The Proxmox VE dashboard is a separate PVE product artifact. Build its server,
classic UI, browser console and mobile assets from reviewed Proxmox sources
only for the optional Proxmox profile. Carbide may later integrate PVE
lifecycle management through a separately authenticated, least-privilege PVE
API; do not add PVE administration to the OpenAI-compatible inference API.

## Hardware checks on a fresh install

The full on-hardware test sequence, with pass criteria, is in
[docs/HARDWARE-TESTS.md](docs/HARDWARE-TESTS.md). On the board, from a fresh image install:

    git clone https://github.com/HelaFaye/Carbide.git
    cd Carbide
    git submodule update --init platform/mi50-arm
    sudo ./check          # every check; saves carbide-check-<UTC time>.log
    sudo ./check npu      # RK3588 NPU: all 3 cores bound, or why not
    sudo ./check mi50     # MI50 checks from the pinned platform/mi50-arm
    sudo ./test memsync   # active: RKNPU MEM_SYNC edge cases + stress (needs gcc, git, network)

`./check` is read-only and prints PASS/WARN/FAIL per check, then
`RESULT: PASS` or `RESULT: FAIL`; work through the first FAIL. For an
unbound NPU it lists each core's deferred-probe reason, the NPU supply
regulator and the SCMI clock driver state (debugfs must be mounted:
`sudo mount -t debugfs none /sys/kernel/debug`). A pass shows enumeration
and driver binding only, not NPU job submission or inference.

`./test` holds active tests that open device nodes and allocate or sync
driver buffers; run them after `./check` passes. `sudo ./test memsync`
fetches the pinned RKNPU driver source, applies Carbide's MEM_SYNC
patches, builds the upstream stress test and runs it against the loaded
module (issue #4). It writes `carbide-test-memsync-<UTC time>.log`.

## Heterogeneous accelerator policy

MI50, RK3588 Mali and RK3588 NPU are distinct devices, not one pooled GPU.
The NPU has two viable LLM research paths: Rockchip's model-conversion plus
RKLLM runtime, and a community RKNPU2 backend for llama.cpp. Neither is yet an
approved Carbide production backend. The Mali GPU remains useful for graphics
and display; do not assume its OpenCL path accelerates LLMs. All routes require
backend-specific model formats, runtime detection, actual device-use evidence,
output correctness and benchmark qualification.

The board-side read-only discovery command is python3 scripts/probe-rk3588-npu.py.
It distinguishes device enumeration from a bound driver and does not claim
runtime compatibility or successful NPU execution. See
[docs/NPU-REVIEW.md](docs/NPU-REVIEW.md) before selecting an NPU stack.

The MI50/RK3588 combination is experimental. PCIe coherency, BAR sizing,
kernel-driver support, KFD access, gfx906 runtime coverage and the
non-coherent-host memory policy remain independent qualification gates.
Compilation and image assembly do not prove physical MI50 or NPU inference.

The target is experimental. The MI50/RK3588 combination has known integration
constraints: PCIe coherency, BAR sizing, kernel-driver support, KFD device
access, gfx906 runtime coverage, and the non-coherent-host memory policy.
Compilation and image assembly do not prove that the physical GPU is stable or
that HIP inference works.

## Product service boundary

The standalone installation keeps Studio, the worker, gateway and engine as
separate security principals even though they run on one host. Full product
workbench capabilities remain available; high-risk job execution and model
code paths require explicit authorization and sandboxing. Remote clients are
optional and require authenticated TLS or a trusted VPN. Proxmox is not a
runtime requirement for standalone operation.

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

The Studio linked-host adapter is implemented in `server/tools/configure-omnicortex-links.py` and writes `kind: "openai"`, so Carbide's gateway is treated as an inference endpoint rather than another Studio administration link. Its exact-key and credential tests remain part of the integration gate.

## Current status

The canonical local build procedure is [docs/LOCAL-BUILD.md](docs/LOCAL-BUILD.md). It uses the three maintained source clones and verifies their exact revisions against Carbide's immutable source gitlinks before the MI50 image builder is invoked.

- **Golden integration branch:** Carbide PR #3 was merged into `main` at [`6bb4408`](https://github.com/HelaFaye/Carbide/commit/6bb4408451ce7e2dd9e94fc317c5160000b04361). Its exact PR-head core workflow and post-merge CI passed.
- **MI50 platform pin:** `platform/mi50-arm` is at `860b28c9b6d26568b7688f8132d7f7f566206b2d` (2026-12-24), mi50-arm `main` after PR #26 and PR #27. PR #26 moves the Armbian framework from `db15c9e` to `3342199` and the kernel from Linux 6.18.68 to 6.18.70, and retires the empty CAN override and the `rk3588-1302` HDMI fix that Armbian made obsolete. PR #27 keeps an existing ROCm prefix built under `db15c9e` reusable when its full input digest matches. PR #28 makes patch mode retire the exact CAN/HDMI files an earlier build staged; PR #29 drops a machine-specific default `MI50_VOLUME`. The previous pin `48c9b33` is an ancestor. VexRock pins the same commit. ROCm 6.3.3 remains the production baseline; the TheRock 10.3.0 ARM64 build remains an isolated manual experiment. Physical MI50 PCIe/KFD/HIP qualification is still outstanding.
- **OmniCortex pin:** `workbench/omnicortex` is at `7995db0932ceb1a0b03f8a4990b1e3144785830c` (OmniCortex `main`, merge of OmniCortex PR #65, 2026-12-24), advanced from `ec667e3` in a separate pin-update change. The range adds the v0.1.2 release preparation: the root `VERSION` file (`0.1.2`), which the Android APK, the browser extensions and the release gate read, and the v0.1.2 release notes. The image layer reads that `VERSION` (`omnicortex-setup --version`). The `v0.1.2` tag and its binaries are published separately. It does not change OmniCortex's licence files.
- **External RK3588 RKNPU candidate:** it is not in the MI50 core payload. The current integration candidate adds a local GPL-scoped MEM_SYNC correction, offline sanitizer coverage and Linux 6.18 MODPOST validation. Carbide issue #4 remains open because the zero-length API contract must be reconciled with the older upstream stress-test expectation. The current exact-head RKNPU and Armbian validation runs are [#50765874316](https://github.com/HelaFaye/Carbide/actions/runs/50765874316) and [#50765874522](https://github.com/HelaFaye/Carbide/actions/runs/50765874522); both were in progress when this README was updated. A previous Armbian/QEMU run built and linked `rknpu.ko` but panicked in `clear_page()` during `paging_init()` before initramfs. Keep RKNPU out of the production MI50 image; do not claim module runtime, physical NPU execution or LittleBit hardware inference.
- The next image build is guarded by `scripts/test-next-build.sh`. Run `scripts/build-local.sh test` for the standalone pinned-source test gate; `image` and `build` modes run it automatically after read-only preflight/prefix checks and before writes. Full details and prerequisites are in [docs/LOCAL-BUILD.md](docs/LOCAL-BUILD.md); reports are retained under `Carbide/build/test-reports/`.
- `carbide-engine.service` remains an integration template for a Unix-socket, API-key-protected MX llama-server. The MX fork is a reviewed candidate, not yet an accepted release dependency; see [ENGINE-REVIEW.md](docs/ENGINE-REVIEW.md).
- The locked ARM64 engine binary/model, complete image composition, OmniCortex target dependencies, and Studio service are not yet built. No physical RK3588/MI50 boot, PCIe/KFD, ROCm/HIP inference, soak, or security-penetration result is claimed.
- The supplied RK3588 SPL refresh patch remains blocked by register-map mismatches against the Rockchip RK3588 TRM. See [docs/HARDENING-REVIEW.md](docs/HARDENING-REVIEW.md).

The ordered engineering plan and handoff are maintained in `docs/`.


## Build entry point

For the existing independent source clones, the canonical procedure is
[docs/LOCAL-BUILD.md](docs/LOCAL-BUILD.md), driven by
[scripts/build-local.sh](scripts/build-local.sh). Its defaults use the
maintainer's Carbide, MI50 and OmniCortex paths; path arguments are available
for other locations. It verifies both immutable gitlinks and all three clean
source checkouts before building.

```bash
VOL=/path/to/build-volume   # the external drive holding the Carbide, mi50-arm and OmniCortex clones
sudo -v
bash "$VOL/Carbide/scripts/build-local.sh" \
  --carbide-source "$VOL/Carbide" \
  --mi50-source "$VOL/mi50-arm" \
  --omnicortex-source "$VOL/OmniCortex" \
  --builder-root "$VOL/mi50-arm/build" test
```

The standalone `test` command above does not inspect or switch Docker/containerd.
After it passes, activate or verify the external profile using the recorded
`$VOL/containerd-root` path and `--containerd-root`. The launcher resolves the
containerd daemon selected by `dockerd`; independently inspect that live root
with `scripts/inspect-containerd-root.py`. Do not confuse the containerd image
store with the separate Docker data-root reported by `docker info`.
Use the host's `docker-normal` command after the build to return to the normal
store. Neither the launcher nor the MI50 builder adds boot-time mount
dependencies, changes mount flags or prunes either store.

After preflight, run `patch` and then `image`, or use the wrapper's `build`
mode to combine them. These paths preserve the existing ROCm prefix and never
rebuild ROCm implicitly. Image mode reuses that prefix only when the MI50
builder validates its version, Armbian ref and full `PREFIX_INPUTS_SHA`.
Stop on missing or mismatched provenance; do not automatically substitute a
full rebuild.

The lower-level platform adapter is
`image/build-platform-base.sh`. It requires the selected MI50 checkout to
equal Carbide's `platform/mi50-arm` gitlink, and forwards the selected mode
to the pinned MI50 builder. The produced artifact is only the MI50/Resolute
platform base—not the finished standalone Carbide image. The gateway,
separately pinned inference engine, full OmniCortex Studio/workbench and
worker integration still need to be packaged and audited in the target
rootfs. Proxmox VE and its separately source-built dashboard remain optional
profile components.

## Optional Proxmox management adapter

The optional PVE integration is separate from the inference API. Its initial
read-only API client lives in server/proxmox and is designed to run from a
management guest on the same PVE machine or from another machine. It inventories
PVE version, nodes, QEMU/LXC guests and storage over verified HTTPS using a
dedicated protected API token. It cannot mutate guests or execute commands.
See docs/PROXMOX-CONTROL-PLANE.md.
