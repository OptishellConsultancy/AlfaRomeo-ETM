#ifndef A90_PROJECTION_BINDING_H
#define A90_PROJECTION_BINDING_H
#include "a90_projection_producer.h"

typedef struct {
    A90ProjectionProducer producer;
    int fd;
    pid_t pid;
    uid_t uid;
    uint32_t worker_id;
} A90ProjectionBinding;

/* Initialize fd to -1 before provisioning. All operations serialized by
 * the factory producer owner. A failed operation invalidates the channel. */
static inline void a90_binding_close(A90ProjectionBinding *b)
{
    if (!b) return;
    if (b->fd>=0) close(b->fd);
    b->fd=-1;
    b->worker_id=0;
    b->producer.pending.request=0;
}
static inline int a90_binding_submit(A90ProjectionBinding *b,
                                     uint32_t id,unsigned profile)
{
    if (!b) return 0;
    if (b->fd<0 || !id || b->worker_id ||
        a90_producer_receive(b->fd,b->pid,b->uid,&b->producer,profile)!=1) {
        a90_binding_close(b);
        return 0;
    }
    b->worker_id=id;
    return 1;
}
static inline int a90_binding_complete(A90ProjectionBinding *b,
    uint32_t id,unsigned profile,int applied)
{
    if (!b) return 0;
    if (b->fd<0 || !id || b->worker_id!=id) {
        a90_binding_close(b);
        return 0;
    }
    A90ProjectionAck p=b->producer.pending;
    b->worker_id=0;
    int rc=a90_producer_complete(b->fd,b->pid,b->uid,&b->producer,
        p.lifetime,p.selection,p.request,profile,applied);
    if (rc!=1) a90_binding_close(b);
    return rc==1;
}
#endif
