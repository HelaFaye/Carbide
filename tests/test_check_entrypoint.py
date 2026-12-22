#!/usr/bin/env python3
"""Offline tests for the repository-root ./check hardware entry point."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
CORES = ("fdab0000.npu", "fdac0000.npu", "fdad0000.npu")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_core(root: Path, name: str, driver: str | None) -> None:
    device = root / "sys/devices/platform" / name
    (device / "of_node").mkdir(parents=True)
    (device / "of_node/compatible").write_bytes(b"rockchip,rk3588-rknn-core\x00")
    link = root / "sys/bus/platform/devices" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(os.path.relpath(device, link.parent), target_is_directory=True)
    if driver:
        driver_dir = root / "sys/bus/platform/drivers" / driver
        driver_dir.mkdir(parents=True, exist_ok=True)
        (device / "driver").symlink_to(
            os.path.relpath(driver_dir, device), target_is_directory=True)


class CheckEntrypointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        # A minimal copy of the checkout: ./check plus the probe it runs.
        self.repo = self.tmp / "carbide"
        (self.repo / "scripts").mkdir(parents=True)
        shutil.copy2(REPO / "check", self.repo / "check")
        shutil.copy2(REPO / "scripts/probe-rk3588-npu.py", self.repo / "scripts")
        self.root = self.tmp / "root"
        self.work = self.tmp / "work"
        self.work.mkdir()

    def add_mi50_stub(self, status: int) -> None:
        write(self.repo / "platform/mi50-arm/scripts/check-mi50.sh",
              f'printf "PASS stub mi50 CHECK_ROOT=%s\\n" "$CHECK_ROOT"\nexit {status}\n')

    def run_check(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, CARBIDE_CHECK_ROOT=str(self.root))
        return subprocess.run(
            ["bash", str(self.repo / "check"), *args], cwd=self.work, env=env,
            capture_output=True, text=True, check=False)

    def report(self) -> str:
        reports = sorted(self.work.glob("carbide-check-*.log"))
        self.assertEqual(len(reports), 1)
        return reports[0].read_text(encoding="utf-8")

    def test_npu_pass_with_three_bound_cores(self) -> None:
        for name in CORES:
            make_core(self.root, name, "rknpu")
        result = self.run_check("npu")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS npu: 3/3 cores bound (driver: rknpu)", result.stdout)
        self.assertIn("RESULT: PASS", self.report())

    def test_npu_fail_reports_deferral_reason(self) -> None:
        for name in CORES:
            make_core(self.root, name, None)
        write(self.root / "sys/kernel/debug/devices_deferred",
              "".join(f"{name}\tplatform: supplier 1-0042 not ready\n" for name in CORES))
        result = self.run_check("npu")
        self.assertEqual(result.returncode, 1)
        text = self.report()
        self.assertIn("FAIL npu: 0/3 cores bound", text)
        self.assertIn("deferred fdab0000.npu: platform: supplier 1-0042 not ready", text)
        self.assertIn("RESULT: FAIL", text)

    def test_mi50_missing_submodule_names_the_fix(self) -> None:
        result = self.run_check("mi50")
        self.assertEqual(result.returncode, 1)
        self.assertIn("submodule update --init platform/mi50-arm", result.stdout)

    def test_mi50_delegates_with_check_root(self) -> None:
        self.add_mi50_stub(0)
        result = self.run_check("mi50")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(f"PASS stub mi50 CHECK_ROOT={self.root}", result.stdout)

    def test_mi50_no_gpu_status_is_a_fail(self) -> None:
        self.add_mi50_stub(2)
        result = self.run_check("mi50")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL mi50: no MI50 GPU found", result.stdout)

    def test_all_runs_every_check(self) -> None:
        for name in CORES:
            make_core(self.root, name, "rknpu")
        self.add_mi50_stub(0)
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("== NPU (RK3588) ==", result.stdout)
        self.assertIn("== MI50 (AMD gfx906) ==", result.stdout)

    def test_unknown_check_is_a_usage_error(self) -> None:
        result = self.run_check("gpu")
        self.assertEqual(result.returncode, 64)
        self.assertIn("Unknown check: gpu", result.stderr)
        self.assertFalse(list(self.work.glob("carbide-check-*.log")))


if __name__ == "__main__":
    unittest.main()
