#!/usr/bin/env bash
# Thin Carbide adapter for the pinned MI50 platform image builder.
set -u
set -o pipefail

fail() {
  printf '[carbide-image] ERROR: %s\n' "$*" >&2
  return 1
}

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || {
  fail "Run this adapter from inside a Carbide Git checkout."
  exit 1
}
PLATFORM="$ROOT/platform/mi50-arm"
BUILDER="$PLATFORM/scripts/run-mi50-resolute-image-local.sh"

if ! git -C "$PLATFORM" rev-parse --show-toplevel >/dev/null 2>&1; then
  fail "MI50 platform submodule is not initialized. Run: git submodule update --init platform/mi50-arm"
  exit 1
fi

EXPECTED=$(git -C "$ROOT" ls-tree HEAD -- platform/mi50-arm | awk '$1 == "160000" && $2 == "commit" {print $3}')
if [ -z "$EXPECTED" ]; then
  fail "Carbide HEAD does not contain a pinned platform/mi50-arm gitlink."
  exit 1
fi
ACTUAL=$(git -C "$PLATFORM" rev-parse HEAD) || {
  fail "Could not resolve the initialized MI50 platform submodule revision."
  exit 1
}
if [ "$ACTUAL" != "$EXPECTED" ]; then
  fail "MI50 platform checkout does not match the Carbide gitlink (expected $EXPECTED, got $ACTUAL). Run: git submodule update --init platform/mi50-arm"
  exit 1
fi

if [ ! -f "$BUILDER" ]; then
  fail "The pinned MI50 platform revision does not yet contain the reviewed local image builder. Update the gitlink only after the platform builder PR passes exact-head CI."
  exit 1
fi

bash "$BUILDER" "$@"
status=$?
if [ "$status" -ne 0 ]; then
  printf '[carbide-image] Platform build exited with status %s.\n' "$status" >&2
  exit "$status"
fi
