#!/usr/bin/env python3
"""Offline tests for the read-only RK3588 NPU telemetry sampler."""
from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sample-rk3588-npu.py"
SPEC = importlib.util.spec_from_file_location("sample_rk3588_npu", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        content = content.encode("utf-8")
    path.write_bytes(content)


class NPUTelemetryTests(unittest.TestCase):
    def test_vendor_core_load_parser_accepts_three_core_sample(self):
        parsed = MODULE.parse_core_load(
            "NPU load:  Core0: 51%, Core1: 49%, Core2: 0%,"
        )
        self.assertEqual(
            parsed,
            [
                {"core": 0, "load_pct": 51},
                {"core": 1, "load_pct": 49},
                {"core": 2, "load_pct": 0},
            ],
        )

    def test_devfreq_load_parser_accepts_documented_formats(self):
        self.assertEqual(MODULE.parse_devfreq_load("67@1000000000Hz"), 67)
        self.assertEqual(MODULE.parse_devfreq_load("42"), 42)
        self.assertIsNone(MODULE.parse_devfreq_load("101@1000000000Hz"))
        self.assertIsNone(MODULE.parse_devfreq_load("not-a-load"))

    def test_irq_parser_filters_to_npu_descriptors(self):
        raw = (
            "           CPU0       CPU1       CPU2\n"
            " 34:         12          4          0 GICv3  fdab0000.npu\n"
            " 35:        100        200        300 GICv3  eth0\n"
            " 36:          3          2          1 GICv3  rknpu_irq\n"
        )
        parsed = MODULE.parse_npu_interrupts(raw)
        self.assertEqual([item["irq"] for item in parsed], [34, 36])
        self.assertEqual(parsed[0]["total_count"], 16)
        self.assertEqual(parsed[1]["counts_per_cpu"], [3, 2, 1])

    def test_meminfo_reports_shared_memory_and_cma_bytes(self):
        parsed = MODULE.parse_meminfo(
            "MemTotal: 16384000 kB\nMemAvailable: 9000000 kB\n"
            "CmaTotal: 262144 kB\nCmaFree: 131072 kB\n"
        )
        self.assertEqual(parsed["mem_available_bytes"], 9000000 * 1024)
        self.assertEqual(parsed["cma_total_bytes"], 262144 * 1024)
        self.assertEqual(parsed["cma_free_bytes"], 131072 * 1024)

    def test_collect_sample_finds_npu_metrics_and_irq_deltas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            devfreq = root / "sys/class/devfreq/fdab0000.npu"
            write(devfreq / "name", "fdab0000.npu")
            write(devfreq / "load", "55@800000000Hz")
            write(devfreq / "cur_freq", "800000000")
            write(devfreq / "min_freq", "300000000")
            write(devfreq / "max_freq", "1000000000")
            write(devfreq / "available_frequencies", "300000000 600000000 1000000000")
            write(root / "sys/kernel/debug/rknpu/version", "RKNPU driver: v0.9.8")
            write(
                root / "sys/kernel/debug/rknpu/load",
                "NPU load: Core0: 51%, Core1: 49%, Core2: 0%,",
            )
            write(
                root / "proc/interrupts",
                " 34: 12 4 0 GICv3 fdab0000.npu\n",
            )
            write(
                root / "proc/meminfo",
                "MemAvailable: 9000000 kB\nCmaTotal: 262144 kB\nCmaFree: 131072 kB\n",
            )
            previous = {34: 10}

            sample = MODULE.collect_sample(root, 1.0, previous)
            self.assertEqual(sample["rknpu_debugfs"]["driver_version"], "RKNPU driver: v0.9.8")
            self.assertEqual(sample["rknpu_debugfs"]["core_load"][0]["load_pct"], 51)
            self.assertEqual(sample["devfreq"][0]["load_pct"], 55)
            self.assertEqual(sample["devfreq"][0]["cur_freq_hz"], 800000000)
            self.assertEqual(sample["interrupts"][0]["delta_count"], 6)
            self.assertEqual(sample["memory"]["cma_free_bytes"], 131072 * 1024)

    def test_activity_summary_is_explicitly_not_model_execution_proof(self):
        sample = {
            "rknpu_debugfs": {
                "core_load": [{"core": 0, "load_pct": 65}],
            },
            "devfreq": [{"load_pct": 40}],
            "interrupts": [{"delta_count": 5}],
        }
        summary = MODULE.sample_summary([sample])
        self.assertTrue(summary["rknpu_debugfs_nonzero_load_seen"])
        self.assertTrue(summary["devfreq_nonzero_load_seen"])
        self.assertTrue(summary["npu_irq_delta_seen"])
        self.assertFalse(summary["model_execution_proven"])

    def test_devfreq_symlink_is_resolved_inside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "root"
            target = root / "sys/devices/platform/fdab0000.npu"
            write(target / "name", "fdab0000.npu")
            write(target / "cur_freq", "600000000")
            class_root = root / "sys/class/devfreq"
            class_root.mkdir(parents=True)
            (class_root / "fdab0000.npu").symlink_to(
                Path("../../devices/platform/fdab0000.npu"),
                target_is_directory=True,
            )
            nodes = MODULE.npu_devfreq_nodes(root)
            self.assertEqual(len(nodes), 1)
            self.assertEqual(nodes[0]["cur_freq_hz"], 600000000)
            self.assertEqual(nodes[0]["resolved_path"], str(target))

    def test_devfreq_symlink_outside_root_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "root"
            outside = base / "outside"
            write(outside / "name", "fdab0000.npu")
            write(outside / "cur_freq", "600000000")
            class_root = root / "sys/class/devfreq"
            class_root.mkdir(parents=True)
            (class_root / "fdab0000.npu").symlink_to(
                outside,
                target_is_directory=True,
            )
            self.assertEqual(MODULE.npu_devfreq_nodes(root), [])

    def test_device_tree_compatible_falls_back_to_firmware_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(
                root / "sys/firmware/devicetree/base/compatible",
                b"rockchip,rk3588-orangepi-5-plus" + bytes([0])
                + b"rockchip,rk3588" + bytes([0]),
            )
            report = MODULE.collect(root, 0.0, 1.0)
            self.assertEqual(
                report["host"]["device_tree_compatible"],
                ["rockchip,rk3588-orangepi-5-plus", "rockchip,rk3588"],
            )

    def test_require_telemetry_does_not_accept_version_string_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "sys/kernel/debug/rknpu/version", "RKNPU driver: v0.9.8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = MODULE.main([
                    "--root", str(root), "--duration", "0", "--require-telemetry",
                ])
            self.assertEqual(result, 2)

    def test_collect_zero_duration_returns_one_sample_and_thermal_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "proc/device-tree/model", "Orange Pi 5 Plus")
            write(root / "proc/sys/kernel/osrelease", "6.1.0-test")
            write(root / "sys/class/thermal/thermal_zone0/type", "soc-thermal")
            write(root / "sys/class/thermal/thermal_zone0/temp", "42500")
            report = MODULE.collect(root, 0.0, 1.0)
            self.assertEqual(report["sampling"]["sample_count"], 1)
            self.assertEqual(report["host"]["device_tree_model"], "Orange Pi 5 Plus")
            self.assertEqual(
                report["samples"][0]["thermal_zones"][0]["temperature_millicelsius"],
                42500,
            )
            self.assertFalse(report["summary"]["model_execution_proven"])

    def test_missing_telemetry_returns_empty_partial_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = MODULE.collect_sample(Path(tmp), 0.0)
            self.assertEqual(sample["rknpu_debugfs"]["core_load"], [])
            self.assertEqual(sample["devfreq"], [])
            self.assertEqual(sample["interrupts"], [])
            self.assertIsNone(sample["memory"]["mem_available_bytes"])


if __name__ == "__main__":
    unittest.main()
