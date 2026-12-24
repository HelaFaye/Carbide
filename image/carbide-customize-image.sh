#!/usr/bin/env bash
# Carbide's image layer, run by the MI50 core customizer inside the image
# chroot after the core (MI50 downstream hook contract). It installs the pinned
# OmniCortex workbench, its core Python environment and its installer.
# Services are not enabled here: the gateway and engine are not in the image yet.
set -euo pipefail

RELEASE=${1:-}
LINUXFAMILY=${2:-}
BOARD=${3:-}
BUILD_DESKTOP=${4:-}
ROOTFS=${CARBIDE_ROOTFS:-/}
APT_GET=${CARBIDE_APT_GET:-apt-get}
PYTHON=${CARBIDE_PYTHON:-python3}

PAYLOAD_NAME="mi50-downstream-payload-carbide-omnicortex-src.tar"
OC_DIR="$ROOTFS/opt/carbide/omnicortex"
VENV_DIR="$ROOTFS/opt/carbide/venv-omnicortex"
SETUP_BIN="$ROOTFS/usr/local/bin/omnicortex-setup"

fail() { printf '[carbide] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[carbide] %s\n' "$*"; }

PAYLOAD="$ROOTFS/tmp/overlay/$PAYLOAD_NAME"
[[ -f "$PAYLOAD" && ! -L "$PAYLOAD" && -s "$PAYLOAD" ]] \
  || fail "OmniCortex source payload is missing or unsafe: $PAYLOAD"
[[ ! -e "$OC_DIR" ]] || fail "$OC_DIR already exists; refusing to overlay a second OmniCortex source."

export DEBIAN_FRONTEND=noninteractive
"$APT_GET" install -y --no-install-recommends python3 python3-venv python3-pip \
  || fail "could not install python3, python3-venv and python3-pip"

# Extract the git-archive tarball after checking every member stays inside the
# target, and read the OmniCortex commit git archive records in the tar header.
mkdir -p "$OC_DIR"
OC_COMMIT=$("$PYTHON" - "$PAYLOAD" "$OC_DIR" <<'PY'
import posixpath, re, sys, tarfile
from pathlib import PurePosixPath
archive, dest = sys.argv[1:]
with tarfile.open(archive) as tar:
    commit = tar.pax_headers.get("comment", "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit("payload is not a git archive of an exact OmniCortex commit")
    for m in tar.getmembers():
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts:
            raise SystemExit(f"unsafe path in OmniCortex payload: {m.name}")
        if not (m.isdir() or m.isfile() or m.issym()):
            raise SystemExit(f"unsupported member in OmniCortex payload: {m.name}")
        if m.issym():
            target = posixpath.normpath(posixpath.join(str(p.parent), m.linkname))
            if m.linkname.startswith("/") or target == ".." or target.startswith("../"):
                raise SystemExit(f"symlink escapes the OmniCortex tree: {m.name} -> {m.linkname}")
    tar.extractall(dest, filter="data")
print(commit)
PY
) || fail "OmniCortex payload failed verification"
[[ -f "$OC_DIR/scripts/install_product.py" && -f "$OC_DIR/requirements-core.txt" ]] \
  || fail "OmniCortex payload has no installer (scripts/install_product.py) or requirements-core.txt"
printf '%s\n' "$OC_COMMIT" > "$OC_DIR/.carbide-omnicortex-commit"
# OmniCortex v0.1.2 and later carry their project version in VERSION.
OC_VERSION=unversioned
if [ -e "$OC_DIR/VERSION" ]; then
  [ -f "$OC_DIR/VERSION" ] && [ ! -L "$OC_DIR/VERSION" ] || fail "OmniCortex VERSION is not a regular file"
  OC_VERSION=$(tr -d '[:space:]' < "$OC_DIR/VERSION")
  [[ "$OC_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "OmniCortex VERSION is not X.Y.Z: $OC_VERSION"
fi
[ "$(id -u)" -ne 0 ] || chown -R root:root "$OC_DIR"
chmod -R u=rwX,go=rX "$OC_DIR"
log "Installed OmniCortex $OC_VERSION ($OC_COMMIT) at /opt/carbide/omnicortex."

# The core Studio environment, without PyTorch: the same requirements-core.txt
# OmniCortex's installer uses for its no-torch install.
"$PYTHON" -m venv "$VENV_DIR" || fail "could not create $VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --no-cache-dir --disable-pip-version-check \
  -r "$OC_DIR/requirements-core.txt" || fail "could not install OmniCortex core requirements"
"$VENV_DIR/bin/python" -c "import ${CARBIDE_OC_IMPORT_CHECK:-numpy, transformers, gguf, jinja2}" \
  || fail "OmniCortex core environment does not import"
log "Built the OmniCortex core environment at /opt/carbide/venv-omnicortex."

# A per-user entry point to OmniCortex's own installer: the image's copy is
# read-only, so it is copied to the user's home on first use.
mkdir -p "$(dirname "$SETUP_BIN")"
cat > "$SETUP_BIN" <<'SETUP'
#!/usr/bin/env bash
# Install or update OmniCortex for this user from the copy in the Carbide image.
# Any arguments go to OmniCortex's installer, for example:
#   omnicortex-setup --profile studio --yes --torch none
#   omnicortex-setup --deploy proxmox --ctid 101
#   omnicortex-setup --version      # the OmniCortex version and commit in this image
set -euo pipefail
src=/opt/carbide/omnicortex
version() {
  local v=unversioned
  [ -f "$1/VERSION" ] && v=$(tr -d '[:space:]' < "$1/VERSION")
  printf 'OmniCortex %s (commit %s)\n' "$v" "$(cat "$1/.carbide-omnicortex-commit")"
}
if [ "${1:-}" = "--version" ]; then
  version "$src"
  exit 0
fi
dest=${OMNICORTEX_HOME:-$HOME/OmniCortex}
if [ "$(id -u)" -eq 0 ] && [ -z "${OMNICORTEX_HOME:-}" ] && [ "${1:-}" != "--deploy" ]; then
  echo "omnicortex-setup: run this as your normal user (it installs into your home), or set OMNICORTEX_HOME." >&2
  exit 2
fi
if [ ! -e "$dest" ]; then
  cp -a "$src" "$dest"
  echo "Copied $(version "$src") to $dest"
elif [ ! -f "$dest/scripts/install_product.py" ]; then
  echo "omnicortex-setup: $dest exists but is not an OmniCortex checkout; set OMNICORTEX_HOME." >&2
  exit 2
fi
cd "$dest"
exec python3 scripts/install_product.py "$@"
SETUP
chmod 0755 "$SETUP_BIN"
log "Installed omnicortex-setup for release=$RELEASE family=$LINUXFAMILY board=$BOARD desktop=$BUILD_DESKTOP."
