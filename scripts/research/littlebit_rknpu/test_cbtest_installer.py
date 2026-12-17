import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class CbtestInstallerIntegrationTest(unittest.TestCase):
    def make_checkout(self, root: Path) -> tuple[Path, Path]:
        checkout = root / "Carbide checkout with spaces"
        scripts = checkout / "scripts/research/littlebit_rknpu"
        scripts.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        source_dir = Path(__file__).resolve().parent
        for name in ("install-cbtest.sh", "cbtest"):
            target = scripts / name
            target.write_bytes((source_dir / name).read_bytes())
            target.chmod(0o755)
        runner = scripts / "run_hardware_qualification.py"
        runner.write_text(
            "import sys\\nprint('runner-called', *sys.argv[1:])\\nsys.exit(17)\\n",
            encoding="utf-8",
        )
        demo = root / "Rockchip demo with spaces"
        (demo / "lib").mkdir(parents=True)
        executable = demo / "rknn_matmul_api_demo"
        executable.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
        executable.chmod(0o755)
        return checkout, demo

    def test_install_and_launch_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkout, demo = self.make_checkout(root)
            home = root / "home"
            config = root / "config"
            env = os.environ.copy()
            env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(config)})
            installer = checkout / "scripts/research/littlebit_rknpu/install-cbtest.sh"
            subprocess.run(["bash", str(installer), str(demo)], env=env, check=True,
                           capture_output=True, text=True)
            command = home / ".local/bin/cbtest"
            self.assertTrue(command.is_file())
            self.assertTrue(os.access(command, os.X_OK))
            config_text = (config / "carbide/hwtest.conf").read_text()
            self.assertIn(f"repo_root={checkout}", config_text)
            self.assertIn(f"rknn_demo_dir={demo}", config_text)
            elsewhere = root / "unrelated working directory"
            elsewhere.mkdir()
            result = subprocess.run([str(command), "--sampler-seconds", "1"],
                                    cwd=elsewhere, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 17)
            self.assertIn("runner-called --rknn-demo-dir", result.stdout)
            self.assertIn(str(demo), result.stdout)

    def test_refuses_to_overwrite_unrelated_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkout, demo = self.make_checkout(root)
            home = root / "home"
            target = home / ".local/bin/cbtest"
            target.parent.mkdir(parents=True)
            target.write_text("#!/bin/sh\\necho unrelated\\n", encoding="utf-8")
            env = os.environ.copy()
            env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(root / "config")})
            installer = checkout / "scripts/research/littlebit_rknpu/install-cbtest.sh"
            result = subprocess.run(["bash", str(installer), str(demo)], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("refusing to replace unrelated command", result.stderr)
            self.assertIn("unrelated", target.read_text())


if __name__ == "__main__":
    unittest.main()
