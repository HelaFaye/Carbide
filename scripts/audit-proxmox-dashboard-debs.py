#!/usr/bin/env python3
"""Audit source-built Proxmox VE dashboard .deb outputs.

This is a post-build package-content gate. It does not install packages or
claim that a build occurred. Packages must be produced from the exact source
revisions and isolated Debian Trixie build roots in the dashboard plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any


class DashboardAuditError(RuntimeError):
    """Dashboard artifacts are missing or fail metadata/content checks."""


def read_plan(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardAuditError(f"cannot read dashboard plan {path}: {exc}") from exc
    if value.get("schema_version") != 1:
        raise DashboardAuditError("unsupported dashboard plan schema version")
    if value.get("policy", {}).get("prebuilt_proxmox_binary_fallback") is not False:
        raise DashboardAuditError("dashboard plan permits a prebuilt Proxmox binary fallback")
    if value.get("target", {}).get("suite") != "trixie":
        raise DashboardAuditError("dashboard target must use Debian Trixie")
    if value.get("target", {}).get("architecture") != "arm64":
        raise DashboardAuditError("dashboard target must be ARM64")
    if value.get("target", {}).get("deployment_target") != "proxmox_ve_host":
        raise DashboardAuditError("PVE dashboard artifacts must target the Proxmox VE host")
    policy = value.get("policy", {})
    if policy.get("install_on_proxmox_ve_host") is not True:
        raise DashboardAuditError("dashboard plan must be explicitly installed on the Proxmox VE host")
    if policy.get("include_in_carbide_standalone_image") is not False:
        raise DashboardAuditError("PVE dashboard packages must not be bundled in the standalone Carbide image")
    if policy.get("include_in_proxmox_worker_image") is not False:
        raise DashboardAuditError("PVE dashboard packages must not be bundled in Proxmox execution workers")
    targets = value.get("targets")
    if not isinstance(targets, dict) or not targets:
        raise DashboardAuditError("dashboard plan has no targets")
    for name, target in targets.items():
        if target.get("deployment_target") != "proxmox_ve_host":
            raise DashboardAuditError(f"{name}: deployment target must be proxmox_ve_host")
    return value


def parse_control_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    active: str | None = None
    for line in text.splitlines():
        if not line:
            break
        if line[:1] in (" ", "\t"):
            if active is not None:
                fields[active] = fields.get(active, "") + "\n" + line[1:]
            continue
        if ":" not in line:
            raise DashboardAuditError(f"malformed Debian control field: {line!r}")
        key, value = line.split(":", 1)
        active = key
        fields[key] = value.strip()
    return fields


def package_fields(package: Path, dpkg_deb: str = "dpkg-deb") -> dict[str, str]:
    result = subprocess.run(
        [dpkg_deb, "--field", str(package)],
        check=False, capture_output=True, text=True,
    )
    if result.returncode:
        raise DashboardAuditError(
            f"dpkg-deb failed for {package.name}: {result.stderr.strip()}"
        )
    return parse_control_fields(result.stdout)


def archive_paths(package: Path, dpkg_deb: str = "dpkg-deb") -> set[str]:
    result = subprocess.run(
        [dpkg_deb, "--contents", str(package)],
        check=False, capture_output=True, text=True,
    )
    if result.returncode:
        raise DashboardAuditError(
            f"dpkg-deb --contents failed for {package.name}: {result.stderr.strip()}"
        )
    paths: set[str] = set()
    for line in result.stdout.splitlines():
        fields = line.split()
        if not fields:
            continue
        path = fields[-1]
        while path.startswith("./"):
            path = path[2:]
        paths.add(path)
    return paths


def has_required_path(paths: set[str], required: str) -> bool:
    normalized = required.lstrip("./")
    if normalized.endswith("/"):
        return any(path.startswith(normalized) for path in paths)
    return normalized in paths


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def index_debs(directory: Path, dpkg_deb: str) -> dict[str, list[tuple[Path, dict[str, str]]]]:
    if not directory.is_dir():
        raise DashboardAuditError(f"artifact directory does not exist: {directory}")
    result: dict[str, list[tuple[Path, dict[str, str]]]] = {}
    for path in sorted(directory.glob("*.deb")):
        fields = package_fields(path, dpkg_deb)
        name = fields.get("Package")
        if not name:
            raise DashboardAuditError(f"{path.name}: missing Package field")
        result.setdefault(name, []).append((path, fields))
    return result


def validate_target_definition(name: str, target: dict[str, Any]) -> None:
    outputs = target.get("expected_binary_packages")
    if not isinstance(outputs, list) or not outputs:
        raise DashboardAuditError(f"{name}: no expected binary packages")
    seen = set()
    for row in outputs:
        package = row.get("package")
        version = row.get("version")
        architecture = row.get("architecture")
        if not all(isinstance(v, str) and v for v in (package, version, architecture)):
            raise DashboardAuditError(f"{name}: malformed expected package record")
        if package in seen:
            raise DashboardAuditError(f"{name}: duplicate expected package {package}")
        seen.add(package)
        if architecture not in ("all", "arm64"):
            raise DashboardAuditError(f"{name}/{package}: invalid target architecture {architecture}")
        if not isinstance(row.get("required_paths", []), list):
            raise DashboardAuditError(f"{name}/{package}: required_paths must be an array")


def audit_target(
    target_name: str,
    target: dict[str, Any],
    packages: dict[str, list[tuple[Path, dict[str, str]]]],
    dpkg_deb: str = "dpkg-deb",
) -> dict[str, Any]:
    validate_target_definition(target_name, target)
    audited = []
    errors = []
    for expected in target["expected_binary_packages"]:
        name = expected["package"]
        candidates = packages.get(name, [])
        if len(candidates) != 1:
            errors.append(
                f"{name}: expected one .deb, found {len(candidates)}"
            )
            continue
        path, fields = candidates[0]
        for field, key in (
            ("Version", "version"),
            ("Architecture", "architecture"),
        ):
            if fields.get(field) != expected[key]:
                errors.append(
                    f"{name}: {field} mismatch; expected {expected[key]!r}, "
                    f"got {fields.get(field)!r}"
                )
        contents = archive_paths(path, dpkg_deb)
        missing = [
            required for required in expected.get("required_paths", [])
            if not has_required_path(contents, required)
        ]
        if missing:
            errors.append(f"{name}: missing required assets: {', '.join(missing)}")
        audited.append({
            "package": name,
            "version": fields.get("Version"),
            "architecture": fields.get("Architecture"),
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
            "required_paths": expected.get("required_paths", []),
            "required_paths_present": not missing,
            "image_install": expected.get("image_install", True),
            "build_source": expected.get("build_source"),
            "reason": expected.get("reason"),
        })
    return {
        "target": target_name,
        "deployment_target": target.get("deployment_target"),
        "status": "passed" if not errors else "failed",
        "package_count_expected": len(target["expected_binary_packages"]),
        "package_count_audited": len(audited),
        "packages": audited,
        "errors": errors,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("config/proxmox-dashboard-build-plan.json"))
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument(
        "--target",
        default="all",
        help="Target name or 'all' (classic_web_dashboard, browser_console_backends, mobile_web_ui)",
    )
    parser.add_argument("--dpkg-deb", default="dpkg-deb")
    parser.add_argument("--output", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        plan = read_plan(args.plan)
        packages = index_debs(args.artifact_dir, args.dpkg_deb)
        targets = plan["targets"]
        selected = list(targets) if args.target == "all" else [args.target]
        unknown = sorted(set(selected) - set(targets))
        if unknown:
            raise DashboardAuditError(f"unknown dashboard target(s): {', '.join(unknown)}")
        reports = [
            audit_target(name, targets[name], packages, args.dpkg_deb)
            for name in selected
        ]
    except (DashboardAuditError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    report = {
        "schema_version": 1,
        "target": plan["target"],
        "artifact_directory": str(args.artifact_dir.resolve()),
        "reports": reports,
        "status": "passed" if all(row["status"] == "passed" for row in reports) else "failed",
    }
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(rendered + "\n", encoding="utf-8")
        temporary.replace(args.output)
    print(rendered)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
