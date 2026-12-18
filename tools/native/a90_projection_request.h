#ifndef A90_PROJECTION_REQUEST_H
#define A90_PROJECTION_REQUEST_H
#include "a90_projection_deadline.h"

/* Desktop owner allocates identifiers; the producer must echo them
 * unchanged in its terminal completion. Request profile is 1 or 2.
 * Separate request magic prevents a completion being treated as a request. */
static inline int a90_request_encode(uint8_t *buf,size_t n,
                                     const A90ProjectionAck *p)
{
    if (!p || (p->profile!=1 && p->profile!=2)) return 0;
    A90ProjectionCompletion c={p->lifetime,p->selection,p->request,0};
    if (!a90_projection_encode(buf,n,&c)) return 0;
    buf[2]='R';
    buf[24]=(uint8_t)p->profile;
    return 1;
}
static inline int a90_request_decode(const uint8_t *buf,size_t n,
                                     A90ProjectionAck *p)
{
    if (!buf || !p || n!=A90_PROJECTION_WIRE_SIZE ||
        buf[2]!='R' || (buf[24]!=1 && buf[24]!=2)) return 0;
    uint8_t copy[A90_PROJECTION_WIRE_SIZE];
    for (size_t i=0;i<n;i++) copy[i]=buf[i];
    copy[2]='P'; copy[24]=0;
    A90ProjectionCompletion c;
    if (!a90_projection_decode(copy,n,&c)) return 0;
    A90ProjectionAck decoded={c.lifetime,c.selection,c.request,buf[24]};
    *p=decoded;
    return 1;
}
/* Publish only on the owner thread, after authenticating the peer.
 * A failed send revokes the session; caller closes the channel. */
static inline int a90_request_publish(int fd,pid_t pid,uid_t uid,
    A90IlmEvents *e,A90ProjectionAck *pending,A90ProjectionDeadline *d,
    const A90ProjectionAck *request,uint64_t now,uint64_t budget,
    A90IlmResult *result)
{
    uint8_t buf[A90_PROJECTION_WIRE_SIZE];
    if (!e || !pending || !d || !request || !result ||
        pending->request || d->request || e->closing ||
        !e->session.active || request->lifetime!=e->lifetime ||
        request->selection<=e->session.selection || !budget ||
        !a90_request_encode(buf,sizeof buf,request)) return 0;
    *pending=*request;
    if (!a90_deadline_arm(d,pending,now,budget) ||
        !a90_ipc_peer(fd,pid,uid) ||
        send(fd,buf,sizeof buf,MSG_DONTWAIT|MSG_NOSIGNAL)!=(ssize_t)sizeof buf) {
        d->request=0;
        *result=a90_ipc_disconnect(e,pending);
        return -1;
    }
    return 1;
}
#endif
