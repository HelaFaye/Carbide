#!/usr/bin/env python3
"""Offline tests for exact-version Proxmox package worktree preparation."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepare-proxmox-build-worktrees.py"
SPEC = importlib.util.spec_from_file_location("prepare_proxmox_build_worktrees", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def run(*args, cwd=None, env=None):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


class BuildWorktreeTests(unittest.TestCase):
    def make_remote(self, root: Path):
        remote = root / "pve-manager-remote"
        remote.mkdir()
        run("init", "-q", "--initial-branch=main", cwd=remote)
        run("config", "user.name", "Test", cwd=remote)
        run("config", "user.email", "test@example.invalid", cwd=remote)
        (remote / "debian").mkdir()
        (remote / "debian/control").write_text(
            "Source: pve-manager\nBuild-Depends: debhelper-compat (= 13)\n\n"
            "Package: pve-manager\nArchitecture: all\nDescription: fixture\n",
            encoding="utf-8",
        )
        (remote / "debian/changelog").write_text(
            "pve-manager (9.3.1) trixie; urgency=medium\n\n"
            " -- Test <test@example.invalid>  Thu, 01 Jan 2026 00:00:00 +0000\n",
            encoding="utf-8",
        )
        (remote / "README").write_text("source fixture\n", encoding="utf-8")
        run("add", ".", cwd=remote)
        run("commit", "-qm", "selected source revision", cwd=remote)
        commit = run("rev-parse", "HEAD", cwd=remote)
        return remote, commit

    def make_plan(self, commit, *, version="9.3.1"):
        return {
            "target": {"suite": "trixie", "architecture": "arm64"},
            "policy": {"proxmox_source_packages_must_be_built_from_source": True},
            "evidence": {"source_map_sha256": "a" * 64},
            "sources": [
                {
                    "source_package": "pve-manager",
                    "source_version": version,
                    "source_origin_status": "mapped",
                    "source_repository": "pve-manager",
                    "source_origin": "https://github.com/proxmox/pve-manager.git",
                    "source_revision": commit,
                    "source_subdirectory": "",
                    "changelog_path": "debian/changelog",
                    "changelog_line": f"pve-manager ({version}) trixie; urgency=medium",
                    "binary_packages": [{"package": "pve-manager"}],
                },
                {
                    "source_package": "unresolved",
                    "source_version": "1.0",
                    "source_origin_status": "unresolved",
                    "binary_packages": [],
                },
            ],
        }

    def make_clone(self, remote: Path, workspace: Path):
        clone = workspace / "pve-manager"
        run("clone", str(remote), str(clone))
        run("remote", "set-url", "origin", "https://github.com/proxmox/pve-manager.git", cwd=clone)
        return clone

    def test_creates_detached_exact_revision_without_moving_inspection_clone(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            remote, commit = self.make_remote(root)
            source_workspace = root / "sources"
            source_workspace.mkdir()
            clone = self.make_clone(remote, source_workspace)
            before = run("rev-parse", "HEAD", cwd=clone)
            build_workspace = root / "build-worktrees"
            plan = self.make_plan(commit)
            result = MODULE.make_manifest(plan, source_workspace, build_workspace)
            row = result["sources"][0]
            self.assertEqual(row["status"], "created-exact-detached-worktree")
            self.assertEqual(run("rev-parse", "HEAD", cwd=clone), before)
            worktree = Path(row["worktree"])
            self.assertEqual(run("rev-parse", "HEAD", cwd=worktree), commit)
            self.assertNotEqual(
                subprocess.run(["git", "-C", str(worktree), "symbolic-ref", "-q", "HEAD"],
                               capture_output=True, text=True).returncode, 0
            )
            self.assertEqual(result["summary"]["unresolved_origins"], 1)
            self.assertFalse(result["policy"]["inspection_working_trees_modified"])

    def test_exact_commit_submodules_are_initialized_in_package_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            asset = root / "asset-remote"
            asset.mkdir()
            run("init", "-q", "--initial-branch=main", cwd=asset)
            run("config", "user.name", "Test", cwd=asset)
            run("config", "user.email", "test@example.invalid", cwd=asset)
            (asset / "README").write_text("asset\n", encoding="utf-8")
            run("add", ".", cwd=asset)
            run("commit", "-qm", "asset source", cwd=asset)
            asset_commit = run("rev-parse", "HEAD", cwd=asset)

            remote, unused = self.make_remote(root)
            run("-c", "protocol.file.allow=always", "submodule", "add",
                str(asset), "assets", cwd=remote)
            run("add", ".gitmodules", "assets", cwd=remote)
            run("commit", "-qm", "pin dashboard assets", cwd=remote)
            selected_commit = run("rev-parse", "HEAD", cwd=remote)

            source_workspace = root / "sources"
            source_workspace.mkdir()
            clone = self.make_clone(remote, source_workspace)
            build_workspace = root / "build-worktrees"
            with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "file:https"}):
                result = MODULE.make_manifest(
                    self.make_plan(selected_commit), source_workspace, build_workspace
                )
            row = result["sources"][0]
            self.assertEqual(row["status"], "created-exact-detached-worktree")
            self.assertEqual(len(row["submodules"]), 1)
            self.assertEqual(row["submodules"][0]["path"], "assets")
            self.assertEqual(row["submodules"][0]["commit"], asset_commit)

    def test_refuses_to_move_existing_build_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            remote, commit = self.make_remote(root)
            source_workspace = root / "sources"
            source_workspace.mkdir()
            clone = self.make_clone(remote, source_workspace)
            build_workspace = root / "build-worktrees"
            build_workspace.mkdir()
            destination = build_workspace / "pve-manager__9.3.1"
            run("clone", str(remote), str(destination))
            run("remote", "set-url", "origin", "https://github.com/proxmox/pve-manager.git", cwd=destination)
            result = MODULE.make_manifest(self.make_plan(commit), source_workspace, build_workspace)
            self.assertEqual(result["sources"][0]["status"], "failed")
            self.assertIn("not a standalone worktree", result["sources"][0]["error"])

    def test_rejects_wrong_origin_and_exact_changelog_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            remote, commit = self.make_remote(root)
            source_workspace = root / "sources"
            source_workspace.mkdir()
            clone = self.make_clone(remote, source_workspace)
            run("remote", "set-url", "origin", "https://github.com/elsewhere/pve-manager.git", cwd=clone)
            result = MODULE.make_manifest(self.make_plan(commit), source_workspace, root / "builds")
            self.assertEqual(result["sources"][0]["status"], "failed")
            self.assertIn("origin mismatch", result["sources"][0]["error"])

    def test_rejects_workspace_inside_carbide_repository(self):
        with self.assertRaises(MODULE.WorktreeError):
            MODULE.validate_external_paths(MODULE.REPO_ROOT, MODULE.REPO_ROOT / "build")

if __name__ == "__main__":
    unittest.main()
