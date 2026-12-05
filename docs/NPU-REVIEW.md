# RK3588 NPU backend and driver review

Updated: 2026-12-05

## Status

**Research only. No RK3588 NPU backend is accepted as a Carbide production
dependency.** Carbide has a read-only sysfs/device-node inventory helper and
offline fixtures. It has not been run on the Orange Pi 5 Plus; no physical NPU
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

Mojo24x7/rk-llama.cpp branch rknpu2-current was inspected at
712f4de2de8e75f0ce2193779144bee1a4e35447 (2026-07-30). Its lineage credits
the original RKNPU2 implementation to invisiofficial/rk-llama.cpp and its
contributors; this branch rebases that backend onto current llama.cpp.

The backend CPU-dequantizes/calibrates/requantizes GGUF tensors into native
NPU pipelines. The source GGUF type is not necessarily the NPU execution
type; documented pipelines include W16A16, W8A8 and W4A4, while unsupported
operations/layers can fall back to CPU.

Integration gates:
1. It links ggml/src/ggml-rknpu2/libs/librknnrt.so. The top-level MIT license
   does not prove redistribution rights for that binary. Resolve its source,
   version, hash and license before packaging.
2. Its source warns that separate processes accessing the NPU concurrently
   with configured RKNPU_DOMAINS can panic the kernel. Start with one NPU
   process and prove serialization/concurrency policy before adding workers.

Its AGENTS.md prohibits autonomous-agent contributions and automated
submissions. Carbide evaluation remains read-only; do not open issues, PRs or
comments there.

- https://github.com/Mojo24x7/rk-llama.cpp
- https://github.com/Mojo24x7/rk-llama.cpp/blob/rknpu2-current/LINEAGE.md
- https://github.com/Mojo24x7/rk-llama.cpp/blob/rknpu2-current/ggml/src/ggml-rknpu2/README.md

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
with a bound driver is found. The helper reports board model/DT compatibles,
kernel release, MemTotal, NPU platform device, bound driver/module, associated
accel/DRM/misc interfaces, and the matching device-node metadata (existence,
major/minor, type, owner, mode and effective access).

The helper is strictly read-only. It does not open devices, load modules,
change permissions/governors or invoke an inference runtime. It cannot prove
ABI compatibility, job submission, numerical correctness or performance. A
sysfs node, driver binding or render node is not a successful inference test.

CI runs synthetic fixtures for vendor RKNPU, mainline Rocket, unbound/no NPU
and unrelated class devices. That validates the inventory logic only.

## Qualification gates

1. Capture the helper JSON on the actual board with uname -a, image/kernel
   manifest, device-tree compatibles, modinfo and runtime version strings.
2. Select one exact compatible driver/runtime/backend tuple. Do not mix
   librknnrt and librkllmrt or change the board driver to satisfy an assumed
   /dev pathname.
3. Build from immutable source and record licenses, library provenance,
   model/tokenizer hashes, conversion/calibration inputs, quantization,
   toolchain and binary hashes.
4. Prove actual NPU activity independently and report operator placement and
   CPU fallback. Check deterministic output against a correctness corpus.
5. Measure TTFT, prompt processing, decode, context, batch, peak RSS, memory
   headroom, CPU/NPU utilization, power and thermal state.
6. Test cancellation, repeated load/unload, service restart, memory pressure,
   long context and cold boot. Inspect kernel logs.
7. Start with one NPU-owning process; prove multi-context/IOMMU concurrency
   and recovery before using parallel workers.
8. Only then grant a separate unprivileged engine identity the exact NPU
   device/library permissions required. The gateway remains device-free.

No physical-board qualification is claimed.
