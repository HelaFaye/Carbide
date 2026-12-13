#!/usr/bin/env python3
"""Tests for the Proxmox dashboard build contract and artifact auditor."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/audit-proxmox-dashboard-debs.py"
SPEC = importlib.util.spec_from_file_location("audit_proxmox_dashboard_debs", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
PLAN = ROOT / "config/proxmox-dashboard-build-plan.json"


class ProxmoxDashboardPlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = MODULE.read_plan(PLAN)

    def test_pve_dashboard_packages_target_host_not_standalone_or_workers(self):
        self.assertEqual(self.plan["target"]["deployment_target"], "proxmox_ve_host")
        self.assertTrue(self.plan["policy"]["install_on_proxmox_ve_host"])
        self.assertFalse(self.plan["policy"]["include_in_carbide_standalone_image"])
        self.assertFalse(self.plan["policy"]["include_in_proxmox_worker_image"])
        for target in self.plan["targets"].values():
            self.assertEqual(target["deployment_target"], "proxmox_ve_host")

    def test_plan_rejects_dashboard_installation_in_standalone_product(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan.json"
            copy = json.loads(json.dumps(self.plan))
            copy["policy"]["include_in_carbide_standalone_image"] = True
            path.write_text(json.dumps(copy))
            with self.assertRaises(MODULE.DashboardAuditError):
                MODULE.read_plan(path)

    def test_classic_dashboard_pins_real_frontend_sources(self):
        target = self.plan["targets"]["classic_web_dashboard"]
        sources = {row["name"]: row for row in target["source_packages"]}
        for name in (
            "pve-manager", "pve-docs", "proxmox-widget-toolkit",
            "proxmox-i18n", "libjs-extjs", "libjs-qrcodejs",
            "fonts-font-logos", "novnc-pve", "pve-xtermjs",
        ):
            self.assertIn(name, sources)
            self.assertEqual(len(sources[name]["commit"]), 40)
        self.assertIn("pvemanagerlib.js", str(target["expected_binary_packages"]))
        self.assertIn("proxmoxlib.js", str(target["expected_binary_packages"]))

    def test_dashboard_build_order_captures_widget_and_docs_prerequisites(self):
        target = self.plan["targets"]["classic_web_dashboard"]
        edges = {
            (row["before"], row["after"])
            for row in target["build_order"]
        }
        self.assertIn(("proxmox-widget-toolkit", "pve-docs"), edges)
        self.assertIn(("pve-docs", "pve-manager"), edges)
        self.assertIn(("proxmox-widget-toolkit", "pve-manager"), edges)

    def test_dashboard_source_pins_match_signed_source_map(self):
        source_map = json.loads(
            (ROOT / "config/proxmox-source-repository-map.json").read_text()
        )["mappings"]
        for target in self.plan["targets"].values():
            for source in target["source_packages"]:
                mapped = source_map[source["name"]]
                self.assertEqual(source["version"], mapped["index_max_source_version"])
                self.assertEqual(source["commit"], mapped["version_changelog_commit"])
                self.assertEqual(source["repository"], mapped["repository"])
                self.assertEqual(
                    source.get("subdirectory", ""),
                    mapped.get("subdirectory", ""),
                )

    def test_dashboard_build_recipes_match_exact_upstream_outputs(self):
        classic = self.plan["targets"]["classic_web_dashboard"]
        sources = {row["name"]: row for row in classic["source_packages"]}
        self.assertEqual(sources["proxmox-widget-toolkit"]["build_recipe"]["command"], "make deb")
        self.assertEqual(sources["pve-docs"]["build_recipe"]["command"], "make deb")
        self.assertEqual(sources["pve-manager"]["build_recipe"]["command"], "make deb")
        self.assertEqual(
            sources["pve-xtermjs"]["build_recipe"]["command"],
            "make -C xterm.js deb",
        )
        self.assertEqual(
            sources["proxmox-termproxy"]["build_recipe"]["command"],
            "make -C termproxy deb",
        )
        mobile_sources = {row["name"]: row for row in self.plan["targets"]["mobile_web_ui"]["source_packages"]}
        self.assertEqual(mobile_sources["pve-yew-mobile-gui"]["build_recipe"]["command"], "make deb")
        self.assertEqual(
            sources["novnc-pve"]["build_recipe"]["recipe_status"],
            "requires-exact-worktree-audit",
        )
        self.assertIsNone(sources["novnc-pve"]["build_recipe"]["command"])

    def test_multi_binary_source_outputs_are_retained_but_not_all_installed(self):
        classic = self.plan["targets"]["classic_web_dashboard"]
        outputs = {row["package"]: row for row in classic["expected_binary_packages"]}
        for name in ("pve-doc-generator", "pve-docs-mediawiki", "pve-docs"):
            self.assertIn(name, outputs)
        self.assertIn("pve-i18n", outputs)
        for name in (
            "pmg-i18n", "pbs-i18n", "pdm-i18n", "pmg-yew-quarantine-i18n",
        ):
            self.assertIn(name, outputs)
            self.assertFalse(outputs[name]["image_install"])
        self.assertFalse(outputs["pve-docs-mediawiki"]["image_install"])
        self.assertFalse(outputs["proxmox-widget-toolkit-dev"]["image_install"])
        self.assertFalse(outputs["pve-doc-generator"]["image_install"])
        self.assertTrue(outputs["proxmox-widget-toolkit"]["image_install"])
        self.assertTrue(outputs["pve-docs"]["image_install"])
        self.assertIn("usr/share/pve-docs/api-viewer/index.html", outputs["pve-docs"]["required_paths"])
        self.assertIn("usr/share/pve-docs/api-viewer/apidoc.js", outputs["pve-docs"]["required_paths"])
        self.assertTrue(outputs["pve-manager"]["image_install"])

    def test_mobile_dashboard_is_a_distinct_wasm_target(self):
        target = self.plan["targets"]["mobile_web_ui"]
        self.assertIn("wasm", target["build_process"]["source_recipe"].lower())
        outputs = {row["package"]: row for row in target["expected_binary_packages"]}
        self.assertIn("pve-yew-mobile-gui", outputs)
        self.assertIn("pve-yew-mobile-i18n", outputs)
        paths = outputs["pve-yew-mobile-gui"]["required_paths"]
        self.assertTrue(any(path.endswith(".wasm") for path in paths))
        self.assertTrue(any(path.endswith("_bundle.js") for path in paths))
        self.assertGreaterEqual(len(target["additional_pinned_submodule_inputs"]), 8)

    def test_dashboard_build_tool_source_pins_match_signed_devel_sources(self):
        rows = self.plan["targets"]["mobile_web_ui"]["build_process"]["build_tool_source_dependencies"]
        tools = {row["binary_package"]: row for row in rows}
        self.assertEqual(
            set(tools),
            {"proxmox-biome", "proxmox-wasm-builder"},
        )
        self.assertIn("git.proxmox.com", tools["proxmox-biome"]["source_url"])
        self.assertIn("git.proxmox.com", tools["proxmox-wasm-builder"]["source_url"])
        expected = {
            "proxmox-biome": ("2.4.6-2", "82dcf88a737c72a1d71fd196b6beaddbdd6834f0", "proxmox-biome"),
            "proxmox-wasm-builder": ("0.3.0-2", "3f9346fbf64866cd4989f131c09959d5c7081d47", "rust-proxmox-wasm-builder"),
        }
        for name, (version, commit, source_package) in expected.items():
            self.assertEqual(tools[name]["version"], version)
            self.assertEqual(tools[name]["commit"], commit)
            self.assertEqual(tools[name]["source_package"], source_package)
            self.assertEqual(tools[name]["status"], "exact-source-pin-verified")
            self.assertFalse(tools[name]["image_install"])
            self.assertEqual(len(tools[name]["commit"]), 40)
        self.assertTrue(self.plan["build_only_source_dependencies_policy"]["no_devel_binary_fallback_for_proxmox_owned_build_tools"])
        classic_tools = self.plan["targets"]["classic_web_dashboard"]["build_tool_source_dependencies"]
        self.assertEqual(len(classic_tools), 1)
        self.assertEqual(classic_tools[0]["binary_package"], "proxmox-biome")
        self.assertEqual(set(classic_tools[0]["required_by"]), {"proxmox-widget-toolkit", "pve-manager"})
        self.assertEqual(classic_tools[0]["status"], "exact-source-pin-verified")
        self.assertEqual(classic_tools[0]["commit"], "82dcf88a737c72a1d71fd196b6beaddbdd6834f0")
        self.assertEqual(classic_tools[0]["version"], "2.4.6-2")
        self.assertFalse(classic_tools[0]["image_install"])

    def test_console_backends_are_not_mislabelled_as_frontend_assets(self):
        target = self.plan["targets"]["browser_console_backends"]
        names = {row["name"] for row in target["source_packages"]}
        self.assertEqual(names, {"spiceterm", "vncterm"})
        self.assertEqual(
            {row["package"] for row in target["expected_binary_packages"]},
            {"spiceterm", "vncterm"},
        )

    def test_plan_rejects_prebuilt_proxmox_binary_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan.json"
            copy = json.loads(json.dumps(self.plan))
            copy["policy"]["prebuilt_proxmox_binary_fallback"] = True
            path.write_text(json.dumps(copy))
            with self.assertRaises(MODULE.DashboardAuditError):
                MODULE.read_plan(path)

    def test_path_checker_handles_directory_prefix_and_exact_files(self):
        paths = {
            "usr/share/pve-i18n/pve-lang-de.js",
            "usr/share/pve-manager/js/pvemanagerlib.js",
        }
        self.assertTrue(MODULE.has_required_path(paths, "usr/share/pve-i18n/"))
        self.assertTrue(MODULE.has_required_path(paths, "usr/share/pve-manager/js/pvemanagerlib.js"))
        self.assertFalse(MODULE.has_required_path(paths, "usr/share/pve-manager/js/missing.js"))

    def test_target_audit_detects_missing_generated_dashboard_asset(self):
        target = {
            "expected_binary_packages": [{
                "package": "pve-manager",
                "version": "9.3.1",
                "architecture": "all",
                "required_paths": ["usr/share/pve-manager/js/pvemanagerlib.js"],
            }],
        }
        fake_deb = Path("/tmp/pve-manager_9.3.1_all.deb")
        package_index = {
            "pve-manager": [(fake_deb, {"Version": "9.3.1", "Architecture": "all"})]
        }
        with patch.object(MODULE, "archive_paths", return_value={"usr/share/pve-manager/index.html.tpl"}), \
             patch.object(MODULE, "sha256", return_value="a" * 64), \
             patch.object(MODULE.Path, "stat") as stat:
            stat.return_value.st_size = 123
            report = MODULE.audit_target("classic_web_dashboard", target, package_index)
        self.assertEqual(report["status"], "failed")
        self.assertIn("pvemanagerlib.js", report["errors"][0])

    def test_target_audit_accepts_exact_package_metadata_and_assets(self):
        target = {
            "deployment_target": "proxmox_ve_host",
            "expected_binary_packages": [{
                "package": "pve-manager",
                "version": "9.3.1",
                "architecture": "all",
                "required_paths": ["usr/share/pve-manager/js/pvemanagerlib.js"],
                "image_install": False,
                "build_source": "pve-manager",
            }],
        }
        fake_deb = Path("/tmp/pve-manager_9.3.1_all.deb")
        package_index = {
            "pve-manager": [(fake_deb, {"Version": "9.3.1", "Architecture": "all"})]
        }
        with patch.object(MODULE, "archive_paths", return_value={"usr/share/pve-manager/js/pvemanagerlib.js"}), \
             patch.object(MODULE, "sha256", return_value="a" * 64), \
             patch.object(MODULE.Path, "stat") as stat:
            stat.return_value.st_size = 123
            report = MODULE.audit_target("classic_web_dashboard", target, package_index)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["deployment_target"], "proxmox_ve_host")
        self.assertEqual(report["packages"][0]["sha256"], "a" * 64)
        self.assertFalse(report["packages"][0]["image_install"])
        self.assertEqual(report["packages"][0]["build_source"], "pve-manager")


if __name__ == "__main__":
    unittest.main()
