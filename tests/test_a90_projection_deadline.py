import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionDeadlineTests(unittest.TestCase):
    def test_deadline(self):
        source = r"""
#include <assert.h>
#include "a90_projection_deadline.h"
static unsigned closes;
A90IlmResult a90_ilm_end(A90IlmSession *s, uint64_t g) {
    assert(s->generation==g);
    ++closes;
    s->active=0; s->wide=0; s->profile=0;
    return A90_ILM_FACTORY;
}
int main(void) {
    A90ProjectionDeadline d={0};
    A90IlmEvents e={0};
    A90ProjectionAck p={1,2,3,2};
    A90IlmResult r=A90_ILM_REJECTED;
    e.lifetime=e.session.generation=1;
    e.session.active=1;
    assert(!a90_deadline_arm(&d,&p,100,0));
    assert(a90_deadline_arm(&d,&p,100,20));
    assert(!a90_deadline_arm(&d,&p,110,20));
    assert(!a90_deadline_check(&d,&e,&p,119,&r));
    assert(a90_deadline_check(&d,&e,&p,120,&r)==-1);
    assert(closes==1 && !p.request && !d.request && !e.session.active);
    assert(!a90_deadline_check(&d,&e,&p,121,&r));
    p.request=4; e.session.active=1;
    assert(a90_deadline_arm(&d,&p,200,20));
    p.request=0;
    assert(!a90_deadline_check(&d,&e,&p,201,&r));
    assert(!d.request && closes==1);
    p.request=5;
    assert(a90_deadline_arm(&d,&p,300,20));
    assert(a90_deadline_check(&d,&e,&p,299,&r)==-1);
    assert(closes==2 && !p.request);
    p.request=6; e.session.active=1;
    assert(a90_deadline_arm(&d,&p,400,20));
    p.request=7;
    assert(a90_deadline_check(&d,&e,&p,401,&r)==-1);
    assert(closes==3 && !p.request);
    p.request=8; e.session.active=1;
    assert(a90_deadline_arm(&d,&p,UINT64_MAX-10,20));
    assert(!a90_deadline_check(&d,&e,&p,UINT64_MAX,&r));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            subprocess.run(["gcc", "-D_GNU_SOURCE", "-std=c11", "-Wall",
                            "-Wextra", "-Werror", "-I",
                            str(ROOT / "tools/native"), str(src),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
