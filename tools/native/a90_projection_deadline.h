#ifndef A90_PROJECTION_DEADLINE_H
#define A90_PROJECTION_DEADLINE_H
#include "a90_projection_ipc.h"

typedef struct {
    uint64_t started_ms, budget_ms;
    uint32_t request;
} A90ProjectionDeadline;

/* Owner thread supplies monotonic milliseconds. Arm before publishing
 * the request. A zero budget is invalid. No timer thread is created. */
static inline int a90_deadline_arm(A90ProjectionDeadline *d,
    const A90ProjectionAck *p, uint64_t now, uint64_t budget)
{
    if (!d || !p || !p->request || !budget || d->request) return 0;
    d->started_ms=now; d->budget_ms=budget; d->request=p->request;
    return 1;
}

/* Invoke before receiving and on every owner-loop timer wakeup.
 * Returns -1 on expiry or inconsistent pending state, 0 otherwise.
 * Caller closes the channel on failure and retries pending rollback. */
static inline int a90_deadline_check(A90ProjectionDeadline *d,
    A90IlmEvents *e, A90ProjectionAck *p, uint64_t now,
    A90IlmResult *result)
{
    if (!d || !p || !e || !result) return -1;
    if (!d->request && !p->request) return 0;
    if (d->request && !p->request) { d->request=0; return 0; }
    if (!d->request || d->request!=p->request ||
        now<d->started_ms || now-d->started_ms>=d->budget_ms) {
        d->request=0;
        *result=a90_ipc_disconnect(e,p);
        return -1;
    }
    return 0;
}
#endif
