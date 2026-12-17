#ifndef A90_ILM_GEOMETRY_H
#define A90_ILM_GEOMETRY_H

#include <stdint.h>

/* Offline geometry planner. No ILM calls, IPC, or factory state ownership.
 * The eventual compositor owner must supply an acknowledged current-session
 * profile and independently verified uncropped surface content. */
typedef struct {
    uint32_t x, y, width, height;
} A90Rect;

typedef struct {
    A90Rect surface_source, surface_destination;
    A90Rect layer_source, layer_destination;
} A90Geometry;

typedef struct {
    uint32_t profile; /* 0 unacknowledged, A90_PROFILE_* otherwise */
    uint32_t panel_width, panel_height;
    uint32_t surface_id, layer_id;
    uint32_t buffer_width, buffer_height;
    uint32_t uncropped; /* independently established; not inferred from size */
} A90GeometryInput;

typedef enum {
    A90_GEOMETRY_REJECTED = -1,
    A90_GEOMETRY_FACTORY = 0,
    A90_GEOMETRY_WIDE = 1
} A90GeometryResult;

/* On factory/nonprojection or rejection: leave output byte-for-byte intact.
 * Only a current wide session with a proved uncropped 1280x720 buffer and
 * 1280x480 panel receives a plan. No caller may treat rejection as permission
 * to stretch/reinterpret a wide stream. */
A90GeometryResult a90_ilm_geometry(const A90GeometryInput *input,
                                  A90Geometry *output);

#endif
