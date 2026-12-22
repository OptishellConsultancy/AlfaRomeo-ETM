"""Measured-frame admission: only a proved margin frame admits the wide crop."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "tools/native"

HARNESS = r"""
#include "a90_ilm_abi.h"
#include "a90_stream_reconfigure.h"
#include "a90_fullscreen_admit.h"
#include "a90_projection_push.h"
#include "a90_projection_desktop_owner.c"
#include <assert.h>
#include <string.h>
#include <stdio.h>

/* Minimal in-memory ILM: setters mutate live rects, getters read them back. */
static A90Geometry live;
int ilm_getPropertiesOfSurface(uint32_t id, SurfaceProperties *o) {
    assert(id == 30); memset(o, 0, sizeof(*o));
    o->rectangles.source = live.surface_source;
    o->rectangles.destination = live.surface_destination; return 0;
}
int ilm_getPropertiesOfLayer(uint32_t id, LayerProperties *o) {
    assert(id == 300); memset(o, 0, sizeof(*o));
    o->source = live.layer_source; o->destination = live.layer_destination; return 0;
}
int ilm_surfaceSetSourceRectangle(uint32_t id, uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    assert(id == 30); live.surface_source = (A90Rect){x, y, w, h}; return 0;
}
int ilm_surfaceSetDestinationRectangle(uint32_t id, uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    assert(id == 30); live.surface_destination = (A90Rect){x, y, w, h}; return 0;
}
int ilm_layerSetSourceRectangle(uint32_t id, uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    assert(id == 300); live.layer_source = (A90Rect){x, y, w, h}; return 0;
}
int ilm_layerSetDestinationRectangle(uint32_t id, uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    assert(id == 300); live.layer_destination = (A90Rect){x, y, w, h}; return 0;
}
int ilm_commitChanges(void) { return 0; }

static unsigned char frame[720u * 1280u + 64u];
static size_t make_frame(int good)
{
    size_t stride = 1280u, row = 1280u;
    memset(frame, 0, sizeof(frame));
    /* good: content fills rows 120..599; bad: inner band 200..400 (margin != 120). */
    long ctop = good ? 120 : 200, cbot = good ? 599 : 400;
    for (long y = ctop; y <= cbot; ++y)
        frame[(size_t)y * stride] = 0xFF;
    return (size_t)(720u - 1u) * stride + row;
}

static const A90Geometry FACTORY = {
    {9, 8, 789, 451}, {2, 17, 799, 479}, {10, 11, 797, 477}, {12, 13, 796, 476}
};
static const A90Geometry WIDE = {
    {0, 120, 1280, 480}, {0, 0, 1280, 480}, {0, 0, 1280, 480}, {0, 0, 1280, 480}
};

static void select_profile(A90ProjectionPush *producer, uint32_t id,
                           unsigned profile, uint64_t now)
{
    A90IlmResult result;
    assert(a90_push_select(producer, id, profile));
    assert(a90_owner_dispatch(now, 20, &result) == 1 && result == A90_ILM_FACTORY);
    assert(a90_push_complete(producer, id, profile, 1));
    assert(a90_owner_dispatch(now + 1, 20, &result) == 1 && result == A90_ILM_FACTORY);
}

static void test_owner_lifecycle(A90GeometryInput input)
{
    live = FACTORY;
    for (uint64_t lifetime = 1; lifetime <= 2; ++lifetime) {
        int fd[2];
        A90IlmResult result;
        assert(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, fd) == 0);
        A90ProjectionPush producer = {.fd=fd[1], .pid=getpid(), .uid=getuid()};
        assert(a90_owner_surface_open(fd[0], getpid(), getuid(), lifetime) == A90_ILM_FACTORY);

        select_profile(&producer, 1, A90_PROFILE_WIDE, 100);
        uint64_t selection = a90_owner_selection_token();
        size_t length = make_frame(1);
        assert(a90_owner_observe_frame(lifetime, selection, &input,
                                       frame, length, 1280, 1) == A90_ILM_WIDE);
        assert(memcmp(&live, &WIDE, sizeof(live)) == 0);

        select_profile(&producer, 2, A90_PROFILE_SMALL, 110);
        assert(memcmp(&live, &FACTORY, sizeof(live)) == 0);
        assert(a90_owner_observe_frame(lifetime, selection, &input,
                                       frame, length, 1280, 1) == A90_ILM_REJECTED);

        select_profile(&producer, 3, A90_PROFILE_WIDE, 120);
        assert(a90_owner_observe_frame(lifetime, a90_owner_selection_token(), &input,
                                       frame, length, 1280, 1) == A90_ILM_WIDE);
        if (lifetime == 1) {
            a90_push_revoke(&producer);
            assert(a90_owner_dispatch(130, 20, &result) == -1 && result == A90_ILM_FACTORY);
        } else {
            assert(a90_owner_surface_close(1) == A90_ILM_REJECTED);
            assert(memcmp(&live, &WIDE, sizeof(live)) == 0);
            assert(a90_owner_surface_close(2) == A90_ILM_FACTORY);
            a90_push_revoke(&producer);
        }
        assert(memcmp(&live, &FACTORY, sizeof(live)) == 0);
    }
}

int main(void)
{
    A90GeometryInput in = {0, 1280, 480, 30, 300, 1280, 720, 0};

    /* A proved margin frame admits the wide crop. */
    A90IlmEvents e; memset(&e, 0, sizeof(e));
    live = FACTORY;
    assert(a90_events_open(&e, 1) == A90_ILM_FACTORY);
    assert(a90_events_ack(&e, 1, 1, A90_PROFILE_WIDE) == A90_ILM_FACTORY);
    size_t len = make_frame(1);
    assert(a90_events_pixels_measured(&e, 1, 1, in, frame, len, 1280u, 1) == A90_ILM_WIDE);
    assert(memcmp(&live, &WIDE, sizeof(live)) == 0);

    /* A frame that fails the proof never admits wide and never touches geometry. */
    A90IlmEvents f; memset(&f, 0, sizeof(f));
    live = FACTORY;
    assert(a90_events_open(&f, 1) == A90_ILM_FACTORY);
    assert(a90_events_ack(&f, 1, 1, A90_PROFILE_WIDE) == A90_ILM_FACTORY);
    size_t bad = make_frame(0);
    assert(a90_events_pixels_measured(&f, 1, 1, in, frame, bad, 1280u, 1) == A90_ILM_REJECTED);
    assert(memcmp(&live, &FACTORY, sizeof(live)) == 0);

    test_owner_lifecycle(in);
    puts("OK");
    return 0;
}
"""


class FullscreenAdmitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("gcc") or not shutil.which("qemu-arm"):
            raise unittest.SkipTest("requires GCC and QEMU ARM user-mode")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        d = Path(cls._tmp.name)
        (d / "h.c").write_text(HARNESS)
        flags = ["-D_GNU_SOURCE", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror", "-std=c11",
                 "-I", str(NATIVE)]
        files = [str(NATIVE / name) for name in
                 ("a90_ilm_session.c", "a90_ilm_geometry.c", "a90_frame_margin.c")]
        files.append(str(d / "h.c"))
        cls.host = d / "host"
        cls.arm = d / "arm"
        subprocess.run(["gcc", *flags, *files, "-o", str(cls.host)], check=True)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target",
                        "arm-linux-musleabihf", "-mcpu=cortex_a9", "-static",
                        *flags, *files, "-o", str(cls.arm)], check=True)

    def test_admission_host(self):
        subprocess.run([str(self.host)], check=True)

    def test_admission_arm(self):
        subprocess.run(["qemu-arm", "-cpu", "cortex-a9", str(self.arm)], check=True)


if __name__ == "__main__":
    unittest.main()
