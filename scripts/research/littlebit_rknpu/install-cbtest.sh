#!/usr/bin/env bash
# Install the six-character "cbtest" command for the current user.
set -uo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/rknn_matmul_api_demo_Linux" >&2
  exit 2
fi
DEMO_DIR="$(cd -- "$1" 2>/dev/null && pwd -P)" || {
  echo "install-cbtest: demo directory does not exist: $1" >&2
  exit 2
}
if [[ ! -x "$DEMO_DIR/rknn_matmul_api_demo" || ! -d "$DEMO_DIR/lib" ]]; then
  echo "install-cbtest: expected executable rknn_matmul_api_demo and lib/ in $DEMO_DIR" >&2
  exit 2
fi

SELF="$(readlink -f -- "${BASH_SOURCE[0]}")" || exit 2
SCRIPT_DIR="$(cd -- "$(dirname -- "$SELF")" && pwd -P)"
REPO="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null)" || {
  echo "install-cbtest: run this from a complete Carbide checkout" >&2
  exit 2
}
# GitHub's contents API stores new files as non-executable. Make the checked-out
# launcher executable before linking it into PATH.
chmod 755 "$SCRIPT_DIR/cbtest" || {
  echo "install-cbtest: cannot mark launcher executable" >&2
  exit 2
}
BIN_DIR="${HOME}/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/carbide"
TARGET="$BIN_DIR/cbtest"
mkdir -p -- "$BIN_DIR" "$CONFIG_DIR" || exit 2

if [[ -e "$TARGET" || -L "$TARGET" ]]; then
  if [[ "$(readlink -f -- "$TARGET" 2>/dev/null || true)" != "$SCRIPT_DIR/cbtest" ]]; then
    echo "install-cbtest: refusing to replace existing command: $TARGET" >&2
    exit 2
  fi
else
  ln -s -- "$SCRIPT_DIR/cbtest" "$TARGET" || exit 2
fi

TMP="$CONFIG_DIR/hwtest.conf.tmp.$$"
printf 'rknn_demo_dir=%s\n' "$DEMO_DIR" > "$TMP" || exit 2
chmod 600 "$TMP"
mv -f -- "$TMP" "$CONFIG_DIR/hwtest.conf" || exit 2

echo "Installed: $TARGET"
echo "Rockchip demo: $DEMO_DIR"
case ":$PATH:" in
  *":$BIN_DIR:"*) echo "Ready: run 'cbtest' from any terminal." ;;
  *) echo "Add this to your shell startup file, then open a new terminal:"
     echo '  export PATH="$HOME/.local/bin:$PATH"'
     echo "Then run: cbtest" ;;
esac
