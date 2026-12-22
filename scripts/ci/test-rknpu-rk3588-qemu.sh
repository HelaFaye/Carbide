#!/usr/bin/env bash
# Build the pinned third-party RK3588 QEMU machine, run its self-contained
# PCIe/IOMMU/device regressions, and boot the exact patched OPi5+ Linux kernel
# and DTB with the candidate RKNPU module. This is not accelerator compute
# emulation: RK3588 NPU core registers are stubs and MI50 is not modeled.

set -euo pipefail

KERNEL_DIR="${1:?usage: test-rknpu-rk3588-qemu.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
DRIVER_DIR="${2:?usage: test-rknpu-rk3588-qemu.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
REPORT_DIR="${3:?usage: test-rknpu-rk3588-qemu.sh KERNEL_DIR DRIVER_DIR REPORT_DIR}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILD_LOG="$REPORT_DIR/build.log"

RKQEMU_REPOSITORY="https://github.com/petabyt/clanker-rkqemu.git"
RKQEMU_COMMIT="fd08bc046c7ec1871d2928fef91aa062cef8f326"
RKQEMU_QEMU_COMMIT="f9587d4045c67cd0d8d8bdcd5d0bb5b6b395b63c"
WORK_ROOT="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/carbide-rknpu-rk3588-qemu"
RKQEMU_DIR="$WORK_ROOT/clanker-rkqemu"
QEMU_BIN="$RKQEMU_DIR/build/qemu/qemu-system-aarch64"
DTB="$KERNEL_DIR/arch/arm64/boot/dts/rockchip/rk3588-orangepi-5-plus.dtb"
IMAGE="$KERNEL_DIR/arch/arm64/boot/Image"
INITRD_DIR="$REPORT_DIR/rk3588-initramfs"
INITRD="$REPORT_DIR/rk3588-rknpu-initramfs.cpio"
SERIAL_LOG="$REPORT_DIR/rk3588-kernel-serial.log"
QEMU_LOG="$REPORT_DIR/rk3588-kernel-qemu.log"

mkdir -p "$WORK_ROOT" "$REPORT_DIR" /tmp/opencode

for tool in git make ninja cpio python3 aarch64-linux-gnu-gcc sha256sum timeout; do
    command -v "$tool" >/dev/null 2>&1 || {
        printf 'Missing RK3588 QEMU validation tool: %s\n' "$tool" >&2
        exit 1
    }
done

printf 'RK3588 emulator source pin: %s\n' "$RKQEMU_COMMIT"
git clone --filter=blob:none --no-checkout "$RKQEMU_REPOSITORY" "$RKQEMU_DIR"
git -C "$RKQEMU_DIR" fetch --quiet --depth 1 origin "$RKQEMU_COMMIT"
git -C "$RKQEMU_DIR" checkout --quiet --detach FETCH_HEAD
actual_rkqemu="$(git -C "$RKQEMU_DIR" rev-parse HEAD)"
test "$actual_rkqemu" = "$RKQEMU_COMMIT"

git -C "$RKQEMU_DIR" submodule sync --recursive
git -C "$RKQEMU_DIR" submodule update --init --recursive --depth 1
actual_qemu="$(git -C "$RKQEMU_DIR/qemu" rev-parse HEAD)"
test "$actual_qemu" = "$RKQEMU_QEMU_COMMIT"

# Orange Pi 5 Plus enables UART9 at 0xFEBC0000 / GIC SPI 340 for onboard
# Bluetooth. The pinned rkqemu model maps only UART0 and UART2. Map UART9
# with the same existing DW-APB model for this CI guest boot only.
python3 - "$RKQEMU_DIR/src/rk3588.c" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
replacements = (
    (
        "#define RK3588_UART2_BASE           0xFEB50000ULL\n",
        "#define RK3588_UART2_BASE           0xFEB50000ULL\n"
        "#define RK3588_UART9_BASE           0xFEBC0000ULL\n",
    ),
    (
        "        { RK3588_UART2_BASE, 0, 333 }, /* firmware console (plat_get_uart_base) */\n",
        "        { RK3588_UART2_BASE, 0, 333 }, /* firmware console (plat_get_uart_base) */\n"
        "        { RK3588_UART9_BASE, -1, 340 }, /* Orange Pi 5 Plus UART9; no host chardev */\n",
    ),
    (
        "        Chardev *chr = serial_hd(uarts[i].serial_index);\n",
        "        Chardev *chr = uarts[i].serial_index >= 0\n"
        "                           ? serial_hd(uarts[i].serial_index) : NULL;\n",
    ),
    (
        # Direct -kernel boot loads no TF-A, so Linux's first PSCI SMC
        # (__invoke_psci_fn_smc, PSCI_VERSION) traps into empty EL3 vectors
        # and spins at PC 0x200. Let QEMU answer PSCI on the SMC conduit, as
        # its virt board does; arm_load_kernel() then boots Linux below EL3
        # and replaces the DTB /psci node with QEMU's own.
        "    rk3588_bootinfo.firmware_loaded = ms->firmware != NULL;\n",
        "    rk3588_bootinfo.firmware_loaded = ms->firmware != NULL;\n"
        "    if (ms->kernel_filename && !ms->firmware) {\n"
        "        rk3588_bootinfo.psci_conduit = QEMU_PSCI_CONDUIT_SMC;\n"
        "    }\n",
    ),
)
for old, new in replacements:
    if source.count(old) != 1:
        raise SystemExit(f"RKQEMU CI patch anchor mismatch: {old!r}")
    source = source.replace(old, new, 1)
path.write_text(source)
print("PASS: test-only Orange Pi 5 Plus UART9 mapping at 0xFEBC0000 / IRQ 340")
print("PASS: test-only QEMU PSCI SMC conduit for direct-kernel boot without TF-A")
PY
# The pinned PMU stub derives each power domain's repair status (0x8290)
# from that domain's own power bit only. Linux powers off the regulator-backed
# npu and vcodec domains at probe, then reads their sub-domains as still on;
# genpd rejects an on child under an off parent (-EINVAL), so the power
# controller and every dependent device, PCIe included, never probes.
# Test-only modelling assumption, not measured on RK3588 silicon: a gated
# parent gates its sub-domains (npu: nputop/npu1/npu2; vcodec: venc0/venc1/
# rkvdec0/rkvdec1).
python3 - "$RKQEMU_DIR/src/rk3588-stubs.c" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
old = "        return 0xffffffffu & ~(off0 | off1);\n"
new = (
    "        if (rk_pd_power[0] & 0x2) {\n"
    "            off0 |= 0x1c;    /* npu gates nputop/npu1/npu2 */\n"
    "        }\n"
    "        if (rk_pd_power[0] & 0x4) {\n"
    "            off0 |= 0x1e0;   /* vcodec gates venc0/venc1/rkvdec0/rkvdec1 */\n"
    "        }\n"
) + old
if source.count(old) != 1:
    raise SystemExit(f"RKQEMU PMU parent-gating patch anchor mismatch: {old!r}")
path.write_text(source.replace(old, new, 1))
print("PASS: test-only RK3588 PMU parent gating for npu and vcodec sub-domain repair status")
PY
git -C "$RKQEMU_DIR" diff --check
git -C "$RKQEMU_DIR" diff -- src/rk3588.c src/rk3588-stubs.c > "$REPORT_DIR/rk3588-ci-emulator.patch"
EMULATOR_PATCH_SHA="$(sha256sum "$REPORT_DIR/rk3588-ci-emulator.patch" | awk '{print $1}')"
printf 'RK3588 CI emulator patch (UART9, PSCI conduit, PMU parent gating) SHA-256: %s\n' "$EMULATOR_PATCH_SHA" | tee -a "$REPORT_DIR/emulator-pins.txt"
printf 'RK3588 QEMU machine commit: %s\n' "$actual_rkqemu"
printf 'QEMU submodule commit: %s\n' "$actual_qemu"

# The upstream repository's own CI uses this same build target and regression
# set. Apart from the labelled test-only patches above, do not modify the
# third-party checkout.
make -C "$RKQEMU_DIR" qemu
test -x "$QEMU_BIN"
MACHINE_LIST="$("$QEMU_BIN" -M help)"
grep --fixed-strings --quiet 'rk3588' <<<"$MACHINE_LIST"

QTEST_LOG="$REPORT_DIR/rk3588-qtest-regressions.log"
: > "$QTEST_LOG"
for test_name in \
    test-rk-boot-devices \
    test-rk-pcie-its \
    test-rk-pcie-config \
    test-rk-pcie-reset \
    test-rk-vdec-dma \
    test-rk3539-macphy \
    test-rk3539-otp \
    test-rk3588-wdt-routing \
    test-rk-dwc3-idle
do
    printf '\n=== %s ===\n' "$test_name" | tee -a "$QTEST_LOG"
    (cd "$RKQEMU_DIR" && python3 "scripts/$test_name.py") 2>&1 | tee -a "$QTEST_LOG"
done

# Exercise the emulator's explicit RK3588 NPU IOMMU apertures. These windows
# model DTE address, paging, stall, and force-reset state; they are not wired
# to an NPU compute engine or DMA requester.
python3 "$REPO_ROOT/scripts/ci/test-rknpu-iommu-qtest.py" \
    --qemu "$QEMU_BIN" 2>&1 | tee "$REPORT_DIR/rknpu-iommu-qtest.log"

# Build and boot the exact Armbian-patched Linux source and Orange Pi 5 Plus
# DTB. The machine model uses serial2/UART2 on ttyS2 and experimental PCIe
# with a VirtIO PCI endpoint to exercise host enumeration. The VirtIO endpoint
# is a bus test device, not an MI50 stand-in.
make -C "$KERNEL_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j2 Image dtbs 2>&1 | tee -a "$BUILD_LOG"
test -s "$IMAGE"
test -s "$DTB"

grep --fixed-strings --line-regexp --quiet 'CONFIG_SERIAL_8250=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_SERIAL_8250_CONSOLE=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_SERIAL_8250_DW=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_PCIE_ROCKCHIP_DW_HOST=y' "$KERNEL_DIR/.config"
grep --fixed-strings --line-regexp --quiet 'CONFIG_VIRTIO_PCI=y' "$KERNEL_DIR/.config"

rm -rf "$INITRD_DIR"
mkdir -p "$INITRD_DIR/proc" "$INITRD_DIR/sys" "$INITRD_DIR/dev"
cat > "$REPORT_DIR/rk3588-qemu-init.c" <<'EOF'
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <termios.h>
#include <unistd.h>

static int read_small_file(const char *path, char *buffer, size_t capacity)
{
    int fd = open(path, O_RDONLY);
    if (fd < 0)
        return -1;
    ssize_t n = read(fd, buffer, capacity - 1);
    int saved = errno;
    close(fd);
    errno = saved;
    if (n < 0)
        return -1;
    buffer[n] = '\0';
    return (int)n;
}

static int contains_compatible(const char *path, const char *wanted)
{
    char buffer[4096];
    int n = read_small_file(path, buffer, sizeof(buffer));
    if (n < 0)
        return 0;
    size_t wanted_len = strlen(wanted);
    for (int offset = 0; offset < n;) {
        size_t length = strnlen(buffer + offset, (size_t)n - (size_t)offset);
        if (length == wanted_len &&
            memcmp(buffer + offset, wanted, wanted_len) == 0)
            return 1;
        offset += (int)length + 1;
    }
    return 0;
}

static int count_npu_platform_devices(void)
{
    DIR *dir = opendir("/sys/bus/platform/devices");
    if (!dir)
        return -1;
    int count = 0;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL) {
        if (entry->d_name[0] == '.')
            continue;
        char path[PATH_MAX];
        snprintf(path, sizeof(path),
                 "/sys/bus/platform/devices/%s/of_node/compatible",
                 entry->d_name);
        count += contains_compatible(path, "rockchip,rk3588-rknn-core");
    }
    closedir(dir);
    return count;
}

static int count_rknpu_bound_devices(void)
{
    DIR *dir = opendir("/sys/bus/platform/devices");
    if (!dir)
        return -1;
    int count = 0;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL) {
        if (entry->d_name[0] == '.')
            continue;
        char compatible[PATH_MAX];
        snprintf(compatible, sizeof(compatible),
                 "/sys/bus/platform/devices/%s/of_node/compatible",
                 entry->d_name);
        if (!contains_compatible(compatible, "rockchip,rk3588-rknn-core"))
            continue;
        char driver[PATH_MAX];
        char target[PATH_MAX];
        snprintf(driver, sizeof(driver),
                 "/sys/bus/platform/devices/%s/driver", entry->d_name);
        ssize_t n = readlink(driver, target, sizeof(target) - 1);
        if (n > 0) {
            target[n] = '\0';
            if (strstr(target, "/RKNPU") != NULL)
                count++;
        }
    }
    closedir(dir);
    return count;
}

static unsigned long read_hex_file(const char *path)
{
    char buffer[64];
    if (read_small_file(path, buffer, sizeof(buffer)) < 0)
        return ULONG_MAX;
    return strtoul(buffer, NULL, 16);
}

static int count_pci_devices(unsigned long wanted_vendor,
                             unsigned long wanted_device)
{
    DIR *dir = opendir("/sys/bus/pci/devices");
    if (!dir)
        return -1;
    int count = 0;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL) {
        if (entry->d_name[0] == '.')
            continue;
        char path[PATH_MAX];
        snprintf(path, sizeof(path),
                 "/sys/bus/pci/devices/%s/vendor", entry->d_name);
        unsigned long vendor = read_hex_file(path);
        snprintf(path, sizeof(path),
                 "/sys/bus/pci/devices/%s/device", entry->d_name);
        unsigned long device = read_hex_file(path);
        if (vendor == wanted_vendor &&
            (wanted_device == ULONG_MAX || device == wanted_device))
            count++;
    }
    closedir(dir);
    return count;
}

/* Let queued console output (including FAIL lines) reach the UART before
 * init exits and the kernel panics. */
static void drain_console(void)
{
    tcdrain(STDOUT_FILENO);
    tcdrain(STDERR_FILENO);
}

static int fail(const char *message)
{
    dprintf(STDERR_FILENO, "FAIL: %s (errno=%d)\n", message, errno);
    return 1;
}

int main(void)
{
    atexit(drain_console);
    if (mount("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) < 0)
        return fail("mount proc");
    if (mount("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) < 0)
        return fail("mount sysfs");
    if (mount("devtmpfs", "/dev", "devtmpfs", MS_NOSUID, NULL) < 0 && errno != EBUSY)
        return fail("mount devtmpfs");

    long online_cpus = sysconf(_SC_NPROCESSORS_ONLN);
    if (online_cpus != 1) {
        dprintf(STDERR_FILENO,
                "FAIL: expected a single online CPU in the QEMU smoke guest, got %ld\n",
                online_cpus);
        return 1;
    }
    printf("RK3588_QEMU_ONLINE_CPUS=%ld\n", online_cpus);
    fflush(stdout);

    int npu_devices = count_npu_platform_devices();
    if (npu_devices != 3) {
        dprintf(STDERR_FILENO,
                "FAIL: expected 3 enabled RKNPU platform devices from Orange Pi 5 Plus DTB, got %d\n",
                npu_devices);
        return 1;
    }
    printf("RK3588_RKNPU_PLATFORM_DEVICES=%d\n", npu_devices);
    fflush(stdout);

    int fd = open("/rknpu.ko", O_RDONLY);
    if (fd < 0)
        return fail("open candidate rknpu.ko");
    if (syscall(SYS_finit_module, fd, "", 0) < 0) {
        close(fd);
        return fail("finit_module candidate rknpu");
    }
    close(fd);
    if (access("/sys/module/rknpu", F_OK) != 0)
        return fail("candidate RKNPU module missing from sysfs after insertion");

    sleep(1);
    int bound = count_rknpu_bound_devices();
    if (bound < 0 || bound > npu_devices)
        return fail("could not inspect RKNPU driver binding state");
    int mi50 = count_pci_devices(0x1002, 0x66a1);
    int virtio = count_pci_devices(0x1af4, ULONG_MAX);
    if (mi50 < 0 || virtio < 0)
        return fail("could not inspect PCI device inventory");
    if (mi50 != 0)
        return fail("RK3588 QEMU unexpectedly exposed an AMD MI50 PCI endpoint");
    if (virtio == 0)
        return fail("experimental PCIe host did not enumerate the VirtIO test endpoint");

    printf("RK3588_RKNPU_MODULE=loaded\n");
    printf("RK3588_RKNPU_BOUND_CORES=%d/%d\n", bound, npu_devices);
    printf("RK3588_VIRTIO_PCI_ENDPOINTS=%d\n", virtio);
    printf("RK3588_MI50_1002_66A1_ENDPOINTS=%d\n", mi50);
    puts("PASS: RK3588 Linux kernel/DTB boot, RKNPU module registration, and PCIe enumeration");
    puts("LIMIT: QEMU NPU core MMIO is stubbed; binding is not NPU compute or inference.");
    puts("LIMIT: No MI50 device, VRAM, AMDGPU/KFD driver, or HIP execution is emulated.");
    fflush(stdout);
    return 0;
}
EOF

aarch64-linux-gnu-gcc -static -Os -Wall -Wextra -Werror \
    "$REPORT_DIR/rk3588-qemu-init.c" -o "$INITRD_DIR/init"
cp "$DRIVER_DIR/rknpu.ko" "$INITRD_DIR/rknpu.ko"
(
    cd "$INITRD_DIR"
    find . -print0 | cpio --null -o --format=newc > "$INITRD"
)

python3 - "$QEMU_BIN" "$IMAGE" "$DTB" "$INITRD" "$REPORT_DIR" "$KERNEL_DIR/System.map" <<'PY'
import bisect
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

qemu, image, dtb, initrd, report, system_map = map(str, sys.argv[1:])
root = Path(report)
serial_log = root / "rk3588-kernel-serial.log"
qemu_log = root / "rk3588-kernel-qemu.log"
host_log = root / "rk3588-qemu-stderr.log"
monitor = root / "rk3588-qemu-monitor.sock"
for path in (serial_log, qemu_log, host_log, monitor):
    try:
        path.unlink()
    except FileNotFoundError:
        pass

# The RK3588 machine has a low-device aperture at 0xF0000000.
# Its generic direct-kernel DTB loader advertises one contiguous RAM range
# sized from -m, while the machine maps any RAM above that aperture at >=4 GiB.
# Keep this kernel/module smoke within the low contiguous bank so Linux cannot
# allocate page tables from the unbacked MMIO hole. This does not model the
# high-RAM remap or the physical 16 GiB board's complete memory topology.
guest_ram_mib = 3800
guest_ram_bytes = guest_ram_mib * 1024 * 1024
mmio_aperture_base = 0xF0000000
if guest_ram_bytes >= mmio_aperture_base:
    raise SystemExit("RK3588 direct-kernel guest RAM overlaps the device MMIO aperture")
memory_layout = {
    "qemu_ram_mib": guest_ram_mib,
    "qemu_ram_bytes": guest_ram_bytes,
    "ram_start": "0x00000000",
    "ram_end_exclusive": f"0x{guest_ram_bytes:08X}",
    "mmio_aperture_start": f"0x{mmio_aperture_base:08X}",
    "headroom_before_mmio_bytes": mmio_aperture_base - guest_ram_bytes,
    "linux_memory_topology": "single low contiguous RAM bank only",
    "high_rk3588_ram_remap_exposed_to_linux": False,
    "reason": "generic arm_load_dtb replaces root memory nodes with one contiguous range sized from ram_size",
}
(root / "rk3588-qemu-memory-layout.json").write_text(
    json.dumps(memory_layout, indent=2) + "\n", encoding="utf-8"
)

cmd = [
    qemu,
    "-M", "rk3588,pcie-experimental=on",
    "-m", f"{guest_ram_mib}M",
    "-smp", "1",
    "-display", "none",
    "-serial", f"file:{serial_log}",
    "-monitor", f"unix:{monitor},server,nowait",
    "-nic", "none",
    "-no-reboot",
    "-kernel", image,
    "-dtb", dtb,
    "-initrd", initrd,
    "-append",
    "console=ttyS2,1500000n8 earlycon=uart8250,mmio32,0xfeb50000,1500000n8 maxcpus=1 cpuidle.off=1 rdinit=/init panic=-1 loglevel=6",
    "-device", "virtio-gpu-pci,id=probe-gpu,bus=dw-pcie,addr=0.0",
    "-d", "guest_errors,unimp,invalid_mem",
    "-D", str(qemu_log),
]
(root / "rk3588-kernel-qemu-command.json").write_text(
    json.dumps(cmd, indent=2) + "\n", encoding="utf-8"
)

def evidence_tail():
    serial = serial_log.read_text(errors="replace") if serial_log.exists() else ""
    stderr = host_log.read_text(errors="replace") if host_log.exists() else ""
    guest = qemu_log.read_text(errors="replace") if qemu_log.exists() else ""
    return ("SERIAL:\n" + serial[-12000:] + "\nQEMU STDERR:\n" + stderr[-8000:] +
            "\nQEMU -d guest_errors,unimp,invalid_mem LOG (tail):\n" + guest[-8000:])


def monitor_commands(commands):
    """Run HMP commands on the live QEMU monitor and return their raw output."""
    out = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(10)
        sock.connect(str(monitor))
        buf = bytearray()
        while b"(qemu) " not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise OSError("QEMU monitor closed before greeting")
            buf.extend(chunk)
        for command in commands:
            sock.sendall(command.encode() + b"\n")
            buf = bytearray()
            while not buf.endswith(b"(qemu) "):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf.extend(chunk)
            out.append(f"(qemu) {command}\n" + buf.decode(errors="replace").replace("\r", ""))
    return "\n".join(out)


def kernel_symbol(address):
    """Map a kernel virtual address to symbol+offset using System.map."""
    try:
        entries = []
        for line in Path(system_map).read_text().splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] in "tTwW":
                entries.append((int(parts[0], 16), parts[2]))
    except (OSError, ValueError):
        return "System.map unavailable"
    entries.sort()
    index = bisect.bisect_right([entry[0] for entry in entries], address) - 1
    if index < 0:
        return "before the first text symbol"
    start, name = entries[index]
    return f"{name}+0x{address - start:x}"


def stall_diagnostics():
    """Capture where the stalled guest CPU is, without changing the boot configuration."""
    try:
        raw = monitor_commands(["info registers", "x /8i $pc"])
    except OSError as exc:
        return f"\nSTALL DIAGNOSTICS UNAVAILABLE: {exc}\n"
    lines = [raw]
    for name in ("PC", "X30", "ELR_EL1", "ELR_EL2", "ELR_EL3"):
        match = re.search(rf"\b{name}=([0-9a-fA-F]+)", raw)
        if match:
            value = int(match.group(1), 16)
            lines.append(f"{name}=0x{value:016x} -> {kernel_symbol(value)}")
    text = "\n".join(lines) + "\n"
    (root / "rk3588-qemu-stall-registers.txt").write_text(text, encoding="utf-8")
    return "\nSTALL DIAGNOSTICS (QEMU monitor at timeout):\n" + text

with host_log.open("wb") as stderr:
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=stderr)
    try:
        deadline = time.monotonic() + 300
        cpu_marker = b"RK3588_QEMU_ONLINE_CPUS=1"
        marker = b"PASS: RK3588 Linux kernel/DTB boot, RKNPU module registration, and PCIe enumeration"
        failure = b"FAIL:"
        while time.monotonic() < deadline:
            output = serial_log.read_bytes() if serial_log.exists() else b""
            if marker in output:
                if cpu_marker not in output:
                    raise SystemExit("guest passed without single-CPU evidence:\n" + evidence_tail())
                break
            if failure in output:
                raise SystemExit(evidence_tail())
            if proc.poll() is not None:
                raise SystemExit(
                    f"RK3588 QEMU exited early with status {proc.returncode}:\n" +
                    evidence_tail()
                )
            time.sleep(0.5)
        else:
            raise SystemExit("RK3588 QEMU guest did not reach the initramfs PASS marker:\n" +
                             evidence_tail() + stall_diagnostics())

        # Stop QEMU through its monitor after all guest evidence is written.
        # After the marker, init exits, Linux panics, panic=-1 requests an
        # immediate reset and -no-reboot turns that into a QEMU exit. QEMU can
        # therefore be gone (with its monitor socket) before we connect; that
        # exit is expected and is accepted only with status 0 below.
        quit_sent = False
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(10)
            for _ in range(100):
                if proc.poll() is not None:
                    break
                try:
                    sock.connect(str(monitor))
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    time.sleep(0.05)
            else:
                raise SystemExit("QEMU monitor socket did not become available:\n" +
                                 evidence_tail())
            if proc.poll() is None:
                greeting = bytearray()
                try:
                    while b"(qemu) " not in greeting:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                        greeting.extend(chunk)
                    if b"(qemu) " in greeting:
                        sock.sendall(b"quit\n")
                        quit_sent = True
                except (BrokenPipeError, ConnectionResetError):
                    pass
                if not quit_sent and proc.poll() is None:
                    time.sleep(1)
                    if proc.poll() is None:
                        raise SystemExit("QEMU monitor closed before greeting")

        status = proc.wait(timeout=15)
        if status != 0:
            raise SystemExit(f"RK3588 QEMU shutdown returned {status}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)

print("PASS: RK3588 QEMU guest reached the NPU/PCIe initramfs evidence marker")
PY

sha256sum "$IMAGE" "$DTB" "$INITRD" "$DRIVER_DIR/rknpu.ko" \
    "$QEMU_LOG" "$SERIAL_LOG" > "$REPORT_DIR/rk3588-qemu-artifact-sha256.txt"

python3 - "$REPORT_DIR" "$actual_rkqemu" "$actual_qemu" <<'PY'
import json
from pathlib import Path
import re
import sys

report = Path(sys.argv[1])
serial = (report / "rk3588-kernel-serial.log").read_text(errors="replace")
def number(pattern):
    match = re.search(pattern, serial)
    if not match:
        raise SystemExit(f"missing QEMU guest evidence: {pattern}")
    return int(match.group(1))

memory_layout = json.loads(
    (report / "rk3588-qemu-memory-layout.json").read_text(encoding="utf-8")
)

manifest = {
    "schema_version": 1,
    "memory_layout": memory_layout,
    "emulator": {
        "repository": "https://github.com/petabyt/clanker-rkqemu",
        "commit": sys.argv[2],
        "qemu_submodule_commit": sys.argv[3],
        "license_declaration": "No license declared by GitHub repository metadata; source used only for CI build/test and not redistributed."
    },
    "machine": "rk3588",
    "cpu_topology": {
        "qemu_vcpus": 1,
        "linux_maxcpus": 1,
        "cpuidle": "disabled (no TF-A/PSCI provider in direct-kernel QEMU boot)",
        "smp_qualification": False
    },
    "kernel": "pinned Armbian-patched Linux 6.18.66",
    "device_tree": "rk3588-orangepi-5-plus.dtb from the same pinned Linux source",
    "qemu_self_contained_regressions": [
        "boot-devices", "pcie-its", "pcie-config", "pcie-reset",
        "vdec-dma", "rk3539-macphy", "rk3539-otp", "rk3588-wdt-routing",
        "dwc3-idle", "rknpu-iommu-registers"
    ],
    "rknpu": {
        "enabled_platform_devices": number(r"RK3588_RKNPU_PLATFORM_DEVICES=(\d+)"),
        "module_loaded": "RK3588_RKNPU_MODULE=loaded" in serial,
        "bound_cores": number(r"RK3588_RKNPU_BOUND_CORES=(\d+)"),
        "total_cores": 3,
        "npu_compute_emulated": False,
        "dma_engine_connected_to_iommu_model": False
    },
    "pcie": {
        "virtio_test_endpoints": number(r"RK3588_VIRTIO_PCI_ENDPOINTS=(\d+)"),
        "mi50_1002_66a1_endpoints": number(r"RK3588_MI50_1002_66A1_ENDPOINTS=(\d+)")
    },
    "hardware_execution": False,
    "limitations": [
        "RK3588 QEMU's NPU core MMIO aperture is a register stub; only NPU DT enumeration, module registration/probe path and modeled IOMMU register state are exercised.",
        "The modeled NPU IOMMU DMA API is not connected to an NPU compute engine.",
        "The PCIe endpoint is VirtIO, not an AMD MI50; no MI50 VRAM, AMDGPU/KFD runtime or HIP dispatch is emulated.",
        "The guest is deliberately single-vCPU: the pinned RK3588 QEMU direct-kernel path has no TF-A/PSCI secondary-core provider and otherwise places its default SMP boot ROM at address 0, overlapping the primary kernel trampoline. This smoke test does not qualify SMP, PSCI, cpuidle or multicore scheduling."
    ]
}
(report / "rk3588-qemu-manifest.json").write_text(
    json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
)
print("PASS: wrote RK3588 QEMU evidence manifest")
PY

printf 'PASS: RK3588 QEMU machine, NPU IOMMU register paths, patched kernel boot and RKNPU module registration checks completed.\n'
