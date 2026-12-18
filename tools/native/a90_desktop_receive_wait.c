#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#include "a90_owner_mutex_wait.h"
#ifdef A90_INTERPOSE
#include "a90_glibc_compat.h"
#endif

/* Static evidence: A90 CAKSemaphore::SemaphoreMutexTake at 0x22200
 * takes mutex, nanoseconds, seconds in r0-r2 (no implicit this).
 * Timed branch returns the raw pthread status. Only the dedicated
 * desktop notification call site may use this replacement.
 * Never redirect the queue mutex or other factory semaphore callers. */
int a90_desktop_notification_wait(pthread_mutex_t *mutex,
                                  unsigned long nanoseconds,
                                  unsigned long seconds)
{
    if (!mutex) return EINVAL;
    if (!nanoseconds && !seconds)
        return a90_owner_mutex_wait(mutex,20);
    struct timespec now, deadline;
    if (clock_gettime(CLOCK_REALTIME,&now)!=0) return errno;
    if (now.tv_sec<0 || now.tv_nsec<0 || now.tv_nsec>=1000000000L ||
        seconds>INT32_MAX || nanoseconds>UINT32_MAX)
        return EOVERFLOW;
    uint64_t ns=(uint64_t)now.tv_nsec+nanoseconds;
    uint64_t sec=(uint64_t)now.tv_sec+seconds+ns/1000000000;
    if (sec>INT32_MAX) return EOVERFLOW;
    deadline.tv_sec=(time_t)sec;
    deadline.tv_nsec=(long)(ns%1000000000);
    return pthread_mutex_timedlock(mutex,&deadline);
}
