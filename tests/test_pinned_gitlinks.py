"""The submodule gitlinks are the pins; the README and licensing table must name the same commits.

Carbide PR #24 staged the checkout's submodule commit with `git add -A` and moved `platform/mi50-arm`
back to an old core, while the docs still named the intended pin. This catches that mismatch.
"""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "platform/mi50-arm": "HelaFaye/mi50-arm",
    "workbench/omnicortex": "HelaFaye/OmniCortex",
}


def gitlink(path: str) -> str:
    out = subprocess.run(["git", "ls-files", "-s", "--", path], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.split()
    if not out or out[0] != "160000":
        raise AssertionError(f"{path} is not a gitlink in the index: {out}")
    return out[1]


class PinnedGitlinkTests(unittest.TestCase):
    def test_readme_status_names_each_gitlink(self):
        readme = (ROOT / "README.md").read_text()
        for path in PINS:
            m = re.search(rf"`{re.escape(path)}` is at `([0-9a-f]{{40}})`", readme)
            self.assertIsNotNone(m, f"README has no '{path} is at <sha>' status line")
            self.assertEqual(m.group(1), gitlink(path), f"README pin for {path} differs from the gitlink")

    def test_licensing_table_names_each_gitlink(self):
        licensing = (ROOT / "docs/LICENSING.md").read_text()
        for path, repo in PINS.items():
            m = re.search(rf"\| `{re.escape(path)}` \| `{re.escape(repo)}@([0-9a-f]{{40}})`", licensing)
            self.assertIsNotNone(m, f"LICENSING.md has no row for {path}")
            self.assertEqual(m.group(1), gitlink(path), f"LICENSING.md pin for {path} differs from the gitlink")


if __name__ == "__main__":
    unittest.main()
