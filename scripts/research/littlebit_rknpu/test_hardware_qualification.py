import unittest

from run_hardware_qualification import fd_targets, is_orange_pi_5_plus


class HardwareQualificationHelpersTest(unittest.TestCase):
    def test_orange_pi_5_plus_model_variants(self):
        self.assertTrue(is_orange_pi_5_plus("Xunlong Orange Pi 5 Plus", []))
        self.assertTrue(is_orange_pi_5_plus("", ["rockchip,rk3588", "xunlong,orangepi-5-plus"]))
        self.assertTrue(is_orange_pi_5_plus("", ["xunlong,orangepi,5-plus"]))
        self.assertFalse(is_orange_pi_5_plus("Orange Pi 5", ["rockchip,rk3588"]))

    def test_fd_targets_missing_process_is_empty(self):
        self.assertEqual(fd_targets(999999999), set())


if __name__ == "__main__":
    unittest.main()
