#!/usr/bin/env python3
"""Inventory exact-revision Debian Build-Depends for the selected Proxmox sources.

Reads only existing, clean upstream clones in an external workspace. It does
not fetch, checkout, modify, build or install anything. A source is accepted
only when the pinned commit exists in the clone, its canonical origin matches,
and its changelog header matches the signed APT-selected source package/version.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
PARSER_PATH = REPO_ROOT / "scripts/inventory-proxmox-package-index.py"
SPEC = importlib.util.spec_from_file_location("carbide_package_index_parser", PARSER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load dependency parser from {PARSER_PATH}")
PARSER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PARSER)
parse_dependency_field = PARSER.parse_dependency_field


class BuildDependsError(RuntimeError):
    """A source checkout or package metadata record failed validation."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildDependsError(f"cannot read JSON input {path}: {exc}") from exc


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=False, capture_output=True, text=True,
    )
    return result


def canonical_git_url(url: str) -> str:
    value = url.strip()
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.removeprefix("git@github.com:")
    if value.startswith("git://git.proxmox.com/"):
        value = "https://git.proxmox.com/" + value.removeprefix("git://git.proxmox.com/")
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/").lower()


def parse_source_control(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    active: str | None = None
    for line in text.splitlines():
        if not line.strip():
            break
        if line[:1] in (" ", "\t"):
            if active is not None:
                fields[active] = fields.get(active, "") + "\n" + line[1:]
            continue
        if ":" not in line:
            raise BuildDependsError(f"malformed debian/control line: {line!r}")
        key, value = line.split(":", 1)
        if key in fields:
            raise BuildDependsError(f"duplicate source control field: {key}")
        active = key
        fields[key] = value.lstrip()
    return fields


def git_show(root: Path, commit: str, path: str) -> str | None:
    result = run_git(root, "show", f"{commit}:{path}")
    if result.returncode:
        return None
    return result.stdout


def metadata_record(
    source: dict[str, Any],
    workspace: Path,
    binary_providers: dict[str, str],
) -> dict[str, Any]:
    name = source["source_package"]
    repo_name = source["source_repository"]
    root = workspace / repo_name
    expected_origin = source["source_origin"]
    commit = source["source_revision"]
    package_subdir = source.get("source_subdirectory") or ""
    if package_subdir:
        sub = PurePosixPath(package_subdir)
        if sub.is_absolute() or ".." in sub.parts:
            return {"source_package": name, "status": "unsafe-source-subdirectory"}
    control_path = str(PurePosixPath(package_subdir) / "debian/control") if package_subdir else "debian/control"
    changelog_path = source["changelog_path"]
    if root.is_symlink() or not root.is_dir():
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "checkout-missing",
        }

    inside = run_git(root, "rev-parse", "--is-inside-work-tree")
    if inside.returncode or inside.stdout.strip() != "true":
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "not-a-git-checkout",
        }
    origin = run_git(root, "remote", "get-url", "origin")
    if origin.returncode or canonical_git_url(origin.stdout) != canonical_git_url(expected_origin):
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "origin-mismatch",
            "expected_origin": expected_origin,
            "actual_origin": origin.stdout.strip() if origin.returncode == 0 else None,
        }
    dirty = run_git(root, "status", "--porcelain", "--untracked-files=all")
    if dirty.returncode or dirty.stdout.strip():
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "dirty-checkout",
        }
    exists = run_git(root, "cat-file", "-e", f"{commit}^{{commit}}")
    if exists.returncode:
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "exact-commit-missing",
        }

    changelog = git_show(root, commit, changelog_path)
    if changelog is None or not changelog.splitlines():
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "changelog-missing",
            "changelog_path": changelog_path,
        }
    first_line = changelog.splitlines()[0]
    expected_prefix = f"{name} ({source['source_version']}) "
    if not first_line.startswith(expected_prefix) or first_line != source["changelog_line"]:
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "changelog-mismatch",
            "changelog_path": changelog_path, "observed_changelog_line": first_line,
            "expected_changelog_line": source["changelog_line"],
        }

    control_text = git_show(root, commit, control_path)
    if control_text is None:
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "debian-control-missing",
            "changelog_path": changelog_path,
            "control_path": control_path,
        }
    control = parse_source_control(control_text)
    declared_source = control.get("Source")
    if declared_source and declared_source != name:
        return {
            "source_package": name, "source_repository": repo_name,
            "source_revision": commit, "status": "source-field-mismatch",
            "control_path": control_path, "declared_source": declared_source,
        }

    raw_fields = {
        field: control.get(field, "")
        for field in (
            "Build-Depends", "Build-Depends-Arch", "Build-Depends-Indep",
            "Build-Conflicts", "Build-Conflicts-Arch", "Build-Conflicts-Indep",
        )
    }
    parsed_fields = {}
    for field in ("Build-Depends", "Build-Depends-Arch", "Build-Depends-Indep"):
        if raw_fields[field]:
            parsed_fields[field] = parse_dependency_field(raw_fields[field])

    clauses = []
    for field, groups in parsed_fields.items():
        for group in groups:
            providers = sorted({
                alternative["package"]
                for alternative in group
                if alternative["package"] in binary_providers
            })
            clauses.append({
                "field": field,
                "alternatives": group,
                "selected_source_providers": [
                    {"binary_package": package, "source_package": binary_providers[package]}
                    for package in providers
                ],
            })

    metadata_files = {}
    candidates = [
        control_path,
        str(PurePosixPath(package_subdir) / "debian/rules") if package_subdir else "debian/rules",
        str(PurePosixPath(package_subdir) / "Makefile") if package_subdir else "Makefile",
        str(PurePosixPath(package_subdir) / "README.dev") if package_subdir else "README.dev",
        ".gitmodules",
    ]
    for path in candidates:
        content = git_show(root, commit, path)
        if content is not None:
            metadata_files[path] = {
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "bytes": len(content.encode("utf-8")),
                "preview": "\n".join(content.splitlines()[:80]),
            }

    submodules = []
    tree = run_git(root, "ls-tree", "-r", "--full-tree", commit)
    if tree.returncode == 0:
        for line in tree.stdout.splitlines():
            fields = line.split("\t", 1)
            if len(fields) != 2:
                continue
            mode_type_sha, path = fields
            mode_fields = mode_type_sha.split()
            if len(mode_fields) == 3 and mode_fields[0] == "160000":
                submodules.append({"path": path, "commit": mode_fields[2]})

    return {
        "source_package": name,
        "source_version": source["source_version"],
        "source_repository": repo_name,
        "source_origin": expected_origin,
        "source_revision": commit,
        "source_subdirectory": package_subdir,
        "changelog_path": changelog_path,
        "changelog_line": first_line,
        "control_path": control_path,
        "declared_source": declared_source or name,
        "raw_build_fields": raw_fields,
        "parsed_build_fields": parsed_fields,
        "build_dependency_clauses": clauses,
        "build_dependencies_matched_to_selected_pve_sources": sorted({
            provider["source_package"]
            for clause in clauses
            for provider in clause["selected_source_providers"]
        }),
        "build_metadata_files": metadata_files,
        "submodules": submodules,
        "status": "exact-commit-build-depends-inventoried",
    }


def make_inventory(plan: dict[str, Any], workspace: Path) -> dict[str, Any]:
    if plan.get("target", {}).get("suite") != "trixie" or plan.get("target", {}).get("architecture") != "arm64":
        raise BuildDependsError("source build plan is not ARM64 Trixie")
    if plan.get("policy", {}).get("proxmox_source_packages_must_be_built_from_source") is not True:
        raise BuildDependsError("source plan does not enforce the source-build policy")
    sources = plan.get("sources")
    if not isinstance(sources, list):
        raise BuildDependsError("source plan is missing its sources array")

    binary_providers: dict[str, str] = {}
    for source in sources:
        for binary in source.get("binary_packages", []):
            binary_providers[binary["package"]] = source["source_package"]

    rows = []
    for source in sources:
        if source.get("source_origin_status") != "mapped":
            rows.append({
                "source_package": source["source_package"],
                "source_version": source["source_version"],
                "status": "unresolved-source-origin",
            })
            continue
        rows.append(metadata_record(source, workspace, binary_providers))

    ready = sum(row.get("status") == "exact-commit-build-depends-inventoried" for row in rows)
    blockers = [row for row in rows if row.get("status") != "exact-commit-build-depends-inventoried"]
    return {
        "schema_version": 1,
        "purpose": (
            "Read-only Build-Depends inventory from the exact changelog-version "
            "commits selected by the authenticated APT plan. This is not a "
            "Build-Depends APT solve, a source-build DAG, or package build output."
        ),
        "target": plan["target"],
        "evidence": plan.get("evidence", {}),
        "source_plan_sha256": hashlib.sha256(
            json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "source_workspace": str(workspace),
        "summary": {
            "source_package_count": len(sources),
            "exact_commit_build_depends_inventoried": ready,
            "blocked_source_count": len(blockers),
            "blocked_sources": [
                {"source_package": row["source_package"], "status": row["status"]}
                for row in blockers
            ],
            "build_dependency_clause_count": sum(
                len(row.get("build_dependency_clauses", [])) for row in rows
            ),
        },
        "policy": {
            "source_checkouts_modified": False,
            "network_fetch_performed": False,
            "package_build_performed": False,
            "build_order_computed": False,
            "runtime_apt_plan_is_source_build_closure": False,
        },
        "sources": rows,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-build-plan", required=True, type=Path)
    parser.add_argument("--source-workspace", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    workspace = args.source_workspace.expanduser().resolve()
    carbide_root = REPO_ROOT.resolve()
    if workspace == carbide_root or carbide_root in workspace.parents:
        print("ERROR: source workspace must be outside the Carbide Git checkout", file=sys.stderr)
        return 2
    try:
        inventory = make_inventory(read_json(args.source_build_plan), workspace)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(inventory, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(args.output)
    except (BuildDependsError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    summary = inventory["summary"]
    print(f"Selected Proxmox source packages: {summary['source_package_count']}")
    print(f"Exact source Build-Depends inventories: {summary['exact_commit_build_depends_inventoried']}")
    print(f"Blocked source packages: {summary['blocked_source_count']}")
    print(f"Build-Depends clauses: {summary['build_dependency_clause_count']}")
    if summary["blocked_sources"]:
        print("Blockers:")
        for row in summary["blocked_sources"]:
            print(f"  {row['source_package']}: {row['status']}")
    print(f"Inventory: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
