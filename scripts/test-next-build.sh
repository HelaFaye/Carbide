#!/usr/bin/env bash
# Reproducible pre-assembly test gate for the pinned Carbide/MI50 build inputs.
set -u
set -o pipefail

# Python tests execute from the source checkouts; suppress .pyc writes so the
# gate leaves all three Git worktrees clean for the subsequent build preflight.
export PYTHONDONTWRITEBYTECODE=1

fail() { printf '[next-build-tests] ERROR: %s\n' "$*" >&2; exit 2; }

CARBIDE_SOURCE=
MI50_SOURCE=
OMNICORTEX_SOURCE=
while [ "$#" -gt 0 ]; do
  case "$1" in
    --carbide-source|--mi50-source|--omnicortex-source)
      [ "$#" -ge 2 ] || fail "$1 requires a directory."
      case "$1" in
        --carbide-source) CARBIDE_SOURCE=$2 ;;
        --mi50-source) MI50_SOURCE=$2 ;;
        --omnicortex-source) OMNICORTEX_SOURCE=$2 ;;
      esac
      shift 2 ;;
    -h|--help)
      printf '%s\n' 'Usage: scripts/test-next-build.sh --carbide-source DIR --mi50-source DIR --omnicortex-source DIR'
      exit 0 ;;
    *) fail "Unknown argument: $1" ;;
  esac
done

for cmd in git bash python3 shellcheck go sudo cc readelf; do
  command -v "$cmd" >/dev/null 2>&1 || fail "Required test-gate tool is missing: $cmd"
done
python3 -m pytest --version >/dev/null 2>&1 || fail 'Python pytest is required for the pinned OmniCortex tests.'
sudo -n true >/dev/null 2>&1 || fail 'The systemd layout test requires working non-interactive sudo (run sudo -v first).'

for pair in "Carbide:$CARBIDE_SOURCE" "MI50:$MI50_SOURCE" "OmniCortex:$OMNICORTEX_SOURCE"; do
  name=${pair%%:*}
  path=${pair#*:}
  [ -n "$path" ] && [ -d "$path" ] || fail "$name source directory is missing: $path"
  root=$(git -C "$path" rev-parse --show-toplevel 2>/dev/null) || fail "$name source is not a Git checkout: $path"
  root=$(cd "$root" && pwd -P)
  actual=$(cd "$path" && pwd -P)
  [ "$root" = "$actual" ] || fail "$name source must be a repository root: $path"
done

FAILURES=0
PASSED=0
run_test() {
  local label=$1 directory=$2
  shift 2
  printf '\n[next-build-tests] RUN  %s\n' "$label"
  (cd "$directory" && "$@")
  local status=$?
  if [ "$status" -eq 0 ]; then
    printf '[next-build-tests] PASS %s\n' "$label"
    PASSED=$((PASSED + 1))
  else
    printf '[next-build-tests] FAIL %s (exit %s)\n' "$label" "$status" >&2
    FAILURES=$((FAILURES + 1))
  fi
}

run_shell_test() {
  local label=$1 directory=$2 command_text=$3
  run_test "$label" "$directory" bash -c "$command_text"
}

printf '[next-build-tests] Carbide source: %s\n' "$CARBIDE_SOURCE"
printf '[next-build-tests] MI50 source: %s\n' "$MI50_SOURCE"
printf '[next-build-tests] OmniCortex source: %s\n' "$OMNICORTEX_SOURCE"
printf '[next-build-tests] These tests do not write to or clean any source checkout.\n'

# MI50: deterministic ROCm/KFD diagnostics, cross-build planning, image
# preparation and builder policy. The native ARM64 Resolute customizer and
# v6.18 arm64 kernel-object compile remain mandatory exact-head CI checks.
run_shell_test 'MI50 ShellCheck core scripts/extensions' "$MI50_SOURCE" \
  'shellcheck -x scripts/*.sh && shellcheck -s bash -e SC2034 armbian/extensions/*.sh'
run_test 'MI50 fake-sysfs rocminfo/KFD diagnostics' "$MI50_SOURCE" ./tests/test-check-mi50.sh
run_test 'MI50 CPU topology fixtures' "$MI50_SOURCE" ./tests/test-arm-cpu.sh
run_test 'MI50 CPU thread benchmark fixtures' "$MI50_SOURCE" ./tests/test-cpu-threads-bench.sh
run_test 'MI50 GPU parity CLI with stand-in backend-ops' "$MI50_SOURCE" ./tests/test-gpu-parity.sh
run_test 'MI50 Armbian image and ROCm service integration' "$MI50_SOURCE" python3 tests/test-mi50-armbian-image.py
run_test 'MI50 gfx906 ROCm build plan' "$MI50_SOURCE" python3 tests/test-gfx906-rocm-build-plan.py
run_test 'MI50 gfx906 source safety' "$MI50_SOURCE" python3 tests/test-gfx906-source-safety.py
run_test 'MI50 gfx906 PM4 header contract' "$MI50_SOURCE" python3 tests/test-gfx906-pm4-headers.py
run_test 'MI50 ROCm ARM64 cross-build regression' "$MI50_SOURCE" python3 tests/test-rocm-arm64-cross.py
run_test 'MI50 ROCm ARM64 milestone-four regression' "$MI50_SOURCE" python3 tests/test-rocm-arm64-cross-milestone4.py
run_test 'MI50 ROCm ARM64 version-script regression' "$MI50_SOURCE" python3 tests/test-rocm-arm64-cross-version-script.py
run_test 'MI50 Resolute ELF dependency fixtures' "$MI50_SOURCE" python3 tests/test-mi50-resolute-elf-deps.py
run_test 'MI50 Resolute preparation and repeat-run fixtures' "$MI50_SOURCE" python3 tests/test-mi50-resolute-prepare.py
run_test 'MI50 Armbian kernel patch-log verifier fixtures' "$MI50_SOURCE" python3 tests/test-armbian-kernel-patch-log.py
run_test 'MI50 ROCm prefix provenance/legacy compatibility fixtures' "$MI50_SOURCE" python3 tests/test-mi50-prefix-provenance.py
run_test 'MI50 Resolute workflow/release policy' "$MI50_SOURCE" python3 tests/test-mi50-resolute-ci.py
run_test 'MI50 external Docker/containerd storage fixtures' "$MI50_SOURCE" ./tests/test-mi50-containerd-storage.sh
run_shell_test 'MI50 image integration ShellCheck' "$MI50_SOURCE" \
  'shellcheck -x armbian/image/*.sh armbian/image/overlay/mi50-customize-image.sh armbian/image/overlay/mi50-customize-image-resolute.sh armbian/image/overlay/usr/local/sbin/mi50-* tests/fixtures/mi50-resolute/run-customizer-inside-resolute.sh'

# Carbide: gateway, service identity/device-policy and image-source contracts.
run_test 'Carbide Gateway race/unit suite' "$CARBIDE_SOURCE/server" go test -race ./...
run_test 'Carbide Go static analysis' "$CARBIDE_SOURCE/server" go vet ./...
run_test 'Carbide linked-host credential tests' "$CARBIDE_SOURCE/server" python3 -m unittest discover -s tools -p 'test_*.py' -v
run_test 'Carbide systemd users, paths and MI50 device policy' "$CARBIDE_SOURCE" sudo -n python3 tests/test_systemd_layout.py
run_test 'Carbide immutable source-pin policy' "$CARBIDE_SOURCE" python3 tests/test_source_pin_releases.py
run_test 'Carbide RK3588 NPU discovery fixtures' "$CARBIDE_SOURCE" python3 -m unittest discover -s tests -p test_rk3588_npu_probe.py -v
run_test 'Carbide RK3588 NPU telemetry fixtures' "$CARBIDE_SOURCE" python3 -m unittest discover -s tests -p test_rk3588_npu_telemetry.py -v
run_test 'Carbide MI50 image adapter/submodule contract' "$CARBIDE_SOURCE" python3 tests/test_image_build_entrypoint.py -v
run_test 'Carbide separate-clone launcher contract' "$CARBIDE_SOURCE" python3 tests/test_local_build_launcher.py -v
run_test 'Carbide live containerd-root discovery fixtures' "$CARBIDE_SOURCE" python3 tests/test_inspect_containerd_root.py -v

# The workbench is not built by this MI50 platform-base mode. Run the pinned
# workbench's accelerator/installer tests only; the complete Studio/UI/llama
# matrix belongs to the later complete-product image composition stage.
run_test 'Pinned OmniCortex accelerator discovery tests' "$OMNICORTEX_SOURCE" python3 -m pytest -q -p no:cacheprovider tests/test_accelerators.py
run_test 'Pinned OmniCortex installer GPU-probe tests' "$OMNICORTEX_SOURCE" python3 -m pytest -q -p no:cacheprovider tests/test_installer.py

printf '\n[next-build-tests] Summary: %s passed, %s failed.\n' "$PASSED" "$FAILURES"
if [ "$FAILURES" -ne 0 ]; then
  printf '[next-build-tests] Image assembly is blocked until every required test passes.\n' >&2
  exit 1
fi
printf '[next-build-tests] All deterministic pre-assembly tests passed.\n'