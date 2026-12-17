#ifndef A90_STREAM_RECONFIGURE_H
#define A90_STREAM_RECONFIGURE_H

#include <stdint.h>

/* The existing A90 worker owns pipeline state. All operations below are
 * serialized on that owner; callers must not invoke them concurrently.
 * Pointers are borrowed from the pipeline until its destruction. */
typedef struct {
    void *pipeline;
    void *filter;
    void *overlay;
    unsigned profile;
    void *fallback_caps; /* owned reference; released by reset */
} A90Stream;

typedef struct {
    uint32_t id;
    uint32_t type;
    void *buffer;
    uint32_t profile;
} A90Ticket;

enum {
    A90_TICKET_RECONFIGURE = 7,
    A90_PROFILE_SMALL = 1,
    A90_PROFILE_WIDE = 2
};

typedef enum {
    A90_NOT_HANDLED = 0,
    A90_APPLIED = 1,
    A90_REJECTED = -1
} A90Result;

/* Called during factory pipeline construction instead of link_filtered.
 * source and parser are already owned by pipeline and are not yet linked.
 * Returns 1 on success, 0 on failure (no filter left in pipeline).
 * On success the context borrows the explicit capsfilter until destruction. */
int a90_stream_attach(A90Stream *stream, void *pipeline, void *source,
                      void *parser, void *overlay);

/* Factory-facing attach: accepts the original single 800x480 H.264 caps.
 * Retains an owned reference and restores this exact object on fallback.
 * Caller retains its own reference. */
int a90_stream_attach_factory(A90Stream *stream, void *pipeline, void *source,
                              void *parser, void *overlay, void *factory_caps);

/* Called exclusively in the existing worker dispatch. No ticket ownership
 * transfer: the original worker releases each ticket normally. Type 7 carries
 * a profile in the ticket itself, not mutable producer-owned global geometry.
 * Profile changes require NULL state; same-profile acknowledgement is a no-op. */
A90Result a90_stream_dispatch(A90Stream *stream, const A90Ticket *ticket);

/* Clear borrowed handles on the worker shutdown/teardown path, before
 * the pipeline releases the elements. Releases the retained caps reference,
 * not the borrowed pipeline objects. */
void a90_stream_reset(A90Stream *stream);

#endif
