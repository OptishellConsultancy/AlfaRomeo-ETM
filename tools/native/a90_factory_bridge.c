#include "a90_factory_bridge.h"
#include "a90_stream_reconfigure.h"
#include <pthread.h>
#include <stddef.h>
#ifdef A90_DECODED_IPC
#include "a90_decoded_buffer.h"
extern int a90_projection_publish_frame(uint32_t id);
extern int a90_projection_prepare_runtime(void);
extern int a90_projection_runtime_submit(uint32_t, unsigned);
extern int a90_projection_runtime_complete(uint32_t, unsigned, int);
extern void a90_projection_runtime_revoke(void);
#endif

/* Verified export names of stock A90. These references are resolved by the
 * factory loader; host tests supply the same symbols. */
extern void *factory_pipeline __asm__("_ZN14h264_streaming10m_pipelineE");
extern void *factory_source __asm__("_ZN14h264_streaming5m_srcE");
extern void *factory_parser __asm__("_ZN14h264_streaming7m_parseE");
extern void *factory_sink __asm__("_ZN14h264_streaming11m_videoSinkE");
extern void *factory_caps __asm__("_ZN14h264_streaming12m_parserCapsE");
extern void *factory_queue __asm__("_ZN14h264_streaming13m_TicketQueueE");

#ifdef A90_INTERPOSE
#include <dlfcn.h>
#include <stdlib.h>
#include "a90_glibc_compat.h"
static int (*gst_element_link_filtered)(void *, void *, void *);
static void (*gst_object_unref)(void *);
static void *(*g_async_queue_pop)(void *);
static void *(*g_async_queue_try_pop)(void *);
static void (*g_async_queue_push)(void *, void *);
#else
extern int gst_element_link_filtered(void *, void *, void *);
extern void gst_object_unref(void *);
extern void *g_async_queue_pop(void *);
extern void *g_async_queue_try_pop(void *);
extern void g_async_queue_push(void *, void *);
#endif
extern uint64_t gst_util_get_timestamp(void);
extern int usleep(unsigned);
extern void h264StreamingPlay(void);
extern void h264StreamingStop(void);
extern void h264StreamingPushData(unsigned char *, unsigned);


/* The lock is never held while waiting for a queue pop. All admission,
 * teardown and dispatch are serialized; the bridge-owned ticket is not
 * passed to native dispatch or the native C++ delete path. */
static pthread_mutex_t guard = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t producer = PTHREAD_MUTEX_INITIALIZER;
static A90Stream stream;
static A90Ticket request;
static void *active_queue;
static void *ticket_queue;
static uint32_t next_id;
static int open, enqueued, outstanding, completion;
static uint32_t gate_request;
static unsigned gate_profile;
static uint64_t gate_started;
#ifdef A90_DECODED_IPC
static uint32_t frame_selection, published_selection;
static uint64_t next_frame_check;
#endif
static int (*completion_observer)(uint32_t, unsigned, int);
static int (*submission_observer)(uint32_t, unsigned);
static void (*revocation_observer)(void);
#ifdef A90_INTERPOSE
static void (*on_admit)(void);
#endif

/* The worker and producer use the same publication-time deadline. */
#define ACK_NS UINT64_C(500000000)

static int gate_expired(void)
{
    return gst_util_get_timestamp() - gate_started >= ACK_NS;
}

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

static void producer_lock(void)
{
    if (pthread_mutex_lock(&producer) != 0)
        __builtin_trap();
}
static void producer_unlock(void)
{
    if (pthread_mutex_unlock(&producer) != 0)
        __builtin_trap();
}

/* guard held. A pending producer request is abandoned, but its embedded
 * queue item remains reserved until physically removed. */
static void reset_gate(void)
{
    if (gate_request && outstanding && request.id == gate_request) {
        completion = A90_REJECTED;
        outstanding = 0;
    }
    gate_request = 0;
    gate_profile = 0;
#ifdef A90_DECODED_IPC
    frame_selection = 0;
#endif
}

#ifdef A90_DECODED_IPC
static uint32_t begin_frame(void *sink)
{
    if (pthread_mutex_trylock(&producer) != 0)
        return 0;
    if (pthread_mutex_trylock(&guard) != 0) {
        producer_unlock();
        return 0;
    }
    uint64_t now = gst_util_get_timestamp();
    uint32_t selection = 0;
    if (open && submission_observer && stream.overlay == sink && gate_profile == A90_PROFILE_WIDE &&
        frame_selection != published_selection && now >= next_frame_check) {
        selection = frame_selection;
        next_frame_check = now + UINT64_C(100000000);
    }
    unlock();
    producer_unlock();
    return selection;
}

static void finish_frame(void *sink, uint32_t selection)
{
    if (pthread_mutex_trylock(&producer) != 0)
        return;
    if (pthread_mutex_trylock(&guard) != 0) {
        producer_unlock();
        return;
    }
    if (open && stream.overlay == sink && gate_profile == A90_PROFILE_WIDE &&
        frame_selection == selection && published_selection != selection &&
        a90_projection_publish_frame(selection))
        published_selection = selection;
    unlock();
    producer_unlock();
}
#endif

static void close_admission(void)
{
    open = 0;
    reset_gate();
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
#ifdef A90_DECODED_IPC
        if (attached)
            (void)a90_watch_decoded_sink(factory_sink, begin_frame, finish_frame);
#endif
    }
    unlock();
    /* Unrecognized/malformed geometry and failed attach remain factory-owned. */
    return attached ? 1 : gst_element_link_filtered(source, parser, caps);
}

static uint32_t submit_locked(unsigned profile)
{
    if (profile != A90_PROFILE_SMALL && profile != A90_PROFILE_WIDE)
        return 0;
    if (!open || !active_queue || !stream.pipeline || outstanding || enqueued
        || next_id == UINT32_MAX) {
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
    return request.id;
}

uint32_t a90_bridge_submit(unsigned profile)
{
    producer_lock();
    lock();
    uint32_t id = submit_locked(profile);
    unlock();
    producer_unlock();
    return id;
}

int a90_bridge_take(uint32_t id)
{
    lock();
    int result = -2;
    if (outstanding && id == request.id && id != gate_request) {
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
            && (gate_request != request.id || !gate_expired())
            ? a90_stream_dispatch(&stream, &request) : A90_REJECTED;
    enqueued = 0;
    ticket_queue = NULL;
    return 1;
}

void *a90_factory_queue_pop(void *queue)
{
    int notify = 0;
    lock();
    /* Only the first real blocking factory worker pop opens admission. */
    if (stream.pipeline && !active_queue && queue && queue == factory_queue) {
        active_queue = queue;
        open = 1;
        notify = 1;
    }
    unlock();
#ifdef A90_INTERPOSE
    if (notify && on_admit) on_admit();
#else
    (void)notify;
#endif
    for (;;) {
        void *ticket = g_async_queue_pop(queue);
        int shutdown = ticket && ((A90Ticket *)ticket)->type == 6;
        if (shutdown) producer_lock();
        lock();
        int consumed = consume(queue, ticket, 1);
        int revoked = !consumed && queue == active_queue && shutdown && open;
        if (revoked) close_admission();
        unlock();
        if (shutdown) {
            if (revoked && revocation_observer) revocation_observer();
            producer_unlock();
        }
        if (!consumed)
            return ticket;
    }
}

void *a90_factory_queue_try_pop(void *queue)
{
    producer_lock();
    lock();
    int revoked = queue && queue == active_queue;
    if (revoked)
        close_admission();
    unlock();
    if (revoked && revocation_observer) revocation_observer();
    producer_unlock();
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
    /* A normal producer call can synchronously push a legacy ticket.
     * Only type 6 takes the outer generation barrier. */
    int shutdown = ticket && ((A90Ticket *)ticket)->type == 6;
    if (shutdown)
        producer_lock();
    lock();
    int revoked = stream.pipeline && shutdown && ((queue == active_queue)
        || (!active_queue && queue && queue == factory_queue));
    if (revoked) {
        active_queue = queue;
        close_admission();
    }
    g_async_queue_push(queue, ticket);
    unlock();
    if (shutdown) {
        if (revoked && revocation_observer) revocation_observer();
        producer_unlock();
    }
}

void a90_factory_object_unref(void *object)
{
    lock();
    int tracked = object && object == stream.pipeline;
    unlock();
    if (tracked)
        producer_lock();
    lock();
    int revoked = object && object == stream.pipeline;
    if (revoked) {
        close_admission();
        active_queue = NULL;
        a90_stream_reset(&stream);
    }
    unlock();
    if (tracked && revoked && revocation_observer) revocation_observer();
    gst_object_unref(object);
    if (tracked)
        producer_unlock();
}


/* Register before selection; NULL restores the original offline gate.
 * No observer replacement during an active selection or admitted stream. */
int a90_bridge_set_completion_observer(int (*observer)(uint32_t, unsigned, int))
{
    producer_lock();
    lock();
    int ok = !gate_request && !gate_profile && !outstanding && !enqueued;
    if (ok && !submission_observer) completion_observer = observer;
    else ok = 0;
    unlock();
    producer_unlock();
    return ok;
}

/* Install both observers atomically before starting a projection session.
 * Callbacks are nonblocking and non-reentrant, under the producer barrier.
 * Terminal completion also holds the queue guard. */
int a90_bridge_set_observers(int (*submit)(uint32_t, unsigned),
                             int (*complete)(uint32_t, unsigned, int),
                             void (*revoke)(void))
{
    if (!!submit != !!complete || !!submit != !!revoke) return 0;
    producer_lock();
    lock();
    int ok = !gate_request && !gate_profile && !outstanding && !enqueued;
    if (ok) {
        submission_observer = submit;
        completion_observer = complete;
        revocation_observer = revoke;
    }
    unlock();
    producer_unlock();
    return ok;
}

/* Ack deadline is deliberately bounded below the factory three-second
 * StartVideoStream semaphore wait. Clock is the target GStreamer monotonic
 * timestamp; sleep is the existing factory runtime import. */
static int accept(unsigned profile)
{
    producer_lock();
    lock();
    reset_gate();
    gate_started = gst_util_get_timestamp();
    /* Reserve the next identity while the producer barrier is held.
     * Do not invoke external code under the queue guard. Revalidate the
     * reservation after returning, before publishing any worker ticket. */
    uint32_t reserved = next_id == UINT32_MAX ? 0 : next_id + 1;
    unlock();
    int published = submission_observer && reserved &&
        submission_observer(reserved, profile) == 1;
    /* The stock stream does not require geometry changes on the desktop.
     * Keep its local worker acknowledgement even if the IPC peer is gone. */
    int allowed = !submission_observer || published || profile == A90_PROFILE_SMALL;
    lock();
    uint32_t id = allowed && reserved && next_id == reserved - 1 &&
        !gate_expired() ? submit_locked(profile) : 0;
    gate_request = id;
    unlock();
    if (!id && published && completion_observer)
        completion_observer(reserved, profile, 0);
    producer_unlock();
    if (!id)
        return 0;

    for (;;) {
        producer_lock();
        lock();
        if (gate_request != id || !open || !outstanding || request.id != id) {
            unlock();
            producer_unlock();
            return 0;
        }
        if (gate_expired()) {
            reset_gate();
            unlock();
            if (published && completion_observer)
                completion_observer(id, profile, 0);
            producer_unlock();
            return 0;
        }
        if (completion != A90_NOT_HANDLED) {
            /* Validate and publish under the same queue guard. Observers
             * must be nonblocking and must not reenter any bridge API.
             * The deadline bounds worker completion, not socket delivery. */
            int ok = completion == A90_APPLIED && stream.pipeline
                && stream.profile == profile;
            outstanding = 0;
            if (completion_observer && (!submission_observer || published)) {
                int delivered = completion_observer(id, profile, ok) == 1;
                if (!submission_observer || profile == A90_PROFILE_WIDE)
                    ok = delivered && ok;
            }
            gate_request = 0;
            gate_profile = ok ? profile : 0;
#ifdef A90_DECODED_IPC
            frame_selection = ok && profile == A90_PROFILE_WIDE ? id : 0;
            next_frame_check = 0;
#endif
            unlock();
            producer_unlock();
            return ok;
        }
        unlock();
        producer_unlock();
        usleep(1000);
    }
}

/* producer held; guard is not held during forwarding, because the original
 * streaming function synchronously calls the factory queue push hook. */
static int ready(void)
{
    lock();
    int ok = open && stream.pipeline && gate_profile && stream.profile == gate_profile;
    unlock();
    return ok;
}

int a90_aap_control(unsigned op)
{
    if (op == A90_PROFILE_SMALL || op == A90_PROFILE_WIDE)
        return accept(op);
    producer_lock();
    int ok = 0;
#ifdef A90_DECODED_IPC
    if (op == 6) {
        if (!submission_observer && !completion_observer && !revocation_observer) {
            submission_observer = a90_projection_runtime_submit;
            completion_observer = a90_projection_runtime_complete;
            revocation_observer = a90_projection_runtime_revoke;
        }
        ok = a90_projection_prepare_runtime();
        producer_unlock();
        return ok;
    }
#endif
    if (op == 0 || op == 5) {
        ok = ready();
        if (ok && op == 0)
            h264StreamingPlay();
    } else if (op == 3 || op == 4) {
        lock();
        reset_gate();
        unlock();
        if (revocation_observer) revocation_observer();
        ok = op == 4;
    }
    producer_unlock();
    return ok;
}

int a90_aap_push(unsigned char *data, unsigned length)
{
    producer_lock();
    int ok = data && length && ready();
    if (ok)
        h264StreamingPushData(data, length);
    producer_unlock();
    return ok;
}

void a90_aap_stop(void)
{
    producer_lock();
    lock();
    reset_gate();
    unlock();
    if (revocation_observer) revocation_observer();
    h264StreamingStop();
    producer_unlock();
}

#ifdef A90_INTERPOSE
void a90_bridge_resolve(void)
{
    gst_element_link_filtered = dlsym(RTLD_NEXT, "gst_element_link_filtered");
    gst_object_unref = dlsym(RTLD_NEXT, "gst_object_unref");
    g_async_queue_pop = dlsym(RTLD_NEXT, "g_async_queue_pop");
    g_async_queue_try_pop = dlsym(RTLD_NEXT, "g_async_queue_try_pop");
    g_async_queue_push = dlsym(RTLD_NEXT, "g_async_queue_push");
    if (!gst_element_link_filtered || !gst_object_unref ||
        !g_async_queue_pop || !g_async_queue_try_pop || !g_async_queue_push)
        abort();
}

void a90_bridge_on_admit(void (*cb)(void)) { on_admit = cb; }

int a90_bridge_admitted(void)
{
    lock();
    int r = open && stream.pipeline && !enqueued && !outstanding;
    unlock();
    return r;
}
#endif
