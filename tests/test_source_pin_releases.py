#!/usr/bin/env python3
"""Deterministic tests for release-driven submodule pin policy."""
import importlib.util
from pathlib import Path
import tempfile
import subprocess
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/update-source-pins.py"
SPEC = importlib.util.spec_from_file_location("update_source_pins", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ReleaseSelectionTests(unittest.TestCase):
    def test_selects_latest_published_stable_release(self):
        releases = [
            {"tag_name": "v1", "published_at": "2026-01-01T00:00:00Z",
             "draft": False, "prerelease": False},
            {"tag_name": "v2-rc1", "published_at": "2026-03-01T00:00:00Z",
             "draft": False, "prerelease": True},
            {"tag_name": "v3-draft", "published_at": "2026-04-01T00:00:00Z",
             "draft": True, "prerelease": False},
            {"tag_name": "v2", "published_at": "2026-02-01T00:00:00Z",
             "draft": False, "prerelease": False},
        ]
        self.assertEqual(MODULE.latest_stable_release(releases)["tag_name"], "v2")

    def test_returns_none_when_no_stable_release(self):
        self.assertIsNone(MODULE.latest_stable_release([]))
        self.assertIsNone(MODULE.latest_stable_release([
            {"tag_name": "v1-rc", "published_at": "2026-01-01T00:00:00Z",
             "draft": False, "prerelease": True},
        ]))

    def test_automated_pin_pr_dispatches_and_waits_for_exact_head_ci(self):
        workflow = (SCRIPT.parents[1] / ".github/workflows/source-release-pins.yml").read_text()
        self.assertIn('gh workflow run ci.yml --ref "${PIN_BRANCH}"', workflow)
        self.assertIn('gh run watch "${run_id}" --exit-status', workflow)
        self.assertIn('select(.headSha ==', workflow)

    def test_update_only_when_candidate_is_descendant(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
            (repo / "file").write_text("base\n")
            subprocess.run(["git", "-C", str(repo), "add", "file"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
            base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            (repo / "file").write_text("next\n")
            subprocess.run(["git", "-C", str(repo), "commit", "-qam", "next"], check=True)
            next_commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            self.assertTrue(MODULE.is_ancestor(repo, base, next_commit))
            self.assertFalse(MODULE.is_ancestor(repo, next_commit, base))


if __name__ == "__main__":
    unittest.main()
