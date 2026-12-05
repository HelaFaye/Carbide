#!/usr/bin/env python3
"""Build a source-only package plan from Carbide's authenticated APT snapshot.

This command deliberately prepares and audits the source build set; it does
not substitute Proxmox binary packages for source builds or invent source
revisions for unresolved Debian Source names.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


class PlanError(RuntimeError):
    """An input snapshot or source mapping is unsafe or inconsistent."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PlanError(f"cannot read JSON input {path}: {exc}") from exc


def make_plan(
    apt: dict[str, Any],
    source_map_path: Path,
    inventory_path: Path,
    probes_path: Path | None = None,
) -> dict[str, Any]:
    source_map_raw = source_map_path.read_bytes()
    source_map_digest = hashlib.sha256(source_map_raw).hexdigest()
    source_map_payload = json.loads(source_map_raw)
    if source_map_payload.get("schema_version") != 1:
        raise PlanError("source map must use schema_version 1")
    mappings = source_map_payload.get("mappings")
    if not isinstance(mappings, dict):
        raise PlanError("source map has no mappings object")

    if apt.get("architecture") != "arm64" or apt.get("suite") != "trixie":
        raise PlanError("APT result must target Debian Trixie ARM64")
    if apt.get("resolver") != "APT" or apt.get("simulation_only") is not True:
        raise PlanError("APT result must be the recorded isolated APT simulation")
    if apt.get("source_map_sha256") != source_map_digest:
        raise PlanError("APT result and checked-in source map SHA-256 do not match")

    inventory = read_json(inventory_path)
    if inventory.get("signature_verified") is not True:
        raise PlanError("package inventory does not record a verified InRelease signature")
    if inventory.get("architecture") != "arm64":
        raise PlanError("signed package inventory is not ARM64")

    probes: dict[str, dict[str, Any]] = {}
    if probes_path is not None and probes_path.exists():
        probe_data = read_json(probes_path)
        probes = {
            row["source_package"]: row
            for row in probe_data.get("candidates", [])
            if isinstance(row, dict) and isinstance(row.get("source_package"), str)
        }

    selected_plan = apt.get("plans", {}).get("no_recommends")
    if not isinstance(selected_plan, list) or not selected_plan:
        raise PlanError("APT no-Recommends plan is missing or empty")

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for binary in selected_plan:
        if binary.get("repository_family") != "proxmox":
            continue
        name = binary.get("source_package")
        version = binary.get("source_version")
        if not isinstance(name, str) or not name or not isinstance(version, str) or not version:
            raise PlanError("APT selected a Proxmox binary without source name/version")
        key = (name, version)
        row = grouped.setdefault(key, {
            "source_package": name,
            "source_version": version,
            "binary_packages": [],
        })
        row["binary_packages"].append({
            "package": binary["package"],
            "version": binary["version"],
            "architecture": binary["architecture"],
        })

    if not grouped:
        raise PlanError("APT no-Recommends plan selected no Proxmox source packages")

    entries: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for (name, version), row in sorted(grouped.items()):
        row["binary_packages"] = sorted(
            row["binary_packages"], key=lambda item: (item["package"], item["architecture"])
        )
        mapping = mappings.get(name)
        if mapping is None:
            probe = probes.get(name, {})
            unresolved.append(name)
            entries.append({
                **row,
                "source_origin_status": "unresolved",
                "source_origin": None,
                "source_revision_status": "not-established",
                "build_recipe_status": "not-audited",
                "build_status": "not-started",
                "probe_evidence": {
                    key: probe.get(key)
                    for key in (
                        "status", "candidate_url", "remote_reachable",
                        "head_commit", "head_changelog", "changelog_matches",
                    )
                    if key in probe
                },
            })
            continue

        recorded_version = mapping.get("index_max_source_version")
        commit = mapping.get("version_changelog_commit")
        changelog_path = mapping.get("version_changelog_path")
        changelog_line = mapping.get("version_changelog_line")
        url = mapping.get("url")
        repository = mapping.get("repository")
        if recorded_version != version:
            raise PlanError(
                f"{name}: APT selected {version}, source map records {recorded_version!r}"
            )
        if not all(isinstance(value, str) and value.strip() for value in (
            commit, changelog_path, changelog_line, url, repository
        )):
            raise PlanError(f"{name}: source mapping lacks exact commit/changelog/origin")
        expected_prefix = f"{name} ({version}) "
        if not changelog_line.startswith(expected_prefix):
            raise PlanError(f"{name}: recorded changelog line does not match {version}")
        if mapping.get("version_match") is False:
            raise PlanError(f"{name}: APT workflow marked the source version as mismatched")
        entries.append({
            **row,
            "source_origin_status": "mapped",
            "source_origin": url,
            "source_repository": repository,
            "source_subdirectory": mapping.get("subdirectory", ""),
            "source_revision": commit,
            "source_revision_status": "exact-changelog-version-commit; full review pending",
            "changelog_path": changelog_path,
            "changelog_line": changelog_line,
            "exact_tag": mapping.get("exact_tag_name"),
            "build_recipe_status": "not-audited",
            "build_status": "not-started",
        })

    summary = {
        "source_package_count": len(entries),
        "binary_package_count": sum(len(row["binary_packages"]) for row in entries),
        "mapped_source_count": sum(row["source_origin_status"] == "mapped" for row in entries),
        "unresolved_source_count": len(unresolved),
        "unresolved_source_packages": unresolved,
    }
    plan_status = (
        "blocked-unresolved-source-provenance"
        if unresolved else "review-and-build-dependency-audit-required"
    )
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "purpose": (
            "Build every Proxmox source package selected by the authenticated "
            "ARM64 Trixie APT no-Recommends plan from source. Debian base-repository "
            "dependencies remain authenticated binary build/runtime dependencies "
            "unless separately selected for a Carbide source build."
        ),
        "target": {
            "suite": "trixie",
            "architecture": "arm64",
            "install_profile": "no-recommends",
            "seed_packages": ["pve-manager", "pve-container", "qemu-server"],
        },
        "evidence": {
            "release_date": inventory.get("release_date"),
            "inrelease_sha256": inventory.get("inrelease_sha256"),
            "packages_gzip_sha256": inventory.get("packages_gzip_sha256"),
            "source_map_sha256": source_map_digest,
            "apt_resolver": "APT",
            "apt_simulation_only": True,
        },
        "policy": {
            "proxmox_source_packages_must_be_built_from_source": True,
            "debian_base_binary_dependencies_may_be_consumed": True,
            "prebuilt_proxmox_binary_fallback": False,
            "build_order": "not-computed; resolve each source package Build-Depends first",
            "release_blockers": [
                "unresolved source origins",
                "full source diff, license, tag/ancestry and packaging review",
                "per-source Build-Depends resolution and build-order computation",
                "ARM64 package builds and output audits",
            ],
        },
        "status": plan_status,
        "summary": summary,
        "sources": entries,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apt-resolution", required=True, type=Path)
    parser.add_argument("--source-map", required=True, type=Path)
    parser.add_argument("--signed-inventory", required=True, type=Path)
    parser.add_argument("--source-probes", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        apt = read_json(args.apt_resolution)
        plan = make_plan(
            apt, args.source_map, args.signed_inventory, args.source_probes
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        temporary.replace(args.output)
    except (PlanError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    summary = plan["summary"]
    print(f"Source packages selected: {summary['source_package_count']}")
    print(f"Binary packages represented: {summary['binary_package_count']}")
    print(f"Exact source mappings: {summary['mapped_source_count']}")
    print(f"Unresolved source origins: {summary['unresolved_source_count']}")
    print(f"Plan status: {plan['status']}")
    if summary["unresolved_source_packages"]:
        print("Unresolved: " + ", ".join(summary["unresolved_source_packages"]))
    print(f"Plan: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
