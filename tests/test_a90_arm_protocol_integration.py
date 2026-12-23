"""Actual ARM protocol/companion instructions, synthetic external runtime.

The fixture maps all three ELF candidates and binds selected relocations by symbol name.
It is not an implementation or test of the target dynamic loader. GLib,
GStreamer, the clock, scheduling and selected factory exports are controlled shims.
"""
import io
import os
import select
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC,
)
from tools.patching import build_a90_aap_gate as gate
from tools.patching import build_a90_factory_bridge as streaming
from tools.qualification.check_a90_loader import verify_stage

BASE = 0x5000000
STREAM = 0x5100000
FACTORY_LINK, WORKER_POP = 0xd9e8, 0xab28
SHUTDOWN_PUSH, STARTUP_DRAIN, PIPELINE_UNREF = 0x8bb0, 0xc024, 0xaf28
DATA = 0x6000000
STUB = 0x7000000
STACK = 0x8000000
RETURN = STUB + 0xf000
SHUTDOWN = DATA + 0x1900
SINK, CALLBACK, PARENT, VECTOR, CONFIG, START = (DATA + x for x in (0,0x100,0x200,0x400,0x500,0x700))
PIPELINE, SOURCE, PARSER, OVERLAY, CAPS, QUEUE, FILTER, WIDE_CAPS, MARKER = (
    DATA + x for x in range(0x1000, 0x1900, 0x100))
REGS = (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
GLOBALS = dict(zip(("10m_pipeline","5m_src","7m_parse","11m_videoSink","12m_parserCaps","13m_TicketQueue"),
                   (PIPELINE,SOURCE,PARSER,OVERLAY,CAPS,QUEUE)))


class Fixture:
    def __init__(self, aap, companion, stream, *, enter_worker=True):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        # Linux enables the ARM target VFP/NEON state before userspace runs.
        self.uc.reg_write(UC_ARM_REG_C1_C0_2, 0xf00000)
        self.uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.events = []
        self.queue = deque()
        self.locks = set()
        self.state = 1
        self.pending_state = 0
        self.clock = 0
        self.schedule_worker = True
        self.worker_at_ns = 0
        self.worker_pending = False
        self.shutdown_on_poll = False
        self.cap = None
        self.stub_names = {}
        self.sockets = {}
        self.runtime_socket_name = None
        self.disconnect_on_poll = None
        self.map_elf(aap,0)
        self.map_elf(companion,BASE)
        self.map_elf(stream,STREAM)
        for address,size in ((DATA,0x10000),(STUB,0x10000),(STACK,0x10000)):
            self.uc.mem_map(address,size)
        self.aap = ELFFile(io.BytesIO(aap))
        self.companion = ELFFile(io.BytesIO(companion))
        self.exports = {s.name: BASE+s["st_value"] for s in self.companion.get_section_by_name(".dynsym").iter_symbols()
                        if s["st_shndx"] != "SHN_UNDEF" and s.name}
        globals_map = {}
        for i,(name,value) in enumerate(GLOBALS.items()):
            addr = DATA+0x2000+4*i
            self.word(addr,value)
            globals_map["_ZN14h264_streaming"+name+"E"] = addr
        # Bind every companion relocation; no test-only calls inside its code.
        for section_name in (".rel.dyn",".rel.plt"):
            section = self.companion.get_section_by_name(section_name)
            symbols = self.companion.get_section(section["sh_link"])
            for rel in section.iter_relocations():
                addr = BASE+rel["r_offset"]
                kind = rel["r_info_type"]
                if kind == 23: # R_ARM_RELATIVE
                    self.word(addr,BASE+self.read(addr))
                elif kind in (21,22): # R_ARM_GLOB_DAT / R_ARM_JUMP_SLOT
                    name = symbols.get_symbol(rel["r_info_sym"]).name
                    target = self.exports.get(name) or globals_map.get(name)
                    if target is None:
                        target = STUB+4*len(self.stub_names)
                        self.stub_names[target] = name
                    self.word(addr,target)
                else:
                    raise AssertionError(f"unexpected relocation {kind}")
        # Use actual patched AAP PLT/GOT instructions for all three imports.
        rels = self.aap.get_section_by_name(".rel.plt")
        symbols = self.aap.get_section(rels["sh_link"])
        found = set()
        for rel in rels.iter_relocations():
            name = symbols.get_symbol(rel["r_info_sym"]).name
            if name in gate.HOOKS.values():
                self.word(rel["r_offset"],self.exports[name])
                found.add(name)
        assert found == set(gate.HOOKS.values())
        # Run the factory's unmodified ARM BL/PLT at each redirected site.
        elf = ELFFile(io.BytesIO(stream))
        rels = elf.get_section_by_name(".rel.plt")
        symbols = elf.get_section(rels["sh_link"])
        found = set()
        for rel in rels.iter_relocations():
            name = symbols.get_symbol(rel["r_info_sym"]).name
            if name in streaming.HOOKS.values():
                self.word(STREAM + rel["r_offset"], self.exports[name])
                found.add(name)
            elif name == "_ZdlPv":
                target = STUB + 4 * len(self.stub_names)
                self.stub_names[target] = name
                self.word(STREAM + rel["r_offset"], target)
        assert found == set(streaming.HOOKS.values())
        # Real vtable entries from the exact executable; synthetic instances.
        sym = {x.name:x["st_value"] for x in self.aap.get_section_by_name(".dynsym").iter_symbols()}
        for addr,val in ((SINK,sym["_ZTV9VideoSink"]+8),(SINK+0x34,CALLBACK),
                         (CALLBACK,sym["_ZTV30C_BCM_AAP_Video_Sink_Callbacks"]+8),
                         (CALLBACK+4,PARENT),(PARENT+8,SINK),(PARENT+0xa8,DATA+0x3000),
                         (SINK+0x38,VECTOR),(SINK+0x3c,VECTOR+16),
                         (VECTOR+4,CONFIG),(VECTOR+12,CONFIG+0x40),
                         (CONFIG+0x14,1),(CONFIG+0x1c,0),(CONFIG+0x20,0),
                         (CONFIG+0x54,2),(CONFIG+0x5c,0),(CONFIG+0x60,240),
                         (START+0x14,7),(MARKER+4,1)):
            self.word(addr,val)
        self.uc.mem_write(0x350940,b"\x01") # stock frame-admission flag
        self.uc.hook_add(UC_HOOK_CODE,self.hook)
        self.word(SHUTDOWN + 4, 6)
        assert self.factory_branch(FACTORY_LINK, SOURCE, PARSER, CAPS) == 1
        if enter_worker:
            assert self.factory_branch(WORKER_POP, QUEUE) == MARKER

    def factory_branch(self, offset, *args):
        return self.factory_slice(offset, offset + 4, args)

    def reset_session(self, site):
        self.uc.reg_write(UC_ARM_REG_SP, STACK+0x5000)
        self.uc.emu_start(site, site+4, count=300000)
        assert self.uc.reg_read(UC_ARM_REG_PC) == site+4
        assert not self.locks

    def factory_slice(self, start, end, args, ticket=None):
        for reg, value in zip(REGS, args):
            self.uc.reg_write(reg, value)
        if ticket is not None:
            self.uc.reg_write(UC_ARM_REG_R4, ticket)
        self.uc.reg_write(UC_ARM_REG_SP, STACK + 0xa000)
        try:
            self.uc.emu_start(STREAM + start, STREAM + end, count=300000)
        except UcError as error:
            raise AssertionError(f"factory slice {start:#x}, PC {self.uc.reg_read(UC_ARM_REG_PC):#x}, events {self.events}") from error
        assert self.uc.reg_read(UC_ARM_REG_PC) == STREAM + end
        assert not self.locks
        return self.uc.reg_read(UC_ARM_REG_R0)

    def map_elf(self,data,base):
        elf = ELFFile(io.BytesIO(data))
        loads = [p for p in elf.iter_segments() if p["p_type"]=="PT_LOAD"]
        lo = min(p["p_vaddr"] for p in loads)&~0xfff
        hi = (max(p["p_vaddr"]+p["p_memsz"] for p in loads)+0xfff)&~0xfff
        self.uc.mem_map(base+lo,hi-lo)
        for p in loads:
            self.uc.mem_write(base+p["p_vaddr"],p.data())

    def read(self,address):
        return struct.unpack("<I",self.uc.mem_read(address,4))[0]

    def word(self,address,value):
        self.uc.mem_write(address,struct.pack("<I",value&0xffffffff))

    def ret(self,value=0,high=0):
        self.uc.reg_write(UC_ARM_REG_R0,value&0xffffffff)
        self.uc.reg_write(UC_ARM_REG_R1,high)
        self.uc.reg_write(UC_ARM_REG_PC,self.uc.reg_read(UC_ARM_REG_LR))

    def call(self,address,*args):
        for reg,val in zip(REGS,args):
            self.uc.reg_write(reg,val)
        self.uc.reg_write(UC_ARM_REG_SP,STACK+0x5000)
        self.uc.reg_write(UC_ARM_REG_LR,RETURN)
        for _ in range(600):
            self.uc.emu_start(address,RETURN,count=300000)
            if not self.worker_pending:
                break
            self.worker_pending=False
            producer = self.uc.context_save()
            marker = MARKER
            if self.shutdown_on_poll:
                self.factory_branch(SHUTDOWN_PUSH, QUEUE, SHUTDOWN)
                marker = SHUTDOWN
            assert self.factory_branch(WORKER_POP, QUEUE) == marker
            assert not self.locks
            self.events.append(("worker_return",))
            self.uc.context_restore(producer)
            address=self.uc.reg_read(UC_ARM_REG_PC)
        assert self.uc.reg_read(UC_ARM_REG_PC)==RETURN,hex(self.uc.reg_read(UC_ARM_REG_PC))
        assert not self.locks
        return self.uc.reg_read(UC_ARM_REG_R0)

    def start(self,index):
        self.word(START+0x18,index)
        # Real MediaSinkBase::handleStart -> VideoSink vtable -> callback ->
        # PLT -> ARM companion -> worker -> original playback callback.
        return self.call(0x224118,SINK,START)

    def route_start(self,index):
        # Synthetic parsed Start input. The actual routeMessage instruction
        # sequence calls handleStart and propagates its result.
        self.word(START+0x18,index)
        shared, buffer, payload = DATA+0x4100,DATA+0x4200,DATA+0x4300
        self.word(shared+4,buffer)
        self.word(buffer,payload)
        self.word(buffer+8,0)
        self.word(buffer+0xc,8)
        return self.call(0x224250,SINK,0,0x8001,shared)

    def hook(self,uc,address,size,_):
        if address in (0x251014,0x251094): # Start protobuf constructor/destructor
            self.ret()
            return
        if address == 0x2bb8d8: # Parse stub supplies synthetic Start fields
            obj=uc.reg_read(UC_ARM_REG_R0)
            self.word(obj+0x14,7)
            self.word(obj+0x18,self.read(START+0x18))
            self.ret(1)
            return
        if address in (0x15e6e8,0x15e7c8,0x15e214): # factory trace/log gate
            self.ret(0)
            return
        if address == 0x13b464: # stock semaphore signal
            self.events.append(("semaphore",))
            self.ret(1)
            return
        if address == 0x13a438: # stock clear-frame export (type 5)
            self.events.append(("clear",))
            self.ret()
            return
        name = self.stub_names.get(address)
        if name is None:
            return
        a,b,c,d = (uc.reg_read(r) for r in REGS)
        if name == "pthread_mutex_lock":
            assert a not in self.locks
            self.locks.add(a)
        elif name == "pthread_mutex_unlock":
            self.locks.remove(a)
        elif name == "g_async_queue_push":
            assert a==QUEUE
            self.queue.append(b)
            self.events.append(("enqueue",self.read(b+4),self.read(b+12)))
        elif name == "g_async_queue_pop":
            assert a==QUEUE and not self.locks
            self.ret(self.queue.popleft() if self.queue else MARKER)
            return
        elif name == "gst_util_get_timestamp":
            self.ret(self.clock&0xffffffff,self.clock>>32)
            return
        elif name == "usleep":
            assert not self.locks
            if self.disconnect_on_poll is not None:
                self.disconnect_on_poll.close()
                self.disconnect_on_poll = None
            self.clock += a*1000
            self.ret()
            if self.schedule_worker and self.queue and self.clock >= self.worker_at_ns:
                self.worker_pending=True
                uc.emu_stop()
            return
        elif name == "gst_element_get_state":
            assert a==PIPELINE
            self.word(b,self.state)
            self.word(c,self.pending_state)
            self.ret(1)
            return
        elif name == "gst_structure_get_int":
            key=bytes(uc.mem_read(b,8)).split(b"\0")[0]
            assert key in (b"width",b"height")
            self.word(c,800 if key==b"width" else 480)
            self.ret(1)
            return
        elif name == "gst_element_factory_make":
            self.ret(FILTER)
            return
        elif name == "gst_element_get_static_pad":
            # GStreamer frame measurement is exercised in the software image.
            self.ret(0)
            return
        elif name == "getsockopt":
            length_ptr = self.read(uc.reg_read(UC_ARM_REG_SP))
            value = self.sockets[a].getsockopt(b, c, self.read(length_ptr))
            if self.runtime_socket_name and c == socket.SO_PEERCRED:
                pid, _, gid = struct.unpack("<iII", value)
                value = struct.pack("<iII", pid, 2004, gid)
            uc.mem_write(d, value)
            self.word(length_ptr, len(value))
        elif name == "geteuid":
            self.ret(2017)
            return
        elif name == "socket":
            channel = socket.socket(a, b, c)
            self.sockets[channel.fileno()] = channel
            self.ret(channel.fileno())
            return
        elif name == "connect":
            self.assert_runtime_address(b, c)
            try:
                self.sockets[a].connect(self.runtime_socket_name)
            except ConnectionRefusedError:
                self.ret(-1)
                return
        elif name == "poll":
            assert b == 1 and c == 0
            fd, events, _ = struct.unpack("<ihh", uc.mem_read(a, 8))
            ready = select.poll()
            ready.register(self.sockets[fd], events)
            notices = ready.poll(0)
            if notices:
                uc.mem_write(a + 6, struct.pack("<h", notices[0][1]))
            self.ret(len(notices))
            return
        elif name == "getsockname":
            assert self.sockets[a].family == socket.AF_UNIX
            uc.mem_write(b, struct.pack("<H", socket.AF_UNIX))
            self.word(c, 2)
        elif name == "send":
            try:
                self.ret(self.sockets[a].send(bytes(uc.mem_read(b, c)), d))
            except (BrokenPipeError, ConnectionResetError):
                self.ret(-1)
            return
        elif name == "close":
            self.sockets.pop(a).close()
        elif name == "memset":
            uc.mem_write(a, bytes([b & 0xff]) * c)
            self.ret(a)
            return
        elif name in ("gst_mini_object_ref","gst_caps_get_structure"):
            self.ret(a)
            return
        elif name == "gst_caps_new_simple":
            self.events.append(("new_caps",))
            self.ret(WIDE_CAPS)
            return
        elif name == "gst_video_overlay_set_render_rectangle":
            h=self.read(uc.reg_read(UC_ARM_REG_SP))
            self.events.append(("rectangle",d,h))
            self.ret(1)
            return
        elif name == "g_object_set":
            assert a==FILTER
            self.cap=c
            self.events.append(("caps",c))
        elif name in ("h264StreamingPlay","h264StreamingPushData","h264StreamingStop"):
            self.events.append((name,))
        elif name in ("gst_video_overlay_get_type","g_type_check_instance_is_a",
                      "gst_caps_get_size","gst_structure_has_name","gst_bin_add",
                      "gst_element_link","gst_fraction_get_type"):
            self.ret(1)
            return
        elif name == "g_async_queue_try_pop":
            assert a == QUEUE and not self.locks
            self.ret(self.queue.popleft() if self.queue else 0)
            return
        elif name == "_ZdlPv":
            self.events.append(("factory_delete", a))
        elif name == "gst_object_unref":
            self.events.append(("factory_unref", a))
        elif name == "gst_mini_object_unref":
            pass
        else:
            raise AssertionError(f"unexpected external call {name}")
        self.ret()

    def assert_runtime_address(self, address, size):
        assert self.runtime_socket_name
        assert bytes(self.uc.mem_read(address, size)) == b"\x01\x00\0a90.projection.v1"


@unittest.skipUnless(all(os.getenv(x) for x in ("ETM_ORIGINAL_AAP","ETM_ORIGINAL_STREAM","A90_TARGET_LIBS")),
                     "requires exact stock AAP, streaming ELF and A90 target libraries")
class ProtocolIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path=Path(tmp.name)/"companion.so"
        subprocess.run([sys.executable,"-m","tools.native.build_a90_factory_bridge",
                        os.environ["ETM_ORIGINAL_STREAM"],os.environ["A90_TARGET_LIBS"],str(path)],check=True)
        cls.companion=path.read_bytes()
        cls.aap=gate.build(Path(os.environ["ETM_ORIGINAL_AAP"]).read_bytes())

        cls.stream = streaming.build(Path(os.environ["ETM_ORIGINAL_STREAM"]).read_bytes())
        supplied = os.getenv("A90_RUNTIME_STAGE")
        if supplied:
            stage = Path(supplied)
            verify_stage(stage)
            if (stage / "bcm_aap").read_bytes() != cls.aap or (
                    stage / "lib/libh264streaming.so.0.1").read_bytes() != cls.stream:
                raise ValueError("runtime stage does not match the candidate generators")
            cls.companion = (stage / "lib/liba90_factory_bridge.so").read_bytes()

    def fixture(self, **kwargs):
        return Fixture(self.aap, self.companion, self.stream, **kwargs)

    def test_real_start_route_applies_profile_before_semaphore_and_play(self):
        f=self.fixture()
        f.events.clear()
        self.assertEqual(f.route_start(1),0)
        self.assertEqual(f.events,[("enqueue",7,2),("new_caps",),("rectangle",1280,720),
                                  ("caps",WIDE_CAPS),("worker_return",),("semaphore",),("h264StreamingPlay",)])
        self.assertEqual(f.call(0x166060,DATA+0x4000,16),1)
        self.assertEqual(f.events[-1],("h264StreamingPushData",))

    def test_rejected_start_propagates_and_does_not_signal_or_play(self):
        f=self.fixture()
        f.events.clear()
        self.assertEqual(f.route_start(2),0xffffffff)
        self.assertEqual(f.events,[])
        f.schedule_worker=False
        self.assertEqual(f.start(1),0xffffffff)
        self.assertEqual(f.events,[("enqueue",7,2)])
        self.assertEqual(f.call(0x166060,DATA+0x4000,16),0)
        f.factory_branch(WORKER_POP, QUEUE)
        self.assertEqual(f.cap,CAPS)
        self.assertNotIn(("h264StreamingPlay",),f.events)

    def test_protocol_stop_repeat_start_and_stopped_fallback(self):
        f=self.fixture()
        self.assertEqual(f.start(1),0)
        f.state=4 # factory playing; protocol Stop emits type 5, not NULL
        f.events.clear()
        self.assertEqual(f.call(0x22415c,SINK,START),0)
        self.assertEqual(f.start(1),0)
        self.assertEqual(f.events,[("clear",),("enqueue",7,2),("worker_return",),
                                   ("semaphore",),("h264StreamingPlay",)])
        f.events.clear()
        self.assertEqual(f.start(0),0xffffffff)
        self.assertEqual(f.events,[("enqueue",7,1),("worker_return",)])
        self.assertEqual(f.cap,WIDE_CAPS)
        f.state=1
        self.assertEqual(f.start(0),0)
        self.assertEqual(f.cap,CAPS)
        self.assertIn(("rectangle",800,480),f.events)

    def test_startup_does_not_admit_until_worker_enters_factory_pop(self):
        f = self.fixture(enter_worker=False)
        self.assertEqual(f.start(1), 0xffffffff)
        self.assertEqual(f.call(0x166060, DATA+0x4000, 16), 0)
        self.assertEqual(f.events, [("caps", CAPS)])
        self.assertEqual(f.factory_branch(WORKER_POP, QUEUE), MARKER)
        self.assertEqual(f.start(1), 0)

    def test_worker_must_not_apply_a_request_dispatched_at_deadline(self):
        f = self.fixture()
        f.worker_at_ns = 500_000_000
        f.events.clear()
        self.assertEqual(f.start(1), 0xffffffff)
        self.assertEqual(f.clock, 500_000_000)
        self.assertEqual(f.cap, CAPS)
        self.assertEqual(f.events, [("enqueue", 7, 2), ("worker_return",)])
        self.assertEqual(f.call(0x166060, DATA+0x4000, 16), 0)

    def test_null_with_pending_transition_does_not_accept_wide(self):
        f = self.fixture()
        f.pending_state = 4
        self.assertEqual(f.start(1), 0xffffffff)
        self.assertEqual(f.cap, CAPS)
        self.assertNotIn(("h264StreamingPlay",), f.events)

    def test_shutdown_cancels_pending_start_and_preserves_legacy_cleanup(self):
        f = self.fixture()
        f.shutdown_on_poll = True
        f.events.clear()
        self.assertEqual(f.start(1), 0xffffffff)
        self.assertEqual(f.events, [("enqueue", 7, 2), ("enqueue", 6, 0), ("worker_return",)])
        f.factory_slice(0xa558, 0xa574, (), ticket=SHUTDOWN)
        self.assertEqual(f.events[-1], ("factory_delete", SHUTDOWN))
        self.assertEqual(f.factory_branch(STARTUP_DRAIN, QUEUE), 0)
        f.factory_branch(PIPELINE_UNREF, PIPELINE)
        self.assertEqual(f.events[-1], ("factory_unref", PIPELINE))
        self.assertEqual(f.call(0x166060, DATA+0x4000, 16), 0)
        self.assertEqual(f.cap, CAPS)


@unittest.skipUnless(all(os.getenv(x) for x in (
    "ETM_ORIGINAL_AAP", "ETM_ORIGINAL_STREAM", "A90_TARGET_LIBS", "A90_IPC_LIBC")),
    "requires the exact A90 executable, streaming library, and IPC runtime")
class ProjectionSessionIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name) / "ipc-worker.so"
        subprocess.run([sys.executable, "-m", "tools.native.build_a90_factory_bridge",
                        os.environ["ETM_ORIGINAL_STREAM"], os.environ["A90_TARGET_LIBS"],
                        str(path), "--ipc-libc", os.environ["A90_IPC_LIBC"]], check=True)
        cls.companion = path.read_bytes()
        cls.aap = gate.build(Path(os.environ["ETM_ORIGINAL_AAP"]).read_bytes(), dual_profile=True)
        cls.stream = streaming.build(Path(os.environ["ETM_ORIGINAL_STREAM"]).read_bytes())

    def register(self, fixture):
        worker, desktop = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.addCleanup(worker.close)
        self.addCleanup(desktop.close)
        desktop.settimeout(1)
        fixture.sockets[worker.fileno()] = worker
        self.assertEqual(fixture.call(fixture.exports["a90_projection_register"],
                                      worker.fileno(), os.getpid(), os.getuid()), 1)
        return desktop

    def start_wide(self, fixture, desktop):
        self.assertEqual(fixture.route_start(1), 0)
        self.assertEqual(fixture.events[-1], ("h264StreamingPlay",))
        return self.read_selection(desktop)

    def read_selection(self, desktop):
        notice = desktop.recv(28)
        self.assertEqual(len(notice), 12)
        self.assertEqual(notice[:4], b"A9S\x01")
        request = struct.unpack_from("<I", notice, 4)[0]
        self.assertEqual(notice[8:], b"\x02\x00\x00\x00")
        completion = desktop.recv(28)
        self.assertEqual(struct.unpack("<4sQQIB3x", completion),
                         (b"A9P\x01", 1, request, request, 1))
        return request

    def runtime_listener(self, fixture):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(listener.close)
        listener.settimeout(1)
        listener.bind("\0a90-test-" + os.urandom(8).hex())
        fixture.runtime_socket_name = listener.getsockname()
        listener.listen(4)
        return listener

    def accept_runtime(self, listener):
        peer, _ = listener.accept()
        self.addCleanup(peer.close)
        peer.settimeout(1)
        return peer

    def test_factory_worker_connects_automatically_after_each_reset(self):
        f = Fixture(self.aap, self.companion, self.stream)
        listener = self.runtime_listener(f)
        control = f.exports["a90_aap_control"]
        self.assertEqual(f.call(control, 6), 1)
        probe = self.accept_runtime(listener)
        f.reset_session(gate.START_RESET)
        self.assertEqual(probe.recv(28), b"")

        self.assertEqual(f.route_start(1), 0)
        first = self.accept_runtime(listener)
        first_id = self.read_selection(first)
        self.assertEqual(f.events[-1], ("h264StreamingPlay",))
        f.state = 4
        self.assertEqual(f.call(0x22415c, SINK, START), 0)
        f.reset_session(gate.STOP_RESET)
        self.assertEqual(first.recv(28), b"")

        f.reset_session(gate.START_RESET)
        self.assertEqual(f.route_start(1), 0)
        second = self.accept_runtime(listener)
        second_id = self.read_selection(second)
        self.assertGreater(second_id, first_id)
        self.assertEqual(f.events[-1], ("h264StreamingPlay",))
        self.assertEqual(f.call(f.exports["a90_projection_publish_frame"], first_id), 0)
        f.reset_session(gate.STOP_RESET)
        self.assertEqual(second.recv(28), b"")

    def test_factory_worker_plays_stock_with_listener_down(self):
        f = Fixture(self.aap, self.companion, self.stream)
        listener = self.runtime_listener(f)
        listener.close()
        self.assertEqual(f.call(f.exports["a90_aap_control"], 6), 0)
        self.assertEqual(f.route_start(0), 0)
        self.assertEqual(f.cap, CAPS)
        self.assertEqual(f.events[-1], ("h264StreamingPlay",))

    def test_real_arm_reset_closes_old_channel_and_accepts_second_session(self):
        f = Fixture(self.aap, self.companion, self.stream)
        f.reset_session(gate.START_RESET)
        first = self.register(f)
        first_id = self.start_wide(f, first)
        f.state = 4
        self.assertEqual(f.call(0x22415c, SINK, START), 0)
        f.reset_session(gate.STOP_RESET)
        self.assertEqual(first.recv(28), b"")
        f.reset_session(gate.START_RESET)
        second = self.register(f)
        second_id = self.start_wide(f, second)
        self.assertGreater(second_id, first_id)
        publish = f.exports["a90_projection_publish_frame"]
        self.assertEqual(f.call(publish, first_id), 0)
        self.assertEqual(f.call(publish, second_id), 1)
        self.assertEqual(struct.unpack("<4sIB3x", second.recv(28)),
                         (b"A9F\x01", second_id, 2))

    def test_stock_profile_starts_after_reset_without_desktop(self):
        f = Fixture(self.aap, self.companion, self.stream)
        desktop = self.register(f)
        f.reset_session(gate.START_RESET)
        self.assertEqual(desktop.recv(28), b"")
        self.assertEqual(f.route_start(1), 0xffffffff)
        self.assertEqual(f.route_start(0), 0)
        self.assertEqual(f.cap, CAPS)
        self.assertEqual(f.events[-1], ("h264StreamingPlay",))

    def test_stock_profile_survives_disconnect_before_completion(self):
        f = Fixture(self.aap, self.companion, self.stream)
        self.start_wide(f, self.register(f))
        f.reset_session(gate.STOP_RESET)
        f.reset_session(gate.START_RESET)
        f.disconnect_on_poll = self.register(f)
        self.assertEqual(f.route_start(0), 0)
        self.assertEqual(f.cap, CAPS)
        self.assertIn(("rectangle", 800, 480), f.events)
        self.assertEqual(f.events[-1], ("h264StreamingPlay",))
