#ifndef A90_OWNER_WAIT_H
#define A90_OWNER_WAIT_H
#include <stdint.h>
#include <time.h>
#include <limits.h>

/* ARM target uses signed 32-bit time_t. Reject unrepresentable deadlines.
 * This helper does not change factory semaphore or queue ownership. */
static inline int a90_owner_deadline(const struct timespec *now,
                                     uint32_t milliseconds,
                                     struct timespec *out)
{
    if (!now || !out || now->tv_sec < 0 || now->tv_nsec < 0 ||
        now->tv_nsec >= 1000000000L || !milliseconds)
        return 0;
    uint64_t ns=(uint64_t)now->tv_nsec +
                (uint64_t)(milliseconds % 1000)*1000000;
    uint64_t sec=(uint64_t)now->tv_sec + milliseconds/1000 +
                 ns/1000000000;
    if (sec>INT32_MAX) return 0;
    out->tv_sec=(time_t)sec;
    out->tv_nsec=(long)(ns%1000000000);
    return 1;
}
#endif
