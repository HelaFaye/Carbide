#!/usr/bin/env python3
"""Offline tests for the Proxmox upstream clone workspace tool."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/clone-proxmox-sources.py"
SPEC = importlib.util.spec_from_file_location("clone_proxmox_sources", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def git(*args, cwd=None):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


class SourceInventoryTests(unittest.TestCase):
    def test_contains_32_github_candidates_and_eighteen_proxmox_git_sources(self):
        self.assertEqual(len(MODULE.GITHUB_SOURCE_REPOSITORIES), 32)
        self.assertEqual(len(MODULE.SOURCE_REPOSITORIES), 50)
        self.assertEqual(len(set(MODULE.SOURCE_REPOSITORIES)), 50)
        self.assertIn("proxmox-backup", MODULE.ADDITIONAL_SOURCE_URLS)
        self.assertIn("pve-qemu", MODULE.SOURCE_REPOSITORIES)
        self.assertIn("pve-xtermjs", MODULE.SOURCE_REPOSITORIES)
        self.assertEqual(len(MODULE.ADDITIONAL_SOURCE_URLS), 18)
        self.assertIn("corosync-pve", MODULE.SOURCE_REPOSITORIES)
        self.assertIn("kronosnet", MODULE.SOURCE_REPOSITORIES)
        self.assertIn("proxmox-perl-rs", MODULE.SOURCE_REPOSITORIES)
        for name in (
            "apparmor", "fonts-font-logos", "ifupdown2", "extjs",
            "libjs-qrcodejs", "proxmox-acme", "librados2-perl",
            "lxcfs", "smartmontools", "proxmox-biome", "proxmox-wasm-builder",
        ):
            self.assertIn(name, MODULE.SOURCE_REPOSITORIES)
        self.assertNotIn("proxmox", MODULE.SOURCE_REPOSITORIES)

    def test_only_selection_accepts_dashboard_build_tool_repositories(self):
        args = MODULE.parse_args([
            "--destination", "/tmp/proxmox-source-tools",
            "--only", "proxmox-biome", "proxmox-wasm-builder",
        ])
        self.assertEqual(args.only, ["proxmox-biome", "proxmox-wasm-builder"])

    def test_all_root_clones_preserve_full_history_without_fetching_branch_tip_submodules(self):
        for name in ("pve-manager", "pve-qemu", "proxmox-i18n"):
            command = MODULE.clone_command(name, Path("/tmp") / name)
            self.assertNotIn("--recurse-submodules", command)
            self.assertNotIn("--depth", command)
            self.assertEqual(command[0], "clone")

    def test_i18n_checkout_records_exact_initialized_submodule_gitlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "translation-source"
            remote.mkdir()
            git("init", "-q", "--initial-branch=main", cwd=remote)
            git("config", "user.name", "Test", cwd=remote)
            git("config", "user.email", "test@example.invalid", cwd=remote)
            (remote / "README").write_text("pinned translation source\\n")
            git("add", "README", cwd=remote)
            git("commit", "-qm", "translation fixture", cwd=remote)
            expected_commit = git("rev-parse", "HEAD", cwd=remote).stdout.strip()

            checkout = root / "proxmox-i18n"
            checkout.mkdir()
            git("init", "-q", "--initial-branch=main", cwd=checkout)
            git("config", "user.name", "Test", cwd=checkout)
            git("config", "user.email", "test@example.invalid", cwd=checkout)
            required = (
                "pmg-gui", "pmg-yew-quarantine-gui", "proxmox-backup",
                "proxmox-datacenter-manager", "proxmox-widget-toolkit",
                "proxmox-yew-comp", "proxmox-yew-widget-toolkit",
                "pve-manager", "pve-yew-mobile-gui",
            )
            for name in required:
                git("-c", "protocol.file.allow=always", "submodule", "add",
                    str(remote), name, cwd=checkout)
            git("add", ".gitmodules", *required, cwd=checkout)
            git("commit", "-qm", "i18n fixture", cwd=checkout)
            git("remote", "add", "origin",
                "https://github.com/proxmox/proxmox-i18n.git", cwd=checkout)

            record = MODULE.inspect_checkout(checkout, "proxmox-i18n")
            self.assertEqual(
                {row["path"] for row in record["submodules"]}, set(required)
            )
            self.assertTrue(all(
                row["gitlink_commit"] == expected_commit for row in record["submodules"]
            ))
            self.assertTrue(all(
                row["gitmodules_url"] == str(remote) for row in record["submodules"]
            ))

    def test_inspection_clone_records_uninitialized_gitlinks_without_fetching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "translation-source"
            remote.mkdir()
            git("init", "-q", "--initial-branch=main", cwd=remote)
            git("config", "user.name", "Test", cwd=remote)
            git("config", "user.email", "test@example.invalid", cwd=remote)
            (remote / "README").write_text("pinned translation source\\n")
            git("add", "README", cwd=remote)
            git("commit", "-qm", "translation fixture", cwd=remote)

            upstream = root / "proxmox-i18n"
            upstream.mkdir()
            git("init", "-q", "--initial-branch=main", cwd=upstream)
            git("config", "user.name", "Test", cwd=upstream)
            git("config", "user.email", "test@example.invalid", cwd=upstream)
            git("-c", "protocol.file.allow=always", "submodule", "add",
                str(remote), "pve-yew-mobile-gui", cwd=upstream)
            git("commit", "-qm", "translation gitlink", cwd=upstream)

            clone = root / "inspection-clone"
            git("clone", str(upstream), str(clone))
            git("remote", "set-url", "origin",
                "https://github.com/proxmox/proxmox-i18n.git", cwd=clone)

            record = MODULE.inspect_checkout(clone, "proxmox-i18n")
            self.assertEqual(len(record["submodules"]), 1)
            row = record["submodules"][0]
            self.assertEqual(row["path"], "pve-yew-mobile-gui")
            self.assertEqual(row["gitmodules_url"], str(remote))
            self.assertEqual(row["checkout_status"], "-")
            self.assertFalse(any((clone / "pve-yew-mobile-gui").glob("**/*")))

    def test_workspace_must_be_outside_carbide_checkout(self):
        with self.assertRaises(MODULE.CloneError):
            MODULE.validate_workspace(SCRIPT.parents[1] / "local-proxmox-sources")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(MODULE.validate_workspace(Path(tmp)), Path(tmp).resolve())

    def test_source_url_is_fixed_to_the_proxmox_upstream(self):
        self.assertEqual(
            MODULE.source_url("pve-manager"),
            "https://github.com/proxmox/pve-manager.git",
        )
        self.assertEqual(
            MODULE.source_url("proxmox-mini-journalreader"),
            "https://git.proxmox.com/git/proxmox-mini-journalreader.git",
        )
        self.assertEqual(
            MODULE.source_url("novnc-pve"),
            "https://git.proxmox.com/git/novnc-pve.git",
        )
        self.assertEqual(
            MODULE.source_url("pve-xtermjs"),
            "https://git.proxmox.com/git/pve-xtermjs.git",
        )
        self.assertEqual(
            MODULE.source_url("corosync-pve"),
            "https://git.proxmox.com/git/corosync-pve.git",
        )
        self.assertEqual(
            MODULE.source_url("kronosnet"),
            "https://git.proxmox.com/git/kronosnet.git",
        )
        self.assertEqual(
            MODULE.source_url("proxmox-perl-rs"),
            "https://git.proxmox.com/git/proxmox-perl-rs.git",
        )
        self.assertEqual(
            MODULE.source_url("ifupdown2"),
            "https://git.proxmox.com/git/ifupdown2.git",
        )
        self.assertEqual(
            MODULE.source_url("libjs-qrcodejs"),
            "https://git.proxmox.com/git/libjs-qrcodejs.git",
        )
        self.assertEqual(
            MODULE.source_url("proxmox-backup"),
            "https://git.proxmox.com/git/proxmox-backup.git",
        )
        self.assertEqual(
            MODULE.source_url("proxmox-biome"),
            "https://git.proxmox.com/git/proxmox-biome.git",
        )
        self.assertEqual(
            MODULE.source_url("proxmox-wasm-builder"),
            "https://git.proxmox.com/git/ui/proxmox-wasm-builder.git",
        )
        with self.assertRaises(MODULE.CloneError):
            MODULE.source_url("not-a-source")

    def test_existing_checkout_is_reused_without_advancing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkout = root / "pve-manager"
            checkout.mkdir()
            git("init", "-q", "--initial-branch=main", cwd=checkout)
            git("config", "user.name", "Test", cwd=checkout)
            git("config", "user.email", "test@example.invalid", cwd=checkout)
            (checkout / "README").write_text("fixture\n")
            git("add", "README", cwd=checkout)
            git("commit", "-qm", "fixture", cwd=checkout)
            git("remote", "add", "origin",
                "https://github.com/proxmox/pve-manager.git", cwd=checkout)
            before = git("rev-parse", "HEAD", cwd=checkout).stdout.strip()

            record = MODULE.clone_source("pve-manager", root)
            after = git("rev-parse", "HEAD", cwd=checkout).stdout.strip()
            self.assertEqual(record["commit"], before)
            self.assertEqual(after, before)
            self.assertFalse(record["dirty"])
            self.assertEqual(record["origin"],
                             "https://github.com/proxmox/pve-manager.git")

    def test_existing_non_git_directory_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            checkout = workspace / "pve-manager"
            checkout.mkdir()
            marker = checkout / "keep.txt"
            marker.write_text("user data\\n")
            with self.assertRaises(MODULE.CloneError):
                MODULE.clone_source("pve-manager", workspace)
            self.assertEqual(marker.read_text(), "user data\\n")

    def test_existing_checkout_with_wrong_origin_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "pve-manager"
            checkout.mkdir()
            git("init", "-q", cwd=checkout)
            git("remote", "add", "origin",
                "https://github.com/someone-else/pve-manager.git", cwd=checkout)
            with self.assertRaises(MODULE.CloneError):
                MODULE.inspect_checkout(checkout, "pve-manager")

    def test_manifest_captures_exact_commits_and_unresolved_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            manifest_path = MODULE.write_manifest(
                workspace,
                {"pve-manager": {"commit": "a" * 40}},
                {},
            )
            manifest = __import__("json").loads(manifest_path.read_text())
            self.assertEqual(manifest["sources"]["pve-manager"]["commit"], "a" * 40)
            self.assertNotIn("proxmox-backup",
                             manifest["not_cloned_pending_source_resolution"])
            self.assertIn("proxmox-yew-widget-toolkit-assets",
                          manifest["not_cloned_pending_source_resolution"])
            self.assertEqual(
                manifest["source_package_layouts"]["proxmox-termproxy"]["subdirectory"],
                "termproxy",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["pve-xtermjs"]["subdirectory"],
                "xterm.js",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["pve-xtermjs"]["discovered_debian_source_version"],
                "6.0.0-3",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["pve-xtermjs"]["version_changelog_commit"],
                "83a17e9c32aa2e6a795b26f5412ca7256e115e1c",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["libpve-rs-perl"]["subdirectory"],
                "pve-rs",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["libproxmox-rs-perl"]["subdirectory"],
                "common/pkg",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["proxmox-firewall-data"]["subdirectory"],
                "proxmox-firewall-data",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["proxmox-termproxy"]["discovered_debian_source_version"],
                "2.1.0",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["proxmox-termproxy"]["version_changelog_commit"],
                "e1ab45d3d60239e4ee3ba5058258ccdc34d6e43b",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["libproxmox-rs-perl"]["subdirectory"],
                "common/pkg",
            )
            self.assertEqual(
                manifest["source_package_layouts"]["libpve-rs-perl"]["subdirectory"],
                "pve-rs",
            )


if __name__ == "__main__":
    unittest.main()
