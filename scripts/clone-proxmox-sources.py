#!/usr/bin/env python3
"""Clone reviewed Proxmox GitHub and Git-service sources into a separate workspace.

This intentionally does not fork, push, fetch, reset, or modify existing
checkouts. The generated manifest records the exact source commits cloned.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

GITHUB_SOURCE_REPOSITORIES = (
    "ceph",
    "pve-manager",
    "pve-cluster",
    "pve-common",
    "pve-access-control",
    "pve-storage",
    "pve-http-server",
    "pve-guest-common",
    "pve-network",
    "pve-ha-manager",
    "pve-apiclient",
    "pve-container",
    "qemu-server",
    "pve-qemu",
    "pve-firewall",
    "proxmox-firewall",
    "lxc",
    "pve-lxc-syscalld",
    "pve-edk2-firmware",
    "proxmox-backup-qemu",
    "pxar",
    "proxmox-widget-toolkit",
    "pve-yew-mobile-gui",
    "pve-docs",
    "proxmox-i18n",
    "proxmox-yew-widget-toolkit",
    "proxmox-rs",
    "perlmod-rs",
    "proxmox-websocket-tunnel",
    "proxmox-mail-forward",
    "spiceterm",
    "vncterm",
)

# These eighteen source repositories are cloned from their canonical Proxmox
# Git-service URLs. pve-xtermjs and proxmox-perl-rs each contain multiple
# Debian source-package subdirectories.
ADDITIONAL_SOURCE_URLS = {
    "pve-xtermjs": "https://git.proxmox.com/git/pve-xtermjs.git",
    "proxmox-mini-journalreader": (
        "https://git.proxmox.com/git/proxmox-mini-journalreader.git"
    ),
    "novnc-pve": "https://git.proxmox.com/git/novnc-pve.git",
    "corosync-pve": "https://git.proxmox.com/git/corosync-pve.git",
    "kronosnet": "https://git.proxmox.com/git/kronosnet.git",
    "proxmox-perl-rs": "https://git.proxmox.com/git/proxmox-perl-rs.git",
    "proxmox-backup": "https://git.proxmox.com/git/proxmox-backup.git",
    "apparmor": "https://git.proxmox.com/git/apparmor.git",
    "fonts-font-logos": "https://git.proxmox.com/git/fonts-font-logos.git",
    "ifupdown2": "https://git.proxmox.com/git/ifupdown2.git",
    "extjs": "https://git.proxmox.com/git/extjs.git",
    "libjs-qrcodejs": "https://git.proxmox.com/git/libjs-qrcodejs.git",
    "proxmox-acme": "https://git.proxmox.com/git/proxmox-acme.git",
    "librados2-perl": "https://git.proxmox.com/git/librados2-perl.git",
    "lxcfs": "https://git.proxmox.com/git/lxcfs.git",
    "smartmontools": "https://git.proxmox.com/git/smartmontools.git",
    "proxmox-biome": "https://git.proxmox.com/git/proxmox-biome.git",
    "proxmox-wasm-builder": "https://git.proxmox.com/git/ui/proxmox-wasm-builder.git",
}
SOURCE_URLS = {
    **{
        name: f"https://github.com/proxmox/{name}.git"
        for name in GITHUB_SOURCE_REPOSITORIES
    },
    **ADDITIONAL_SOURCE_URLS,
}
SOURCE_REPOSITORIES = tuple(SOURCE_URLS)
SOURCE_PACKAGE_LAYOUTS = {
    "libproxmox-rs-perl": {
        "repository": "proxmox-perl-rs",
        "subdirectory": "common/pkg",
        "discovered_debian_source_version": "0.4.4",
        "version_changelog_commit": "7b0d1c06e24ca85148b7ae2dfd464b8772483a31",
        "status": "matches signed 2026-12-04 Trixie source version; nested common package source",
    },
    "libpve-rs-perl": {
        "repository": "proxmox-perl-rs",
        "subdirectory": "pve-rs",
        "discovered_debian_source_version": "0.16.8",
        "version_changelog_commit": "34cfa65acf5176fb54d6042acb1f732bc7e48c0f",
        "status": "matches signed 2026-12-04 Trixie source version; nested source package",
    },
    "proxmox-firewall-data": {
        "repository": "proxmox-firewall",
        "subdirectory": "proxmox-firewall-data",
        "discovered_debian_source_version": "0.1",
        "version_changelog_commit": "91cee4aab0af64212408b35522e73fd8f6082edb",
        "status": "matches signed 2026-12-04 Trixie source version; nested source package",
    },
    "pve-xtermjs": {
        "repository": "pve-xtermjs",
        "subdirectory": "xterm.js",
        "discovered_debian_source_version": "6.0.0-3",
        "version_changelog_commit": "83a17e9c32aa2e6a795b26f5412ca7256e115e1c",
        "status": "matches signed 2026-12-04 Trixie source version; exact changelog commit recorded in source map",
    },
    "proxmox-termproxy": {
        "repository": "pve-xtermjs",
        "subdirectory": "termproxy",
        "discovered_debian_source_version": "2.1.0",
        "version_changelog_commit": "e1ab45d3d60239e4ee3ba5058258ccdc34d6e43b",
        "status": "matches signed 2026-12-04 Trixie source version; exact changelog commit recorded in source map",
    },
    "libproxmox-rs-perl": {
        "repository": "proxmox-perl-rs",
        "subdirectory": "common/pkg",
        "discovered_debian_source_version": "0.4.4",
        "version_changelog_commit": "7b0d1c06e24ca85148b7ae2dfd464b8772483a31",
        "status": "matches signed 2026-12-04 Trixie source version; shared monorepo packaging subdirectory",
    },
    "libpve-rs-perl": {
        "repository": "proxmox-perl-rs",
        "subdirectory": "pve-rs",
        "discovered_debian_source_version": "0.16.8",
        "version_changelog_commit": "34cfa65acf5176fb54d6042acb1f732bc7e48c0f",
        "status": "matches signed 2026-12-04 Trixie source version; shared monorepo packaging subdirectory",
    },
}

MANIFEST_NAME = "proxmox-source-manifest.json"


class CloneError(RuntimeError):
    """An unsafe or unsuccessful source checkout operation."""


def source_url(name: str) -> str:
    try:
        return SOURCE_URLS[name]
    except KeyError as exc:
        raise CloneError(f"Unknown Proxmox source candidate: {name}") from exc


def validate_workspace(destination: Path) -> Path:
    workspace = destination.expanduser().resolve()
    carbide_root = Path(__file__).resolve().parents[1]
    if workspace == carbide_root or carbide_root in workspace.parents:
        raise CloneError(
            "Proxmox source clones must live outside the Carbide Git working tree"
        )
    return workspace


def canonical_git_url(url: str) -> str:
    value = url.strip()
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.removeprefix("git@github.com:")
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/").lower()


def run_git(args: list[str], *, cwd: Path | None = None,
            check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise CloneError(f"git {' '.join(args)} failed: {detail}")
    return result


def clone_command(name: str, destination: Path) -> list[str]:
    # Clone complete root history only. Submodules are initialized later in a
    # detached worktree at the selected package commit, never at floating HEAD.
    return ["clone", "--", source_url(name), str(destination)]


def inspect_gitlinks(path: Path, commit: str) -> list[dict[str, str]]:
    tree = run_git(
        ["ls-tree", "-r", "--full-tree", commit], cwd=path
    )
    if tree.returncode:
        raise CloneError(f"cannot inspect gitlinks at {commit}: {tree.stderr.strip()}")

    urls_by_path: dict[str, str] = {}
    modules = run_git(["config", "-f", ".gitmodules", "--list"], cwd=path, check=False)
    if modules.returncode == 0:
        section_values: dict[str, dict[str, str]] = {}
        for line in modules.stdout.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if not key.startswith("submodule."):
                continue
            section, field = key[len("submodule."):].rsplit(".", 1)
            section_values.setdefault(section, {})[field] = value
        for values in section_values.values():
            submodule_path = values.get("path")
            if submodule_path and values.get("url"):
                urls_by_path[submodule_path] = values["url"]

    status_by_path: dict[str, str] = {}
    status = run_git(["submodule", "status"], cwd=path, check=False)
    if status.returncode == 0:
        for line in status.stdout.splitlines():
            if not line:
                continue
            fields = line[1:].strip().split(None, 1)
            if len(fields) == 2:
                submodule_path = fields[1].split(" (", 1)[0]
                status_by_path[submodule_path] = line[0]

    records = []
    for line in tree.stdout.splitlines():
        if "\t" not in line:
            continue
        header, submodule_path = line.split("\t", 1)
        fields = header.split()
        if len(fields) != 3 or fields[0] != "160000":
            continue
        records.append({
            "path": submodule_path,
            "gitlink_commit": fields[2],
            "gitmodules_url": urls_by_path.get(submodule_path, ""),
            "checkout_status": status_by_path.get(submodule_path, "not-initialized-or-not-reported"),
        })
    return records


def inspect_checkout(path: Path, name: str) -> dict[str, Any]:
    if path.is_symlink() or not path.is_dir():
        raise CloneError(f"Checkout path is not a normal directory: {path}")
    inside = run_git(["rev-parse", "--is-inside-work-tree"], cwd=path)
    if inside.stdout.strip() != "true":
        raise CloneError(f"Existing path is not a Git checkout: {path}")

    origin_result = run_git(["remote", "get-url", "origin"], cwd=path)
    origin = origin_result.stdout.strip()
    expected = source_url(name)
    if canonical_git_url(origin) != canonical_git_url(expected):
        raise CloneError(
            f"{path} has origin {origin!r}, expected upstream {expected!r}; "
            "refusing to reuse or rewrite it"
        )

    commit = run_git(["rev-parse", "HEAD"], cwd=path).stdout.strip()
    branch_result = run_git(
        ["symbolic-ref", "--quiet", "--short", "HEAD"], cwd=path, check=False
    )
    branch = branch_result.stdout.strip() if branch_result.returncode == 0 else None
    dirty = bool(run_git(
        ["status", "--porcelain", "--untracked-files=all"], cwd=path
    ).stdout.strip())

    # Record gitlinks from the observed tip but do not initialize them here.
    # Build worktrees fetch the gitlinks from their exact package-version commit.
    submodules = inspect_gitlinks(path, commit)

    return {
        "repository": f"proxmox/{name}",
        "path": str(path),
        "origin": origin,
        "commit": commit,
        "branch": branch,
        "dirty": dirty,
        "submodules": submodules,
    }


def clone_source(name: str, workspace: Path) -> dict[str, Any]:
    target = workspace / name
    if target.exists() or target.is_symlink():
        print(f"  reuse existing checkout (no fetch/update): {target}")
        return inspect_checkout(target, name)

    # mkdir is an exclusive reservation: if another process/user creates the
    # path after our existence check, this fails instead of replacing it.
    target.mkdir()
    command = clone_command(name, target)
    result = subprocess.run(
        ["git", *command],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise CloneError(
            f"clone failed for proxmox/{name}: {detail}; the incomplete "
            f"destination was left in place for inspection: {target}"
        )
    return inspect_checkout(target, name)


def write_manifest(workspace: Path, records: dict[str, Any],
                   errors: dict[str, str]) -> Path:
    destination = workspace / MANIFEST_NAME
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "upstream_organization": "https://github.com/proxmox",
        "workspace": str(workspace),
        "selection_note": (
            "The 32 GitHub candidates plus 16 canonical Proxmox Git-service "
            "repositories form the full-history source inspection set. Root "
            "clones record, but do not initialize, their observed branch-tip "
            "submodule gitlinks. Exact package-version worktrees initialize "
            "submodules only at each selected source commit. This is not yet a "
            "closed or mutually compatible PVE source set."
        ),
        "sources": records,
        "errors": errors,
        "source_package_layouts": SOURCE_PACKAGE_LAYOUTS,
        "not_cloned_pending_source_resolution": [
            "proxmox-yew-widget-toolkit-assets",
        ],
    }
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, destination)
    return destination


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--destination",
        required=True,
        type=Path,
        help="directory on a large local volume; clones are created beneath it",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="show clone destinations without creating or modifying anything",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        choices=sorted(SOURCE_URLS),
        metavar="SOURCE",
        help="clone only these named source repositories (default: all candidates)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        workspace = validate_workspace(args.destination)
    except CloneError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    selected = args.only or list(SOURCE_REPOSITORIES)
    if len(selected) != len(set(selected)):
        print("ERROR: duplicate repository names in --only", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"Workspace: {workspace}")
        for index, name in enumerate(selected, start=1):
            print(f"{index:02d}/{len(selected):02d} {source_url(name)} -> {workspace / name}")
        return 0

    workspace.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(workspace).free
    print(f"Workspace: {workspace}")
    print(f"Free space before cloning: {free_bytes:,} bytes")

    records: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for index, name in enumerate(selected, start=1):
        print(f"[{index}/{len(selected)}] proxmox/{name}")
        try:
            record = clone_source(name, workspace)
            records[name] = record
            print(f"  HEAD {record['commit']}")
            if record["dirty"]:
                print("  WARNING: checkout contains local modifications")
            for submodule in record["submodules"]:
                print(f"  submodule {submodule['path']} {submodule['commit']}")
        except (CloneError, OSError) as exc:
            errors[name] = str(exc)
            print(f"  ERROR: {exc}", file=sys.stderr)

    manifest = write_manifest(workspace, records, errors)
    print(f"Manifest: {manifest}")
    print(f"Successful checkouts: {len(records)}/{len(selected)}")
    if errors:
        print("Failed repositories: " + ", ".join(errors), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
