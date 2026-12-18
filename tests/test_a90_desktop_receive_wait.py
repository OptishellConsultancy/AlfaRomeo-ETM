import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class DesktopReceiveWaitTests(unittest.TestCase):
    def test_notification_wait(self):
        source = r"""
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
int a90_desktop_notification_wait(pthread_mutex_t *, unsigned long,
                                  unsigned long);
int main(void) {
    pthread_mutex_t mutex;
    pthread_mutexattr_t attr;
    assert(pthread_mutexattr_init(&attr)==0);
    assert(pthread_mutexattr_settype(&attr,PTHREAD_MUTEX_NORMAL)==0);
    assert(pthread_mutex_init(&mutex,&attr)==0);
    assert(pthread_mutexattr_destroy(&attr)==0);
    assert(a90_desktop_notification_wait(0,0,0)==EINVAL);
    assert(a90_desktop_notification_wait(&mutex,0,0)==0);
    assert(a90_desktop_notification_wait(&mutex,0,0)==ETIMEDOUT);
    assert(a90_desktop_notification_wait(&mutex,1000000,0)==ETIMEDOUT);
    assert(a90_desktop_notification_wait(&mutex,0,UINT32_MAX)==EOVERFLOW);
    assert(pthread_mutex_unlock(&mutex)==0);
    assert(a90_desktop_notification_wait(&mutex,1000000000,0)==0);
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
                            str(src), str(ROOT / "tools/native/a90_desktop_receive_wait.c"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)
