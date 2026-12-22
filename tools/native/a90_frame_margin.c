#include "a90_frame_margin.h"
#include <string.h>

/* True when the pixel at (x,y) equals the fill sampled from (0,0). */
static int is_fill(const uint8_t *pixels, size_t stride, unsigned bpp,
                   const uint8_t *fill, uint32_t x, uint32_t y)
{
    return memcmp(pixels + (size_t)y * stride + (size_t)x * bpp, fill, bpp) == 0;
}

/* True when row y is entirely fill. */
static int row_all_fill(const uint8_t *pixels, size_t stride, unsigned bpp,
                        const uint8_t *fill, uint32_t width, uint32_t y)
{
    for (uint32_t x = 0; x < width; ++x)
        if (!is_fill(pixels, stride, bpp, fill, x, y))
            return 0;
    return 1;
}

/* True when row y holds at least one non-fill pixel. */
static int row_has_content(const uint8_t *pixels, size_t stride, unsigned bpp,
                           const uint8_t *fill, uint32_t width, uint32_t y)
{
    for (uint32_t x = 0; x < width; ++x)
        if (!is_fill(pixels, stride, bpp, fill, x, y))
            return 1;
    return 0;
}

int a90_frame_margin_verify(const uint8_t *pixels, size_t length, size_t stride,
                            uint32_t width, uint32_t height,
                            unsigned bytes_per_pixel)
{
    if (!pixels || width != A90_FRAME_WIDTH || height != A90_FRAME_HEIGHT ||
        bytes_per_pixel < 1 || bytes_per_pixel > 4)
        return 0;

    size_t row_bytes = (size_t)width * bytes_per_pixel;
    /* Check the full last row without overflowing size_t on ARM32. */
    if (stride < row_bytes || length < row_bytes ||
        stride > (length - row_bytes) / (height - 1))
        return 0;

    uint8_t fill[4];
    memcpy(fill, pixels, bytes_per_pixel);

    /* Top and bottom 120 rows must be exactly the sampled fill. */
    for (uint32_t y = 0; y < A90_FRAME_MARGIN; ++y)
        if (!row_all_fill(pixels, stride, bytes_per_pixel, fill, width, y) ||
            !row_all_fill(pixels, stride, bytes_per_pixel, fill, width,
                          height - 1 - y))
            return 0;

    /* Content must reach both active edges, pinning the margin to exactly 120. */
    if (!row_has_content(pixels, stride, bytes_per_pixel, fill, width,
                         A90_FRAME_MARGIN) ||
        !row_has_content(pixels, stride, bytes_per_pixel, fill, width,
                         A90_FRAME_MARGIN + A90_FRAME_ACTIVE - 1))
        return 0;

    return 1;
}
