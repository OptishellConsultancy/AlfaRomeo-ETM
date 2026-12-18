import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class OwnerWaitTests(unittest.TestCase):
    def test_deadline(self):
        source = r"""
#include <assert.h>
#include "a90_owner_wait.h"
int main(void) {
    struct timespec now={100,990000000}, out={0,0};
    assert(a90_owner_deadline(&now,20,&out));
    assert(out.tv_sec==101 && out.tv_nsec==10000000);
    now=(struct timespec){100,980000000};
    assert(a90_owner_deadline(&now,20,&out));
    assert(out.tv_sec==101 && out.tv_nsec==0);
    assert(a90_owner_deadline(&now,2020,&out));
    assert(out.tv_sec==103 && out.tv_nsec==0);
    now=(struct timespec){INT32_MAX,990000000};
    assert(!a90_owner_deadline(&now,20,&out));
    assert(out.tv_sec==103 && out.tv_nsec==0);
    now=(struct timespec){100,1000000000};
    assert(!a90_owner_deadline(&now,20,&out));
    now=(struct timespec){100,-1};
    assert(!a90_owner_deadline(&now,20,&out));
    now=(struct timespec){-1,0};
    assert(!a90_owner_deadline(&now,20,&out));
    now=(struct timespec){100,0};
    assert(!a90_owner_deadline(&now,0,&out));
    assert(!a90_owner_deadline(0,20,&out));
    assert(!a90_owner_deadline(&now,20,0));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "tools/native"), str(src),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)
