#!/usr/bin/env bash
# Cross-compile a pinned GPL RKNPU driver against Linux v6.18 using the
# pinned Armbian RK3588-current kernel configuration.
#
# This is an API/ELF compile check only. It does not install, load, bind,
# unbind, or execute the driver. modules_prepare does not emit the complete
# kernel Module.symvers table, so MODPOST warnings are recorded and the
# resulting .ko is not treated as loadability evidence.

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

for tool in git curl make aarch64-linux-gnu-gcc aarch64-linux-gnu-ld readelf modinfo sha256sum python3; do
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

curl --fail --location --silent --show-error \
    "https://raw.githubusercontent.com/armbian/build/$ARMBIAN_COMMIT/$CONFIG_PATH" \
    --output "$CONFIG_FILE"
test -s "$CONFIG_FILE"

grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM=y' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL=y' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL_ROCKET=m' "$CONFIG_FILE"
grep --fixed-strings --line-regexp --quiet 'CONFIG_ROCKCHIP_IOMMU=y' "$CONFIG_FILE"

cp "$CONFIG_FILE" "$KERNEL_DIR/.config"
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL_ROCKET=m' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_ROCKCHIP_IOMMU=y' "$KERNEL_DIR/.config"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 modules_prepare

printf 'Building external module; MODPOST unresolved-symbol warnings are expected without full Module.symvers.\n'
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
    M="$DRIVER_DIR" KBUILD_MODPOST_WARN=1 -j2 modules 2>&1 | tee "$BUILD_LOG"

MODULE="$DRIVER_DIR/rknpu.ko"
test -s "$MODULE"
readelf -h "$MODULE" > "$REPORT_DIR/module-elf-header.txt"
grep --fixed-strings --quiet 'AArch64' "$REPORT_DIR/module-elf-header.txt"
modinfo "$MODULE" > "$REPORT_DIR/module-modinfo.txt"
grep --extended-regexp --quiet '^license:[[:space:]]+GPL v2$' "$REPORT_DIR/module-modinfo.txt"

MODPOST_WARNINGS="$(grep -c 'WARNING: modpost:' "$BUILD_LOG" || true)"
UNDEFINED_SYMBOLS="$(readelf -Ws "$MODULE" | awk '$7 == "UND" && $8 != "" { print $8 }' | sort -u | wc -l)"
CONFIG_SHA256="$(sha256sum "$CONFIG_FILE" | awk '{print $1}')"
MODULE_SHA256="$(sha256sum "$MODULE" | awk '{print $1}')"

cat > "$REPORT_DIR/build-manifest.json" <<EOF
{
  "schema_version": 1,
  "purpose": "cross-compile API/ELF smoke check only; not a loadability or hardware test",
  "kernel": {
    "repository": "https://github.com/torvalds/linux",
    "ref": "v6.18",
    "commit": "$actual_kernel"
  },
  "armbian": {
    "repository": "https://github.com/armbian/build",
    "commit": "$ARMBIAN_COMMIT",
    "config_path": "$CONFIG_PATH",
    "config_sha256": "$CONFIG_SHA256"
  },
  "driver": {
    "repository": "https://github.com/lurenJBD/rk3588-rknn-core",
    "commit": "$actual_driver",
    "license": "GPL-2.0",
    "module_sha256": "$MODULE_SHA256"
  },
  "target": "aarch64",
  "kernel_config": {
    "CONFIG_DRM": "y",
    "CONFIG_DRM_ACCEL": "y",
    "CONFIG_DRM_ACCEL_ROCKET": "m",
    "CONFIG_ROCKCHIP_IOMMU": "y"
  },
  "modpost": {
    "warnings": $MODPOST_WARNINGS,
    "undefined_symbols_in_module": $UNDEFINED_SYMBOLS,
    "complete_Module_symvers_available": false,
    "warning_policy": "KBUILD_MODPOST_WARN=1"
  },
  "hardware_execution": false,
  "module_loaded": false
}
EOF

cp "$BUILD_LOG" "$REPORT_DIR/build.log"
printf 'PASS: built AArch64 rknpu.ko from pinned GPL source.\n'
printf 'Module SHA-256: %s\n' "$MODULE_SHA256"
printf 'MODPOST warnings: %s; undefined ELF symbols: %s. This build is not loadability proof.\n' \
    "$MODPOST_WARNINGS" "$UNDEFINED_SYMBOLS"
printf 'Build report: %s\n' "$REPORT_DIR"
