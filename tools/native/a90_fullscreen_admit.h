#ifndef A90_FULLSCREEN_ADMIT_H
#define A90_FULLSCREEN_ADMIT_H
#include "a90_frame_margin.h"
#include "a90_ilm_events.h"

/* The only sanctioned way to set A90GeometryInput.uncropped: it is derived
 * from an independent decoded-frame margin measurement, never assigned by
 * hand. A frame that fails the proof yields uncropped=0, so the geometry
 * planner refuses the wide crop and the session stays factory. The input's
 * buffer_width/height are the dimensions the frame is measured against. */
static inline A90GeometryInput a90_fullscreen_measure(A90GeometryInput input,
    const uint8_t *frame, size_t length, size_t stride, unsigned bytes_per_pixel)
{
    input.uncropped = (uint32_t)a90_frame_margin_verify(frame, length, stride,
        input.buffer_width, input.buffer_height, bytes_per_pixel);
    return input;
}

/* Observe the AA surface using a measured frame as the sole uncropped proof.
 * Equivalent to a90_events_pixels on an input whose uncropped flag was set by
 * a90_fullscreen_measure. */
static inline A90IlmResult a90_events_pixels_measured(A90IlmEvents *e,
    uint64_t lifetime, uint64_t selection, A90GeometryInput input,
    const uint8_t *frame, size_t length, size_t stride, unsigned bytes_per_pixel)
{
    A90GeometryInput measured =
        a90_fullscreen_measure(input, frame, length, stride, bytes_per_pixel);
    return a90_events_pixels(e, lifetime, selection, &measured);
}
#endif
