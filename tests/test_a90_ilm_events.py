import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class IlmEventsTest(unittest.TestCase):
    def test_lifetime_and_rollback(self):
        source = r'''
#include <assert.h>
#include "a90_ilm_events.h"
static int fail;
A90IlmResult a90_ilm_begin(A90IlmSession *s, uint64_t g) {
    s->generation=g; s->active=1; s->selection=0; return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_end(A90IlmSession *s, uint64_t g) {
    assert(g==s->generation); s->active=0;
    return fail ? A90_ILM_ROLLBACK_PENDING : A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_acknowledge(A90IlmSession *s,uint64_t g,uint64_t t,uint32_t p) {
    assert(s->active && g==s->generation); s->selection=t; s->profile=p;
    return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_observe(A90IlmSession *s,uint64_t g,uint64_t t,const A90GeometryInput *i) {
    assert(s->active && g==s->generation);
    return t==s->selection && i->uncropped ? A90_ILM_WIDE : A90_ILM_REJECTED;
}
int main(void) {
    A90IlmEvents e={0};
    A90GeometryInput i={0}; i.surface_id=30; i.layer_id=300; i.uncropped=1;
    assert(a90_events_open(&e,1)==A90_ILM_FACTORY);
    assert(a90_events_open(&e,2)==A90_ILM_REJECTED);
    assert(a90_events_ack(&e,1,1,2)==A90_ILM_FACTORY);
    assert(a90_events_pixels(&e,1,1,&i)==A90_ILM_WIDE);
    i.surface_id=31;
    assert(a90_events_pixels(&e,1,1,&i)==A90_ILM_REJECTED);
    i.surface_id=30;
    fail=1;
    assert(a90_events_close(&e,1)==A90_ILM_ROLLBACK_PENDING);
    assert(a90_events_open(&e,2)==A90_ILM_REJECTED);
    assert(a90_events_ack(&e,1,2,2)==A90_ILM_REJECTED);
    assert(a90_events_pixels(&e,1,1,&i)==A90_ILM_REJECTED);
    fail=0;
    assert(a90_events_close(&e,1)==A90_ILM_FACTORY);
    assert(a90_events_open(&e,2)==A90_ILM_FACTORY);
    assert(a90_events_ack(&e,1,2,2)==A90_ILM_REJECTED);
    assert(a90_events_pixels(&e,1,1,&i)==A90_ILM_REJECTED);
    assert(a90_events_close(&e,1)==A90_ILM_REJECTED);
    assert(a90_events_close(&e,2)==A90_ILM_FACTORY);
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
