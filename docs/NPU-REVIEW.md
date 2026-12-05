# RK3588 NPU backend and driver review

Updated: 2026-12-05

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

## Driver stacks are not interchangeable

### Mainline Rocket

The Linux mainline tree documents a Rockchip Rocket accelerator driver and
userspace interface. Treat rocket as a separate ABI stack. A bound Rocket
driver does not establish compatibility with Rockchip librknnrt or librkllmrt,
or with a backend written for the vendor RKNPU2 interface.

Reference: https://docs.kernel.org/next/accel/rocket/index.html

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

Run on the board:

    python3 scripts/probe-rk3588-npu.py

The optional --require-bound switch returns status 2 unless an NPU device
with a bound driver is found. The helper reports board model/DT compatibles, kernel release, MemTotal, NPU
platform device, bound driver/module, associated accel/DRM/misc interfaces,
and matching device-node metadata. It also fingerprints discovered
librknnrt.so and librkllmrt.so candidates with paths, sizes and SHA-256 hashes.
Use repeatable --runtime-search-dir arguments for SDK-specific directories.

The helper is strictly read-only. It does not open devices, load modules,
change permissions/governors, load runtime libraries or call RKNN/RKLLM APIs.
The inventory does not query RKNN_QUERY_SDK_VERSION; hashes and file presence
do not prove the runtime/driver ABI, job submission, numerical correctness or
performance. A sysfs node, driver binding or render node is not a successful
inference test.

CI runs synthetic fixtures for vendor RKNPU, mainline Rocket, unbound/no NPU,
unrelated class devices, RKNN/RKLLM library discovery, symlink resolution and
SHA-256 calculation. That validates read-only inventory logic only.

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
