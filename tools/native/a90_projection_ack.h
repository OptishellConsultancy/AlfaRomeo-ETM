#ifndef A90_PROJECTION_ACK_H
#define A90_PROJECTION_ACK_H
#include "a90_ilm_events.h"

/* Owner-thread receiver. Transport must authenticate the producer and
 * correlate its completion with the outstanding request before calling.
 * This is not an IPC implementation. */
typedef struct {
    uint64_t lifetime, selection;
    uint32_t request, profile;
} A90ProjectionAck;

static inline A90IlmResult a90_projection_complete(
    A90IlmEvents *events, A90ProjectionAck *pending,
    uint64_t lifetime, uint64_t selection, uint32_t request,
    int applied)
{
    if (!events || !pending || !request || !lifetime || !selection ||
        pending->request != request || pending->lifetime != lifetime ||
        pending->selection != selection || events->lifetime != lifetime ||
        events->closing || !events->session.active ||
        selection <= events->session.selection ||
        (pending->profile != 1 && pending->profile != 2))
        return A90_ILM_REJECTED;
    uint32_t profile = applied == 1 ? pending->profile : 0;
    pending->request = 0;
    return a90_events_ack(events, lifetime, selection, profile);
}
#endif
