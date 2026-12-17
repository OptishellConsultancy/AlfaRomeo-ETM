"""Run identical ILM transaction failure injection on host and emulated ARM."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "tools/native"


class IlmSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("gcc") or not shutil.which("qemu-arm"):
            raise unittest.SkipTest("requires GCC and QEMU ARM user-mode")
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.host = Path(temporary.name) / "host"
        cls.arm = Path(temporary.name) / "arm"
        flags = ["-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror", "-std=c11", "-I", str(NATIVE)]
        files = [str(NATIVE / name) for name in ("a90_ilm_session.c", "a90_ilm_geometry.c")]
        files.append(str(ROOT / "tests/a90_ilm_session_fixture.c"))
        subprocess.run(["gcc", *flags, *files, "-o", str(cls.host)], check=True)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "arm-linux-musleabihf",
                        "-mcpu=cortex_a9", "-static", *flags, *files, "-o", str(cls.arm)], check=True)

    def both(self, case):
        subprocess.run([str(self.host), case], check=True)
        subprocess.run(["qemu-arm", "-cpu", "cortex-a9", str(self.arm), case], check=True)

    def test_wide_repeat_fallback_and_termination(self):
        self.both("lifecycle")

    def test_stale_generations_and_unverified_buffers(self):
        self.both("stale")

    def test_every_setter_failure_restores_snapshot(self):
        self.both("setter")

    def test_getter_commit_and_readback_failures(self):
        self.both("readback")

    def test_failed_rollback_blocks_new_admission_until_verified(self):
        self.both("pending")


@unittest.skipUnless(os.getenv("A90_ILM_CONTROL"), "requires exact A90 libilmControl")
class ExactIlmBuildTests(unittest.TestCase):
    def test_exact_arm_build(self):
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run([sys.executable, "-m", "tools.native.build_a90_ilm_session",
                            os.environ["A90_ILM_CONTROL"],
                            str(Path(temporary) / "geometry.so")], check=True)
