# RK3588 hardening patch review

Updated: 2026-12-02

## Submitted artifact integrity

The user-supplied `rowhammer-hardening.patch` decompressed to 56,171 bytes.
Its SHA-256 matches the supplied value:

```text
e8dc329652b93265284ea6a01f32de851af91d84764bde33568ebf1f49595058
```

This proves the inspected payload is the supplied payload. It does not prove
that its register programming is correct or safe.

## Blocker: the SPL refresh patch uses the wrong RK3588 register map

The proposed file is
`patches/u-boot/v2026.01/0001-rk3588-spl-2x-dram-refresh.patch`.
It assigns generic Synopsys offsets to RK3588-specific addresses:

| Patch assumption | RK3588 TRM Part 2, Rev 1.0 | Assessment |
| --- | --- | --- |
| `DDRCTL_STAT = 0x0004` | `DDRCTL_STAT = 0x10014` | Wrong status address |
| `RFSHCTL3 = 0x0060` | `0x0060` is `DDRCTL_DRAMSET1TMG24_FREQ0`; refresh-update control is in `DDRCTL_RFSHCTL0` at `0x10208` | Wrong register |
| `RFSHTMG = 0x0064` | `0x0064` is `DDRCTL_DRAMSET1TMG25_FREQ0`; refresh timing is `RFSHSET1TMG0_FREQ0` at `0x0600` and `RFSHSET1TMG1_FREQ0` at `0x0604` | Wrong register |
| `RFSHCTL3_UPDATE_LEVEL = BIT(1)` | `RFSHCTL0.refresh_update_level = BIT(4)`; bits 3:1 are reserved and bit 0 is `dis_auto_refresh` | Wrong bit and register |
| `SWCTL = 0x0320` | `DDRCTL_SWCTL = 0x10C80` | Wrong address |
| `SWSTAT = 0x0324` | `DDRCTL_SWSTAT = 0x10C84` | Wrong address |

The Rockchip TRM describes `RFSHSET1TMG0_FREQ0.t_refi_x1_x32` in bits
11:0; `RFSHSET1TMG1_FREQ0.t_rfc_min` is also bits 11:0. Frequency sets 1–3
appear at corresponding offsets `0x100600`, `0x200600`, and `0x300600`.
The implementation must identify which frequency set is active and update
the correct set(s); it must not simply transplant generic `RFSHTMG[27:16]`
logic.

The TRM also places `refresh_update_level` at bit 4 of `RFSHCTL0` offset
`0x10208`. The proposed patch's `BIT(1)` toggle targets a field the TRM
marks reserved in that register map.

**Conclusion:** Do not apply or ship the submitted SPL refresh patch. It
would access unrelated controller registers and cannot be relied upon to
increase refresh frequency. The x86 static test in the supplied patch checks
that symbolic names occur, not that those names map to the hardware offsets
or fields in the RK3588 TRM.

## Source and verification provenance

- Rockchip, *RK3588 Technical Reference Manual, Part 2*, Revision 1.0,
  2022-03-09.
- The extracted TRM register index lists `DDRCTL_STAT` at offset `0x10014`,
  `DDRCTL_SWCTL` at `0x10C80`, `DDRCTL_SWSTAT` at `0x10C84`, and the
  FREQ0 refresh timing registers at `0x0600` and `0x0604`.
- The extracted field descriptions identify `t_refi_x1_x32` and
  `t_rfc_min` as 12-bit values, and `refresh_update_level` as bit 4.
- The TRM was parsed as text. The web PDF screenshot endpoint returned an
  access error during review; this document does not claim visual-PDF
  verification.
- The submitted patch's source test only asserts textual invariants and
  does not compare register offsets/bit positions against the Rockchip TRM.

## Required redesign before another patch

1. Resolve the RK3588 DMC controller base and each channel's active state from
   authoritative Rockchip sources and the exact board DDR initialization
   data. Preserve the distinction between the uMCTL2 controller and MSCH.
2. Determine the active DRAM frequency set at the point the code runs. Trace
   DFS setup/lock behaviour and all programmed `FREQ0..FREQ3` refresh values.
3. Map the refresh fields exactly: `t_refi_x1_x32`, `t_refi_x1_sel`,
   `t_rfc_min`, refresh mode, derating/TCR, and the required JEDEC timings.
4. Confirm the correct dynamic programming group and handshake sequence for
   this Rockchip configuration. Use the TRM's `SWCTL`, `SWSTAT`, and
   `RFSHCTL0.refresh_update_level` definitions; do not assume generic
   Synopsys offsets.
5. Prove the timing transformation against all supported LPDDR4/LPDDR5
   configurations, not a guessed nominal `tREFI` value. Respect
   `t_rfc_min`, per-bank/all-bank mode, FGR mode, and applicable derating.
6. Build the exact Armbian U-Boot configuration and verify that the SPL hook
   runs before the secure-world transition. Keep a watchdog/recovery path and
   a feature-off fallback.
7. Add tests which assert numeric addresses, shifts, masks, active frequency
   handling, overflow/underflow behaviour, re-entry idempotence, and failure
   handling. Static string-presence checks are not sufficient.
8. Only after the source/host tests pass, perform board UART verification and
   staged cold/warm boot plus stress tests with a recovery path.

The refresh-rate change is not a substitute for ECC, PRAC, on-die ECC,
controller-level rowhammer mitigation, or full row-isolation analysis.

## Other supplied hardening mechanisms

These parts are separate review items and must not inherit the blocked SPL
patch's status automatically:

- DDR DFS lock (`dfs_disable=1`) via the pinned `ddrbin_tool.py` flow: inspect
  the precise RK3588 DDR blob, source tool hash, actual tool CLI and resulting
  blob diff before including it in a build.
- Kernel command-line options and 1 GiB hugepages: measure usable RAM,
  reservation success, and MI50 host/GTT memory pressure. Keep the hugepage
  count configurable and default conservative.
- KSM disablement: verify the actual service/sysfs state and the interaction
  with KVM/LXC workloads.
- `init_on_alloc`, `init_on_free`, `slab_nomerge`, `page_alloc.shuffle`
  and sysctl settings: measure boot/runtime effects and confirm the target
  kernel supports each setting.
- Optional 16 GiB no-map guard overlay: keep opt-in, verify the exact physical
  RAM map and `/proc/iomem`, and do not call it row-level protection. The
  upstream patch itself acknowledges that global hugepage allocation is not
  confined to a selected region and the address-hash mapping is not decoded.

No hardware hardening claim is promoted by the patch checksum or offline
fixture tests alone.
