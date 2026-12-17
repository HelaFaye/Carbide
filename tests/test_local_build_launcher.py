#!/usr/bin/env python3
"""Exercise the separate-clone local build launcher without host Docker."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "scripts/build-local.sh"


def run(args, *, cwd=None, env=None, check=True):
    result = subprocess.run(
        args, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if check and result.returncode:
        raise AssertionError(f"command failed: {args}\n{result.stdout}")
    return result


def git(path, *args):
    return run(["git", "-C", str(path), *args]).stdout.strip()


def init_repo(path: Path, files: dict[str, str]):
    path.mkdir(parents=True)
    run(["git", "init", "-q", str(path)])
    git(path, "config", "user.name", "Carbide local test")
    git(path, "config", "user.email", "test@example.invalid")
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    git(path, "add", "-A")
    git(path, "commit", "-qm", "fixture")
    return git(path, "rev-parse", "HEAD")


def fixture_repos(tmp: Path):
    mi50 = tmp / "mi50-arm"
    omni = tmp / "OmniCortex"
    carbide = tmp / "Carbide"
    mi50_sha = init_repo(mi50, {
        ".gitignore": "/build/\n",
        "scripts/run-mi50-resolute-image-local.sh": "#!/usr/bin/env bash\nexit 0\n",
    })
    omni_sha = init_repo(omni, {".gitignore": "/build/\n", "README.md": "fixture\n"})
    init_repo(carbide, {
        "image/build-platform-base.sh": "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" >> \"$CARBIDE_ADAPTER_LOG\"\n",
        "scripts/build-local.sh": LAUNCHER.read_text(),
        "scripts/inspect-containerd-root.py": "#!/usr/bin/env python3\nimport os\nprint('123\\t' + os.environ['TEST_CONTAINERD_ROOT'])\n",
    })
    git(carbide, "update-index", "--add", "--cacheinfo", f"160000,{mi50_sha},platform/mi50-arm")
    git(carbide, "update-index", "--add", "--cacheinfo", f"160000,{omni_sha},workbench/omnicortex")
    git(carbide, "commit", "-qm", "pin source fixtures")
    return carbide, mi50, omni


class LocalBuildLauncherTests(unittest.TestCase):
    def test_separate_clones_and_independent_build_directories(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide-source", str(carbide),
                "--mi50-source", str(mi50),
                "--omnicortex-source", str(omni), "status",
            ])
            self.assertIn("Verified source clones", result.stdout)
            for path in (carbide / "build", mi50 / "build", omni / "build"):
                self.assertTrue(path.is_dir())
            self.assertIn("/build/", (carbide / ".git/info/exclude").read_text())
            self.assertEqual(git(carbide, "status", "--porcelain", "--ignore-submodules=all"), "")
            self.assertEqual(git(mi50, "status", "--porcelain", "--ignore-submodules=all"), "")
            self.assertEqual(git(omni, "status", "--porcelain", "--ignore-submodules=all"), "")

    def test_rejects_a_mi50_checkout_that_does_not_match_the_gitlink(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            (mi50 / "README.md").write_text("advanced\n")
            git(mi50, "add", "-A")
            git(mi50, "commit", "-qm", "advance MI50 fixture")
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "status",
            ], check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not match Carbide gitlink", result.stdout)

    def test_refuses_dirty_component_checkout(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            (omni / "local-change.txt").write_text("preserve me\n")
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "status",
            ], check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("OmniCortex has source changes", result.stdout)
            self.assertEqual((omni / "local-change.txt").read_text(), "preserve me\n")

    def test_missing_containerd_root_does_not_invoke_switcher(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            docker = bin_dir / "docker"
            docker.write_text("#!/usr/bin/env bash\nexit 0\n")
            docker.chmod(0o755)
            switch_marker = tmp / "docker-armbian-called"
            switcher = bin_dir / "docker-armbian"
            switcher.write_text(f"#!/usr/bin/env bash\nprintf called > '{switch_marker}'\n")
            switcher.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            missing = tmp / "missing-containerd-root"
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni),
                "--containerd-root", str(missing),
                "--switch-docker-armbian", "status",
            ], env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Containerd root directory does not exist", result.stdout)
            self.assertFalse(switch_marker.exists())

    def test_containerd_root_switch_is_explicit_and_verified(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            containerd_root = tmp / "docker-root"
            docker_root = tmp / "docker-data"
            containerd_root.mkdir()
            docker_root.mkdir()
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            docker = bin_dir / "docker"
            docker.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' '{docker_root}'\n")
            docker.chmod(0o755)
            (bin_dir / "containerd").write_text("#!/usr/bin/env bash\nexit 0\n")
            (bin_dir / "containerd").chmod(0o755)
            switch_marker = tmp / "docker-armbian-called"
            switcher = bin_dir / "docker-armbian"
            switcher.write_text(f"#!/usr/bin/env bash\nprintf called > '{switch_marker}'\n")
            switcher.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            env["TEST_CONTAINERD_ROOT"] = str(containerd_root.resolve())
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni),
                "--containerd-root", str(containerd_root),
                "--switch-docker-armbian", "status",
            ], env=env)
            self.assertIn("verified active", result.stdout)
            self.assertTrue(switch_marker.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
