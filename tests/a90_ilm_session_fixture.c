/* Synthetic ILM transport for transaction and lifecycle failure injection. */
#include "a90_ilm_session.h"
#include "a90_ilm_abi.h"
#include <assert.h>
#include <string.h>

#ifdef NDEBUG
#error "ILM transaction fixtures require active assertions"
#endif

static const A90Geometry factory = {
    {0xfffffff9, 8, 789, 451}, {2, 17, 799, 479},
    {10, 11, 797, 477}, {12, 13, 796, 476}
};
static const A90Geometry wide = {
    {0, 120, 1280, 480}, {0, 0, 1280, 480},
    {0, 0, 1280, 480}, {0, 0, 1280, 480}
};
static const A90GeometryInput uncropped = {1, 1280, 480, 30, 300, 1280, 720, 1};
static A90Geometry live, pending;
static unsigned writes, commits, reads;
static unsigned fail_write, fail_read, fail_commit, bad_readback, blocked;
static A90IlmSession session;

static void reset(void)
{
    session = (A90IlmSession){0};
    live = pending = factory;
    writes = commits = reads = 0;
    fail_write = fail_read = fail_commit = bad_readback = blocked = 0;
}

static void expect_geometry(const A90Geometry *expected)
{
    assert(memcmp(&live, expected, sizeof(live)) == 0);
}

int ilm_getPropertiesOfSurface(uint32_t id, SurfaceProperties *out)
{
    assert(id == 30);
    if (++reads == fail_read)
        return 2;
    memset(out, 0x5a, sizeof(*out));
    out->rectangles.source = live.surface_source;
    out->rectangles.destination = live.surface_destination;
    return 0;
}

int ilm_getPropertiesOfLayer(uint32_t id, LayerProperties *out)
{
    assert(id == 300);
    if (++reads == fail_read)
        return 1;
    memset(out, 0xa5, sizeof(*out));
    out->source = live.layer_source;
    out->destination = live.layer_destination;
    return 0;
}

#define SETTER(name, object_id, field)                                              \
    int name(uint32_t id, uint32_t x, uint32_t y, uint32_t w, uint32_t h)            \
    {                                                                             \
        assert(id == (object_id));                                                \
        /* Transport can queue the request even if it reports an error. */         \
        pending.field = (A90Rect){x, y, w, h};                                     \
        return ++writes == fail_write || blocked ? 1 : 0;                          \
    }

SETTER(ilm_surfaceSetSourceRectangle, 30, surface_source)
SETTER(ilm_surfaceSetDestinationRectangle, 30, surface_destination)
SETTER(ilm_layerSetSourceRectangle, 300, layer_source)
SETTER(ilm_layerSetDestinationRectangle, 300, layer_destination)

int ilm_commitChanges(void)
{
    ++commits;
    live = pending;
    if (commits == bad_readback)
        ++live.layer_destination.height;
    /* A failed roundtrip can still leave the server changed. */
    return commits == fail_commit ? 1 : 0;
}

static void begin_wide(void)
{
    assert(a90_ilm_begin(&session, 10) == A90_ILM_FACTORY);
    assert(a90_ilm_acknowledge(&session, 10, 1, 2) == A90_ILM_FACTORY);
}

static A90IlmResult observe(void)
{
    return a90_ilm_observe(&session, 10, 1, &uncropped);
}

static void lifecycle(void)
{
    reset();
    begin_wide();
    assert(observe() == A90_ILM_WIDE);
    expect_geometry(&wide);
    assert(observe() == A90_ILM_WIDE);
    assert(writes == 4 && commits == 1);
    assert(a90_ilm_acknowledge(&session, 10, 2, 1) == A90_ILM_FACTORY);
    assert(a90_ilm_observe(&session, 10, 2, &uncropped) == A90_ILM_FACTORY);
    expect_geometry(&factory);
    assert(writes == 8 && commits == 2);
    assert(a90_ilm_acknowledge(&session, 10, 3, 2) == A90_ILM_FACTORY);
    assert(a90_ilm_observe(&session, 10, 3, &uncropped) == A90_ILM_WIDE);
    assert(a90_ilm_end(&session, 10) == A90_ILM_FACTORY);
    expect_geometry(&factory);
    assert(a90_ilm_end(&session, 10) == A90_ILM_FACTORY);
    assert(writes == 16 && commits == 4);
}

static void stale_and_unproven(void)
{
    reset();
    assert(a90_ilm_begin(&session, 10) == A90_ILM_FACTORY);
    assert(observe() == A90_ILM_REJECTED);
    assert(a90_ilm_acknowledge(&session, 10, 1, 2) == A90_ILM_FACTORY);
    A90GeometryInput other = uncropped;
    other.surface_id = 32;
    assert(a90_ilm_observe(&session, 10, 1, &other) == A90_ILM_FACTORY);
    other = uncropped;
    other.uncropped = 0;
    assert(a90_ilm_observe(&session, 10, 1, &other) == A90_ILM_REJECTED);
    assert(!writes && !reads && !commits);
    assert(observe() == A90_ILM_WIDE);
    assert(a90_ilm_end(&session, 9) == A90_ILM_REJECTED);
    assert(a90_ilm_acknowledge(&session, 10, 1, 1) == A90_ILM_REJECTED);
    expect_geometry(&wide);
    assert(a90_ilm_begin(&session, 11) == A90_ILM_FACTORY);
    assert(observe() == A90_ILM_REJECTED);
    assert(a90_ilm_acknowledge(&session, 10, 2, 2) == A90_ILM_REJECTED);
    assert(a90_ilm_acknowledge(&session, 11, 1, 2) == A90_ILM_FACTORY);
    assert(a90_ilm_observe(&session, 11, 1, &uncropped) == A90_ILM_WIDE);
    assert(a90_ilm_observe(&session, 11, 1, &other) == A90_ILM_REJECTED);
    expect_geometry(&factory);
}

static void setter_failure(void)
{
    for (unsigned index = 1; index <= 4; ++index) {
        reset();
        begin_wide();
        fail_write = index;
        assert(observe() == A90_ILM_REJECTED);
        expect_geometry(&factory);
        assert(writes == index + 4 && commits == 1);
        assert(observe() == A90_ILM_REJECTED);
    }
}

static void readback_and_commit_failure(void)
{
    for (unsigned index = 1; index <= 4; ++index) {
        reset();
        begin_wide();
        fail_read = index;
        assert(observe() == A90_ILM_REJECTED);
        expect_geometry(&factory);
        assert(commits == (index <= 2 ? 0u : 2u));
    }
    reset();
    begin_wide();
    fail_commit = 1;
    assert(observe() == A90_ILM_REJECTED);
    expect_geometry(&factory);
    assert(commits == 2);
    reset();
    begin_wide();
    bad_readback = 1;
    assert(observe() == A90_ILM_REJECTED);
    expect_geometry(&factory);
    assert(commits == 2);
    reset();
    begin_wide();
    assert(observe() == A90_ILM_WIDE);
    ++live.layer_destination.width;
    assert(observe() == A90_ILM_REJECTED);
    expect_geometry(&factory);
}

static void rollback_remains_pending(void)
{
    reset();
    begin_wide();
    bad_readback = 1;
    fail_commit = 2;
    assert(observe() == A90_ILM_ROLLBACK_PENDING);
    assert(observe() == A90_ILM_ROLLBACK_PENDING);
    assert(a90_ilm_end(&session, 10) == A90_ILM_FACTORY);
    expect_geometry(&factory);

    reset();
    begin_wide();
    assert(observe() == A90_ILM_WIDE);
    blocked = 1;
    assert(a90_ilm_end(&session, 10) == A90_ILM_ROLLBACK_PENDING);
    assert(a90_ilm_begin(&session, 11) == A90_ILM_ROLLBACK_PENDING);
    assert(a90_ilm_end(&session, 9) == A90_ILM_REJECTED);
    assert(observe() == A90_ILM_REJECTED);
    expect_geometry(&wide);
    assert(commits == 1);
    blocked = 0;
    bad_readback = 2;
    assert(a90_ilm_end(&session, 10) == A90_ILM_ROLLBACK_PENDING);
    assert(a90_ilm_end(&session, 10) == A90_ILM_FACTORY);
    expect_geometry(&factory);
    assert(a90_ilm_begin(&session, 11) == A90_ILM_FACTORY);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *names[] = {"lifecycle", "stale", "setter", "readback", "pending"};
    void (*const cases[])(void) = {
        lifecycle, stale_and_unproven, setter_failure, readback_and_commit_failure, rollback_remains_pending
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        if (strcmp(argv[1], names[i]) == 0) {
            cases[i]();
            return 0;
        }
    }
    return 1;
}
