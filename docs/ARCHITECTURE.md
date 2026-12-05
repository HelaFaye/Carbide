# Architecture

## Purpose

Carbide is the integration and policy boundary for a hardened LLM serving
platform on ARM. It combines the MI50/RK3588 enablement work with OmniCortex's
workbench, while keeping inference, administration, hardware enablement, and
image construction as separable components.

## Component layout

```text
Carbide/
  AGENTS.md
  platform/mi50-arm/       pinned MI50 + RK3588 platform source
  workbench/omnicortex/    pinned OmniCortex workbench source
  server/                  Carbide-owned inference service and policy
  image/                   Carbide-owned ARM64 image composition
  docs/                    integration architecture, plan, progress, handoff
  .github/workflows/       integration CI and release workflows
```

The platform and workbench directories are git submodules. Their own histories,
maintainer instructions, tests, and release processes remain authoritative for
changes inside those source projects. Carbide owns the cross-component
contracts and the final assembled product.

## Deployment profiles

### Default: standalone all-in-one

Standalone is the default Carbide product. The complete Studio/workbench,
control plane, local worker, authenticated inference gateway and selected
engine runtimes run on one machine. The browser can run on that same machine;
a different client or separate management machine is optional.

Keep trust boundaries separate despite co-location. Studio is not the engine,
the worker is not a privileged shell, and the inference gateway is not the
management API. Preserve separate users, tokens, model/cache paths, runtime
directories and device permissions. Keep local listeners on loopback by
default; optional remote clients use authenticated TLS or a trusted VPN.

The current `carbide-studio.service` template disables JIT and jobs and limits
workers. It is a restricted integration template, not the full standalone
product profile. The complete standalone profile must retain supported model
management, tracing, evaluation, orchestration and job features. High-risk
operations must be delegated to least-privilege workers with owner
authorization, path/resource limits, cancellation and audit records.

### Optional: Proxmox execution host

Proxmox VE is optional, especially useful when several GPU/NPU devices share a
physical server and should be isolated into separate LXC worker guests. Keep
the PVE host focused on virtualization, networking/storage and kernel drivers.
Do not install the full Carbide workbench or general orchestration stack into
every worker or the privileged PVE host OS.

Each execution guest should contain only its worker agent, selected backend
runtime(s), Carbide gateway, read-only model access, private cache and the
device nodes/libraries needed by its assigned hardware. Keep Studio/control
outside worker guests. A separate management guest may run on the same
physical Proxmox machine, or the control plane may live on another machine.
Neither requires a dedicated remote controller.

The source-built PVE manager/dashboard and console/mobile UI packages belong
only to this optional Proxmox host profile. They are not Carbide Studio and
not dependencies of the standalone default. Carbide may integrate PVE
lifecycle management through a separate least-privilege PVE API credential
and link to/use the official PVE UI. Never add PVE administration to the
OpenAI-compatible inference gateway.

## Heterogeneous accelerator backends

Model hardware by actual backend capability, not by a generic GPU flag.
The AMD MI50, RK3588 Mali GPU, RK3588 NPU and RK3588 CPU are distinct
resources; do not combine their memory into one pool.

| Resource | Backend family | Intended use |
| --- | --- | --- |
| AMD MI50 / gfx906 | ROCm/HIP with a reviewed gfx906 engine; Vulkan/RADV separately qualified | Main high-memory inference and suitable GPU compute |
| RK3588 NPU | Rockchip RKNPU driver with RKLLM, or reviewed RKNPU2 llama.cpp backend | Small/medium converted LLMs and operations proven on NPU |
| RK3588 Mali GPU | Mesa graphics/Vulkan/OpenCL as provided by the actual stack | Display/graphics; compute only after workload-specific measurement |
| RK3588 CPU | Native CPU backend | Control services, orchestration, fallback and suitable CPU workloads |

Rockchip RKLLM converts supported Hugging Face models on a suitable build
workstation into target-specific `.rkllm` artifacts, then runs them on the
board through the RKLLM C/C++ runtime. It does not directly load ordinary
GGUFs. The inspected Rockchip source reference is
`airockchip/rknn-llm@f7390530443bf84f0394255a449d7cbe81e69d1c` (v1.3.1);
it is not yet an approved Carbide production pin.

The community `Mojo24x7/rk-llama.cpp` RKNPU2 branch was inspected at
`712f4de2de8e75f0ce2193779144bee1a4e35447`. It rebases an RKNPU2 backend
onto a current llama.cpp snapshot and is a promising GGUF route, but remains a
fork requiring full diff, build, model/operator coverage, runtime provenance
and licensing review. Do not float its branch. Its own `AGENTS.md` prohibits
autonomous agent contributions; Carbide's current work is read-only
evaluation only.

That project's older Mali OpenCL path measured 22-32x slower than CPU on its
tested ROCK 5B+ setup and was not carried to its current RKNPU2 branch. This
does not make the Mali GPU useless for graphics/display, nor establish a
universal result for every Mali workload; it does mean LLM compute should not
be assumed beneficial without local evidence.

Every backend requires independent device/driver/runtime discovery, supported
model formats and operators, model artifact hashes, actual device-use
telemetry, output correctness and measured performance. Report full
acceleration, partial offload and CPU fallback distinctly. Never silently
convert model formats or quantization. Discover actual device nodes on the
target; do not assume an RKNPU node name from documentation alone.

## Runtime layers

### 1. Board and operating system

The initial physical target is an RK3588 ARM64 host with an MI50 (gfx906,
32 GiB) connected over PCIe 3.0 x4 / OCuLink. The board needs a suitable kernel
with amdgpu and KFD enabled, Vega20 firmware, working PCIe link/BAR assignment,
and an appropriate non-coherent DMA/GTT policy. Proxmox/LXC use is a separate
deployment option; VFIO passthrough is not assumed to work on RK3588.

### 2. Inference engine

Carbide owns the supervised inference process and the policy around it. The
engine is a separately pinned llama.cpp-compatible runtime. The existing OmniCortex MI50 profile recommends the mx-llama.cpp fork for gfx906, with HIP
and a gfx906-specific build. Vulkan/RADV is the documented bring-up/fallback
route. Carbide has reviewed the current MX candidate and its server/Unix-socket
interface, but has not accepted or frozen it as a release dependency. Its
substantial divergence from current upstream requires a fork-delta review and
physical MI50 qualification before release. See
[ENGINE-REVIEW.md](ENGINE-REVIEW.md).

The server wrapper must probe the installed engine's supported options rather
than assume CLI compatibility. It must record the engine revision and binary
hash in the image manifest and serving diagnostics.

### 3. Carbide serving policy

The Carbide service owns:
- API bind policy (loopback by default);
- authentication and TLS requirements for network exposure;
- model allowlists, resolved-path containment, and artifact hash checks;
- request size, concurrency, timeout, and resource limits;
- health/readiness, graceful shutdown, logging, and restart behaviour;
- systemd sandboxing and exact GPU device access;
- a compatibility layer for the OpenAI chat/completions API.

The service must not expose operating-system shell, arbitrary file access,
model repository Python execution, MCP administration, or image-build
functionality through the inference API.

The first implementation lives in `server/gateway/`. It is a Go
standard-library reverse proxy which authenticates callers, applies a strict
route/method allowlist, enforces JSON body and in-flight request limits, and
forwards only to a private Unix-domain socket. It replaces the caller token
with an independent engine API key and strips caller credentials, cookies,
client-IP, original-URL, and forwarded-identity headers before the engine sees
the request. The gateway runs unprivileged and has no GPU device access. A separate
`carbide-studio` service runs the OmniCortex UI on loopback port 7870 with its
own credential, state directory, and no GPU devices; it reaches inference
through a private linked-host configuration to the gateway, not by starting
an unrestricted engine.

`server/systemd/carbide-engine.service` is an initial, not-yet-qualified
llama-server template. It uses the same independent engine credential, creates
a private Unix socket, and grants only the GPU device nodes required by ROCm.
The exact engine commit, model allowlist/hash enforcement, process readiness,
resource limits, API compatibility, and target hardware behaviour remain to
be completed and tested.

### 4. OmniCortex workbench

OmniCortex provides Studio, model/library operations, evaluations, routing,
model research, and related user workflows. It can use Carbide's OpenAI-
compatible endpoint. Its own Studio API and model-management features must
remain behind their own authentication/TLS policy and must not be conflated
with the Carbide inference API.

The default standalone image includes the complete no-PyTorch/core Studio
workbench, local control plane and worker integration. Studio remains a third,
distinct security principal: it does not join the API socket group or model-read
group, and it does not receive GPU device access. The worker and per-backend
engine processes receive only the device permissions they need. The current
Studio unit's `--no-jit --no-jobs` restrictions are a constrained integration
template, not the final default standalone feature set. Preserve supported
model, trace, evaluation and job workflows behind authorization and isolation.
PyTorch, bitsandbytes, training and optional research dependencies remain
separately selected features rather than automatic inference dependencies.

### 5. Image composition

Carbide's image layer will combine profile-specific inputs:
- **Standalone default:** pinned OS/platform base, required board drivers,
  Carbide gateway, selected engine backends, full local Studio/workbench,
  worker integration and locked dependencies.
- **Optional Proxmox host:** Armbian/kernel/firmware plus reviewed source-built
  PVE runtime and dashboard packages; retain the platform kernel and do not
  fall back to prebuilt Proxmox packages.
- **Optional Proxmox worker guest:** only worker agent, assigned backend
  runtimes, gateway, model access and exact devices/libraries; no Studio.
- **Optional management guest/client:** Studio/control plane without GPU
  device access or privileged PVE-host authority.
- profile-specific systemd units, tmpfiles/sysctl/udev policy, release
  manifests and checksums.

The standalone and Proxmox profiles must be independently installable and
validated. The default standalone product must not depend on PVE packages.

Build-time installation must not rely on a user's home directory or on
untracked files in the build host. The root filesystem must be audited after
assembly, and the image must remain traceable to every source and patch.

## Startup and trust boundaries

The inference daemon and Studio should be independently supervised services.
The default inference API bind is loopback. External access requires a strong
token and TLS or a documented trusted proxy/VPN boundary. The GPU device nodes
are granted only to the required service identity. Model files are treated as
data, not executable code; remote model custom code remains disabled unless
an operator explicitly reviews and enables it.

## Evidence model

Use these distinct evidence levels:

1. source/static checks;
2. x86 host tests and mocks;
3. ARM64 cross-compilation;
4. image/rootfs integrity audit;
5. physical RK3588 boot;
6. MI50 PCIe, amdgpu, and KFD detection;
7. HIP/Vulkan inference correctness and output parity;
8. long-running performance, memory, thermal, and security qualification.

Do not promote evidence from one level as proof of a later level.
