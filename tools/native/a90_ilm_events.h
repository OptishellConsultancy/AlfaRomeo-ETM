#ifndef A90_ILM_EVENTS_H
#define A90_ILM_EVENTS_H
#include "a90_ilm_session.h"

/* Isolated owner-thread adapter. Lifetime is a monotonically increasing
 * surface incarnation, not the reusable numeric ILM surface ID.
 * No transport or independent pixel measurement is implemented here. */
typedef struct {
    A90IlmSession session;
    uint64_t lifetime;
    int closing;
} A90IlmEvents;

static inline A90IlmResult a90_events_open(A90IlmEvents *e, uint64_t lifetime)
{
    if (!e || lifetime <= e->lifetime || e->closing || e->session.active)
        return A90_ILM_REJECTED;
    A90IlmResult r = a90_ilm_begin(&e->session, lifetime);
    if (r == A90_ILM_FACTORY) e->lifetime = lifetime;
    return r;
}

static inline A90IlmResult a90_events_ack(A90IlmEvents *e, uint64_t lifetime,
                                         uint64_t selection, uint32_t profile)
{
    if (!e || e->closing || lifetime != e->lifetime)
        return A90_ILM_REJECTED;
    return a90_ilm_acknowledge(&e->session, lifetime, selection, profile);
}

static inline A90IlmResult a90_events_pixels(A90IlmEvents *e, uint64_t lifetime,
                                            uint64_t selection,
                                            const A90GeometryInput *input)
{
    if (!e || e->closing || lifetime != e->lifetime || !input ||
        input->surface_id != 30 || input->layer_id != 300)
        return A90_ILM_REJECTED;
    return a90_ilm_observe(&e->session, lifetime, selection, input);
}

/* Caller must not destroy or replace the surface until FACTORY is returned.
 * Retry on the same live ILM connection if rollback is pending. */
static inline A90IlmResult a90_events_close(A90IlmEvents *e, uint64_t lifetime)
{
    if (!e || !lifetime || lifetime != e->lifetime ||
        (!e->session.active && !e->closing))
        return A90_ILM_REJECTED;
    e->closing = 1;
    A90IlmResult r = a90_ilm_end(&e->session, lifetime);
    if (r == A90_ILM_FACTORY) e->closing = 0;
    return r;
}
#endif
