import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionEndpointTests(unittest.TestCase):
    def test_endpoint(self):
        source = r"""
#include <assert.h>
#include <sys/wait.h>
#include "a90_projection_endpoint.h"
#include "a90_projection_runtime.h"

static void runtime_endpoint(void) {
    int listener = a90_runtime_listen();
    assert(listener >= 0);
    assert(a90_runtime_listen() < 0);
    struct ucred credentials;
    assert(a90_runtime_connect(geteuid() ^ 1, &credentials) < 0);
    int rejected = a90_runtime_accept(listener, geteuid(), &credentials);
    assert(rejected >= 0);
    close(rejected);

    uid_t expected = geteuid();
    pid_t child = fork();
    assert(child >= 0);
    if (child == 0) {
        close(listener);
        int fd = a90_runtime_connect(expected, &credentials);
        assert(fd >= 0 && credentials.pid == getppid() && credentials.uid == expected);
        assert(send(fd, "S", 1, 0) == 1);
        close(fd);
        _exit(0);
    }
    int status;
    assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
    int fd = a90_runtime_accept(listener, expected, &credentials);
    assert(fd >= 0 && credentials.pid == child && credentials.uid == expected);
    char packet;
    assert(recv(fd, &packet, 1, 0) == 1 && packet == 'S');
    assert(recv(fd, &packet, 1, 0) == 0);
    close(fd);
    close(listener);
    assert(a90_runtime_connect(expected, &credentials) < 0);
}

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
    runtime_endpoint();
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
