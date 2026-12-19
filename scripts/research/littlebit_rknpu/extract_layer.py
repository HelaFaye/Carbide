#!/usr/bin/env python3
"""Extract one LittleBitLinear layer from a local Safetensors checkpoint.

No Hub download, Transformers model construction, custom model code, pickle
loading, or RKNPU execution occurs here.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from typing import Any
import numpy as np
from littlebit_linear import (factorized_forward, folded_forward, fold_littlebit_layer,
                              unpack_binary_matrix)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _numpy_tensor(tensor: Any) -> np.ndarray:
    tensor = tensor.detach().cpu()
    if tensor.is_floating_point():
        tensor = tensor.float()
    return tensor.numpy()


def list_layer_prefixes(keys: list[str], require_residual: bool) -> list[str]:
    suffix = ".U_packed"
    prefixes = sorted(key[:-len(suffix)] for key in keys if key.endswith(suffix))
    complete = []
    for prefix in prefixes:
        required = (f"{prefix}.V_packed", f"{prefix}.U_shape", f"{prefix}.V_shape",
                    f"{prefix}.u1", f"{prefix}.u2", f"{prefix}.v1", f"{prefix}.v2")
        if not all(name in keys for name in required):
            continue
        if require_residual:
            residual_keys = (f"{prefix}.U_R_packed", f"{prefix}.V_R_packed",
                             f"{prefix}.U_R_shape", f"{prefix}.V_R_shape",
                             f"{prefix}.u1_R", f"{prefix}.u2_R",
                             f"{prefix}.v1_R", f"{prefix}.v2_R")
            if not all(name in keys for name in residual_keys):
                continue
        complete.append(prefix)
    return complete


def _load_path(reader: Any, prefix: str, residual: bool = False) -> dict[str, np.ndarray]:
    tag = "_R" if residual else ""

    def read(name: str) -> np.ndarray:
        key = f"{prefix}.{name}"
        try:
            return _numpy_tensor(reader.get_tensor(key))
        except Exception as error:
            raise ValueError(f"could not read required tensor {key}: {error}") from error

    u_shape = tuple(int(value) for value in read(f"U{tag}_shape").reshape(-1))
    v_shape = tuple(int(value) for value in read(f"V{tag}_shape").reshape(-1))
    return {
        "U": unpack_binary_matrix(read(f"U{tag}_packed"), u_shape),
        "V": unpack_binary_matrix(read(f"V{tag}_packed"), v_shape),
        "u1": read(f"u1{tag}"),
        "u2": read(f"u2{tag}"),
        "v1": read(f"v1{tag}"),
        "v2": read(f"v2{tag}"),
    }


def extract(args: argparse.Namespace) -> int:
    model_dir = args.model_dir.expanduser().resolve()
    config_path = model_dir / "littlebit_config.json"
    model_config_path = model_dir / "config.json"
    weights_path = model_dir / "model.safetensors"
    for path in (config_path, model_config_path, weights_path):
        if not path.is_file():
            raise FileNotFoundError(f"required local checkpoint file is missing: {path}")
    quant_config = json.loads(config_path.read_text(encoding="utf-8"))
    model_config = json.loads(model_config_path.read_text(encoding="utf-8"))
    if model_config.get("model_type") != "qwen3":
        raise ValueError(f"expected Qwen3 checkpoint, got {model_config.get('model_type')!r}")
    if quant_config.get("quant_mod") != "LittleBitLinear":
        raise ValueError("checkpoint quant_mod is not LittleBitLinear")
    if not isinstance(quant_config.get("eff_bit"), (int, float)):
        raise ValueError("littlebit_config.json has no numeric eff_bit value")
    try:
        from safetensors import safe_open
    except ImportError as error:
        raise RuntimeError("install PyTorch and safetensors in the dedicated LittleBit environment") from error

    with safe_open(str(weights_path), framework="pt", device="cpu") as reader:
        keys = list(reader.keys())
        prefixes = list_layer_prefixes(keys, bool(quant_config.get("residual", False)))
        if args.list_modules:
            for prefix in prefixes:
                print(prefix)
            return 0
        if not args.module:
            raise ValueError("select one layer with --module; use --list-modules to inspect")
        if args.module not in prefixes:
            raise ValueError(f"layer {args.module!r} is not a complete LittleBitLinear in this checkpoint")
        main = _load_path(reader, args.module)
        residual = _load_path(reader, args.module, residual=True) if quant_config.get("residual", False) else None
        bias_key = f"{args.module}.bias"
        bias = _numpy_tensor(reader.get_tensor(bias_key)) if bias_key in keys else None

    w_in, w_out, bias_vector = fold_littlebit_layer(main, residual, bias)
    paths = [main] + ([residual] if residual is not None else [])
    probe = np.random.default_rng(0x4C4254).standard_normal(
        (2, main["V"].shape[1])).astype(np.float32)
    reference = factorized_forward(probe, paths, bias)
    folded = folded_forward(probe, w_in, w_out, bias_vector)
    np.testing.assert_allclose(folded, reference, rtol=5e-5, atol=5e-5)
    max_abs_error = float(np.max(np.abs(folded - reference)))
    binary_factor_elements = sum(path["U"].size + path["V"].size for path in paths)
    packed_binary_factor_bytes = sum(
        (path["U"].shape[0] * ((path["U"].shape[1] + 31) // 32) +
         path["V"].shape[0] * ((path["V"].shape[1] + 31) // 32)) * 4
        for path in paths
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.output, W_in=w_in, W_out=w_out, bias=bias_vector)
    report = {
        "format": "carbide-littlebit-linear-f32-poc-v1",
        "source_model": "LittleBitLLM/littlebit-qwen3-8b-0.55bpw",
        "model_type": model_config.get("model_type"),
        "quantization": quant_config,
        "layer": args.module,
        "main_rank": int(main["U"].shape[1]),
        "residual_rank": int(residual["U"].shape[1]) if residual is not None else 0,
        "input_features": int(main["V"].shape[1]),
        "output_features": int(main["U"].shape[0]),
        "folded_W_in_shape": list(w_in.shape),
        "folded_W_out_shape": list(w_out.shape),
        "folded_dtype": "float32",
        "probe_max_abs_error": max_abs_error,
        "probe_atol": 5e-5,
        "probe_rtol": 5e-5,
        "packed_binary_factor_bytes": int(packed_binary_factor_bytes),
        "unpacked_binary_factor_elements": int(binary_factor_elements),
        "folded_float32_bytes": int(w_in.nbytes + w_out.nbytes + bias_vector.nbytes),
        "weight_file": weights_path.name,
        "weight_file_sha256": None if args.skip_model_sha256 else sha256_file(weights_path),
        "weight_file_sha256_skipped": bool(args.skip_model_sha256),
        "execution": "not executed on RKNPU; CPU-side extraction only",
    }
    report_path = args.output.with_suffix(".json")
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True,
                        help="local directory containing config.json, littlebit_config.json and model.safetensors")
    parser.add_argument("--module", help="exact tensor prefix, e.g. model.layers.0.self_attn.q_proj")
    parser.add_argument("--list-modules", action="store_true", help="list complete packed LittleBitLinear layers")
    parser.add_argument("--output", type=Path, default=Path("littlebit-linear-poc.npz"),
                        help="float32 folded arrays; this is not an RKNN model")
    parser.add_argument("--skip-model-sha256", action="store_true",
                        help="skip hashing the entire checkpoint file")
    args = parser.parse_args()
    if args.list_modules and args.module:
        parser.error("--list-modules and --module are mutually exclusive")
    return extract(args)


if __name__ == "__main__":
    raise SystemExit(main())
