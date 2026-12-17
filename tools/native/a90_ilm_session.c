#include "a90_ilm_session.h"
#include "a90_stream_reconfigure.h"
#include "a90_ilm_abi.h"

enum { AA_SURFACE = 30, AA_LAYER = 300 };

typedef int (*SetRectangle)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);

static int read_geometry(A90Geometry *out)
{
    SurfaceProperties surface;
    LayerProperties layer;
    /* Surface getter performs a roundtrip before the layer cache is read. */
    if (ilm_getPropertiesOfSurface(AA_SURFACE, &surface) != 0 ||
        ilm_getPropertiesOfLayer(AA_LAYER, &layer) != 0)
        return 0;
    *out = (A90Geometry){surface.rectangles.source, surface.rectangles.destination,
                         layer.source, layer.destination};
    return 1;
}

static int equal_rect(A90Rect left, A90Rect right)
{
    return left.x == right.x && left.y == right.y &&
           left.width == right.width && left.height == right.height;
}

static int readback_matches(const A90Geometry *expected)
{
    A90Geometry observed;
    return read_geometry(&observed) &&
           equal_rect(observed.surface_source, expected->surface_source) &&
           equal_rect(observed.surface_destination, expected->surface_destination) &&
           equal_rect(observed.layer_source, expected->layer_source) &&
           equal_rect(observed.layer_destination, expected->layer_destination);
}

static int set_rect(SetRectangle setter, uint32_t id, A90Rect rect)
{
    return setter(id, rect.x, rect.y, rect.width, rect.height) == 0;
}

static int write_geometry(const A90Geometry *value)
{
    /* Do not commit partial writes. If any call fails, the caller must
     * replace staged writes with the entire snapshot before another commit. */
    return set_rect(ilm_surfaceSetSourceRectangle, AA_SURFACE, value->surface_source) &&
           set_rect(ilm_surfaceSetDestinationRectangle, AA_SURFACE, value->surface_destination) &&
           set_rect(ilm_layerSetSourceRectangle, AA_LAYER, value->layer_source) &&
           set_rect(ilm_layerSetDestinationRectangle, AA_LAYER, value->layer_destination) &&
           ilm_commitChanges() == 0 && readback_matches(value);
}

static A90IlmResult restore(A90IlmSession *session)
{
    session->wide = 0;
    if (session->saved && !write_geometry(&session->factory))
        return A90_ILM_ROLLBACK_PENDING;
    session->saved = 0;
    return A90_ILM_FACTORY;
}

A90IlmResult a90_ilm_begin(A90IlmSession *session, uint64_t generation)
{
    if (!session || generation <= session->generation)
        return A90_ILM_REJECTED;
    session->active = 0;
    if (restore(session) == A90_ILM_ROLLBACK_PENDING)
        return A90_ILM_ROLLBACK_PENDING;
    session->generation = generation;
    session->selection = 0;
    session->profile = 0;
    session->active = 1;
    return A90_ILM_FACTORY;
}

A90IlmResult a90_ilm_acknowledge(A90IlmSession *session, uint64_t generation,
                                uint64_t selection, uint32_t profile)
{
    if (!session || !session->active || generation != session->generation ||
        selection <= session->selection ||
        (profile != 0 && profile != A90_PROFILE_SMALL && profile != A90_PROFILE_WIDE))
        return A90_ILM_REJECTED;
    session->selection = selection;
    session->profile = 0;
    if (restore(session) == A90_ILM_ROLLBACK_PENDING)
        return A90_ILM_ROLLBACK_PENDING;
    session->profile = profile;
    return A90_ILM_FACTORY;
}

A90IlmResult a90_ilm_observe(A90IlmSession *session, uint64_t generation,
                            uint64_t selection, const A90GeometryInput *observation)
{
    if (!session || !session->active || generation != session->generation ||
        !selection || selection != session->selection || !observation)
        return A90_ILM_REJECTED;
    if (observation->surface_id != AA_SURFACE || observation->layer_id != AA_LAYER)
        return A90_ILM_FACTORY;
    if (session->saved && !session->wide)
        return A90_ILM_ROLLBACK_PENDING;
    if (!session->profile)
        return A90_ILM_REJECTED;

    A90GeometryInput input = *observation;
    input.profile = session->profile;
    A90Geometry target;
    A90GeometryResult plan = a90_ilm_geometry(&input, &target);
    if (plan != A90_GEOMETRY_WIDE) {
        A90IlmResult rolled_back = restore(session);
        return rolled_back == A90_ILM_FACTORY ? (A90IlmResult)plan : rolled_back;
    }

    if (session->wide) {
        if (readback_matches(&target))
            return A90_ILM_WIDE;
    } else {
        if (!read_geometry(&session->factory))
            return A90_ILM_REJECTED;
        session->saved = 1;
        if (write_geometry(&target)) {
            session->wide = 1;
            return A90_ILM_WIDE;
        }
    }

    /* Drop acknowledgement on error; another selection must be confirmed. */
    session->profile = 0;
    return restore(session) == A90_ILM_FACTORY ? A90_ILM_REJECTED : A90_ILM_ROLLBACK_PENDING;
}

A90IlmResult a90_ilm_end(A90IlmSession *session, uint64_t generation)
{
    if (!session || !generation || generation != session->generation)
        return A90_ILM_REJECTED;
    session->active = 0;
    session->profile = 0;
    return restore(session);
}
