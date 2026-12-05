#!/usr/bin/env python3
"""Offline tests for Proxmox source-package inventory parsing."""
import gzip
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inventory-proxmox-package-index.py"
SPEC = importlib.util.spec_from_file_location("inventory_proxmox_package_index", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ProxmoxPackageIndexTests(unittest.TestCase):
    def test_extracts_clear_signed_payload_and_unescapes_dash_lines(self):
        signed = (
            "-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA512\n\n"
            "Origin: Proxmox\n-Dash-Escaped: yes\n"
            "-----BEGIN PGP SIGNATURE-----\nsignature\n"
            "-----END PGP SIGNATURE-----\n"
        )
        payload = MODULE.extract_inrelease_payload(signed)
        self.assertIn("Origin: Proxmox", payload)
        self.assertIn("Dash-Escaped: yes", payload)

    def test_parses_sha256_index_entries(self):
        release = {"SHA256": (
            "a" * 64 + " 123 pve-no-subscription/binary-arm64/Packages.gz\n"
            + "b" * 64 + " 456 pve-no-subscription/binary-amd64/Packages.gz\n"
        )}
        entries = MODULE.parse_sha256_entries(release)
        self.assertEqual(entries["pve-no-subscription/binary-arm64/Packages.gz"],
                         ("a" * 64, 123))

    def test_rejects_unsafe_index_paths(self):
        with self.assertRaises(MODULE.InventoryError):
            MODULE.parse_sha256_entries({"SHA256": "a" * 64 + " 1 ../Packages.gz\n"})

    def test_groups_binaries_by_explicit_or_implicit_source_identity(self):
        control = """Package: libpve-common-perl
Version: 9.2.1
Architecture: all
Source: pve-common (9.2.3)
Depends: perl (>= 5.36),
 libjson-perl

Package: pve-cluster
Version: 9.2.3
Architecture: arm64
Depends: libc6 (>= 2.38)

Package: pve-manager
Version: 9.2.4
Architecture: all
Source: pve-manager
Pre-Depends: adduser
Provides: pve-api

"""
        index = MODULE.parse_packages_index(gzip.compress(control.encode()), "arm64")
        self.assertEqual(index["binary_package_count"], 3)
        grouped = {(row["source_package"], row["source_version"]): row
                   for row in index["source_packages"]}
        self.assertEqual(grouped[("pve-common", "9.2.3")]["binary_count"], 1)
        self.assertEqual(grouped[("pve-cluster", "9.2.3")]["binary_count"], 1)
        self.assertIn("libjson-perl", grouped[("pve-common", "9.2.3")]["binaries"][0]["Depends"])

    def test_rejects_records_for_unexpected_architecture(self):
        control = "Package: invalid\nVersion: 1\nArchitecture: amd64\n"
        with self.assertRaises(MODULE.InventoryError):
            MODULE.parse_packages_index(gzip.compress(control.encode()), "arm64")

    def test_rejects_duplicate_binary_records(self):
        control = (
            "Package: example\nVersion: 1.0\nArchitecture: all\n\n"
            "Package: example\nVersion: 1.0\nArchitecture: all\n"
        )
        with self.assertRaises(MODULE.InventoryError):
            MODULE.parse_packages_index(gzip.compress(control.encode()), "arm64")

    def test_markdown_describes_binary_only_source_provenance(self):
        report = {
            "generated_at": "2026-12-04T00:00:00+00:00",
            "repository": "https://download.proxmox.com/debian/pve/dists/trixie",
            "suite": "trixie", "component": "pve-no-subscription",
            "architecture": "arm64", "signature_verified": True,
            "inrelease_sha256": "a" * 64, "packages_gzip_sha256": "b" * 64,
            "binary_package_count": 1, "source_package_version_count": 1,
            "source_packages": [{
                "source_package": "pve-manager", "source_version": "9.2.4",
                "binaries": [{"Package": "pve-manager", "Version": "9.2.4",
                              "Architecture": "all"}],
            }],
        }
        markdown = MODULE.render_markdown(report)
        self.assertIn("does not include source", markdown)
        self.assertIn("pve-manager", markdown)


if __name__ == "__main__":
    unittest.main()
