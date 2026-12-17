#include "a90_ilm_geometry.h"
#include "a90_stream_reconfigure.h"

A90GeometryResult a90_ilm_geometry(const A90GeometryInput *input,
                                  A90Geometry *output)
{
    if (!input || !output)
        return A90_GEOMETRY_REJECTED;
    /* Only the AA surface/layer pair belongs to this policy. Unrelated
     * surfaces and all small/idle sessions remain factory-owned. */
    if (input->surface_id != 30 || input->layer_id != 300)
        return A90_GEOMETRY_FACTORY;
    if (input->profile == 0 || input->profile == A90_PROFILE_SMALL)
        return A90_GEOMETRY_FACTORY;
    if (input->profile != A90_PROFILE_WIDE ||
        input->panel_width != 1280 || input->panel_height != 480 ||
        input->buffer_width != 1280 || input->buffer_height != 720 ||
        input->uncropped != 1)
        return A90_GEOMETRY_REJECTED;

    /* Match source and destination extents at BOTH ILM levels. The only
     * crop is removal of the 120-line projection margins on each side
     * of the coded height. The wide layer never scales the surface. */
    const A90Rect active = {0, 0, 1280, 480};
    output->surface_source = (A90Rect){0, 120, 1280, 480};
    output->surface_destination = active;
    output->layer_source = active;
    output->layer_destination = active;
    return A90_GEOMETRY_WIDE;
}
