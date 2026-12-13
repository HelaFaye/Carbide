#!/usr/bin/env bash
# Thin Carbide adapter for the pinned MI50 platform image builder.
set -u
set -o pipefail

fail() {
  printf '[carbide-image] ERROR: %s\n' "$*" >&2
  exit 1
}

usage() {
  cat <<'USAGE'
Usage: bash image/build-platform-base.sh [--platform-source DIR] [all|rocm|image|patch] [builder options...]

Select the platform source with either:
  --platform-source DIR       Use a separate local MI50 checkout for this run.
  MI50_PLATFORM_SOURCE_DIR    Environment-variable equivalent.

The selected checkout must be at the exact MI50 gitlink commit recorded by
the current Carbide HEAD. The default remains platform/mi50-arm.
USAGE
}

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || fail "Run this adapter from inside a Carbide Git checkout."

SOURCE_DIR=${MI50_PLATFORM_SOURCE_DIR:-"$ROOT/platform/mi50-arm"}
CLI_SOURCE_SET=0
BUILDER_ARGS=()

while [ "$#" -gt 0 ]; do
  case "$1" in
    --platform-source)
      [ "$#" -ge 2 ] || fail "--platform-source requires a directory."
      [ "$CLI_SOURCE_SET" -eq 0 ] || fail "Specify --platform-source only once."
      SOURCE_DIR=$2
      CLI_SOURCE_SET=1
      shift 2
      ;;
    --platform-source=*)
      [ "$CLI_SOURCE_SET" -eq 0 ] || fail "Specify --platform-source only once."
      SOURCE_DIR=${1#*=}
      [ -n "$SOURCE_DIR" ] || fail "--platform-source requires a directory."
      CLI_SOURCE_SET=1
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      BUILDER_ARGS+=("$1")
      shift
      ;;
  esac
done

[ -d "$SOURCE_DIR" ] || fail "MI50 source directory does not exist: $SOURCE_DIR"
SOURCE_DIR=$(cd "$SOURCE_DIR" 2>/dev/null && pwd -P) || fail "Could not resolve MI50 source directory."

SOURCE_ROOT=$(git -C "$SOURCE_DIR" rev-parse --show-toplevel 2>/dev/null) \
  || fail "MI50 source is not a Git checkout: $SOURCE_DIR"
[ "$SOURCE_ROOT" = "$SOURCE_DIR" ] \
  || fail "Pass the MI50 repository root, not a subdirectory: $SOURCE_DIR"

EXPECTED=$(git -C "$ROOT" ls-tree HEAD -- platform/mi50-arm \
  | awk '$1 == "160000" && $2 == "commit" {print $3}')
[ -n "$EXPECTED" ] || fail "Carbide HEAD does not contain a pinned platform/mi50-arm gitlink."

ACTUAL=$(git -C "$SOURCE_DIR" rev-parse HEAD) \
  || fail "Could not resolve the MI50 source revision at $SOURCE_DIR."
if [ "$ACTUAL" != "$EXPECTED" ]; then
  fail "MI50 source does not match the Carbide gitlink (expected $EXPECTED, got $ACTUAL). Update the Carbide gitlink in a reviewed commit before building."
fi

BUILDER="$SOURCE_DIR/scripts/run-mi50-resolute-image-local.sh"
if [ ! -f "$BUILDER" ]; then
  fail "The pinned MI50 platform revision does not yet contain the reviewed local image builder (scripts/run-mi50-resolute-image-local.sh)."
fi

printf '[carbide-image] MI50 source: %s\n' "$SOURCE_DIR"
printf '[carbide-image] MI50 commit: %s\n' "$ACTUAL"
# The v1 ROCm prefix hash included the original submodule's absolute pathname.
# Pass that path label only after confirming SOURCE_DIR matches the immutable
# gitlink above; the MI50 verifier still checks exact legacy source/hash inputs.
MI50_PREFIX_LEGACY_SOURCE_LABEL="$ROOT/platform/mi50-arm" \
  bash "$BUILDER" "${BUILDER_ARGS[@]}"
status=$?
if [ "$status" -ne 0 ]; then
  printf '[carbide-image] Platform build exited with status %s.\n' "$status" >&2
  exit "$status"
fi
