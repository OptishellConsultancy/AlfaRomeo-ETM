#ifndef A90_FRAME_MARGIN_H
#define A90_FRAME_MARGIN_H
#include <stddef.h>
#include <stdint.h>

/* Independent decoded-frame margin proof for the wide Android Auto profile.
 *
 * Establishes GEOMETRICALLY, from the captured decoded pixels alone, that the
 * frame is 1280x720 with exactly 120 uniform letterbox rows at the top and
 * bottom and content occupying the central 1280x480 band. It does NOT infer
 * the crop from negotiation, the advertised profile, the buffer size, or any
 * compressed data. The capture must be an independent pre-ILM readback of the
 * decoded surface, never the decoder's own input buffer.
 *
 * The fill value is sampled from the frame itself (pixel 0,0), so no expected
 * colour is trusted from the caller. Every channel of every margin pixel must
 * equal that fill; the two active edge rows (120 and 599) must each hold at
 * least one non-fill pixel, which pins the margin to exactly 120 - not 119 or
 * 121. Exact byte equality intentionally rejects a frame whose margins are not
 * a clean fill.
 *
 * This is a bench diagnostic and an admission precondition, not a
 * cryptographic credential. */

#define A90_FRAME_WIDTH 1280u
#define A90_FRAME_HEIGHT 720u
#define A90_FRAME_MARGIN 120u
#define A90_FRAME_ACTIVE 480u /* HEIGHT - 2*MARGIN */

/* Returns 1 only when the margin geometry is proved, otherwise 0.
 * bytes_per_pixel must be 1..4. stride is the row pitch in bytes. */
int a90_frame_margin_verify(const uint8_t *pixels, size_t length, size_t stride,
                            uint32_t width, uint32_t height,
                            unsigned bytes_per_pixel);
#endif
