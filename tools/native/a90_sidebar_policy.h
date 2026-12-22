#ifndef A90_SIDEBAR_POLICY_H
#define A90_SIDEBAR_POLICY_H
#include "a90_ilm_events.h"

typedef enum {
    A90_SIDEBAR_FACTORY = 0,
    A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER = 1
} A90SidebarPolicy;

/* Query on the desktop ILM owner thread, with the current HMI state. */
A90SidebarPolicy a90_owner_sidebar_policy(uint64_t lifetime, uint64_t selection,
                                          int aa_foreground, int factory_interruption);

/* Only the AA right-hand placeholder is affected. Never change global HMI
 * visibility, camera overlays, notifications or other projection modes.
 * The native UI owner must reevaluate on every relevant state transition. */
static inline A90SidebarPolicy a90_sidebar_policy(const A90IlmEvents *e,
    uint64_t lifetime, uint64_t selection, int aa_foreground,
    int factory_interruption)
{
    if (!e || !lifetime || !selection || !aa_foreground ||
        factory_interruption || e->closing ||
        e->lifetime != lifetime || e->session.generation != lifetime ||
        e->session.selection != selection || !e->session.active ||
        !e->session.saved || !e->session.wide)
        return A90_SIDEBAR_FACTORY;
    return A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER;
}
#endif
