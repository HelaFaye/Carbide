#!/usr/bin/env python3
"""Offline tests for the repository-root ./test active hardware entry point."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
CORES = ("fdab0000.npu", "fdac0000.npu", "fdad0000.npu")


def driver_commits() -> dict[str, str]:
    """Every place that pins the RKNPU driver source commit."""
    found = {}
    for rel in (
        "test",
        "scripts/ci/build-rk3588-rknpu-module.sh",
        "scripts/ci/build-rk3588-rknpu-armbian-current.sh",
        ".github/workflows/rknpu-candidate.yml",
    ):
        match = re.search(r'DRIVER_COMMIT[=:]\s*"?([0-9a-f]{40})', (REPO / rel).read_text())
        if match:
            found[rel] = match.group(1)
    return found


def make_cores(root: Path, driver: str | None) -> None:
    for name in CORES:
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


class TestEntrypointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.work = self.tmp / "work"
        self.work.mkdir()

    def run_test(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        full_env = dict(os.environ, CARBIDE_CHECK_ROOT=str(self.root), **env)
        return subprocess.run(
            ["bash", str(REPO / "test"), *args], cwd=self.work, env=full_env,
            capture_output=True, text=True, check=False)

    def test_driver_commit_matches_the_module_builds(self) -> None:
        commits = driver_commits()
        self.assertIn("test", commits)
        self.assertIn("scripts/ci/build-rk3588-rknpu-module.sh", commits)
        self.assertEqual(len(set(commits.values())), 1, commits)

    def test_patches_it_applies_exist(self) -> None:
        text = (REPO / "test").read_text()
        patches = re.findall(r'"(patches/rknpu/[^"]+\.patch)"', text)
        self.assertEqual(len(patches), 2)
        for patch in patches:
            self.assertTrue((REPO / patch).is_file(), patch)

    def test_unbound_npu_stops_before_building(self) -> None:
        make_cores(self.root, None)
        result = self.run_test("memsync")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no bound RKNPU driver; run 'sudo ./check npu'", result.stdout)
        self.assertIn("RESULT: FAIL", result.stdout)
        self.assertEqual(len(list(self.work.glob("carbide-test-memsync-*.log"))), 1)

    def test_missing_compiler_names_the_package(self) -> None:
        make_cores(self.root, "rknpu")
        result = self.run_test("memsync", CC="carbide-no-such-cc")
        self.assertEqual(result.returncode, 1)
        self.assertIn("'carbide-no-such-cc' is missing; install it with: sudo apt install gcc git",
                      result.stdout)

    def test_non_numeric_arguments_are_rejected(self) -> None:
        make_cores(self.root, "rknpu")
        result = self.run_test("memsync", "eight", "10")
        self.assertEqual(result.returncode, 1)
        self.assertIn("threads and iters must be positive integers", result.stdout)

    def test_unknown_test_is_a_usage_error(self) -> None:
        result = self.run_test("gpu")
        self.assertEqual(result.returncode, 64)
        self.assertIn("Unknown test: gpu", result.stderr)
        self.assertFalse(list(self.work.glob("carbide-test-*.log")))

    def test_help_lists_memsync(self) -> None:
        result = self.run_test("help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("sudo ./test memsync", result.stdout)


if __name__ == "__main__":
    unittest.main()
