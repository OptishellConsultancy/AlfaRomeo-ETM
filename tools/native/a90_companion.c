/*
 * A90 fullscreen companion — LD_PRELOAD integration constructor.
 *
 * Loaded into the desktop manager process via LD_PRELOAD. Interposes
 * five GStreamer/GLib imports used by h264_streaming (the desktop
 * adapter in a90_desktop_receive_adapter.c handles the two HMI
 * imports independently). On first pipeline attach and worker
 * admission, automatically reconfigures the stream to wide profile
 * and applies ILM geometry.
 *
 * First-test build: no IPC projection, no frame margin proof, no
 * sidebar suppression, no rollback on disconnect. These are added
 * in subsequent increments.
 */
#ifndef A90_INTERPOSE
#error "a90_companion.c requires -DA90_INTERPOSE"
#endif
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <pthread.h>
#include "a90_glibc_compat.h"
#include <unistd.h>
#include <stdint.h>
#include <stdatomic.h>
#include "a90_factory_bridge.h"
#include "a90_stream_reconfigure.h"
#include "a90_ilm_abi.h"

/* ------------------------------------------------------------------ */
/* Auto-wide trigger state                                            */
/* ------------------------------------------------------------------ */
static atomic_uint_least32_t submitted_id;
static atomic_int wide_done;

/* Called on the worker thread when bridge admission first opens.
 * The pipeline is in STOPPED state; the worker has not yet entered
 * its blocking g_async_queue_pop. Submit a wide reconfigure ticket
 * so the worker processes it before any factory data ticket. */
static void on_admit(void)
{
    if (atomic_load(&wide_done)) return;
    uint32_t id = a90_bridge_submit(A90_PROFILE_WIDE);
    if (id) atomic_store(&submitted_id, id);
}

/* Background thread: waits for the bridge to process the wide
 * reconfigure ticket, then applies ILM geometry directly. */
static void *wide_monitor(void *arg)
{
    (void)arg;
    /* Wait for the admission callback to submit */
    while (!atomic_load(&submitted_id))
        usleep(50000);

    uint32_t id = atomic_load(&submitted_id);
    for (int i = 0; i < 2000; i++) {
        int r = a90_bridge_take(id);
        if (r == 1) {
            /* Stream reconfigured to 1280x720. Apply ILM geometry:
             * surface source crops the 120px letterbox margins,
             * everything else is 1280x480 fullscreen. */
            ilm_surfaceSetSourceRectangle(30, 0, 120, 1280, 480);
            ilm_surfaceSetDestinationRectangle(30, 0, 0, 1280, 480);
            ilm_layerSetSourceRectangle(300, 0, 0, 1280, 480);
            ilm_layerSetDestinationRectangle(300, 0, 0, 1280, 480);
            ilm_commitChanges();
            atomic_store(&wide_done, 1);
            return NULL;
        }
        if (r != 0) return NULL;
        usleep(1000);
    }
    return NULL;
}

/* ------------------------------------------------------------------ */
/* GStreamer / GLib interposition wrappers                            */
/*                                                                    */
/* Each wrapper delegates to the corresponding factory bridge         */
/* function. The bridge's internal calls to the real GStreamer/GLib    */
/* functions go through RTLD_NEXT-resolved pointers (set by           */
/* a90_bridge_resolve), avoiding recursion.                           */
/* ------------------------------------------------------------------ */

#define EXPORT __attribute__((visibility("default")))

EXPORT int interposed_link_filtered(void *, void *, void *)
    __asm__("gst_element_link_filtered");
int interposed_link_filtered(void *a, void *b, void *c)
{
    return a90_factory_link_filtered(a, b, c);
}

EXPORT void *interposed_queue_pop(void *)
    __asm__("g_async_queue_pop");
void *interposed_queue_pop(void *q)
{
    return a90_factory_queue_pop(q);
}

EXPORT void *interposed_queue_try_pop(void *)
    __asm__("g_async_queue_try_pop");
void *interposed_queue_try_pop(void *q)
{
    return a90_factory_queue_try_pop(q);
}

EXPORT void interposed_queue_push(void *, void *)
    __asm__("g_async_queue_push");
void interposed_queue_push(void *q, void *t)
{
    a90_factory_queue_push(q, t);
}

EXPORT void interposed_object_unref(void *)
    __asm__("gst_object_unref");
void interposed_object_unref(void *p)
{
    a90_factory_object_unref(p);
}

/* ------------------------------------------------------------------ */
/* Constructor                                                        */
/* ------------------------------------------------------------------ */

__attribute__((constructor))
static void a90_companion_init(void)
{
    a90_bridge_resolve();
    a90_bridge_on_admit(on_admit);

    pthread_t tid;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    pthread_create(&tid, &attr, wide_monitor, NULL);
    pthread_attr_destroy(&attr);
}
