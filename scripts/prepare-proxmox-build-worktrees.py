#!/usr/bin/env python3
"""Prepare immutable source-version worktrees for selected Proxmox package builds.

The source workspace contains full-history inspection clones. This tool creates
separate detached worktrees at each exact package changelog-version commit,
then initializes the submodule gitlinks recorded by that commit. It does not
checkout, reset, fetch, or modify the inspection clones' working trees.

Submodule network access is performed only for the exact selected build commit.
Each resulting worktree and every recursive submodule commit/origin is retained
in a manifest. Failed worktrees are left in place for inspection, never deleted.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = "proxmox-build-worktree-manifest.json"
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SAFE_COMPONENT_RE = re.compile(r"^[A-Za-z0-9.+:~_-]+$")


class WorktreeError(RuntimeError):
    """A source clone, revision or worktree failed validation."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorktreeError(f"cannot read JSON input {path}: {exc}") from exc


def git(root: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return result


def require_git(root: Path, *args: str, timeout: int = 120) -> str:
    result = git(root, *args, timeout=timeout)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise WorktreeError(f"git {' '.join(args)} failed in {root}: {detail}")
    return result.stdout.strip()


def canonical_git_url(url: str) -> str:
    value = url.strip()
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.removeprefix("git@github.com:")
    if value.startswith("git://"):
        value = "https://" + value.removeprefix("git://")
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/").lower()


def common_git_dir(root: Path) -> Path:
    value = require_git(root, "rev-parse", "--git-common-dir")
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def validate_external_paths(source_workspace: Path, build_workspace: Path) -> None:
    repo_root = REPO_ROOT.resolve()
    if source_workspace == repo_root or repo_root in source_workspace.parents:
        raise WorktreeError("source workspace must be outside the Carbide checkout")
    if build_workspace == repo_root or repo_root in build_workspace.parents:
        raise WorktreeError("build worktree workspace must be outside the Carbide checkout")
    if source_workspace.is_symlink() or not source_workspace.is_dir():
        raise WorktreeError("source workspace must already exist as a normal directory")
    if build_workspace.is_symlink():
        raise WorktreeError("build worktree workspace must not be a symlink")


def validate_source_entry(source: dict[str, Any]) -> tuple[str, str, str, str, str]:
    name = source.get("source_package")
    version = source.get("source_version")
    repository = source.get("source_repository")
    origin = source.get("source_origin")
    commit = source.get("source_revision")
    if not all(isinstance(item, str) and item for item in (
        name, version, repository, origin, commit
    )):
        raise WorktreeError("mapped source entry lacks package, version, repository, origin or revision")
    if not SAFE_COMPONENT_RE.fullmatch(name) or not SAFE_COMPONENT_RE.fullmatch(version):
        raise WorktreeError(f"unsafe source package/version path component: {name} {version}")
    if not SAFE_COMPONENT_RE.fullmatch(repository):
        raise WorktreeError(f"unsafe source repository path component: {repository}")
    if not COMMIT_RE.fullmatch(commit):
        raise WorktreeError(f"{name}: source revision is not a full lowercase Git SHA")
    subdirectory = source.get("source_subdirectory") or ""
    if not isinstance(subdirectory, str):
        raise WorktreeError(f"{name}: source_subdirectory must be a string")
    if subdirectory:
        path = PurePosixPath(subdirectory)
        if path.is_absolute() or ".." in path.parts:
            raise WorktreeError(f"{name}: unsafe source subdirectory {subdirectory!r}")
    return name, version, repository, origin, commit


def inspect_source_clone(
    source: dict[str, Any],
    source_workspace: Path,
) -> tuple[Path, str]:
    name, version, repository, expected_origin, commit = validate_source_entry(source)
    root = source_workspace / repository
    if root.is_symlink() or not root.is_dir():
        raise WorktreeError(f"{name}: inspection clone missing or not a normal directory: {root}")
    if require_git(root, "rev-parse", "--is-inside-work-tree") != "true":
        raise WorktreeError(f"{name}: inspection path is not a Git working tree")
    actual_origin = require_git(root, "remote", "get-url", "origin")
    if canonical_git_url(actual_origin) != canonical_git_url(expected_origin):
        raise WorktreeError(
            f"{name}: source clone origin mismatch; expected {expected_origin!r}, "
            f"got {actual_origin!r}"
        )
    dirty = require_git(root, "status", "--porcelain", "--untracked-files=all")
    if dirty:
        raise WorktreeError(f"{name}: inspection clone has local modifications")
    exists = git(root, "cat-file", "-e", f"{commit}^{{commit}}")
    if exists.returncode:
        raise WorktreeError(f"{name}: exact package revision {commit} is absent from clone")

    changelog_path = source.get("changelog_path")
    changelog_line = source.get("changelog_line")
    package_subdirectory = source.get("source_subdirectory") or ""
    if not isinstance(changelog_path, str) or not changelog_path:
        raise WorktreeError(f"{name}: changelog path is missing")
    if not isinstance(changelog_line, str) or not changelog_line:
        raise WorktreeError(f"{name}: expected changelog line is missing")
    changelog = git(root, "show", f"{commit}:{changelog_path}")
    if changelog.returncode or not changelog.stdout.splitlines():
        raise WorktreeError(f"{name}: changelog not found at exact commit/path {changelog_path}")
    observed = changelog.stdout.splitlines()[0]
    expected_prefix = f"{name} ({version}) "
    if not observed.startswith(expected_prefix) or observed != changelog_line:
        raise WorktreeError(
            f"{name}: selected changelog mismatch; expected {changelog_line!r}, got {observed!r}"
        )

    control_path = str(PurePosixPath(package_subdirectory) / "debian/control") if package_subdirectory else "debian/control"
    control = git(root, "show", f"{commit}:{control_path}")
    if control.returncode:
        raise WorktreeError(f"{name}: source debian/control missing at {control_path}")
    declared_source = next((
        line.split(":", 1)[1].strip()
        for line in control.stdout.splitlines()
        if line.startswith("Source:")
    ), "")
    if declared_source and declared_source != name:
        raise WorktreeError(
            f"{name}: debian/control declares Source {declared_source!r}"
        )
    return root, actual_origin


def parse_submodule_status(text: str) -> list[dict[str, str]]:
    result = []
    for line in text.splitlines():
        if not line:
            continue
        marker = line[0]
        fields = line[1:].strip().split(None, 1)
        if len(fields) < 2:
            raise WorktreeError(f"invalid git submodule status line: {line!r}")
        commit, path_and_annotation = fields
        path = path_and_annotation.split(" (", 1)[0]
        if not COMMIT_RE.fullmatch(commit):
            raise WorktreeError(f"invalid submodule SHA in status line: {line!r}")
        result.append({"marker": marker, "commit": commit, "path": path})
    return result


def verify_worktree_submodules(worktree: Path) -> list[dict[str, str]]:
    status_result = git(worktree, "submodule", "status", "--recursive")
    if status_result.returncode:
        detail = status_result.stderr.strip() or status_result.stdout.strip()
        raise WorktreeError(f"cannot inspect recursive submodule status: {detail}")
    rows = parse_submodule_status(status_result.stdout)
    mismatched = [row for row in rows if row["marker"] in ("+", "U")]
    if mismatched:
        details = ", ".join(f"{row['path']} ({row['marker']})" for row in mismatched)
        raise WorktreeError(f"submodule commit mismatch/conflict: {details}")
    uninitialized = [row for row in rows if row["marker"] == "-"]
    if uninitialized:
        update = git(worktree, "submodule", "update", "--init", "--recursive", timeout=1800)
        if update.returncode:
            detail = update.stderr.strip() or update.stdout.strip()
            raise WorktreeError(f"exact-commit submodule initialization failed: {detail}")
        status_result = git(worktree, "submodule", "status", "--recursive")
        if status_result.returncode:
            raise WorktreeError("cannot re-read submodule status after initialization")
        rows = parse_submodule_status(status_result.stdout)

    verified = []
    for row in rows:
        if row["marker"] != " ":
            raise WorktreeError(
                f"submodule {row['path']} is not checked out at its gitlink ({row['marker']})"
            )
        path = worktree / row["path"]
        if path.is_symlink() or not path.is_dir():
            raise WorktreeError(f"submodule path is missing or unsafe: {row['path']}")
        actual_commit = require_git(path, "rev-parse", "HEAD")
        if actual_commit != row["commit"]:
            raise WorktreeError(
                f"submodule {row['path']} is at {actual_commit}, expected {row['commit']}"
            )
        origin = require_git(path, "remote", "get-url", "origin")
        dirty = require_git(path, "status", "--porcelain", "--untracked-files=all")
        if dirty:
            raise WorktreeError(f"submodule {row['path']} has local changes")
        verified.append({
            "path": row["path"],
            "commit": actual_commit,
            "origin": origin,
        })
    return verified


def prepare_one(
    source: dict[str, Any],
    source_workspace: Path,
    build_workspace: Path,
) -> dict[str, Any]:
    name, version, repository, origin, commit = validate_source_entry(source)
    root, actual_origin = inspect_source_clone(source, source_workspace)
    destination = build_workspace / f"{name}__{version}"
    if root == destination or root in destination.parents:
        raise WorktreeError(f"{name}: build worktree destination must be outside its inspection clone")
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_dir():
            raise WorktreeError(f"{name}: destination exists but is not a normal worktree directory")
        top = require_git(destination, "rev-parse", "--show-toplevel")
        if Path(top).resolve() != destination.resolve():
            raise WorktreeError(f"{name}: existing destination is not a standalone worktree")
        current = require_git(destination, "rev-parse", "HEAD")
        if current != commit:
            raise WorktreeError(
                f"{name}: existing worktree is at {current}, expected {commit}; refusing to move it"
            )
        dirty = require_git(destination, "status", "--porcelain", "--untracked-files=all")
        if dirty:
            raise WorktreeError(f"{name}: existing build worktree is dirty")
        worktree_status = "reused-exact-detached-worktree"
    else:
        build_workspace.mkdir(parents=True, exist_ok=True)
        added = git(root, "worktree", "add", "--detach", str(destination), commit)
        if added.returncode:
            detail = added.stderr.strip() or added.stdout.strip()
            raise WorktreeError(f"{name}: cannot create exact detached worktree: {detail}")
        worktree_status = "created-exact-detached-worktree"

    if common_git_dir(destination) != common_git_dir(root):
        raise WorktreeError(
            f"{name}: destination is not a linked worktree of the verified inspection clone"
        )
    worktree_top = require_git(destination, "rev-parse", "--show-toplevel")
    if Path(worktree_top).resolve() != destination.resolve():
        raise WorktreeError(f"{name}: Git returned unexpected worktree root")
    current = require_git(destination, "rev-parse", "HEAD")
    if current != commit:
        raise WorktreeError(f"{name}: prepared worktree revision changed unexpectedly")
    worktree_origin = require_git(destination, "remote", "get-url", "origin")
    if canonical_git_url(worktree_origin) != canonical_git_url(origin):
        raise WorktreeError(f"{name}: worktree origin does not match the inspection clone")

    submodules = verify_worktree_submodules(destination)
    package_subdirectory = source.get("source_subdirectory") or ""
    package_root = destination / package_subdirectory if package_subdirectory else destination
    if package_root.is_symlink() or not package_root.is_dir():
        raise WorktreeError(f"{name}: package source subdirectory missing: {package_subdirectory}")
    if not (package_root / "debian/control").is_file():
        raise WorktreeError(f"{name}: package source subdirectory has no debian/control")

    return {
        "source_package": name,
        "source_version": version,
        "repository": repository,
        "source_origin": actual_origin,
        "source_revision": commit,
        "worktree": str(destination),
        "package_root": str(package_root),
        "status": worktree_status,
        "submodules": submodules,
    }


def make_manifest(plan: dict[str, Any], source_workspace: Path, build_workspace: Path) -> dict[str, Any]:
    if plan.get("target", {}).get("suite") != "trixie" or plan.get("target", {}).get("architecture") != "arm64":
        raise WorktreeError("source build plan is not ARM64 Trixie")
    if plan.get("policy", {}).get("proxmox_source_packages_must_be_built_from_source") is not True:
        raise WorktreeError("source plan does not prohibit Proxmox binary fallback")
    sources = plan.get("sources")
    if not isinstance(sources, list) or not sources:
        raise WorktreeError("source build plan is missing its sources")

    rows = []
    for source in sources:
        if source.get("source_origin_status") != "mapped":
            rows.append({
                "source_package": source.get("source_package"),
                "source_version": source.get("source_version"),
                "status": "blocked-unresolved-source-origin",
            })
            continue
        try:
            rows.append(prepare_one(source, source_workspace, build_workspace))
        except (WorktreeError, OSError, subprocess.TimeoutExpired) as exc:
            rows.append({
                "source_package": source.get("source_package"),
                "source_version": source.get("source_version"),
                "source_revision": source.get("source_revision"),
                "status": "failed",
                "error": str(exc),
            })

    prepared = [row for row in rows if row["status"] in (
        "created-exact-detached-worktree", "reused-exact-detached-worktree"
    )]
    blocked = [row for row in rows if row not in prepared]
    plan_digest = hashlib.sha256(
        json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "purpose": (
            "Exact-version detached worktree manifest. Each package worktree is "
            "at the source commit whose Debian changelog line exactly matches "
            "the authenticated ARM64 Trixie source version, with that commit's "
            "own recursive submodule gitlinks initialized and verified."
        ),
        "target": plan["target"],
        "evidence": plan.get("evidence", {}),
        "source_build_plan_sha256": plan_digest,
        "source_workspace": str(source_workspace),
        "build_workspace": str(build_workspace),
        "summary": {
            "source_packages": len(sources),
            "exact_worktrees_prepared": len(prepared),
            "blocked_or_failed_sources": len(blocked),
            "unresolved_origins": sum(
                row["status"] == "blocked-unresolved-source-origin" for row in blocked
            ),
            "failed_preparations": sum(row["status"] == "failed" for row in blocked),
        },
        "policy": {
            "inspection_working_trees_modified": False,
            "inspection_branches_checked_out_or_reset": False,
            "selected_package_commits_checked_out_detached": True,
            "selected_commit_submodules_initialized": True,
            "package_builds_performed": False,
            "prebuilt_proxmox_binaries_used": False,
        },
        "sources": rows,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-build-plan", required=True, type=Path)
    parser.add_argument("--source-workspace", required=True, type=Path)
    parser.add_argument("--build-workspace", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    source_workspace = args.source_workspace.expanduser().resolve()
    build_workspace = args.build_workspace.expanduser().resolve()
    try:
        validate_external_paths(source_workspace, build_workspace)
        plan = read_json(args.source_build_plan)
        manifest = make_manifest(plan, source_workspace, build_workspace)
        output = args.output or build_workspace / MANIFEST_NAME
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    except (WorktreeError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    summary = manifest["summary"]
    print(f"Selected source packages: {summary['source_packages']}")
    print(f"Exact source worktrees prepared: {summary['exact_worktrees_prepared']}")
    print(f"Blocked/unresolved/failed: {summary['blocked_or_failed_sources']}")
    print(f"Worktree manifest: {output}")
    for row in manifest["sources"]:
        print(row.get("source_package"), row["status"], row.get("worktree", ""))
    return 0 if not summary["blocked_or_failed_sources"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
