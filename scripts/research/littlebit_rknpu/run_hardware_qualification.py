#!/usr/bin/env python3
"""Physical Orange Pi 5 Plus + AMD MI50 + RK3588 RKNPU qualification runner.

Read-only inventory and bounded compute tests only. It does not change drivers,
device permissions, governors, firmware, PCIe settings, or system services.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import threading
import time
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text(path: Path) -> str:
    try:
        return path.read_text(errors="replace").replace("\x00", " ").strip()
    except OSError:
        return ""


def is_orange_pi_5_plus(model: str, compatible: list[str]) -> bool:
    text = (model + " " + " ".join(compatible)).lower().replace("_", "-")
    return "orange pi 5 plus" in text or "orangepi-5-plus" in text or "orangepi,5-plus" in text


def fd_targets(pid: int) -> set[str]:
    targets: set[str] = set()
    root = Path(f"/proc/{pid}/fd")
    try:
        entries = list(root.iterdir())
    except OSError:
        return targets
    for entry in entries:
        try:
            targets.add(os.readlink(entry))
        except OSError:
            continue
    return targets


def run_monitored(
    command: list[str],
    env: dict[str, str],
    log_path: Path,
    expected_fd: Any,
    timeout: int,
) -> tuple[int, list[str]]:
    seen: set[str] = set()
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT, env=env,
            text=True, start_new_session=True
        )
        started = time.monotonic()
        while process.poll() is None:
            for target in fd_targets(process.pid):
                if expected_fd(target):
                    seen.add(target)
            if time.monotonic() - started > timeout:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                seen.update(target for target in fd_targets(process.pid) if expected_fd(target))
                return 124, sorted(seen)
            time.sleep(0.001)
        rc = process.returncode
        for target in fd_targets(process.pid):
            if expected_fd(target):
                seen.add(target)
    return int(rc), sorted(seen)


def run_capture(command: list[str], env: dict[str, str], log_path: Path, timeout: int = 30) -> int:
    with log_path.open("w", encoding="utf-8") as log:
        try:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                    env=env, timeout=timeout, check=False)
            return result.returncode
        except subprocess.TimeoutExpired:
            log.write(f"\nTIMEOUT after {timeout}s\n")
            return 124


def cached_compile(command: list[str], env: dict[str, str], log_path: Path, timeout: int,
                   cache_name: str, source_paths: list[Path]) -> tuple[int, Path, bool]:
    """Cache compiler output by compiler identity, flags and source hashes."""
    compiler = shutil.which(command[0])
    if not compiler:
        return 127, Path(), False
    version = subprocess.run([compiler, "--version"], capture_output=True, text=True, check=False)
    identity = {"compiler": str(Path(compiler).resolve()),
                "version": (version.stdout or version.stderr).splitlines()[:2],
                "command": ["<compiler>" if i == 0 else
                            ("<output>" if i > 0 and command[i - 1] == "-o" else v)
                            for i, v in enumerate(command)],
                "sources": {str(p): sha256(p) for p in source_paths}}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "carbide" / "hwqual" / key
    root.mkdir(parents=True, exist_ok=True)
    cached = root / cache_name
    if cached.is_file() and os.access(cached, os.X_OK):
        log_path.write_text(f"CACHE HIT: {cached}\\nKEY: {key}\\n", encoding="utf-8")
        return 0, cached, True
    temporary = root / f".{cache_name}.tmp-{os.getpid()}"
    build = list(command)
    try:
        build[build.index("-o") + 1] = str(temporary)
    except (ValueError, IndexError):
        log_path.write_text("ERROR: compiler command has no -o output argument\\n", encoding="utf-8")
        return 2, Path(), False
    with log_path.open("w", encoding="utf-8") as log:
        log.write(f"CACHE MISS: {key}\\n")
        try:
            result = subprocess.run(build, stdout=log, stderr=subprocess.STDOUT,
                                    env=env, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            log.write(f"\\nTIMEOUT after {timeout}s\\n")
            return 124, Path(), False
    if result.returncode != 0 or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        return result.returncode or 1, Path(), False
    temporary.chmod(0o755)
    os.replace(temporary, cached)
    return 0, cached, False


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rknn-demo-dir", type=Path, required=True,
                        help="authorized Rockchip demo output directory containing rknn_matmul_api_demo and lib/")
    parser.add_argument("--rknn-adapter", type=Path,
                        help="optional operator-built, authorized adapter shared library; omit for vendor-demo + MI50 bring-up only")
    parser.add_argument("--hipcc", default="hipcc", help="HIP compiler (default: hipcc)")
    parser.add_argument("--cxx", default="g++", help="C++ compiler for Carbide's adapter harness")
    parser.add_argument("--output-dir", type=Path, help="evidence directory (default: /tmp/carbide-hwqual-UTC)")
    parser.add_argument("--sampler-seconds", type=int, default=10)
    parser.add_argument("--command-timeout", type=int, default=180)
    parser.add_argument("--allow-non-orange-pi", action="store_true",
                        help="diagnostic-only override for another RK3588; result will not qualify the requested board")
    parser.add_argument("--allow-missing-device-fd", action="store_true",
                        help="diagnostic-only override; process-specific accelerator fd evidence is then not a pass")
    args = parser.parse_args()
    if args.sampler_seconds < 1 or args.sampler_seconds > 3600:
        parser.error("--sampler-seconds must be between 1 and 3600")
    if args.command_timeout < 1 or args.command_timeout > 3600:
        parser.error("--command-timeout must be between 1 and 3600")

    repo = Path(__file__).resolve().parents[3]
    npu_probe = repo / "scripts/probe-rk3588-npu.py"
    npu_sampler = repo / "scripts/sample-rk3588-npu.py"
    hip_source = Path(__file__).with_name("mi50_hip_qualification.cpp")
    adapter_source = Path(__file__).with_name("cpp/src/matmul_conformance.cpp")
    adapter_include = Path(__file__).with_name("cpp/include")

    demo_dir = args.rknn_demo_dir.resolve()
    demo = demo_dir / "rknn_matmul_api_demo"
    demo_lib = demo_dir / "lib"
    adapter = args.rknn_adapter.resolve() if args.rknn_adapter else None
    if not demo.is_file() or not os.access(demo, os.X_OK):
        parser.error(f"not an executable official demo: {demo}")
    if not demo_lib.is_dir():
        parser.error(f"demo runtime directory missing: {demo_lib}")
    if adapter is not None and not adapter.is_file():
        parser.error(f"adapter library missing: {adapter}")
    if not npu_probe.is_file() or not npu_sampler.is_file() or not hip_source.is_file():
        parser.error("run this script from a complete Carbide checkout")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = args.output_dir or Path("/tmp") / f"carbide-hwqual-{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    base_env = os.environ.copy()
    base_env["HSA_USERPTR_FOR_PAGED_MEM"] = "0"
    if base_env.get("HSA_FORCE_FINE_GRAIN_PCIE", "").strip().lower() in {"1", "true", "yes"}:
        parser.error("HSA_FORCE_FINE_GRAIN_PCIE=1 is prohibited for this non-coherent PCIe target")
    env = base_env.copy()
    env["LD_LIBRARY_PATH"] = str(demo_lib) + (
        ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
    )
    hip_env = base_env.copy()

    git_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False
    )
    git_branch = subprocess.run(
        ["git", "-C", str(repo), "branch", "--show-current"],
        capture_output=True, text=True, check=False
    )
    git_status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                                capture_output=True, text=True, check=False)
    git_diff = subprocess.run(["git", "-C", str(repo), "diff", "--binary", "HEAD"],
                              capture_output=True, check=False)
    report: dict[str, Any] = {
        "schema_version": 1,
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "repository_head": git_head.stdout.strip() if git_head.returncode == 0 else None,
        "repository_branch": git_branch.stdout.strip() if git_branch.returncode == 0 else None,
        "repository_dirty": bool(git_status.stdout.strip()) if git_status.returncode == 0 else None,
        "repository_diff_sha256": hashlib.sha256(git_diff.stdout).hexdigest() if git_diff.returncode == 0 else None,
        "host": {},
        "inputs": {},
        "gates": {},
        "limitations": [
            "A successful NPU vendor demo does not prove the Carbide adapter; the separate adapter gate is mandatory.",
            "The host-side adapter flags are metadata, not proof; this runner additionally samples process file descriptors for the NPU device node.",
            "HIP exact parity proves this bounded gfx906 kernel path, not ROCm support for all libraries or LLM inference.",
            "The test does not benchmark model throughput, power, thermal stability, or simultaneous NPU/GPU contention.",
            "The two accelerators have separate memory spaces; this test does not claim unified memory or transparent work sharing.",
        ],
    }

    model = read_text(Path("/proc/device-tree/model")) or read_text(Path("/sys/firmware/devicetree/base/model"))
    compatible_raw = read_text(Path("/proc/device-tree/compatible")) or read_text(Path("/sys/firmware/devicetree/base/compatible"))
    compatible = [x for x in compatible_raw.split() if x]
    meminfo = read_text(Path("/proc/meminfo"))
    mem_total_kib = 0
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            try:
                mem_total_kib = int(line.split()[1])
            except (IndexError, ValueError):
                pass
    board_ok = is_orange_pi_5_plus(model, compatible)
    report["host"] = {
        "model": model,
        "compatible": compatible,
        "architecture": platform.machine(),
        "kernel": platform.release(),
        "memory_total_kib": mem_total_kib,
        "orange_pi_5_plus_match": board_ok,
        "uname": subprocess.run(["uname", "-a"], capture_output=True, text=True, check=False).stdout.strip(),
    }
    report["inputs"] = {
        "rknn_demo": str(demo),
        "rknn_demo_sha256": sha256(demo),
        "rknn_runtime_libraries": [
            {"path": str(p), "sha256": sha256(p)}
            for p in sorted(demo_lib.glob("*.so*")) if p.is_file()
        ],
        "adapter": str(adapter) if adapter else None,
        "adapter_sha256": sha256(adapter) if adapter else None,
        "hip_source_sha256": sha256(hip_source),
        "runner_sha256": sha256(Path(__file__)),
        "npu_probe_sha256": sha256(npu_probe),
        "npu_sampler_sha256": sha256(npu_sampler),
        "hsa_userptr_for_paged_mem": env["HSA_USERPTR_FOR_PAGED_MEM"],
    }
    write_json(out / "initial-inventory.json", report["host"])

    if platform.machine() not in {"aarch64", "arm64"}:
        report["gates"]["board_identity"] = {"status": "fail", "reason": "host is not ARM64"}
    elif mem_total_kib < 14 * 1024 * 1024:
        report["gates"]["board_identity"] = {"status": "fail", "reason": "less than 14 GiB RAM visible; 16 GB board configuration not established"}
    elif not board_ok and not args.allow_non_orange_pi:
        report["gates"]["board_identity"] = {"status": "fail", "reason": "device tree does not identify Orange Pi 5 Plus"}
    else:
        report["gates"]["board_identity"] = {
            "status": "pass" if board_ok else "diagnostic-only",
            "reason": "ARM64, RK3588 board identity and at least 14 GiB visible RAM checked",
        }

    if report["gates"]["board_identity"]["status"] == "fail":
        report["overall"] = "FAIL"
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write_json(out / "qualification-report.json", report)
        print(json.dumps({"overall": "FAIL", "evidence_dir": str(out),
                          "gates": report["gates"],
                          "report": str(out / "qualification-report.json")}, indent=2))
        return 1

    probe_cmd = [sys.executable, str(npu_probe), "--require-bound",
                 "--runtime-search-dir", str(demo_lib)]
    probe_rc = run_capture(probe_cmd, env, out / "rknpu-probe.json")
    try:
        probe = json.loads((out / "rknpu-probe.json").read_text())
    except (OSError, json.JSONDecodeError):
        probe = {}
    npu_nodes: set[str] = set()
    npu_devices = probe.get("npu", {}).get("devices", [])
    for device in npu_devices:
        for interface in device.get("interfaces", []):
            node = interface.get("node", {})
            if node.get("exists") and node.get("character_device"):
                npu_nodes.add(node.get("path", ""))
    drivers = sorted({device.get("driver") for device in npu_devices if device.get("driver")})
    strict_npu_inventory = (
        len(npu_devices) == 3
        and all(device.get("driver") == "rknpu" for device in npu_devices)
        and len(npu_nodes) >= 1
    )
    report["gates"]["rknpu_inventory"] = {
        "status": "pass" if probe_rc == 0 and strict_npu_inventory else "fail",
        "probe_exit": probe_rc,
        "detected_core_count": len(npu_devices),
        "expected_core_count": 3,
        "driver_owners": drivers,
        "all_cores_exclusively_rknpu": strict_npu_inventory,
        "bound_devices": npu_devices,
        "candidate_npu_character_nodes": sorted(x for x in npu_nodes if x),
    }

    sampler_log = (out / "npu-telemetry.json").open("w", encoding="utf-8")
    sampler = subprocess.Popen(
        [sys.executable, str(npu_sampler), "--duration", str(args.sampler_seconds), "--interval", "1"],
        stdout=sampler_log, stderr=subprocess.STDOUT, env=env, text=True
    )
    npu_fd_match = lambda target: any(target == node or target.startswith(node + " (deleted)") for node in npu_nodes if node)
    demo_rc, demo_npu_fds = run_monitored(
        [str(demo), "2", "4", "64", "32"], env,
        out / "rknn-official-matmul.log", npu_fd_match, args.command_timeout
    )
    demo_npu_fd_ok = bool(demo_npu_fds)
    report["gates"]["rknn_official_demo"] = {
        "status": "pass" if demo_rc == 0 and demo_npu_fd_ok else ("diagnostic-only" if demo_rc == 0 and args.allow_missing_device_fd else "fail"),
        "exit_code": demo_rc,
        "process_opened_npu_device_nodes": demo_npu_fds,
        "process_specific_device_evidence": demo_npu_fd_ok,
        "shape": {"m": 4, "k": 64, "n": 32, "type": "INT8xINT8->INT32"},
    }

    if adapter is None:
        adapter_rc = None
        npu_fds: list[str] = []
        report["gates"]["rknn_carbide_adapter"] = {
            "status": "blocked",
            "reason": "no authorized external Carbide adapter supplied; vendor-demo bring-up can still be run",
            "process_opened_npu_device_nodes": [],
            "process_specific_device_evidence": False,
        }
    else:
        harness = out / "matmul-conformance"
        cxx = shutil.which(args.cxx)
        if not cxx:
            harness_rc = 127
            (out / "matmul-conformance-build.log").write_text(f"compiler not found: {args.cxx}\n")
        else:
            harness_rc = run_capture([
                cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                "-I", str(adapter_include), str(adapter_source), "-ldl", "-o", str(harness)
            ], env, out / "matmul-conformance-build.log", args.command_timeout)
        if harness_rc == 0:
            adapter_rc, npu_fds = run_monitored(
                [str(harness), "--adapter", str(adapter), "--require-rknn"],
                env, out / "rknn-carbide-conformance.log", npu_fd_match, args.command_timeout
            )
        else:
            adapter_rc, npu_fds = harness_rc, []
        npu_fd_ok = bool(npu_fds)
        report["gates"]["rknn_carbide_adapter"] = {
            "status": "pass" if adapter_rc == 0 and npu_fd_ok else ("diagnostic-only" if adapter_rc == 0 and args.allow_missing_device_fd else "fail"),
            "exit_code": adapter_rc,
            "process_opened_npu_device_nodes": npu_fds,
            "process_specific_device_evidence": npu_fd_ok,
            "diagnostic_override_used": args.allow_missing_device_fd,
        }

    hipcc = shutil.which(args.hipcc)
    hip_binary = out / "mi50-hip-qualification"
    if not hipcc:
        hip_build_rc = 127
        (out / "mi50-hip-build.log").write_text(f"HIP compiler not found: {args.hipcc}\n")
    else:
        hip_build_rc, cached_hip, cache_hit = cached_compile([
            hipcc, "-std=c++17", "-O2", "--offload-arch=gfx906",
            str(hip_source), "-o", str(hip_binary)
        ], hip_env, out / "mi50-hip-build.log", args.command_timeout,
           "mi50-hip-qualification", [hip_source])
        if hip_build_rc == 0:
            hip_binary = cached_hip
    report["gates"]["mi50_hip_build"] = {
        "status": "pass" if hip_build_rc == 0 else "fail",
        "exit_code": hip_build_rc,
        "compiler": hipcc,
        "target": "gfx906",
        "cache_hit": cache_hit if hipcc else False,
        "binary": str(hip_binary) if hip_build_rc == 0 else None,
        "binary_sha256": sha256(hip_binary) if hip_build_rc == 0 else None,
    }
    if hip_build_rc == 0:
        gpu_fd_match = lambda target: target == "/dev/kfd" or (
            target.startswith("/dev/dri/renderD") and " (deleted)" not in target
        )
        hip_rc, gpu_fds = run_monitored(
            [str(hip_binary)], hip_env, out / "mi50-hip-qualification.log",
            gpu_fd_match, args.command_timeout
        )
    else:
        hip_rc, gpu_fds = hip_build_rc, []
    gpu_fd_ok = "/dev/kfd" in gpu_fds and any(x.startswith("/dev/dri/renderD") for x in gpu_fds)
    report["gates"]["mi50_hip_execution"] = {
        "status": "pass" if hip_rc == 0 and gpu_fd_ok else ("diagnostic-only" if hip_rc == 0 and args.allow_missing_device_fd else "fail"),
        "exit_code": hip_rc,
        "process_opened_gpu_device_nodes": gpu_fds,
        "process_specific_device_evidence": gpu_fd_ok,
        "diagnostic_override_used": args.allow_missing_device_fd,
    }

    # Telemetry overlaps accelerator work and cannot serialize the HIP path.
    try:
        sampler_rc = sampler.wait(timeout=args.sampler_seconds + 30)
    except subprocess.TimeoutExpired:
        sampler.terminate()
        try:
            sampler.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sampler.kill()
            sampler.wait()
        sampler_rc = 124
    sampler_log.close()
    report["gates"]["npu_telemetry"] = {
        "status": "pass" if sampler_rc == 0 else "warning",
        "exit_code": sampler_rc,
        "duration_seconds": args.sampler_seconds,
        "note": "Telemetry overlaps NPU and MI50 work; corroborating evidence only.",
    }

    optional = {}
    for command, filename in (([args.hipcc, "--version"], "hipcc-version.txt"),
                              (["hipconfig", "--full"], "hipconfig.txt"),
                              (["rocminfo"], "rocminfo.txt"),
                              (["rocm-smi"], "rocm-smi.txt"),
                              (["lspci", "-nnk"], "lspci-nnk.txt")):
        executable = shutil.which(command[0])
        if executable:
            diagnostic_env = hip_env if command[0] != "lspci" else base_env
            rc = run_capture([executable, *command[1:]], diagnostic_env, out / filename, 60)
            optional[filename] = {"exit_code": rc}
    report["optional_diagnostics"] = optional
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()

    bringup_gates = ["board_identity", "rknpu_inventory", "rknn_official_demo",
                     "mi50_hip_build", "mi50_hip_execution"]
    bringup_passed = all(report["gates"].get(name, {}).get("status") == "pass" for name in bringup_gates)
    adapter_status = report["gates"]["rknn_carbide_adapter"]["status"]
    if not bringup_passed or adapter_status == "fail":
        report["overall"] = "FAIL"
    elif adapter_status == "pass":
        report["overall"] = "PASS"
    else:
        report["overall"] = "PARTIAL"
    write_json(out / "qualification-report.json", report)
    print(json.dumps({
        "overall": report["overall"],
        "evidence_dir": str(out),
        "gates": report["gates"],
        "report": str(out / "qualification-report.json"),
    }, indent=2))
    return 0 if report["overall"] == "PASS" else (2 if report["overall"] == "PARTIAL" else 1)


if __name__ == "__main__":
    raise SystemExit(main())
