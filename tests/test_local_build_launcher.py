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
        "image/build-platform-base.sh": (
            "#!/usr/bin/env bash\n"
            "repo_root=$(git rev-parse --show-toplevel 2>/dev/null) || exit 91\n"
            "[ \"$PWD\" = \"$repo_root\" ] || { echo 'adapter must run at Carbide root' >&2; exit 92; }\n"
            "printf '%s\\n' \"$@\" >> \"$CARBIDE_ADAPTER_LOG\"\n"
            "if [ -n \"$CARBIDE_TEST_EVENTS\" ]; then "
            "printf 'adapter %s\\n' \"$*\" >> \"$CARBIDE_TEST_EVENTS\"; fi\n"
        ),
        "scripts/test-next-build.sh": (
            "#!/usr/bin/env bash\n"
            "printf 'test-gate\n' >> \"$CARBIDE_TEST_EVENTS\"\nprintf 'test-gate\n'\n"
            "printf 'args %s\\n' \"$*\" >> \"$CARBIDE_TEST_EVENTS\"\n"
            "exit \"${CARBIDE_TEST_GATE_EXIT:-0}\"\n"
        ),
        "scripts/build-local.sh": LAUNCHER.read_text(),
        "scripts/inspect-containerd-root.py": (
            "#!/usr/bin/env python3\n"
            "import os\n"
            "print('123\\t' + os.environ['TEST_CONTAINERD_ROOT'])\n"
        ),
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
            # The daemon-owned root may not be searchable by the build user.
            containerd_root.chmod(0)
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
            # docker-armbian requires root: the launcher must call it through
            # non-interactive sudo.
            sudo_log = tmp / "sudo-calls"
            sudo = bin_dir / "sudo"
            sudo.write_text(
                "#!/usr/bin/env bash\n"
                f"printf '%s\\n' \"$*\" >> '{sudo_log}'\n"
                '[ "$1" = -n ] || exit 1\n'
                "shift\n"
                'exec "$@"\n'
            )
            sudo.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            env["TEST_CONTAINERD_ROOT"] = str(containerd_root.resolve())
            try:
                result = run([
                    "bash", str(carbide / "scripts/build-local.sh"),
                    "--carbide", str(carbide), "--mi50", str(mi50),
                    "--omnicortex", str(omni),
                    "--containerd-root", str(containerd_root),
                    "--switch-docker-armbian", "status",
                ], env=env)
            finally:
                containerd_root.chmod(0o700)
            self.assertIn("verified active", result.stdout)
            self.assertTrue(switch_marker.exists())
            self.assertIn("-n docker-armbian", sudo_log.read_text())

    def test_test_mode_runs_the_pinned_source_gate_without_building(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            events = tmp / "events.log"
            env = os.environ.copy()
            env["CARBIDE_TEST_EVENTS"] = str(events)
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "test",
            ], env=env)
            self.assertIn("Required pinned-source tests passed", result.stdout)
            recorded = events.read_text().splitlines()
            self.assertEqual(recorded[0], "test-gate")
            self.assertTrue(any(line.startswith("args --carbide-source") for line in recorded))
            self.assertFalse(any(line.startswith("adapter ") for line in recorded))

    def test_image_mode_runs_test_gate_after_preflight_before_assembly(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            events = tmp / "events.log"
            manifest = mi50 / "build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest"
            manifest.parent.mkdir(parents=True)
            mi50_sha = git(mi50, "rev-parse", "HEAD")
            manifest.write_text(
                "ROCM_VER=6.3.3\n"
                "ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a\n"
                f"MI50_REPO_SHA={mi50_sha}\n"
                f"PREFIX_INPUTS_SHA={'a' * 64}\n"
            )
            env = os.environ.copy()
            env["CARBIDE_TEST_EVENTS"] = str(events)
            env["CARBIDE_ADAPTER_LOG"] = str(tmp / "adapter.log")
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "image",
            ], env=env)
            self.assertIn("Pre-build test report", result.stdout)
            recorded = events.read_text().splitlines()
            self.assertTrue(recorded[0].startswith("adapter --platform-source "))
            self.assertIn(" image --check-only", recorded[0])
            self.assertEqual(recorded[1], "test-gate")
            self.assertTrue(recorded[-1].startswith("adapter --platform-source "))
            self.assertIn(" image --no-publish", recorded[-1])
            self.assertLess(recorded.index("test-gate"), len(recorded) - 1)


    def test_sources_have_no_machine_specific_default(self):
        script = (ROOT / "scripts/build-local.sh").read_text() if "ROOT" in globals() else \
            (Path(__file__).resolve().parents[1] / "scripts/build-local.sh").read_text()
        self.assertNotIn("/run/media/", script)
        with tempfile.TemporaryDirectory() as raw:
            env = {k: v for k, v in os.environ.items()
                   if k not in ("CARBIDE_VOLUME", "CARBIDE_SOURCE_DIR", "MI50_SOURCE_DIR", "OMNICORTEX_SOURCE_DIR")}
            result = subprocess.run(["bash", str(Path(__file__).resolve().parents[1] / "scripts/build-local.sh"), "status"],
                                    env=env, cwd=raw, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Name the source clones", result.stdout + result.stderr)

    def test_prefix_armbian_ref_check_follows_the_pinned_core(self):
        for ref, ok in (("3342199060c4d79079e2bca39b31ef089697429a", True),
                        ("db15c9ea657a9723dfb62d0c862d17a33987d12a", True),
                        ("2" * 40, False)):
            with self.subTest(ref=ref), tempfile.TemporaryDirectory() as raw:
                tmp = Path(raw)
                carbide, mi50, omni = fixture_repos(tmp)
                manifest = mi50 / "build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest"
                manifest.parent.mkdir(parents=True)
                manifest.write_text(
                    "ROCM_VER=6.3.3\n"
                    f"ARMBIAN_REF={ref}\n"
                    f"MI50_REPO_SHA={git(mi50, 'rev-parse', 'HEAD')}\n"
                    f"PREFIX_INPUTS_SHA={'a' * 64}\n"
                )
                env = os.environ.copy()
                env.pop("MI50_ARMBIAN_REF", None)
                env["CARBIDE_TEST_EVENTS"] = str(tmp / "events.log")
                env["CARBIDE_ADAPTER_LOG"] = str(tmp / "adapter.log")
                result = subprocess.run([
                    "bash", str(carbide / "scripts/build-local.sh"),
                    "--carbide", str(carbide), "--mi50", str(mi50),
                    "--omnicortex", str(omni), "image",
                ], env=env, text=True, capture_output=True)
                if ok:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("ROCm prefix Armbian ref mismatch", result.stdout + result.stderr)

    def test_failed_test_gate_blocks_image_assembly_and_retains_report(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            events = tmp / "events.log"
            adapter_log = tmp / "adapter.log"
            manifest = mi50 / "build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest"
            manifest.parent.mkdir(parents=True)
            mi50_sha = git(mi50, "rev-parse", "HEAD")
            manifest.write_text(
                "ROCM_VER=6.3.3\n"
                "ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a\n"
                f"MI50_REPO_SHA={mi50_sha}\n"
                f"PREFIX_INPUTS_SHA={'a' * 64}\n"
            )
            env = os.environ.copy()
            env["CARBIDE_TEST_EVENTS"] = str(events)
            env["CARBIDE_ADAPTER_LOG"] = str(adapter_log)
            env["CARBIDE_TEST_GATE_EXIT"] = "17"
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "image",
            ], env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Pre-build tests failed", result.stdout)
            calls = adapter_log.read_text().splitlines()
            self.assertEqual(calls, ["--platform-source", str(mi50), "image", "--check-only"])
            recorded = events.read_text().splitlines()
            self.assertTrue(recorded[0].startswith("adapter --platform-source "))
            self.assertIn(" image --check-only", recorded[0])
            self.assertEqual(recorded[1], "test-gate")
            self.assertEqual(sum(line.startswith("adapter ") for line in recorded), 1)
            reports = list((carbide / "build/test-reports").glob("next-build-*.log"))
            self.assertEqual(len(reports), 1)
            self.assertIn("test-gate", reports[0].read_text())


    def test_build_mode_runs_test_gate_before_patch_and_image(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            carbide, mi50, omni = fixture_repos(tmp)
            events = tmp / "events.log"
            adapter_log = tmp / "adapter.log"
            manifest = mi50 / "build/ArmbianOPi5P/build/cache/mi50-arm64-cross/.mi50-ci-prefix-manifest"
            manifest.parent.mkdir(parents=True)
            mi50_sha = git(mi50, "rev-parse", "HEAD")
            manifest.write_text(
                "ROCM_VER=6.3.3\n"
                "ARMBIAN_REF=db15c9ea657a9723dfb62d0c862d17a33987d12a\n"
                f"MI50_REPO_SHA={mi50_sha}\n"
                f"PREFIX_INPUTS_SHA={'a' * 64}\n"
            )
            env = os.environ.copy()
            env["CARBIDE_TEST_EVENTS"] = str(events)
            env["CARBIDE_ADAPTER_LOG"] = str(adapter_log)
            result = run([
                "bash", str(carbide / "scripts/build-local.sh"),
                "--carbide", str(carbide), "--mi50", str(mi50),
                "--omnicortex", str(omni), "build",
            ], env=env)
            self.assertIn("Pre-build test report", result.stdout)
            recorded = events.read_text().splitlines()
            self.assertIn(" patch --check-only", recorded[0])
            self.assertIn(" image --check-only", recorded[1])
            self.assertEqual(recorded[2], "test-gate")
            self.assertTrue(any(line.endswith(" patch") for line in recorded[3:]))
            self.assertTrue(recorded[-1].endswith(" image --no-publish"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
