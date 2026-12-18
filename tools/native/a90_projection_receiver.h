#ifndef A90_PROJECTION_RECEIVER_H
#define A90_PROJECTION_RECEIVER_H
#include "a90_projection_deadline.h"

/* Called by the desktop owner on readable, hangup and timer events.
 * fd is an authenticated connected endpoint, or -1 after disconnect.
 * The caller must schedule wakeups and supply monotonic time.
 * A failed channel cannot be reused. Geometry rollback may need retries. */
static inline int a90_receiver_step(int *fd, pid_t pid, uid_t uid,
    A90ProjectionDeadline *d, A90IlmEvents *e, A90ProjectionAck *p,
    uint64_t now, A90IlmResult *result)
{
    if (!fd || !d || !e || !p || !result) return -1;
    if (*fd < 0 || e->closing) goto fail;
    if (a90_deadline_check(d,e,p,now,result)<0) goto closed;
    int rc=a90_ipc_receive(*fd,pid,uid,e,p,result);
    if (rc<0) goto closed;
    if (a90_deadline_check(d,e,p,now,result)<0) goto closed;
    return rc;
fail:
    *result=a90_ipc_disconnect(e,p);
closed:
    if (*fd>=0) close(*fd);
    *fd=-1;
    d->request=0;
    return -1;
}
#endif
