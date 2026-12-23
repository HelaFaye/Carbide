# RK3588 NPU backend and driver review

Updated: 2026-12-16

## Status

**Research only. No RK3588 NPU backend is accepted as a Carbide production
dependency.** Carbide has a read-only sysfs/device-node and runtime-library file inventory
helper with offline fixtures. It has not been run on the Orange Pi 5 Plus; no physical NPU
workload, runtime ABI, correctness, performance, power or thermal result is
claimed.

The target is the Orange Pi 5 Plus with **16 GB LPDDR4x shared system RAM**.
The NPU has no separate 16 GB VRAM pool. Model weights, NPU buffers, KV/cache,
CPU processes, workbench services, graphics/display and host-side MI50
allocations compete for SoC DRAM. Reserved memory and runtime workspaces
reduce what is actually available for model weights.

## MEM_SYNC empty-range regression — Carbide candidate fix (2026-12-16)

The zero-length regression is understood at the pinned source revision
`lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`.

- Upstream PR #8 documents the intended contract: valid empty ranges succeed
  as no-ops, including `offset == object_size`; they perform no DMA or
  exporter operation.
- Upstream PR #12 removed the compatibility fallback that also normalized
  zero-length ranges while restoring strict rejection of oversized requests.
  The inline `rknpu_gem_sync_is_valid()` helper still rejects `size == 0`,
  making the ioctl's existing validated-empty-range early return unreachable.
- The old stress test labels the object-end/zero-length case informational
  (`must = -1`); it does not assert that this case must fail.

Carbide now carries a narrowly scoped local patch candidate at
`patches/rknpu/0001-memsync-allow-empty-in-range.patch`. It removes only the
`!size` rejection from the helper. The existing overflow-safe expression
`offset <= object_size && size <= object_size - offset` then accepts empty
ranges at either boundary, rejects offsets beyond the object, and continues
to reject every nonempty over-range request. No oversized-range clamping is
restored, and the third-party driver repository is not modified.

The candidate CI harness,
`scripts/ci/test-rknpu-mem-sync.py`, extracts the actual production ioctl
body, the actual inline validator from `rknpu_gem.h`, and the sync/memory
enums from the pinned UAPI header. It does not maintain a duplicate validator.
It exercises the 19 original ioctl control-flow cases, one added strict-overrange ioctl
case, and eight direct validator boundary cases under ASan/UBSan. The manual/focused-PR candidate
workflow applies the same patch before both sanitizer testing and the
separate Linux 6.18 AArch64 module/MODPOST build, and records the patch hash
in the module manifest.

This is a Carbide integration patch candidate, not an upstream-accepted fix.
CI and hardware results must be recorded separately; it does not qualify a
loaded module or physical NPU execution.

## Armbian Orange Pi 5 Plus current-kernel build target — 2026-12-17

The correct mainline `current` patch directory for the Orange Pi 5 Plus is
`patch/kernel/archive/rockchip64-6.18`, not
`patch/kernel/archive/rockchip-6.18`.

This was re-derived from Armbian build framework commit
`db15c9ea657a9723dfb62d0c862d17a33987d12a`:

- `config/boards/orangepi5-plus.conf` selects
  `BOARDFAMILY=rockchip-rk3588` and advertises the current target.
- `config/sources/families/rockchip-rk3588.conf` uses
  `rockchip64_common.inc`.
- For `BRANCH=current`, that include selects
  `LINUXFAMILY=rockchip64`, `KERNEL_MAJOR_MINOR=6.18`, and the default
  kernel patch path therefore resolves to `archive/rockchip64-6.18`.
- At that immutable framework ref, the directory contains 217 non-empty
  root-level `.patch` files, no `series.conf`, and separate `dt/` and
  `overlay/` directories. Armbian's `patching.py` applies regular patches
  sorted by filename, then performs the declared DTS/overlay copying and
  device-tree Makefile auto-patching.

An earlier handoff cited the distinct `rockchip-6.18/series.conf` stack
(114 active entries). That is not the path selected by Orange Pi 5 Plus
`current`; do not use its entry count or patch list as evidence for this
board.

The reproducible kernel input selected for the exact-stack validation is
`gregkh/linux@2c7bb1d0212c23234a9f85123eb7a36eecc76776`, Linux 6.18.66
(committed 2026-11-30). The framework's normal `linux-6.18.y` selection is
a moving stable branch; it had advanced to 6.18.68 by 2026-12-14. Therefore
6.18.66 is an explicit, immutable validation baseline, not a claim that a
fresh Armbian build today would automatically resolve to the same kernel
commit. Record the resolved kernel commit in every image manifest.

Carbide now has a separate CI workflow,
`.github/workflows/rknpu-armbian-current.yml`, which invokes the pinned
Armbian `lib/tools/patching.py` against that framework and kernel commit,
then builds the patched RKNPU module with strict MODPOST. It records the
framework, patch-set, patcher-log, config, kernel, driver and module hashes.
The workflow is pending exact-head validation; no patched-kernel pass is
claimed yet. It still does not load the module or execute an NPU workload.

## Driver stacks are not interchangeable

### Mainline Rocket

The Linux mainline tree documents a Rockchip Rocket accelerator driver and
userspace interface. Treat rocket as a separate ABI stack. A bound Rocket
driver does not establish compatibility with Rockchip librknnrt or librkllmrt,
or with a backend written for the vendor RKNPU2 interface.

Reference: https://docs.kernel.org/next/accel/rocket/index.html

#### Exclusive driver ownership on the Orange Pi 5 Plus current DT

The pinned Linux 6.18.66 source
`gregkh/linux@2c7bb1d0212c23234a9f85123eb7a36eecc76776` already has the
OPI5 Plus board DTS include the common Orange Pi 5 DTSI, and that DTSI
enables `rknn_core_0`, `rknn_core_1`, `rknn_core_2` plus their three
MMU nodes. The common RK3588 DTSI declares all three cores with
`compatible = "rockchip,rk3588-rknn-core"` and connects each to its
corresponding IOMMU.

Both the external candidate's `rknpu_drv.c` and mainline's
`drivers/accel/rocket/rocket_drv.c` match that same compatible. The pinned
Armbian `linux-rockchip64-current.config` also builds
`CONFIG_DRM_ACCEL_ROCKET=m`. Consequently, both driver modules can be
present in the filesystem, but they must not compete to bind the same
platform devices. The board image must select exactly one NPU driver owner:
for the vendor RKNPU2/RKNN path, disable or blacklist Rocket and verify the
actual `/sys/bus/platform/devices/*/driver` symlinks after boot. A successful
external-module build does not resolve this binding policy.

The exact-stack CI job currently checks source/build compatibility only; it
does not yet build a final boot image or prove which driver binds on hardware.
The single-owner decision must be reflected in the eventual Armbian kernel
configuration and module blacklist policy before NPU userspace integration.

### Rockchip RKNPU / RKNN / RKLLM

airockchip/rknn-llm tag release-v1.3.1 resolves to
f7390530443bf84f0394255a449d7cbe81e69d1c. The workflow converts supported
Hugging Face models on a workstation to board-specific .rkllm artifacts,
then runs them through the RKLLM C/C++ runtime. This is not direct GGUF
serving. Keep toolkit, runtime and kernel driver versions pinned together.

Rockchip publishes RK3588 examples including Qwen3 0.6B W8A8 at 32.91 tok/s
and Qwen2.5 1.5B W8A8 at 16.69 tok/s under its documented maximum-frequency
conditions. These are vendor feasibility figures, not Carbide measurements.

- https://github.com/airockchip/rknn-llm
- https://github.com/airockchip/rknn-llm/releases/tag/release-v1.3.1

The repository license includes Rockchip-specific redistribution conditions
and references separately licensed components. Review the exact toolkit,
runtime and model artifact terms before packaging.

### Community RKNPU2 llama.cpp backend

Mojo24x7/rk-llama.cpp branch `rknpu2-current` was inspected at
`712f4de2de8e75f0ce2193779144bee1a4e35447` (2026-07-30). Its documented
lineage credits the original RKNPU2 implementation to
invisiofficial/rk-llama.cpp and its contributors; this branch rebases that
backend onto an upstream llama.cpp snapshot.

The base is `f5b9bd39b56c7a7839a9795a100b6a00b84ac961` (2026-07-29).
The fork branch is 16 commits beyond that base. Current
`ggml-org/llama.cpp` master is
`489b7443e8611f256bef3bdd0d3344ec4510060` (2026-12-05), 2,837 commits
beyond the fork base. This is a material integration delta, not a small
maintenance rebase. The fork's `LINEAGE.md` also says 10 commits beyond its
base and describes branch names that no longer match its current README
(`rknpu2-original` now preserves the pristine history). Treat its lineage
documentation as stale until reconciled against Git history.

The integration is a real GGML backend, not a separate inference application:
it adds a backend registration and a CMake option, so ordinary llama.cpp
model loading and `llama-server` can remain the application layer. The
backend's tested hardware path is narrower than the README's general
compatibility language:
- `GGML_OP_MUL_MAT` is the primary NPU operation, subject to weight,
  activation, shape, alignment and pipeline eligibility checks.
- `GGML_OP_MUL_MAT_ID` supports the MoE path only when `RKNPU_MOE` is
  enabled.
- Optional `RKNPU_GLUE` keeps selected simple operations on the NPU device
  for buffer locality but executes them with GGML CPU kernels. It is not NPU
  compute.
- Unsupported or ineligible work is delegated to the CPU backend or left for
  normal GGML scheduling, depending on the operation and placement path.

The backend CPU-dequantizes/calibrates/requantizes GGUF tensors into native
NPU pipelines. GGUF quantization therefore does not by itself identify the
NPU execution format. The implementation's `RKNPU_MM_TIME=1` output gives
aggregate matrix-multiply phase timings; it is not a complete per-operation
NPU/fallback counter. Carbide's required operator telemetry still needs
explicit instrumentation that distinguishes real NPU execution, CPU glue,
CPU fallback and operations never offered to the NPU.

The fork's build wiring requires OpenMP and directly links
`ggml/src/ggml-rknpu2/libs/librknnrt.so`. The checked-in binary is 7,726,232
bytes (Git blob SHA-1 `e53a2b6ec332f2863df5c70cd9f6ebec9dbef397`); its
release origin, SDK version, SHA-256 and redistribution grant are not
established by the fork tree.

**Licensing is a release blocker, not a paperwork detail.** The fork's
vendored `rknn_api.h`, `rknn_matmul_api.h` and `rknn_custom_op.h` include
Rockchip copyright notices; the matmul/custom-op headers explicitly describe
the material as confidential proprietary trade secrets and restrict copying
without written permission. The backend directly consumes
`rknn_matmul_api.h`. The fork's top-level MIT license does not supersede
those notices or establish rights to redistribute the bundled runtime.

The current official [airockchip/rknn-toolkit2 LICENSE](https://github.com/airockchip/rknn-toolkit2/blob/master/LICENSE)
is a separate RKNN SDK agreement, not the Carbide MIT license. It gives a
limited grant for use and for redistribution of modifications or derivative
works made by the licensee for compatible Rockchip products; documentation is
for internal use, and third-party components can carry separate terms. The
current official [Linux rknn_api.h](https://github.com/airockchip/rknn-toolkit2/blob/master/rknpu2/runtime/Linux/librknn_api/include/rknn_api.h)
has a newer copyright header, but the current
[rknn_matmul_api.h](https://github.com/airockchip/rknn-toolkit2/blob/master/rknpu2/runtime/Linux/librknn_api/include/rknn_matmul_api.h)
still carries the confidential/proprietary notice. Do not interpret the
presence of an SDK repository or its license file as blanket permission to
repackage the original SDK files or binary. Obtain a rights review/written
permission for the exact headers, runtime binary and distribution model before
including any of them in Carbide source, images or releases.

A possible future build design is to keep all vendor SDK artifacts outside
Carbide, require an operator-provided and properly licensed SDK at build time,
and link against a separately provisioned target runtime. That design itself
still needs legal review and a reproducible runtime ABI check; it is not an
approved workaround.

Start with one NPU-owning process. The fork warns that separate processes
accessing configured `RKNPU_DOMAINS` concurrently can panic the kernel.
Its own `AGENTS.md` prohibits fully autonomous contributions and automated
submissions. Carbide evaluation remains read-only; do not open issues, PRs or
comments there.

- https://github.com/Mojo24x7/rk-llama.cpp
- https://github.com/Mojo24x7/rk-llama.cpp/blob/rknpu2-current/LINEAGE.md
- https://github.com/Mojo24x7/rk-llama.cpp/blob/rknpu2-current/ggml/src/ggml-rknpu2/README.md
- https://github.com/airockchip/rknn-toolkit2/blob/master/LICENSE

### Out-of-tree RKNN kernel driver candidate

lurenJBD/rk3588-rknn-core is a separate GPL-2.0 driver candidate whose README
names Orange Pi 5 Plus as its reference board. Inspected head:
a6bcdb120b8a21255c6520f0504a13a5d37b9045 (2026-10-21), with Armbian Trixie,
mainline Linux 7.2.5 and librknnrt 2.3.2 documented. This is an RKNN candidate,
not proof of RKLLM or RKNPU2 llama.cpp compatibility.

Its Ling-3.0-tiny W4A8 report gives 829.875 ms median TTFT, 11.455 tok/s
decode and 5767 MiB peak RSS, with three NPU-core IRQs observed on its
reference board. The score identifies an older driver revision
842e9e93d721915fdbae63a1bd040f0f934096a8 and librknnrt 2.3.2. Do not attribute
the result to the latest inspected head or to Carbide.

- https://github.com/lurenJBD/rk3588-rknn-core
- https://github.com/lurenJBD/rk3588-rknn-core/blob/main/docs/compatibility.md
- https://github.com/lurenJBD/rk3588-rknn-core/blob/main/docs/ling-3-tiny-rknn.md
- https://github.com/lurenJBD/rk3588-rknn-core/blob/main/LICENSE

## Carbide discovery helper

Run the board inventory without imposing an owner policy:

    python3 scripts/probe-rk3588-npu.py

For the Orange Pi 5 Plus RK3588's three NPU cores, the stricter vendor-RKNPU
preflight is:

    python3 scripts/probe-rk3588-npu.py \
      --require-driver-owner rknpu --expect-device-count 3

Use `--require-driver-owner rocket` only when intentionally testing the
mainline Rocket path. The helper reports per-device bound driver/module,
summarizes the owner set, and labels the NPU as `single-owner`, `mixed`,
`partially-bound`, `unbound` or `not-detected`. Exit status 2 from
`--require-bound` means no device is bound; status 3 means the expected
single driver does not own every detected NPU device; status 4 means the
detected NPU platform-device count differs from the requested count.
The original `--require-bound` remains useful for general inventory.

The helper reports board model/DT compatibles, kernel release, MemTotal, NPU
platform devices, bound drivers/modules, associated accel/DRM/misc interfaces,
and matching device-node metadata. It also fingerprints discovered
`librknnrt.so` and `librkllmrt.so` candidates with paths, sizes and SHA-256
hashes. Use repeatable `--runtime-search-dir` arguments for SDK-specific
directories.

The helper is strictly read-only. It does not open devices, load modules,
change permissions/governors, load runtime libraries or call RKNN/RKLLM APIs.
The inventory does not query RKNN_QUERY_SDK_VERSION; hashes and file presence
do not prove the runtime/driver ABI, job submission, numerical correctness or
performance. A sysfs node, driver binding or render node is not a successful
inference test.

CI runs synthetic fixtures for vendor RKNPU, mainline Rocket, unbound/no NPU,
unrelated class devices, RKNN/RKLLM library discovery, symlink resolution,
SHA-256 calculation and three-core exclusive-owner enforcement (including a
mixed RKNPU/Rocket binding that must fail the strict preflight). That validates read-only inventory logic only.

## Read-only NPU telemetry sampler

Carbide also provides `scripts/sample-rk3588-npu.py` for time-series
observation during an operator-run workload:

    python3 scripts/sample-rk3588-npu.py --duration 30 --interval 1

The sampler collects:
- `/sys/kernel/debug/rknpu/version` (or `driver_version`) and the
  per-core `/sys/kernel/debug/rknpu/load` values when exposed;
- NPU-named `/sys/class/devfreq/*` nodes, including load, current/min/max
  frequency and available-frequency values;
- NPU-labelled `/proc/interrupts` counters and per-sample deltas;
- `MemAvailable`, CMA total/free, and all readable thermal-zone labels and
  temperatures.

It performs no writes, does not change governors/frequencies, does not mount
debugfs, does not open device nodes, and does not load RKNN/RKLLM libraries.
Debugfs data may require running the sampler with sufficient read permission;
missing interfaces are reported as unavailable instead of causing a failure.
The sampler does not launch a model. Run the inference workload separately
while collecting samples.

The telemetry interfaces are based on the Rockchip RKNPU driver conventions
and independently observed RK3588 monitoring implementations:
- https://github.com/isac322/rkmon
- https://github.com/rockchip-linux/rknpu2
- https://github.com/torvalds/linux/blob/master/Documentation/accel/rocket/index.rst

A nonzero NPU load or IRQ delta shows system-level NPU activity during the
sampling window, not that Carbide's process or a specific model/operator
caused it. Another process may be using the NPU. Zero or missing values are
not proof of no activity when a driver exposes different telemetry. Treat
this report as corroborating evidence only; actual backend placement still
requires runtime/operator evidence and a controlled single-workload run.
Mainline Rocket and vendor RKNPU debugfs/devfreq paths remain distinct.

`tests/test_rk3588_npu_telemetry.py` exercises the parsers and synthetic
filesystem fixtures. These tests validate report generation only, not a real
RK3588 driver or inference workload.

## Qualification gates

1. Capture the helper JSON on the actual board with uname -a, image/kernel
   manifest and modinfo for the bound driver. Add --runtime-search-dir for any
   non-standard runtime/SDK locations; retain each reported library hash.
2. Query the installed RKNN runtime SDK/driver version using a vendor sample
   built against that exact SDK (RKNN_QUERY_SDK_VERSION requires a valid RKNN
   context). Record both returned SDK and driver versions; the probe itself
   deliberately does not load vendor code.
3. Establish the accepted SDK agreement and redistribution rights for each
   header/library before using it in the Carbide build or release pipeline.
4. Select one exact compatible driver/runtime/backend tuple. Do not mix
   librknnrt and librkllmrt or change the board driver to satisfy an assumed
   /dev pathname.
5. Reconcile the fork's backend-specific changes against a pinned current
   upstream llama.cpp revision; do not transplant its entire fork delta.
6. Build from immutable source and record licenses, library provenance,
   model/tokenizer hashes, conversion/calibration inputs, quantization,
   toolchain and binary hashes.
7. Prove actual NPU activity independently and report operator placement and
   CPU fallback. Add explicit counters for real NPU operations, CPU glue,
   rejected/offloaded operations and scheduler CPU fallback. Check deterministic
   output against a correctness corpus.
8. Measure TTFT, prompt processing, decode, context, batch, peak RSS, memory
   headroom, CPU/NPU utilization, power and thermal state.
9. Test cancellation, repeated load/unload, service restart, memory pressure,
   long context and cold boot. Inspect kernel logs.
10. Start with one NPU-owning process; prove multi-context/IOMMU concurrency
    and recovery before using parallel workers.
11. Only then grant a separate unprivileged engine identity the exact NPU
    device/library permissions required. The gateway remains device-free.

No physical-board qualification is claimed.


## 2026-12-05 source refresh and candidate priority

### Official Rockchip RKLLM is the first LLM feasibility candidate

The current `airockchip/rknn-llm` main branch inspected at
`f7390530443bf84f0394255a449d7cbe81e69d1c` documents the workstation-side
HF-to-`.rkllm` conversion path and board-side RKLLM C/C++ runtime. Its README
currently lists Qwen3.5 and Gemma4 among the supported families and includes
an RK3588 Qwen3.5-0.8B W8A8 example using
`Qwen3.5-0.8B_w8a8_rk3588.rkllm`. This gives us a small, directly documented
language-model starting point. Family-level support is not a guarantee for
every checkpoint, tokenizer, context length or quantization; qualify the
exact converter/runtime pair.

The repository README identifies v1.3.1 as its latest release. Its sample
`rkllm_server_demo` offers OpenAI-compatible endpoints, but the example
client uses an `Authorization: not_required` placeholder. It is a demo, not
a production security boundary. If used under Carbide, keep the RKLLM process
behind the existing authenticated loopback gateway and do not expose the
demo listener directly.

Source:
- https://github.com/airockchip/rknn-llm
- https://github.com/airockchip/rknn-llm/releases/tag/release-v1.3.1
- https://github.com/airockchip/rknn-llm/tree/main/examples/rkllm_server_demo

The RKLLM repository's Rockchip source license and the separate
[RKNN-Toolkit2 SDK agreement](https://github.com/airockchip/rknn-toolkit2/blob/master/LICENSE)
must be evaluated independently. The SDK agreement grants a limited license
for compatible Rockchip-product application development and redistribution
of licensee-made modifications/derivatives; documentation is internal-use
only and third-party components retain their own terms. This is not blanket
permission to bundle original SDK binaries or all vendor materials. Do not
package the toolkit, runtime or converted model until the exact component
terms and model license are reviewed.

The current upstream RKLLM helper
`scripts/eval_perf_watch_npu.sh` samples only Core0 from
`/sys/kernel/debug/rknpu/load` and reports a peak. Carbide's sampler records
all parsed cores, devfreq frequency/load, IRQ deltas, memory and thermal
zones in a JSON time series; still run it alongside a controlled workload.

### Community RKNPU2 llama.cpp remains an experimental GGUF alternative

The `nobuddhy/rk-llama.cpp:rknpu2-current` branch resolves to the same
`712f4de2de8e75f0ce2193779144bee1a4e35447` commit as the previously reviewed
`Mojo24x7/rk-llama.cpp:rknpu2-current`. It is not a newer independent backend
revision. Its README now publishes Qwen3.5 9B and Gemma4 26B A4B results, but
those are fork-reported measurements, not Carbide or independent results.
They illustrate why output fidelity must be an acceptance gate: for example,
the README's Qwen3.5 9B Q4_0 NPU result reports perplexity 14.67 versus 7.10
for its CPU baseline, while prompt processing is only 7.3 versus 6.5 tok/s.
The reported Gemma4 26B A4B Q8_0 NPU decode rate is 2.9 versus 4.1 tok/s on
CPU. These results do not establish the same behavior on the Orange Pi 5 Plus
16 GB target, but they rule out assuming that NPU offload always improves
decode or preserves quantized quality.

Current `ggml-org/llama.cpp` master inspected at
`7f6ead10de4fdc3ddd5028db4de6d1dd3d8694b2` is 2,843 commits beyond the
fork's base `f5b9bd39b56c7a7839a9795a100b6a00b84ac961`; the fork has 16
commits after that base. Reconciliation is substantial. Its CMake still
directly links the fork's bundled `librknnrt.so` and proprietary-notice SDK
headers. The provenance and redistribution blocker is unchanged. The fork's
AI-agent instructions also prohibit autonomous contributions/submissions;
continue read-only evaluation only.

Source:
- https://github.com/nobuddhy/rk-llama.cpp/tree/rknpu2-current/ggml/src/ggml-rknpu2
- https://github.com/Mojo24x7/rk-llama.cpp/tree/rknpu2-current/ggml/src/ggml-rknpu2
- https://github.com/ggml-org/llama.cpp

### Mainline Rocket/Teflon is not the current LLM path

The mainline Rocket kernel/userspace stack remains separate from vendor
RKNPU/RKNN/RKLLM. Mesa Teflon's published external-delegate path is
TensorFlow Lite; its documented/tested RK3588 applications are CNN workloads
such as MobileNet and SSDLite. It is an open-source accelerator path worth
tracking, but the inspected documentation does not establish transformer or
llama.cpp LLM support. Do not infer LLM support from Rocket enumeration.

Source:
- https://docs.kernel.org/next/accel/rocket/index.html
- https://docs.mesa3d.org/teflon.html

### Current engineering order

1. Capture the board's real driver/runtime tuple and both inventory and timed
   telemetry reports. Do not select an engine from DT or device-node presence.
2. After SDK/model terms and runtime ABI are cleared, evaluate the documented
   RKLLM Qwen3.5-0.8B W8A8 RK3588 artifact as the first small language-only
   case. Omit multimodal encoders in the first experiment.
3. Compare with the same checkpoint/tokenizer on CPU, matched prompt/context
   and deterministic decoding. Retain model conversion inputs and hashes.
4. Record output parity/perplexity, TTFT, prompt/decode rates, peak RSS,
   available/CMA memory, per-core load, IRQ deltas and thermal state. Start
   with stock clocks/governors; any fixed-frequency test is a separate,
   explicitly recorded A/B run.
5. Keep one NPU owner. Only after the RKLLM baseline is understood should
   Carbide assess a GGUF/RKNPU2 adapter or Rocket/Teflon transformer support.



## 2026-12-05 — Mainline-DT out-of-tree RKNPU driver candidate

A stronger driver candidate is `lurenJBD/rk3588-rknn-core`, pinned for
evaluation at `a6bcdb120b8a21255c6520f0504a13a5d37b9045` (GPL-2.0).
Its maintainer-verified reference board is the Orange Pi 5 Plus with
mainline Linux 7.2.5 and RKNN runtime 2.3.2. Separate third-party reports
cover Orange Pi 5/RK3588S on mainline 6.18 and 7.1; these are not equivalent
to maintainer verification of the OPI5+ on 6.18.

Source-level comparison against the exact Orange Pi 5 Plus mainline device
tree is favorable:
- `rk3588-orangepi-5-plus.dts` includes `rk3588-orangepi-5.dtsi`.
- That common board DTS enables `rknn_core_0`, `rknn_core_1`,
  `rknn_core_2` and their three IOMMU nodes, and supplies each core's
  `npu-supply` and `sram-supply`.
- The shared `rk3588-base.dtsi` nodes use
  `compatible = "rockchip,rk3588-rknn-core"`, named resources
  `pc/cna/core`, clocks `aclk/hclk/npu/pclk`, per-core resets, power
  domains and IOMMU handles. These match the candidate driver's OF table
  and resource names.

Carbide's pinned Armbian builder commit is
`db15c9ea657a9723dfb62d0c862d17a33987d12a`. Its
`linux-rockchip64-current.config` is the intended current-kernel config:
Linux 6.18, `CONFIG_DRM_ACCEL_ROCKET=m`,
`CONFIG_ROCKCHIP_IOMMU=y`, `CONFIG_DRM=y`,
`CONFIG_DRM_ACCEL=y`. The OOT driver and mainline Rocket both match
`rockchip,rk3588-rknn-core`; they compete for the same platform devices.
They must **never bind at the same time**. Driver selection must be explicit
(e.g. boot-time Rocket blacklist and RKNPU load) after a controlled recovery
plan is reviewed. Do not attempt a live switch while an NPU process is active.

Carbide CI cross-compiles this pinned GPL driver against upstream Linux
v6.18 commit `7d0a66e4bb9081d75c82ec4957c50034cb0ea449`, using the pinned
Armbian configuration. The stronger lane builds full `vmlinux` to generate
`Module.symvers`, then builds the external module with default MODPOST error
handling. It disables debug-info generation only to keep the hosted build
within resource limits; the driver/kernel API configuration is retained.
The report records exact commits, source/effective config hashes, symbol-table
hash, module hash and MODPOST warnings. It does not package or install the
module. Even a successful run proves exported-symbol compatibility with
upstream v6.18, not compatibility with Armbian's patched kernel or physical
probe/runtime behavior.

Sources:
- https://github.com/lurenJBD/rk3588-rknn-core
- https://github.com/torvalds/linux/blob/v6.18/arch/arm64/boot/dts/rockchip/rk3588-base.dtsi
- https://github.com/torvalds/linux/blob/v6.18/arch/arm64/boot/dts/rockchip/rk3588-orangepi-5.dtsi
- https://github.com/torvalds/linux/blob/v6.18/arch/arm64/boot/dts/rockchip/rk3588-orangepi-5-plus.dts
- https://github.com/armbian/build/tree/db15c9ea657a9723dfb62d0c862d17a33987d12a

No module has been loaded, no Rocket binding has been changed, and no
RKNPU/RKNN runtime or model has been bundled. Board driver binding, SDK
version, IOMMU isolation, memory stress, inference correctness, performance,
power, thermals and multi-process behavior remain unverified.


### First RKNPU v6.18 CI attempt

Run [47559904803](https://github.com/HelaFaye/Carbide/actions/runs/47559904803)
compiled and linked the AArch64 module successfully, but the run failed when
the report script copied `build.log` onto itself. It also used the fast
`modules_prepare` path, so MODPOST could only emit unresolved-symbol
warnings due to missing `Module.symvers`. That run is not counted as a
passing module build. The follow-up builds `vmlinux` and requires a full
symbol table before running MODPOST normally.


### RKNPU MODPOST export-table semantics

Run [47560457425](https://github.com/HelaFaye/Carbide/actions/runs/47560457425)
completed the `vmlinux` build, which generated `vmlinux.symvers`. The
initial script incorrectly expected `Module.symvers` before constructing
it. The corrected gate passes built-in `vmlinux.symvers` exports to external
module MODPOST. It deliberately does not include all in-tree loadable-module
exports, so a symbol supplied only by another module remains an error. This
is not a full in-tree modules build or exact Armbian patch-stack build.



### Maintainer-reported Ling3RKNN model result and licensing boundary

The pinned driver documentation reports an Orange Pi 5 Plus LLM run using
Ling-3.0-tiny W4A8: 8K context, 128 prompt tokens / 64 generated tokens,
829.875 ms median TTFT, 11.455 tok/s decode and 5,767 MiB peak RSS. It records
a passing self-check and interrupts on all three NPU cores. This is a
maintainer-reported reference result, not an independent Carbide measurement,
and was measured on the maintainer's Linux 7.2.5 / RKNN runtime 2.3.2
reference stack—not Carbide's planned Linux 6.18.66 stack.

The associated project is a separate C++ engine (`Ling3RKNN`) using its
custom `.l3r` format. It is not llama.cpp, GGUF, RKLLM or a generic RKNN
model. The source repo documents its engine/conversion code as Apache-2.0
(excluding third parties), while the published converted model asset
`ling3-tiny-w4.l3r` is CC BY-NC 4.0. Its base model
`inclusionAI/Ling-3.0-tiny` has separate upstream terms. The Rockchip
runtime/SDK is also separately licensed. Do not place this model in a
commercial Carbide image or release. It is suitable only for an explicitly
non-commercial, authorized research reproduction.

The sample HTTP Chat Completions interface is single-request by default and
has no authentication or TLS. It must not be exposed as a Carbide service;
any research integration would need to remain loopback/private behind
Carbide's authenticated gateway and retain its own process isolation.

Sources:
- https://github.com/lurenJBD/rk3588-rknn-core/blob/a6bcdb120b8a21255c6520f0504a13a5d37b9045/docs/ling-3-tiny-rknn.md
- https://huggingface.co/Sariel00/Ling-3.0-tiny-RKNN/blob/3fd1a35d3ae79dec5d685bbf8546433d805e07fb/LICENSES.md
- https://huggingface.co/Sariel00/Ling-3.0-tiny-RKNN/blob/3fd1a35d3ae79dec5d685bbf8546433d805e07fb/deployment/notices/MODEL-CARD.md



### Seven fast candidate-driver host regressions

A separate Carbide CI job runs the candidate's pinned offline helper suite
(GEM range geometry, token lifetime, IOMMU domain reclaim, job reset gate,
timeout publication, mmap/import guard, MEM_SYNC identity/range) with host
sanitizers where supported. This isolates fast source-level regression
coverage from the full kernel/vmlinux build. It does not load `rknpu.ko` or
exercise kernel concurrency, DMA coherency, physical IOMMU domains or NPU
execution.



### Candidate on-board runner changes system governors

The candidate repository's `test-suite/run-official-demo.sh` changes CPU
frequency policies and the NPU devfreq governor to `performance` and does
not restore them. Do not invoke it unchanged on the Orange Pi. Any physical
acceptance wrapper must record original values and guarantee restoration
across success/error/signal/timeout. The board remains untested.


## LittleBit-2 factorized-linear to RKNPU operator POC (2026-12-16)

A CPU-side proof of concept is being developed on Carbide branch
research/littlebit-rknpu-poc, based on main
9043749dd13d5e804a6d5bbeadf9f54cee7fb039. It is isolated from the RKNPU
driver/MEM_SYNC PR and does not alter the MI50 runtime or OmniCortex pin.

The target is the non-commercial research checkpoint
LittleBitLLM/littlebit-qwen3-8b-0.55bpw. The official LittleBit repository
uses packed, row-major, LSB-first 32-bit words for ±1 latent factors, with
separate scale vectors and an optional residual factorization. For each path,
scale folding produces W_in=[rank,input] and W_out=[output,rank]; residual
paths concatenate along the rank dimension. This turns the exact layer into
two matrix multiplications plus bias.

The POC implements packed decoding, scale folding, an unfolded CPU reference,
a folded two-matmul reference, a dense diagnostic reference, and a local
Safetensors layer extractor. The extractor does not download models, load
Transformers architecture code, execute remote Python, or load pickle files.
It requires an operator-selected layer and emits float32 NumPy arrays plus
provenance; it does not emit a deployable RKNN model or perform NPU dispatch.

The first acceptance gate is synthetic CPU numerical parity and CI. Next
gates are exact real-checkpoint extraction, measured expanded working-set
size, licensed and version-pinned RKNPU2/RKNN runtime support, quantized
two-stage matmul calibration, then physical Orange Pi 5 Plus output parity
and process-specific NPU-use evidence. Do not infer NPU support from this POC.

The target checkpoint and official implementation carry CC BY-NC 4.0 terms.
Use only for authorized non-commercial research; do not package or redistribute
weights in general Carbide images/releases. The published Qwen3-8B checkpoint
is an early 0.5-epoch artifact and is not a model-quality or production claim.


## RKNN MatMul API feasibility review (2026-12-16)

A direct userspace operator route exists in Rockchip's RKNPU2 stack: the
public RKNN MatMul C API exposes matrix creation, memory binding, run and
destroy calls, and SDK demo material includes an AArch64 Linux build target.
The current public header lists FP16×FP16, INT8×INT8, FP16×INT8,
FP16×INT4, INT8×INT4 and INT4×INT4 variants; the v1.6 changelog specifically
notes RK3588 INT4×INT4→INT16 support. RK3588 is listed as a supported platform.

Primary references:

- https://github.com/airockchip/rknn-toolkit2/blob/v2.5.0/rknpu2/runtime/Linux/librknn_api/include/rknn_matmul_api.h
- https://github.com/airockchip/rknn-toolkit2/blob/master/CHANGELOG.md
- https://github.com/rockchip-linux/rknn-toolkit2 (archived mirror; README says moved to airockchip)
- https://github.com/airockchip/rknn-toolkit2/issues/550

This makes a two-MatMul operator a credible candidate, not a demonstrated
LittleBit backend. The operator form for one LittleBit factor path is:

1. CPU-precondition activation rows by the input scale vector v2.
2. NPU first MatMul: X_scaled × V_binaryᵀ.
3. Apply the per-rank scale product v1*u2 to the intermediate rows.
4. NPU second MatMul: H_scaled × U_binaryᵀ.
5. Apply output scale u1, then bias.

For a residual path, the corresponding main and residual intermediate
representations can be concatenated across rank, as in the exact CPU
reference. A real implementation must handle dynamic token-row count,
factor padding/packing, layout transforms, NPU buffers and output datatype.

**Quantization caveat:** the header advertises per-layer/per-channel/per-group
weight quantization for B, but a still-open public issue #550 reports
RK3588 Linux runtime 2.3.2 and 2.4.2a2 returning all-zero output for INT8
per-channel and per-group cases, despite successful API return codes. The
issue also reports INT8→FP32 per-channel creation failing. Do not rely on
those modes until independently retested with the exact runtime selected for
Carbide. A conservative first experiment should use only a datatype/mode that
passes the official MatMul demo plus independent CPU parity on the actual
board; keep LittleBit scales as explicit CPU-side operations until the
runtime's scale handling is proven. The v2.5.0 release notes do not explicitly
state that issue #550 is fixed.

**SDK and licensing caveat:** the current airockchip header carries an explicit
Rockchip confidential/proprietary notice prohibiting copying or use without
express written permission. The older rockchip-linux/rknn-toolkit2 mirror
advertises BSD-3-Clause but is explicitly unmaintained and moved. These are
not interchangeable permissions. Do not vendor that header or runtime
libraries, and do not package the vendor runtime until the exact current
header/runtime redistribution license is verified. Keep SDK paths external
and user-supplied for now.

API constraints visible in the header include K <= 10240, RK3588
datatype-dependent alignment requirements for K and N, and dynamic-shape
support limited to M. The actual supported combinations and layout/alignment
rules must be checked against the exact Linux ARM64 SDK/runtime build selected
for the Orange Pi 5 Plus.

The next gate is therefore a small C/C++ RKNN MatMul conformance harness,
not a Qwen3 graph converter: test one fixed shape, normal layout, one datatype
combination, input/output buffer binding, and scalar/per-layer quantization
against a CPU reference; only then test INT4 or mixed FP16/INT8 and scale
placement. No RKNPU MatMul call, runtime load, or physical-board test is
included in this PR yet.


## SDK-external RKNN MatMul conformance harness (2026-12-16)

The first runtime operator gate is now represented by a Carbide-owned C ABI
under scripts/research/littlebit_rknpu/cpp/. It loads a locally built adapter
shared object. The repository does not include Rockchip declarations, headers
or runtime libraries. The local bridge must only be built by an operator who
has verified express written permission for the exact SDK material.

The tested contract is signed INT8 x INT8 -> INT32, normal row-major layout,
symmetric per-layer quantization and zero points 0. It covers standalone
M=4/K=128/N=128 and a LittleBit-shaped two-stage path
M=4/input=128/rank=64/output=128. Each raw INT32 accumulator is checked
exactly against CPU dot products. The resulting quantized path is checked
against the FP32 LittleBit reference with a 3.5% relative RMS threshold.

The host CI adapter is a software mock only. It reports the HOST_MOCK flag,
prints that it is not NPU evidence, and is rejected by the executable's
--require-rknn guard. A real adapter must report exact runtime/target
metadata and handle vendor context, scalar qparams, I/O buffer binding,
synchronization and cleanup. Even real-adapter metadata is not independent
proof of process-specific hardware execution.

Upstream source was rechecked on 2026-12-16. The official airockchip/rknn-toolkit2
v2.5.0 tag resolves to 2c723177a94fac65cbc036d722907ddbc91980cf. Its Linux
ARM64 MatMul demo documents the RK3588 build target and INT8xINT8->INT32 mode.
The matching Linux header path is
rknpu2/runtime/Linux/librknn_api/include/rknn_matmul_api.h; Git blob
7a321b32cf652582f52be51c533b7fbae7db953b. That header explicitly describes
its contents as confidential/proprietary and prohibits use without express
written permission. Do not copy it into Carbide or bundle the runtime.

The first conformance mode uses symmetric per-layer quantization only. The
header says A/C quantization is per-layer only and supports per-layer B
quantization. Public issue #550 remains open, with zero comments, and reports
broken per-channel/per-group B quantization on RK3588 runtime 2.3.2/2.4.2a2.
The v2.5.0 release notes do not say that issue is fixed. We exclude these
quantization modes from the first gate.

No authorized bridge, runtime call or physical-board execution is included.
The mock only validates ABI/harness logic.


## MatMul harness host validation (2026-12-16)

Exact Carbide PR #7 head \`2b022605b7535e01f0b8354332f44d8c38c24bcc\`
passed focused POC workflow [49989437777](https://github.com/HelaFaye/Carbide/actions/runs/49989437777)
and Core CI [49989437807](https://github.com/HelaFaye/Carbide/actions/runs/49989437807).
The focused workflow compiled the adapter harness and mock with
\`-Wall -Wextra -Werror -pedantic\` and passed seven tests, including exact raw
INT32 parity and the LittleBit-shaped two-stage FP32 reference threshold.

The mock is software-only, is explicitly identified as HOST_MOCK, and is
rejected by \`--require-rknn\`. This validates the Carbide C ABI and test logic,
not the Rockchip runtime or hardware. Next physical gate is the official
v2.5.0 Linux AArch64 MatMul demo on the Orange Pi 5 Plus, followed by an
authorized local adapter and independent process-specific NPU-use evidence.
