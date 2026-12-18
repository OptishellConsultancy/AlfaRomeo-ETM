import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class OwnerMutexWaitTests(unittest.TestCase):
    def test_mutex_wait(self):
        source = r"""
#include <assert.h>
#include "a90_owner_mutex_wait.h"
int main(void) {
    pthread_mutex_t mutex;
    pthread_mutexattr_t attr;
    assert(pthread_mutexattr_init(&attr)==0);
    assert(pthread_mutexattr_settype(&attr,PTHREAD_MUTEX_NORMAL)==0);
    assert(pthread_mutex_init(&mutex,&attr)==0);
    assert(pthread_mutexattr_destroy(&attr)==0);
    assert(a90_owner_mutex_wait(NULL,20)==EINVAL);
    assert(a90_owner_mutex_wait(&mutex,0)==EINVAL);
    assert(a90_owner_mutex_wait(&mutex,20)==0);
    assert(a90_owner_mutex_wait(&mutex,20)==ETIMEDOUT);
    assert(pthread_mutex_unlock(&mutex)==0);
    assert(a90_owner_mutex_wait(&mutex,20)==0);
    assert(pthread_mutex_unlock(&mutex)==0);
    assert(pthread_mutex_destroy(&mutex)==0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            subprocess.run(["gcc", "-D_POSIX_C_SOURCE=200809L", "-std=c11",
                            "-Wall", "-Wextra", "-Werror", "-pthread",
                            "-I", str(ROOT / "tools/native"), str(src),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)
