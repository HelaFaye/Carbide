#!/usr/bin/env python3
"""Read-only RK3588 NPU telemetry sampler.

Samples exposed kernel counters while an operator runs a workload separately.
It never launches a model, loads RKNN/RKLLM libraries, opens NPU device nodes,
or changes clocks, governors, power, permissions, or driver state.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any


NPU_NAME_MARKERS = ("npu", "rknpu")
IRQ_NAME_MARKERS = ("npu", "rknpu")


def rooted(root: Path, absolute: str) -> Path:
    return root / absolute.lstrip("/")


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip() or None
    except OSError:
        return None


def read_uint(path: Path) -> int | None:
    raw = read_text(path)
    if raw is None:
        return None
    match = re.fullmatch(r"\s*(\d+)\s*", raw)
    return int(match.group(1)) if match else None


def parse_devfreq_load(raw: str | None) -> int | None:
    """Parse devfreq load values such as '67@1000000000Hz' or '67'."""
    if raw is None:
        return None
    match = re.fullmatch(
        r"\s*(\d+)(?:\s*@\s*\d+\s*Hz)?\s*",
        raw,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    value = int(match.group(1))
    return value if 0 <= value <= 100 else None


def parse_core_load(raw: str | None) -> list[dict[str, int]]:
    """Parse the vendor debugfs form: 'NPU load: Core0: 1%, ...'."""
    if raw is None:
        return []
    cores: dict[int, int] = {}
    for match in re.finditer(
        r"Core\s*(\d+)\s*:\s*(\d+)\s*%",
        raw,
        flags=re.IGNORECASE,
    ):
        index, load = int(match.group(1)), int(match.group(2))
        if 0 <= load <= 100:
            cores[index] = load
    return [{"core": index, "load_pct": cores[index]} for index in sorted(cores)]


def parse_npu_interrupts(raw: str | None) -> list[dict[str, Any]]:
    """Parse only IRQ lines whose descriptor explicitly names an NPU."""
    if raw is None:
        return []
    results: list[dict[str, Any]] = []
    for line in raw.splitlines():
        match = re.match(r"^\s*(\d+):\s*((?:\d+\s+)+)(.*?)\s*$", line)
        if not match:
            continue
        label = match.group(3).strip()
        if not any(marker in label.lower() for marker in IRQ_NAME_MARKERS):
            continue
        counts = [int(value) for value in match.group(2).split()]
        results.append({
            "irq": int(match.group(1)),
            "label": label,
            "counts_per_cpu": counts,
            "total_count": sum(counts),
        })
    return sorted(results, key=lambda item: item["irq"])


def parse_meminfo(raw: str | None) -> dict[str, int | None]:
    values: dict[str, int | None] = {
        "mem_available_bytes": None,
        "cma_total_bytes": None,
        "cma_free_bytes": None,
    }
    if raw is None:
        return values
    keys = {
        "MemAvailable": "mem_available_bytes",
        "CmaTotal": "cma_total_bytes",
        "CmaFree": "cma_free_bytes",
    }
    for line in raw.splitlines():
        key, separator, remainder = line.partition(":")
        if not separator or key not in keys:
            continue
        match = re.fullmatch(r"\s*(\d+)\s*(?:kB)?\s*", remainder)
        if match:
            values[keys[key]] = int(match.group(1)) * 1024
    return values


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
            current = rooted(root, str(target_path))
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


def npu_devfreq_nodes(root: Path) -> list[dict[str, Any]]:
    class_root = rooted(root, "/sys/class/devfreq")
    try:
        entries = sorted(class_root.iterdir(), key=lambda item: item.name)
    except OSError:
        return []

    nodes: list[dict[str, Any]] = []
    for entry in entries:
        name = entry.name
        resolved = resolve_sysfs(entry, root)
        if not is_same_or_child(resolved, root) or not resolved.is_dir():
            continue
        reported_name = read_text(resolved / "name") or name
        target = str(resolved)
        identity = f"{name} {reported_name} {target}".lower()
        if not any(marker in identity for marker in NPU_NAME_MARKERS):
            continue

        available_raw = read_text(resolved / "available_frequencies")
        available_frequencies = (
            [int(value) for value in re.findall(r"\d+", available_raw)]
            if available_raw else []
        )
        nodes.append({
            "name": reported_name,
            "class_path": str(entry),
            "resolved_path": target,
            "load_pct": parse_devfreq_load(read_text(resolved / "load")),
            "cur_freq_hz": read_uint(resolved / "cur_freq"),
            "min_freq_hz": read_uint(resolved / "min_freq"),
            "max_freq_hz": read_uint(resolved / "max_freq"),
            "available_frequencies_hz": available_frequencies,
        })
    return nodes


def thermal_zones(root: Path) -> list[dict[str, Any]]:
    thermal_root = rooted(root, "/sys/class/thermal")
    try:
        entries = sorted(thermal_root.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    result = []
    for entry in entries:
        if not entry.name.startswith("thermal_zone"):
            continue
        zone_type = read_text(entry / "type")
        raw_temp = read_text(entry / "temp")
        try:
            temp = int(raw_temp) if raw_temp is not None else None
        except ValueError:
            temp = None
        result.append({
            "zone": entry.name,
            "type": zone_type,
            "temperature_millicelsius": temp,
        })
    return result


def collect_sample(
    root: Path,
    elapsed_seconds: float,
    previous_irqs: dict[int, int] | None = None,
) -> dict[str, Any]:
    npu_root = rooted(root, "/sys/kernel/debug/rknpu")
    version = (
        read_text(npu_root / "version")
        or read_text(npu_root / "driver_version")
    )
    load_raw = read_text(npu_root / "load")
    cores = parse_core_load(load_raw)
    irq_entries = parse_npu_interrupts(read_text(rooted(root, "/proc/interrupts")))

    irq_samples = []
    for entry in irq_entries:
        old = (previous_irqs or {}).get(entry["irq"])
        current = entry["total_count"]
        irq_samples.append({
            **entry,
            "delta_count": current - old if old is not None and current >= old else None,
        })

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "elapsed_seconds": round(elapsed_seconds, 6),
        "rknpu_debugfs": {
            "driver_version": version,
            "load_raw": load_raw,
            "core_load": cores,
        },
        "devfreq": npu_devfreq_nodes(root),
        "interrupts": irq_samples,
        "memory": parse_meminfo(read_text(rooted(root, "/proc/meminfo"))),
        "thermal_zones": thermal_zones(root),
    }


def sample_summary(samples: list[dict[str, Any]]) -> dict[str, Any]:
    core_max: dict[int, int] = {}
    for sample in samples:
        for item in sample["rknpu_debugfs"]["core_load"]:
            core = item["core"]
            core_max[core] = max(core_max.get(core, 0), item["load_pct"])

    debugfs_nonzero = any(
        item["load_pct"] > 0
        for sample in samples
        for item in sample["rknpu_debugfs"]["core_load"]
    )
    devfreq_nonzero = any(
        node["load_pct"] is not None and node["load_pct"] > 0
        for sample in samples
        for node in sample["devfreq"]
    )
    irq_activity = any(
        item["delta_count"] is not None and item["delta_count"] > 0
        for sample in samples
        for item in sample["interrupts"]
    )
    return {
        "sample_count": len(samples),
        "rknpu_core_max_load_pct": [
            {"core": core, "max_load_pct": core_max[core]}
            for core in sorted(core_max)
        ],
        "rknpu_debugfs_nonzero_load_seen": debugfs_nonzero,
        "devfreq_nonzero_load_seen": devfreq_nonzero,
        "npu_irq_delta_seen": irq_activity,
        "model_execution_proven": False,
    }


def collect(
    root: Path,
    duration_seconds: float,
    interval_seconds: float,
) -> dict[str, Any]:
    root = root.resolve()
    model = (
        read_text(rooted(root, "/proc/device-tree/model"))
        or read_text(rooted(root, "/sys/firmware/devicetree/base/model"))
    )
    compatible_raw = rooted(root, "/proc/device-tree/compatible")
    try:
        compatible_bytes = compatible_raw.read_bytes()
    except OSError:
        try:
            compatible_bytes = rooted(
                root, "/sys/firmware/devicetree/base/compatible"
            ).read_bytes()
        except OSError:
            compatible_bytes = b""
    compatible = [
        item.decode("utf-8", errors="replace")
        for item in compatible_bytes.split(bytes([0]))
        if item
    ]
    kernel = read_text(rooted(root, "/proc/sys/kernel/osrelease"))

    started = time.monotonic()
    samples: list[dict[str, Any]] = []
    previous_irqs: dict[int, int] = {}
    while True:
        elapsed = time.monotonic() - started
        sample = collect_sample(root, elapsed, previous_irqs)
        samples.append(sample)
        previous_irqs = {
            item["irq"]: item["total_count"]
            for item in sample["interrupts"]
        }
        if elapsed >= duration_seconds:
            break
        next_deadline = started + min(duration_seconds, len(samples) * interval_seconds)
        remaining = next_deadline - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)

    return {
        "schema_version": 1,
        "host": {
            "device_tree_model": model,
            "device_tree_compatible": compatible,
            "kernel_release": kernel,
            "architecture": os.uname().machine if hasattr(os, "uname") else None,
        },
        "sampling": {
            "duration_requested_seconds": duration_seconds,
            "interval_requested_seconds": interval_seconds,
            "sample_count": len(samples),
        },
        "samples": samples,
        "summary": sample_summary(samples),
        "limitations": [
            "Read-only kernel telemetry; no NPU device node or userspace runtime is opened.",
            "No workload is launched. Run the intended inference workload separately during sampling.",
            "Debugfs per-core load, devfreq load and IRQ deltas are driver/kernel telemetry, not operator-placement proof.",
            "Nonzero counters can be caused by another process; correlate with a controlled single-workload test.",
            "Zero or missing values do not prove the NPU is unused; the selected driver may expose different telemetry interfaces.",
            "This report does not prove model execution, numerical correctness, inference speed, or permission to redistribute vendor SDK files.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("/"),
        help="filesystem root to inspect (default: /; intended for offline fixtures)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=10.0,
        help="sampling duration in seconds (default: 10; zero collects one sample)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="sampling interval in seconds (default: 1)",
    )
    parser.add_argument(
        "--require-telemetry",
        action="store_true",
        help="return status 2 unless at least one NPU telemetry interface is readable",
    )
    args = parser.parse_args(argv)
    if args.duration < 0 or args.duration > 3600:
        parser.error("--duration must be between 0 and 3600 seconds")
    if args.interval <= 0 or args.interval > 60:
        parser.error("--interval must be greater than 0 and no more than 60 seconds")

    report = collect(args.root, args.duration, args.interval)
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")

    if args.require_telemetry:
        has_telemetry = any(
            sample["rknpu_debugfs"]["core_load"]
            or any(
                node["load_pct"] is not None or node["cur_freq_hz"] is not None
                for node in sample["devfreq"]
            )
            or sample["interrupts"]
            for sample in report["samples"]
        )
        if not has_telemetry:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
