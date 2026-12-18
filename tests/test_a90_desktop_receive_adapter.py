import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NATIVE = ROOT / "tools/native"

class DesktopReceiveAdapterTest(unittest.TestCase):
    def test_notification_scope(self):
        source = r"""
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include "a90_ilm_session.h"
extern void *a90_desktop_receive(void *, unsigned long, unsigned long);
extern int a90_desktop_scoped_take(pthread_mutex_t *, unsigned long, unsigned long);
extern int a90_desktop_caller_take(uintptr_t, uintptr_t, pthread_mutex_t *,
                                   unsigned long, unsigned long);
static int dispatches, bounded, factory;
int a90_owner_dispatch(uint64_t now, uint64_t budget, A90IlmResult *r) {
    (void)now; assert(budget == 500); ++dispatches; *r=A90_ILM_FACTORY; return 0;
}
int a90_desktop_notification_wait(pthread_mutex_t *m, unsigned long n, unsigned long s) {
    assert(m && !n && !s); ++bounded; return 17;
}
int factory_take(pthread_mutex_t *, unsigned long, unsigned long)
    __asm__("_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
int factory_take(pthread_mutex_t *m, unsigned long n, unsigned long s) {
    (void)m; (void)n; (void)s; ++factory; return 23;
}
void *factory_receive(void *, unsigned long, unsigned long)
    __asm__("_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
void *factory_receive(void *p, unsigned long n, unsigned long s) {
    unsigned char *b=p;
    assert(a90_desktop_scoped_take((pthread_mutex_t *)(b+0x24),n,s)
           == ((!n && !s) ? 17 : 23));
    assert(a90_desktop_scoped_take((pthread_mutex_t *)(b+0x0c),0,0)==23);
    if (!n && !s) {
        /* Only the verified notification return site is scoped. */
        assert(a90_desktop_caller_take(0x19c28,0x19c28,(pthread_mutex_t *)(b+0x24),0,0)==17);
        assert(a90_desktop_caller_take(0x19c5c,0x19c28,(pthread_mutex_t *)(b+0x24),0,0)==23);
        assert(a90_desktop_caller_take(0x19c5c,0x19c28,(pthread_mutex_t *)(b+0x0c),0,0)==23);
        assert(a90_desktop_caller_take(0x19c28,0,(pthread_mutex_t *)(b+0x24),0,0)==23);
    }
    return p;
}
int main(void) {
    _Alignas(pthread_mutex_t) unsigned char transport[128]={0};
    assert(a90_desktop_receive(transport,0,0)==transport);
    assert(dispatches==1 && bounded==2 && factory==4);
    assert(a90_desktop_scoped_take((pthread_mutex_t *)(transport+0x24),0,0)==23);
    /* Outside the receive scope even the verified site keeps factory ABI. */
    assert(a90_desktop_caller_take(0x19c28,0x19c28,(pthread_mutex_t *)(transport+0x24),0,0)==23);
    assert(a90_desktop_receive(transport,1,0)==transport);
    assert(dispatches==1 && bounded==2 && factory==8);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            (p / "test.c").write_text(source)
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(NATIVE), str(p / "test.c"),
                            str(NATIVE / "a90_desktop_receive_adapter.c"),
                            "-o", str(p / "test")], check=True)
            subprocess.run([str(p / "test")], check=True)
