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

## Licensing and model quality

The official LittleBit code and target checkpoint are under CC BY-NC 4.0
terms. This POC is for authorized non-commercial research only. Do not
package or redistribute the checkpoint or include it in a general Carbide
image or release. The published Qwen3-8B checkpoint is explicitly an early
0.5-epoch artifact; this POC measures representation and backend feasibility,
not model quality or production suitability.
