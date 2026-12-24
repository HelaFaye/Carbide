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

# Carbide's own image layer: the pinned OmniCortex workbench and its installer,
# staged through the MI50 core's hash-verified downstream hook and payload
# contract. It applies to image-producing modes only (all, image).
MODE=""
for arg in "${BUILDER_ARGS[@]}"; do
  case "$arg" in
    all|image|rocm|patch) MODE=$arg; break ;;
  esac
done
OMNICORTEX_PIN=$(git -C "$ROOT" ls-tree HEAD -- workbench/omnicortex \
  | awk '$1 == "160000" && $2 == "commit" {print $3}')
if { [ "$MODE" = all ] || [ "$MODE" = image ]; } && [ -n "$OMNICORTEX_PIN" ]; then
  HOOK_PATH="image/carbide-customize-image.sh"
  [ -f "$ROOT/$HOOK_PATH" ] || fail "Carbide image layer hook is missing: $HOOK_PATH"
  DIRTY=$(git -C "$ROOT" status --porcelain --untracked-files=all)
  [ -z "$DIRTY" ] \
    || fail "Carbide checkout has uncommitted changes; the image layer must come from a clean, committed tree: $(printf '%s' "$DIRTY" | head -5 | tr '\n' ' ')"
  CARBIDE_ORIGIN=$(git -C "$ROOT" remote get-url origin 2>/dev/null) \
    || fail "Carbide checkout has no origin remote; the image layer records its exact source repository."
  OMNICORTEX_DIR=${OMNICORTEX_SOURCE_DIR:-"$ROOT/workbench/omnicortex"}
  git -C "$OMNICORTEX_DIR" cat-file -e "$OMNICORTEX_PIN^{commit}" 2>/dev/null \
    || fail "OmniCortex commit $OMNICORTEX_PIN (the Carbide gitlink) is not available in $OMNICORTEX_DIR; set OMNICORTEX_SOURCE_DIR to a clone that has it."
  PAYLOAD_DIR=${MI50_BUILDER_ROOT:+$MI50_BUILDER_ROOT/artifacts/carbide-omnicortex}
  if [ -z "$PAYLOAD_DIR" ]; then
    PAYLOAD_DIR=$(mktemp -d) || fail "Could not create a staging directory for the OmniCortex payload."
  fi
  mkdir -p "$PAYLOAD_DIR" || fail "Could not create $PAYLOAD_DIR"
  PAYLOAD="$PAYLOAD_DIR/omnicortex-$OMNICORTEX_PIN.tar"
  git -C "$OMNICORTEX_DIR" archive --format=tar -o "$PAYLOAD.tmp" "$OMNICORTEX_PIN" \
    || fail "Could not archive OmniCortex $OMNICORTEX_PIN."
  mv -f "$PAYLOAD.tmp" "$PAYLOAD" || fail "Could not stage $PAYLOAD"
  export MI50_DOWNSTREAM_ID=carbide
  export MI50_DOWNSTREAM_ROOT="$ROOT"
  export MI50_DOWNSTREAM_REPOSITORY="$CARBIDE_ORIGIN"
  MI50_DOWNSTREAM_COMMIT=$(git -C "$ROOT" rev-parse HEAD) || fail "Could not resolve Carbide HEAD."
  export MI50_DOWNSTREAM_COMMIT
  export MI50_DOWNSTREAM_HOOK_PATH="$HOOK_PATH"
  MI50_DOWNSTREAM_HOOK_SHA256=$(sha256sum "$ROOT/$HOOK_PATH" | awk '{print $1}')
  export MI50_DOWNSTREAM_HOOK_SHA256
  export MI50_DOWNSTREAM_PAYLOAD_PATH="$PAYLOAD"
  export MI50_DOWNSTREAM_PAYLOAD_NAME="carbide-omnicortex-src.tar"
  MI50_DOWNSTREAM_PAYLOAD_SHA256=$(sha256sum "$PAYLOAD" | awk '{print $1}')
  export MI50_DOWNSTREAM_PAYLOAD_SHA256
  printf '[carbide-image] Image layer: Carbide %s with OmniCortex %s (payload SHA-256 %s)\n' \
    "$MI50_DOWNSTREAM_COMMIT" "$OMNICORTEX_PIN" "$MI50_DOWNSTREAM_PAYLOAD_SHA256"
fi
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
