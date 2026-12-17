"""Real GLib queue and GStreamer pipeline; synthetic factory globals only."""
import ctypes as C
import ctypes.util
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from test_a90_stream_reconfigure import bind, Ticket, PTR, ROOT

GLOBALS = {
    "pipeline": "10m_pipeline", "source": "5m_src", "parser": "7m_parse",
    "sink": "11m_videoSink", "caps": "12m_parserCaps", "queue": "13m_TicketQueue",
}


@unittest.skipUnless(shutil.which("gcc") and all(
    ctypes.util.find_library(n) for n in ("gstreamer-1.0", "gobject-2.0", "gstvideo-1.0", "glib-2.0")
), "requires GCC and GStreamer 1.x host runtimes")
class FactoryBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        globals_c = directory / "factory.c"
        globals_c.write_text("\n".join(
            f'void *{name} __asm__("_ZN14h264_streaming{symbol}E");'
            for name, symbol in GLOBALS.items()) + r"""
#include <stdint.h>
typedef struct {uint32_t id,type; void *buffer; uint32_t profile;} Ticket;
extern void a90_factory_queue_push(void *,void *);
static Ticket play={1,1,0,0}, stop={2,3,0,0}, frame={3,4,0,0};
void h264StreamingPlay(void) { a90_factory_queue_push(queue,&play); }
void h264StreamingStop(void) { a90_factory_queue_push(queue,&stop); }
void h264StreamingPushData(unsigned char *data,unsigned size) {
    if(data && size) a90_factory_queue_push(queue,&frame);
}
""")
        path = directory / "bridge.so"
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
                        "-pthread", "-Wl,--no-undefined", "-o", str(path), str(globals_c),
                        str(ROOT / "tools/native/a90_factory_bridge.c"),
                        str(ROOT / "tools/native/a90_stream_reconfigure.c"),
                        "-l:libgstreamer-1.0.so.0", "-l:libgobject-2.0.so.0",
                        "-l:libgstvideo-1.0.so.0", "-l:libglib-2.0.so.0"], check=True)
        cls.b = C.CDLL(str(path))
        cls.g = C.CDLL("libgstreamer-1.0.so.0")
        cls.obj = C.CDLL("libgobject-2.0.so.0")
        cls.glib = C.CDLL("libglib-2.0.so.0")
        bind(cls.g, "gst_init", None, PTR, PTR)(None, None)
        for obj, name, result, args in (
            (cls.g, "gst_pipeline_new", PTR, (C.c_char_p,)),
            (cls.g, "gst_element_factory_make", PTR, (C.c_char_p, C.c_char_p)),
            (cls.g, "gst_bin_add", C.c_int, (PTR, PTR)),
            (cls.g, "gst_element_link", C.c_int, (PTR, PTR)),
            (cls.g, "gst_element_set_state", C.c_int, (PTR, C.c_int)),
            (cls.g, "gst_caps_from_string", PTR, (C.c_char_p,)),
            (cls.g, "gst_mini_object_unref", None, (PTR,)),
            (cls.g, "gst_object_unref", None, (PTR,)),
            (cls.g, "gst_element_get_static_pad", PTR, (PTR, C.c_char_p)),
            (cls.g, "gst_pad_get_peer", PTR, (PTR,)),
            (cls.g, "gst_pad_get_parent_element", PTR, (PTR,)),
            (cls.g, "gst_caps_to_string", PTR, (PTR,)),
            (cls.obj, "g_object_get", None, (PTR, C.c_char_p)),
            (cls.glib, "g_free", None, (PTR,)),
            (cls.glib, "g_async_queue_new", PTR, ()),
            (cls.glib, "g_async_queue_unref", None, (PTR,)),
            (cls.b, "a90_factory_link_filtered", C.c_int, (PTR, PTR, PTR)),
            (cls.b, "a90_factory_queue_pop", PTR, (PTR,)),
            (cls.b, "a90_factory_queue_try_pop", PTR, (PTR,)),
            (cls.b, "a90_factory_queue_push", None, (PTR, PTR)),
            (cls.b, "a90_factory_object_unref", None, (PTR,)),
            (cls.b, "a90_bridge_submit", C.c_uint32, (C.c_uint,)),
            (cls.b, "a90_bridge_take", C.c_int, (C.c_uint32,)),
            (cls.b, "a90_aap_control", C.c_int, (C.c_uint,)),
            (cls.b, "a90_aap_push", C.c_int, (PTR, C.c_uint)),
            (cls.b, "a90_aap_stop", None, ()) ,
        ):
            bind(obj, name, result, *args)
        for plugin in (b"appsrc", b"h264parse", b"waylandsink"):
            p = cls.g.gst_element_factory_make(plugin, None)
            if not p:
                raise unittest.SkipTest(f"missing GStreamer plugin {plugin!r}")
            cls.g.gst_object_unref(p)

    def setUp(self):
        self.start()

    def start(self, caps_spec=b"video/x-h264,width=800,height=480,alignment=au,stream-format=byte-stream,custom-field=original"):
        self.pipeline = self.g.gst_pipeline_new(None)
        self.source = self.g.gst_element_factory_make(b"appsrc", None)
        self.parser = self.g.gst_element_factory_make(b"h264parse", None)
        self.sink = self.g.gst_element_factory_make(b"waylandsink", None)
        self.caps = self.g.gst_caps_from_string(caps_spec)
        self.queue = self.glib.g_async_queue_new()
        self.ids = []
        self.tickets = []
        # A real overlay object without a Wayland display; the pipeline uses
        # fakesink so a genuine READY transition can be tested headlessly.
        for name in ("source", "parser"):
            self.assertTrue(self.g.gst_bin_add(self.pipeline, getattr(self, name)))
        displayless = self.g.gst_element_factory_make(b"fakesink", None)
        self.assertTrue(self.g.gst_bin_add(self.pipeline, displayless))
        self.assertTrue(self.g.gst_element_link(self.parser, displayless))
        for name, symbol in GLOBALS.items():
            PTR.in_dll(self.b, "_ZN14h264_streaming" + symbol + "E").value = getattr(self, name)
        self.assertTrue(self.b.a90_factory_link_filtered(self.source, self.parser, self.caps))
        self.addCleanup(self.finish)

    def finish(self):
        if not self.pipeline:
            return
        self.g.gst_element_set_state(self.pipeline, 1)
        self.b.a90_factory_object_unref(self.pipeline)
        while self.b.a90_factory_queue_try_pop(self.queue):
            pass
        for id in self.ids:
            self.b.a90_bridge_take(id)
        self.g.gst_mini_object_unref(self.caps)
        self.g.gst_object_unref(self.sink)
        self.glib.g_async_queue_unref(self.queue)
        self.pipeline = None
        for symbol in GLOBALS.values():
            PTR.in_dll(self.b, "_ZN14h264_streaming" + symbol + "E").value = None

    def marker(self, kind=1):
        ticket = Ticket(23, kind, None, 0)
        self.tickets.append(ticket)
        self.b.a90_factory_queue_push(self.queue, C.byref(ticket))
        return C.addressof(ticket)

    def open(self):
        pointer = self.marker()
        self.assertEqual(self.b.a90_factory_queue_pop(self.queue), pointer)

    def submit(self, profile):
        id = self.b.a90_bridge_submit(profile)
        if id:
            self.ids.append(id)
        return id

    def process(self):
        marker = self.marker()
        self.assertEqual(self.b.a90_factory_queue_pop(self.queue), marker)

    def actual_caps(self):
        pad = self.g.gst_element_get_static_pad(self.source, b"src")
        peer = self.g.gst_pad_get_peer(pad)
        element = self.g.gst_pad_get_parent_element(peer)
        caps = PTR()
        self.obj.g_object_get(element, b"caps", C.byref(caps), PTR())
        raw = self.g.gst_caps_to_string(caps)
        try:
            return caps.value, C.string_at(raw).decode()
        finally:
            self.glib.g_free(raw)
            self.g.gst_mini_object_unref(caps)
            for object in (element, peer, pad):
                self.g.gst_object_unref(object)

    def test_admission_and_exact_factory_reselect(self):
        self.assertEqual(self.submit(2), 0)
        self.open()
        for profile, width, height in ((2, 1280, 720), (1, 800, 480)):
            id = self.submit(profile)
            self.assertNotEqual(id, 0)
            self.assertEqual(self.b.a90_bridge_take(id), 0)
            self.assertEqual(self.submit(1), 0)
            self.process()
            self.assertEqual(self.b.a90_bridge_take(id), 1)
            self.assertEqual(self.b.a90_bridge_take(id), -2)
            caps, text = self.actual_caps()
            self.assertIn(f"width=(int){width}", text)
            self.assertIn(f"height=(int){height}", text)
            if profile == 1:
                self.assertEqual(caps, self.caps)
                self.assertIn("custom-field=(string)original", text)

    def test_stopped_state_gate(self):
        self.open()
        self.assertEqual(self.g.gst_element_set_state(self.pipeline, 2), 1)
        id = self.submit(2)
        self.assertNotEqual(id, 0)
        self.process()
        self.assertEqual(self.b.a90_bridge_take(id), -1)
        self.assertEqual(self.actual_caps()[0], self.caps)

    def test_factory_tickets_unchanged(self):
        for kind in range(1, 7):
            p = self.marker(kind)
            self.assertEqual(self.b.a90_factory_queue_pop(self.queue), p)
        self.assertEqual(self.submit(2), 0)

    def test_shutdown_before_first_pop(self):
        p = self.marker(6)
        self.assertEqual(self.b.a90_factory_queue_pop(self.queue), p)
        self.assertEqual(self.submit(2), 0)

    def test_shutdown_cancels_pending_ticket_before_legacy_stop(self):
        self.open()
        id = self.submit(2)
        p = self.marker(6)
        self.assertEqual(self.b.a90_bridge_take(id), -1)
        self.assertEqual(self.submit(1), 0)
        self.assertEqual(self.b.a90_factory_queue_pop(self.queue), p)
        self.assertEqual(self.actual_caps()[0], self.caps)

    def test_shutdown_revokes_uncollected_ack(self):
        self.open()
        id = self.submit(2)
        self.process()
        self.marker(6)
        self.assertEqual(self.b.a90_bridge_take(id), -1)

    def test_startup_drain_cancels_without_dispatch(self):
        self.open()
        id = self.submit(2)
        marker = self.marker(3)
        self.assertEqual(self.b.a90_factory_queue_try_pop(self.queue), marker)
        self.assertEqual(self.b.a90_bridge_take(id), -1)
        self.assertEqual(self.actual_caps()[0], self.caps)
        self.assertEqual(self.submit(2), 0)

    def test_real_blocking_worker(self):
        result = []
        worker = threading.Thread(target=lambda: result.append(self.b.a90_factory_queue_pop(self.queue)), daemon=True)
        worker.start()
        deadline = time.monotonic() + 2
        id = 0
        try:
            while not id and time.monotonic() < deadline:
                id = self.submit(2)
                if not id:
                    time.sleep(0.001)
            self.assertNotEqual(id, 0)
            # Worker must consume the bridge ticket internally and continue
            # waiting for a regular factory ticket, not leak type 7 to factory.
            while time.monotonic() < deadline:
                ack = self.b.a90_bridge_take(id)
                if ack:
                    break
                time.sleep(0.001)
            else:
                self.fail("worker failed to acknowledge")
            self.assertEqual(ack, 1)
            self.assertTrue(worker.is_alive())
        finally:
            marker = self.marker()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [marker])

    def test_teardown_and_reconnect(self):
        self.open()
        stale = self.submit(2)
        self.finish()
        self.start()
        self.assertEqual(self.b.a90_bridge_take(stale), -2)
        self.open()
        current = self.submit(2)
        self.assertNotEqual(current, stale)
        self.process()
        self.assertEqual(self.b.a90_bridge_take(current), 1)


    def test_non_factory_queue_does_not_open_or_close_admission(self):
        other = self.glib.g_async_queue_new()
        self.addCleanup(self.glib.g_async_queue_unref, other)
        ticket = Ticket(12, 6, None, 0)
        self.b.a90_factory_queue_push(other, C.byref(ticket))
        self.assertEqual(self.b.a90_factory_queue_pop(other), C.addressof(ticket))
        self.assertEqual(self.submit(2), 0)
        self.open()
        self.assertIsNone(self.b.a90_factory_queue_try_pop(other))
        id = self.submit(2)
        self.assertNotEqual(id, 0)
        self.process()
        self.assertEqual(self.b.a90_bridge_take(id), 1)

    def test_unsupported_factory_caps_pass_through(self):
        self.finish()
        self.start(b"video/x-h264,width=1280,height=720,alignment=au,stream-format=byte-stream")
        self.open()
        self.assertEqual(self.submit(2), 0)
        self.assertIn("width=(int)1280", self.actual_caps()[1])


    def test_producer_ack_then_forward_play_and_frames(self):
        self.assertEqual(self.b.a90_aap_control(0), 0)
        self.assertEqual(self.b.a90_aap_push(1, 1), 0)
        self.assertIsNone(self.b.a90_factory_queue_try_pop(self.queue))
        self.open()
        result = []
        worker = threading.Thread(target=lambda: result.append(self.b.a90_factory_queue_pop(self.queue)), daemon=True)
        worker.start()
        try:
            self.assertEqual(self.b.a90_aap_control(2), 1)
            self.assertEqual(self.b.a90_aap_control(0), 1)
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(Ticket.from_address(result[0]).type, 1)
            self.assertEqual(self.b.a90_aap_push(1, 10), 1)
            self.assertEqual(Ticket.from_address(self.b.a90_factory_queue_pop(self.queue)).type, 4)
            self.b.a90_aap_stop()
            self.assertEqual(Ticket.from_address(self.b.a90_factory_queue_pop(self.queue)).type, 3)
            self.assertEqual(self.b.a90_aap_control(0), 0)
            self.assertEqual(self.b.a90_aap_push(1, 1), 0)
        finally:
            if worker.is_alive():
                self.marker(6)
                worker.join(2)

    def test_producer_timeout_cancels_without_late_apply(self):
        self.open()
        start = time.monotonic()
        self.assertEqual(self.b.a90_aap_control(2), 0)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual(self.b.a90_aap_control(0), 0)
        self.assertEqual(self.b.a90_aap_push(1, 1), 0)
        self.process()
        self.assertEqual(self.actual_caps()[0], self.caps)

    def test_producer_shutdown_cancels_wait(self):
        self.open()
        result = []
        producer = threading.Thread(target=lambda: result.append(self.b.a90_aap_control(2)), daemon=True)
        producer.start()
        time.sleep(.02)
        marker = self.marker(6)
        producer.join(2)
        self.assertEqual(result, [0])
        self.assertEqual(self.b.a90_factory_queue_pop(self.queue), marker)
        self.assertEqual(self.b.a90_aap_control(0), 0)
        self.assertEqual(self.actual_caps()[0],self.caps)

    def test_producer_invalid_and_reset_revoke_ack(self):
        self.open()
        for op in (3, 4):
            worker = threading.Thread(target=lambda: self.b.a90_factory_queue_pop(self.queue), daemon=True)
            worker.start()
            try:
                self.assertEqual(self.b.a90_aap_control(1), 1)
                self.assertEqual(self.b.a90_aap_control(5), 1)
                self.b.a90_aap_control(op)
                self.assertEqual(self.b.a90_aap_control(5), 0)
                self.assertEqual(self.b.a90_aap_push(1, 1), 0)
            finally:
                self.marker()
                worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_producer_wide_then_exact_fallback(self):
        self.open()
        for profile in (2, 1):
            worker = threading.Thread(target=lambda: self.b.a90_factory_queue_pop(self.queue), daemon=True)
            worker.start()
            try:
                self.assertEqual(self.b.a90_aap_control(profile), 1)
                if profile == 2:
                    self.assertIn("width=(int)1280", self.actual_caps()[1])
                else:
                    self.assertEqual(self.actual_caps()[0], self.caps)
                self.assertEqual(self.b.a90_aap_control(5), 1)
                self.b.a90_aap_control(4)
            finally:
                self.marker()
                worker.join(2)
            self.assertFalse(worker.is_alive())


    def test_producer_repeat_start_active_pipeline(self):
        self.open()
        self.assertEqual(self.g.gst_element_set_state(self.pipeline, 2), 1)
        for profile, expected in ((1, 1), (1, 1), (2, 0)):
            worker = threading.Thread(target=lambda: self.b.a90_factory_queue_pop(self.queue), daemon=True)
            worker.start()
            try:
                self.assertEqual(self.b.a90_aap_control(profile), expected)
                self.assertEqual(self.b.a90_aap_control(5), expected)
                self.assertEqual(self.actual_caps()[0], self.caps)
                self.b.a90_aap_control(4)
            finally:
                self.marker()
                worker.join(2)
            self.assertFalse(worker.is_alive())
