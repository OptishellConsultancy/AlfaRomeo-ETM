#ifndef A90_PROJECTION_PUSH_H
#define A90_PROJECTION_PUSH_H
#include "a90_projection_selection.h"

/* Separate producer-driven protocol. One connection belongs to one
 * surface incarnation; never reuse it for a replacement surface.
 * Selection and terminal result use the same worker identity.
 * No desktop roundtrip is required on the factory callback thread. */
typedef struct {
    int fd;
    pid_t pid;
    uid_t uid;
    uint32_t pending, last;
    unsigned profile;
} A90ProjectionPush;

static inline void a90_push_revoke(A90ProjectionPush *s)
{
    if (!s) return;
    if (s->fd>=0) close(s->fd);
    s->fd=-1; s->pending=0; s->profile=0;
}
static inline int a90_push_select(A90ProjectionPush *s,uint32_t id,unsigned profile)
{
    if (!s) return 0;
    if (s->fd<0 || s->pending || id<=s->last ||
        !a90_selection_send(s->fd,s->pid,s->uid,id,profile)) {
        a90_push_revoke(s); return 0;
    }
    s->pending=id; s->last=id; s->profile=profile;
    return 1;
}
static inline int a90_push_complete(A90ProjectionPush *s,uint32_t id,
                                     unsigned profile,int applied)
{
    if (!s) return 0;
    if (s->fd<0 || !id || s->pending!=id || s->profile!=profile ||
        (applied!=0 && applied!=1)) {
        a90_push_revoke(s); return 0;
    }
    /* Lifetime is connection-scoped; desktop supplies its local incarnation.
     * Fixed wire lifetime 1 distinguishes this protocol from desktop IDs. */
    A90ProjectionCompletion c={1,id,id,(unsigned)applied};
    s->pending=0; s->profile=0;
    if (!a90_ipc_send(s->fd,s->pid,s->uid,&c) || !applied) {
        a90_push_revoke(s); return 0;
    }
    return 1;
}
#endif
