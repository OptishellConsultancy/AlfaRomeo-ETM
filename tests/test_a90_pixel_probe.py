import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class PixelProbeTest(unittest.TestCase):
    def test_rgb_surface(self):
        source = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "a90_pixel_probe.h"
int main(void) {
    const size_t stride=3848, length=stride*720;
    uint8_t *p=calloc(1,length), *q=calloc(1,length);
    assert(p && q);
    for (unsigned y=0;y<720;y++)
        for (unsigned x=0;x<1280;x++)
            for (unsigned c=0;c<3;c++)
                p[y*stride+x*3+c]=a90_probe_channel(x,y,c);
    assert(a90_probe_verify_rgb24(p,length,stride,1280,720));
    assert(!a90_probe_verify_rgb24(p,length,stride,1280,480));
    assert(!a90_probe_verify_rgb24(p,719*stride+3839,stride,1280,720));
    assert(!a90_probe_verify_rgb24(p,length,3839,1280,720));
    assert(!a90_probe_verify_rgb24(NULL,length,stride,1280,720));
    p[0]^=1;
    assert(!a90_probe_verify_rgb24(p,length,stride,1280,720));
    p[0]^=1;
    for (unsigned y=0;y<720;y++)
        memcpy(q+y*stride,p+(120+y*480/720)*stride,3840);
    assert(!a90_probe_verify_rgb24(q,length,stride,1280,720));
    free(q); free(p);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "tools/native"), str(src),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
