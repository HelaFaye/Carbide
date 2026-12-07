#!/usr/bin/env python3
"""Resolve Proxmox-owned dashboard build tools from the signed devel APT index.

The workflow supplies an isolated APT_CONFIG containing only the signed
Proxmox devel Trixie binary index. This tool selects candidate binary versions
from that index, reads each signed binary stanza's Source field, then verifies
the exact Debian changelog-version commit and debian/control at the configured
upstream Git repository. Proxmox devel currently does not publish a Sources
index; the source name/version comes from the signed binary stanza and the
packaging evidence comes from the exact Git commit.

It never downloads or installs a prebuilt Proxmox .deb. The binary index is
used only to discover the exact source package/version metadata.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any


TOOLS = (
    {
        "binary_package": "proxmox-biome",
        "repository": "proxmox-biome",
        "url": "https://git.proxmox.com/git/proxmox-biome.git",
    },
    {
        "binary_package": "proxmox-wasm-builder",
        "repository": "proxmox-wasm-builder",
        "url": "https://git.proxmox.com/git/ui/proxmox-wasm-builder.git",
    },
)
DEVEL_ORIGIN = "https://download.proxmox.com/debian/devel"
CHANGELOG_PATHS = ("debian/changelog", "changelog.Debian")
SOURCE_RE = re.compile(r"^([^\s]+)(?:\s+\(([^)]+)\))?$")
CHANGELOG_RE = re.compile(r"^([^ ]+) \(([^)]+)\) ")


class BuildToolInventoryError(RuntimeError):
    """The signed devel index or source provenance could not be verified."""


def run(args: list[str], *, cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args, cwd=cwd, env=env, check=False,
        capture_output=True, text=True, timeout=timeout,
    )


def parse_deb822(text: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    current: dict[str, str] = {}
    active: str | None = None
    for line in text.splitlines() + [""]:
        if not line:
            if current:
                records.append(current)
            current = {}
            active = None
            continue
        if line[:1] in (" ", "\t"):
            if active is not None:
                current[active] = current.get(active, "") + "\n" + line[1:]
            continue
        if ":" not in line:
            raise BuildToolInventoryError(f"malformed Deb822 line: {line!r}")
        key, value = line.split(":", 1)
        active = key
        current[key] = value.lstrip()
    return records


def apt_cache(
    *args: str,
    apt_config: Path,
) -> str:
    env = os.environ.copy()
    env["APT_CONFIG"] = str(apt_config)
    result = run(["apt-cache", *args], env=env)
    if result.returncode:
        raise BuildToolInventoryError(
            f"apt-cache {' '.join(args)} failed: {result.stderr.strip()}"
        )
    return result.stdout


def policy_versions(policy: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in policy.splitlines():
        version_match = re.match(r"^\s+(?:\*\*\*\s+)?(\S+)\s+\d+", line)
        if version_match:
            current = {"version": version_match.group(1), "origins": []}
            rows.append(current)
            continue
        if current is not None and DEVEL_ORIGIN in line:
            current["origins"].append(line.strip())
    return rows


def candidate_devel_version(policy: str) -> str:
    candidate_match = re.search(r"^\s*Candidate:\s*(\S+)", policy, re.MULTILINE)
    if not candidate_match or candidate_match.group(1) == "(none)":
        raise BuildToolInventoryError("package has no APT candidate in the devel index")
    candidate = candidate_match.group(1)
    rows = policy_versions(policy)
    for row in rows:
        if row["version"] == candidate and row["origins"]:
            return candidate
    versions = [row["version"] for row in rows if row["origins"]]
    if not versions:
        raise BuildToolInventoryError("no version of the package is indexed from Proxmox devel")
    # Fail closed if APT's selected candidate is from another configured source.
    # Do not silently choose an older devel package.
    raise BuildToolInventoryError(
        f"APT candidate {candidate} is not from {DEVEL_ORIGIN}; "
        f"devel versions available: {', '.join(versions)}"
    )


def parse_source_field(value: str, default_name: str, default_version: str) -> tuple[str, str]:
    if not value.strip():
        return default_name, default_version
    match = SOURCE_RE.fullmatch(value.strip())
    if not match:
        raise BuildToolInventoryError(f"malformed Source field: {value!r}")
    return match.group(1), match.group(2) or default_version


def canonical_git_url(url: str) -> str:
    value = url.strip()
    if value.startswith("git://"):
        value = "https://" + value.removeprefix("git://")
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.removeprefix("git@github.com:")
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/").lower()


def find_exact_changelog_commit(
    checkout: Path,
    source_name: str,
    source_version: str,
) -> dict[str, Any]:
    for path in CHANGELOG_PATHS:
        history = run(
            ["git", "-C", str(checkout), "log", "--all", "--format=%H", "--", path],
            timeout=180,
        )
        if history.returncode:
            continue
        matches = []
        for commit in history.stdout.splitlines():
            shown = run(
                ["git", "-C", str(checkout), "show", f"{commit}:{path}"],
                timeout=30,
            )
            if shown.returncode or not shown.stdout.splitlines():
                continue
            first = shown.stdout.splitlines()[0]
            parsed = CHANGELOG_RE.match(first)
            if parsed and parsed.group(1) == source_name and parsed.group(2) == source_version:
                matches.append({
                    "commit": commit,
                    "changelog_path": path,
                    "changelog_line": first,
                })
        if matches:
            unique = {row["commit"]: row for row in matches}
            return {
                "matches": sorted(unique.values(), key=lambda row: row["commit"]),
                "status": (
                    "exact-source-commit-found" if len(unique) == 1
                    else "multiple-exact-source-commits"
                ),
            }
    return {"matches": [], "status": "exact-source-commit-not-found"}


def inspect_tool(
    tool: dict[str, str],
    source_workspace: Path,
    apt_config: Path,
) -> dict[str, Any]:
    binary = tool["binary_package"]
    policy = apt_cache("policy", binary, apt_config=apt_config)
    binary_version = candidate_devel_version(policy)
    binary_stanzas = [
        row for row in parse_deb822(
            apt_cache("show", f"{binary}={binary_version}", apt_config=apt_config)
        )
        if row.get("Package") == binary and row.get("Version") == binary_version
    ]
    if len(binary_stanzas) != 1:
        raise BuildToolInventoryError(
            f"expected one binary stanza for {binary}={binary_version}, found {len(binary_stanzas)}"
        )
    binary_record = binary_stanzas[0]
    if DEVEL_ORIGIN not in policy:
        raise BuildToolInventoryError(f"{binary} is not indexed by the Proxmox devel origin")
    source_name, source_version = parse_source_field(
        binary_record.get("Source", binary),
        binary,
        binary_version,
    )
    repository = tool["repository"]
    url = tool["url"]
    if not url.startswith(("https://git.proxmox.com/", "git://git.proxmox.com/")):
        raise BuildToolInventoryError(
            f"{source_name}: candidate origin is not a canonical Proxmox Git URL: {url}"
        )
    checkout = source_workspace / repository
    if checkout.is_symlink() or not checkout.is_dir():
        raise BuildToolInventoryError(
            f"{source_name}: root inspection clone missing: {checkout}"
        )
    remote = run(["git", "-C", str(checkout), "remote", "get-url", "origin"])
    if remote.returncode:
        raise BuildToolInventoryError(f"{source_name}: clone has no origin remote")
    if canonical_git_url(remote.stdout) != canonical_git_url(url):
        raise BuildToolInventoryError(
            f"{source_name}: source clone origin {remote.stdout.strip()!r} "
            f"does not match signed source Vcs-Git {url!r}"
        )
    dirty = run(["git", "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"])
    if dirty.returncode or dirty.stdout.strip():
        raise BuildToolInventoryError(f"{source_name}: inspection checkout is dirty")

    exact = find_exact_changelog_commit(checkout, source_name, source_version)
    matches = exact["matches"]
    source_control_path = None
    source_control = {}
    if len(matches) == 1:
        for candidate in ("debian/control", "rust-proxmox-wasm-builder/debian/control"):
            shown = run(
                ["git", "-C", str(checkout), "show", f"{matches[0]['commit']}:{candidate}"]
            )
            if shown.returncode == 0:
                records = parse_deb822(shown.stdout)
                if records:
                    source_control_path = candidate
                    source_control = records[0]
                    break
        if not source_control_path:
            raise BuildToolInventoryError(
                f"{source_name}: debian/control is missing at exact source commit {matches[0]['commit']}"
            )
        declared_source = source_control.get("Source", source_name)
        if declared_source != source_name:
            raise BuildToolInventoryError(
                f"{source_name}: exact source control declares Source {declared_source!r}"
            )
    source = {
        "source_package": source_name,
        "source_version": source_version,
        "source_repository": repository,
        "source_origin": url,
        "source_subdirectory": "",
        "source_origin_status": "mapped" if len(matches) == 1 else "unresolved",
        "source_revision_status": exact["status"],
        "source_revision": matches[0]["commit"] if len(matches) == 1 else None,
        "changelog_path": matches[0]["changelog_path"] if len(matches) == 1 else None,
        "changelog_line": matches[0]["changelog_line"] if len(matches) == 1 else None,
        "exact_source_matches": matches,
        "binary_packages": [{
            "package": binary,
            "version": binary_version,
            "architecture": binary_record.get("Architecture", ""),
        }],
    }
    return {
        **source,
        "devel_binary_candidate": binary_version,
        "devel_binary_architecture": binary_record.get("Architecture"),
        "source_package_metadata": {
            "control_path": source_control_path,
            **{
                key: source_control.get(key)
                for key in (
                    "Source", "Build-Depends", "Build-Depends-Arch",
                    "Build-Depends-Indep", "Build-Conflicts", "Standards-Version",
                )
                if key in source_control
            },
        },
        "build_plan_source": source,
    }


def apt_index_evidence(apt_config: Path) -> list[dict[str, Any]]:
    lists_dir = apt_config.parent / "lists"
    if not lists_dir.is_dir():
        return []
    records = []
    for path in sorted(lists_dir.iterdir()):
        if not path.is_file() or path.is_symlink():
            continue
        if not any(token in path.name for token in ("download.proxmox.com", "InRelease", "Sources")):
            continue
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                digest.update(block)
        records.append({
            "filename": path.name,
            "size_bytes": size,
            "sha256": digest.hexdigest(),
        })
    return records


def inventory(
    apt_config: Path,
    source_workspace: Path,
) -> dict[str, Any]:
    tools = []
    for tool in TOOLS:
        try:
            tools.append(inspect_tool(tool, source_workspace, apt_config))
        except (BuildToolInventoryError, OSError, subprocess.TimeoutExpired) as exc:
            tools.append({
                "binary_package": tool["binary_package"],
                "source_repository": tool["repository"],
                "candidate_url": tool["url"],
                "source_origin_status": "unresolved",
                "source_revision_status": "not-verified",
                "status": "blocked",
                "error": str(exc),
                "build_plan_source": {
                    "source_package": tool["binary_package"],
                    "source_origin_status": "unresolved",
                    "binary_packages": [],
                },
            })

    sources = [row["build_plan_source"] for row in tools]
    mapped = [row for row in tools if row["source_origin_status"] == "mapped"]
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "purpose": (
            "Resolve Proxmox-owned dashboard build-tool source packages from the "
            "signature-verified Proxmox devel Trixie source index and exact upstream "
            "Debian changelog commits. Binary packages are metadata only; no .deb "
            "is downloaded, installed or used as a build input."
        ),
        "evidence": {
            "apt_config_origin": DEVEL_ORIGIN,
            "source_index_signature_verification": "APT accepted the configured Release/InRelease metadata using the Proxmox archive keyring; each package candidate is required to resolve from the devel origin. The current devel archive has no Sources index, so Source name/version is taken from its signed Packages stanza and checked against Git.",
            "apt_index_files": apt_index_evidence(apt_config),
            "binary_packages_used_as_inputs": False,
        },
        "summary": {
            "tool_binary_count": len(tools),
            "exact_source_commits_verified": len(mapped),
            "blocked_tools": [
                row["binary_package"] for row in tools
                if row["source_origin_status"] != "mapped"
            ],
        },
        "sources": tools,
        "source_build_plan_fragment": {
            "schema_version": 1,
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {
                "proxmox_source_packages_must_be_built_from_source": True
            },
            "sources": sources,
        },
    }


def display_binary_package(row: dict[str, Any]) -> str:
    """Return a useful label for both resolved and blocked build-tool rows."""
    binary = row.get("binary_package")
    if isinstance(binary, str) and binary:
        return binary
    packages = [
        item.get("package")
        for item in row.get("binary_packages", [])
        if isinstance(item, dict) and isinstance(item.get("package"), str)
    ]
    if packages:
        return ", ".join(packages)
    source = row.get("source_package")
    return source if isinstance(source, str) and source else "<unknown>"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apt-config", required=True, type=Path)
    parser.add_argument("--source-workspace", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.apt_config.is_file() or args.apt_config.is_symlink():
        print("ERROR: APT config must be an existing regular file", file=sys.stderr)
        return 2
    workspace = args.source_workspace.expanduser().resolve()
    if not workspace.is_dir() or workspace.is_symlink():
        print("ERROR: source workspace must be an existing normal directory", file=sys.stderr)
        return 2
    report = inventory(args.apt_config, workspace)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"Dashboard build tool sources: {report['summary']['tool_binary_count']}")
    print(f"Exact source commits verified: {report['summary']['exact_source_commits_verified']}")
    for row in report["sources"]:
        print(
            display_binary_package(row),
            row.get("source_revision_status", "not-verified"),
            row.get("source_revision") or "",
        )
    print(f"Source inventory: {args.output}")
    return 0 if not report["summary"]["blocked_tools"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
