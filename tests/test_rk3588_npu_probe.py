#!/usr/bin/env python3
"""Offline tests for read-only RK3588 NPU discovery."""
from __future__ import annotations

import contextlib
import hashlib
import io
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/probe-rk3588-npu.py"
SPEC = importlib.util.spec_from_file_location("probe_rk3588_npu", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def write(path: Path, content: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        content = content.encode("utf-8")
    path.write_bytes(content)


def make_npu_platform_device(root: Path, device_name: str, driver: str | None) -> None:
    device = root / "sys/devices/platform" / device_name
    write(
        device / "of_node/compatible",
        b"rockchip,rk3588-rknn-core\x00rockchip,rk3588\x00",
    )
    platform_entry = root / "sys/bus/platform/devices" / device_name
    platform_entry.parent.mkdir(parents=True, exist_ok=True)
    platform_entry.symlink_to(
        os.path.relpath(device, platform_entry.parent),
        target_is_directory=True,
    )
    if driver:
        driver_path = root / "sys/bus/platform/drivers" / driver
        driver_path.mkdir(parents=True, exist_ok=True)
        (device / "driver").symlink_to(
            os.path.relpath(driver_path, device),
            target_is_directory=True,
        )


def make_npu(root: Path, driver: str | None, class_name: str = "drm") -> Path:
    device = root / "sys/devices/platform/fdab0000.npu"
    write(
        device / "of_node/compatible",
        b"rockchip,rk3588-rknn-core\x00rockchip,rk3588\x00",
    )
    platform_entry = root / "sys/bus/platform/devices/fdab0000.npu"
    platform_entry.parent.mkdir(parents=True, exist_ok=True)
    platform_entry.symlink_to(
        os.path.relpath(device, platform_entry.parent),
        target_is_directory=True,
    )

    if driver:
        driver_path = root / "sys/bus/platform/drivers" / driver
        driver_path.mkdir(parents=True, exist_ok=True)
        (device / "driver").symlink_to(
            os.path.relpath(driver_path, device),
            target_is_directory=True,
        )

    if class_name == "drm":
        name = "renderD129"
    elif class_name == "accel":
        name = "accel0"
    else:
        name = "rknpu"
    class_entry = root / "sys/class" / class_name / name
    class_entry.mkdir(parents=True, exist_ok=True)
    (class_entry / "device").symlink_to(
        os.path.relpath(device, class_entry),
        target_is_directory=True,
    )
    write(class_entry / "dev", "226:129" if class_name == "drm" else "10:128")

    if class_name == "drm":
        node = root / "dev/dri" / name
    elif class_name == "accel":
        node = root / "dev/accel" / name
    else:
        node = root / "dev" / name
    write(node, b"fixture only; never opened")
    node.chmod(0o660)
    return node


class NPUProbeTests(unittest.TestCase):
    def test_vendor_rknpu_driver_and_drm_node_are_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "proc/device-tree/model", b"Orange Pi 5 Plus\x00")
            write(
                root / "proc/device-tree/compatible",
                b"rockchip,rk3588-orangepi-5-plus\x00rockchip,rk3588\x00",
            )
            write(root / "proc/sys/kernel/osrelease", "7.2.5-test")
            write(root / "proc/meminfo", "MemTotal:       16384000 kB\n")
            node = make_npu(root, "rknpu", "drm")

            report = MODULE.collect(root)
            self.assertEqual(report["host"]["device_tree_model"], "Orange Pi 5 Plus")
            self.assertEqual(report["host"]["memory_total_bytes"], 16384000 * 1024)
            self.assertEqual(report["npu"]["status"], "driver-bound")
            self.assertEqual(len(report["npu"]["devices"]), 1)

            device = report["npu"]["devices"][0]
            self.assertEqual(device["driver"], "rknpu")
            self.assertEqual(device["driver_stack"], "rockchip-rknpu")
            self.assertEqual(len(device["interfaces"]), 1)
            interface = device["interfaces"][0]
            self.assertEqual(interface["class"], "drm")
            self.assertEqual(interface["name"], "renderD129")
            self.assertEqual(interface["node"]["path"], str(node))
            self.assertTrue(interface["node"]["exists"])
            self.assertFalse(interface["node"]["character_device"])
            self.assertFalse(interface["node"]["device_number_matches_sysfs"])
            self.assertEqual(
                device["runtime_qualification"],
                "not-tested",
            )
            self.assertFalse(device["npu_execution_proven"])

    def test_mainline_rocket_is_classified_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_npu(root, "rocket", "accel")
            report = MODULE.collect(root)
            device = report["npu"]["devices"][0]
            self.assertEqual(device["driver_stack"], "mainline-rocket")
            self.assertIn("RKLLM", device["runtime_guidance"])
            self.assertEqual(device["interfaces"][0]["class"], "accel")

    def test_device_tree_node_without_driver_is_not_reported_as_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_npu(root, None, "misc")
            report = MODULE.collect(root)
            self.assertEqual(
                report["npu"]["status"],
                "device-tree-node-present-driver-unbound",
            )
            self.assertFalse(report["npu"]["driver_bound"])
            self.assertEqual(report["npu"]["devices"][0]["driver_stack"], "unbound")

    def test_no_npu_is_a_valid_inventory_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = MODULE.collect(Path(tmp))
            self.assertEqual(report["npu"]["status"], "not-detected")
            self.assertFalse(report["npu"]["detected"])
            self.assertEqual(report["npu"]["devices"], [])

    def test_class_node_for_an_unrelated_device_is_not_associated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = root / "sys/devices/platform/fdab0000.npu"
            write(
                device / "of_node/compatible",
                b"rockchip,rk3588-rknpu\x00",
            )
            platform_entry = root / "sys/bus/platform/devices/fdab0000.npu"
            platform_entry.parent.mkdir(parents=True, exist_ok=True)
            platform_entry.symlink_to(
                os.path.relpath(device, platform_entry.parent),
                target_is_directory=True,
            )
            unrelated = root / "sys/devices/platform/fd000000.gpu"
            unrelated.mkdir(parents=True)
            class_entry = root / "sys/class/drm/renderD128"
            class_entry.mkdir(parents=True)
            (class_entry / "device").symlink_to(
                os.path.relpath(unrelated, class_entry),
                target_is_directory=True,
            )
            write(class_entry / "dev", "226:128")

            report = MODULE.collect(root)
            self.assertEqual(report["npu"]["devices"][0]["interfaces"], [])

    def test_require_bound_returns_two_without_a_bound_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_npu(root, None, "misc")
            result = MODULE.main(["--root", str(root), "--require-bound"])
            self.assertEqual(result, 2)

    def test_all_three_rknpu_cores_have_single_vendor_driver_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("fdab0000.npu", "fdac0000.npu", "fdad0000.npu"):
                make_npu_platform_device(root, name, "rknpu")

            report = MODULE.collect(root)
            ownership = report["npu"]["driver_ownership"]
            self.assertEqual(ownership["status"], "single-owner")
            self.assertEqual(ownership["owners"], ["rknpu"])
            self.assertEqual(ownership["device_count"], 3)
            self.assertEqual(ownership["unbound_device_count"], 0)

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = MODULE.main([
                    "--root", str(root),
                    "--require-driver-owner", "rknpu",
                    "--expect-device-count", "3",
                ])
            self.assertEqual(result, 0)

    def test_require_driver_owner_matches_uppercase_platform_driver(self):
        # rknpu.ko registers its platform driver as "RKNPU"; the documented
        # board command passes --require-driver-owner rknpu.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("fdab0000.npu", "fdac0000.npu", "fdad0000.npu"):
                make_npu_platform_device(root, name, "RKNPU")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = MODULE.main([
                    "--root", str(root),
                    "--require-driver-owner", "rknpu",
                    "--expect-device-count", "3",
                ])
            self.assertEqual(result, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(MODULE.main([
                    "--root", str(root),
                    "--require-driver-owner", "rocket",
                ]), 3)

    def test_mixed_rocket_rknpu_and_unbound_cores_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_npu_platform_device(root, "fdab0000.npu", "rknpu")
            make_npu_platform_device(root, "fdac0000.npu", "rocket")
            make_npu_platform_device(root, "fdad0000.npu", None)

            report = MODULE.collect(root)
            ownership = report["npu"]["driver_ownership"]
            self.assertEqual(ownership["status"], "mixed")
            self.assertEqual(ownership["owners"], ["rknpu", "rocket"])
            self.assertEqual(ownership["unbound_device_count"], 1)

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = MODULE.main([
                    "--root", str(root),
                    "--require-driver-owner", "rknpu",
                    "--expect-device-count", "3",
                ])
            self.assertEqual(result, 3)

    def test_wrong_npu_core_count_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_npu_platform_device(root, "fdab0000.npu", "rknpu")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = MODULE.main([
                    "--root", str(root),
                    "--require-driver-owner", "rknpu",
                    "--expect-device-count", "3",
                ])
            self.assertEqual(result, 4)



    def test_runtime_libraries_are_found_and_fingerprinted_without_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rknn_bytes = b"synthetic librknnrt fixture"
            rknn_real = root / "usr/lib/aarch64-linux-gnu/librknnrt.so.2.3.2"
            write(rknn_real, rknn_bytes)
            rknn_link = rknn_real.parent / "librknnrt.so"
            rknn_link.symlink_to(rknn_real.name)

            rkllm_bytes = b"synthetic librkllmrt fixture"
            rkllm_path = root / "opt/rockchip/rknn-llm/runtime/aarch64/librkllmrt.so"
            write(rkllm_path, rkllm_bytes)

            report = MODULE.collect(root)
            runtimes = report["userspace_runtimes"]
            self.assertEqual(runtimes["status"], "files-present-version-not-queried")
            self.assertFalse(runtimes["runtime_api_invoked"])

            rknn = next(item for item in runtimes["libraries"] if item["runtime"] == "rknn")
            self.assertIn("usr/lib/aarch64-linux-gnu/librknnrt.so", rknn["paths"])
            self.assertEqual(
                rknn["resolved_path"],
                "usr/lib/aarch64-linux-gnu/librknnrt.so.2.3.2",
            )
            self.assertEqual(rknn["size_bytes"], len(rknn_bytes))
            self.assertEqual(rknn["sha256"], hashlib.sha256(rknn_bytes).hexdigest())
            self.assertIsNone(rknn["reported_version"])

            rkllm = next(item for item in runtimes["libraries"] if item["runtime"] == "rkllm")
            self.assertEqual(rkllm["size_bytes"], len(rkllm_bytes))
            self.assertEqual(rkllm["sha256"], hashlib.sha256(rkllm_bytes).hexdigest())

    def test_runtime_search_dir_accepts_an_absolute_target_path_under_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library_bytes = b"external SDK fixture"
            library = root / "vendor-sdk/runtime/lib/librknnrt.so"
            write(library, library_bytes)

            report = MODULE.collect(root, [Path("/vendor-sdk/runtime/lib")])
            runtimes = report["userspace_runtimes"]
            self.assertEqual(len(runtimes["libraries"]), 1)
            self.assertEqual(
                runtimes["libraries"][0]["resolved_path"],
                "vendor-sdk/runtime/lib/librknnrt.so",
            )
            self.assertEqual(
                runtimes["libraries"][0]["sha256"],
                hashlib.sha256(library_bytes).hexdigest(),
            )



    def test_runtime_search_root_symlink_is_resolved_inside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library_bytes = b"symlinked Rockchip SDK fixture"
            sdk_library = root / "vendor-sdk/rknn/runtime/aarch64/librknnrt.so"
            write(sdk_library, library_bytes)

            search_link = root / "opt/rockchip"
            search_link.parent.mkdir(parents=True, exist_ok=True)
            search_link.symlink_to(
                os.path.relpath(sdk_library.parent, search_link.parent),
                target_is_directory=True,
            )

            report = MODULE.collect(root)
            libraries = report["userspace_runtimes"]["libraries"]
            self.assertEqual(len(libraries), 1)
            self.assertEqual(libraries[0]["runtime"], "rknn")
            self.assertEqual(
                libraries[0]["resolved_path"],
                "vendor-sdk/rknn/runtime/aarch64/librknnrt.so",
            )
            self.assertEqual(
                libraries[0]["sha256"],
                hashlib.sha256(library_bytes).hexdigest(),
            )

CORES = ("fdab0000.npu", "fdac0000.npu", "fdad0000.npu")


class NPUBindingDiagnosisTests(unittest.TestCase):
    """Unbound-core diagnosis from deferred probe, NPU supply and SCMI state."""

    def make_unbound_board(self, root: Path) -> None:
        for name in CORES:
            make_npu_platform_device(root, name, None)
        write(root / "proc/device-tree/model", "Xunlong Orange Pi 5 Plus\x00")
        deferred = "".join(f"{name}\tplatform: supplier 1-0042 not ready\n" for name in CORES)
        write(root / "sys/kernel/debug/devices_deferred",
              deferred + "fe2c0000.mmc\tdwmmc_rockchip: failed to add to PM domain sdmmc\n")
        scmi = root / "sys/bus/platform/drivers/arm-scmi"
        scmi.mkdir(parents=True)
        (scmi / "module").symlink_to("../../../../module/scmi", target_is_directory=True)

    def test_unbound_cores_report_deferral_supply_and_scmi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_unbound_board(root)
            report = MODULE.collect(root)
            diagnosis = report["npu"]["binding_diagnosis"]
            self.assertTrue(diagnosis["deferred_probe_readable"])
            self.assertEqual(
                [item["device"] for item in diagnosis["npu_deferred"]], list(CORES))
            self.assertEqual(
                {item["reason"] for item in diagnosis["npu_deferred"]},
                {"platform: supplier 1-0042 not ready"})
            self.assertEqual(len(diagnosis["all_deferred"]), 4)
            self.assertEqual(diagnosis["npu_regulators"], [])
            # A driver directory holding only its module link has no bound device.
            self.assertIs(diagnosis["scmi_driver_bound"], False)

            text = MODULE.format_text(report, 3)
            self.assertIn("FAIL npu: 0/3 cores bound (driver: none)", text)
            self.assertIn("deferred fdab0000.npu: platform: supplier 1-0042 not ready", text)
            self.assertIn("no NPU supply registered", text)
            self.assertIn("arm-scmi driver present but unbound", text)

    def test_registered_npu_regulator_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_unbound_board(root)
            write(root / "sys/class/regulator/regulator.7/name", "vdd_npu_s0\n")
            write(root / "sys/class/regulator/regulator.7/state", "enabled\n")
            write(root / "sys/class/regulator/regulator.3/name", "vdd_cpu_big0_s0\n")
            diagnosis = MODULE.collect(root)["npu"]["binding_diagnosis"]
            self.assertEqual([item["name"] for item in diagnosis["npu_regulators"]], ["vdd_npu_s0"])
            self.assertEqual(diagnosis["npu_regulators"][0]["state"], "enabled")

    def test_unreadable_debugfs_is_reported_not_guessed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in CORES:
                make_npu_platform_device(root, name, None)
            report = MODULE.collect(root)
            diagnosis = report["npu"]["binding_diagnosis"]
            self.assertFalse(diagnosis["deferred_probe_readable"])
            self.assertIsNone(diagnosis["npu_deferred"])
            self.assertIsNone(diagnosis["scmi_driver_bound"])
            self.assertIn("deferred-probe list unreadable", MODULE.format_text(report, 3))

    def test_all_cores_bound_passes_without_diagnosis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in CORES:
                make_npu_platform_device(root, name, "rknpu")
            report = MODULE.collect(root)
            self.assertIsNone(report["npu"]["binding_diagnosis"])
            self.assertIn("PASS npu: 3/3 cores bound (driver: rknpu)", MODULE.format_text(report, 3))

    def test_text_format_and_exit_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_unbound_board(root)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = MODULE.main(["--root", str(root), "--format", "text",
                                      "--require-bound", "--expect-device-count", "3"])
            self.assertEqual(status, 2)
            self.assertIn("FAIL npu: 0/3 cores bound", out.getvalue())


if __name__ == "__main__":
    unittest.main()
