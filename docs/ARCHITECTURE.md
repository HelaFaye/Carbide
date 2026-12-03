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

The image integration should begin with the no-PyTorch/core workbench path.
The Studio process must remain a third, distinct security principal: it does
not join the API socket group or model-read group, and it does not receive
GPU device access.
GPU inference is provided by the dedicated engine process; this does not
justify installing PyTorch, bitsandbytes, training stacks, or optional research
dependencies into the base serving image. Add those only as a separately
sized, explicitly selected image feature.

### 5. Image composition

Carbide's image layer will combine:
- a pinned Armbian framework and board configuration;
- the platform's kernel, U-Boot, firmware, and device-access inputs;
- the pinned Carbide server and engine;
- the pinned OmniCortex workbench and its locked runtime dependencies;
- systemd units, tmpfiles/sysctl/udev rules, and default configuration;
- a release manifest and checksums.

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
