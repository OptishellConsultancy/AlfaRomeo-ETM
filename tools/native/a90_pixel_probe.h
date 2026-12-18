#ifndef A90_PIXEL_PROBE_H
#define A90_PIXEL_PROBE_H
#include <stdint.h>
#include <stddef.h>

/* Bench-only RGB24 reference pattern. Compare an independently captured
 * pre-ILM surface against the reference. Never use decoder input as capture.
 * Exact comparison intentionally rejects conversion/compression differences.
 * This is a diagnostic, not a production admission credential. */
static inline uint8_t a90_probe_channel(uint32_t x, uint32_t y, unsigned c)
{
    if (c == 0) return (uint8_t)(x ^ (y >> 8));
    if (c == 1) return (uint8_t)(y ^ (x >> 8));
    return (uint8_t)((x >> 8) + 5u * (y >> 8));
}

static inline int a90_probe_verify_rgb24(const uint8_t *pixels, size_t length,
                                         size_t stride, uint32_t width,
                                         uint32_t height)
{
    if (!pixels || width != 1280 || height != 720 ||
        stride < 1280u * 3u || length < 1280u * 3u ||
        stride > (length - 1280u * 3u) / 719u)
        return 0;
    for (uint32_t y = 0; y < height; ++y)
        for (uint32_t x = 0; x < width; ++x)
            for (unsigned c = 0; c < 3; ++c)
                if (pixels[(size_t)y * stride + x * 3u + c] !=
                    a90_probe_channel(x, y, c))
                    return 0;
    return 1;
}
#endif
