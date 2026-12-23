#!/usr/bin/env bash
# Build a pinned GPL RKNPU module against Linux v6.18 with the pinned
# Armbian RK3588-current kernel configuration.
#
# This is a cross-build/linkage check only. It never installs, loads, binds,
# unbinds, or executes the module. A full vmlinux build creates vmlinux.symvers
# for MODPOST symbol validation; the .ko is still not a hardware or
# Armbian-patched-kernel loadability test.

set -euo pipefail

KERNEL_COMMIT="7d0a66e4bb9081d75c82ec4957c50034cb0ea449"
ARMBIAN_COMMIT="db15c9ea657a9723dfb62d0c862d17a33987d12a"
DRIVER_COMMIT="a6bcdb120b8a21255c6520f0504a13a5d37b9045"
CONFIG_PATH="config/kernel/linux-rockchip64-current.config"
WORK_ROOT="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/carbide-rknpu-v618"
REPORT_DIR="${RKNPU_REPORT_DIR:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/carbide-rknpu-report}"

mkdir -p "$WORK_ROOT" "$REPORT_DIR"
KERNEL_DIR="$WORK_ROOT/linux"
DRIVER_DIR="$WORK_ROOT/rk3588-rknn-core"
BUILD_LOG="$REPORT_DIR/build.log"
CONFIG_FILE="$WORK_ROOT/armbian-linux-rockchip64-current.config"

for tool in git curl make aarch64-linux-gnu-gcc aarch64-linux-gnu-ld readelf modinfo sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || {
        printf 'Missing build tool: %s\n' "$tool" >&2
        exit 1
    }
done

printf 'Kernel source: %s\n' "$KERNEL_COMMIT"
printf 'Armbian config source: %s (%s)\n' "$ARMBIAN_COMMIT" "$CONFIG_PATH"
printf 'RKNPU driver source: %s\n' "$DRIVER_COMMIT"

git clone --quiet --depth 1 --branch v6.18 https://github.com/torvalds/linux.git "$KERNEL_DIR"
actual_kernel="$(git -C "$KERNEL_DIR" rev-parse HEAD)"
test "$actual_kernel" = "$KERNEL_COMMIT" || {
    printf 'Kernel pin mismatch: expected %s, got %s\n' "$KERNEL_COMMIT" "$actual_kernel" >&2
    exit 1
}

git clone --quiet --filter=blob:none --no-checkout https://github.com/lurenJBD/rk3588-rknn-core.git "$DRIVER_DIR"
git -C "$DRIVER_DIR" fetch --quiet --depth 1 origin "$DRIVER_COMMIT"
git -C "$DRIVER_DIR" checkout --quiet --detach FETCH_HEAD
actual_driver="$(git -C "$DRIVER_DIR" rev-parse HEAD)"
test "$actual_driver" = "$DRIVER_COMMIT" || {
    printf 'RKNPU driver pin mismatch: expected %s, got %s\n' "$DRIVER_COMMIT" "$actual_driver" >&2
    exit 1
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PATCH_RELATIVE_PATH="patches/rknpu/0001-memsync-allow-empty-in-range.patch"
PATCH_FILE="$REPO_ROOT/$PATCH_RELATIVE_PATH"
test -s "$PATCH_FILE"
PATCH_SHA256="$(sha256sum "$PATCH_FILE" | awk '{print $1}')"
git -C "$DRIVER_DIR" apply --check "$PATCH_FILE"
git -C "$DRIVER_DIR" apply "$PATCH_FILE"
git -C "$DRIVER_DIR" diff --check
printf 'Applied Carbide RKNPU patch %s (SHA-256 %s).\n' \
    "$PATCH_RELATIVE_PATH" "$PATCH_SHA256"

curl --fail --location --silent --show-error \
    "https://raw.githubusercontent.com/armbian/build/$ARMBIAN_COMMIT/$CONFIG_PATH" \
    --output "$CONFIG_FILE"
test -s "$CONFIG_FILE"

grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM=y' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL=y' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL_ROCKET=m' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_ROCKCHIP_IOMMU=y' "$CONFIG_FILE"

# Verify the exact v6.18 Orange Pi 5 Plus DT exposes the same NPU binding
# and that Rocket and the OOT driver are competing drivers for those nodes.
BOARD_DTS="$KERNEL_DIR/arch/arm64/boot/dts/rockchip/rk3588-orangepi-5-plus.dts"
OPI5_DTSI="$KERNEL_DIR/arch/arm64/boot/dts/rockchip/rk3588-orangepi-5.dtsi"
COMMON_DTSI="$KERNEL_DIR/arch/arm64/boot/dts/rockchip/rk3588-base.dtsi"
ROCKET_SOURCE="$KERNEL_DIR/drivers/accel/rocket/rocket_drv.c"
RKNPU_SOURCE="$DRIVER_DIR/src/rknpu_drv.c"

grep --fixed-strings --quiet '#include "rk3588-orangepi-5.dtsi"' "$BOARD_DTS"
test "$(grep -c --fixed-strings 'compatible = "rockchip,rk3588-rknn-core";' "$COMMON_DTSI")" -eq 3
test "$(grep -c --fixed-strings 'reg-names = "pc", "cna", "core";' "$COMMON_DTSI")" -eq 3
test "$(grep -c --fixed-strings 'clock-names = "aclk", "hclk", "npu", "pclk";' "$COMMON_DTSI")" -eq 3
test "$(grep -c --fixed-strings 'reset-names = "srst_a", "srst_h";' "$COMMON_DTSI")" -eq 3
grep --fixed-strings --quiet 'iommus = <&rknn_mmu_0>;' "$COMMON_DTSI"
grep --fixed-strings --quiet 'iommus = <&rknn_mmu_1>;' "$COMMON_DTSI"
grep --fixed-strings --quiet 'iommus = <&rknn_mmu_2>;' "$COMMON_DTSI"
for core in 0 1 2; do
    grep --fixed-strings --quiet "&rknn_core_${core} {" "$OPI5_DTSI"
    grep --fixed-strings --quiet "&rknn_mmu_${core} {" "$OPI5_DTSI"
done
grep --fixed-strings --quiet '"rockchip,rk3588-rknn-core"' "$ROCKET_SOURCE"
grep --fixed-strings --quiet '"rockchip,rk3588-rknn-core"' "$RKNPU_SOURCE"

cp "$CONFIG_FILE" "$KERNEL_DIR/.config"
"$KERNEL_DIR/scripts/config" --file "$KERNEL_DIR/.config" \
    --disable DEBUG_INFO_DWARF5 \
    --disable DEBUG_INFO_DWARF4 \
    --disable DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT \
    --disable DEBUG_INFO_BTF \
    --enable DEBUG_INFO_NONE
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig 2>&1 | tee "$BUILD_LOG"

grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL_ROCKET=m' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_ROCKCHIP_IOMMU=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DEBUG_INFO_NONE=y' "$KERNEL_DIR/.config"
if grep --extended-regexp --quiet '^CONFIG_DEBUG_INFO(_DWARF.*|_BTF)?=y$' "$KERNEL_DIR/.config"; then
    printf 'Unexpected debug-info option remained enabled.\n' >&2
    exit 1
fi

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 modules_prepare 2>&1 | tee -a "$BUILD_LOG"
printf 'Building vmlinux to generate the built-in kernel vmlinux.symvers export table.\n'
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 vmlinux 2>&1 | tee -a "$BUILD_LOG"
test -s "$KERNEL_DIR/vmlinux.symvers"
# External-module MODPOST reads Module.symvers. Supply the built-in
# exports generated by vmlinux. Exports from other loadable modules are
# not included; unresolved imports remain errors under normal MODPOST.
cp "$KERNEL_DIR/vmlinux.symvers" "$KERNEL_DIR/Module.symvers"
test -s "$KERNEL_DIR/Module.symvers"

printf 'Building external RKNPU module with default MODPOST error handling.\n'
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
    M="$DRIVER_DIR" -j2 modules 2>&1 | tee -a "$BUILD_LOG"

MODULE="$DRIVER_DIR/rknpu.ko"
test -s "$MODULE"
readelf -h "$MODULE" > "$REPORT_DIR/module-elf-header.txt"
grep --fixed-strings --quiet 'AArch64' "$REPORT_DIR/module-elf-header.txt"
modinfo "$MODULE" > "$REPORT_DIR/module-modinfo.txt"
grep --extended-regexp --quiet '^license:[[:space:]]+GPL v2$' "$REPORT_DIR/module-modinfo.txt"

MODPOST_WARNINGS="$(grep -c 'WARNING: modpost:' "$BUILD_LOG" || true)"
CONFIG_SHA256="$(sha256sum "$CONFIG_FILE" | awk '{print $1}')"
FINAL_CONFIG_SHA256="$(sha256sum "$KERNEL_DIR/.config" | awk '{print $1}')"
SYMVERS_SHA256="$(sha256sum "$KERNEL_DIR/Module.symvers" | awk '{print $1}')"
VMLINUX_SYMVERS_SHA256="$(sha256sum "$KERNEL_DIR/vmlinux.symvers" | awk '{print $1}')"
MODULE_SHA256="$(sha256sum "$MODULE" | awk '{print $1}')"

cat > "$REPORT_DIR/build-manifest.json" <<EOF
{
  "schema_version": 2,
  "purpose": "AArch64 external-module build checked against built-in vmlinux exports only; not a hardware/load test",
  "kernel": {
    "repository": "https://github.com/torvalds/linux",
    "ref": "v6.18",
    "commit": "$actual_kernel"
  },
  "armbian": {
    "repository": "https://github.com/armbian/build",
    "commit": "$ARMBIAN_COMMIT",
    "config_path": "$CONFIG_PATH",
    "source_config_sha256": "$CONFIG_SHA256",
    "effective_config_sha256": "$FINAL_CONFIG_SHA256"
  },
  "driver": {
    "repository": "https://github.com/lurenJBD/rk3588-rknn-core",
    "commit": "$actual_driver",
    "license": "GPL-2.0",
    "module_sha256": "$MODULE_SHA256"
  },
  "patches": [
    {
      "path": "$PATCH_RELATIVE_PATH",
      "sha256": "$PATCH_SHA256",
      "purpose": "allow valid zero-length MEM_SYNC no-ops while retaining strict nonempty range bounds"
    }
  ],
  "target": "aarch64",
  "kernel_config": {
    "CONFIG_DRM": "y",
    "CONFIG_DRM_ACCEL": "y",
    "CONFIG_DRM_ACCEL_ROCKET": "m",
    "CONFIG_ROCKCHIP_IOMMU": "y",
    "debug_info_disabled_for_ci_resource_limits": true
  },
  "modpost": {
    "warnings": $MODPOST_WARNINGS,
    "Module_symvers_available": true,
    "Module_symvers_sha256": "$SYMVERS_SHA256",
    "vmlinux_symvers_sha256": "$VMLINUX_SYMVERS_SHA256",
    "symbol_scope": "built-in vmlinux exports only; loadable-module exports excluded",
    "KBUILD_MODPOST_WARN": false
  },
  "device_tree_source_checks": {
    "orangepi_5_plus_includes_shared_dtsi": true,
    "three_core_nodes_and_iommu_handles_present": true,
    "rocket_and_rknpu_match_same_compatible": true
  },
  "hardware_execution": false,
  "module_loaded": false
}
EOF

cp "$KERNEL_DIR/.config" "$REPORT_DIR/effective-kernel.config"
cp "$KERNEL_DIR/Module.symvers" "$REPORT_DIR/Module.symvers"
cp "$KERNEL_DIR/vmlinux.symvers" "$REPORT_DIR/vmlinux.symvers"
printf 'PASS: built and MODPOST-validated AArch64 rknpu.ko against built-in vmlinux exports.\n'
printf 'Module SHA-256: %s\n' "$MODULE_SHA256"
printf 'MODPOST warnings: %s\n' "$MODPOST_WARNINGS"
printf 'Build report: %s\n' "$REPORT_DIR"
