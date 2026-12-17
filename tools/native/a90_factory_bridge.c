#include "a90_factory_bridge.h"
#include "a90_stream_reconfigure.h"
#include <pthread.h>
#include <stddef.h>

/* Verified export names of stock A90. These references are resolved by the
 * factory loader; host tests supply the same symbols. */
extern void *factory_pipeline __asm__("_ZN14h264_streaming10m_pipelineE");
extern void *factory_source __asm__("_ZN14h264_streaming5m_srcE");
extern void *factory_parser __asm__("_ZN14h264_streaming7m_parseE");
extern void *factory_sink __asm__("_ZN14h264_streaming11m_videoSinkE");
extern void *factory_caps __asm__("_ZN14h264_streaming12m_parserCapsE");
extern void *factory_queue __asm__("_ZN14h264_streaming13m_TicketQueueE");

extern int gst_element_link_filtered(void *, void *, void *);
extern void gst_object_unref(void *);
extern void *g_async_queue_pop(void *);
extern void *g_async_queue_try_pop(void *);
extern void g_async_queue_push(void *, void *);

/* The lock is never held while waiting for a queue pop. All admission,
 * teardown and dispatch are serialized; the bridge-owned ticket is not
 * passed to native dispatch or the native C++ delete path. */
static pthread_mutex_t guard = PTHREAD_MUTEX_INITIALIZER;
static A90Stream stream;
static A90Ticket request;
static void *active_queue;
static void *ticket_queue;
static uint32_t next_id;
static int open, enqueued, outstanding, completion;

static void lock(void)
{
    if (pthread_mutex_lock(&guard) != 0)
        __builtin_trap();
}
static void unlock(void)
{
    if (pthread_mutex_unlock(&guard) != 0)
        __builtin_trap();
}

static void close_admission(void)
{
    open = 0;
    if (outstanding)
        completion = A90_REJECTED;
}

int a90_factory_link_filtered(void *source, void *parser, void *caps)
{
    if (source != factory_source || parser != factory_parser || caps != factory_caps)
        return gst_element_link_filtered(source, parser, caps);
    lock();
    int attached = 0;
    if (!stream.pipeline && !enqueued) {
        active_queue = NULL;
        open = 0;
        attached = a90_stream_attach_factory(&stream, factory_pipeline,
                                             source, parser, factory_sink, caps);
    }
    unlock();
    /* Unrecognized/malformed geometry and failed attach remain factory-owned. */
    return attached ? 1 : gst_element_link_filtered(source, parser, caps);
}

uint32_t a90_bridge_submit(unsigned profile)
{
    if (profile != A90_PROFILE_SMALL && profile != A90_PROFILE_WIDE)
        return 0;
    lock();
    if (!open || !active_queue || !stream.pipeline || outstanding || enqueued
        || next_id == UINT32_MAX) {
        unlock();
        return 0;
    }
    request.id = ++next_id;
    request.type = A90_TICKET_RECONFIGURE;
    request.buffer = NULL;
    request.profile = profile;
    outstanding = enqueued = 1;
    completion = A90_NOT_HANDLED;
    ticket_queue = active_queue;
    /* Admission and publication are atomic relative to the shutdown push. */
    g_async_queue_push(ticket_queue, &request);
    uint32_t id = request.id;
    unlock();
    return id;
}

int a90_bridge_take(uint32_t id)
{
    lock();
    int result = -2;
    if (outstanding && id == request.id) {
        result = completion;
        if (result != A90_NOT_HANDLED)
            outstanding = 0;
    }
    unlock();
    return result;
}

/* Must hold guard. The embedded ticket is never released by factory delete.
 * Even a previously acknowledged cancellation occupies the ticket until its
 * exact pointer is removed from the actual queue. */
static int consume(void *queue, void *ticket, int worker)
{
    if (ticket != &request || !enqueued || queue != ticket_queue)
        return 0;
    if (outstanding && completion == A90_NOT_HANDLED)
        completion = worker && open && queue == active_queue
            ? a90_stream_dispatch(&stream, &request) : A90_REJECTED;
    enqueued = 0;
    ticket_queue = NULL;
    return 1;
}

void *a90_factory_queue_pop(void *queue)
{
    lock();
    /* Only the first real blocking factory worker pop opens admission. */
    if (stream.pipeline && !active_queue && queue && queue == factory_queue) {
        active_queue = queue;
        open = 1;
    }
    unlock();
    for (;;) {
        void *ticket = g_async_queue_pop(queue);
        lock();
        int consumed = consume(queue, ticket, 1);
        if (!consumed && queue == active_queue && ticket
            && ((A90Ticket *)ticket)->type == 6)
            close_admission();
        unlock();
        if (!consumed)
            return ticket;
    }
}

void *a90_factory_queue_try_pop(void *queue)
{
    lock();
    if (queue == active_queue)
        close_admission();
    unlock();
    for (;;) {
        void *ticket = g_async_queue_try_pop(queue);
        lock();
        int consumed = consume(queue, ticket, 0);
        unlock();
        if (!consumed)
            return ticket;
    }
}

void a90_factory_queue_push(void *queue, void *ticket)
{
    lock();
    if (stream.pipeline && ticket && ((queue == active_queue)
        || (!active_queue && queue && queue == factory_queue))
        && ((A90Ticket *)ticket)->type == 6) {
        active_queue = queue;
        close_admission();
    }
    g_async_queue_push(queue, ticket);
    unlock();
}

void a90_factory_object_unref(void *object)
{
    lock();
    if (object && object == stream.pipeline) {
        close_admission();
        active_queue = NULL;
        a90_stream_reset(&stream);
    }
    unlock();
    gst_object_unref(object);
}
