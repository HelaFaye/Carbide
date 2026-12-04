#!/usr/bin/env python3
"""Exercise the Carbide image adapter against temporary Git submodules."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "image/build-platform-base.sh"


def run(args, *, cwd=None, env=None, check=True):
    result = subprocess.run(
        args, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if check and result.returncode:
        raise AssertionError(f"command failed: {args}\n{result.stdout}")
    return result


def init_repo(path: Path):
    path.mkdir(parents=True)
    run(["git", "init", "-q", str(path)])
    run(["git", "-C", str(path), "config", "user.name", "Carbide test"])
    run(["git", "-C", str(path), "config", "user.email", "test@example.invalid"])
    (path / "README").write_text("fixture\n")
    run(["git", "-C", str(path), "add", "README"])
    run(["git", "-C", str(path), "commit", "-qm", "fixture"])


class ImageEntrypointTests(unittest.TestCase):
    def test_forwards_arguments_to_pinned_builder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "carbide"
            platform = root / "platform/mi50-arm"
            init_repo(root)
            init_repo(platform)
            builder = platform / "scripts/run-mi50-resolute-image-local.sh"
            builder.parent.mkdir(parents=True)
            builder.write_text(
                '#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$CARBIDE_TEST_ARGS"\n'
            )
            builder.chmod(0o755)
            run(["git", "-C", str(platform), "add", "scripts/run-mi50-resolute-image-local.sh"])
            run(["git", "-C", str(platform), "commit", "-qm", "add stub builder"])
            adapter = root / "image/build-platform-base.sh"
            adapter.parent.mkdir(parents=True)
            adapter.write_bytes(ADAPTER.read_bytes())
            result_file = Path(tmp) / "args.txt"
            env = os.environ.copy()
            env["CARBIDE_TEST_ARGS"] = str(result_file)
            run(["bash", str(adapter), "all", "--check-only"], cwd=root, env=env)
            self.assertEqual(result_file.read_text().splitlines(), ["all", "--check-only"])

    def test_fails_closed_when_builder_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "carbide"
            platform = root / "platform/mi50-arm"
            init_repo(root)
            init_repo(platform)
            adapter = root / "image/build-platform-base.sh"
            adapter.parent.mkdir(parents=True)
            adapter.write_bytes(ADAPTER.read_bytes())
            result = run(["bash", str(adapter), "all", "--check-only"], cwd=root, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not yet contain the reviewed local image builder", result.stdout)


if __name__ == "__main__":
    unittest.main()
