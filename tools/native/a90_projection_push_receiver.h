#ifndef A90_PROJECTION_PUSH_RECEIVER_H
#define A90_PROJECTION_PUSH_RECEIVER_H
#include "a90_projection_desktop.h"
#include "a90_projection_selection.h"

/* Dedicated connection per surface incarnation. Call on readable and timer
 * events; no desktop request packets are emitted in this protocol. */
static inline int a90_push_receiver_step(A90ProjectionDesktop *s,
    uint64_t now,uint64_t budget,A90IlmResult *result)
{
    if (!s || !result) return -1;
    if (s->fd<0 || s->events.closing) goto fail;
    if (a90_deadline_check(&s->deadline,&s->events,&s->pending,now,result)<0)
        goto closed;
    if (!a90_ipc_peer(s->fd,s->pid,s->uid)) goto fail;
    uint8_t buf[A90_PROJECTION_WIRE_SIZE];
    ssize_t n=recv(s->fd,buf,sizeof buf,MSG_DONTWAIT|MSG_TRUNC);
    if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR))
        return 0;
    if (n==A90_SELECTION_SIZE) {
        uint32_t id; unsigned profile;
        if (a90_frame_notice_decode(buf,(size_t)n,&id)) {
            *result = s->events.session.wide ? A90_ILM_WIDE : A90_ILM_FACTORY;
            const uint64_t selection = (uint64_t)id * 2;
            if (!s->pending.request && !s->deadline.request &&
                s->events.session.active && s->events.session.profile == 2 &&
                selection == s->events.session.selection) {
                s->decoded_selection = selection;
                s->decoded_at_ms = now;
            }
            return 1;
        }
        if (!budget || s->pending.request || s->deadline.request ||
            !s->events.session.active ||
            !a90_selection_decode(buf,(size_t)n,&id,&profile) ||
            id<=s->next_request) goto fail;
        s->decoded_selection=0;
        /* Restore old geometry before accepting evidence for new selection. */
        *result=a90_events_ack(&s->events,s->events.lifetime,(uint64_t)id*2-1,0);
        if (*result!=A90_ILM_FACTORY) goto fail;
        s->pending=(A90ProjectionAck){s->events.lifetime,id,id,profile};
        s->next_request=id;
        if (!a90_deadline_arm(&s->deadline,&s->pending,now,budget)) goto fail;
        return 1;
    }
    if (n==A90_PROJECTION_WIRE_SIZE) {
        A90ProjectionCompletion c;
        if (!a90_projection_decode(buf,(size_t)n,&c) ||
            c.lifetime!=1 || !s->pending.request ||
            c.request!=s->pending.request || c.selection!=s->pending.selection)
            goto fail;
        /* Selection was already invalidated above; apply the trusted
         * terminal profile only through the session controller. */
        uint32_t profile=s->pending.profile;
        uint64_t selection=s->pending.selection;
        s->pending.request=0; s->deadline.request=0;
        if (!c.applied) goto fail;
        *result=a90_events_ack(&s->events,s->events.lifetime,selection*2,profile);
        if (*result!=A90_ILM_FACTORY) goto fail;
        return 1;
    }
fail:
    *result=a90_desktop_close(s);
    return -1;
closed:
    close(s->fd); s->fd=-1; s->deadline.request=0;
    return -1;
}
#endif
