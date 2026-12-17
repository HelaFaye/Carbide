"""NumPy reference for LittleBit's packed binary-factor linear layer."""
from __future__ import annotations
from typing import Any, Mapping, Sequence
import numpy as np


def unpack_binary_matrix(packed: Any, shape: Sequence[int]) -> np.ndarray:
    """Decode row-major LSB-first words: bit 0 => +1, bit 1 => -1."""
    if len(shape) != 2:
        raise ValueError(f"binary factor shape must be rank 2, got {shape!r}")
    rows, cols = (int(shape[0]), int(shape[1]))
    if rows <= 0 or cols <= 0:
        raise ValueError(f"binary factor dimensions must be positive, got {shape!r}")
    words = np.asarray(packed)
    if words.ndim != 2 or not np.issubdtype(words.dtype, np.integer):
        raise TypeError("packed binary factor must be a 2-D integer array")
    words_per_row = (cols + 31) // 32
    if words.shape != (rows, words_per_row):
        raise ValueError(f"packed shape {words.shape} does not match {(rows, words_per_row)}")
    unsigned = words.astype(np.uint32, copy=False)
    shifts = np.arange(32, dtype=np.uint32)
    bits = ((unsigned[:, :, None] >> shifts[None, None, :]) & 1).astype(np.int8)
    unpacked = bits.reshape(rows, words_per_row * 32)[:, :cols]
    return (1 - 2 * unpacked).astype(np.float32, copy=False)


def pack_binary_matrix(matrix: Any) -> np.ndarray:
    """Reference packer for tests; output matches LittleBit's LSB-first layout."""
    values = np.asarray(matrix)
    if values.ndim != 2 or not np.all(np.logical_or(values == -1, values == 1)):
        raise ValueError("binary matrix must be 2-D and contain only -1/+1")
    rows, cols = values.shape
    words_per_row = (cols + 31) // 32
    packed = np.zeros((rows, words_per_row), dtype=np.uint32)
    for bit in range(32):
        columns = np.arange(words_per_row) * 32 + bit
        valid = columns < cols
        if np.any(valid):
            negative = values[:, columns[valid]] == -1
            packed[:, valid] |= negative.astype(np.uint32) << np.uint32(bit)
    return packed.view(np.int32)


def _vector(value: Any, length: int, name: str) -> np.ndarray:
    result = np.asarray(value, dtype=np.float32).reshape(-1)
    if result.size != length:
        raise ValueError(f"{name} must contain {length} values, got {result.size}")
    if not np.all(np.isfinite(result)):
        raise ValueError(f"{name} contains non-finite values")
    return result


def fold_factorized_path(path: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Fold one factor path into W_in=[rank,input], W_out=[output,rank]."""
    u = np.asarray(path["U"], dtype=np.float32)
    v = np.asarray(path["V"], dtype=np.float32)
    if u.ndim != 2 or v.ndim != 2 or v.shape[0] != u.shape[1]:
        raise ValueError(f"incompatible U/V shapes: U={u.shape}, V={v.shape}")
    if not (np.all(np.logical_or(u == -1, u == 1)) and
            np.all(np.logical_or(v == -1, v == 1))):
        raise ValueError("U and V must already be binarized to -1/+1")
    output_size, rank = u.shape
    _, input_size = v.shape
    u1 = _vector(path["u1"], output_size, "u1")
    u2 = _vector(path["u2"], rank, "u2")
    v1 = _vector(path["v1"], rank, "v1")
    v2 = _vector(path["v2"], input_size, "v2")
    w_in = v * v1[:, None] * v2[None, :]
    w_out = u * u1[:, None] * u2[None, :]
    return w_in.astype(np.float32, copy=False), w_out.astype(np.float32, copy=False)


def fold_littlebit_layer(main: Mapping[str, Any],
                         residual: Mapping[str, Any] | None = None,
                         bias: Any | None = None
                         ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fold main and optional residual paths using LittleBit's concatenation."""
    w_in_main, w_out_main = fold_factorized_path(main)
    if residual is not None:
        w_in_res, w_out_res = fold_factorized_path(residual)
        if w_in_res.shape[1] != w_in_main.shape[1] or w_out_res.shape[0] != w_out_main.shape[0]:
            raise ValueError("residual input/output dimensions do not match main path")
        w_in = np.concatenate((w_in_main, w_in_res), axis=0)
        w_out = np.concatenate((w_out_main, w_out_res), axis=1)
    else:
        w_in, w_out = w_in_main, w_out_main
    bias_vector = np.zeros(w_out.shape[0], dtype=np.float32)
    if bias is not None:
        bias_vector = _vector(bias, w_out.shape[0], "bias")
    return w_in, w_out, bias_vector


def factorized_forward(x: Any, paths: Sequence[Mapping[str, Any]],
                       bias: Any | None = None) -> np.ndarray:
    """Unfolded LittleBit reference forward, before scale folding."""
    activations = np.asarray(x, dtype=np.float32)
    if activations.ndim < 2:
        raise ValueError("input must have at least batch and feature dimensions")
    original_shape = activations.shape[:-1]
    flat = activations.reshape(-1, activations.shape[-1])
    output = None
    for path in paths:
        u = np.asarray(path["U"], dtype=np.float32)
        v = np.asarray(path["V"], dtype=np.float32)
        output_size, rank = u.shape
        if v.shape[0] != rank or v.shape[1] != flat.shape[1]:
            raise ValueError("input/U/V dimensions are incompatible")
        u1 = _vector(path["u1"], output_size, "u1")
        u2 = _vector(path["u2"], rank, "u2")
        v1 = _vector(path["v1"], rank, "v1")
        v2 = _vector(path["v2"], flat.shape[1], "v2")
        partial = ((flat * v2) @ v.T) * (v1 * u2)
        partial = (partial @ u.T) * u1
        output = partial if output is None else output + partial
    if output is None:
        raise ValueError("at least one factorized path is required")
    if bias is not None:
        output += _vector(bias, output.shape[1], "bias")
    return output.reshape(*original_shape, output.shape[-1])


def folded_forward(x: Any, w_in: Any, w_out: Any, bias: Any | None = None) -> np.ndarray:
    """Run the folded two-matmul representation."""
    activations = np.asarray(x, dtype=np.float32)
    result = (activations @ np.asarray(w_in, dtype=np.float32).T)
    result = result @ np.asarray(w_out, dtype=np.float32).T
    if bias is not None:
        result += np.asarray(bias, dtype=np.float32)
    return result


def reconstruct_dense_weight(w_in: Any, w_out: Any) -> np.ndarray:
    """Diagnostic only: materialize the dense effective matrix for parity tests."""
    return np.asarray(w_out, dtype=np.float32) @ np.asarray(w_in, dtype=np.float32)
