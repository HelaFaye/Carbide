import os
from pathlib import Path
import tempfile
import unittest

from run_hardware_qualification import cached_compile, fd_targets, is_orange_pi_5_plus


class HardwareQualificationHelpersTest(unittest.TestCase):
    def test_orange_pi_5_plus_model_variants(self):
        self.assertTrue(is_orange_pi_5_plus("Xunlong Orange Pi 5 Plus", []))
        self.assertTrue(is_orange_pi_5_plus("", ["rockchip,rk3588", "xunlong,orangepi-5-plus"]))
        self.assertTrue(is_orange_pi_5_plus("", ["xunlong,orangepi,5-plus"]))
        self.assertFalse(is_orange_pi_5_plus("Orange Pi 5", ["rockchip,rk3588"]))

    def test_fd_targets_missing_process_is_empty(self):
        self.assertEqual(fd_targets(999999999), set())

    def test_cached_compile_reuses_matching_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.c"
            source.write_text("int main(void) { return 0; }\n")
            previous = os.environ.get("XDG_CACHE_HOME")
            os.environ["XDG_CACHE_HOME"] = str(root / "cache")
            try:
                command = ["cc", str(source), "-o", str(root / "program")]
                first, binary, hit = cached_compile(command, os.environ.copy(), root / "first.log",
                                                     30, "test-program", [source])
                self.assertEqual(first, 0, (root / 'first.log').read_text())
                self.assertFalse(hit)
                self.assertTrue(binary.is_file())
                second, same_binary, hit_again = cached_compile(
                    command, os.environ.copy(), root / "second.log", 30,
                    "test-program", [source])
                self.assertEqual(second, 0)
                self.assertTrue(hit_again)
                self.assertEqual(binary, same_binary)
            finally:
                if previous is None:
                    os.environ.pop("XDG_CACHE_HOME", None)
                else:
                    os.environ["XDG_CACHE_HOME"] = previous


if __name__ == "__main__":
    unittest.main()
