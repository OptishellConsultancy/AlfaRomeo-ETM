"""Decoded-frame margin proof: identical assertions on host and emulated ARM."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "tools/native"

HARNESS = r"""
#include "a90_frame_margin.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>

#define W 1280u
#define H 720u
static unsigned char buf[(size_t)H * W * 4u + 256u];

/* Fill the whole buffer with `fill`; give rows [ctop,cbot] at least one
 * non-fill pixel. cbot < ctop leaves the active band entirely fill. */
static size_t build(unsigned bpp, size_t stride, unsigned char fill,
                    long ctop, long cbot)
{
    size_t row_bytes = (size_t)W * bpp;
    memset(buf, fill, sizeof(buf));
    for (long y = ctop; y <= cbot; ++y) {
        unsigned char *row = buf + (size_t)y * stride;
        row[0] = (unsigned char)(fill ^ 0xFFu);          /* guaranteed non-fill */
        for (size_t b = 1; b < row_bytes; ++b)
            row[b] = (unsigned char)(fill ^ ((b * 7u + (size_t)y * 13u) & 0xFFu));
    }
    return (size_t)(H - 1) * stride + row_bytes;
}

int main(void)
{
    size_t len;

    /* Valid frames: bpp 1 and 3, zero and non-zero fill, padded stride. */
    len = build(1, W, 0x00, 120, 599);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 1);

    len = build(3, W * 3u, 0x00, 120, 599);
    assert(a90_frame_margin_verify(buf, len, W * 3u, W, H, 3) == 1);

    len = build(1, W, 0xAB, 120, 599);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 1);

    len = build(1, W + 64u, 0x00, 120, 599);
    assert(a90_frame_margin_verify(buf, len, W + 64u, W, H, 1) == 1);

    /* Wrong dimensions and bad bytes-per-pixel. */
    len = build(1, W, 0x00, 120, 599);
    assert(a90_frame_margin_verify(buf, len, W, 1024, H, 1) == 0);
    assert(a90_frame_margin_verify(buf, len, W, W, 480, 1) == 0);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 0) == 0);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 5) == 0);
    assert(a90_frame_margin_verify(NULL, len, W, W, H, 1) == 0);

    /* Stride below the row and a buffer one byte too short. */
    assert(a90_frame_margin_verify(buf, len, W - 1u, W, H, 1) == 0);
    assert(a90_frame_margin_verify(buf, len - 1u, W, W, H, 1) == 0);

    /* The old span calculation wrapped for this stride on host and ARM. */
    assert(a90_frame_margin_verify(buf, len, SIZE_MAX / (H - 1) + 1, W, H, 1) == 0);

    /* A single non-fill pixel in either margin fails the proof. */
    len = build(1, W, 0x00, 120, 599);
    buf[50u * W] = 0xFF;
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);
    len = build(1, W, 0x00, 120, 599);
    buf[650u * W] = 0xFF;
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);

    /* No content anywhere: the active edge rows have nothing to prove 120. */
    len = build(1, W, 0x00, 1, 0);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);

    /* Content confined to an inner band: rows 120 and 599 are fill -> reject,
       so the proof pins the margin to exactly 120. */
    len = build(1, W, 0x00, 200, 400);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);

    /* Margin of 119 (content touches row 119) is rejected as a dirty margin. */
    len = build(1, W, 0x00, 120, 599);
    buf[119u * W] = 0xFF;
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);

    /* Margin of 121 (content starts at row 121) leaves row 120 fill -> reject. */
    len = build(1, W, 0x00, 121, 599);
    assert(a90_frame_margin_verify(buf, len, W, W, H, 1) == 0);

    puts("OK");
    return 0;
}
"""


class FrameMarginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("gcc") or not shutil.which("qemu-arm"):
            raise unittest.SkipTest("requires GCC and QEMU ARM user-mode")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        d = Path(cls._tmp.name)
        (d / "h.c").write_text(HARNESS)
        flags = ["-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror", "-std=c11",
                 "-I", str(NATIVE)]
        files = [str(NATIVE / "a90_frame_margin.c"), str(d / "h.c")]
        cls.host = d / "host"
        cls.arm = d / "arm"
        subprocess.run(["gcc", *flags, *files, "-o", str(cls.host)], check=True)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target",
                        "arm-linux-musleabihf", "-mcpu=cortex_a9", "-static",
                        *flags, *files, "-o", str(cls.arm)], check=True)

    def test_margin_proof_host(self):
        subprocess.run([str(self.host)], check=True)

    def test_margin_proof_arm(self):
        subprocess.run(["qemu-arm", "-cpu", "cortex-a9", str(self.arm)], check=True)


if __name__ == "__main__":
    unittest.main()
