import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionEndpointTests(unittest.TestCase):
    def test_endpoint(self):
        source = r"""
#include <assert.h>
#include "a90_projection_endpoint.h"
int main(int argc,char **argv) {
    assert(argc==2);
    const char *path=argv[1];
    assert(a90_endpoint_listen("relative")<0);
    int listener=a90_endpoint_listen(path);
    assert(listener>=0);
    assert(a90_endpoint_listen(path)<0);
    assert(a90_endpoint_accept(listener,getpid(),getuid())<0);
    int client=a90_endpoint_connect(path,getpid(),getuid());
    assert(client>=0);
    int peer=a90_endpoint_accept(listener,getpid(),getuid());
    assert(peer>=0);
    assert(fcntl(peer,F_GETFL)&O_NONBLOCK);
    assert(fcntl(client,F_GETFL)&O_NONBLOCK);
    assert(fcntl(peer,F_GETFD)&FD_CLOEXEC);
    assert(fcntl(client,F_GETFD)&FD_CLOEXEC);
    close(peer); close(client);
    client=a90_endpoint_connect(path,getpid(),getuid());
    assert(client>=0);
    assert(a90_endpoint_accept(listener,getpid(),getuid()^1)<0);
    assert(errno==EACCES);
    close(client);
    close(listener);
    assert(unlink(path)==0);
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
            subprocess.run([str(exe), str(pathlib.Path(tmp)/"ipc.sock")],
                           check=True, timeout=10)
