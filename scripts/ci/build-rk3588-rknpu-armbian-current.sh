#!/usr/bin/env bash
# Apply the pinned Armbian Orange Pi 5 Plus current-kernel patch stack using
# Armbian's own patching engine, then build the pinned RKNPU candidate against
# that exact patched source, then smoke-test module init/exit in generic ARM64 QEMU.
# The module is never loaded on the host or on physical RK3588 hardware.

set -euo pipefail

ARMBIAN_COMMIT="db15c9ea657a9723dfb62d0c862d17a33987d12a"
KERNEL_COMMIT="2c7bb1d0212c23234a9f85123eb7a36eecc76776"
DRIVER_COMMIT="a6bcdb120b8a21255c6520f0504a13a5d37b9045"
PATCH_DIR_REL="patch/kernel/archive/rockchip64-6.18"
CONFIG_PATH="config/kernel/linux-rockchip64-current.config"
WORK_ROOT="$RUNNER_TEMP/carbide-rknpu-armbian-current"
REPORT_DIR="$RUNNER_TEMP/carbide-rknpu-armbian-report"
if [ -z "$RUNNER_TEMP" ]; then
    WORK_ROOT="/tmp/carbide-rknpu-armbian-current"
    REPORT_DIR="/tmp/carbide-rknpu-armbian-report"
fi

mkdir -p "$WORK_ROOT" "$REPORT_DIR"
ARMBIAN_DIR="$WORK_ROOT/armbian-build"
KERNEL_DIR="$WORK_ROOT/linux"
DRIVER_DIR="$WORK_ROOT/rk3588-rknn-core"
USERPATCHES_DIR="$WORK_ROOT/empty-userpatches"
VENV="$WORK_ROOT/venv"
PATCHER_LOG="$REPORT_DIR/armbian-patching.log"
BUILD_LOG="$REPORT_DIR/build.log"
CONFIG_FILE="$WORK_ROOT/linux-rockchip64-current.config"

for tool in git curl make patch python3 aarch64-linux-gnu-gcc aarch64-linux-gnu-ld readelf modinfo sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || {
        printf 'Missing build tool: %s\n' "$tool" >&2
        exit 1
    }
done

printf 'Armbian framework pin: %s\n' "$ARMBIAN_COMMIT"
printf 'Linux stable source pin: %s\n' "$KERNEL_COMMIT"
printf 'RKNPU driver pin: %s\n' "$DRIVER_COMMIT"
printf 'Armbian current patch directory: %s\n' "$PATCH_DIR_REL"

git clone --quiet --filter=blob:none --no-checkout https://github.com/armbian/build.git "$ARMBIAN_DIR"
git -C "$ARMBIAN_DIR" fetch --quiet --depth 1 origin "$ARMBIAN_COMMIT"
git -C "$ARMBIAN_DIR" sparse-checkout init --cone
git -C "$ARMBIAN_DIR" sparse-checkout set \
    "$PATCH_DIR_REL" \
    "config/kernel" \
    "config/sources/families" \
    "config/boards" \
    "lib/tools"
git -C "$ARMBIAN_DIR" checkout --quiet --detach FETCH_HEAD
actual_armbian="$(git -C "$ARMBIAN_DIR" rev-parse HEAD)"
test "$actual_armbian" = "$ARMBIAN_COMMIT"

PATCH_DIR="$ARMBIAN_DIR/$PATCH_DIR_REL"
test -d "$PATCH_DIR"
test -s "$PATCH_DIR/0000.patching_config.yaml"
test ! -e "$PATCH_DIR/series.conf"

# Re-derive the selected current-kernel family from the pinned framework.
grep --fixed-strings --quiet 'declare -g KERNEL_MAJOR_MINOR="6.18"' \
    "$ARMBIAN_DIR/config/sources/families/include/rockchip64_common.inc"
grep --fixed-strings --quiet 'declare -g LINUXFAMILY=rockchip64' \
    "$ARMBIAN_DIR/config/sources/families/include/rockchip64_common.inc"
grep --fixed-strings --quiet 'KERNEL_TARGET="current,edge,vendor"' \
    "$ARMBIAN_DIR/config/boards/orangepi5-plus.conf"

PATCH_COUNT="$(find "$PATCH_DIR" -maxdepth 1 -type f -name '*.patch' -size +0c | wc -l | tr -d ' ')"
test "$PATCH_COUNT" = "217"
find "$PATCH_DIR" -maxdepth 1 -type f -name '*.patch' -size +0c -print0 |
    sort -z |
    xargs -0 sha256sum > "$REPORT_DIR/armbian-patch-files.sha256"
PATCH_SET_SHA256="$(sha256sum "$REPORT_DIR/armbian-patch-files.sha256" | awk '{print $1}')"
PATCH_CONFIG_SHA256="$(sha256sum "$PATCH_DIR/0000.patching_config.yaml" | awk '{print $1}')"
find "$PATCH_DIR/dt" "$PATCH_DIR/overlay" -type f -print0 |
    sort -z |
    xargs -0 -r sha256sum > "$REPORT_DIR/armbian-bare-input-files.sha256"
BARE_INPUTS_SHA256="$(sha256sum "$REPORT_DIR/armbian-bare-input-files.sha256" | awk '{print $1}')"
printf 'Pinned Armbian patch files: %s; patch-list SHA-256: %s\n' \
    "$PATCH_COUNT" "$PATCH_SET_SHA256"

git clone --quiet --filter=blob:none --no-checkout https://github.com/gregkh/linux.git "$KERNEL_DIR"
git -C "$KERNEL_DIR" fetch --quiet --depth 1 origin "$KERNEL_COMMIT"
git -C "$KERNEL_DIR" checkout --quiet --detach FETCH_HEAD
actual_kernel="$(git -C "$KERNEL_DIR" rev-parse HEAD)"
test "$actual_kernel" = "$KERNEL_COMMIT"
grep --fixed-strings --line-regexp --quiet 'VERSION = 6' "$KERNEL_DIR/Makefile"
grep --fixed-strings --line-regexp --quiet 'PATCHLEVEL = 18' "$KERNEL_DIR/Makefile"
grep --fixed-strings --line-regexp --quiet 'SUBLEVEL = 66' "$KERNEL_DIR/Makefile"

git clone --quiet --filter=blob:none --no-checkout \
    https://github.com/lurenJBD/rk3588-rknn-core.git "$DRIVER_DIR"
git -C "$DRIVER_DIR" fetch --quiet --depth 1 origin "$DRIVER_COMMIT"
git -C "$DRIVER_DIR" checkout --quiet --detach FETCH_HEAD
actual_driver="$(git -C "$DRIVER_DIR" rev-parse HEAD)"
test "$actual_driver" = "$DRIVER_COMMIT"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PATCH_RELATIVE_PATH="patches/rknpu/0001-memsync-allow-empty-in-range.patch"
PATCH_FILE="$REPO_ROOT/$PATCH_RELATIVE_PATH"
test -s "$PATCH_FILE"
PATCH_SHA256="$(sha256sum "$PATCH_FILE" | awk '{print $1}')"
git -C "$DRIVER_DIR" apply --check "$PATCH_FILE"
git -C "$DRIVER_DIR" apply "$PATCH_FILE"
git -C "$DRIVER_DIR" diff --check

python3 -m venv "$VENV"
"$VENV/bin/pip" install --disable-pip-version-check --no-input \
    GitPython PyYAML Unidecode unidiff rich

mkdir -p "$USERPATCHES_DIR"

# The pinned Armbian CAN patch is already present in the selected stable
# Linux 6.18.66 base. Prove that the complete patch reverses cleanly before
# using Armbian's empty-user-patch override to suppress only this redundant
# patch. Never skip it merely because the patcher reports a reject.
CAN_PATCH_NAME="general-can-1-skb-make-echo-skb-freeing-safe-in-any-IRQ-contex.patch"
CAN_PATCH="$PATCH_DIR/$CAN_PATCH_NAME"
test -s "$CAN_PATCH"
git -C "$KERNEL_DIR" apply --reverse --check "$CAN_PATCH"
CAN_PATCH_SHA256="$(sha256sum "$CAN_PATCH" | awk '{print $1}')"
CAN_OVERRIDE_DIR="$USERPATCHES_DIR/kernel/archive/rockchip64-6.18"
mkdir -p "$CAN_OVERRIDE_DIR"
: > "$CAN_OVERRIDE_DIR/$CAN_PATCH_NAME"
test ! -s "$CAN_OVERRIDE_DIR/$CAN_PATCH_NAME"
printf 'Verified Armbian CAN patch already exists in pinned kernel; suppressed redundant patch via empty user override. SHA-256: %s\\n' "$CAN_PATCH_SHA256"
env \
    SRC="$ARMBIAN_DIR" \
    OUTPUT="$REPORT_DIR/armbian-patcher-output.txt" \
    PATCH_TYPE=kernel \
    PATCH_DIRS_TO_APPLY="archive/rockchip64-6.18" \
    USERPATCHES_PATH="$USERPATCHES_DIR" \
    BOARD=orangepi5-plus \
    COLUMNS=180 \
    COLORFGBG="" \
    LOG_DEBUG=no \
    APPLY_PATCHES=yes \
    PATCHES_TO_GIT=no \
    REWRITE_PATCHES=no \
    REWRITE_PATCHES_NEEDING_REBASE=no \
    SPLIT_PATCHES=no \
    GIT_WORK_DIR="$KERNEL_DIR" \
    BASE_GIT_REVISION="$KERNEL_COMMIT" \
    BRANCH_FOR_PATCHES=kernel-rockchip64-6.18 \
    ALLOW_RECREATE_EXISTING_FILES=yes \
    GIT_ARCHEOLOGY=no \
    FAST_ARCHEOLOGY=yes \
    LINUXFAMILY=rockchip64 \
    PARALLEL_PATCHES=no \
    PARALLEL_WORKERS=2 \
    MAINTAINER_NAME="Carbide CI" \
    MAINTAINER_EMAIL="ci@carbide.invalid" \
    EXTRA_PATCH_FILES_FIRST="" \
    EXTRA_PATCH_HASHES_FIRST="" \
    "$VENV/bin/python" "$ARMBIAN_DIR/lib/tools/patching.py" 2>&1 |
    tee "$PATCHER_LOG"

if grep --extended-regexp --quiet 'Failed to apply|Critical errors found|failed to apply|with fuzz| \(offset ' "$PATCHER_LOG"; then
    printf 'Armbian patcher reported a failed, fuzzed, or offset patch.\n' >&2
    exit 1
fi

cp "$ARMBIAN_DIR/$CONFIG_PATH" "$CONFIG_FILE"
test -s "$CONFIG_FILE"
cp "$CONFIG_FILE" "$KERNEL_DIR/.config"
"$KERNEL_DIR/scripts/config" --file "$KERNEL_DIR/.config" \
    --disable DEBUG_INFO_DWARF5 \
    --disable DEBUG_INFO_DWARF4 \
    --disable DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT \
    --disable DEBUG_INFO_BTF \
    --enable DEBUG_INFO_NONE

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig 2>&1 |
    tee "$BUILD_LOG"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DRM_ACCEL_ROCKET=m' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_ROCKCHIP_IOMMU=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DEBUG_INFO_NONE=y' "$KERNEL_DIR/.config"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 modules_prepare 2>&1 |
    tee -a "$BUILD_LOG"
printf 'Building patched Linux 6.18.66 vmlinux and built-in symbol table.\n'
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 vmlinux 2>&1 |
    tee -a "$BUILD_LOG"
test -s "$KERNEL_DIR/vmlinux.symvers"
cp "$KERNEL_DIR/vmlinux.symvers" "$KERNEL_DIR/Module.symvers"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
    M="$DRIVER_DIR" -j2 modules 2>&1 | tee -a "$BUILD_LOG"

bash "$REPO_ROOT/scripts/ci/test-rknpu-qemu-module.sh" \
    "$KERNEL_DIR" "$DRIVER_DIR" "$REPORT_DIR"

bash "$REPO_ROOT/scripts/ci/test-rknpu-rk3588-qemu.sh" \
    "$KERNEL_DIR" "$DRIVER_DIR" "$REPORT_DIR"

MODULE="$DRIVER_DIR/rknpu.ko"
test -s "$MODULE"
readelf -h "$MODULE" > "$REPORT_DIR/module-elf-header.txt"
grep --fixed-strings --quiet 'AArch64' "$REPORT_DIR/module-elf-header.txt"
modinfo "$MODULE" > "$REPORT_DIR/module-modinfo.txt"
grep --extended-regexp --quiet '^license:[[:space:]]+GPL v2$' "$REPORT_DIR/module-modinfo.txt"

CONFIG_SHA256="$(sha256sum "$CONFIG_FILE" | awk '{print $1}')"
FINAL_CONFIG_SHA256="$(sha256sum "$KERNEL_DIR/.config" | awk '{print $1}')"
PATCHER_OUTPUT_SHA256="$(sha256sum "$PATCHER_LOG" | awk '{print $1}')"
VMLINUX_SYMVERS_SHA256="$(sha256sum "$KERNEL_DIR/vmlinux.symvers" | awk '{print $1}')"
MODULE_SHA256="$(sha256sum "$MODULE" | awk '{print $1}')"
QEMU_COMMAND_SHA256="$(sha256sum "$REPORT_DIR/qemu-command.txt" | awk '{print $1}')"
RK3588_QEMU_MANIFEST_SHA256="$(sha256sum "$REPORT_DIR/rk3588-qemu-manifest.json" | awk '{print $1}')"
MODPOST_WARNINGS="$(grep -c 'WARNING: modpost:' "$BUILD_LOG" || true)"

cat > "$REPORT_DIR/build-manifest.json" <<EOF
{
  "schema_version": 1,
  "purpose": "External RKNPU module built against pinned Armbian current-kernel patch stack, inserted/unloaded in generic ARM64 QEMU virt, then exercised through the pinned RK3588 QEMU machine; no physical hardware execution",
  "armbian": {
    "repository": "https://github.com/armbian/build",
    "commit": "$actual_armbian",
    "kernel_patch_dir": "$PATCH_DIR_REL",
    "kernel_patch_file_count": $PATCH_COUNT,
    "kernel_patch_manifest_sha256": "$PATCH_SET_SHA256",
    "kernel_patching_config_sha256": "$PATCH_CONFIG_SHA256",
    "kernel_bare_dt_overlay_manifest_sha256": "$BARE_INPUTS_SHA256",
    "patcher_log_sha256": "$PATCHER_OUTPUT_SHA256",
    "already_applied_patch": "general-can-1-skb-make-echo-skb-freeing-safe-in-any-IRQ-contex.patch",
    "already_applied_patch_sha256": "$CAN_PATCH_SHA256",
    "already_applied_patch_reverse_check": "passed",
    "kernel_config_path": "$CONFIG_PATH",
    "source_config_sha256": "$CONFIG_SHA256",
    "effective_config_sha256": "$FINAL_CONFIG_SHA256"
  },
  "kernel": {
    "repository": "https://github.com/gregkh/linux",
    "commit": "$actual_kernel",
    "version": "6.18.66"
  },
  "driver": {
    "repository": "https://github.com/lurenJBD/rk3588-rknn-core",
    "commit": "$actual_driver",
    "license": "GPL-2.0",
    "module_sha256": "$MODULE_SHA256"
  },
  "carbide_patch": {
    "path": "$PATCH_RELATIVE_PATH",
    "sha256": "$PATCH_SHA256"
  },
  "modpost": {
    "warnings": $MODPOST_WARNINGS,
    "symbol_scope": "built-in vmlinux exports only; loadable-module exports excluded",
    "vmlinux_symvers_sha256": "$VMLINUX_SYMVERS_SHA256",
    "KBUILD_MODPOST_WARN": false
  },
  "target": "aarch64",
  "hardware_execution": false,
  "module_loaded_on_host": false,
  "module_loaded_in_qemu": true,
  "qemu_smoke": {
    "machine": "virt",
    "command_file": "qemu-command.txt",
    "command_sha256": "$QEMU_COMMAND_SHA256",
    "module_inserted": true,
    "module_unloaded": true,
    "network_devices": false,
    "implicit_default_network_disabled": true,
    "rk3588_npu_emulated": false
  },
  "rk3588_qemu_validation": {
    "manifest": "rk3588-qemu-manifest.json",
    "manifest_sha256": "$RK3588_QEMU_MANIFEST_SHA256",
    "kernel_dtb_boot": true,
    "npu_iommu_register_qtest": true,
    "mi50_pci_endpoint_present": false,
    "npu_compute_emulated": false,
    "hip_execution": false
  }
}
EOF

cp "$KERNEL_DIR/.config" "$REPORT_DIR/effective-kernel.config"
cp "$KERNEL_DIR/vmlinux.symvers" "$REPORT_DIR/vmlinux.symvers"
printf 'PASS: RKNPU module built with MODPOST against patched Armbian rockchip64-6.18 source.\n'
printf 'Module SHA-256: %s\n' "$MODULE_SHA256"
printf 'MODPOST warnings: %s\n' "$MODPOST_WARNINGS"
printf 'Armbian patch-set SHA-256: %s\n' "$PATCH_SET_SHA256"
printf 'Build report: %s\n' "$REPORT_DIR"
