#ifdef A90_INTERPOSE
#define _GNU_SOURCE
#endif
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#include <pthread.h>
#include <stdint.h>
#include <time.h>
#include "a90_ilm_session.h"

extern int a90_owner_dispatch(uint64_t, uint64_t, A90IlmResult *);
extern int a90_owner_poll_fd(void);
extern int a90_desktop_notification_wait(pthread_mutex_t *, unsigned long, unsigned long);

/* Original imports remain distinct from the replacement exports.
 * The event-handler relocation must be redirected only in the desktop
 * process. All calls outside the scoped receive delegate to factory code. */
#ifndef A90_INTERPOSE
extern void *factory_receive(void *, unsigned long, unsigned long)
    __asm__("_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
#endif
#ifdef A90_INTERPOSE
#include <dlfcn.h>
#include <stdlib.h>
typedef void *(*ReceiveFn)(void *, unsigned long, unsigned long);
typedef int (*TakeFn)(pthread_mutex_t *, unsigned long, unsigned long);
static pthread_once_t factory_once = PTHREAD_ONCE_INIT;
static ReceiveFn original_receive;
static TakeFn original_take;

static void resolve_factory(void)
{
    original_receive = (ReceiveFn)dlsym(RTLD_NEXT,
        "_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
    original_take = (TakeFn)dlsym(RTLD_NEXT,
        "_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
    if (!original_receive || !original_take)
        abort();
}

static void *factory_receive(void *transport, unsigned long ns, unsigned long sec)
{
    if (pthread_once(&factory_once, resolve_factory))
        abort();
    return original_receive(transport, ns, sec);
}

static int factory_take(pthread_mutex_t *mutex, unsigned long ns, unsigned long sec)
{
    if (pthread_once(&factory_once, resolve_factory))
        abort();
    return original_take(mutex, ns, sec);
}
#else
extern int factory_take(pthread_mutex_t *, unsigned long, unsigned long)
    __asm__("_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
#endif

static _Thread_local pthread_mutex_t *notification;

int a90_desktop_scoped_take(pthread_mutex_t *mutex,
                            unsigned long ns, unsigned long sec)
{
    if (notification && mutex == notification && !ns && !sec)
        return a90_desktop_notification_wait(mutex, ns, sec);
    return factory_take(mutex, ns, sec);
}

void *a90_desktop_receive(void *transport, unsigned long ns, unsigned long sec)
{
    if (!transport || ns || sec || notification)
        return factory_receive(transport, ns, sec);

    struct timespec now;
    A90IlmResult result;
    if (clock_gettime(CLOCK_MONOTONIC, &now) == 0)
        (void)a90_owner_dispatch((uint64_t)now.tv_sec * 1000 +
                                (uint64_t)now.tv_nsec / 1000000, 500, &result);

    /* Verified A90 transport notification mutex offset. The queue mutex
     * at +0x0c and all other threads retain the original semaphore ABI. */
    notification = (pthread_mutex_t *)((unsigned char *)transport + 0x24);
    void *message = factory_receive(transport, ns, sec);
    notification = 0;
    return message;
}

#ifdef A90_INTERPOSE
void *interposed_receive(void *, unsigned long, unsigned long)
    __asm__("_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
void *interposed_receive(void *transport, unsigned long ns, unsigned long sec)
{
    /* Only the verified desktop Body call site owns ILM dispatch. */
    if ((uintptr_t)__builtin_return_address(0) != 0x2d76c)
        return factory_receive(transport, ns, sec);
    return a90_desktop_receive(transport, ns, sec);
}
int interposed_take(pthread_mutex_t *, unsigned long, unsigned long)
    __asm__("_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
int interposed_take(pthread_mutex_t *mutex, unsigned long ns, unsigned long sec)
{
    return a90_desktop_scoped_take(mutex, ns, sec);
}
#endif
