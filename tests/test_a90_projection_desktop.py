import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionDesktopTests(unittest.TestCase):
    def test_lifecycle(self):
        source = r"""
#include <assert.h>
#include "a90_projection_producer.h"
#include "a90_projection_desktop.h"
static int ends;
A90IlmResult a90_ilm_begin(A90IlmSession *s,uint64_t g) {
    s->generation=g; s->active=1; s->selection=0; return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_acknowledge(A90IlmSession *s,uint64_t g,
                                uint64_t q,uint32_t p) {
    assert(s->generation==g);
    s->selection=q; s->profile=p;
    return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_end(A90IlmSession *s,uint64_t g) {
    assert(s->generation==g);
    s->active=0; s->profile=0; s->wide=0;
    if (++ends==1) return A90_ILM_ROLLBACK_PENDING;
    return A90_ILM_FACTORY;
}
int main(void) {
    int fd[2];
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    A90ProjectionDesktop d={.fd=-1};
    A90ProjectionProducer p={0};
    A90IlmResult r;
    pid_t pid=getpid(); uid_t uid=getuid();
    assert(a90_desktop_open(&d,fd[0],pid,uid,1)==A90_ILM_FACTORY);
    assert(a90_desktop_select(&d,2,100,20,&r)==1);
    assert(a90_desktop_select(&d,2,101,20,&r)==0);
    assert(a90_producer_receive(fd[1],pid,uid,&p,2)==1);
    assert(a90_producer_complete(fd[1],pid,uid,&p,1,1,1,2,1)==1);
    assert(a90_desktop_step(&d,119,&r)==1);
    assert(d.events.session.profile==2);
    assert(a90_desktop_select(&d,2,200,20,&r)==1);
    assert(a90_desktop_step(&d,220,&r)==-1);
    assert(r==A90_ILM_ROLLBACK_PENDING && ends==1 && d.fd==-1);
    assert(d.events.closing);
    assert(a90_desktop_close(&d)==A90_ILM_FACTORY);
    assert(ends==2 && !d.events.closing);
    close(fd[1]);
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    assert(a90_desktop_open(&d,fd[0],pid,uid,1)==A90_ILM_REJECTED);
    assert(a90_desktop_open(&d,fd[0],pid,uid,2)==A90_ILM_FACTORY);
    assert(a90_desktop_close(&d)==A90_ILM_FACTORY);
    close(fd[1]);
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
            subprocess.run([str(exe)], check=True, timeout=10)
