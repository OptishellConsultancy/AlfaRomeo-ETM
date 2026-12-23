#ifndef A90_ILM_ABI_H
#define A90_ILM_ABI_H

#include "a90_ilm_geometry.h"
#include <stddef.h>

/* Exact A90 libilmControl.so.1.9.1 getter buffers. Rectangle words are
 * preserved as raw 32-bit values, including signed coordinates on the wire. */
typedef struct {
    uint32_t prefix[2];
    A90Rect source;
    uint32_t original_size[2];
    A90Rect destination;
    uint32_t suffix[4];
} LayerProperties;

typedef struct {
    LayerProperties rectangles;
    uint32_t suffix[6];
} SurfaceProperties;

_Static_assert(offsetof(LayerProperties, source) == 0x08, "A90 source offset");
_Static_assert(offsetof(LayerProperties, original_size) == 0x18, "A90 original size offset");
_Static_assert(offsetof(LayerProperties, destination) == 0x20, "A90 destination offset");
_Static_assert(sizeof(LayerProperties) == 0x40, "A90 layer getter buffer");
_Static_assert(sizeof(SurfaceProperties) == 0x58, "A90 surface getter buffer");

extern int ilm_getPropertiesOfSurface(uint32_t, SurfaceProperties *);
extern int ilm_getPropertiesOfLayer(uint32_t, LayerProperties *);
extern int ilm_surfaceSetSourceRectangle(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern int ilm_surfaceSetDestinationRectangle(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern int ilm_layerSetSourceRectangle(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern int ilm_layerSetDestinationRectangle(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern int ilm_commitChanges(void);

#endif
