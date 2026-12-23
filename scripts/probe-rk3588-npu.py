#!/usr/bin/env python3
"""Read-only RK3588 NPU and userspace runtime-file discovery.

This reports kernel enumeration and runtime-library file metadata only. It
does not open device nodes, load modules or libraries, change permissions or
governors, invoke an inference runtime, or prove NPU model execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any


NPU_COMPATIBLE_MARKERS = ("rknpu", "rknn-core")
KNOWN_DRIVER_NAMES = {"rknpu", "rocket"}
DEVICE_CLASSES = {
    "accel": ("dev/accel",),
    "drm": ("dev/dri",),
    "misc": ("dev",),
}

DEFAULT_RUNTIME_SEARCH_DIRS = (
    Path("lib"),
    Path("lib64"),
    Path("usr/lib"),
    Path("usr/lib64"),
    Path("usr/local/lib"),
    Path("usr/local/lib64"),
    Path("opt/rockchip"),
    Path("opt/rknn"),
    Path("usr/local/rockchip"),
)
RUNTIME_LIBRARY_NAMES = {
    "rknn": "librknnrt.so",
    "rkllm": "librkllmrt.so",
}
MAX_RUNTIME_SEARCH_DEPTH = 6


def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def read_text(path: Path) -> str | None:
    raw = read_bytes(path)
    if not raw:
        return None
    return raw.decode("utf-8", errors="replace").replace("\x00", "").strip() or None


def read_nul_strings(path: Path) -> list[str]:
    raw = read_bytes(path)
    return [
        item.decode("utf-8", errors="replace")
        for item in raw.split(b"\x00")
        if item
    ]


def resolve_sysfs(path: Path, root: Path) -> Path:
    """Resolve sysfs links while keeping absolute links inside --root."""
    current = path
    for _ in range(40):
        try:
            target = os.readlink(current)
        except OSError:
            break
        target_path = Path(target)
        if target_path.is_absolute():
            current = root / str(target_path).lstrip(os.sep)
        else:
            current = current.parent / target_path
        current = Path(os.path.normpath(str(current)))
    return current


def is_same_or_child(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def paths_related(first: Path, second: Path) -> bool:
    return (
        is_same_or_child(first, second)
        or is_same_or_child(second, first)
    )


def driver_name(device_path: Path) -> str | None:
    for link in (device_path / "driver", device_path / "device" / "driver"):
        try:
            target = os.readlink(link)
        except OSError:
            continue
        name = Path(target).name
        if name:
            return name

    for uevent in (device_path / "uevent", device_path / "device" / "uevent"):
        text = read_text(uevent)
        if not text:
            continue
        for line in text.splitlines():
            if line.startswith("DRIVER="):
                return line.partition("=")[2] or None
    return None


def driver_module_name(device_path: Path) -> str | None:
    for link in (
        device_path / "driver" / "module",
        device_path / "device" / "driver" / "module",
    ):
        try:
            target = os.readlink(link)
        except OSError:
            continue
        name = Path(target).name
        if name:
            return name
    return None


def device_compatible(device_path: Path) -> list[str]:
    for path in (
        device_path / "of_node" / "compatible",
        device_path / "device" / "of_node" / "compatible",
    ):
        values = read_nul_strings(path)
        if values:
            return values
    return []


def parse_device_number(value: str | None) -> dict[str, int] | None:
    if not value:
        return None
    match = re.fullmatch(r"\s*(\d+):(\d+)\s*", value)
    if not match:
        return None
    return {"major": int(match.group(1)), "minor": int(match.group(2))}


def device_node_path(root: Path, class_name: str, entry_name: str) -> Path:
    relative_roots = DEVICE_CLASSES[class_name]
    return root / relative_roots[0] / entry_name


def inspect_device_node(
    node_path: Path,
    expected_number: dict[str, int] | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": str(node_path),
        "exists": False,
        "character_device": False,
        "device_number_matches_sysfs": None,
        "readable_by_probe_user": False,
        "writable_by_probe_user": False,
    }
    try:
        info = node_path.stat()
    except OSError:
        return result

    is_character = stat.S_ISCHR(info.st_mode)
    is_block = stat.S_ISBLK(info.st_mode)
    actual_number = None
    if is_character or is_block:
        actual_number = {
            "major": os.major(info.st_rdev),
            "minor": os.minor(info.st_rdev),
        }

    result.update({
        "exists": True,
        "character_device": is_character,
        "block_device": is_block,
        "mode": format(stat.S_IMODE(info.st_mode), "04o"),
        "uid": info.st_uid,
        "gid": info.st_gid,
        "device_number": actual_number,
        "readable_by_probe_user": os.access(node_path, os.R_OK, effective_ids=True),
        "writable_by_probe_user": os.access(node_path, os.W_OK, effective_ids=True),
    })
    if expected_number is not None:
        result["device_number_matches_sysfs"] = actual_number == expected_number
    return result


def interfaces_for_device(
    root: Path,
    platform_device_path: Path,
) -> list[dict[str, Any]]:
    interfaces: list[dict[str, Any]] = []
    for class_name in DEVICE_CLASSES:
        class_root = root / "sys" / "class" / class_name
        try:
            entries = sorted(class_root.iterdir(), key=lambda item: item.name)
        except OSError:
            continue

        for entry in entries:
            if not entry.is_dir() and not entry.is_symlink():
                continue
            device_link = entry / "device"
            if device_link.exists() or device_link.is_symlink():
                associated_path = resolve_sysfs(device_link, root)
            else:
                associated_path = resolve_sysfs(entry, root)
            if not paths_related(platform_device_path, associated_path):
                continue

            sysfs_number = parse_device_number(read_text(entry / "dev"))
            node_path = device_node_path(root, class_name, entry.name)
            interfaces.append({
                "class": class_name,
                "name": entry.name,
                "sysfs_path": str(entry),
                "sysfs_device_number": sysfs_number,
                "node": inspect_device_node(node_path, sysfs_number),
            })
    return interfaces


def classify_stack(driver: str | None) -> tuple[str, str]:
    normalized = (driver or "").lower()
    if normalized == "rocket":
        return (
            "mainline-rocket",
            "Mainline Rocket/Mesa userspace path; RKLLM and RKNPU2 compatibility is not implied.",
        )
    if normalized == "rknpu" or normalized.startswith("rknpu-"):
        return (
            "rockchip-rknpu",
            "Rockchip RKNN/RKLLM userspace candidate; verify the runtime and kernel UAPI versions.",
        )
    if not normalized:
        return (
            "unbound",
            "The NPU device-tree node is present, but no bound driver was identified.",
        )
    return (
        "other",
        "A driver is bound, but Carbide does not classify its NPU userspace ABI.",
    )


def total_memory_bytes(meminfo: Path) -> int | None:
    text = read_text(meminfo)
    if not text:
        return None
    match = re.search(r"^MemTotal:\s+(\d+)\s+kB\s*$", text, re.MULTILINE)
    if not match:
        return None
    return int(match.group(1)) * 1024



def sha256_file(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def runtime_library_inventory(
    root: Path,
    extra_search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    search_dirs: list[Path] = []
    for search_dir in DEFAULT_RUNTIME_SEARCH_DIRS:
        candidate = resolve_sysfs(root / search_dir, root)
        if is_same_or_child(candidate, root) and candidate.is_dir():
            search_dirs.append(candidate)

    for search_dir in extra_search_dirs or []:
        if search_dir.is_absolute():
            candidate = root / str(search_dir).lstrip(os.sep)
        else:
            candidate = root / search_dir
        candidate = resolve_sysfs(candidate, root)
        if is_same_or_child(candidate, root) and candidate.is_dir():
            search_dirs.append(candidate)

    unique_search_dirs = sorted(set(search_dirs), key=lambda item: str(item))
    entries: dict[tuple[str, str], dict[str, Any]] = {}

    for search_root in unique_search_dirs:
        for current, dir_names, file_names in os.walk(
            search_root,
            topdown=True,
            followlinks=False,
        ):
            current_path = Path(current)
            depth = len(current_path.relative_to(search_root).parts)
            if depth >= MAX_RUNTIME_SEARCH_DEPTH:
                dir_names[:] = []
            else:
                dir_names[:] = sorted(
                    name for name in dir_names
                    if not (current_path / name).is_symlink()
                )

            for runtime_name, soname in RUNTIME_LIBRARY_NAMES.items():
                for file_name in file_names:
                    if file_name != soname and not file_name.startswith(soname + "."):
                        continue

                    candidate = current_path / file_name
                    resolved = resolve_sysfs(candidate, root)
                    contained = is_same_or_child(resolved, root)
                    resolved_file = resolved if contained and resolved.is_file() else None
                    key_path = str(resolved_file) if resolved_file else str(candidate)
                    key = (runtime_name, key_path)
                    relative_candidate = str(candidate.relative_to(root))

                    entry = entries.setdefault(key, {
                        "runtime": runtime_name,
                        "paths": [],
                        "resolved_path": (
                            str(resolved_file.relative_to(root))
                            if resolved_file else None
                        ),
                        "size_bytes": None,
                        "sha256": None,
                        "reported_version": None,
                        "version_status": "not-queried",
                    })
                    if relative_candidate not in entry["paths"]:
                        entry["paths"].append(relative_candidate)

                    if resolved_file and entry["sha256"] is None:
                        try:
                            entry["size_bytes"] = resolved_file.stat().st_size
                        except OSError:
                            entry["size_bytes"] = None
                        entry["sha256"] = sha256_file(resolved_file)

    libraries = sorted(
        entries.values(),
        key=lambda item: (item["runtime"], item["resolved_path"] or item["paths"][0]),
    )
    for entry in libraries:
        entry["paths"].sort()

    if not libraries:
        status = "not-found"
    elif any(entry["sha256"] for entry in libraries):
        status = "files-present-version-not-queried"
    else:
        status = "candidate-files-unreadable"

    return {
        "status": status,
        "searched_directories": [
            str(path.relative_to(root)) for path in unique_search_dirs
        ],
        "libraries": libraries,
        "runtime_api_invoked": False,
    }



def read_deferred_devices(root: Path) -> list[dict[str, str]] | None:
    """Parse debugfs devices_deferred: one "device<TAB>reason" entry per line.

    Returns None when the file is unreadable (debugfs not mounted, or not run
    as root). The probe never mounts debugfs itself.
    """
    path = root / "sys/kernel/debug/devices_deferred"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    entries = []
    for line in text.splitlines():
        if not line.strip():
            continue
        name, _, reason = line.partition("\t")
        entries.append({"device": name.strip(), "reason": reason.strip()})
    return entries


def npu_regulators(root: Path) -> list[dict[str, Any]]:
    """Report regulators whose name mentions the NPU (for example vdd_npu_s0)."""
    regulators = []
    base = root / "sys/class/regulator"
    try:
        entries = sorted(base.iterdir(), key=lambda item: item.name)
    except OSError:
        return regulators
    for entry in entries:
        name = read_text(entry / "name")
        if not name or "npu" not in name.lower():
            continue
        regulators.append({
            "regulator": entry.name,
            "name": name,
            "state": read_text(entry / "state"),
            "microvolts": read_text(entry / "microvolts"),
        })
    return regulators


def scmi_bound(root: Path) -> bool | None:
    """Whether any device is bound to the arm-scmi platform driver (SCMI clocks)."""
    driver = root / "sys/bus/platform/drivers/arm-scmi"
    if not driver.is_dir():
        return None
    try:
        return any(item.is_symlink() and item.name != "module" for item in driver.iterdir())
    except OSError:
        return None


def binding_diagnosis(root: Path, npu_devices: list[dict[str, Any]]) -> dict[str, Any]:
    """Explain why NPU cores are unbound, from read-only kernel state."""
    deferred = read_deferred_devices(root)
    npu_names = {item["platform_device"] for item in npu_devices}
    npu_deferred = None
    if deferred is not None:
        npu_deferred = [item for item in deferred if item["device"] in npu_names]
    return {
        "deferred_probe_readable": deferred is not None,
        "npu_deferred": npu_deferred,
        "all_deferred": deferred,
        "npu_regulators": npu_regulators(root),
        "scmi_driver_bound": scmi_bound(root),
        "note": (
            "devices_deferred needs root and a mounted debugfs; run "
            "'sudo mount -t debugfs none /sys/kernel/debug' if it is unreadable."
        ),
    }


def collect(
    root: Path,
    runtime_search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    root = root.resolve()
    model = (
        read_text(root / "proc/device-tree/model")
        or read_text(root / "sys/firmware/devicetree/base/model")
    )
    compatible = (
        read_nul_strings(root / "proc/device-tree/compatible")
        or read_nul_strings(root / "sys/firmware/devicetree/base/compatible")
    )
    kernel_release = read_text(root / "proc/sys/kernel/osrelease")
    platform_root = root / "sys/bus/platform/devices"
    userspace_runtimes = runtime_library_inventory(root, runtime_search_dirs)

    npu_devices: list[dict[str, Any]] = []
    try:
        platform_entries = sorted(platform_root.iterdir(), key=lambda item: item.name)
    except OSError:
        platform_entries = []

    for entry in platform_entries:
        platform_device_path = resolve_sysfs(entry, root)
        compatible_strings = device_compatible(platform_device_path)
        bound_driver = driver_name(platform_device_path)
        is_npu = (
            any(
                marker in value.lower()
                for value in compatible_strings
                for marker in NPU_COMPATIBLE_MARKERS
            )
            or (bound_driver or "").lower() in KNOWN_DRIVER_NAMES
            or "rknpu" in entry.name.lower()
        )
        if not is_npu:
            continue

        stack, guidance = classify_stack(bound_driver)
        npu_devices.append({
            "platform_device": entry.name,
            "sysfs_path": str(platform_device_path),
            "device_tree_compatible": compatible_strings,
            "driver": bound_driver,
            "driver_module": driver_module_name(platform_device_path),
            "driver_stack": stack,
            "runtime_guidance": guidance,
            "interfaces": interfaces_for_device(root, platform_device_path),
            "runtime_qualification": "not-tested",
            "npu_execution_proven": False,
        })

    npu_devices.sort(key=lambda item: item["platform_device"])
    detected = bool(npu_devices)
    bound = any(item["driver"] for item in npu_devices)
    owner_names = sorted({item["driver"] for item in npu_devices if item["driver"]})
    unbound_count = sum(1 for item in npu_devices if not item["driver"])
    if not detected:
        ownership_status = "not-detected"
    elif not owner_names:
        ownership_status = "unbound"
    elif len(owner_names) > 1:
        ownership_status = "mixed"
    elif unbound_count:
        ownership_status = "partially-bound"
    else:
        ownership_status = "single-owner"

    if not detected:
        status = "not-detected"
    elif bound:
        status = "driver-bound"
    else:
        status = "device-tree-node-present-driver-unbound"

    return {
        "schema_version": 2,
        "host": {
            "device_tree_model": model,
            "device_tree_compatible": compatible,
            "kernel_release": kernel_release,
            "probe_process_architecture": os.uname().machine if hasattr(os, "uname") else None,
            "memory_total_bytes": total_memory_bytes(root / "proc/meminfo"),
        },
        "npu": {
            "status": status,
            "detected": detected,
            "driver_bound": bound,
            "driver_ownership": {
                "status": ownership_status,
                "owners": owner_names,
                "unbound_device_count": unbound_count,
                "device_count": len(npu_devices),
            },
            "devices": npu_devices,
            "binding_diagnosis": (
                binding_diagnosis(root, npu_devices)
                if detected and unbound_count
                else None
            ),
        },
        "userspace_runtimes": userspace_runtimes,
        "limitations": [
            "Read-only sysfs and device-node inventory; no device node is opened.",
            "Does not load or unload drivers, change device permissions, or change CPU/NPU governors.",
            "Runtime inventory reports candidate library paths, sizes, and SHA-256 hashes; it does not load libraries or query their SDK/driver versions.",
            "Library presence and hashes do not establish runtime ABI compatibility, model compatibility, or permission to redistribute vendor files.",
            "A bound driver and device node do not prove NPU job submission, operator offload, numerical correctness, or inference performance.",
        ],
    }



def format_text(report: dict[str, Any], expect_device_count: int | None) -> str:
    """Human-readable PASS/WARN/FAIL summary of a collect() report."""
    npu = report["npu"]
    ownership = npu["driver_ownership"]
    lines = [f"model: {report['host']['device_tree_model'] or 'unknown'}",
             f"kernel: {report['host']['kernel_release'] or 'unknown'}"]
    count = ownership["device_count"]
    bound = count - ownership["unbound_device_count"]
    if not npu["detected"]:
        lines.append("FAIL npu: no RK3588 NPU device-tree node found")
    else:
        expected = expect_device_count or count
        verdict = "PASS" if bound == expected and count == expected else "FAIL"
        owners = ", ".join(ownership["owners"]) or "none"
        lines.append(f"{verdict} npu: {bound}/{expected} cores bound (driver: {owners})")
    diagnosis = npu.get("binding_diagnosis")
    if diagnosis:
        if not diagnosis["deferred_probe_readable"]:
            lines.append("WARN npu: deferred-probe list unreadable; " + diagnosis["note"])
        for item in diagnosis["npu_deferred"] or []:
            lines.append(f"  deferred {item['device']}: {item['reason'] or 'no reason given'}")
        regulators = diagnosis["npu_regulators"]
        if regulators:
            for item in regulators:
                lines.append(f"  regulator {item['name']}: {item['state'] or 'state unknown'}")
        else:
            lines.append("  regulator: no NPU supply registered (expected vdd_npu_s0 on Orange Pi 5 Plus)")
        scmi = diagnosis["scmi_driver_bound"]
        if scmi is False:
            lines.append("  scmi: arm-scmi driver present but unbound (NPU clocks come from SCMI)")
        elif scmi is None:
            lines.append("  scmi: arm-scmi driver not present")
    runtimes = report["userspace_runtimes"]
    found = runtimes.get("libraries") if isinstance(runtimes, dict) else None
    if found is not None:
        lines.append(f"info runtime libraries found: {len(found)}")
    lines.append("note: a bound driver does not prove NPU job submission or inference.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("/"),
        help="filesystem root to inspect (default: /; used by offline tests)",
    )
    parser.add_argument(
        "--runtime-search-dir",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="additional directory to scan for RKNN/RKLLM runtime libraries (repeatable; absolute paths are relative to --root)",
    )
    parser.add_argument(
        "--require-bound",
        action="store_true",
        help="return status 2 unless an NPU device with a bound driver is found",
    )
    parser.add_argument(
        "--require-driver-owner",
        choices=("rknpu", "rocket"),
        help="return status 3 unless every detected NPU device is bound to this driver",
    )
    parser.add_argument(
        "--expect-device-count",
        type=int,
        help="return status 4 unless this exact number of NPU platform devices is detected",
    )
    parser.add_argument(
        "--format",
        choices=("json", "text"),
        default="json",
        help="output a JSON report (default) or a PASS/WARN/FAIL text summary",
    )
    args = parser.parse_args(argv)

    if args.expect_device_count is not None and args.expect_device_count < 1:
        parser.error("--expect-device-count must be positive")

    report = collect(args.root, args.runtime_search_dir)
    if args.format == "text":
        sys.stdout.write(format_text(report, args.expect_device_count))
    else:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    if args.require_bound and not report["npu"]["driver_bound"]:
        return 2
    if args.require_driver_owner and (
        not report["npu"]["detected"]
        or report["npu"]["driver_ownership"]["status"] != "single-owner"
        # Platform driver names differ in case from the module name
        # (rknpu.ko registers "RKNPU"), so compare case-insensitively.
        or [o.lower() for o in report["npu"]["driver_ownership"]["owners"]]
        != [args.require_driver_owner.lower()]
    ):
        return 3
    if (
        args.expect_device_count is not None
        and report["npu"]["driver_ownership"]["device_count"] != args.expect_device_count
    ):
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
