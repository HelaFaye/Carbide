import unittest
import numpy as np
from littlebit_linear import (
    factorized_forward, folded_forward, fold_littlebit_layer,
    pack_binary_matrix, reconstruct_dense_weight, unpack_binary_matrix,
)


def make_path(seed, input_size=35, rank=9, output_size=7):
    rng = np.random.default_rng(seed)
    return {
        "U": rng.choice(np.array([-1, 1], dtype=np.int8), size=(output_size, rank)),
        "V": rng.choice(np.array([-1, 1], dtype=np.int8), size=(rank, input_size)),
        "u1": rng.normal(size=(1, output_size)).astype(np.float32),
        "u2": rng.normal(size=(1, rank)).astype(np.float32),
        "v1": rng.normal(size=(1, rank)).astype(np.float32),
        "v2": rng.normal(size=(1, input_size)).astype(np.float32),
    }


class LittleBitLinearTests(unittest.TestCase):
    def test_binary_pack_round_trip_across_word_boundary(self):
        rng = np.random.default_rng(20261216)
        matrix = rng.choice(np.array([-1, 1], dtype=np.int8), size=(5, 67))
        decoded = unpack_binary_matrix(pack_binary_matrix(matrix), matrix.shape)
        np.testing.assert_array_equal(decoded, matrix.astype(np.float32))

    def test_folded_main_and_residual_match_unfolded_and_dense(self):
        main, residual = make_path(1), make_path(2)
        x = np.random.default_rng(3).normal(size=(4, 2, 35)).astype(np.float32)
        bias = np.random.default_rng(4).normal(size=(7,)).astype(np.float32)
        w_in, w_out, folded_bias = fold_littlebit_layer(main, residual, bias)
        unfolded = factorized_forward(x, [main, residual], bias)
        folded = folded_forward(x, w_in, w_out, folded_bias)
        dense = x @ reconstruct_dense_weight(w_in, w_out).T + folded_bias
        np.testing.assert_allclose(folded, unfolded, rtol=2e-5, atol=2e-5)
        np.testing.assert_allclose(folded, dense, rtol=2e-5, atol=2e-5)
        self.assertEqual(w_in.shape, (18, 35))
        self.assertEqual(w_out.shape, (7, 18))

    def test_main_only_path(self):
        main = make_path(11, input_size=16, rank=8, output_size=5)
        x = np.random.default_rng(12).normal(size=(3, 16)).astype(np.float32)
        w_in, w_out, bias = fold_littlebit_layer(main)
        np.testing.assert_allclose(folded_forward(x, w_in, w_out, bias),
                                   factorized_forward(x, [main]), rtol=2e-5, atol=2e-5)

    def test_invalid_packed_shape_is_rejected(self):
        with self.assertRaises(ValueError):
            unpack_binary_matrix(np.zeros((2, 1), dtype=np.int32), (2, 33))

    def test_non_binary_factor_is_rejected(self):
        path = make_path(21)
        path["U"] = path["U"].astype(np.float32)
        path["U"][0, 0] = 0.0
        with self.assertRaises(ValueError):
            fold_littlebit_layer(path)


if __name__ == "__main__":
    unittest.main()
