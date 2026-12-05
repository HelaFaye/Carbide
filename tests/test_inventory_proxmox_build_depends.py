#!/usr/bin/env python3
"""Offline tests for exact-revision Proxmox Build-Depends inventory."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inventory-proxmox-build-depends.py"
SPEC = importlib.util.spec_from_file_location("inventory_proxmox_build_depends", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


class BuildDependsInventoryTests(unittest.TestCase):
    def make_repo(self, workspace: Path, repo_name="pve-manager"):
        root = workspace / repo_name
        root.mkdir(parents=True)
        git(root, "init", "-q", "--initial-branch=main")
        git(root, "config", "user.name", "Test")
        git(root, "config", "user.email", "test@example.invalid")
        (root / "debian").mkdir()
        (root / "debian/control").write_text(
            "Source: pve-manager\n"
            "Build-Depends: debhelper-compat (= 13),\n"
            " libpve-common-perl (>= 9.2.10),\n"
            " debhelper | dh-sequence-foo,\n"
            " libc6\n\n"
            "Package: pve-manager\nArchitecture: all\nDescription: fixture\n",
            encoding="utf-8",
        )
        (root / "debian/changelog").write_text(
            "pve-manager (9.3.1) trixie; urgency=medium\n\n"
            " -- Test <test@example.invalid>  Thu, 01 Jan 2026 00:00:00 +0000\n",
            encoding="utf-8",
        )
        (root / "debian/rules").write_text("#!/usr/bin/make -f\n%:\n\tdh $@\n", encoding="utf-8")
        (root / "Makefile").write_text("dsc:\n\ttrue\ndeb:\n\ttrue\n", encoding="utf-8")
        git(root, "add", ".")
        git(root, "commit", "-qm", "fixture")
        commit = git(root, "rev-parse", "HEAD")
        git(root, "remote", "add", "origin", "https://github.com/proxmox/pve-manager.git")
        return root, commit

    def plan(self, commit):
        return {
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {"proxmox_source_packages_must_be_built_from_source": True},
            "evidence": {"source_map_sha256": "a" * 64},
            "sources": [
                {
                    "source_package": "pve-manager",
                    "source_version": "9.3.1",
                    "source_origin_status": "mapped",
                    "source_repository": "pve-manager",
                    "source_origin": "https://github.com/proxmox/pve-manager.git",
                    "source_revision": commit,
                    "source_subdirectory": "",
                    "changelog_path": "debian/changelog",
                    "changelog_line": "pve-manager (9.3.1) trixie; urgency=medium",
                    "binary_packages": [
                        {"package": "pve-manager", "version": "9.3.1", "architecture": "all"}
                    ],
                },
                {
                    "source_package": "unresolved",
                    "source_version": "1.0",
                    "source_origin_status": "unresolved",
                    "binary_packages": [],
                },
            ],
        }

    def test_reads_exact_commit_build_depends_without_modifying_clone(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "source-clones"
            workspace.mkdir()
            root, commit = self.make_repo(workspace)
            before = git(root, "rev-parse", "HEAD")
            result = MODULE.make_inventory(self.plan(commit), workspace)
            row = result["sources"][0]
            after = git(root, "rev-parse", "HEAD")
            self.assertEqual(row["status"], "exact-commit-build-depends-inventoried")
            self.assertEqual(row["source_revision"], commit)
            self.assertEqual(before, after)
            self.assertEqual(row["raw_build_fields"]["Build-Depends"].splitlines()[0],
                             "debhelper-compat (= 13),")
            self.assertIn("libpve-common-perl", str(row["parsed_build_fields"]))
            self.assertEqual(row["build_dependency_clauses"][0]["field"], "Build-Depends")
            self.assertEqual(result["summary"]["blocked_source_count"], 1)
            self.assertFalse(result["policy"]["source_checkouts_modified"])

    def test_rejects_dirty_source_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "source-clones"
            workspace.mkdir()
            root, commit = self.make_repo(workspace)
            (root / "dirty.txt").write_text("local change\n")
            result = MODULE.make_inventory(self.plan(commit), workspace)
            self.assertEqual(result["sources"][0]["status"], "dirty-checkout")

    def test_rejects_wrong_remote_origin(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "source-clones"
            workspace.mkdir()
            root, commit = self.make_repo(workspace)
            git(root, "remote", "set-url", "origin", "https://github.com/other/pve-manager.git")
            result = MODULE.make_inventory(self.plan(commit), workspace)
            self.assertEqual(result["sources"][0]["status"], "origin-mismatch")

    def test_reports_missing_exact_revision_and_unresolved_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "source-clones"
            workspace.mkdir()
            root, commit = self.make_repo(workspace)
            plan = self.plan(commit)
            plan["sources"][0]["source_revision"] = "f" * 40
            result = MODULE.make_inventory(plan, workspace)
            self.assertEqual(result["sources"][0]["status"], "exact-commit-missing")
            self.assertEqual(result["sources"][1]["status"], "unresolved-source-origin")

    def test_rejects_unsafe_source_subdirectory(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "source-clones"
            workspace.mkdir()
            root, commit = self.make_repo(workspace)
            plan = self.plan(commit)
            plan["sources"][0]["source_subdirectory"] = "../escape"
            result = MODULE.make_inventory(plan, workspace)
            self.assertEqual(result["sources"][0]["status"], "unsafe-source-subdirectory")


if __name__ == "__main__":
    unittest.main()
