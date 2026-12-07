#!/usr/bin/env python3
"""Offline tests for Proxmox dashboard build-tool source resolution."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inventory-proxmox-build-tool-sources.py"
SPEC = importlib.util.spec_from_file_location("inventory_proxmox_build_tool_sources", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BuildToolSourceInventoryTests(unittest.TestCase):
    def test_display_binary_package_handles_resolved_source_rows(self):
        row = {
            "source_package": "proxmox-biome",
            "binary_packages": [{"package": "proxmox-biome", "version": "2.4.6-2", "architecture": "all"}],
        }
        self.assertEqual(MODULE.display_binary_package(row), "proxmox-biome")

    def test_display_binary_package_handles_blocked_rows(self):
        row = {
            "binary_package": "proxmox-wasm-builder",
            "source_package": "rust-proxmox-wasm-builder",
            "binary_packages": [],
        }
        self.assertEqual(MODULE.display_binary_package(row), "proxmox-wasm-builder")

    def test_display_binary_package_falls_back_to_source_name(self):
        self.assertEqual(
            MODULE.display_binary_package({"source_package": "rust-proxmox-wasm-builder"}),
            "rust-proxmox-wasm-builder",
        )

    def test_policy_selects_candidate_only_from_signed_devel_origin(self):
        policy = """proxmox-biome:
  Installed: (none)
  Candidate: 2.4.6-2
  Version table:
     2.4.6-2 500
        500 https://download.proxmox.com/debian/devel trixie/main arm64 Packages
"""
        self.assertEqual(MODULE.candidate_devel_version(policy), "2.4.6-2")

    def test_policy_rejects_candidate_from_non_devel_repository(self):
        policy = """proxmox-biome:
  Installed: (none)
  Candidate: 2.4.6-2
  Version table:
     2.4.6-2 500
        500 https://download.proxmox.com/debian/pve trixie/pve-no-subscription arm64 Packages
"""
        with self.assertRaises(MODULE.BuildToolInventoryError):
            MODULE.candidate_devel_version(policy)

    def test_deb822_parser_preserves_multiline_build_depends(self):
        rows = MODULE.parse_deb822(
            "Package: proxmox-biome\n"
            "Version: 2.4.6-2\n"
            "Source: proxmox-biome (2.4.6-2)\n"
            "Build-Depends: debhelper-compat (= 13),\n"
            " libnode-dev,\n"
            " nodejs\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Package"], "proxmox-biome")
        self.assertEqual(
            rows[0]["Build-Depends"],
            "debhelper-compat (= 13),\nlibnode-dev,\nnodejs",
        )

    def test_parses_source_package_and_explicit_version(self):
        self.assertEqual(
            MODULE.parse_source_field("rust-proxmox-wasm-builder (0.3.0-2)", "fallback", "1"),
            ("rust-proxmox-wasm-builder", "0.3.0-2"),
        )
        self.assertEqual(
            MODULE.parse_source_field("", "proxmox-biome", "2.4.6-2"),
            ("proxmox-biome", "2.4.6-2"),
        )

    def test_finds_exact_source_commit_in_local_git_history(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git","init","-q","--initial-branch=main",str(root)],check=True)
            subprocess.run(["git","-C",str(root),"config","user.name","Test"],check=True)
            subprocess.run(["git","-C",str(root),"config","user.email","test@example.invalid"],check=True)
            (root/"debian").mkdir()
            (root/"debian/changelog").write_text(
                "rust-proxmox-wasm-builder (0.3.0-2) trixie; urgency=medium\n"
            )
            subprocess.run(["git","-C",str(root),"add","."],check=True)
            subprocess.run(["git","-C",str(root),"commit","-qm","source"],check=True)
            commit=subprocess.run(
                ["git","-C",str(root),"rev-parse","HEAD"],
                check=True,capture_output=True,text=True
            ).stdout.strip()
            result=MODULE.find_exact_changelog_commit(
                root,"rust-proxmox-wasm-builder","0.3.0-2"
            )
            self.assertEqual(result["status"],"exact-source-commit-found")
            self.assertEqual(result["matches"][0]["commit"],commit)

    def test_rejects_ambiguous_multiple_exact_source_commits(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            subprocess.run(["git","init","-q","--initial-branch=main",str(root)],check=True)
            subprocess.run(["git","-C",str(root),"config","user.name","Test"],check=True)
            subprocess.run(["git","-C",str(root),"config","user.email","test@example.invalid"],check=True)
            (root/"debian").mkdir()
            changelog=root/"debian/changelog"
            changelog.write_text("proxmox-biome (2.4.6-2) trixie; urgency=medium\n")
            subprocess.run(["git","-C",str(root),"add","."],check=True)
            subprocess.run(["git","-C",str(root),"commit","-qm","first"],check=True)
            first=subprocess.run(["git","-C",str(root),"rev-parse","HEAD"],check=True,capture_output=True,text=True).stdout.strip()
            changelog.write_text("proxmox-biome (2.4.6-2) trixie; urgency=medium\n# packaging refresh\n")
            subprocess.run(["git","-C",str(root),"commit","-qam","second"],check=True)
            result=MODULE.find_exact_changelog_commit(root,"proxmox-biome","2.4.6-2")
            self.assertEqual(result["status"],"multiple-exact-source-commits")
            self.assertEqual(len(result["matches"]),2)
            self.assertIn(first,{row["commit"] for row in result["matches"]})


if __name__ == "__main__":
    unittest.main()
