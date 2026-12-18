#ifndef A90_FULLSCREEN_INPUT_H
#define A90_FULLSCREEN_INPUT_H
#include "a90_ilm_events.h"

/* Maps panel pixels to coded-buffer pixels only for the currently admitted
 * wide session. Not an Android Auto wire-coordinate encoder: the native
 * input protocol must independently establish its coordinate convention.
 * On rejection leave caller outputs untouched. Factory input stays stock. */
static inline int a90_fullscreen_coded_pixel(const A90IlmEvents *e,
    uint64_t lifetime, uint64_t selection, uint32_t x, uint32_t y,
    uint32_t *coded_x, uint32_t *coded_y)
{
    if (!e || !coded_x || !coded_y || coded_x == coded_y ||
        !lifetime || !selection || e->closing ||
        e->lifetime != lifetime || e->session.generation != lifetime ||
        e->session.selection != selection || !e->session.active ||
        !e->session.saved || !e->session.wide || x >= 1280 || y >= 480)
        return 0;
    *coded_x = x;
    *coded_y = y + 120;
    return 1;
}
#endif
