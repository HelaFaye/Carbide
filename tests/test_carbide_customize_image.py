#!/usr/bin/env python3
"""Run Carbide's image layer hook against a fixture rootfs (no chroot, no network)."""
from pathlib import Path
import io
import os
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "image/carbide-customize-image.sh"
PAYLOAD = "tmp/overlay/mi50-downstream-payload-carbide-omnicortex-src.tar"


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, capture_output=True).stdout.strip()


def omnicortex_archive(temp: Path, version: str | None = None) -> tuple[Path, str]:
    repo = temp / "omnicortex"
    (repo / "scripts").mkdir(parents=True)
    if version is not None:
        (repo / "VERSION").write_text(version + "\n")
    (repo / "scripts/install_product.py").write_text("print('installer')\n")
    (repo / "requirements-core.txt").write_text("")
    (repo / "README.md").write_text("OmniCortex fixture\n")
    git("init", "-q", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", "-A", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "fixture", cwd=repo)
    commit = git("rev-parse", "HEAD", cwd=repo)
    out = temp / "oc.tar"
    git("archive", "--format=tar", "-o", str(out), commit, cwd=repo)
    return out, commit


def run_hook(rootfs: Path):
    env = dict(os.environ, CARBIDE_ROOTFS=str(rootfs), CARBIDE_APT_GET="true", CARBIDE_OC_IMPORT_CHECK="json")
    return subprocess.run(["bash", str(HOOK), "resolute", "rockchip64", "orangepi5-plus", "yes"],
                          env=env, text=True, capture_output=True)


class CarbideImageLayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.temp = Path(self.tmp.name)
        self.rootfs = self.temp / "rootfs"
        (self.rootfs / "tmp/overlay").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, data: bytes):
        (self.rootfs / PAYLOAD).write_bytes(data)

    def test_installs_pinned_omnicortex_environment_and_setup_command(self):
        archive, commit = omnicortex_archive(self.temp)
        self.stage(archive.read_bytes())
        result = run_hook(self.rootfs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        oc = self.rootfs / "opt/carbide/omnicortex"
        self.assertTrue((oc / "scripts/install_product.py").is_file())
        self.assertEqual((oc / ".carbide-omnicortex-commit").read_text().strip(), commit)
        self.assertTrue((self.rootfs / "opt/carbide/venv-omnicortex/bin/python").exists())
        setup = self.rootfs / "usr/local/bin/omnicortex-setup"
        self.assertTrue(os.access(setup, os.X_OK))
        self.assertEqual(subprocess.run(["bash", "-n", str(setup)]).returncode, 0)
        self.assertIn("scripts/install_product.py", setup.read_text())
        self.assertIn(commit, result.stdout)

    def test_records_and_shows_the_omnicortex_version(self):
        archive, commit = omnicortex_archive(self.temp, "0.1.2")
        self.stage(archive.read_bytes())
        result = run_hook(self.rootfs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"Installed OmniCortex 0.1.2 ({commit})", result.stdout)
        setup = self.rootfs / "usr/local/bin/omnicortex-setup"
        # The wrapper reads the image's fixed /opt path; run a copy pointed at the fixture tree.
        text = setup.read_text().replace("src=/opt/carbide/omnicortex", f"src={self.rootfs}/opt/carbide/omnicortex")
        local = self.temp / "omnicortex-setup"
        local.write_text(text)
        shown = subprocess.run(["bash", str(local), "--version"], text=True, capture_output=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(shown.stdout.strip(), f"OmniCortex 0.1.2 (commit {commit})")

    def test_refuses_a_malformed_version(self):
        archive, _ = omnicortex_archive(self.temp, "latest")
        self.stage(archive.read_bytes())
        result = run_hook(self.rootfs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("VERSION is not X.Y.Z", result.stderr)

    def test_refuses_a_missing_payload(self):
        result = run_hook(self.rootfs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload is missing", result.stderr)

    def test_refuses_a_tar_that_is_not_a_git_archive(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            info = tarfile.TarInfo("scripts/install_product.py")
            info.size = 0
            tar.addfile(info, io.BytesIO(b""))
        self.stage(buf.getvalue())
        result = run_hook(self.rootfs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a git archive", result.stderr)

    def test_refuses_path_traversal(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT,
                          pax_headers={"comment": "a" * 40}) as tar:
            info = tarfile.TarInfo("../escape")
            info.size = 0
            tar.addfile(info, io.BytesIO(b""))
        self.stage(buf.getvalue())
        result = run_hook(self.rootfs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsafe path", result.stderr)
        self.assertFalse((self.rootfs / "opt/carbide/escape").exists())

    def test_refuses_to_overlay_an_existing_install(self):
        archive, _ = omnicortex_archive(self.temp)
        self.stage(archive.read_bytes())
        (self.rootfs / "opt/carbide/omnicortex").mkdir(parents=True)
        result = run_hook(self.rootfs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)


if __name__ == "__main__":
    unittest.main()
