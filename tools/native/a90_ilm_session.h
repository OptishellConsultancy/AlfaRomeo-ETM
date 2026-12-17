#ifndef A90_ILM_SESSION_H
#define A90_ILM_SESSION_H

#include "a90_ilm_geometry.h"

typedef enum {
    A90_ILM_ROLLBACK_PENDING = -2,
    A90_ILM_REJECTED = -1,
    A90_ILM_FACTORY = 0,
    A90_ILM_WIDE = 1
} A90IlmResult;

/* Zero-initialize once per ILM owner. Serialize all operations on the same
 * client connection; keep it alive until end has verified any rollback.
 * On REJECTED or ROLLBACK_PENDING, do not present new geometry. */
typedef struct {
    A90Geometry factory;
    uint64_t generation, selection;
    uint32_t profile;
    int active, saved, wide;
} A90IlmSession;

/* A newer generation cannot become active until old geometry is restored. */
A90IlmResult a90_ilm_begin(A90IlmSession *session, uint64_t generation);

/* Only use an acknowledgement from the streaming worker. Selection is a
 * monotonically increasing token within the generation. Profile 0 revokes. */
A90IlmResult a90_ilm_acknowledge(A90IlmSession *session, uint64_t generation,
                                uint64_t selection, uint32_t profile);

/* Observation must independently establish uncropped content for this exact
 * selection. Its profile field is ignored; the controller supplies it. */
A90IlmResult a90_ilm_observe(A90IlmSession *session, uint64_t generation,
                            uint64_t selection, const A90GeometryInput *observation);

/* Invalidate admission before restoration. May retry this same generation
 * if rollback has not been verified. Call before destroying surface/layer. */
A90IlmResult a90_ilm_end(A90IlmSession *session, uint64_t generation);

#endif
