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
#include "a90_sha256.h"
#include "a90_glibc_compat.h"
/* The companion acts only inside the exact factory desktop executable with
 * the exact event-handler library whose offsets were verified statically.
 * Anywhere else every interposed call delegates to factory code. */
#ifndef A90_DESKTOP_SHA256
#define A90_DESKTOP_SHA256 "781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74"
#endif
#define A90_EVENT_SHA256 "80cd27f7ab6537c357f323cc724310ad5d6b154c2784ecb8bca40c1c6546dc02"
/* Static evidence (event 80cd27f7): GetEHMessage at 0x19bf4 takes the
 * notification mutex (+0x24) with the caller's timeout at 0x19c24, returning
 * to +0x34; the queue mutex (+0x0c) take returns to +0x68. */
#define A90_EVENT_RECEIVE_OFFSET 0x19bf4u
#define A90_NOTIFICATION_RETURN 0x34u
typedef void *(*ReceiveFn)(void *, unsigned long, unsigned long);
typedef int (*TakeFn)(pthread_mutex_t *, unsigned long, unsigned long);
static pthread_once_t factory_once = PTHREAD_ONCE_INIT;
static ReceiveFn original_receive;
static TakeFn original_take;
static int accepted;
static uintptr_t notification_site;

static void resolve_factory(void)
{
    original_receive = (ReceiveFn)dlsym(RTLD_NEXT,
        "_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
    original_take = (TakeFn)dlsym(RTLD_NEXT,
        "_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
    if (!original_receive || !original_take)
        abort();
    Dl_info info;
    accepted = dladdr((void *)original_receive, &info) && info.dli_fname &&
               (uintptr_t)original_receive - (uintptr_t)info.dli_fbase ==
                   A90_EVENT_RECEIVE_OFFSET &&
               a90_sha256_file_matches("/proc/self/exe", A90_DESKTOP_SHA256) &&
               a90_sha256_file_matches(info.dli_fname, A90_EVENT_SHA256);
    if (accepted)
        notification_site = (uintptr_t)original_receive + A90_NOTIFICATION_RETURN;
}

static int desktop_accepted(void)
{
    if (pthread_once(&factory_once, resolve_factory))
        abort();
    return accepted;
}

__attribute__((visibility("default")))
int a90_desktop_companion_accepted(void)
{
    return desktop_accepted();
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
static int desktop_accepted(void) { return 1; }
#endif

static _Thread_local pthread_mutex_t *notification;

int a90_desktop_scoped_take(pthread_mutex_t *mutex,
                            unsigned long ns, unsigned long sec)
{
    if (notification && mutex == notification && !ns && !sec)
        return a90_desktop_notification_wait(mutex, ns, sec);
    return factory_take(mutex, ns, sec);
}

/* Only the verified notification take inside factory GetEHMessage may be
 * scoped; every other caller, including the queue take, keeps factory ABI. */
int a90_desktop_caller_take(uintptr_t caller, uintptr_t site, pthread_mutex_t *mutex,
                            unsigned long ns, unsigned long sec)
{
    if (!notification || !site || caller != site)
        return factory_take(mutex, ns, sec);
    return a90_desktop_scoped_take(mutex, ns, sec);
}

void *a90_desktop_receive(void *transport, unsigned long ns, unsigned long sec)
{
    if (!transport || ns || sec || notification || !desktop_accepted())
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
__attribute__((visibility("default")))
void *interposed_receive(void *, unsigned long, unsigned long)
    __asm__("_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
void *interposed_receive(void *transport, unsigned long ns, unsigned long sec)
{
    /* Only the verified desktop Body call site owns ILM dispatch. */
    if ((uintptr_t)__builtin_return_address(0) != 0x2d76c)
        return factory_receive(transport, ns, sec);
    return a90_desktop_receive(transport, ns, sec);
}
__attribute__((visibility("default")))
int interposed_take(pthread_mutex_t *, unsigned long, unsigned long)
    __asm__("_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm");
int interposed_take(pthread_mutex_t *mutex, unsigned long ns, unsigned long sec)
{
    if (!notification)
        return factory_take(mutex, ns, sec);
    return a90_desktop_caller_take((uintptr_t)__builtin_return_address(0),
                                   desktop_accepted() ? notification_site : 0,
                                   mutex, ns, sec);
}
#endif
