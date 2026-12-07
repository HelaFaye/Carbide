#!/usr/bin/env python3
"""Tests for converting dashboard targets into an exact source-plan fragment."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/plan-proxmox-dashboard-sources.py"
SPEC = importlib.util.spec_from_file_location("plan_proxmox_dashboard_sources", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class DashboardSourcePlanTests(unittest.TestCase):
    def dashboard(self):
        return {
            "schema_version": 1,
            "target": {
                "suite": "trixie", "architecture": "arm64",
                "release": "Proxmox VE 9.3.1", "deployment_target": "proxmox_ve_host",
            },
            "policy": {
                "proxmox_packages_must_be_built_from_source": True,
                "prebuilt_proxmox_binary_fallback": False,
                "install_on_proxmox_ve_host": True,
                "include_in_carbide_standalone_image": False,
                "include_in_proxmox_worker_image": False,
            },
            "targets": {
                "classic_web_dashboard": {
                    "deployment_target": "proxmox_ve_host",
                    "source_packages": [
                        {"name": "pve-manager", "version": "9.3.1", "repository": "pve-manager", "commit": "1" * 40},
                        {"name": "pve-docs", "version": "9.3.1", "repository": "pve-docs", "commit": "2" * 40},
                    ],
                    "expected_binary_packages": [
                        {"package": "pve-manager", "version": "9.3.1", "architecture": "all", "build_source": "pve-manager", "image_install": True, "required_paths": ["usr/share/pve-manager/js/pvemanagerlib.js"]},
                        {"package": "pve-docs", "version": "9.3.1", "architecture": "all", "build_source": "pve-docs", "image_install": True, "required_paths": []},
                        {"package": "pve-doc-generator", "version": "9.3.1", "architecture": "all", "build_source": "pve-docs", "image_install": False, "required_paths": []},
                    ],
                },
                "mobile_web_ui": {
                    "deployment_target": "proxmox_ve_host",
                    "source_packages": [
                        {"name": "pve-yew-mobile-gui", "version": "0.8.0", "repository": "pve-yew-mobile-gui", "commit": "3" * 40}
                    ],
                    "expected_binary_packages": [
                        {"package": "pve-yew-mobile-gui", "version": "0.8.0", "architecture": "arm64", "build_source": "pve-yew-mobile-gui", "image_install": True, "required_paths": ["usr/share/pve-yew-mobile-gui/js/ui.wasm"]}
                    ],
                },
            },
        }

    def source_map(self):
        def mapping(name, version, repo, commit):
            return {
                "index_max_source_version": version,
                "repository": repo,
                "url": f"https://github.com/proxmox/{repo}.git",
                "subdirectory": "",
                "version_changelog_commit": commit,
                "version_changelog_path": "debian/changelog",
                "version_changelog_line": f"{name} ({version}) trixie; urgency=medium",
            }
        return {
            "schema_version": 1,
            "mappings": {
                "pve-manager": mapping("pve-manager", "9.3.1", "pve-manager", "1" * 40),
                "pve-docs": mapping("pve-docs", "9.3.1", "pve-docs", "2" * 40),
                "pve-yew-mobile-gui": mapping("pve-yew-mobile-gui", "0.8.0", "pve-yew-mobile-gui", "3" * 40),
            },
        }

    def test_fragment_records_host_install_destination(self):
        out = MODULE.create_fragment(
            self.dashboard(), "a" * 64, self.source_map(), "b" * 64
        )
        self.assertEqual(out["target"]["deployment_target"], "proxmox_ve_host")
        self.assertTrue(out["policy"]["install_on_proxmox_ve_host"])
        self.assertFalse(out["policy"]["include_in_carbide_standalone_image"])
        self.assertFalse(out["policy"]["include_in_proxmox_worker_image"])

    def test_rejects_dashboard_manifest_targeting_non_host(self):
        dashboard = self.dashboard()
        dashboard["target"]["deployment_target"] = "proxmox_worker_guest"
        with self.assertRaises(MODULE.DashboardSourcePlanError):
            MODULE.create_fragment(dashboard, "a" * 64, self.source_map(), "b" * 64)

    def test_rejects_target_with_non_host_destination(self):
        dashboard = self.dashboard()
        dashboard["targets"]["classic_web_dashboard"]["deployment_target"] = "carbide_standalone"
        with self.assertRaises(MODULE.DashboardSourcePlanError):
            MODULE.create_fragment(dashboard, "a" * 64, self.source_map(), "b" * 64)

    def test_fragments_include_all_dashboard_sources_even_if_not_runtime_selected(self):
        out = MODULE.create_fragment(
            self.dashboard(), "a" * 64, self.source_map(), "b" * 64
        )
        self.assertEqual(out["summary"]["dashboard_source_package_count"], 3)
        self.assertEqual(out["summary"]["exact_source_map_matches"], 3)
        sources = {row["source_package"]: row for row in out["sources"]}
        self.assertIn("pve-docs", sources)
        self.assertIn("pve-yew-mobile-gui", sources)
        outputs = {row["package"]: row for row in sources["pve-docs"]["binary_packages"]}
        self.assertFalse(outputs["pve-doc-generator"]["image_install"])
        self.assertEqual(out["summary"]["dashboard_binary_outputs"], 4)

    def test_rejects_source_pin_mismatch(self):
        dashboard = self.dashboard()
        dashboard["targets"]["classic_web_dashboard"]["source_packages"][0]["commit"] = "f" * 40
        out = MODULE.create_fragment(dashboard, "a" * 64, self.source_map(), "b" * 64)
        self.assertEqual(out["summary"]["unresolved_or_mismatched_sources"], 1)
        bad = next(row for row in out["sources"] if row["source_package"] == "pve-manager")
        self.assertEqual(bad["source_origin_status"], "unresolved")

    def test_missing_source_map_entry_remains_a_blocker(self):
        source_map = self.source_map()
        del source_map["mappings"]["pve-docs"]
        out = MODULE.create_fragment(self.dashboard(), "a" * 64, source_map, "b" * 64)
        self.assertEqual(out["summary"]["blocker_source_packages"], ["pve-docs"])
        row = next(x for x in out["sources"] if x["source_package"] == "pve-docs")
        self.assertEqual(row["source_revision_status"], "missing-from-signed-source-map")

    def test_rejects_prebuilt_binary_fallback_policy(self):
        dashboard = self.dashboard()
        dashboard["policy"]["prebuilt_proxmox_binary_fallback"] = True
        with self.assertRaises(MODULE.DashboardSourcePlanError):
            MODULE.create_fragment(dashboard, "a" * 64, self.source_map(), "b" * 64)

    def test_every_dashboard_output_must_have_a_declared_source(self):
        dashboard = self.dashboard()
        dashboard["targets"]["classic_web_dashboard"]["expected_binary_packages"][0].pop("build_source")
        with self.assertRaises(MODULE.DashboardSourcePlanError):
            MODULE.create_fragment(dashboard, "a" * 64, self.source_map(), "b" * 64)


if __name__ == "__main__":
    unittest.main()
