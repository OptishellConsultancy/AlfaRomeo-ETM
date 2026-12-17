"""Host-native GStreamer integration tests. No target decoding/Wayland display."""
import ctypes as C
import ctypes.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PTR = C.c_void_p


class Stream(C.Structure):
    _fields_ = [("pipeline", PTR), ("filter", PTR), ("overlay", PTR),
                ("profile", C.c_uint), ("fallback_caps", PTR)]


class Ticket(C.Structure):
    _fields_ = [("id", C.c_uint32), ("type", C.c_uint32),
                ("buffer", PTR), ("profile", C.c_uint32)]


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


@unittest.skipUnless(shutil.which("gcc") and all(
    ctypes.util.find_library(n) for n in ("gstreamer-1.0", "gobject-2.0", "gstvideo-1.0", "glib-2.0")
), "requires GCC and GStreamer 1.x host runtimes")
class NativeStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name)/"worker.so"
        subprocess.run([
            "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
            "-Wl,--no-undefined", "-o", str(path),
            str(ROOT/"tools/native/a90_stream_reconfigure.c"),
            "-l:libgstreamer-1.0.so.0", "-l:libgobject-2.0.so.0", "-l:libgstvideo-1.0.so.0",
        ], check=True)
        cls.g = C.CDLL("libgstreamer-1.0.so.0")
        cls.obj = C.CDLL("libgobject-2.0.so.0")
        cls.glib = C.CDLL("libglib-2.0.so.0")
        cls.worker = C.CDLL(str(path))
        bind(cls.g,"gst_init",None,PTR,PTR)(None,None)
        for obj,name,result,args in (
            (cls.g,"gst_pipeline_new",PTR,(C.c_char_p,)),
            (cls.g,"gst_element_factory_make",PTR,(C.c_char_p,C.c_char_p)),
            (cls.g,"gst_bin_add",C.c_int,(PTR,PTR)),
            (cls.g,"gst_element_link",C.c_int,(PTR,PTR)),
            (cls.g,"gst_element_set_state",C.c_int,(PTR,C.c_int)),
            (cls.g,"gst_element_get_static_pad",PTR,(PTR,C.c_char_p)),
            (cls.g,"gst_pad_is_linked",C.c_int,(PTR,)),
            (cls.g,"gst_object_unref",None,(PTR,)),
            (cls.g,"gst_mini_object_unref",None,(PTR,)),
            (cls.g,"gst_caps_to_string",PTR,(PTR,)),
            (cls.g,"gst_caps_from_string",PTR,(C.c_char_p,)),
            (cls.g,"gst_caps_is_equal",C.c_int,(PTR,PTR)),
            (cls.obj,"g_object_get",None,(PTR,C.c_char_p)),
            (cls.glib,"g_free",None,(PTR,)),
            (cls.worker,"a90_stream_attach_factory",C.c_int,(C.POINTER(Stream),PTR,PTR,PTR,PTR,PTR)),
            (cls.worker,"a90_stream_attach",C.c_int,(C.POINTER(Stream),PTR,PTR,PTR,PTR)),
            (cls.worker,"a90_stream_dispatch",C.c_int,(C.POINTER(Stream),C.POINTER(Ticket))),
            (cls.worker,"a90_stream_reset",None,(C.POINTER(Stream),)),
        ):
            bind(obj,name,result,*args)
        for plugin in (b"appsrc",b"h264parse",b"waylandsink",b"fakesink",b"capsfilter"):
            p=cls.g.gst_element_factory_make(plugin,None)
            if not p:
                raise unittest.SkipTest(f"missing host GStreamer plugin {plugin!r}")
            cls.g.gst_object_unref(p)

    def setUp(self):
        self.new_pipeline()

    def new_pipeline(self):
        self.pipeline = self.g.gst_pipeline_new(None)
        self.addCleanup(self.g.gst_object_unref,self.pipeline)
        self.addCleanup(self.g.gst_element_set_state,self.pipeline,1)
        self.source = self.element(b"appsrc")
        self.parser = self.element(b"h264parse")
        self.sink = self.element(b"fakesink")
        self.assertTrue(self.g.gst_element_link(self.parser,self.sink))
        # Actual GStreamer overlay object, not connected to a display.
        self.overlay = self.g.gst_element_factory_make(b"waylandsink",None)
        self.addCleanup(self.g.gst_object_unref,self.overlay)
        self.stream = Stream()
        self.addCleanup(self.worker.a90_stream_reset,C.byref(self.stream))

    def element(self, name):
        p=self.g.gst_element_factory_make(name,None)
        self.assertTrue(p)
        self.assertTrue(self.g.gst_bin_add(self.pipeline,p))
        return p

    def attach(self):
        return self.worker.a90_stream_attach(C.byref(self.stream),self.pipeline,
                                             self.source,self.parser,self.overlay)

    def dispatch(self, profile, kind=7, buffer=None):
        return self.worker.a90_stream_dispatch(C.byref(self.stream),
                                              C.byref(Ticket(0,kind,buffer,profile)))

    def caps(self):
        caps=PTR()
        self.obj.g_object_get(self.stream.filter,b"caps",C.byref(caps),PTR())
        self.assertTrue(caps)
        raw=self.g.gst_caps_to_string(caps)
        try:
            return C.string_at(raw).decode()
        finally:
            self.glib.g_free(raw)
            self.g.gst_mini_object_unref(caps)

    def assert_dimensions(self, width, height):
        s=self.caps()
        for expected in ("video/x-h264","stream-format=(string)byte-stream",
                         "alignment=(string)au","framerate=(fraction)0/1",
                         f"width=(int){width}",f"height=(int){height}"):
            self.assertIn(expected,s)

    def test_actual_caps_reselect_both_directions(self):
        self.assertEqual(self.attach(),1)
        self.assert_dimensions(800,480)
        for profile,w,h in ((2,1280,720),(2,1280,720),(1,800,480),(2,1280,720)):
            self.assertEqual(self.dispatch(profile),1)
            self.assertEqual(self.stream.profile,profile)
            self.assert_dimensions(w,h)

    def test_other_tickets_and_invalid_profile_do_not_mutate(self):
        self.assertEqual(self.attach(),1)
        for kind in range(7):
            self.assertEqual(self.dispatch(2,kind),0)
        for p in (0,3,99):
            self.assertEqual(self.dispatch(p),-1)
        self.assertEqual(self.dispatch(2,buffer=1),-1)
        self.assert_dimensions(800,480)
        self.assertEqual(self.stream.profile,1)

    def test_ready_pipeline_rejects_reconfigure(self):
        self.assertEqual(self.attach(),1)
        self.assertEqual(self.g.gst_element_set_state(self.pipeline,2),1)
        self.assertEqual(self.dispatch(2),-1)
        self.assert_dimensions(800,480)
        self.assertEqual(self.g.gst_element_set_state(self.pipeline,1),1)
        self.assertEqual(self.dispatch(2),1)
        self.assert_dimensions(1280,720)

    def test_same_profile_acknowledgement_does_not_require_stopped_state(self):
        self.assertEqual(self.attach(),1)
        self.assertEqual(self.g.gst_element_set_state(self.pipeline,2),1)
        self.assertEqual(self.dispatch(1),1)
        self.assert_dimensions(800,480)
        self.assertEqual(self.dispatch(2),-1)
        self.assertEqual(self.stream.profile,1)

    def test_failed_link_rolls_back_source_connection(self):
        other=self.element(b"appsrc")
        self.assertTrue(self.g.gst_element_link(other,self.parser))
        self.assertEqual(self.attach(),0)
        self.assertFalse(self.stream.filter)
        pad=self.g.gst_element_get_static_pad(self.source,b"src")
        try:
            self.assertFalse(self.g.gst_pad_is_linked(pad))
        finally:
            self.g.gst_object_unref(pad)

    def test_invalid_overlay_and_duplicate_attach(self):
        self.assertEqual(self.worker.a90_stream_attach(C.byref(self.stream),self.pipeline,
                         self.source,self.parser,self.sink),0)
        self.assertEqual(self.attach(),1)
        original=self.stream.filter
        self.assertEqual(self.attach(),0)
        self.assertEqual(self.stream.filter,original)
        self.assert_dimensions(800,480)

    def test_teardown_rejects_stale_ticket_and_reconnects(self):
        self.assertEqual(self.attach(),1)
        self.assertEqual(self.dispatch(2),1)
        self.worker.a90_stream_reset(C.byref(self.stream))
        self.assertEqual(self.dispatch(1),-1)
        self.assertFalse(self.stream.pipeline)
        self.assertFalse(self.stream.filter)
        # New stream objects, not the old pipeline/filter.
        self.new_pipeline()
        self.assertEqual(self.attach(),1)
        self.assert_dimensions(800,480)
        self.assertEqual(self.dispatch(2),1)
        self.assert_dimensions(1280,720)

    def test_factory_caps_restored_exactly(self):
        factory = self.g.gst_caps_from_string(b"video/x-h264,width=800,height=480,alignment=au,framerate=0/1,stream-format=byte-stream,custom-field=original")
        self.assertTrue(factory)
        self.addCleanup(self.g.gst_mini_object_unref,factory)
        self.assertEqual(self.worker.a90_stream_attach_factory(C.byref(self.stream),self.pipeline,self.source,self.parser,self.overlay,factory),1)
        self.assertIn("custom-field=(string)original",self.caps())
        self.assertEqual(self.dispatch(2),1)
        self.assertNotIn("custom-field",self.caps())
        self.assertEqual(self.dispatch(1),1)
        caps=PTR()
        self.obj.g_object_get(self.stream.filter,b"caps",C.byref(caps),PTR())
        try:
            self.assertTrue(self.g.gst_caps_is_equal(factory,caps))
            self.assertEqual(caps.value,factory)
        finally:
            self.g.gst_mini_object_unref(caps)

    def test_factory_caps_reject_other_geometry(self):
        for spec in (b"video/x-h264,width=1280,height=720",b"video/x-raw,width=800,height=480",b"video/x-h264,width=800",b"ANY"):
            caps=self.g.gst_caps_from_string(spec)
            try:
                self.assertEqual(self.worker.a90_stream_attach_factory(C.byref(self.stream),self.pipeline,self.source,self.parser,self.overlay,caps),0)
                self.assertFalse(self.stream.fallback_caps)
                self.assertFalse(self.stream.filter)
            finally:
                self.g.gst_mini_object_unref(caps)
        self.assertEqual(self.attach(),1)

    def test_factory_caps_survive_caller_release_and_reset(self):
        factory = self.g.gst_caps_from_string(b"video/x-h264,width=800,height=480,custom-field=original")
        self.assertTrue(factory)
        try:
            self.assertEqual(self.worker.a90_stream_attach_factory(C.byref(self.stream),self.pipeline,self.source,self.parser,self.overlay,factory),1)
        finally:
            self.g.gst_mini_object_unref(factory)
        self.assertEqual(self.dispatch(2),1)
        self.assertEqual(self.dispatch(1),1)
        self.assertIn("custom-field=(string)original",self.caps())
        self.worker.a90_stream_reset(C.byref(self.stream))
        self.assertFalse(self.stream.fallback_caps)
        self.assertEqual(self.dispatch(2),-1)
        self.worker.a90_stream_reset(C.byref(self.stream))
