import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionRoundtripTests(unittest.TestCase):
    def test_roundtrip(self):
        source = r"""
#include <assert.h>
#include "a90_projection_producer.h"
#include "a90_projection_receiver.h"
A90IlmResult a90_ilm_acknowledge(A90IlmSession *s,uint64_t g,
                                uint64_t q,uint32_t p) {
    assert(s->generation==g);
    s->selection=q; s->profile=p;
    return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_end(A90IlmSession *s,uint64_t g) {
    assert(s->generation==g);
    s->active=0; s->profile=0; s->wide=0;
    return A90_ILM_FACTORY;
}
int main(void) {
    int fd[2];
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    A90IlmEvents e={0};
    e.lifetime=e.session.generation=1; e.session.active=1;
    A90ProjectionAck p={0}, q={1,1,1,2};
    A90ProjectionDeadline d={0};
    A90ProjectionProducer s={0};
    A90IlmResult r=A90_ILM_REJECTED;
    pid_t pid=getpid(); uid_t uid=getuid();
    assert(a90_request_publish(fd[0],pid,uid,&e,&p,&d,&q,100,20,&r)==1);
    assert(a90_producer_receive(fd[1],pid,uid,&s,2)==1);
    assert(a90_producer_complete(fd[1],pid,uid,&s,1,1,2,2,1)==-1);
    assert(a90_producer_complete(fd[1],pid,uid,&s,1,1,1,2,1)==1);
    assert(a90_receiver_step(&fd[0],pid,uid,&d,&e,&p,119,&r)==1);
    assert(e.session.profile==2 && !p.request && !d.request);
    q.selection=2; q.request=2;
    assert(a90_request_publish(fd[0],pid,uid,&e,&p,&d,&q,200,20,&r)==1);
    assert(a90_producer_receive(fd[1],pid,uid,&s,1)==-1);
    assert(a90_receiver_step(&fd[0],pid,uid,&d,&e,&p,201,&r)==1);
    assert(!e.session.profile && !p.request);
    q.selection=3; q.request=3;
    assert(a90_request_publish(fd[0],pid,uid,&e,&p,&d,&q,300,20,&r)==1);
    assert(a90_producer_receive(fd[1],pid,uid,&s,2)==1);
    assert(a90_producer_complete(fd[1],pid,uid,&s,1,3,3,2,1)==1);
    assert(a90_receiver_step(&fd[0],pid,uid,&d,&e,&p,320,&r)==-1);
    assert(fd[0]==-1 && !e.session.active && !p.request && !d.request);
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
