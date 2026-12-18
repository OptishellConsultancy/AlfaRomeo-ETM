import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionRegistrationTests(unittest.TestCase):
    def test_registration(self):
        source = r"""
#include <assert.h>
#include "a90_projection_selection.h"
#include "a90_factory_bridge.h"
extern int a90_projection_register(int,pid_t,uid_t);
extern int a90_projection_unregister(void);
static int (*submit_cb)(uint32_t,unsigned);
static int (*complete_cb)(uint32_t,unsigned,int);
static void (*revoke_cb)(void);
int a90_bridge_set_observers(int (*s)(uint32_t,unsigned),
                             int (*c)(uint32_t,unsigned,int),
                             void (*r)(void)) {
    submit_cb=s; complete_cb=c; revoke_cb=r; return 1;
}
int main(void) {
    int fd[2];
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    assert(!a90_projection_register(fd[0],getpid(),getuid()^1));
    assert(a90_projection_register(fd[0],getpid(),getuid()));
    assert(submit_cb && complete_cb && revoke_cb);
    uint8_t buf[A90_PROJECTION_WIRE_SIZE];
    assert(submit_cb(99,2));
    assert(recv(fd[1],buf,sizeof buf,0)==A90_SELECTION_SIZE);
    uint32_t worker; unsigned profile;
    assert(a90_selection_decode(buf,A90_SELECTION_SIZE,&worker,&profile));
    assert(worker==99 && profile==2);
    assert(complete_cb(99,2,1));
    assert(recv(fd[1],buf,sizeof buf,0)==sizeof buf);
    A90ProjectionCompletion c;
    assert(a90_projection_decode(buf,sizeof buf,&c));
    assert(c.request==99 && c.selection==99 && c.lifetime==1 && c.applied==1);
    revoke_cb();
    assert(recv(fd[1],buf,sizeof buf,0)==0);
    assert(a90_projection_unregister());
    assert(!submit_cb && !complete_cb && !revoke_cb);
    close(fd[1]);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            native = ROOT / "tools/native"
            subprocess.run(["gcc", "-D_GNU_SOURCE", "-std=c11", "-Wall",
                            "-Wextra", "-Werror", "-I", str(native),
                            str(src), str(native / "a90_projection_registration.c"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)
