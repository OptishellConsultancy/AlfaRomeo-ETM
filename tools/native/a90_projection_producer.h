#ifndef A90_PROJECTION_PRODUCER_H
#define A90_PROJECTION_PRODUCER_H
#include "a90_projection_request.h"

typedef struct {
    A90ProjectionAck pending;
    uint64_t lifetime, selection;
} A90ProjectionProducer;

/* One authenticated connection, one owner, one outstanding request.
 * Reset only on a new authenticated connection after factory admission
 * has been revoked. Never use a desktop request to select phone caps. */
static inline int a90_producer_receive(int fd,pid_t pid,uid_t uid,
    A90ProjectionProducer *s,uint32_t actual_profile)
{
    uint8_t buf[A90_PROJECTION_WIRE_SIZE];
    A90ProjectionAck p;
    if (!s || s->pending.request || !a90_ipc_peer(fd,pid,uid))
        return -1;
    ssize_t n=recv(fd,buf,sizeof buf,MSG_DONTWAIT|MSG_TRUNC);
    if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR))
        return 0;
    if (n!=(ssize_t)sizeof buf || !a90_request_decode(buf,sizeof buf,&p))
        return -1;
    if (p.lifetime<s->lifetime ||
        (p.lifetime==s->lifetime && p.selection<=s->selection))
        return -1;
    s->lifetime=p.lifetime;
    s->selection=p.selection;
    if (p.profile!=actual_profile) {
        A90ProjectionCompletion c={p.lifetime,p.selection,p.request,0};
        if (!a90_ipc_send(fd,pid,uid,&c)) return -1;
        return -1;
    }
    s->pending=p;
    return 1;
}

/* Call only with a terminal result for the same factory worker operation.
 * On failure caller must revoke factory admission and close the channel.
 * Pending/unknown worker results must never be passed as success. */
static inline int a90_producer_complete(int fd,pid_t pid,uid_t uid,
    A90ProjectionProducer *s,uint64_t lifetime,uint64_t selection,
    uint32_t request,uint32_t actual_profile,int applied)
{
    if (!s || !request || s->pending.request!=request ||
        s->pending.lifetime!=lifetime || s->pending.selection!=selection ||
        (applied!=0 && applied!=1)) return -1;
    A90ProjectionCompletion c={lifetime,selection,request,
        applied==1 && actual_profile==s->pending.profile};
    s->pending.request=0;
    if (!a90_ipc_send(fd,pid,uid,&c)) return -1;
    return c.applied ? 1 : 0;
}
#endif
