#!/usr/bin/env python3
"""Offline tests for Proxmox source-package inventory parsing."""
import gzip
import importlib.util
from pathlib import Path
import tempfile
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

    def test_loads_checked_in_source_package_to_git_repository_map(self):
        map_path = SCRIPT.parents[1] / "config/proxmox-source-repository-map.json"
        mappings, digest = MODULE.load_source_repository_map(map_path)
        self.assertEqual(len(digest), 64)
        self.assertEqual(
            mappings["libpve-storage-perl"]["repository"], "pve-storage"
        )
        self.assertEqual(
            mappings["rust-proxmox-mail-forward"]["repository"],
            "proxmox-mail-forward",
        )
        self.assertEqual(
            mappings["proxmox-termproxy"]["subdirectory"], "termproxy"
        )
        self.assertEqual(
            mappings["pve-xtermjs"]["subdirectory"], "xterm.js"
        )
        self.assertEqual(
            mappings["proxmox-termproxy"]["repository"], "pve-xtermjs"
        )
        self.assertTrue(
            mappings["proxmox-termproxy"]["url"].startswith("https://git.proxmox.com/")
        )
        self.assertEqual(mappings["rust-pxar"]["repository"], "pxar")
        self.assertEqual(
            mappings["rust-proxmox-websocket-tunnel"]["repository"],
            "proxmox-websocket-tunnel",
        )
        self.assertGreaterEqual(len(mappings), 29)

    def test_invalid_source_map_url_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map.json"
            path.write_text(
                '{"schema_version":1,"mappings":{"pve-manager":'
                '{"repository":"pve-manager","url":"http://bad.example/repo.git",'
                '"mapping_status":"candidate"}}}',
                encoding="utf-8",
            )
            with self.assertRaises(MODULE.InventoryError):
                MODULE.load_source_repository_map(path)

    def test_source_map_rejects_malformed_discovery_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map.json"
            path.write_text(
                '{"schema_version":1,"mappings":{"pve-manager":'
                '{"repository":"pve-manager","url":"https://github.com/proxmox/pve-manager.git",'
                '"upstream_discovery_commit":"not-a-commit",'
                '"mapping_status":"candidate"}}}',
                encoding="utf-8",
            )
            with self.assertRaises(MODULE.InventoryError):
                MODULE.load_source_repository_map(path)

    def test_source_map_subdirectory_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map.json"
            path.write_text(
                '{"schema_version":1,"mappings":{"proxmox-termproxy":'
                '{"repository":"proxmox","url":"https://git.proxmox.com/git/proxmox.git",'
                '"subdirectory":"../termproxy","mapping_status":"candidate"}}}',
                encoding="utf-8",
            )
            with self.assertRaises(MODULE.InventoryError):
                MODULE.load_source_repository_map(path)

    def test_attaches_verified_and_provisional_mappings_without_guessing_unknowns(self):
        index = {
            "binary_package_count": 3,
            "source_package_version_count": 3,
            "architecture": "arm64",
            "source_packages": [
                {"source_package": "libpve-storage-perl", "source_version": "9.2.14",
                 "binary_count": 1, "binaries": []},
                {"source_package": "proxmox-termproxy", "source_version": "2.1.0",
                 "binary_count": 1, "binaries": []},
                {"source_package": "source-not-mapped", "source_version": "1.0",
                 "binary_count": 1, "binaries": []},
            ],
        }
        mappings = {
            "libpve-storage-perl": {
                "repository": "pve-storage",
                "url": "https://github.com/proxmox/pve-storage.git",
                "mapping_status": "source-field-and-repository-verified; package-version-match-pending",
            },
            "proxmox-termproxy": {
                "repository": "proxmox",
                "url": "https://git.proxmox.com/git/proxmox.git",
                "subdirectory": "termproxy",
                "mapping_status": "Git-service monorepo/subdirectory candidate; exact source version and commit pending",
            },
        }
        enriched = MODULE.attach_source_repository_mappings(index, mappings)
        rows = {row["source_package"]: row for row in enriched["source_packages"]}
        self.assertEqual(rows["libpve-storage-perl"]["vcs_mapping"]["repository"], "pve-storage")
        self.assertEqual(rows["proxmox-termproxy"]["vcs_mapping"]["subdirectory"], "termproxy")
        self.assertEqual(rows["source-not-mapped"]["vcs_mapping"]["mapping_status"], "unmapped")
        self.assertNotIn("vcs_mapping", index["source_packages"][0])

    def test_markdown_shows_candidate_git_mapping_and_unmapped_status(self):
        report = {
            "generated_at": "2026-12-04T00:00:00+00:00",
            "repository": "https://download.proxmox.com/debian/pve/dists/trixie",
            "suite": "trixie", "component": "pve-no-subscription",
            "architecture": "arm64", "signature_verified": True,
            "source_repository_map": "proxmox-source-repository-map.json",
            "source_repository_map_sha256": "c" * 64,
            "inrelease_sha256": "a" * 64, "packages_gzip_sha256": "b" * 64,
            "binary_package_count": 2, "source_package_version_count": 2,
            "source_packages": [
                {"source_package": "libpve-storage-perl", "source_version": "9.2.14",
                 "vcs_mapping": {"repository": "pve-storage",
                                 "url": "https://github.com/proxmox/pve-storage.git",
                                 "mapping_status": "source-field-and-repository-verified; package-version-match-pending"},
                 "binaries": [{"Package": "libpve-storage-perl", "Version": "9.2.14",
                               "Architecture": "all"}]},
                {"source_package": "unknown-source", "source_version": "1.0",
                 "vcs_mapping": {"mapping_status": "unmapped"},
                 "binaries": [{"Package": "unknown-source", "Version": "1.0",
                               "Architecture": "arm64"}]},
            ],
        }
        markdown = MODULE.render_markdown(report)
        self.assertIn("[pve-storage](https://github.com/proxmox/pve-storage.git)", markdown)
        self.assertIn("UNMAPPED", markdown)
        self.assertIn("package-version-match-pending", markdown)

    def test_markdown_describes_binary_only_source_provenance(self):
        report = {
            "generated_at": "2026-12-04T00:00:00+00:00",
            "repository": "https://download.proxmox.com/debian/pve/dists/trixie",
            "suite": "trixie", "component": "pve-no-subscription",
            "architecture": "arm64", "signature_verified": True,
            "source_repository_map": "proxmox-source-repository-map.json",
            "source_repository_map_sha256": "c" * 64,
            "inrelease_sha256": "a" * 64, "packages_gzip_sha256": "b" * 64,
            "binary_package_count": 1, "source_package_version_count": 1,
            "source_packages": [{
                "source_package": "pve-manager", "source_version": "9.2.4",
                "binaries": [{"Package": "pve-manager", "Version": "9.2.4",
                              "Architecture": "all"}],
            }],
        }
        markdown = MODULE.render_markdown(report)
        self.assertIn("does not include source archives", markdown)
        self.assertIn("pve-manager", markdown)


if __name__ == "__main__":
    unittest.main()
