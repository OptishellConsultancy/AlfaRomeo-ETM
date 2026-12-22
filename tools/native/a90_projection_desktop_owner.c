#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_projection_push_receiver.h"
#include "a90_fullscreen_admit.h"
#include "a90_sidebar_policy.h"
#include "a90_stream_reconfigure.h"

/* Called exclusively on the existing desktop ILM owner thread.
 * No independent ILM connection or background thread is created. */
static A90ProjectionDesktop owner={.fd=-1};

A90IlmResult a90_owner_surface_open(int fd,pid_t pid,uid_t uid,uint64_t lifetime)
{
    return a90_desktop_open(&owner,fd,pid,uid,lifetime);
}
int a90_owner_dispatch(uint64_t now,uint64_t budget,A90IlmResult *result)
{
    if (!result) return -1;
    /* Periodic owner-thread callbacks also run outside projection. */
    if (owner.fd<0) {
        if (owner.events.closing) {
            *result=a90_desktop_close(&owner);
            return *result==A90_ILM_FACTORY ? 0 : -1;
        }
        *result=A90_ILM_FACTORY;
        return 0;
    }
    return a90_push_receiver_step(&owner,now,budget,result);
}
/* The frame is borrowed for this owner-thread call. */
A90IlmResult a90_owner_observe_frame(uint64_t lifetime, uint64_t selection,
                                    const A90GeometryInput *input,
                                    const uint8_t *frame, size_t length,
                                    size_t stride, unsigned bytes_per_pixel)
{
    if (!input || owner.fd < 0 || owner.pending.request || owner.deadline.request ||
        owner.events.closing || !owner.events.session.active ||
        lifetime != owner.events.lifetime || !selection ||
        selection != owner.events.session.selection)
        return A90_ILM_REJECTED;

    A90GeometryInput measured = *input;
    measured.uncropped = 0;
    if (owner.events.session.profile == A90_PROFILE_WIDE)
        measured = a90_fullscreen_measure(measured, frame, length, stride,
                                          bytes_per_pixel);
    return a90_desktop_pixels(&owner, lifetime, selection, &measured);
}
A90IlmResult a90_owner_surface_close(uint64_t lifetime)
{
    if (!lifetime || lifetime != owner.events.lifetime ||
        (!owner.events.session.active && !owner.events.closing))
        return A90_ILM_REJECTED;
    return a90_desktop_close(&owner);
}
int a90_owner_poll_fd(void)
{
    return owner.fd;
}
uint64_t a90_owner_selection_token(void)
{
    return owner.events.session.selection;
}

A90SidebarPolicy a90_owner_sidebar_policy(uint64_t lifetime, uint64_t selection,
                                          int aa_foreground, int factory_interruption)
{
    if (owner.fd < 0 || owner.pending.request || owner.deadline.request)
        return A90_SIDEBAR_FACTORY;
    return a90_sidebar_policy(&owner.events, lifetime, selection,
                              aa_foreground, factory_interruption);
}
