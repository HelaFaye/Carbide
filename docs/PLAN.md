[object Object]

## Update — 2026-12-11: MI50 physical-identity diagnostic hardening

The Carbide `platform/mi50-arm` gitlink is advanced to
`49580a30c2e8a1b023e280c080cb1d21ee3ab7ee`, the current MI50 PR #9 head. Beyond preserving `rocminfo`
errors and exit status, the diagnostic now unsets `HSA_OVERRIDE_GFX_VERSION`
before inventory and requires `Name: gfx906` plus `Device Type: GPU` in
the same agent block. A fixture with a gfx906 CPU agent and an unrelated GPU
agent prevents the prior independent-grep false positive.

Exact-head MI50 standard CI
[48911787053](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787053)
passed ShellCheck, all fake-sysfs diagnostic tests, the Resolute ARM64
customizer and Linux 6.18 ARM64 AMDGPU TTM object compilation. The separate
gfx906 lane [48911787039](https://github.com/HelaFaye/mi50-arm/actions/runs/48911787039)
has passed x86-64/AArch64 libdrm checks; gfx906 HSACO/bitsandbytes compilation
is still running. The physical-MI50 job was skipped.

OmniCortex PR #43 head `1bba1c9db594d60fbe2604b5ed66e6da0827c275` is adding explicit ROCm prefix ordering
tests; exact-head CI
[48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997)
is in progress. No physical KFD/HIP or Orange Pi qualification is implied.


## Decision — retain the tested OmniCortex gitlink during this MI50 fix

The current `workbench/omnicortex` gitlink remains
`c310dbcb5194d4208024ae04e85b53da75ee555b`. Comparing that pin with
OmniCortex PR #43 head
`1bba1c9db594d60fbe2604b5ed66e6da0827c275` shows the latter is 498 commits
ahead and not behind. Advancing the submodule would therefore import the
broader workbench development history, not just the ROCm resolver changes.
Keep the 498-commit upgrade out of this focused MI50/service PR. Review a
separate full workbench upgrade or backport only the reviewed resolver
changes in a distinct integration change after compatibility tests.

OmniCortex PR #43's previous exact-head run
[48910594664](https://github.com/HelaFaye/OmniCortex/actions/runs/48910594664)
passed all non-skipped jobs. The follow-up prefix-priority and HIP fallback
test run [48911843997](https://github.com/HelaFaye/OmniCortex/actions/runs/48911843997)
is still in progress.
