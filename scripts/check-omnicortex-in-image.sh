#!/usr/bin/env bash
# Run the OmniCortex installer inside a built Carbide image's own ARM64 userland,
# without booting it or changing it: systemd-nspawn with a temporary overlay
# (all writes are discarded) and QEMU user emulation on an x86-64 build host.
#
#   sudo scripts/check-omnicortex-in-image.sh IMAGE.img OMNICORTEX_CLONE [COMMIT]
#
# COMMIT defaults to Carbide's workbench/omnicortex gitlink. The image's network
# access is the host's (pip and apt download packages). Read-only for the image
# file and for both repositories; it never writes to a disk, flashes or loads
# kernel modules.
set -u
set -o pipefail

fail() { printf '[omnicortex-image-check] ERROR: %s\n' "$*" >&2; exit 2; }
log() { printf '[omnicortex-image-check] %s\n' "$*"; }

[ "$#" -ge 2 ] && [ "$#" -le 3 ] || fail "usage: sudo $0 IMAGE.img OMNICORTEX_CLONE [COMMIT]"
IMAGE=$(realpath -e -- "$1" 2>/dev/null) || fail "image not found: $1"
OC_REPO=$(realpath -e -- "$2" 2>/dev/null) || fail "OmniCortex clone not found: $2"
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
COMMIT=${3:-$(git -C "$ROOT" ls-tree HEAD -- workbench/omnicortex | awk '$1 == "160000" {print $3}')}
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || fail "no exact OmniCortex commit (pass one, or run from a Carbide checkout with the gitlink)"
[ "$(id -u)" -eq 0 ] || fail "run with sudo: systemd-nspawn needs root to open the image."
command -v systemd-nspawn >/dev/null || fail "systemd-nspawn is missing (systemd-container)."
if [ "$(uname -m)" != aarch64 ]; then
  [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] \
    || fail "no qemu-aarch64 binfmt handler: install qemu-user-static (with binfmt) to run the ARM64 userland."
fi
git -C "$OC_REPO" cat-file -e "$COMMIT^{commit}" 2>/dev/null || fail "commit $COMMIT is not in $OC_REPO"

WORK=$(mktemp -d) || fail "could not create a work directory"
trap 'rm -rf -- "$WORK"' EXIT
git -C "$OC_REPO" archive --format=tar -o "$WORK/omnicortex.tar" "$COMMIT" || fail "git archive failed"
cat > "$WORK/inner.sh" <<'INNER'
#!/bin/bash
set -u
pass=0; failn=0
result() { if [ "$2" -eq 0 ]; then echo "PASS: $1"; pass=$((pass+1)); else echo "FAIL: $1 (exit $2)"; failn=$((failn+1)); fi; }
. /etc/os-release
echo "image: $PRETTY_NAME, $(uname -m), $(python3 --version 2>&1)"
getent hosts ports.ubuntu.com >/dev/null && echo "DNS: ok" || echo "DNS: cannot resolve ports.ubuntu.com"
mkdir -p /root/OmniCortex && tar -xf /mnt/check/omnicortex.tar -C /root/OmniCortex
cd /root/OmniCortex || exit 2
echo "--- installer --check on the image as built"
python3 scripts/install_product.py --check --torch none; echo "(installer --check exit $? on the image as built; informational)"
if ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
  echo "--- the image lacks python3-venv; installing it as the installer's note says"
  apt-get update -qq && apt-get install -y -qq python3-venv >/dev/null; result "python3-venv install" $?
fi
echo "--- full Studio install (no PyTorch)"
python3 scripts/install_product.py --yes --torch none --no-shortcut --no-browser; result "Studio install" $?
if [ ! -x venv/bin/python ]; then
  echo "no Studio environment was created; skipping the import and serve checks"
  failn=$((failn+2))
else
venv/bin/python -c 'import numpy, transformers, gguf, jinja2, sklearn, pandas; print("imports ok")'
result "core imports" $?
echo "--- Studio serves on loopback"
venv/bin/python viz/studio.py --host 127.0.0.1 --port 7999 >/tmp/studio.log 2>&1 &
sp=$!
ok=1
for _ in $(seq 1 90); do
  if venv/bin/python - <<'PY' 2>/dev/null; then ok=0; break; fi
import urllib.request, urllib.error
try:
    urllib.request.urlopen("http://127.0.0.1:7999/", timeout=2)
except urllib.error.HTTPError as e:
    raise SystemExit(0 if e.code in (401, 403) else 1)
PY
  sleep 2
done
kill "$sp" 2>/dev/null; wait "$sp" 2>/dev/null
[ "$ok" -eq 0 ] || tail -20 /tmp/studio.log
result "Studio answers on 127.0.0.1:7999" $ok
fi
echo "--- --deploy proxmox on a board without Proxmox VE must stop and name Carbide"
out=$(python3 scripts/install_product.py --deploy proxmox --check 2>&1); rc=$?
echo "$out" | tail -3
if [ "$rc" -eq 2 ] && echo "$out" | grep -q "Carbide"; then result "proxmox path fails closed" 0; else result "proxmox path fails closed" 1; fi
echo "SUMMARY: $pass passed, $failn failed"
[ "$failn" -eq 0 ]
INNER
chmod +x "$WORK/inner.sh"

log "image: $IMAGE"
log "OmniCortex: $COMMIT (from $OC_REPO)"
systemd-nspawn --quiet --image="$IMAGE" --volatile=overlay --resolv-conf=replace-host \
  --bind-ro="$WORK:/mnt/check" --setenv=DEBIAN_FRONTEND=noninteractive \
  /bin/bash /mnt/check/inner.sh
status=$?
log "finished with status $status; the image file was not modified"
exit "$status"
