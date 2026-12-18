import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class SidebarPolicyTest(unittest.TestCase):
    def test_sidebar_transitions(self):
        source = r'''
#include <assert.h>
#include "a90_sidebar_policy.h"
int main(void) {
    A90IlmEvents e={0};
    assert(a90_sidebar_policy(0,1,1,1,0)==A90_SIDEBAR_FACTORY);
    assert(a90_sidebar_policy(&e,1,1,1,0)==A90_SIDEBAR_FACTORY);
    e.lifetime=e.session.generation=1;
    e.session.selection=2;
    e.session.active=e.session.saved=e.session.wide=1;
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER);
    assert(a90_sidebar_policy(&e,1,2,0,0)==A90_SIDEBAR_FACTORY);
    assert(a90_sidebar_policy(&e,1,2,1,1)==A90_SIDEBAR_FACTORY);
    assert(a90_sidebar_policy(&e,1,1,1,0)==A90_SIDEBAR_FACTORY);
    assert(a90_sidebar_policy(&e,2,2,1,0)==A90_SIDEBAR_FACTORY);
    e.closing=1;
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_FACTORY);
    e.closing=0; e.session.wide=0;
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_FACTORY);
    e.session.saved=0;
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_FACTORY);
    e.session.active=0;
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_FACTORY);
    e.lifetime=e.session.generation=2;
    e.session.selection=1;
    e.session.active=e.session.saved=e.session.wide=1;
    assert(a90_sidebar_policy(&e,2,1,1,0)==A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER);
    assert(a90_sidebar_policy(&e,1,2,1,0)==A90_SIDEBAR_FACTORY);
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
