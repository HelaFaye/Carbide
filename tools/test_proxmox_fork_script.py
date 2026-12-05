#!/usr/bin/env python3
"""Safety tests for the Proxmox source-fork helper."""

from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "fork-proxmox-sources.sh"


FAKE_GH = r"""#!/usr/bin/env bash
case "$1 $2" in
  "auth status")
    exit 0
    ;;
  "api user")
    printf '%s\n' "${GH_USER:-HelaFaye}"
    exit 0
    ;;
  "repo view")
    name="${3##*/}"
    [[ "${GH_EXISTING:-}" == "$name" ]]
    exit $?
    ;;
  "api repos/"*)
    name="${2##*/}"
    if [[ "${GH_BAD_PARENT:-}" == "$name" ]]; then
      printf 'someone-else/%s\n' "$name"
    else
      printf 'proxmox/%s\n' "$name"
    fi
    exit 0
    ;;
  "repo fork")
    printf '%s\n' "$*" >> "$GH_FORK_LOG"
    exit 0
    ;;
esac
printf 'unexpected gh invocation: %s\n' "$*" >&2
exit 99
"""


class ForkHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.root / "fork-calls.log"
        self.env = os.environ.copy()
        self.env["PATH"] = f"{self.bin}:/usr/bin:/bin"
        self.env["GH_FORK_LOG"] = str(self.log)

    def run_script(self, *args):
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), *args],
            cwd=ROOT,
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )

    def fork_calls(self):
        if not self.log.exists():
            return []
        return self.log.read_text().splitlines()

    def test_shell_syntax_is_valid(self):
        result = subprocess.run(
            ["/bin/bash", "-n", str(SCRIPT)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_default_is_dry_run_and_does_not_need_gh_auth(self):
        self.env["PATH"] = "/usr/bin:/bin"
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("33 initial source forks", result.stdout)
        self.assertIn("No GitHub changes will be made", result.stdout)
        self.assertEqual(self.fork_calls(), [])

    def test_apply_creates_forks_without_cloning_and_checks_owner(self):
        result = self.run_script("--apply")
        self.assertEqual(result.returncode, 0, result.stdout)
        calls = self.fork_calls()
        self.assertEqual(len(calls), 33)
        self.assertTrue(all("--clone=false --default-branch-only" in call for call in calls))
        self.assertIn("created=33 existing=0 failures=0", result.stdout)

    def test_existing_direct_fork_is_skipped(self):
        self.env["GH_EXISTING"] = "pve-manager"
        result = self.run_script("--apply")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.fork_calls()), 32)
        self.assertIn("EXISTS: HelaFaye/pve-manager", result.stdout)
        self.assertIn("created=32 existing=1 failures=0", result.stdout)

    def test_wrong_authenticated_owner_fails_before_forking(self):
        self.env["GH_USER"] = "someone-else"
        result = self.run_script("--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected HelaFaye", result.stdout)
        self.assertEqual(self.fork_calls(), [])

    def test_unrelated_repository_name_collision_is_not_overwritten(self):
        self.env["GH_EXISTING"] = "pve-manager"
        self.env["GH_BAD_PARENT"] = "pve-manager"
        result = self.run_script("--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists but is not a direct fork", result.stdout)
        self.assertEqual(len(self.fork_calls()), 32)
        self.assertFalse(any("pve-manager" in call for call in self.fork_calls()))


if __name__ == "__main__":
    unittest.main()
