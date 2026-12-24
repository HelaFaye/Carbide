#!/usr/bin/env bash
# Local maintainer entry point for three independent source clones.
# Never clones, switches, stashes, resets, cleans, or rewrites source repositories.

set -u
set -o pipefail

fail() { printf '[carbide-local] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n[carbide-local] %s\n' "$*"; }

# No machine-specific default: the three clones come from --*-source options,
# their *_SOURCE_DIR variables, or CARBIDE_VOLUME/{Carbide,mi50-arm,OmniCortex}.
VOLUME=${CARBIDE_VOLUME:-}
CARBIDE_SOURCE=${CARBIDE_SOURCE_DIR:-${VOLUME:+$VOLUME/Carbide}}
MI50_SOURCE=${MI50_SOURCE_DIR:-${VOLUME:+$VOLUME/mi50-arm}}
OMNICORTEX_SOURCE=${OMNICORTEX_SOURCE_DIR:-${VOLUME:+$VOLUME/OmniCortex}}
BUILDER_ROOT=${MI50_BUILDER_ROOT:-}
CONTAINERD_ROOT=${CARBIDE_CONTAINERD_ROOT:-}
SWITCH_DOCKER=0
MODE=status
MODE_SET=0

usage() {
  cat <<'HELP'
Usage: scripts/build-local.sh [options] [status|preflight|test|patch|image|build]

Path options:
  --carbide-source DIR      Carbide integration clone.
  --mi50-source DIR         Independent mi50-arm clone.
  --omnicortex-source DIR   Independent OmniCortex clone.
  --builder-root DIR        MI50 work/output root (default: mi50-arm/build).
  --containerd-root DIR     Expected active containerd persistent root.
  --switch-docker-armbian   Run docker-armbian, then verify its selected root.

Modes:
  status      Verify source clones and immutable gitlinks (default).
  preflight   Run patch/image --check-only and verify ROCm prefix manifest.
  test        Run the deterministic pinned-source tests required before assembly.
  patch       Run Armbian kernel patch-stack validation only.
  image       Reuse validated ROCm prefix; assemble and audit the image.
  build       Run patch validation followed by image-only assembly.
              This script never rebuilds ROCm.

Environment: CARBIDE_VOLUME, CARBIDE_SOURCE_DIR, MI50_SOURCE_DIR,
OMNICORTEX_SOURCE_DIR, MI50_BUILDER_ROOT, CARBIDE_CONTAINERD_ROOT.
HELP
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --carbide-source|--carbide)
      [ "$#" -ge 2 ] || fail "$1 requires a directory."
      CARBIDE_SOURCE=$2; shift 2 ;;
    --mi50-source|--mi50)
      [ "$#" -ge 2 ] || fail "$1 requires a directory."
      MI50_SOURCE=$2; shift 2 ;;
    --omnicortex-source|--omnicortex)
      [ "$#" -ge 2 ] || fail "$1 requires a directory."
      OMNICORTEX_SOURCE=$2; shift 2 ;;
    --builder-root)
      [ "$#" -ge 2 ] || fail '--builder-root requires a directory.'
      BUILDER_ROOT=$2; shift 2 ;;
    --containerd-root)
      [ "$#" -ge 2 ] || fail '--containerd-root requires a directory.'
      CONTAINERD_ROOT=$2; shift 2 ;;
    --switch-docker-armbian)
      SWITCH_DOCKER=1; shift ;;
    --help|-h)
      usage; exit 0 ;;
    status|preflight|test|patch|image|build)
      [ "$MODE_SET" -eq 0 ] || fail 'Specify only one mode.'
      MODE=$1; MODE_SET=1; shift ;;
    *)
      usage; fail "Unknown argument: $1" ;;
  esac
done

[ "$SWITCH_DOCKER" -eq 0 ] || [ -n "$CONTAINERD_ROOT" ] \
  || fail '--switch-docker-armbian requires --containerd-root.'

resolve_dir() {
  local path=$1
  [ -d "$path" ] || fail "Directory does not exist: $path"
  (cd "$path" 2>/dev/null && pwd -P) || fail "Could not resolve directory: $path"
}

require_repo_root() {
  local path=$1 actual
  actual=$(git -C "$path" rev-parse --show-toplevel 2>/dev/null) \
    || fail "Not a Git checkout: $path"
  actual=$(cd "$actual" 2>/dev/null && pwd -P) || fail "Could not resolve Git root: $path"
  [ "$actual" = "$path" ] || fail "Pass the repository root, not a subdirectory: $path"
}

[ -n "$CARBIDE_SOURCE" ] && [ -n "$MI50_SOURCE" ] && [ -n "$OMNICORTEX_SOURCE" ] \
  || fail 'Name the source clones: pass --carbide-source, --mi50-source and --omnicortex-source, or set CARBIDE_VOLUME to the directory that holds Carbide, mi50-arm and OmniCortex.'
CARBIDE_SOURCE=$(resolve_dir "$CARBIDE_SOURCE")
MI50_SOURCE=$(resolve_dir "$MI50_SOURCE")
OMNICORTEX_SOURCE=$(resolve_dir "$OMNICORTEX_SOURCE")
require_repo_root "$CARBIDE_SOURCE"
require_repo_root "$MI50_SOURCE"
require_repo_root "$OMNICORTEX_SOURCE"

# Carbide has no tracked /build/ ignore rule. Keep this host-specific exclusion
# in the clone's private Git info directory, not in committed source.
CARBIDE_EXCLUDE=$(git -C "$CARBIDE_SOURCE" rev-parse --path-format=absolute --git-path info/exclude 2>/dev/null) \
  || fail 'Could not locate Carbide .git/info/exclude.'
mkdir -p "$(dirname "$CARBIDE_EXCLUDE")" || fail 'Could not create the Git info directory.'
touch "$CARBIDE_EXCLUDE" || fail "Could not update $CARBIDE_EXCLUDE"
if ! grep -Fqx '/build/' "$CARBIDE_EXCLUDE"; then
  printf '\n/build/\n' >> "$CARBIDE_EXCLUDE" || fail 'Could not exclude Carbide/build locally.'
fi
git -C "$CARBIDE_SOURCE" check-ignore -q -- build/ \
  || fail 'Carbide/build is not ignored by the clone-local exclude rule.'
git -C "$MI50_SOURCE" check-ignore -q -- build/ \
  || fail 'MI50 build/ is not ignored by tracked rules.'
git -C "$OMNICORTEX_SOURCE" check-ignore -q -- build/ \
  || fail 'OmniCortex build/ is not ignored by tracked rules.'

require_clean_repo() {
  local path=$1 label=$2 changes
  changes=$(git -C "$path" status --porcelain --untracked-files=normal --ignore-submodules=all 2>/dev/null) \
    || fail "Could not inspect Git status: $path"
  if [ -n "$changes" ]; then
    printf '%s\n' "$changes" >&2
    fail "$label has source changes. Commit or review them first; this script will not stash, reset, or overwrite them."
  fi
}
require_clean_repo "$CARBIDE_SOURCE" Carbide
require_clean_repo "$MI50_SOURCE" MI50
require_clean_repo "$OMNICORTEX_SOURCE" OmniCortex

CARBIDE_SHA=$(git -C "$CARBIDE_SOURCE" rev-parse HEAD) || fail 'Could not read Carbide HEAD.'
MI50_SHA=$(git -C "$MI50_SOURCE" rev-parse HEAD) || fail 'Could not read MI50 HEAD.'
OMNICORTEX_SHA=$(git -C "$OMNICORTEX_SOURCE" rev-parse HEAD) || fail 'Could not read OmniCortex HEAD.'
EXPECTED_MI50=$(git -C "$CARBIDE_SOURCE" ls-tree HEAD -- platform/mi50-arm \
  | awk '$1 == "160000" && $2 == "commit" {print $3}')
EXPECTED_OMNICORTEX=$(git -C "$CARBIDE_SOURCE" ls-tree HEAD -- workbench/omnicortex \
  | awk '$1 == "160000" && $2 == "commit" {print $3}')
[ -n "$EXPECTED_MI50" ] || fail 'Carbide HEAD has no platform/mi50-arm gitlink.'
[ -n "$EXPECTED_OMNICORTEX" ] || fail 'Carbide HEAD has no workbench/omnicortex gitlink.'
[ "$MI50_SHA" = "$EXPECTED_MI50" ] \
  || fail "MI50 checkout does not match Carbide gitlink (expected $EXPECTED_MI50, found $MI50_SHA)."
[ "$OMNICORTEX_SHA" = "$EXPECTED_OMNICORTEX" ] \
  || fail "OmniCortex checkout does not match Carbide gitlink (expected $EXPECTED_OMNICORTEX, found $OMNICORTEX_SHA)."

CARBIDE_BUILD="$CARBIDE_SOURCE/build"
MI50_BUILD="$MI50_SOURCE/build"
OMNICORTEX_BUILD="$OMNICORTEX_SOURCE/build"
[ -n "$BUILDER_ROOT" ] || BUILDER_ROOT=$MI50_BUILD
mkdir -p "$CARBIDE_BUILD" "$MI50_BUILD" "$OMNICORTEX_BUILD" "$BUILDER_ROOT" \
  || fail 'Could not create the local build directories.'
BUILDER_ROOT=$(resolve_dir "$BUILDER_ROOT")

ADAPTER="$CARBIDE_SOURCE/image/build-platform-base.sh"
[ -f "$ADAPTER" ] || fail "Carbide image adapter not found: $ADAPTER"
[ -f "$MI50_SOURCE/scripts/run-mi50-resolute-image-local.sh" ] \
  || fail 'Pinned MI50 local image runner is missing.'

printf '[carbide-local] Verified source clones and immutable gitlinks.\n'
printf '  Carbide:    %s @ %s\n' "$CARBIDE_SOURCE" "$CARBIDE_SHA"
printf '  MI50:       %s @ %s\n' "$MI50_SOURCE" "$MI50_SHA"
printf '  OmniCortex: %s @ %s\n' "$OMNICORTEX_SOURCE" "$OMNICORTEX_SHA"
printf '  Carbide build:    %s\n' "$CARBIDE_BUILD"
printf '  MI50 builder:     %s\n' "$BUILDER_ROOT"
printf '  OmniCortex build: %s\n' "$OMNICORTEX_BUILD"
log 'OmniCortex keeps its own build directory; image builds stage its gitlink commit into the image (image/carbide-customize-image.sh).'

verify_containerd_root() {
  local expected actual docker_root containerd_bin inspection attempt ready
  [ -d "$CONTAINERD_ROOT" ] || fail "Containerd root directory does not exist: $CONTAINERD_ROOT"
  # The daemon-owned root may not be searchable by the build user; do not chdir into it.
  expected=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$CONTAINERD_ROOT") \
    || fail "Could not resolve containerd root: $CONTAINERD_ROOT"
  if [ "$SWITCH_DOCKER" -eq 1 ]; then
    command -v docker-armbian >/dev/null 2>&1 || fail 'docker-armbian is not in PATH.'
    log 'Switching Docker to the external Armbian containerd store.'
    # docker-armbian refuses to run without root. Use the sudo ticket from the
    # documented `sudo -v`; -n never prompts for a password here.
    sudo -n true 2>/dev/null || fail 'docker-armbian needs root: run sudo -v first, then retry.'
    sudo -n docker-armbian || fail 'docker-armbian reported a failure.'
    ready=0
    for ((attempt=1; attempt<=60; attempt++)); do
      if docker info --format '{{.DockerRootDir}}' >/dev/null 2>&1; then ready=1; break; fi
      sleep 1
    done
    [ "$ready" -eq 1 ] || fail 'Docker did not become ready after docker-armbian.'
  fi
  docker_root=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) \
    || fail 'docker info failed; Docker must be running and accessible to this user.'
  [ -d "$docker_root" ] || fail "Docker reports a missing data root: $docker_root"
  containerd_bin=$(command -v containerd) || fail 'containerd executable is required to verify its active root.'
  inspection=$(python3 "$CARBIDE_SOURCE/scripts/inspect-containerd-root.py" \
    --proc-root /proc --containerd-bin "$containerd_bin") \
    || fail 'Could not identify the containerd daemon selected by dockerd.'
  actual=$(printf '%s\n' "$inspection" | awk -F '\t' 'NF == 2 {print $2}')
  [ -n "$actual" ] || fail 'Containerd root inspection returned no root.'
  [ "$actual" = "$expected" ] \
    || fail "Active containerd root is $actual, not requested root $expected. Switch Docker storage first, then retry."
  printf '  Docker data root:  %s\n' "$docker_root"
  printf '  Containerd root:   %s (verified active)\n' "$actual"
  printf '  Containerd mount:  '
  findmnt -T "$actual" --output TARGET,SOURCE,FSTYPE --noheadings 2>/dev/null || true
  export MI50_CONTAINERD_ROOT="$expected"
}

if [ "$MODE" = test ]; then
  [ "$SWITCH_DOCKER" -eq 0 ] || fail '--switch-docker-armbian is not used in test mode.'
  [ -z "$CONTAINERD_ROOT" ] || fail '--containerd-root is not needed in test mode; omit it.'
  log 'Test-only mode: Docker/containerd is not inspected or changed.'
elif [ -n "$CONTAINERD_ROOT" ]; then
  verify_containerd_root
elif [ "$SWITCH_DOCKER" -eq 1 ]; then
  fail '--switch-docker-armbian requires --containerd-root.'
fi

run_adapter() {
  local mode=$1
  shift
  # The adapter resolves its Carbide root from the caller's working directory.
  # Keep the launcher independent of the user's shell cwd while preserving the
  # adapter's repository-root contract.
  (
    cd "$CARBIDE_SOURCE" || fail "Could not enter Carbide checkout: $CARBIDE_SOURCE"
    MI50_BUILDER_ROOT="$BUILDER_ROOT" OMNICORTEX_SOURCE_DIR="$OMNICORTEX_SOURCE" \
      bash "$ADAPTER" --platform-source "$MI50_SOURCE" "$mode" "$@"
  )
}

preflight() {
  local mode=$1
  log "Running $mode --check-only."
  run_adapter "$mode" --check-only || fail "$mode preflight failed."
}

run_build_test_gate() {
  local report_dir="$CARBIDE_BUILD/test-reports"
  local report_stamp report_file
  local -a pipeline_status
  mkdir -p "$report_dir" || fail "Could not create test report directory: $report_dir"
  report_stamp=$(date -u +%Y%m%dT%H%M%SZ)
  report_file="$report_dir/next-build-$report_stamp-$BASHPID.log"
  log 'Running the required pinned-source test gate before image assembly.'
  bash "$CARBIDE_SOURCE/scripts/test-next-build.sh" \
    --carbide-source "$CARBIDE_SOURCE" \
    --mi50-source "$MI50_SOURCE" \
    --omnicortex-source "$OMNICORTEX_SOURCE" 2>&1 | tee "$report_file"
  pipeline_status=("${PIPESTATUS[@]}")
  [ "${pipeline_status[0]:-1}" -eq 0 ] || fail "Pre-build tests failed; see $report_file"
  [ "${pipeline_status[1]:-1}" -eq 0 ] || fail "Could not retain the pre-build test report: $report_file"
  printf '[carbide-local] Pre-build test report: %s\n' "$report_file"
}

verify_prefix_manifest() {
  local manifest="$BUILDER_ROOT/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest"
  local value
  [ -s "$manifest" ] || fail "ROCm prefix manifest is missing: $manifest. This launcher will not rebuild ROCm."
  value=$(sed -n 's/^ROCM_VER=//p' "$manifest" | sed -n '1p')
  [ "$value" = "${MI50_ROCM_VER:-6.3.3}" ] \
    || fail "ROCm prefix version mismatch: expected ${MI50_ROCM_VER:-6.3.3}, found ${value:-<missing>}."
  # The pinned core (mi50-arm 667cc20) builds with Armbian 3342199 and, through
  # PRIOR_ARMBIAN_REFS in scripts/mi50-prefix-provenance.py, still reuses a
  # prefix recorded under the previous framework db15c9e when its full input
  # digest matches. The ROCm cross-build reads nothing from Armbian. Image mode
  # repeats the authoritative check.
  value=$(sed -n 's/^ARMBIAN_REF=//p' "$manifest" | sed -n '1p')
  if [ -n "${MI50_ARMBIAN_REF:-}" ]; then
    [ "$value" = "$MI50_ARMBIAN_REF" ] \
      || fail "ROCm prefix Armbian ref mismatch: expected $MI50_ARMBIAN_REF, found ${value:-<missing>}."
  else
    case "$value" in
      3342199060c4d79079e2bca39b31ef089697429a|db15c9ea657a9723dfb62d0c862d17a33987d12a) ;;
      *) fail "ROCm prefix Armbian ref mismatch: found ${value:-<missing>}." ;;
    esac
  fi
  value=$(sed -n 's/^MI50_REPO_SHA=//p' "$manifest" | sed -n '1p')
  [[ "$value" =~ ^[0-9a-f]{40}$ ]] || fail 'ROCm prefix manifest has no valid original MI50_REPO_SHA.'
  value=$(sed -n 's/^PREFIX_INPUTS_SHA=//p' "$manifest" | sed -n '1p')
  [[ "$value" =~ ^[0-9a-f]{64}$ ]] || fail 'ROCm prefix manifest has no valid PREFIX_INPUTS_SHA.'
  log 'Prefix manifest shape/version check passed; image mode will verify the authoritative full input hash.'
}

case "$MODE" in
  status)
    log 'Source-only status check passed; no Docker action or build was started.' ;;
  test)
    run_build_test_gate
    log 'Required pinned-source tests passed; no patch or image build was started.' ;;
  preflight)
    preflight patch
    preflight image
    verify_prefix_manifest
    log 'Preflight passed; no build action was started.' ;;
  patch)
    preflight patch
    run_adapter patch || fail 'Armbian patch validation failed.'
    log 'Patch validation passed; no ROCm build or image assembly was run.' ;;
  image)
    preflight image
    verify_prefix_manifest
    run_build_test_gate
    run_adapter image --no-publish || fail 'Image-only assembly/audit failed.'
    ;;
  build)
    preflight patch
    preflight image
    verify_prefix_manifest
    run_build_test_gate
    run_adapter patch || fail 'Armbian patch validation failed; stopping before image assembly.'
    run_adapter image --no-publish || fail 'Image-only assembly/audit failed.'
    ;;
esac
