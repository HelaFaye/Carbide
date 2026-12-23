<!-- Draft upstream PR for lurenJBD/rk3588-rknn-core. Branch: HelaFaye/rk3588-rknn-core memsync-zero-length-noop @ d092d87.
     Submit only after `sudo ./check npu` and `sudo ./test memsync` pass on an Orange Pi 5 Plus; then add the board result to the table.
     Compare: https://github.com/lurenJBD/rk3588-rknn-core/compare/main...HelaFaye:rk3588-rknn-core:memsync-zero-length-noop -->

## rknpu_gem: accept zero-length MEM_SYNC ranges again (+ align MEM_SYNC tests)

a6bcdb1 restored strict `-EINVAL` validation for over-range `MEM_SYNC`, which is good. But `rknpu_gem_sync_is_valid()` still rejects `size == 0`. That has two effects:
- the existing "validated empty range" early return in the `MEM_SYNC` ioctl can never run;
- valid zero-length syncs fail, contrary to the zero-length no-op contract added in 6ba570b (#6). `test-suite/src/mem_sync_stress_test.c` itself still requires `zero-length (offset 0)` to return 0.

### Evidence that this is a regression in a6bcdb1

- **Before:** 6ba570b ("complete empty syncs", closes #6) added the "validated empty range" early return and `test-mem-sync-identity-empty.py`. The tolerance fallback, whose comment reads "zero-length sync is vacuous", normalized zero-length requests so they reached that return.
- **The change:** a6bcdb1 set out to drop only the over-range tolerance, but deleting the fallback also removed the zero-length allowance, because `rknpu_gem_sync_is_valid()` has rejected `size == 0` since the initial release.
- **Upstream's own unmodified `test-mem-sync-identity-empty.py`:**
  - 19/19 on 6ba570b;
  - 19/19 on a743c1d (a6bcdb1's parent);
  - **16/19 on a6bcdb1** (cases 14–16, zero-length, return `-EINVAL`).

### Changes

1. **`rknpu_gem: accept zero-length MEM_SYNC ranges again`.** Drops only the `!size` rejection. Flag validation, `offset <= object_size` and the overflow-safe `size <= object_size - offset` bound are unchanged, so nonempty over-range requests are still rejected. The ioctl's other checks still run before the empty-range return, so a zero-length sync on a non-cacheable, non-imported object still returns `-EINVAL`, and on an unmapped object `-ENXIO`, as before.
2. **`test-suite: align mem_sync_stress with strict MEM_SYNC validation`.**
   - The three over-range edge cases now expect rejection (they still expected the pre-a6bcdb1 clamp).
   - The worker loop flags an unexpected over-range success, instead of counting the expected rejection as a failure.
   - `offset == object_size` is a required no-op for size 0 and a required rejection for size > 0.
   - The test opens the render node whose DRM driver is `rknpu`, as `domain-mmap-hardware.c` already does. Previously it took the first openable renderD128/129, which can be the Mali GPU.
3. **`test-suite: model MEM_SYNC with the production validator`.** `test-mem-sync-identity-empty.py` carries its own copy of `rknpu_gem_sync_is_valid()`, `!size` included. Since a6bcdb1 the model's result depends on that copy, so it would stay red even with the header fixed. It now extracts the real inline helper from the `rknpu_gem.h` next to the source under test.

### Verification (host and emulation only — no hardware)

| Check | Current `main` (a6bcdb1) | This branch |
|---|---|---|
| `test-mem-sync-identity-empty.py` (updated model) | 16/19 — fails cases 14–16 (zero-length) | **19/19** |
| Extracted ASan/UBSan model of the ioctl + validator (28 cases: the 19 above + range/validator edges) | 23/28 — fails the 5 zero-length cases | **28/28** |
| `test-job-pc-reset-gate.py`, `test-job-timeout-publication.py`, `test-gem-range-geometry.py`, `test-gem-token-lifetime.py` | pass | pass (unchanged) |
| `rknpu.ko` build, Linux 6.18.66 + Armbian `rockchip64-6.18` patch stack, AArch64, `W=1`, strict MODPOST | builds; 9 warnings | builds; the same 9 warnings (none new) |
| `rknpu.ko` build, mainline 7.2.15 (stable tree; the README validates 7.2.5), AArch64, `W=1`, MODPOST against `vmlinux.symvers` | builds; 9 warnings | builds; the same 9 warnings (none new) |
| `mem_sync_stress_test.c` with `-Wall -Wextra -Werror` | — | builds (AArch64 and x86-64) |
| Validator differential vs. a reference model under clang ASan/UBSan + unsigned-overflow (16,848 boundary + 20M random cases) | — | 0 failures; every old/new difference is a valid zero-length range. 5 injected mutants (off-by-one, missing offset bound, naive `offset+size`, `offset < size`, flag mask) all caught |
| Randomized fuzz of the extracted ioctl model, 2M ops over 9 object kinds (invariants: balanced refcounts, zero-length never syncs, invalid → `-EINVAL`, over-range never succeeds, begin/end paired, exact sync range, zero-length contract) | 160,399 violations, all the zero-length contract | **0 violations**; 2 injected mutants caught |
| `sparse` (`C=2`) | 13 warnings | the same 13 (none new) |
| QEMU RK3588 (see note), `memsync_stress 4 500` + edge cases | fails `zero-length (offset 0)` and `offset==size, size 0` (`-EINVAL`); 2002 failed ops | **all edge cases pass; 10,000 ops, 0 failures**; 8×4000 soak: 160,000 ops, 0 failures |
| QEMU, other test-suite binaries (`gem_lifecycle`, `gem_iommu_isolation`, `gem_multicore_map_sync`, `gem_destroy_release`, `submit_validation`, `domain-mmap-hardware`) | — | output identical to `main` |
| `checkpatch.pl --strict` on the three commits | — | 0 errors; only a trailer-casing warning |

Pre-existing on both `main` and this branch, and not touched here: `test-domain-reclaim.py` and `test-mmap-import-guard.py` stop with `IndexError` (source extraction no longer matches).

**Compatibility with Rockchip's vendor driver:** `rknpu_gem_sync_ioctl()` in Rockchip's own `rknpu` 0.9.8 (`rockchip-linux/kernel`, `drivers/rknpu/rknpu_gem.c`, identical on `develop-6.1` @ `77168c8d` and `develop-5.10` @ `95a3ad83`, checked 2026-12-22) never checks `size`:
- a zero-length request on a contiguous object reaches `dma_sync_single_range_for_{device,cpu}` with length 0;
- on a non-contiguous object it leaves the scatterlist loop at once;
- either way the ioctl returns 0.

Non-cacheable objects are rejected with `-EINVAL`, as here. So with this branch a zero-length sync behaves as it does under the driver `librknnrt` was built against. Since a6bcdb1 it returns `-EINVAL` instead. The vendor driver also has no range checks at all, so the strict over-range rejection from a6bcdb1 is a deliberate hardening beyond the vendor behaviour, and this branch keeps it.

**Not established:** whether `librknnrt` actually issues zero-length syncs in practice. The case for the fix is the documented contract (6ba570b / #6), the regression above and vendor-driver compatibility, not an observed runtime failure.

**QEMU note:** with the stock Orange Pi 5 Plus device tree the NPU cores never bind in QEMU, because they wait on the RK8602 `vdd_npu_s0` regulator and the SCMI NPU clock, and neither is emulated. The QEMU runs above use a test-only DTB that replaces those two with a fixed 750 mV regulator and a fixed 200 MHz clock. With it all three cores bind and `rknpu 0.9.8` initializes. The emulator has no NPU job execution, so the QEMU runs cover only the GEM/IOMMU/MEM_SYNC paths. Every `SUBMIT` times out, and some lifecycle/multicore cases still expect `-EOPNOTSUPP`; those failures are identical on `main` and this branch. QEMU does not model cache coherency, so it shows the return codes and that nothing crashes or warns, not that the cache maintenance is correct.

**Not tested:** real hardware, and runtime on 7.2.x (the QEMU runs used the 6.18 build). Please run `memsync_stress` on a board before merging.

`docs/scores.md` and `docs/compatibility.md` describe measurements from earlier driver versions (the over-range clamp), so they are left unchanged.

These changes were prepared with an AI coding assistant (Claude Code) and checked with the steps above.

---
_Generated by [Claude Code](https://claude.ai/code)_
