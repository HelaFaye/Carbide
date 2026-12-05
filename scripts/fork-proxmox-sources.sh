#!/usr/bin/env bash
# Create the initial, reviewed Proxmox VE source forks under HelaFaye.
# Dry-run is the default. Pass --apply to create missing GitHub forks.
# This mirrors source repositories only; it does not clone or modify them.

usage() {
  printf '%s\n' \
    "Usage: bash scripts/fork-proxmox-sources.sh [--dry-run|--apply]" \
    "" \
    "Default: report the planned forks without changing GitHub." \
    "--apply: create missing HelaFaye forks, default branch only." \
    "" \
    "Requires GitHub CLI (gh), an authenticated HelaFaye account, and fork" \
    "permissions. See docs/PROXMOX-SOURCE-FORKS.md for scope and exceptions."
}

main() {
  local MODE="dry-run"
  local LOGIN PARENT SOURCE TARGET name
  local FAILURES=0 CREATED=0 EXISTING=0
  local -a REPOS

  while (($#)); do
    case "$1" in
      --dry-run)
        MODE="dry-run"
        ;;
      --apply)
        MODE="apply"
        ;;
      --help|-h)
        usage
        return 0
        ;;
      *)
        printf 'ERROR: unknown argument: %s\n' "$1" >&2
        usage >&2
        return 2
        ;;
    esac
    shift
  done

  REPOS=(
    pve-manager
    pve-cluster
    pve-common
    pve-storage
    pve-access-control
    pve-container
    qemu-server
    pve-qemu
    pve-firewall
    proxmox-firewall
    pve-ha-manager
    pve-network
    pve-http-server
    pve-guest-common
    proxmox-widget-toolkit
    proxmox-rs
    proxmox-perl-rs
    perlmod-rs
    pve-apiclient
    pve-yew-mobile-gui
    pve-xtermjs
    pve-docs
    proxmox-i18n
    proxmox-yew-widget-toolkit
    lxc
    pve-lxc-syscalld
    pve-edk2-firmware
    proxmox-backup-qemu
    pxar
    proxmox-mail-forward
    proxmox-websocket-tunnel
    spiceterm
    vncterm
  )

  if [[ "$MODE" == "dry-run" ]]; then
    printf 'Dry run: %d initial source forks would be checked/created under HelaFaye.\n' "\${#REPOS[@]}"
    printf '%s\n' "No GitHub changes will be made. Run with --apply after reviewing docs/PROXMOX-SOURCE-FORKS.md."
    for name in "\${REPOS[@]}"; do
      printf '  proxmox/%s -> HelaFaye/%s\n' "$name" "$name"
    done
    return 0
  fi

  if ! command -v gh >/dev/null 2>&1; then
    printf '%s\n' "ERROR: GitHub CLI (gh) is required." >&2
    return 1
  fi

  if ! gh auth status >/dev/null 2>&1; then
    printf '%s\n' "ERROR: gh is not authenticated. Run 'gh auth login' first." >&2
    return 1
  fi

  LOGIN="$(gh api user --jq '.login' 2>/dev/null)"
  if [[ "$LOGIN" != "HelaFaye" ]]; then
    printf 'ERROR: authenticated GitHub user is %s, expected HelaFaye.\n' "\${LOGIN:-<unknown>}" >&2
    return 1
  fi

  for name in "\${REPOS[@]}"; do
    SOURCE="proxmox/$name"
    TARGET="HelaFaye/$name"

    if gh repo view "$TARGET" --json name >/dev/null 2>&1; then
      PARENT="$(gh api "repos/$TARGET" --jq '.parent.full_name // empty' 2>/dev/null)"
      if [[ "$PARENT" == "$SOURCE" ]]; then
        printf 'EXISTS: %s is already a direct fork of %s\n' "$TARGET" "$SOURCE"
        EXISTING=$((EXISTING + 1))
      else
        printf 'ERROR: %s already exists but is not a direct fork of %s\n' "$TARGET" "$SOURCE" >&2
        FAILURES=$((FAILURES + 1))
      fi
      continue
    fi

    printf 'FORK: %s -> %s\n' "$SOURCE" "$TARGET"
    if gh repo fork "$SOURCE" --clone=false --default-branch-only; then
      PARENT="$(gh api "repos/$TARGET" --jq '.parent.full_name // empty' 2>/dev/null)"
      if [[ "$PARENT" == "$SOURCE" ]]; then
        printf 'CREATED: %s\n' "$TARGET"
        CREATED=$((CREATED + 1))
      else
        printf 'ERROR: could not verify %s parent (reported: %s)\n' "$TARGET" "\${PARENT:-<none>}" >&2
        FAILURES=$((FAILURES + 1))
      fi
    else
      printf 'ERROR: gh repo fork failed for %s\n' "$SOURCE" >&2
      FAILURES=$((FAILURES + 1))
    fi
  done

  printf '\nFork summary: created=%d existing=%d failures=%d\n' "$CREATED" "$EXISTING" "$FAILURES"
  if ((FAILURES > 0)); then
    return 1
  fi
  return 0
}

main "$@"
