#!/usr/bin/env bash
# Boot the exact patched ARM64 kernel under QEMU virt, then load and unload
# the external RKNPU module. QEMU has no RK3588 NPU, so this validates only
# module init/exit and kernel ABI on a generic ARM64 virtual machine.

set -euo pipefail

KERNEL_DIR="${1:?usage: test-rknpu-qemu-module.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
DRIVER_DIR="${2:?usage: test-rknpu-qemu-module.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
REPORT_DIR="${3:?usage: test-rknpu-qemu-module.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
BUILD_LOG="$REPORT_DIR/build.log"
INITRD_DIR="$REPORT_DIR/qemu-initramfs"
INITRD="$REPORT_DIR/rknpu-qemu-initramfs.cpio"
QEMU_LOG="$REPORT_DIR/rknpu-qemu-smoke.log"

for tool in make cpio qemu-system-aarch64 aarch64-linux-gnu-gcc timeout; do
    command -v "$tool" >/dev/null 2>&1 || {
        printf 'Missing QEMU smoke-test tool: %s\n' "$tool" >&2
        exit 1
    }
done

# Add only the generic ARM64 virt-console and initramfs facilities needed by
# QEMU. The same final config is used for vmlinux, Image and rknpu.ko.
"$KERNEL_DIR/scripts/config" --file "$KERNEL_DIR/.config" \
    --enable BLK_DEV_INITRD \
    --enable DEVTMPFS \
    --enable DEVTMPFS_MOUNT \
    --enable PROC_FS \
    --enable SYSFS \
    --enable SERIAL_AMBA_PL011 \
    --enable SERIAL_AMBA_PL011_CONSOLE \
    --enable MODULES \
    --enable MODULE_UNLOAD

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig 2>&1 |
    tee -a "$BUILD_LOG"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 modules_prepare 2>&1 |
    tee -a "$BUILD_LOG"
grep --fixed-strings --line-regexp --quiet 'CONFIG_BLK_DEV_INITRD=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DEVTMPFS=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_DEVTMPFS_MOUNT=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_SERIAL_AMBA_PL011=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_SERIAL_AMBA_PL011_CONSOLE=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_MODULES=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_MODULE_UNLOAD=y' "$KERNEL_DIR/.config"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 vmlinux 2>&1 |
    tee -a "$BUILD_LOG"
test -s "$KERNEL_DIR/vmlinux.symvers"
cp "$KERNEL_DIR/vmlinux.symvers" "$KERNEL_DIR/Module.symvers"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
    M="$DRIVER_DIR" -j2 modules 2>&1 | tee -a "$BUILD_LOG"
test -s "$DRIVER_DIR/rknpu.ko"

make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 Image 2>&1 |
    tee -a "$BUILD_LOG"
test -s "$KERNEL_DIR/arch/arm64/boot/Image"

rm -rf "$INITRD_DIR"
mkdir -p "$INITRD_DIR/proc" "$INITRD_DIR/sys" "$INITRD_DIR/dev"
cat > "$REPORT_DIR/qemu-init.c" <<'EOF'
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <unistd.h>

static int fail(const char *what)
{
    dprintf(STDERR_FILENO, "FAIL: %s (errno=%d)\n", what, errno);
    reboot(LINUX_REBOOT_CMD_POWER_OFF);
    return 1;
}

int main(void)
{
    if (mount("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) < 0)
        return fail("mount proc");
    if (mount("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) < 0)
        return fail("mount sysfs");

    int fd = open("/rknpu.ko", O_RDONLY);
    if (fd < 0)
        return fail("open rknpu.ko");
    if (syscall(SYS_finit_module, fd, "", 0) < 0) {
        close(fd);
        return fail("finit_module rknpu");
    }
    close(fd);

    if (access("/sys/module/rknpu", F_OK) != 0)
        return fail("module missing from sysfs after insertion");
    puts("PASS: RKNPU module inserted and registered on ARM64 QEMU virt (no NPU device present)");
    fflush(stdout);

    if (syscall(SYS_delete_module, "rknpu", O_NONBLOCK) < 0)
        return fail("delete_module rknpu");
    if (access("/sys/module/rknpu", F_OK) == 0 || errno != ENOENT)
        return fail("module remains in sysfs after removal");
    puts("PASS: RKNPU module unloaded cleanly");
    fflush(stdout);

    reboot(LINUX_REBOOT_CMD_POWER_OFF);
    return 0;
}
EOF

aarch64-linux-gnu-gcc -static -Os -Wall -Wextra -Werror \
    "$REPORT_DIR/qemu-init.c" -o "$INITRD_DIR/init"
cp "$DRIVER_DIR/rknpu.ko" "$INITRD_DIR/rknpu.ko"
(
    cd "$INITRD_DIR"
    find . -print0 | cpio --null -o --format=newc > "$INITRD"
)

qemu-system-aarch64 --version > "$REPORT_DIR/qemu-version.txt"

# This initramfs test uses only a serial console. QEMU normally creates a
# default user-mode network device when no network option is specified; that
# virtio NIC requests efi-virtio.rom on some runner images. Do not add a NIC
# or introduce an unrelated firmware-ROM dependency to this offline test.
QEMU_ARGS=(
    -machine virt
    -cpu max
    -m 2048
    -smp 2
    -nic none
    -nographic
    -monitor none
    -no-reboot
    -kernel "$KERNEL_DIR/arch/arm64/boot/Image"
    -initrd "$INITRD"
    -append "console=ttyAMA0,115200 earlycon=pl011,0x9000000 rdinit=/init panic=-1 loglevel=6"
)
printf '%q ' qemu-system-aarch64 "${QEMU_ARGS[@]}" > "$REPORT_DIR/qemu-command.txt"
printf '\\n' >> "$REPORT_DIR/qemu-command.txt"
set +e
timeout --signal=TERM 90s qemu-system-aarch64 "${QEMU_ARGS[@]}" > "$QEMU_LOG" 2>&1
qemu_status=$?
set -e
if [ "$qemu_status" -ne 0 ]; then
    cat "$QEMU_LOG" >&2
    printf 'QEMU exited with status %s.\n' "$qemu_status" >&2
    exit 1
fi
grep --fixed-strings --quiet 'PASS: RKNPU module inserted and registered on ARM64 QEMU virt' "$QEMU_LOG"
grep --fixed-strings --quiet 'PASS: RKNPU module unloaded cleanly' "$QEMU_LOG"

cp "$KERNEL_DIR/arch/arm64/boot/Image" "$REPORT_DIR/qemu-arm64-Image"
cp "$DRIVER_DIR/rknpu.ko" "$REPORT_DIR/qemu-rknpu.ko"
sha256sum "$REPORT_DIR/qemu-arm64-Image" "$REPORT_DIR/qemu-rknpu.ko" \
    "$INITRD" > "$REPORT_DIR/qemu-artifact-sha256.txt"
printf 'PASS: QEMU ARM64 module insertion/removal smoke test completed. No RK3588 NPU was emulated.\n'
