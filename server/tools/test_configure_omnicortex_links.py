import importlib.util
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).with_name("configure-omnicortex-links.py")
SPEC = importlib.util.spec_from_file_location("configure_omnicortex_links", MODULE)
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


class ConfigureLinksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cred = self.root / "gateway-token"
        self.outdir = self.root / "run"
        self.outdir.mkdir(mode=0o700)
        self.cred.write_text("a" * 43 + "\n")
        self.cred.chmod(0o600)
        self.out = self.outdir / "links.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_minimal_link_and_private_mode(self):
        MOD.write_links(self.cred, self.out)
        data = json.loads(self.out.read_text())
        self.assertEqual(len(data["links"]), 1)
        link = data["links"][0]
        self.assertEqual(link["name"], "Carbide")
        self.assertEqual(link["url"], "http://127.0.0.1:7869")
        self.assertEqual(link["token"], "a" * 43)
        self.assertEqual(link["fingerprint"], "")
        self.assertEqual(link["kind"], "openai")
        self.assertEqual(set(link), {"name", "url", "token", "fingerprint", "kind"})
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)

    def test_rejects_weak_or_publicly_readable_token(self):
        self.cred.write_text("short\n")
        self.cred.chmod(0o600)
        with self.assertRaises(ValueError):
            MOD.write_links(self.cred, self.out)
        self.cred.write_text("a" * 43 + "\n")
        self.cred.chmod(0o644)
        with self.assertRaises(ValueError):
            MOD.write_links(self.cred, self.out)

    def test_rejects_token_symlink(self):
        link = self.root / "token-link"
        link.symlink_to(self.cred)
        with self.assertRaises(ValueError):
            MOD.write_links(link, self.out)

    def test_rejects_world_writable_runtime_directory(self):
        os.chmod(self.outdir, 0o777)
        with self.assertRaises(ValueError):
            MOD.write_links(self.cred, self.out)

    def test_rejects_symlink_destination(self):
        real = self.outdir / "actual.json"
        real.write_text("{}")
        self.out.symlink_to(real)
        with self.assertRaises(ValueError):
            MOD.write_links(self.cred, self.out)

    def test_rewrites_token_without_printing_it(self):
        MOD.write_links(self.cred, self.out)
        self.cred.write_text("b" * 43 + "\n")
        self.cred.chmod(0o600)
        MOD.write_links(self.cred, self.out)
        self.assertEqual(json.loads(self.out.read_text())["links"][0]["token"], "b" * 43)


if __name__ == "__main__":
    unittest.main()
