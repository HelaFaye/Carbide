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

# These sixteen source repositories are cloned from their canonical Proxmox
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

RECURSIVE_SUBMODULE_REPOSITORIES = {"pve-qemu", "proxmox-i18n"}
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
    args = ["clone"]
    if name in RECURSIVE_SUBMODULE_REPOSITORIES:
        args.append("--recurse-submodules")
    args.extend(["--", source_url(name), str(destination)])
    return args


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

    submodules: list[dict[str, str]] = []
    if name in RECURSIVE_SUBMODULE_REPOSITORIES:
        status = run_git(["submodule", "status", "--recursive"], cwd=path)
        lines = [line for line in status.stdout.splitlines() if line.strip()]
        if not lines or any(line[0] in "-+U" for line in lines):
            raise CloneError(
                f"{name} has an uninitialized, mismatched, or conflicted submodule; "
                "inspect it manually rather than changing an existing checkout"
            )
        for line in lines:
            fields = line[1:].strip().split()
            if len(fields) < 2:
                raise CloneError(
                    f"{name} returned an invalid recursive submodule status line: {line!r}"
                )
            expected_commit, submodule_name = fields[0], fields[1]
            submodule_path = path / submodule_name
            if submodule_path.is_symlink() or not submodule_path.is_dir():
                raise CloneError(
                    f"{name}/{submodule_name} is not an initialized normal directory"
                )
            actual_commit = run_git(
                ["rev-parse", "HEAD"], cwd=submodule_path
            ).stdout.strip()
            if actual_commit != expected_commit:
                raise CloneError(
                    f"{name}/{submodule_name} is at {actual_commit}, expected gitlink "
                    f"{expected_commit}; refusing to checkout or reset it"
                )
            submodule_origin = run_git(
                ["remote", "get-url", "origin"], cwd=submodule_path
            ).stdout.strip()
            submodule_dirty = run_git(
                ["status", "--porcelain", "--untracked-files=all"], cwd=submodule_path
            ).stdout.strip()
            if submodule_dirty:
                raise CloneError(
                    f"{name}/{submodule_name} contains local modifications; "
                    "inspect it manually"
                )
            submodules.append({
                "path": submodule_name,
                "origin": submodule_origin,
                "commit": actual_commit,
            })

        if name == "pve-qemu":
            qemu = next((row for row in submodules if row["path"] == "qemu"), None)
            expected_qemu = "https://github.com/proxmox/mirror_qemu.git"
            if qemu is None or canonical_git_url(qemu["origin"]) != canonical_git_url(expected_qemu):
                actual = qemu["origin"] if qemu else "<missing>"
                raise CloneError(
                    f"pve-qemu/qemu origin is {actual!r}, expected "
                    f"{expected_qemu!r}; refusing to rewrite the nested remote"
                )
        elif name == "proxmox-i18n":
            required_paths = {
                "pmg-gui", "pmg-yew-quarantine-gui", "proxmox-backup",
                "proxmox-datacenter-manager", "proxmox-widget-toolkit",
                "proxmox-yew-comp", "proxmox-yew-widget-toolkit",
                "pve-manager", "pve-yew-mobile-gui",
            }
            present_paths = {row["path"] for row in submodules}
            missing = sorted(required_paths - present_paths)
            if missing:
                raise CloneError(
                    "proxmox-i18n is missing pinned translation submodules: "
                    + ", ".join(missing)
                })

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
            "repositories form the package source inspection set. pve-qemu and "
            "proxmox-i18n recursively retain their exact Git submodule gitlinks. "
            "This is not yet a closed or mutually compatible PVE source set."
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
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        workspace = validate_workspace(args.destination)
    except CloneError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    selected = list(SOURCE_REPOSITORIES)

    if args.dry_run:
        print(f"Workspace: {workspace}")
        for index, name in enumerate(selected, start=1):
            suffix = " (recursive submodules)" if name in RECURSIVE_SUBMODULE_REPOSITORIES else ""
            print(f"{index:02d}/{len(selected):02d} {source_url(name)} -> {workspace / name}{suffix}")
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
