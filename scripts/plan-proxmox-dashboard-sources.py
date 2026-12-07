#!/usr/bin/env python3
"""Create an exact-source build-plan fragment for all dashboard components.

The dashboard UI manifest defines the requested source targets and binary
outputs. The signed Trixie source map supplies the immutable Debian source
version, repository origin, changelog path/line and commit for each package.
This script rejects dashboard source pins that disagree with the signed map.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


class DashboardSourcePlanError(RuntimeError):
    """The dashboard plan and signed source map disagree."""


def read_json(path: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardSourcePlanError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise DashboardSourcePlanError(f"{path} must contain a JSON object")
    return value, hashlib.sha256(raw).hexdigest()


def create_fragment(
    dashboard: dict[str, Any],
    dashboard_sha256: str,
    source_map: dict[str, Any],
    source_map_sha256: str,
) -> dict[str, Any]:
    if dashboard.get("schema_version") != 1:
        raise DashboardSourcePlanError("unsupported dashboard manifest schema")
    if source_map.get("schema_version") != 1:
        raise DashboardSourcePlanError("unsupported source-map schema")
    target = dashboard.get("target")
    if not isinstance(target, dict) or (
        target.get("suite") != "trixie"
        or target.get("architecture") != "arm64"
        or target.get("release") != "Proxmox VE 9.3.1"
    ):
        raise DashboardSourcePlanError("dashboard manifest target is not the reviewed Trixie ARM64 target")
    if target.get("deployment_target") != "proxmox_ve_host":
        raise DashboardSourcePlanError("dashboard packages must target the Proxmox VE host")
    policy = dashboard.get("policy", {})
    if (
        policy.get("proxmox_packages_must_be_built_from_source") is not True
        or policy.get("prebuilt_proxmox_binary_fallback") is not False
    ):
        raise DashboardSourcePlanError("dashboard manifest permits Proxmox binary fallback")
    if (
        policy.get("install_on_proxmox_ve_host") is not True
        or policy.get("include_in_carbide_standalone_image") is not False
        or policy.get("include_in_proxmox_worker_image") is not False
    ):
        raise DashboardSourcePlanError("dashboard manifest has an invalid Proxmox host/worker installation policy")
    mappings = source_map.get("mappings")
    if not isinstance(mappings, dict):
        raise DashboardSourcePlanError("source map has no mappings object")

    requirements: dict[str, dict[str, Any]] = {}
    for target_name, target_data in dashboard.get("targets", {}).items():
        if not isinstance(target_data, dict) or target_data.get("deployment_target") != "proxmox_ve_host":
            raise DashboardSourcePlanError(f"{target_name}: dashboard target must install on the Proxmox VE host")
        source_rows = target_data.get("source_packages")
        outputs = target_data.get("expected_binary_packages")
        if not isinstance(source_rows, list) or not isinstance(outputs, list):
            raise DashboardSourcePlanError(f"{target_name}: malformed source/output arrays")
        for source in source_rows:
            name = source.get("name")
            if not isinstance(name, str) or not name:
                raise DashboardSourcePlanError(f"{target_name}: source entry lacks a name")
            mapping = mappings.get(name)
            requirement = {
                "target_names": [target_name],
                "dashboard_source": source,
                "mapping": mapping,
            }
            if name in requirements:
                previous = requirements[name]
                old_source = previous["dashboard_source"]
                for field in ("version", "repository", "commit", "subdirectory"):
                    if old_source.get(field, "") != source.get(field, ""):
                        raise DashboardSourcePlanError(
                            f"{name}: dashboard targets disagree about {field}"
                        )
                previous["target_names"].append(target_name)
            else:
                requirements[name] = requirement

    binary_by_source: dict[str, list[dict[str, Any]]] = {
        name: [] for name in requirements
    }
    for target_name, target_data in dashboard.get("targets", {}).items():
        for output in target_data["expected_binary_packages"]:
            binary = output.get("package")
            source_name = output.get("build_source")
            if not isinstance(binary, str) or not binary:
                raise DashboardSourcePlanError(f"{target_name}: output lacks package name")
            if source_name not in binary_by_source:
                raise DashboardSourcePlanError(
                    f"{target_name}/{binary}: build_source {source_name!r} "
                    "does not name a declared dashboard source package"
                )
            binary_by_source[source_name].append({
                "package": binary,
                "version": output["version"],
                "architecture": output["architecture"],
                "image_install": output.get("image_install", True),
                "required_paths": output.get("required_paths", []),
            })

    sources = []
    blockers = []
    for name, requirement in sorted(requirements.items()):
        declared = requirement["dashboard_source"]
        mapping = requirement["mapping"]
        targets = sorted(set(requirement["target_names"]))
        binaries = sorted(
            binary_by_source[name],
            key=lambda row: (row["package"], row["version"], row["architecture"]),
        )
        if mapping is None:
            row = {
                "source_package": name,
                "source_version": declared.get("version"),
                "source_origin_status": "unresolved",
                "source_revision_status": "missing-from-signed-source-map",
                "dashboard_targets": targets,
                "dashboard_source_repository": declared.get("repository"),
                "dashboard_source_commit_claim": declared.get("commit"),
                "binary_packages": binaries,
            }
            blockers.append(name)
            sources.append(row)
            continue

        exact_version = mapping.get("index_max_source_version")
        exact_commit = mapping.get("version_changelog_commit")
        exact_repo = mapping.get("repository")
        exact_subdirectory = mapping.get("subdirectory") or ""
        exact_origin = mapping.get("url")
        exact_changelog_path = mapping.get("version_changelog_path")
        exact_changelog_line = mapping.get("version_changelog_line")
        mismatch = []
        checks = (
            ("version", declared.get("version"), exact_version),
            ("repository", declared.get("repository"), exact_repo),
            ("commit", declared.get("commit"), exact_commit),
            ("subdirectory", declared.get("subdirectory") or "", exact_subdirectory),
        )
        for field, claimed, observed in checks:
            if claimed != observed:
                mismatch.append({
                    "field": field,
                    "dashboard_manifest_value": claimed,
                    "signed_source_map_value": observed,
                })
        if (
            not isinstance(exact_commit, str) or len(exact_commit) != 40
            or not isinstance(exact_origin, str) or not exact_origin
            or not isinstance(exact_changelog_path, str) or not exact_changelog_path
            or not isinstance(exact_changelog_line, str) or not exact_changelog_line
            or exact_version != declared.get("version")
        ):
            mismatch.append({"field": "incomplete-exact-source-map-entry"})
        if mismatch:
            blockers.append(name)
            sources.append({
                "source_package": name,
                "source_version": exact_version or declared.get("version"),
                "source_origin_status": "unresolved",
                "source_revision_status": "dashboard-pin-mismatch",
                "dashboard_targets": targets,
                "dashboard_source_repository": declared.get("repository"),
                "dashboard_source_commit_claim": declared.get("commit"),
                "source_map_mismatches": mismatch,
                "binary_packages": binaries,
            })
            continue

        sources.append({
            "source_package": name,
            "source_version": exact_version,
            "source_origin_status": "mapped",
            "source_repository": exact_repo,
            "source_origin": exact_origin,
            "source_revision": exact_commit,
            "source_revision_status": "exact-signed-source-map-match",
            "source_subdirectory": exact_subdirectory,
            "changelog_path": exact_changelog_path,
            "changelog_line": exact_changelog_line,
            "dashboard_targets": targets,
            "build_recipe": declared.get("build_recipe"),
            "binary_packages": binaries,
        })

    mapped_count = sum(row.get("source_origin_status") == "mapped" for row in sources)
    binary_count = sum(len(row["binary_packages"]) for row in sources)
    return {
        "schema_version": 1,
        "purpose": (
            "Additional exact source-build requirements for the Proxmox classic "
            "dashboard, browser-console support and mobile Yew/WASM UI, generated "
            "from the dashboard build manifest and checked against the signed "
            "Trixie source repository map."
        ),
        "target": {"suite": "trixie", "architecture": "arm64", "deployment_target": "proxmox_ve_host"},
        "evidence": {
            "dashboard_build_plan_sha256": dashboard_sha256,
            "signed_source_map_sha256": source_map_sha256,
        },
        "policy": {
            "proxmox_source_packages_must_be_built_from_source": True,
            "prebuilt_proxmox_binary_fallback": False,
            "install_on_proxmox_ve_host": True,
            "include_in_carbide_standalone_image": False,
            "include_in_proxmox_worker_image": False,
        },
        "summary": {
            "dashboard_source_package_count": len(sources),
            "exact_source_map_matches": mapped_count,
            "unresolved_or_mismatched_sources": len(blockers),
            "blocker_source_packages": blockers,
            "dashboard_binary_outputs": binary_count,
        },
        "sources": sources,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dashboard-plan", type=Path,
        default=Path("config/proxmox-dashboard-build-plan.json"),
    )
    parser.add_argument(
        "--source-map", type=Path,
        default=Path("config/proxmox-source-repository-map.json"),
    )
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        dashboard, dashboard_digest = read_json(args.dashboard_plan)
        source_map, source_map_digest = read_json(args.source_map)
        fragment = create_fragment(
            dashboard, dashboard_digest, source_map, source_map_digest
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(fragment, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(args.output)
    except (DashboardSourcePlanError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    summary = fragment["summary"]
    print(f"Dashboard source packages: {summary['dashboard_source_package_count']}")
    print(f"Exact source map matches: {summary['exact_source_map_matches']}")
    print(f"Unresolved/mismatched sources: {summary['unresolved_or_mismatched_sources']}")
    print(f"Dashboard binary outputs: {summary['dashboard_binary_outputs']}")
    for name in summary["blocker_source_packages"]:
        print(f"BLOCKED: {name}")
    print(f"Dashboard source plan: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
