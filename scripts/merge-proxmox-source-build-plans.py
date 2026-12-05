#!/usr/bin/env python3
"""Merge runtime, dashboard component, and dashboard tool source plans.

The runtime source plan comes from the authenticated Proxmox pve-no-subscription
APT solve. The dashboard source fragment comes from the dashboard manifest plus
the signed source map. The additional tool source fragment comes from the
separately authenticated Proxmox devel binary index and exact Git changelog
checks. This combines source requirements only; it does not approve unresolved
origins, resolve Build-Depends, or build/install binaries.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


class MergeError(RuntimeError):
    """Input source plans are inconsistent or malformed."""


def load_json(path: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise MergeError(f"cannot read JSON file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise MergeError(f"{path} must contain a JSON object")
    return value, hashlib.sha256(raw).hexdigest()


def validate_target(value: dict[str, Any], label: str) -> None:
    target = value.get("target")
    if not isinstance(target, dict):
        raise MergeError(f"{label} has no target object")
    if target.get("suite") != "trixie" or target.get("architecture") != "arm64":
        raise MergeError(f"{label} must target Debian Trixie ARM64")


def validate_source(row: dict[str, Any], label: str) -> None:
    name = row.get("source_package")
    if not isinstance(name, str) or not name:
        raise MergeError(f"{label} has a source entry without source_package")
    status = row.get("source_origin_status")
    if status not in ("mapped", "unresolved"):
        raise MergeError(f"{label}/{name}: invalid source_origin_status {status!r}")
    binaries = row.get("binary_packages")
    if not isinstance(binaries, list):
        raise MergeError(f"{label}/{name}: binary_packages must be an array")
    if status == "mapped":
        for field in ("source_version", "source_repository", "source_origin", "source_revision",
                      "changelog_path", "changelog_line"):
            if not isinstance(row.get(field), str) or not row[field]:
                raise MergeError(f"{label}/{name}: mapped source lacks {field}")
        if len(row["source_revision"]) != 40:
            raise MergeError(f"{label}/{name}: source_revision is not a full Git SHA")


def source_key(row: dict[str, Any]) -> tuple[str, str]:
    return row["source_package"], row.get("source_version") or "<unresolved-version>"


def merge_plans(
    runtime: dict[str, Any],
    runtime_digest: str,
    tools_inventory: dict[str, Any],
    tools_digest: str,
    dashboard_plan: dict[str, Any] | None = None,
    dashboard_digest: str | None = None,
) -> dict[str, Any]:
    validate_target(runtime, "runtime source plan")
    fragment = tools_inventory.get("source_build_plan_fragment")
    if not isinstance(fragment, dict):
        raise MergeError("dashboard build-tool inventory has no source_build_plan_fragment")
    validate_target(fragment, "dashboard build-tool source fragment")
    if tools_inventory.get("purpose") is None:
        raise MergeError("dashboard build-tool inventory has no purpose")
    runtime_policy = runtime.get("policy", {})
    fragment_policy = fragment.get("policy", {})
    if runtime_policy.get("proxmox_source_packages_must_be_built_from_source") is not True:
        raise MergeError("runtime source plan does not prohibit Proxmox binary fallback")
    if fragment_policy.get("proxmox_source_packages_must_be_built_from_source") is not True:
        raise MergeError("build-tool source fragment does not prohibit Proxmox binary fallback")

    dashboard_rows: list[dict[str, Any]] = []
    if dashboard_plan is not None:
        validate_target(dashboard_plan, "dashboard source plan")
        dashboard_policy = dashboard_plan.get("policy", {})
        if dashboard_policy.get("proxmox_source_packages_must_be_built_from_source") is not True:
            raise MergeError("dashboard source plan does not prohibit Proxmox binary fallback")
        candidate_rows = dashboard_plan.get("sources")
        if not isinstance(candidate_rows, list):
            raise MergeError("dashboard source plan is missing a sources array")
        dashboard_rows = candidate_rows

    runtime_rows = runtime.get("sources")
    tool_rows = fragment.get("sources")
    if not isinstance(runtime_rows, list) or not isinstance(tool_rows, list):
        raise MergeError("runtime/tool source plan is missing a sources array")

    merged: dict[tuple[str, str], dict[str, Any]] = {}
    origins: dict[tuple[str, str], list[str]] = {}
    for label, rows in (
        ("runtime", runtime_rows),
        ("dashboard", dashboard_rows),
        ("dashboard-build-tool", tool_rows),
    ):
        for row in rows:
            if not isinstance(row, dict):
                raise MergeError(f"{label} plan contains a non-object source row")
            validate_source(row, label)
            key = source_key(row)
            if key not in merged:
                merged[key] = dict(row)
                merged[key]["binary_packages"] = list(row["binary_packages"])
                origins[key] = [label]
                continue
            previous = merged[key]
            origins[key].append(label)
            previous_status = previous.get("source_origin_status")
            current_status = row.get("source_origin_status")
            if previous_status == "mapped" and current_status == "mapped":
                for field in ("source_repository", "source_origin", "source_revision",
                              "source_subdirectory", "changelog_path", "changelog_line"):
                    if previous.get(field) != row.get(field):
                        raise MergeError(
                            f"{key[0]}={key[1]} has conflicting mapped {field} values"
                        )
            elif previous_status != current_status:
                raise MergeError(
                    f"{key[0]}={key[1]} is mapped in one plan and unresolved in the other"
                )
            binary_rows: dict[tuple[str, str, str], dict[str, Any]] = {}
            for item in previous["binary_packages"] + row["binary_packages"]:
                identity = (
                    item.get("package", ""),
                    item.get("version", ""),
                    item.get("architecture", ""),
                )
                if identity not in binary_rows:
                    binary_rows[identity] = dict(item)
                    continue
                current = binary_rows[identity]
                for field, value in item.items():
                    if field in current and current[field] != value:
                        raise MergeError(
                            f"{key[0]}={key[1]} output {identity[0]} has conflicting {field} metadata"
                        )
                    current[field] = value
            previous["binary_packages"] = [
                binary_rows[item] for item in sorted(binary_rows)
            ]
            for field in ("dashboard_targets", "build_recipe", "source_revision_status"):
                if field in row:
                    if field not in previous:
                        previous[field] = row[field]
                    elif field == "dashboard_targets":
                        previous[field] = sorted(set(previous[field] + row[field]))
                    elif previous[field] != row[field] and field == "build_recipe":
                        raise MergeError(
                            f"{key[0]}={key[1]} has conflicting dashboard build recipes"
                        )

    sources = []
    for key in sorted(merged):
        row = merged[key]
        row["plan_memberships"] = sorted(set(origins[key]))
        row["binary_packages"] = sorted(
            row["binary_packages"],
            key=lambda item: (
                item.get("package", ""),
                item.get("version", ""),
                item.get("architecture", ""),
            ),
        )
        sources.append(row)

    mapped_count = sum(row.get("source_origin_status") == "mapped" for row in sources)
    unresolved = [
        {
            "source_package": row["source_package"],
            "source_version": row.get("source_version"),
            "plan_memberships": row["plan_memberships"],
            "status": row.get("source_revision_status", "source-origin-unresolved"),
        }
        for row in sources
        if row.get("source_origin_status") != "mapped"
    ]
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "purpose": (
            "Combined source-only build plan for Proxmox Trixie ARM64. It combines "
            "the signed pve-no-subscription runtime install profile with separately "
            "verified Proxmox devel-index dashboard build-tool source requirements. "
            "Unresolved entries remain explicit blockers."
        ),
        "target": runtime["target"],
        "evidence": {
            "runtime_source_plan_sha256": runtime_digest,
            "dashboard_build_plan_sha256": dashboard_digest,
            "dashboard_build_tool_inventory_sha256": tools_digest,
            "runtime_source_map_sha256": runtime.get("evidence", {}).get("source_map_sha256"),
            "dashboard_tool_devel_index_files": tools_inventory.get("evidence", {}).get("apt_index_files", []),
            "runtime_signed_index_inrelease_sha256": runtime.get("evidence", {}).get("inrelease_sha256"),
            "runtime_signed_index_packages_sha256": runtime.get("evidence", {}).get("packages_gzip_sha256"),
        },
        "policy": {
            "proxmox_source_packages_must_be_built_from_source": True,
            "prebuilt_proxmox_binary_fallback": False,
            "debian_base_binary_dependencies_may_be_consumed_as_authenticated_binaries": True,
            "dashboard_sources_included": dashboard_plan is not None,
            "dashboard_build_only_sources_included": True,
            "unresolved_source_origins_block_package_build": True,
        },
        "build_scope": {
            "runtime_profile": "pve-no-subscription no-recommends",
            "additional_profile": "Proxmox classic/mobile dashboard and Proxmox devel build tools",
            "dashboard_source_summary": dashboard_plan.get("summary", {}) if dashboard_plan else {},
            "additional_tool_inventory_summary": tools_inventory.get("summary", {}),
        },
        "summary": {
            "runtime_source_count": len(runtime_rows),
            "dashboard_source_count": len(dashboard_rows),
            "dashboard_tool_source_count": len(tool_rows),
            "combined_source_package_version_count": len(sources),
            "mapped_exact_source_count": mapped_count,
            "unresolved_source_count": len(unresolved),
            "unresolved_sources": unresolved,
            "binary_package_records": sum(len(row["binary_packages"]) for row in sources),
        },
        "sources": sources,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-source-plan", required=True, type=Path)
    parser.add_argument("--dashboard-source-plan", required=True, type=Path)
    parser.add_argument("--dashboard-tool-inventory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        runtime, runtime_digest = load_json(args.runtime_source_plan)
        tools, tools_digest = load_json(args.dashboard_tool_inventory)
        dashboard, dashboard_digest = load_json(args.dashboard_source_plan)
        report = merge_plans(
            runtime, runtime_digest, tools, tools_digest,
            dashboard, dashboard_digest,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(args.output)
    except (MergeError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"Runtime selected sources: {report['summary']['runtime_source_count']}")
    print(f"Dashboard source packages: {report['summary']['dashboard_source_count']}")
    print(f"Dashboard build tool sources: {report['summary']['dashboard_tool_source_count']}")
    print(f"Combined source package/version pairs: {report['summary']['combined_source_package_version_count']}")
    print(f"Exact mapped source commits: {report['summary']['mapped_exact_source_count']}")
    print(f"Unresolved source blockers: {report['summary']['unresolved_source_count']}")
    print(f"Combined source plan: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
