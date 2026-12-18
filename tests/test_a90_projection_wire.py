import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionWireTests(unittest.TestCase):
    def test_wire_contract(self):
        source = r"""
#include <assert.h>
#include <string.h>
#include "a90_projection_wire.h"
int main(void) {
    A90ProjectionCompletion c = {0x1122334455667788ULL, 9, 0xaabbccdd, 1};
    A90ProjectionCompletion out = {0};
    uint8_t p[28], q[28];
    assert(a90_projection_encode(p, sizeof p, &c));
    assert(p[4]==0x88 && p[11]==0x11 && p[20]==0xdd && p[23]==0xaa);
    assert(a90_projection_decode(p, sizeof p, &out));
    assert(out.lifetime==c.lifetime && out.selection==c.selection &&
           out.request==c.request && out.applied==1);
    for (size_t n=0;n<28;n++) assert(!a90_projection_decode(p,n,&out));
    assert(!a90_projection_decode(p,29,&out));
    assert(!a90_projection_decode(0,28,&out));
    assert(!a90_projection_decode(p,28,0));
    unsigned bad[]={0,1,2,3,24,25,26,27};
    for (unsigned i=0;i<sizeof bad/sizeof bad[0];i++) {
        memcpy(q,p,28); q[bad[i]]=255;
        assert(!a90_projection_decode(q,28,&out));
        assert(out.lifetime==c.lifetime && out.request==c.request);
    }
    unsigned offsets[]={4,12,20};
    for (unsigned i=0;i<3;i++) {
        memcpy(q,p,28); memset(q+offsets[i],0,i==2?4:8);
        assert(!a90_projection_decode(q,28,&out));
    }
    c.applied=0;
    assert(a90_projection_encode(p,28,&c));
    assert(a90_projection_decode(p,28,&out) && !out.applied);
    c.request=0; assert(!a90_projection_encode(p,28,&c));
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
            subprocess.run([str(exe)], check=True)
