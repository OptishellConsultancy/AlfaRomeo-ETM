/*
 * A90 fullscreen companion — LD_PRELOAD integration constructor.
 *
 * Loaded into the desktop manager process via LD_PRELOAD. Interposes
 * five GStreamer/GLib imports used by h264_streaming (the desktop
 * adapter in a90_desktop_receive_adapter.c handles the two HMI
 * imports independently). Projection lifecycle and geometry changes are
 * handled by the desktop owner when its native callbacks are connected.
 */
#ifndef A90_INTERPOSE
#error "a90_companion.c requires -DA90_INTERPOSE"
#endif
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_glibc_compat.h"
#include "a90_factory_bridge.h"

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
}
