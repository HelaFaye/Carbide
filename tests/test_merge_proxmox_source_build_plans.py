#!/usr/bin/env python3
"""Tests for merging runtime and dashboard build-tool source plans."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/merge-proxmox-source-build-plans.py"
SPEC = importlib.util.spec_from_file_location("merge_proxmox_source_build_plans", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MergeSourcePlansTests(unittest.TestCase):
    def setUp(self):
        self.runtime = {
            "schema_version": 1,
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {"proxmox_source_packages_must_be_built_from_source": True},
            "evidence": {
                "source_map_sha256": "a" * 64,
                "inrelease_sha256": "b" * 64,
                "packages_gzip_sha256": "c" * 64,
            },
            "sources": [
                {
                    "source_package": "pve-manager",
                    "source_version": "9.3.1",
                    "source_origin_status": "mapped",
                    "source_repository": "pve-manager",
                    "source_origin": "https://github.com/proxmox/pve-manager.git",
                    "source_revision": "1" * 40,
                    "changelog_path": "debian/changelog",
                    "changelog_line": "pve-manager (9.3.1) trixie; urgency=medium",
                    "binary_packages": [{"package": "pve-manager", "version": "9.3.1", "architecture": "all"}],
                }
            ],
        }
        self.tools = {
            "purpose": "signed dashboard build-tool inventory",
            "evidence": {"apt_index_files": [{"filename": "Packages", "sha256": "d" * 64}]},
            "summary": {"tool_binary_count": 2, "exact_source_commits_verified": 1},
            "source_build_plan_fragment": {
                "schema_version": 1,
                "target": {"suite": "trixie", "architecture": "arm64"},
                "policy": {"proxmox_source_packages_must_be_built_from_source": True},
                "sources": [
                    {
                        "source_package": "pve-manager",
                        "source_version": "9.3.1",
                        "source_origin_status": "mapped",
                        "source_repository": "pve-manager",
                        "source_origin": "https://github.com/proxmox/pve-manager.git",
                        "source_revision": "1" * 40,
                        "changelog_path": "debian/changelog",
                        "changelog_line": "pve-manager (9.3.1) trixie; urgency=medium",
                        "binary_packages": [{"package": "pve-manager", "version": "9.3.1", "architecture": "all"}],
                    },
                    {
                        "source_package": "rust-proxmox-wasm-builder",
                        "source_version": "0.3.0-2",
                        "source_origin_status": "mapped",
                        "source_repository": "proxmox-wasm-builder",
                        "source_origin": "https://git.proxmox.com/git/ui/proxmox-wasm-builder.git",
                        "source_revision": "2" * 40,
                        "changelog_path": "debian/changelog",
                        "changelog_line": "rust-proxmox-wasm-builder (0.3.0-2) trixie; urgency=medium",
                        "binary_packages": [{"package": "proxmox-wasm-builder", "version": "0.3.0-2", "architecture": "arm64"}],
                    },
                    {
                        "source_package": "unresolved-tool",
                        "source_origin_status": "unresolved",
                        "binary_packages": [],
                    },
                ],
            },
        }

    def test_merges_tool_sources_and_deduplicates_identical_runtime_source(self):
        out = MODULE.merge_plans(self.runtime, "a" * 64, self.tools, "b" * 64)
        rows = {row["source_package"]: row for row in out["sources"]}
        self.assertEqual(out["summary"]["runtime_source_count"], 1)
        self.assertEqual(out["summary"]["dashboard_tool_source_count"], 3)
        self.assertEqual(out["summary"]["combined_source_package_version_count"], 3)
        self.assertEqual(rows["pve-manager"]["plan_memberships"], ["dashboard-build-tool", "runtime"])
        self.assertIn("rust-proxmox-wasm-builder", rows)
        self.assertEqual(out["summary"]["unresolved_source_count"], 1)

    def test_merges_dashboard_sources_not_present_in_runtime_or_tool_plans(self):
        dashboard = {
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {"proxmox_source_packages_must_be_built_from_source": True},
            "summary": {"dashboard_source_package_count": 2},
            "sources": [
                {
                    "source_package": "pve-docs",
                    "source_version": "9.3.1",
                    "source_origin_status": "mapped",
                    "source_repository": "pve-docs",
                    "source_origin": "https://github.com/proxmox/pve-docs.git",
                    "source_revision": "3" * 40,
                    "changelog_path": "debian/changelog",
                    "changelog_line": "pve-docs (9.3.1) trixie; urgency=medium",
                    "dashboard_targets": ["classic_web_dashboard"],
                    "build_recipe": {"command": "make deb"},
                    "binary_packages": [
                        {"package": "pve-docs", "version": "9.3.1", "architecture": "all", "image_install": True},
                        {"package": "pve-doc-generator", "version": "9.3.1", "architecture": "all", "image_install": False},
                    ],
                },
                {
                    "source_package": "pve-manager",
                    "source_version": "9.3.1",
                    "source_origin_status": "mapped",
                    "source_repository": "pve-manager",
                    "source_origin": "https://github.com/proxmox/pve-manager.git",
                    "source_revision": "1" * 40,
                    "changelog_path": "debian/changelog",
                    "changelog_line": "pve-manager (9.3.1) trixie; urgency=medium",
                    "dashboard_targets": ["classic_web_dashboard"],
                    "build_recipe": {"command": "make deb"},
                    "binary_packages": [
                        {"package": "pve-manager", "version": "9.3.1", "architecture": "all", "image_install": True}
                    ],
                },
            ],
        }
        out = MODULE.merge_plans(
            self.runtime,"a"*64,self.tools,"b"*64,dashboard,"c"*64
        )
        rows = {row["source_package"]: row for row in out["sources"]}
        self.assertEqual(out["summary"]["dashboard_source_count"], 2)
        self.assertTrue(out["policy"]["dashboard_sources_included"])
        self.assertIn("pve-docs", rows)
        self.assertEqual(
            rows["pve-manager"]["plan_memberships"],
            ["dashboard", "dashboard-build-tool", "runtime"],
        )
        self.assertEqual(rows["pve-manager"]["dashboard_targets"], ["classic_web_dashboard"])
        self.assertEqual(rows["pve-manager"]["build_recipe"]["command"], "make deb")
        manager_outputs = [
            row for row in rows["pve-manager"]["binary_packages"]
            if row["package"] == "pve-manager"
        ]
        self.assertEqual(len(manager_outputs), 1)
        self.assertTrue(manager_outputs[0]["image_install"])
        self.assertIn(
            "pve-doc-generator",
            {row["package"] for row in rows["pve-docs"]["binary_packages"]},
        )

    def test_rejects_dashboard_plan_that_allows_binary_fallback(self):
        dashboard = {
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {"proxmox_source_packages_must_be_built_from_source": False},
            "sources": [],
        }
        with self.assertRaises(MODULE.MergeError):
            MODULE.merge_plans(
                self.runtime,"a"*64,self.tools,"b"*64,dashboard,"c"*64
            )

    def test_rejects_conflicting_exact_source_commits_for_same_package_version(self):
        tools = json.loads(json.dumps(self.tools))
        tools["source_build_plan_fragment"]["sources"][0]["source_revision"] = "f" * 40
        with self.assertRaises(MODULE.MergeError):
            MODULE.merge_plans(self.runtime, "a" * 64, tools, "b" * 64)

    def test_rejects_untrusted_source_fallback_policy(self):
        tools = json.loads(json.dumps(self.tools))
        tools["source_build_plan_fragment"]["policy"]["proxmox_source_packages_must_be_built_from_source"] = False
        with self.assertRaises(MODULE.MergeError):
            MODULE.merge_plans(self.runtime, "a" * 64, tools, "b" * 64)

    def test_preserves_unresolved_tool_versions_as_explicit_blockers(self):
        tools = json.loads(json.dumps(self.tools))
        source = tools["source_build_plan_fragment"]["sources"][1]
        source["source_origin_status"] = "unresolved"
        source.pop("source_revision")
        source.pop("source_repository")
        source.pop("source_origin")
        source.pop("changelog_path")
        source.pop("changelog_line")
        out = MODULE.merge_plans(self.runtime, "a" * 64, tools, "b" * 64)
        blockers = out["summary"]["unresolved_sources"]
        self.assertTrue(any(row["source_package"] == "rust-proxmox-wasm-builder" for row in blockers))


if __name__ == "__main__":
    unittest.main()
