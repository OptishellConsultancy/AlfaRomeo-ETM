import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionIpcTests(unittest.TestCase):
    def test_transport(self):
        source = r"""
#include <assert.h>
#include "a90_projection_ipc.h"
A90IlmResult a90_ilm_acknowledge(A90IlmSession *s, uint64_t g,
                                uint64_t q, uint32_t p) {
    assert(s->generation==g);
    s->selection=q; s->profile=p;
    return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_end(A90IlmSession *s, uint64_t g) {
    assert(s->generation==g);
    s->active=0; s->wide=0; s->profile=0;
    return A90_ILM_FACTORY;
}
int main(void) {
    int fd[2];
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    A90IlmEvents e={0};
    e.lifetime=e.session.generation=1; e.session.active=1;
    A90ProjectionAck p={1,2,3,2};
    A90ProjectionCompletion c={1,2,3,1};
    A90IlmResult r=A90_ILM_REJECTED;
    assert(a90_ipc_peer(fd[0],getpid(),getuid()));
    assert(!a90_ipc_peer(fd[0],0,getuid()));
    assert(!a90_ipc_peer(fd[0],getpid(),getuid()^1));
    assert(a90_ipc_receive(fd[1],getpid(),getuid(),&e,&p,&r)==0);
    assert(a90_ipc_send(fd[0],getpid(),getuid(),&c));
    assert(a90_ipc_receive(fd[1],getpid(),getuid(),&e,&p,&r)==1);
    assert(r==A90_ILM_FACTORY && e.session.profile==2 && !p.request);
    assert(a90_ipc_send(fd[0],getpid(),getuid(),&c));
    assert(a90_ipc_receive(fd[1],getpid(),getuid(),&e,&p,&r)==1);
    assert(r==A90_ILM_REJECTED);
    close(fd[0]);
    assert(a90_ipc_receive(fd[1],getpid(),getuid(),&e,&p,&r)==-1);
    assert(r==A90_ILM_FACTORY && !e.session.active && !e.session.profile);
    close(fd[1]);
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    e.session.active=1; p.request=4;
    unsigned char oversized[29]={0};
    assert(send(fd[0],oversized,sizeof oversized,0)==sizeof oversized);
    assert(a90_ipc_receive(fd[1],getpid(),getuid(),&e,&p,&r)==-1);
    assert(!p.request && !e.session.active);
    close(fd[0]); close(fd[1]);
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
