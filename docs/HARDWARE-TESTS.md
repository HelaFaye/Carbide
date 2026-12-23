# On-hardware tests: quick reference

Run these after each image build and flash, on the Orange Pi 5 Plus (RK3588)
with the MI50 attached. Run them in the order below, and stop at the first
failure: later steps depend on earlier ones. Keep every log file. This page
lists the commands only; the linked docs explain them.

None of these steps flashes firmware. Step 0b alone loads a module and adds a
reversible modprobe blacklist file; the other steps do not load or unload
modules or change persistent settings. Steps 1–3 and 5 are read-only. Step 4 and the MI50
parity and benchmark steps run work on the device.

| # | Test | Command | Pass looks like | Where it came from |
|---|------|---------|-----------------|--------------------|
| 0 | Record the image | see below | file saved | — |
| 0b | Select the NPU driver (test-only) | see below | `rknpu` owns the cores; Rocket not loaded | `docs/NPU-REVIEW.md` |
| 1 | All read-only checks | `sudo ./check` | `RESULT: PASS` | README, issue #4 work |
| 2 | NPU strict driver owner | `python3 scripts/probe-rk3588-npu.py --require-driver-owner rknpu --expect-device-count 3` | exit 0 | `docs/NPU-REVIEW.md` |
| 3 | PMU power-domain state | see below | no genpd errors for NPU/vcodec domains | Carbide QEMU PMU model |
| 4 | RKNPU MEM_SYNC | `sudo ./test memsync` | `edge cases: PASS` and `RESULT: PASS` | issue #4 |
| 5 | MI50 | `sudo ./check mi50` (part of step 1) | no `[FAIL]` | `platform/mi50-arm` |
| 6 | MI50 numerics | `gpu-parity.sh -b ROCm0` (see below) | exit 0 | `platform/mi50-arm` |

## 0. Setup and image identity

```bash
git clone -b pin/mi50-arm-448b0c8-20261222 https://github.com/HelaFaye/Carbide.git   # until merged into main
cd Carbide
git submodule update --init platform/mi50-arm
sudo mount -t debugfs none /sys/kernel/debug 2>/dev/null   # step 1 diagnostics and step 3 read debugfs
{ date -u; uname -a; cat /etc/os-release; git rev-parse HEAD; modinfo rknpu 2>&1 | head -5; } \
  | tee "carbide-image-$(date -u +%Y%m%dT%H%M%SZ).txt"
```

**Record the RKNN runtime version too.** `librknnrt` 2.3.2 is known to send over-range `MEM_SYNC` requests: upstream commit `892d403` captured a 0x40000-byte sync on a 0x20000-byte buffer, which made an embedding API fail with a 500. Since `a6bcdb1` the driver rejects those with `-EINVAL`, and patch 0001 keeps that rejection. Upstream reports that `librknnrt` 2.5.0 no longer sends them (`a6bcdb1`). Use 2.5.0 or later. Record the version with `python3 scripts/probe-rk3588-npu.py`, which hashes every `librknnrt.so` it finds.

## 0b. Select the NPU driver (test-only, reversible)

Mainline Rocket (`CONFIG_DRM_ACCEL_ROCKET=m` in the pinned Armbian current config) and the RKNPU candidate both match `rockchip,rk3588-rknn-core`. The board image ships Rocket and no `rknpu.ko` (RKNPU stays out of the production MI50 image). Udev therefore normally loads Rocket at boot, and it claims the NPU cores. In that state:
- step 1's `./check npu` reports Rocket as the owner;
- step 2 exits 3;
- step 4 finds no `rknpu` render node.

Steps 1 (`npu`), 2 and 4 need `rknpu` as the single owner. Never let both drivers bind, and never switch drivers while an NPU process is running (`docs/NPU-REVIEW.md`).

`rknpu.ko` must be built for this image's exact kernel: the release in `uname -r`, built against that kernel's `linux-headers` package from the same Armbian build. Copy that package from the build host's `build-mi50-clean/output/debs/`: `linux-headers-current-rockchip64_*_arm64__<kernel>-<hash>.deb`, with the same kernel version and hash as the image's `linux-image` package. Then build on the board:

```bash
sudo apt install ./linux-headers-current-rockchip64_*.deb build-essential git
git clone https://github.com/lurenJBD/rk3588-rknn-core.git rknpu-src
git -C rknpu-src checkout --detach a6bcdb120b8a21255c6520f0504a13a5d37b9045
git -C rknpu-src apply "$PWD/patches/rknpu/0001-memsync-allow-empty-in-range.patch"
make -C rknpu-src      # builds against /lib/modules/$(uname -r)/build
cp rknpu-src/rknpu.ko .
modinfo -F vermagic ./rknpu.ko; uname -r   # must match
```

Run this from the Carbide checkout, so `patches/` resolves. The kernel was built with GCC 14.2.0 (`CONFIG_CC_VERSION_TEXT` in the headers package). If the board's default `gcc` is a different major version, Kbuild prints a compiler-mismatch warning. Record it, and use `make -C rknpu-src CC=gcc-14` if `gcc-14` is installed.

Then:

```bash
# Test-only: keep Rocket from loading at boot. Remove this file to undo.
echo 'blacklist rocket' | sudo tee /etc/modprobe.d/carbide-npu-test.conf
sudo reboot
# After the reboot:
lsmod | grep -w rocket && echo 'Rocket is still loaded: stop here'
sudo insmod ./rknpu.ko
python3 scripts/probe-rk3588-npu.py --require-driver-owner rknpu --expect-device-count 3
```

The `insmod` lasts until the next reboot. **Recovery:** `sudo rm /etc/modprobe.d/carbide-npu-test.conf && sudo reboot` returns the board to the image's Rocket default. If `lsmod` still shows Rocket after the blacklist, the initramfs may be loading it. Stop there and record `lsinitramfs /boot/initrd.img-$(uname -r) | grep -i rocket` instead of forcing an unload.

## 1. Read-only checks: `sudo ./check`

`sudo ./check` runs `npu` and `mi50` and saves `carbide-check-<UTC>.log`. Run
`sudo ./check npu` or `sudo ./check mi50` for one part only.

- **npu:** all 3 cores must be bound. When they are not, the output shows each
  core's deferred-probe reason, the `vdd_npu_s0` supply regulator and whether
  `arm-scmi` is bound. In QEMU the cores defer on the RK8602 regulator and the
  SCMI clock, so `0/3` is a known emulator limitation. On the board, `0/3` is
  a real failure.
- **mi50:** runs the pinned `platform/mi50-arm/scripts/check-mi50.sh`. Fix the
  first `[FAIL]` and run it again.

A pass shows only that the hardware is enumerated and the drivers are bound.
It is not evidence of NPU job submission or GPU inference.

## 2. NPU strict driver owner

```bash
python3 scripts/probe-rk3588-npu.py --require-driver-owner rknpu --expect-device-count 3
```

Exit status: 0 = pass; 2 = nothing bound; 3 = some core is not owned by
`rknpu` alone (for example Rocket, or a mix); 4 = not exactly 3 NPU devices.
The owner comparison is case-insensitive because `rknpu.ko` registers its
platform driver as `RKNPU` (fixed 2026-12-22).

Optional, while a workload runs: `python3 scripts/sample-rk3588-npu.py
--duration 30 --interval 1` collects read-only NPU load, devfreq, IRQ and
thermal samples.

## 3. PMU power-domain state (NPU and vcodec)

The CI emulator patch assumes that when a parent domain is gated, its
children's repair status reads as off. This is a modelling choice, not a
measurement. The board run is the check:

```bash
sudo cat /sys/kernel/debug/pm_genpd/pm_genpd_summary | tee carbide-genpd.txt
sudo dmesg | grep -iE 'genpd|pm_domain|power-domain|rknpu|vcodec|vdpu|vepu|rkvdec|rkvenc' | tee carbide-genpd-dmesg.txt
```

Pass: the NPU and vcodec domains are listed, and `dmesg` shows no `-EINVAL`
(or other probe error) for them. Save both files. If a failure shows up, compare
it with the QEMU model before changing anything: see "RK3588 QEMU PSCI stall
and PMU parent gating" in `docs/HANDOFF.md`.

## 4. RKNPU MEM_SYNC: `sudo ./test memsync`

Needs `gcc`, `git` and network access. It first checks that the NPU cores are
bound. It then fetches the pinned driver source, applies
`patches/rknpu/0001` and `0002`, builds upstream's stress test and runs it
against the loaded module. Optional arguments: `[threads] [iters]` (default
8 × 4000, the same as the QEMU soak; the shorter QEMU run used 4 × 500).

Pass: every edge case says `PASS`, `edge cases: PASS`, `failures=0`, and
`RESULT: PASS`. The log is `carbide-test-memsync-<UTC>.log`.

For reference, in QEMU the unpatched module fails exactly `zero-length
(offset 0)` and `offset==size, size 0` with `errno=22`. If the board shows
the same failures, the loaded module lacks patch 0001.

**After it passes:**
1. Add the board result to `docs/upstream/rknpu-memsync-pr.md`.
2. The account owner opens the upstream PR from the compare link in that file.
3. Close issue #4.

Do not run the driver repository's `test-suite/run-official-demo.sh`
unchanged. It switches the CPU and NPU governors to `performance` and never
restores them (see `docs/NPU-REVIEW.md`).

## 5–6. MI50 (pinned `platform/mi50-arm`)

```bash
cd platform/mi50-arm
sudo ./scripts/check-mi50.sh                        # same as ./check mi50
./scripts/arm-cpu.sh --check-build ~/llama.cpp/build-hip   # build uses only instructions these cores have
. ./scripts/rocm-env.sh && rocminfo | grep gfx906
LLAMA_BIN=~/llama.cpp/build-hip/bin ./scripts/gpu-parity.sh -b ROCm0
```

`gpu-parity.sh` must pass before any model inference counts. RK3588 PCIe is
not cache-coherent, and a missing coherency patch shows up as wrong numbers,
not as a crash. Exit status 0 = every operation matched the CPU, 3 = no GPU
backend found.

Performance comes after correctness and is a separate, longer run:
`./scripts/cpu-threads-bench.sh MODEL.gguf -- -ngl 99`. Record the exact
model, build and settings with each result.

## After the run

Write down what passed, what failed and what was skipped, and attach the logs
in `docs/PROGRESS.md` and `docs/HANDOFF.md`. Steps 1–4 being green still does
not qualify NPU inference or MI50 HIP inference. Those need the gates in
`docs/NPU-REVIEW.md` ("Qualification gates") and in `platform/mi50-arm`.
