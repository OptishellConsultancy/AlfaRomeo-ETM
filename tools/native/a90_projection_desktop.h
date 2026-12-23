#ifndef A90_PROJECTION_DESKTOP_H
#define A90_PROJECTION_DESKTOP_H
#include "a90_projection_request.h"
#include "a90_projection_receiver.h"

/* Initialize once with fd=-1. All operations on the existing ILM owner.
 * Native event registration and independent pixel acquisition are external. */
typedef struct {
    A90IlmEvents events;
    A90ProjectionAck pending;
    A90ProjectionDeadline deadline;
    int fd;
    pid_t pid;
    uid_t uid;
    uint32_t next_request;
    uint64_t next_selection;
    uint64_t decoded_selection;
    uint64_t decoded_at_ms;
} A90ProjectionDesktop;

static inline A90IlmResult a90_desktop_close(A90ProjectionDesktop *s)
{
    if (!s) return A90_ILM_REJECTED;
    if (s->fd>=0) close(s->fd);
    s->fd=-1;
    s->deadline.request=0;
    s->decoded_selection=0;
    return a90_ipc_disconnect(&s->events,&s->pending);
}

/* Successful open transfers socket ownership. Never replace a live
 * connection or surface with pending restoration. */
static inline A90IlmResult a90_desktop_open(A90ProjectionDesktop *s,
    int fd,pid_t pid,uid_t uid,uint64_t lifetime)
{
    if (!s || s->fd>=0 || s->pending.request || s->deadline.request ||
        !a90_ipc_peer(fd,pid,uid)) return A90_ILM_REJECTED;
    A90IlmResult r=a90_events_open(&s->events,lifetime);
    if (r!=A90_ILM_FACTORY) return r;
    s->fd=fd; s->pid=pid; s->uid=uid;
    /* Worker identities are scoped to the authenticated connection. */
    s->next_request=0;
    s->next_selection=0;
    return r;
}

static inline int a90_desktop_select(A90ProjectionDesktop *s,
    uint32_t profile,uint64_t now,uint64_t budget,A90IlmResult *result)
{
    if (!s || !result || s->fd<0 || s->pending.request ||
        s->deadline.request || s->next_request==UINT32_MAX ||
        s->next_selection==UINT64_MAX) return 0;
    A90ProjectionAck p={s->events.lifetime,s->next_selection+1,
                        s->next_request+1,profile};
    int rc=a90_request_publish(s->fd,s->pid,s->uid,&s->events,
        &s->pending,&s->deadline,&p,now,budget,result);
    if (rc==1) {
        s->next_selection=p.selection;
        s->next_request=p.request;
    } else if (rc<0) {
        close(s->fd); s->fd=-1;
    }
    return rc;
}

static inline int a90_desktop_step(A90ProjectionDesktop *s,uint64_t now,
                                   A90IlmResult *result)
{
    if (!s) return -1;
    return a90_receiver_step(&s->fd,s->pid,s->uid,&s->deadline,
                             &s->events,&s->pending,now,result);
}

static inline A90IlmResult a90_desktop_pixels(A90ProjectionDesktop *s,
    uint64_t lifetime,uint64_t selection,const A90GeometryInput *input)
{
    if (!s || s->fd<0 || s->pending.request || s->deadline.request)
        return A90_ILM_REJECTED;
    return a90_events_pixels(&s->events,lifetime,selection,input);
}
#endif
