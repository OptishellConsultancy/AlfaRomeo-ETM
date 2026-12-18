import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class PerformanceSampleTest(unittest.TestCase):
    def test_freshness(self):
        source = r'''
#include <assert.h>
#include "a90_performance_sample.h"
int main(void) {
    A90PerformanceSample s={0};
    A90PerformanceValue v={105,1}, invalid={0,0};
    assert(!a90_performance_read(&s,0,100).valid);
    a90_performance_update(&s,v,1000);
    assert(a90_performance_read(&s,1000,100).value==105);
    assert(a90_performance_read(&s,1099,100).valid);
    assert(!a90_performance_read(&s,1100,100).valid);
    assert(!a90_performance_read(&s,999,100).valid);
    assert(!a90_performance_read(&s,1000,0).valid);
    assert(!a90_performance_read(0,1000,100).valid);
    a90_performance_update(&s,invalid,1001);
    assert(!a90_performance_read(&s,1001,100).valid);
    a90_performance_update(&s,v,2000);
    a90_performance_update(&s,v,1999);
    assert(!a90_performance_read(&s,2000,100).valid);
    a90_performance_update(&s,v,3000);
    a90_performance_clear(&s);
    assert(!a90_performance_read(&s,3000,100).valid);
    a90_performance_update(&s,v,UINT64_MAX-1);
    assert(a90_performance_read(&s,UINT64_MAX,2).valid);
    assert(!a90_performance_read(&s,0,2).valid);
    a90_performance_clear(0);
    a90_performance_update(0,v,0);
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
