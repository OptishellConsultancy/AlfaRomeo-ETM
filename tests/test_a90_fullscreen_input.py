import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class FullscreenInputTest(unittest.TestCase):
    def test_inverse_transform_and_admission(self):
        source = r'''
#include <assert.h>
#include "a90_fullscreen_input.h"
int main(void) {
    A90IlmEvents e={0};
    uint32_t x=99,y=99;
    assert(!a90_fullscreen_coded_pixel(&e,1,1,0,0,&x,&y));
    assert(x==99 && y==99);
    e.lifetime=e.session.generation=1;
    e.session.selection=2;
    e.session.active=e.session.saved=e.session.wide=1;
    for (uint32_t j=0;j<480;j++)
        for (uint32_t i=0;i<1280;i++) {
            assert(a90_fullscreen_coded_pixel(&e,1,2,i,j,&x,&y));
            assert(x==i && y==j+120);
        }
    assert(!a90_fullscreen_coded_pixel(&e,1,2,1280,0,&x,&y));
    assert(!a90_fullscreen_coded_pixel(&e,1,2,0,480,&x,&y));
    assert(!a90_fullscreen_coded_pixel(&e,2,2,0,0,&x,&y));
    assert(!a90_fullscreen_coded_pixel(&e,1,1,0,0,&x,&y));
    assert(!a90_fullscreen_coded_pixel(&e,1,2,0,0,&x,&x));
    assert(!a90_fullscreen_coded_pixel(&e,1,2,0,0,0,&y));
    e.closing=1;
    assert(!a90_fullscreen_coded_pixel(&e,1,2,0,0,&x,&y));
    e.closing=0; e.session.wide=0;
    assert(!a90_fullscreen_coded_pixel(&e,1,2,0,0,&x,&y));
    assert(x==1279 && y==599);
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
