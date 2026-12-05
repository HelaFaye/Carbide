#!/usr/bin/env python3
"""Offline tests for Proxmox source-package inventory parsing."""
import gzip
import json
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inventory-proxmox-package-index.py"
SPEC = importlib.util.spec_from_file_location("inventory_proxmox_package_index", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ProxmoxPackageIndexTests(unittest.TestCase):
    def test_accepts_stable_suite_alias_for_explicit_trixie_codename(self):
        MODULE.validate_release_codename({
            "Suite": "stable",
            "Codename": "trixie",
        }, "trixie")

    def test_rejects_release_with_wrong_or_missing_codename(self):
        for release in (
            {"Suite": "stable", "Codename": "bookworm"},
            {"Suite": "stable"},
            {"Suite": "testing", "Codename": "trixie"},
        ):
            with self.subTest(release=release):
                with self.assertRaises(MODULE.InventoryError):
                    MODULE.validate_release_codename(release, "trixie")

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
        index = MODULE.parse_packages_index(
            gzip.compress(control.encode()), "arm64",
            {"pve-common": {
                "repository": "pve-common",
                "url": "https://github.com/proxmox/pve-common.git",
                "mapping_status": "repository verified; exact source commit pending",
            }},
        )
        self.assertEqual(index["binary_package_count"], 3)
        self.assertEqual(len(index["binary_packages"]), 3)
        grouped = {(row["source_package"], row["source_version"]): row
                   for row in index["source_packages"]}
        self.assertEqual(grouped[("pve-common", "9.2.3")]["binary_count"], 1)
        self.assertEqual(grouped[("pve-cluster", "9.2.3")]["binary_count"], 1)
        self.assertIn("libjson-perl", grouped[("pve-common", "9.2.3")]["binaries"][0]["Depends"])

    def test_parses_dependency_alternatives_and_preserves_unresolved_constraints(self):
        parsed = MODULE.parse_dependency_field(
            "libpve-storage-perl:any (>= 9.2~) [arm64] <!nocheck> | "
            "libpve-storage-perl-compat, libc6 (>= 2.38)"
        )
        self.assertEqual(len(parsed), 2)
        self.assertEqual(len(parsed[0]), 2)
        self.assertEqual(parsed[0][0]["package"], "libpve-storage-perl")
        self.assertEqual(parsed[0][0]["architecture_qualifier"], "any")
        self.assertEqual(parsed[0][0]["version_constraint"], ">= 9.2~")
        self.assertEqual(parsed[0][0]["architecture_restrictions"], "arm64")
        self.assertEqual(parsed[0][0]["build_profiles"], "!nocheck")
        self.assertEqual(parsed[0][1]["package"], "libpve-storage-perl-compat")
        self.assertEqual(parsed[1][0]["package"], "libc6")
        self.assertEqual(parsed[1][0]["version_constraint"], ">= 2.38")

    def test_rejects_malformed_dependency_relationship_groups(self):
        with self.assertRaises(MODULE.InventoryError):
            MODULE.parse_dependency_field("libc6 (>= 2.38")
        with self.assertRaises(MODULE.InventoryError):
            MODULE.parse_dependency_field("libc6, | adduser")

    def test_builds_conservative_dependency_closure_and_expands_virtual_provides(self):
        binary_packages = [
            {
                "Package": "pve-manager", "Version": "9.2.4", "Architecture": "all",
                "Source-Package": "pve-manager", "Source-Version": "9.2.4",
                "Vcs-Repository": "pve-manager",
                "Vcs-URL": "https://github.com/proxmox/pve-manager.git",
                "Vcs-Mapping-Status": "source map verified; release match pending",
                "Pre-Depends": "adduser",
                "Depends": "pve-container (>= 5) | pve-container-compat, "
                           "pve-guest-api, libc6 (>= 2.38)",
            },
            {
                "Package": "pve-container", "Version": "5.0", "Architecture": "all",
                "Source-Package": "pve-container", "Source-Version": "5.0",
                "Provides": "pve-guest-api (= 2.0)",
                "Depends": "lxc-pve, pve-ha-manager",
            },
            {
                "Package": "pve-container-compat", "Version": "4.9", "Architecture": "all",
                "Depends": "libc6",
            },
            {
                "Package": "lxc-pve", "Version": "6.0", "Architecture": "arm64",
            },
            {
                "Package": "pve-ha-manager", "Version": "5.0", "Architecture": "all",
            },
        ]
        closure = MODULE.build_dependency_closure(binary_packages, ("pve-manager",))
        by_name = {item["package"]: item for item in closure["packages"]}
        self.assertEqual(closure["package_count"], 5)
        self.assertEqual(closure["missing_seed_packages"], [])
        self.assertEqual(by_name["pve-manager"]["source_package"], "pve-manager")
        self.assertEqual(by_name["pve-manager"]["vcs_mapping"]["repository"], "pve-manager")
        self.assertEqual(
            by_name["pve-manager"]["vcs_mapping"]["mapping_status"],
            "source map verified; release match pending",
        )
        self.assertIn("pve-container", by_name)
        self.assertIn("pve-container-compat", by_name)
        self.assertIn("lxc-pve", by_name)
        self.assertIn("pve-ha-manager", by_name)

        manager_edges = [
            edge for edge in by_name["pve-manager"]["dependencies"]
            if any(alt["package"] == "pve-guest-api" for alt in edge["alternatives"])
        ]
        self.assertEqual(len(manager_edges), 1)
        virtual_candidates = manager_edges[0]["available_in_component"]
        self.assertEqual(virtual_candidates[0]["package"], "pve-container")
        self.assertEqual(virtual_candidates[0]["provided_virtual_package"], "pve-guest-api")

        versioned_alternative = by_name["pve-manager"]["dependencies"][1]
        self.assertEqual(versioned_alternative["alternatives"][0]["version_constraint"], ">= 5")
        self.assertTrue(closure["not_an_apt_solver"])
        self.assertFalse(closure["version_constraints_evaluated"])
        self.assertGreater(closure["unresolved_clause_count"], 0)

    def test_dependency_closure_reports_missing_seed_packages(self):
        closure = MODULE.build_dependency_closure(
            [{"Package": "pve-manager", "Version": "9.2.4", "Architecture": "all"}],
            ("pve-manager", "qemu-server"),
        )
        self.assertEqual(closure["missing_seed_packages"], ["qemu-server"])
        self.assertEqual(closure["package_count"], 1)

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
        self.assertEqual(mappings["qemu-server"]["repository"], "qemu-server")
        self.assertEqual(mappings["spiceterm"]["repository"], "spiceterm")
        self.assertEqual(mappings["vncterm"]["repository"], "vncterm")
        self.assertEqual(mappings["corosync"]["repository"], "corosync-pve")
        self.assertEqual(
            mappings["kronosnet"]["version_changelog_line"],
            "kronosnet (1.36-pve1) trixie; urgency=medium",
        )
        self.assertEqual(
            mappings["libproxmox-rs-perl"]["subdirectory"], "common/pkg"
        )
        self.assertEqual(
            mappings["libpve-rs-perl"]["subdirectory"], "pve-rs"
        )
        self.assertEqual(
            mappings["proxmox-firewall-data"]["subdirectory"],
            "proxmox-firewall-data",
        )
        self.assertEqual(
            mappings["apparmor"]["version_changelog_commit"],
            "19278ed4a27e40a05b052db6e856daf4ae12fe6e",
        )
        self.assertEqual(
            mappings["apparmor"]["exact_tag_name"], "proxmox/4.1.1-pmx1"
        )
        self.assertEqual(
            mappings["fonts-font-logos"]["version_changelog_commit"],
            "063091d1a7ea70eba36c5684d20428ba215cb769",
        )
        self.assertIn(
            "bookworm",
            mappings["fonts-font-logos"]["version_changelog_line"],
        )
        self.assertEqual(
            mappings["ifupdown2"]["version_changelog_commit"],
            "af9424ab03726b035721f6bb71192ed0b071f7e6",
        )
        self.assertEqual(
            mappings["libjs-extjs"]["version_changelog_commit"],
            "5dee2e81b7b2275a9cf69131142fd46160d38c5b",
        )
        self.assertEqual(
            mappings["libjs-qrcodejs"]["version_changelog_commit"],
            "4a28dec7f15ac06e0505a4c2c4fb899a1f45845e",
        )
        self.assertEqual(
            mappings["libproxmox-acme"]["repository"], "proxmox-acme"
        )
        self.assertEqual(
            mappings["librados2-perl"]["version_changelog_commit"],
            "a9f0d562b20b47d51e2271f05541da494eb39e36",
        )
        self.assertEqual(
            mappings["lxcfs"]["version_changelog_commit"],
            "45bcd28af8aa11df7b8523e447d507d5911af435",
        )
        self.assertEqual(
            mappings["smartmontools"]["version_changelog_commit"],
            "bb3b89be6a6783e0e79107ecf77a27810fbd4b3a",
        )
        self.assertEqual(
            mappings["proxmox-firewall-data"]["version_changelog_commit"],
            "91cee4aab0af64212408b35522e73fd8f6082edb",
        )
        self.assertEqual(
            mappings["pve-manager"]["index_max_source_version"], "9.3.1"
        )
        self.assertEqual(
            mappings["pve-manager"]["version_changelog_commit"],
            "4cbab754a7da645d3da52ceb5f5276f03d38a126",
        )
        self.assertEqual(
            mappings["ceph"]["version_changelog_path"], "changelog.Debian"
        )
        self.assertEqual(
            mappings["ceph"]["index_max_source_version"], "20.2.4-pve4"
        )
        self.assertEqual(
            mappings["corosync"]["version_changelog_commit"],
            "7c144feb3a7bdce9fb2f5a5fb87cf1bee15e60a2",
        )
        self.assertEqual(
            mappings["kronosnet"]["version_changelog_commit"],
            "628257e5aa3c1f7cd211536a4a458ea6658cb89d",
        )
        self.assertEqual(
            mappings["libpve-rs-perl"]["subdirectory"], "pve-rs"
        )
        self.assertEqual(
            mappings["proxmox-firewall-data"]["subdirectory"],
            "proxmox-firewall-data",
        )
        self.assertIn(
            "pve-manager (9.3.1)",
            mappings["pve-manager"]["version_changelog_line"],
        )
        expected_git_service_matches = {
            "novnc-pve": (
                "1.7.0-3",
                "25ef2ee4a26e6aa2c1c91e7b644c7297cc17894a",
            ),
            "proxmox-mini-journalreader": (
                "1.7",
                "a5dca1a3044226df598b24aaec73f3fc707f4302",
            ),
            "rust-proxmox-backup": (
                "4.2.14-1",
                "b6aa2aa4f45c9bc5aa25b5239604e258bf0ab4cb",
            ),
        }
        for source_name, (version, commit) in expected_git_service_matches.items():
            with self.subTest(source_name=source_name):
                mapping = mappings[source_name]
                self.assertEqual(mapping["index_max_source_version"], version)
                self.assertEqual(mapping["version_changelog_commit"], commit)
                self.assertEqual(mapping["exact_tag"], "")
                self.assertTrue(
                    mapping["version_changelog_line"].startswith(
                        f"{source_name} ({version}) "
                    )
                )
        self.assertEqual(len(mappings), 49)

    def test_source_map_rejects_incomplete_or_mismatched_version_evidence(self):
        invalid_maps = [
            {
                "index_max_source_version": "1.2.3",
                "version_changelog_commit": "a" * 40,
            },
            {
                "index_max_source_version": "1.2.3",
                "version_changelog_commit": "a" * 40,
                "version_changelog_path": "debian/changelog",
                "version_changelog_line": "other-source (1.2.3) trixie; urgency=medium",
            },
            {
                "index_max_source_version": "1.2.3",
                "version_changelog_commit": "a" * 40,
                "version_changelog_path": "../debian/changelog",
                "version_changelog_line": "pve-manager (1.2.3) trixie; urgency=medium",
            },
        ]
        for evidence in invalid_maps:
            with self.subTest(evidence=evidence), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "map.json"
                entry = {
                    "repository": "pve-manager",
                    "url": "https://github.com/proxmox/pve-manager.git",
                    "mapping_status": "candidate",
                    **evidence,
                }
                path.write_text(
                    json.dumps({"schema_version": 1, "mappings": {"pve-manager": entry}}),
                    encoding="utf-8",
                )
                with self.assertRaises(MODULE.InventoryError):
                    MODULE.load_source_repository_map(path)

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
        storage_binary = {
            "Package": "libpve-storage-perl", "Version": "9.2.14",
            "Architecture": "all", "Source-Package": "libpve-storage-perl",
            "Source-Version": "9.2.14",
        }
        termproxy_binary = {
            "Package": "proxmox-termproxy", "Version": "2.1.0",
            "Architecture": "arm64", "Source-Package": "proxmox-termproxy",
            "Source-Version": "2.1.0",
        }
        unmapped_binary = {
            "Package": "source-not-mapped", "Version": "1.0",
            "Architecture": "all", "Source-Package": "source-not-mapped",
            "Source-Version": "1.0",
        }
        index = {
            "binary_package_count": 3,
            "source_package_version_count": 3,
            "architecture": "arm64",
            "binary_packages": [storage_binary, termproxy_binary, unmapped_binary],
            "source_packages": [
                {"source_package": "libpve-storage-perl", "source_version": "9.2.14",
                 "binary_count": 1, "binaries": [storage_binary]},
                {"source_package": "proxmox-termproxy", "source_version": "2.1.0",
                 "binary_count": 1, "binaries": [termproxy_binary]},
                {"source_package": "source-not-mapped", "source_version": "1.0",
                 "binary_count": 1, "binaries": [unmapped_binary]},
            ],
        }
        mappings = {
            "libpve-storage-perl": {
                "repository": "pve-storage",
                "url": "https://github.com/proxmox/pve-storage.git",
                "mapping_status": "source-field-and-repository-verified; package-version-match-pending",
            },
            "proxmox-termproxy": {
                "repository": "pve-xtermjs",
                "url": "https://git.proxmox.com/git/pve-xtermjs.git",
                "subdirectory": "termproxy",
                "mapping_status": "official Git source verified; exact source version and commit pending",
            },
        }
        enriched = MODULE.attach_source_repository_mappings(index, mappings)
        rows = {row["source_package"]: row for row in enriched["source_packages"]}
        self.assertEqual(rows["libpve-storage-perl"]["vcs_mapping"]["repository"], "pve-storage")
        self.assertEqual(rows["proxmox-termproxy"]["vcs_mapping"]["subdirectory"], "termproxy")
        self.assertEqual(rows["source-not-mapped"]["vcs_mapping"]["mapping_status"], "unmapped")
        self.assertNotIn("vcs_mapping", index["source_packages"][0])
        self.assertNotIn("Vcs-URL", index["source_packages"][0]["binaries"][0])
        self.assertEqual(
            rows["proxmox-termproxy"]["binaries"][0]["Vcs-Repository"],
            "pve-xtermjs",
        )
        self.assertEqual(
            enriched["binary_packages"][1]["Vcs-Subdirectory"], "termproxy"
        )
        self.assertEqual(
            enriched["binary_packages"][2]["Vcs-Mapping-Status"], "unmapped"
        )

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
            "dependency_closure": {
                "seed_packages": ["pve-manager", "pve-container", "qemu-server"],
                "package_count": 4, "unresolved_clause_count": 3,
                "not_an_apt_solver": True, "missing_seed_packages": [],
                "packages": [
                    {"package": "pve-manager", "version": "9.2.4", "architecture": "all",
                     "source_package": "pve-manager", "source_version": "9.2.4",
                     "vcs_mapping": {"repository": "pve-manager",
                                     "url": "https://github.com/proxmox/pve-manager.git",
                                     "mapping_status": "source map verified"}},
                    {"package": "pve-container", "version": "5.0", "architecture": "all",
                     "source_package": "pve-container", "source_version": "5.0",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                    {"package": "qemu-server", "version": "9.2.4", "architecture": "all",
                     "source_package": "qemu-server", "source_version": "9.2.4",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                    {"package": "pve-ha-manager", "version": "5.0", "architecture": "all",
                     "source_package": "pve-ha-manager", "source_version": "5.0",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                ],
            },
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
        self.assertIn("Seeded dependency-closure packages: 4", markdown)
        self.assertIn("Dependency closure is an APT solver result: False", markdown)
        self.assertIn("## Conservative dependency closure", markdown)
        self.assertIn("[pve-manager](https://github.com/proxmox/pve-manager.git)", markdown)
        self.assertIn("Seed packages: `pve-manager`, `pve-container`, `qemu-server`", markdown)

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
            "dependency_closure": {
                "seed_packages": ["pve-manager"],
                "package_count": 3, "unresolved_clause_count": 2,
                "not_an_apt_solver": True, "missing_seed_packages": [],
                "packages": [
                    {"package": "pve-manager", "version": "9.2.4", "architecture": "all",
                     "source_package": "pve-manager", "source_version": "9.2.4",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                    {"package": "pve-container", "version": "5.0", "architecture": "all",
                     "source_package": "pve-container", "source_version": "5.0",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                    {"package": "qemu-server", "version": "9.2.4", "architecture": "all",
                     "source_package": "qemu-server", "source_version": "9.2.4",
                     "vcs_mapping": {"mapping_status": "unmapped"}},
                ],
            },
            "source_packages": [{
                "source_package": "pve-manager", "source_version": "9.2.4",
                "binaries": [{"Package": "pve-manager", "Version": "9.2.4",
                              "Architecture": "all"}],
            }],
        }
        markdown = MODULE.render_markdown(report)
        self.assertIn("not include source archives", markdown)
        self.assertIn("pve-manager", markdown)


if __name__ == "__main__":
    unittest.main()
