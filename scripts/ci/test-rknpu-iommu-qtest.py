#!/usr/bin/env python3
"""Exercise all four RK3588 NPU IOMMU register windows in rkqemu qtest.

This tests the emulator's paging/stall/reset register model only. The QEMU
model does not connect the NPU core stubs to an accelerator DMA engine.
"""
import argparse
import os
import signal
import subprocess


NPU_IOMMU_WINDOWS = (
    ("NPU0-MMU0", 0xFDAB9000),
    ("NPU0-MMU1", 0xFDABA000),
    ("NPU1-MMU", 0xFDACA000),
    ("NPU2-MMU", 0xFDADA000),
)
STATUS_IDLE = 1 << 3
STATUS_REPLAY_EMPTY = 1 << 4
STATUS_STALL_NOT_ACTIVE = 1 << 31
STATUS_RESET = STATUS_IDLE | STATUS_REPLAY_EMPTY | STATUS_STALL_NOT_ACTIVE


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qemu", required=True)
    args = parser.parse_args()

    proc = subprocess.Popen(
        [args.qemu, "-M", "rk3588", "-S", "-display", "none",
         "-serial", "none", "-monitor", "none", "-qtest", "stdio",
         "-qtest-log", "/dev/null"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )

    def qtest(command):
        proc.stdin.write(command + "\n")
        proc.stdin.flush()
        reply = proc.stdout.readline().strip()
        while reply.startswith("IRQ "):
            reply = proc.stdout.readline().strip()
        if not reply.startswith("OK"):
            raise RuntimeError(f"qtest {command!r}: {reply!r}")
        value = reply[2:].strip()
        return int(value, 16) if value else None

    def read(address):
        return qtest(f"readl {address:#x}")

    def write(address, value):
        qtest(f"writel {address:#x} {value:#x}")

    try:
        for label, base in NPU_IOMMU_WINDOWS:
            write(base, 0x01000000)
            assert read(base) == 0x01000000, f"{label}: DTE_ADDR readback"

            status = read(base + 4)
            assert status == STATUS_RESET, f"{label}: reset status {status:#x}"

            write(base + 8, 0)  # ENABLE_PAGING
            status = read(base + 4)
            assert status & 1, f"{label}: paging did not enable"

            write(base + 8, 2)  # ENABLE_STALL
            status = read(base + 4)
            assert status & (1 << 2), f"{label}: stall did not enable"
            assert not status & STATUS_STALL_NOT_ACTIVE, f"{label}: stall status"

            write(base + 8, 3)  # DISABLE_STALL
            status = read(base + 4)
            assert status & STATUS_STALL_NOT_ACTIVE, f"{label}: stall did not clear"
            assert status & 1, f"{label}: paging unexpectedly cleared"

            write(base + 8, 6)  # FORCE_RESET
            assert read(base) == 0, f"{label}: reset did not clear DTE_ADDR"
            assert read(base + 4) == STATUS_RESET, f"{label}: reset status"

            print(f"PASS: {label} paging/stall/force-reset register protocol")

        print("PASS: all four RK3588 NPU IOMMU windows exercised")

        # Orange Pi 5 Plus enables UART9 for onboard Bluetooth. The QEMU CI
        # build maps it at the board's real base/IRQ using the DW-APB model.
        uart9 = 0xFEBC0000
        write(uart9 + 0x1C, 0x5A)  # DW UART scratch register
        assert read(uart9 + 0x1C) == 0x5A, "UART9 scratch-register mapping"
        write(uart9 + 0xB4, 0)    # Linux dw8250_setup_port accesses this offset
        assert read(uart9 + 0xB4) == 0, "UART9 0xB4 register access"
        print("PASS: Orange Pi 5 Plus UART9 MMIO mapping and dw8250 probe offset")
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
