#!/usr/bin/env python3
"""Tests for the source-only Proxmox package build planner."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/plan-proxmox-source-builds.py"
SPEC = importlib.util.spec_from_file_location("plan_proxmox_source_builds", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SourceBuildPlanTests(unittest.TestCase):
    def fixture(self, root: Path):
        source_map = {
            "schema_version": 1,
            "mappings": {
                "pve-manager": {
                    "repository": "pve-manager",
                    "url": "https://github.com/proxmox/pve-manager.git",
                    "index_max_source_version": "9.3.1",
                    "version_changelog_commit": "a" * 40,
                    "version_changelog_path": "debian/changelog",
                    "version_changelog_line": "pve-manager (9.3.1) trixie; urgency=medium",
                    "version_match": True,
                },
            },
        }
        source_map_path = root / "source-map.json"
        source_map_path.write_text(json.dumps(source_map), encoding="utf-8")
        source_map_digest = hashlib.sha256(source_map_path.read_bytes()).hexdigest()
        apt = {
            "architecture": "arm64",
            "suite": "trixie",
            "resolver": "APT",
            "simulation_only": True,
            "source_map_sha256": source_map_digest,
            "plans": {
                "no_recommends": [
                    {
                        "package": "pve-manager",
                        "version": "9.3.1",
                        "architecture": "all",
                        "repository_family": "proxmox",
                        "source_package": "pve-manager",
                        "source_version": "9.3.1",
                    },
                    {
                        "package": "libc6",
                        "version": "2.41-12",
                        "architecture": "arm64",
                        "repository_family": "debian",
                        "source_package": "glibc",
                        "source_version": "2.41-12",
                    },
                    {
                        "package": "mystery-lib",
                        "version": "1.0-1",
                        "architecture": "arm64",
                        "repository_family": "proxmox",
                        "source_package": "unmapped-source",
                        "source_version": "1.0-1",
                    },
                ],
            },
        }
        apt_path = root / "apt.json"
        apt_path.write_text(json.dumps(apt), encoding="utf-8")
        inventory_path = root / "inventory.json"
        inventory_path.write_text(json.dumps({
            "signature_verified": True,
            "architecture": "arm64",
            "release_date": "Fri, 04 Dec 2026 01:29:30 +0000",
            "inrelease_sha256": "b" * 64,
            "packages_gzip_sha256": "c" * 64,
        }), encoding="utf-8")
        return apt, source_map_path, inventory_path

    def test_selects_only_proxmox_sources_and_keeps_exact_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apt, source_map, inventory = self.fixture(root)
            plan = MODULE.make_plan(apt, source_map, inventory)
            self.assertEqual(plan["summary"]["source_package_count"], 2)
            self.assertEqual(plan["summary"]["binary_package_count"], 2)
            self.assertEqual(plan["summary"]["mapped_source_count"], 1)
            source = plan["sources"][0]
            self.assertEqual(source["source_package"], "pve-manager")
            self.assertEqual(source["source_revision"], "a" * 40)
            self.assertEqual(source["build_status"], "not-started")
            self.assertTrue(plan["policy"]["proxmox_source_packages_must_be_built_from_source"])
            self.assertFalse(plan["policy"]["prebuilt_proxmox_binary_fallback"])

    def test_unresolved_source_is_a_blocker_not_a_binary_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apt, source_map, inventory = self.fixture(root)
            plan = MODULE.make_plan(apt, source_map, inventory)
            unresolved = next(x for x in plan["sources"] if x["source_package"] == "unmapped-source")
            self.assertEqual(unresolved["source_origin_status"], "unresolved")
            self.assertEqual(unresolved["build_status"], "not-started")
            self.assertEqual(plan["status"], "blocked-unresolved-source-provenance")
            self.assertEqual(plan["summary"]["unresolved_source_packages"], ["unmapped-source"])

    def test_rejects_unsigned_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apt, source_map, inventory = self.fixture(root)
            inventory.write_text(json.dumps({"signature_verified": False, "architecture": "arm64"}))
            with self.assertRaises(MODULE.PlanError):
                MODULE.make_plan(apt, source_map, inventory)

    def test_rejects_source_map_digest_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apt, source_map, inventory = self.fixture(root)
            apt["source_map_sha256"] = "0" * 64
            with self.assertRaises(MODULE.PlanError):
                MODULE.make_plan(apt, source_map, inventory)

    def test_rejects_source_version_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apt, source_map, inventory = self.fixture(root)
            payload = json.loads(source_map.read_text())
            payload["mappings"]["pve-manager"]["index_max_source_version"] = "9.3.0"
            source_map.write_text(json.dumps(payload))
            apt["source_map_sha256"] = hashlib.sha256(source_map.read_bytes()).hexdigest()
            with self.assertRaises(MODULE.PlanError):
                MODULE.make_plan(apt, source_map, inventory)


if __name__ == "__main__":
    unittest.main()
