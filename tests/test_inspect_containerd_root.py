#!/usr/bin/env python3
"""Test containerd-root discovery against synthetic /proc command lines."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INSPECTOR = ROOT / "scripts/inspect-containerd-root.py"


def process(proc: Path, pid: int, *argv: str):
    target = proc / str(pid)
    target.mkdir(parents=True)
    (target / "cmdline").write_bytes(b"\0".join(item.encode() for item in argv) + b"\0")


class ContainerdRootTests(unittest.TestCase):
    def test_matches_dockerd_socket_and_cli_root(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            proc = tmp / "proc"
            proc.mkdir()
            root = tmp / "external-containerd"
            process(proc, 100, "/usr/bin/dockerd", "--containerd=/run/docker/containerd.sock")
            process(proc, 101, "/usr/bin/containerd", "--address=/run/docker/containerd.sock", f"--root={root}")
            result = subprocess.run(
                ["python3", str(INSPECTOR), "--proc-root", str(proc)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(result.stdout.strip(), f"101\t{root.resolve()}")

    def test_reads_effective_config_root(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            proc = tmp / "proc"
            proc.mkdir()
            config = tmp / "containerd.toml"
            config.write_text("version = 2\n")
            binary = tmp / "containerd"
            binary.write_text("#!/usr/bin/env bash\nprintf 'root = \\\"%s\\\"\\n' \"$TEST_ROOT\"\n")
            binary.chmod(0o755)
            process(proc, 200, "/usr/bin/dockerd")
            process(proc, 201, "/usr/bin/containerd", "--config", str(config))
            env = os.environ.copy()
            env["TEST_ROOT"] = str(tmp / "configured-root")
            result = subprocess.run(
                ["python3", str(INSPECTOR), "--proc-root", str(proc), "--containerd-bin", str(binary)],
                env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn(str(tmp / "configured-root"), result.stdout)

    def test_rejects_unmatched_containerd_socket(self):
        with tempfile.TemporaryDirectory() as raw:
            proc = Path(raw) / "proc"
            proc.mkdir()
            process(proc, 300, "/usr/bin/dockerd", "--containerd=/run/docker/a.sock")
            process(proc, 301, "/usr/bin/containerd", "--address=/run/docker/b.sock", "--root=/var/lib/containerd")
            result = subprocess.run(
                ["python3", str(INSPECTOR), "--proc-root", str(proc)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no containerd process matched", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
