#!/usr/bin/env python3
"""Offline tests for authenticated Proxmox package source evidence extraction."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/probe-proxmox-source-binaries.py"
SPEC = importlib.util.spec_from_file_location("probe_proxmox_source_binaries", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PackageSourceEvidenceTests(unittest.TestCase):
    def fixtures(self):
        selected = []
        packages = []
        for source, package, version, architecture in (
            ("libtpms", "libtpms0", "0.10.2+pve1", "arm64"),
            ("lvm2", "lvm2", "2.03.31-2+pmx1", "arm64"),
            ("proxmox-enterprise-support-keyring", "proxmox-enterprise-support-keyring", "1.1", "all"),
        ):
            selected.append({
                "package": package,
                "version": version,
                "architecture": architecture,
                "repository_family": "proxmox",
                "source_package": source,
                "source_version": version,
            })
            packages.append({
                "Package": package,
                "Version": version,
                "Architecture": architecture,
                "Source-Package": source,
                "Source-Version": version,
                "Filename": f"dists/trixie/pve-no-subscription/binary-arm64/{package}_{version}_{architecture}.deb",
                "SHA256": "a" * 64,
                "Size": "123",
            })
        inventory = {
            "signature_verified": True,
            "architecture": "arm64",
            "codename": "trixie",
            "binary_packages": packages,
        }
        apt = {
            "architecture": "arm64",
            "suite": "trixie",
            "resolver": "APT",
            "simulation_only": True,
            "plans": {"no_recommends": selected},
        }
        return inventory, apt

    def test_selects_exact_signed_arm64_package_records_for_unresolved_sources(self):
        inventory, apt = self.fixtures()
        selected = MODULE.select_package_records(inventory, apt)
        self.assertEqual(set(selected), {"libtpms", "lvm2", "proxmox-enterprise-support-keyring"})
        self.assertEqual(selected["libtpms"][0]["sha256"], "a" * 64)
        self.assertEqual(selected["proxmox-enterprise-support-keyring"][0]["architecture"], "all")

    def test_rejects_an_unverified_signed_inventory(self):
        inventory, apt = self.fixtures()
        inventory["signature_verified"] = False
        with self.assertRaises(MODULE.EvidenceError):
            MODULE.select_package_records(inventory, apt)

    def test_rejects_package_filename_path_traversal(self):
        inventory, apt = self.fixtures()
        inventory["binary_packages"][0]["Filename"] = "dists/trixie/../../evil.deb"
        with self.assertRaises(MODULE.EvidenceError):
            MODULE.select_package_records(inventory, apt)

    def test_rejects_missing_selected_package_from_signed_index(self):
        inventory, apt = self.fixtures()
        inventory["binary_packages"].pop()
        with self.assertRaises(MODULE.EvidenceError):
            MODULE.select_package_records(inventory, apt)


if __name__ == "__main__":
    unittest.main()
