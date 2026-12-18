#ifndef A90_OWNER_MUTEX_WAIT_H
#define A90_OWNER_MUTEX_WAIT_H
#include <pthread.h>
#include <errno.h>
#include "a90_owner_wait.h"

/* Return POSIX mutex status, not the factory boolean ABI.
 * Caller retains responsibility for queue ownership and timeout handling.
 * Requires POSIX.1-2008 declarations in the including translation unit. */
static inline int a90_owner_mutex_wait(pthread_mutex_t *mutex,
                                       uint32_t milliseconds)
{
    struct timespec now, deadline;
    if (!mutex || !milliseconds) return EINVAL;
    if (clock_gettime(CLOCK_REALTIME,&now)!=0) return errno;
    if (!a90_owner_deadline(&now,milliseconds,&deadline)) return EOVERFLOW;
    return pthread_mutex_timedlock(mutex,&deadline);
}
#endif
