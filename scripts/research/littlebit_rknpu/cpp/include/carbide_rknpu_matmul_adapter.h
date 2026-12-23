#ifndef CARBIDE_RKNPU_MATMUL_ADAPTER_H
#define CARBIDE_RKNPU_MATMUL_ADAPTER_H
/* Carbide-owned ABI. No Rockchip SDK declarations are included or reproduced. */
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define CARBIDE_RKNPU_ADAPTER_ABI_VERSION 1u
#define CARBIDE_RKNPU_ADAPTER_FLAG_RKNN_RUNTIME (1u << 0)
#define CARBIDE_RKNPU_ADAPTER_FLAG_MATMUL_API (1u << 1)
#define CARBIDE_RKNPU_ADAPTER_FLAG_RK3588 (1u << 2)
#define CARBIDE_RKNPU_ADAPTER_FLAG_NPU_BACKEND (1u << 3)
#define CARBIDE_RKNPU_ADAPTER_FLAG_HOST_MOCK (1u << 31)
#define CARBIDE_RKNPU_LAYOUT_NORMAL_ROW_MAJOR 0u
#define CARBIDE_RKNPU_QUANT_PER_LAYER_SYMMETRIC 0u
#define CARBIDE_RKNPU_OUTPUT_INT32_ACCUMULATOR 0u
typedef struct carbide_rknpu_adapter_info_v1 {
  uint32_t struct_size, abi_version, flags;
  char adapter_name[64], runtime_version[64], target_platform[64], device_identity[64];
} carbide_rknpu_adapter_info_v1;
typedef struct carbide_rknpu_matmul_i8_i8_i32_v1 {
  uint32_t struct_size, abi_version, m, k, n, layout, quantization, output_type;
  float a_scale, b_scale, c_scale;
  int32_t a_zero_point, b_zero_point, c_zero_point;
} carbide_rknpu_matmul_i8_i8_i32_v1;
int32_t carbide_rknpu_adapter_query_v1(carbide_rknpu_adapter_info_v1 *info);
/*
 * C[M,N] = A[M,K] x B[K,N], signed INT8 inputs and INT32 accumulators.
 * Normal row-major layout, symmetric per-layer quantization, all zero points 0.
 * Bridge owns vendor context, qparams, buffer allocation/binding, synchronization
 * and release. C is row-major. Raw C is the exact INT8 dot product; scales define
 * C_real = C_int32 * a_scale * b_scale.
 */
int32_t carbide_rknpu_adapter_matmul_i8_i8_i32_v1(
    const carbide_rknpu_matmul_i8_i8_i32_v1 *config,
    const int8_t *a, const int8_t *b, int32_t *c);
const char *carbide_rknpu_adapter_last_error_v1(void);
#ifdef __cplusplus
}
#endif
#endif
