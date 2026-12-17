"""Compile and test the SDK-independent RKNN MatMul adapter contract."""
from __future__ import annotations
import subprocess
import tempfile
import unittest
from pathlib import Path

CPP=Path(__file__).resolve().parent/"cpp"
INCLUDE=CPP/"include"
HARNESS=CPP/"src"/"matmul_conformance.cpp"
MOCK=CPP/"src"/"mock_adapter.cpp"

class MatmulAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix="carbide-rknn-matmul-")
        build=Path(cls.temp.name);cls.exe=build/"matmul-conformance";cls.lib=build/"libcarbide-rknn-mock.so"
        common=["g++","-std=c++17","-O2","-Wall","-Wextra","-Werror","-pedantic","-I",str(INCLUDE)]
        commands = [
            common + [str(HARNESS), "-ldl", "-o", str(cls.exe)],
            common + ["-fPIC", "-shared", str(MOCK), "-o", str(cls.lib)],
        ]
        for command in commands:
            try:
                subprocess.run(command, check=True, text=True, capture_output=True)
            except subprocess.CalledProcessError as error:
                raise RuntimeError(
                    "C++ conformance harness build failed.\n"
                    f"Command: {' '.join(command)}\n"
                    f"stdout:\n{error.stdout}\n"
                    f"stderr:\n{error.stderr}"
                ) from error
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()
    def test_standalone_and_littlebit_two_stage_cpu_parity(self):
        result=subprocess.run([str(self.exe),"--adapter",str(self.lib)],check=True,text=True,capture_output=True)
        self.assertIn("HOST MOCK ONLY; not NPU evidence",result.stdout)
        self.assertIn("Standalone INT8xINT8->INT32",result.stdout)
        self.assertIn("LittleBit path M=4 input=128 rank=64 output=128",result.stdout)
        self.assertIn("relative RMS=",result.stdout)
        self.assertIn("PASS: adapter MatMul conformance",result.stdout)
    def test_require_rknn_rejects_host_mock(self):
        result=subprocess.run([str(self.exe),"--adapter",str(self.lib),"--require-rknn"],text=True,capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("--require-rknn rejects this adapter",result.stderr)

if __name__=="__main__": unittest.main()
