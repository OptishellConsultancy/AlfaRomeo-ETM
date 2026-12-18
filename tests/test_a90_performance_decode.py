import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class PerformanceDecodeTest(unittest.TestCase):
    def test_response_validation(self):
        source = r'''
#include <assert.h>
#include "a90_performance_decode.h"
int main(void) {
    uint8_t oil[]={0x62,0x13,0x02,0,105};
    uint8_t boost[]={0x62,0x19,0x5a,0x09,0xc4};
    uint8_t battery[]={0x62,0x10,0x04,0,137};
    A90PerformanceValue v=a90_performance_decode(0x1302,oil,5);
    assert(v.valid && v.value==105);
    v=a90_performance_decode(0x195a,boost,5);
    assert(v.valid && v.value==2500);
    v=a90_performance_decode(0x1004,battery,5);
    assert(v.valid && v.value==137);
    for(size_t n=0;n<5;n++) assert(!a90_performance_decode(0x1302,oil,n).valid);
    assert(!a90_performance_decode(0x1302,oil,6).valid);
    assert(!a90_performance_decode(0x1302,0,5).valid);
    assert(!a90_performance_decode(0x195a,oil,5).valid);
    oil[0]=0x7f;
    assert(!a90_performance_decode(0x1302,oil,5).valid);
    oil[0]=0x62; oil[1]=0xff; oil[2]=0xff;
    assert(!a90_performance_decode(0xffff,oil,5).valid);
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
