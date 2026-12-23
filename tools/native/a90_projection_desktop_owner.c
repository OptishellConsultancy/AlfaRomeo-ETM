#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_projection_push_receiver.h"
#include "a90_fullscreen_admit.h"
#include "a90_ilm_abi.h"
#include "a90_sidebar_policy.h"
#include "a90_stream_reconfigure.h"
#ifdef A90_INTERPOSE
#include "a90_projection_runtime.h"
#include "a90_sidebar_status.h"
#include <stdlib.h>
#include <time.h>
#endif

/* Called exclusively on the existing desktop ILM owner thread.
 * No independent ILM connection or background thread is created. */
static A90ProjectionDesktop owner={.fd=-1};
extern int ilm_getScreenResolution(uint32_t, uint32_t *, uint32_t *) __attribute__((weak));

A90IlmResult a90_owner_surface_open(int fd,pid_t pid,uid_t uid,uint64_t lifetime)
{
    return a90_desktop_open(&owner,fd,pid,uid,lifetime);
}

#ifdef A90_INTERPOSE
static int runtime_listener = -1;

static void accept_factory_worker(uint64_t now)
{
    static int configured, enabled;
    static uint64_t retry_at;
    if (!configured) {
        const char *value = getenv("A90_PROJECTION_RUNTIME");
        enabled = geteuid() == A90_HMI_UID && value && strcmp(value, "1") == 0;
        configured = 1;
    }
    if (!enabled || owner.events.closing || owner.events.lifetime == UINT64_MAX)
        return;
    if (runtime_listener < 0 && now >= retry_at) {
        runtime_listener = a90_runtime_listen();
        retry_at = now + 1000;
    }
    if (runtime_listener < 0)
        return;
    struct ucred peer;
    int fd = a90_runtime_accept(runtime_listener, A90_MEDIA_UID, &peer);
    if (fd >= 0 &&
        a90_owner_surface_open(fd, peer.pid, peer.uid, owner.events.lifetime + 1) != A90_ILM_FACTORY)
        close(fd);
}
#endif

static int dispatch_projection(uint64_t now,uint64_t budget,A90IlmResult *result)
{
    if (!result) return -1;
#ifdef A90_INTERPOSE
    if (owner.fd < 0)
        accept_factory_worker(now);
#endif
    /* Periodic owner-thread callbacks also run outside projection. */
    if (owner.fd<0) {
        if (owner.events.closing) {
            *result=a90_desktop_close(&owner);
            return *result==A90_ILM_FACTORY ? 0 : -1;
        }
        *result=A90_ILM_FACTORY;
        return 0;
    }
    int status = a90_push_receiver_step(&owner,now,budget,result);
    if (status < 0 || !owner.decoded_selection || !ilm_getScreenResolution)
        return status;
    if (now < owner.decoded_at_ms || now - owner.decoded_at_ms >= 1000) {
        owner.decoded_selection = 0;
        return status;
    }

    /* The sink probe runs before Wayland presents the buffer. Leave the
     * notice pending until ILM reports the actual 720-line AA surface. */
    SurfaceProperties surface;
    A90GeometryInput input = {.surface_id = 30, .layer_id = 300, .uncropped = 1};
    if (ilm_getScreenResolution(0, &input.panel_width, &input.panel_height) != 0 ||
        ilm_getPropertiesOfSurface(input.surface_id, &surface) != 0)
        return status;
    input.buffer_width = surface.rectangles.original_size[0];
    input.buffer_height = surface.rectangles.original_size[1];
    if (input.buffer_width != A90_FRAME_WIDTH || input.buffer_height != A90_FRAME_HEIGHT)
        return status;
    *result = a90_desktop_pixels(&owner, owner.events.lifetime, owner.decoded_selection, &input);
    owner.decoded_selection = 0;
    if (*result == A90_ILM_ROLLBACK_PENDING) {
        *result = a90_desktop_close(&owner);
        return -1;
    }
    return 1;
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

#ifdef A90_INTERPOSE
static void publish_sidebar(uint64_t now)
{
    static int directory = -1, published;
    static uint64_t next_open, next_write;
    if (runtime_listener < 0)
        return;
    if (directory < 0 && now >= next_open) {
        directory = a90_sidebar_status_open(A90_SIDEBAR_STATUS_DIR);
        next_open = now + 1000;
        if (directory >= 0)
            a90_sidebar_status_clear(directory);
    }
    if (directory < 0)
        return;
    if (a90_owner_sidebar_policy(owner.events.lifetime, owner.events.session.selection,
                                 1, 0) != A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER) {
        if (published)
            a90_sidebar_status_clear(directory);
        published = 0;
        next_write = 0;
        return;
    }
    if (now < next_write)
        return;
    next_write = now + 200;
    struct timespec wall;
    if (clock_gettime(CLOCK_REALTIME, &wall) == 0 && wall.tv_sec > 0 &&
        a90_sidebar_status_write(directory, (uint64_t)wall.tv_sec * 1000 +
                                 (uint64_t)wall.tv_nsec / 1000000)) {
        published = 1;
    } else {
        a90_sidebar_status_clear(directory);
        published = 0;
    }
}
#endif

int a90_owner_dispatch(uint64_t now, uint64_t budget, A90IlmResult *result)
{
    int status = dispatch_projection(now, budget, result);
#ifdef A90_INTERPOSE
    if (result)
        publish_sidebar(now);
#endif
    return status;
}
