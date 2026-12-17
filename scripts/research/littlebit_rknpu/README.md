# LittleBit to RK3588 RKNPU tensor proof of concept

This is a **CPU-side checkpoint and operator POC**, not an RKNPU backend or
production model format. It establishes the exact data representation and
numerical behavior of one real LittleBit linear layer before a vendor NPU
runtime is considered.

## Separation from the driver work

The RKNPU kernel candidate and its MEM_SYNC fix are driver/ABI work. This POC
is userspace model-format and operator work. It is on a separate branch and
does not change the driver PR, MI50 runtime, Go gateway, or OmniCortex pin.

## Checkpoint target and format

The first target is
[LittleBitLLM/littlebit-qwen3-8b-0.55bpw](https://huggingface.co/LittleBitLLM/littlebit-qwen3-8b-0.55bpw),
an early, non-commercial research checkpoint based on Qwen3-8B. Its
littlebit_config selects LittleBitLinear, SmoothSign, a 0.55 effective bit
target, LittleBit-2 initialization, and residual factorization.

Official LittleBit stores each binary factor as row-major, LSB-first 32-bit
words: bit 0 means +1 and bit 1 means -1. Per-factor scale vectors remain
separate. The optional residual is a second pair of factors and scales.
The official loader unpacks those factors and LittleBitLinear folds scales
into two matrices. This POC reproduces that representation and algebra
without importing the upstream training/runtime package or executing remote
model code.

For each factor path, the two folded matrices are:

- W_in = diag(v1) · V_binary · diag(v2), shape [rank, input].
- W_out = diag(u1) · U_binary · diag(u2), shape [output, rank].

For a residual checkpoint, the main and residual W_in matrices are
concatenated by rows and the W_out matrices by columns. In exact arithmetic,
the resulting layer is two matrix multiplications plus bias. The dense matrix
is materialized only in the tiny unit test as an independent numerical check.

## Run offline operator tests

    python3 -m pip install 'numpy>=1.26,<3'
    python3 -m unittest discover -s scripts/research/littlebit_rknpu -p 'test_*.py' -v
    python3 -m py_compile scripts/research/littlebit_rknpu/littlebit_linear.py scripts/research/littlebit_rknpu/extract_layer.py

## Extract one real checkpoint layer

Download the model repository manually to a local directory after reviewing
its model and license terms. The tools below never download model files and
never execute trust_remote_code or Python files from the model repository.
The checkpoint is about 3 GB; select the official model revision and retain
its hash in the generated report.

Install Safetensors in the dedicated LittleBit environment, which should
already contain the PyTorch runtime required by the upstream implementation:

    python3 -m pip install safetensors
    python3 scripts/research/littlebit_rknpu/extract_layer.py --model-dir /path/to/checkpoint --list-modules
    python3 scripts/research/littlebit_rknpu/extract_layer.py --model-dir /path/to/checkpoint --module model.layers.0.self_attn.q_proj --output ./littlebit-qwen3-8b-layer0-qproj.npz

The exporter lazily reads only the selected layer tensors from Safetensors,
unpacks the packed binary factors, folds their learned scales, and writes
float32 W_in, W_out and bias arrays with a JSON provenance report.
--skip-model-sha256 avoids reading the entire checkpoint solely to calculate
its full-file hash. It does not quantize weights to INT8 or emit an RKNN model.

## NPU feasibility gates

The current candidate is not enough to execute these matrices. Before any
RKNPU dispatch is attempted, the next engineering steps are:

1. Establish an approved, immutable RKNPU2/RKNN runtime + SDK combination and
   resolve redistribution/licensing rights for every header and library.
2. Verify the actual runtime exposes a supported INT8 matrix-multiply path
   for these two matrix shapes, activation layout, bias and scaling.
3. Establish calibrated INT8 representations for both stages, including
   intermediate activation requantization and accumulated error bounds.
4. Measure peak RAM and NPU workspace with the real model layer; unfolding
   one-bit factors into scaled matrices can increase working-set size compared
   with the packed checkpoint.
5. On physical Orange Pi 5 Plus hardware, compare CPU and NPU outputs, prove
   process-specific NPU execution, then measure model-level prefill, decode,
   memory, power and thermals.

The current code only tests deterministic synthetic CPU parity. The actual
checkpoint has not been downloaded or executed, no NPU operator has been
built, and no RK3588 hardware result is claimed.

## Separate license conditions and model quality

These are separate materials with separate conditions. Do not infer that the
license on the upstream implementation or checkpoint also licenses this
repository's POC code.

### Upstream LittleBit implementation

The official [SamsungLabs/LittleBit source](https://github.com/SamsungLabs/LittleBit/tree/8d119d30b64c25f8750f82cceeb7bd0044221b78)
at the reviewed revision declares **CC BY-NC 4.0**. Any use, adaptation or
redistribution of material actually covered by that source license must
retain its attribution and notices and comply with its non-commercial and
other license conditions. The source comparison is recorded in
Carbide's `docs/THIRD_PARTY_INVENTORY.md`; it did not establish that this
POC copied upstream implementation code.

### LittleBit checkpoint

The target
[LittleBitLLM/littlebit-qwen3-8b-0.55bpw](https://huggingface.co/LittleBitLLM/littlebit-qwen3-8b-0.55bpw)
model card identifies the checkpoint as **CC BY-NC 4.0** and states that the
Qwen3 base-model license also applies. The checkpoint is a separate model
artifact, not part of this source tree. This PR does not download, commit,
package or redistribute the model weights. Record the exact Hub revision,
file hashes, model-card version, base-model revision, tokenizer and dataset
terms before any evaluation or redistribution. Do not include this
checkpoint in a general Carbide image or release without separate rights
clearance.

### Carbide POC source

The local files in this directory are Carbide project source. They are **not
being declared CC BY-NC 4.0 merely because they target a LittleBit checkpoint
or use its documented data representation**. The reviewed Carbide baseline
has no operative root project license, and this POC PR adds no separate
license grant. Consequently, the POC source is not currently offered under
Apache-2.0 or another general open-source license. The proposed future
Apache-2.0 scope in Carbide's licensing review remains conditional on
contributor and rights-holder clearance; it is not effective yet.

The phrase “authorized non-commercial research” describes the operating
restriction for using the identified CC BY-NC upstream material and
checkpoint. It is not a grant of rights in the local POC source and does not
replace any other third-party conditions.

### Rockchip SDK/runtime

The vendor SDK headers and runtime libraries are separately controlled
materials. The current RKNN MatMul header reviewed for this POC carries an
express-written-permission/confidentiality notice. Keep those headers,
libraries, SDK checkout and demo binaries external and user-supplied unless
the exact applicable agreement authorizes the proposed use and redistribution.
No vendor SDK source, header or library is included in this POC.

The published Qwen3-8B checkpoint is explicitly an early 0.5-epoch artifact;
this POC measures representation and backend feasibility, not model quality
or production suitability.


## RKNN MatMul API feasibility review (2026-12-16)

A direct userspace operator route exists in Rockchip's RKNPU2 stack: the
public RKNN MatMul C API exposes matrix creation, memory binding, run and
destroy calls, and SDK demo material includes an AArch64 Linux build target.
The current public header lists FP16×FP16, INT8×INT8, FP16×INT8,
FP16×INT4, INT8×INT4 and INT4×INT4 variants; the v1.6 changelog specifically
notes RK3588 INT4×INT4→INT16 support. RK3588 is listed as a supported platform.

Primary references:

- https://github.com/airockchip/rknn-toolkit2/blob/master/rknpu2/runtime/Android/librknn_api/include/rknn_matmul_api.h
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


## SDK-external RKNN MatMul conformance harness

The C++ harness is under cpp/. It tests the MatMul contract needed by the
LittleBit factorized layer without carrying Rockchip SDK source, headers or
libraries in Carbide.

The narrow first gate is:

- Signed INT8 x INT8 -> INT32 accumulator.
- Normal row-major A/B/C layout.
- Symmetric per-layer quantization, with zero points 0.
- Standalone M=4, K=128, N=128.
- A two-stage LittleBit-shaped path: M=4, input=128, rank=64, output=128.
- Exact raw INT32 accumulator comparison with independent CPU dot products.
- Quantized two-stage output compared with the FP32 LittleBit reference;
  relative RMS error must be no more than 3.5% for the fixed deterministic
  fixture.

The adapter ABI is defined in
cpp/include/carbide_rknpu_matmul_adapter.h. A local bridge must be compiled
against an RKNN SDK/runtime that the operator is expressly authorized to use.
It is responsible for context creation, per-layer quant parameter setup,
input/output buffer allocation and binding, execution synchronization and
release. The bridge must return ordinary row-major INT32 output. The actual
vendor implementation is deliberately not included here.

Run the SDK-independent host tests:

    python3 -m unittest scripts.research.littlebit_rknpu.test_matmul_adapter -v

The host test compiles a software-only mock adapter. It verifies the harness
and asserts that --require-rknn rejects mock metadata. This is not an NPU test.

After local SDK authorization and bridge build, run:

    export CARBIDE_RKNN_ADAPTER=/path/to/libcarbide-rknn-adapter.so
    ./matmul-conformance --adapter "$CARBIDE_RKNN_ADAPTER" --require-rknn

The adapter must identify the RKNN runtime, MatMul API, RK3588 target and
RKNPU backend. This metadata guard is not independent proof of NPU execution;
process-specific device-use evidence must be collected separately.

### Upstream version and Linux demo

The official public repository currently identifies v2.5.0 as its latest
release. It resolves to airockchip/rknn-toolkit2 commit
2c723177a94fac65cbc036d722907ddbc91980cf. The Linux AArch64 MatMul demo
documents an RK3588 build target and INT8xINT8->INT32 operation. Its
Linux header is at
rknpu2/runtime/Linux/librknn_api/include/rknn_matmul_api.h, Git blob
7a321b32cf652582f52be51c533b7fbae7db953b.

That header explicitly labels its contents confidential/proprietary and
prohibits use without express written permission. Do not copy or redistribute
it. Verify the exact local SDK/runtime license and authorization first.

The header documents symmetric per-layer A/C quantization and per-layer B
quantization. Per-channel/per-group B modes are excluded because issue #550
remains open and reports incorrect/zero output on RK3588 runtime 2.3.2 and
2.4.2a2. The v2.5.0 release notes do not say this issue has been fixed.


## Physical Orange Pi 5 Plus first-runtime gate

This is an operator-run hardware step. **Do not download, install, build,
execute or redistribute the vendor SDK material until the applicable SDK
agreement has been accepted and the exact header/runtime use is authorized.
The v2.5.0 Linux MatMul header carries an express-written-permission notice.
Keep the SDK checkout, build output, libraries and evidence outside Carbide.

The procedure below is transcribed from the official
[airockchip/rknn-toolkit2 v2.5.0 MatMul demo README](https://github.com/airockchip/rknn-toolkit2/blob/v2.5.0/rknpu2/examples/rknn_matmul_api_demo/README.md).
The reviewed upstream tag resolves to
`2c723177a94fac65cbc036d722907ddbc91980cf`.

### Build on an authorized AArch64 cross-build host

Use an authorized v2.5.0 SDK source tree outside the Carbide checkout. Set
`GCC_COMPILER` to the AArch64 compiler prefix (the upstream example uses
the path ending in `bin/aarch64-linux-gnu`), then run:

```sh
export GCC_COMPILER="$HOME/opt/gcc-linaro-7.5.0-2019.12-x86_64_aarch64-linux-gnu/bin/aarch64-linux-gnu"
./build-linux.sh -t rk3588 -a aarch64 -b Release
```

The upstream build produces
`install/rknn_matmul_api_demo_Linux`. Transfer that directory to the board
using the operator's normal authenticated method (the upstream instructions
show `/userdata/` as the destination). Do not copy the SDK source, headers or
libraries into Carbide or its release image.

### Run the official static-shape smoke test on the Orange Pi 5 Plus

On the board, from the installed demo directory:

```sh
cd /userdata/rknn_matmul_api_demo_Linux
export LD_LIBRARY_PATH=./lib
uname -a
sha256sum ./rknn_matmul_api_demo
find ./lib -maxdepth 1 -type f -name '*.so*' -exec sha256sum {} +
./rknn_matmul_api_demo 2 4 64 32 >matmul-int8-4x64x32.log 2>&1
demo_rc=$?
cat matmul-int8-4x64x32.log
printf 'rknn_matmul_api_demo exit status: %s\n' "$demo_rc"
```

The official demo documents type `2` as
`RKNN_INT8_MM_INT8_TO_INT32` and uses `M=4,K=64,N=32` as its example.
Preserve the log and exit status even on failure. Also retain the exact
upstream source commit, cross-compiler version, demo binary hash, runtime
library hashes, board model, `uname -a`, bound driver/module and runtime/driver
version query from an authorized vendor sample.

Before and during the demo run, use the read-only Carbide board inventory and
telemetry tools from the checked-out Carbide source:

```sh
CARBIDE_ROOT=/path/to/Carbide
python3 "$CARBIDE_ROOT/scripts/probe-rk3588-npu.py" --require-bound --runtime-search-dir "$PWD/lib"
python3 "$CARBIDE_ROOT/scripts/sample-rk3588-npu.py" --duration 30 --interval 1
```

Run the sampler concurrently with the MatMul command (for example, in a
second terminal) and preserve its complete output. The inventory and sampler
are corroborating system-level observations; neither alone proves that the
demo process submitted the MatMul to the NPU.

### Acceptance and stop conditions

The first smoke gate passes only when the official binary exits successfully,
reports its expected correctness result, and the board/runtime/driver
provenance is retained. A missing device, loader error, failed runtime
initialization, wrong output or nonzero exit is a failed gate; preserve the
logs and stop before building the Carbide adapter.

A successful official demo is not yet proof of the Carbide adapter, the
LittleBit operator, or process-specific backend placement. Only after this
smoke passes should an authorized local adapter be built and run with
`--require-rknn`. That adapter must then pass the existing raw INT32
accumulator comparisons and two-stage LittleBit numerical gate, with
independent evidence linking the test process to NPU execution. The host mock
must never be reported as hardware evidence.


## Combined physical Orange Pi 5 Plus + MI50 qualification test

The single operator runner is
`run_hardware_qualification.py`; the MI50 device kernel is
`mi50_hip_qualification.cpp`. This is a physical-device test, not a CI job.
It uses the SDK-independent Carbide adapter ABI and the operator-provided
authorized Rockchip runtime demo. No Rockchip SDK headers or libraries are
included in this repository.

### Prerequisites

Run from a complete Carbide checkout on the Orange Pi 5 Plus, as the normal
user who has permission to access both accelerators:

- ARM64 userspace, device-tree identity for Orange Pi 5 Plus, and at least
  12 GiB RAM visible to Linux.
- A bound RK3588 RKNPU driver and the authorized Rockchip Linux MatMul demo
  directory containing executable `rknn_matmul_api_demo` and its `lib/`.
- `g++`, Python 3, and an ARM64 `hipcc`/HIP runtime that can compile and
  execute `gfx906` kernels. The test does not require rocBLAS.
- MI50 visible through amdgpu/KFD and DRM render nodes. The test requires
  the HIP runtime to identify an AMD Instinct MI50, report gfx906 and at
  least 28 GiB visible VRAM.
- Optional for the full LittleBit adapter gate: an operator-built
  `libcarbide-rknn-adapter.so` implementing the Carbide ABI. Supply it only
  after authorization for the exact vendor SDK header/API/runtime. Keep it
  outside the repository. Without it, the runner still tests the official
  NPU demo and MI50 HIP path and reports `PARTIAL`.

AMD's current ROCm compatibility matrix lists MI50/gfx906 as unsupported by
current official ROCm distributions. The target's custom/pinned gfx906 build
must therefore be treated as experimental and recorded exactly; this test
does not turn it into an AMD-supported configuration.

### Run the first physical bring-up

First ensure the board is not under another NPU or GPU workload. Use stable
power and adequate cooling. The test is bounded and does not change drivers,
permissions, clocks, firmware, boot arguments, or services.

```sh
python3 scripts/research/littlebit_rknpu/run_hardware_qualification.py \
  --rknn-demo-dir /userdata/rknn_matmul_api_demo_Linux \
  --output-dir "$HOME/carbide-hwqual-$(date -u +%Y%m%dT%H%M%SZ)"
```

This first run tests the official NPU demo and MI50 HIP kernel. It returns
exit status 2 and `PARTIAL` until the optional Carbide adapter gate is
supplied. Once an authorized adapter exists, rerun with:

```sh
python3 scripts/research/littlebit_rknpu/run_hardware_qualification.py \
  --rknn-demo-dir /userdata/rknn_matmul_api_demo_Linux \
  --rknn-adapter "$HOME/lib/libcarbide-rknn-adapter.so" \
  --output-dir "$HOME/carbide-hwqual-full-$(date -u +%Y%m%dT%H%M%SZ)"
```

The runner sets `HSA_USERPTR_FOR_PAGED_MEM=0` for its child processes,
consistent with the experimental non-coherent RK3588 PCIe path. It refuses
`HSA_FORCE_FINE_GRAIN_PCIE=1`. It does not use sudo; fix device-group
permissions through the documented platform setup rather than running the
test as root.

### Acceptance gates

The runner performs, in order:

1. **Board identity:** ARM64, Orange Pi 5 Plus device-tree identity, and
   at least 14 GiB system RAM visible to Linux.
2. **RKNPU inventory:** the Carbide read-only probe must find a bound NPU
   driver and associated character device node.
3. **Rockchip smoke:** the official demo runs type 2,
   `M=4,K=64,N=32` (`INT8xINT8->INT32`), exits successfully, and the runner
   observes the demo process opening an NPU character device reported by
   the inventory probe.
4. **MI50 HIP:** the runner compiles the supplied HIP source for
   `--offload-arch=gfx906`, selects a device whose HIP properties identify
   MI50/gfx906 and at least 28 GiB VRAM, runs real device kernels, and checks
   exact CPU parity for standalone INT8 MatMul and both LittleBit-shaped
   stages. It also checks the two-stage dequantized output against the FP32
   reference (relative RMS <= 3.5%). The process must open both `/dev/kfd`
   and a `/dev/dri/renderD*` node.
5. **Optional Carbide RKNPU adapter:** when `--rknn-adapter` is supplied,
   the runner compiles the Carbide C++ conformance executable locally and
   runs it with `--require-rknn`. It checks exact raw INT32 parity for the
   standalone and both LittleBit-shaped MatMuls, plus the existing 3.5%
   maximum relative-RMS output error gate. It also requires process-specific
   NPU device descriptor evidence. Without this optional adapter gate, the
   run is `PARTIAL`, not a full LittleBit qualification.
6. **Evidence:** it saves inventory, telemetry, command logs, compiler logs,
   binary/runtime hashes, optional `rocminfo`, `rocm-smi`, `lspci -nnk`
   output, and a machine-readable `qualification-report.json`.

A bring-up `PARTIAL` requires board identity, bound NPU inventory, official
demo success/process evidence, and MI50 HIP correctness/process evidence,
but no Carbide adapter was supplied. A complete `PASS` additionally requires
the optional Carbide adapter gate and its process-specific NPU descriptor.
`--allow-missing-device-fd` and `--allow-non-orange-pi` are diagnostic-only
overrides; they can help collect logs but cannot produce an overall PASS.
Preserve the evidence directory on failure.


## One-command physical test

Install the short command once from the Carbide checkout on the Orange Pi:

```sh
bash scripts/research/littlebit_rknpu/install-cbtest.sh /path/to/rknn_matmul_api_demo_Linux
```

The installer verifies the demo executable and `lib/`, creates a per-user
configuration file, and installs a standalone `cbtest` copy under `~/.local/bin`. It refuses
to overwrite an unrelated existing command. If prompted, add
`$HOME/.local/bin` to `PATH` in the shell startup file and open a new
terminal.

After that, from any directory and any terminal:

```sh
cbtest
```

That is a six-character command. It runs the complete available physical
bring-up: Orange Pi identity and RKNPU inventory, the official Rockchip
MatMul demo with process-specific NPU descriptor evidence, and the MI50
gfx906 HIP kernel build/execution and CPU-parity checks. It saves a timestamped
evidence directory under `/tmp` and prints the report location. Exit status
0 means full PASS, 2 means PARTIAL (the authorized Carbide adapter has not
been supplied), and 1 means a gate failed.

To include the full LittleBit adapter gate after an authorized external
adapter has been built, use:

```sh
cbtest --rknn-adapter "$HOME/lib/libcarbide-rknn-adapter.so"
```

For a one-off different demo location, set `CARBIDE_RKNN_DEMO_DIR`.
Additional runner options can be passed directly after `cbtest`; see
`cbtest --help`. The command does not rebuild Carbide, the kernel, or the
Rockchip demo. It compiles only the small MI50 HIP qualification kernel and,
when requested, the Carbide MatMul harness. It does not change system
configuration.

### What this test does not establish

It is a bounded correctness/bring-up test, not a production benchmark. It
does not qualify ROCm/rocBLAS, llama.cpp, a full LLM, long-duration stability,
simultaneous NPU+MI50 contention, PCIe bandwidth, model loading, power,
thermal behavior, or memory sharing. The NPU and MI50 use separate address
spaces; no unified memory or automatic cross-device placement is assumed.


### Repeat-run performance and provenance

The MI50 HIP executable is cached outside the repository under
`$XDG_CACHE_HOME/carbide/hwqual/` (default `~/.cache/carbide/hwqual/`).
The key includes the resolved compiler path, compiler version, compile flags
and source SHA-256. A changed compiler, source or flag triggers a rebuild.
The report records cache hit/miss and executable hash. NPU telemetry defaults
to 10 seconds and overlaps NPU and MI50 work. The report also records Git
dirty state/diff hash and hashes of the runner, probe and sampler scripts.
