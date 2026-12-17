"""Actual ARM protocol/companion instructions, synthetic external runtime.

The fixture maps ELF LOADs and binds selected relocations by symbol name.
It is not an implementation or test of the target dynamic loader. GLib,
GStreamer, the clock, scheduling and factory exports are controlled shims.
"""
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)
from tools.patching import build_a90_aap_gate as gate

BASE = 0x5000000
DATA = 0x6000000
STUB = 0x7000000
STACK = 0x8000000
RETURN = STUB + 0xf000
WORKER_RETURN = RETURN + 4
SINK, CALLBACK, PARENT, VECTOR, CONFIG, START = (DATA + x for x in (0,0x100,0x200,0x400,0x500,0x700))
PIPELINE, SOURCE, PARSER, OVERLAY, CAPS, QUEUE, FILTER, WIDE_CAPS, MARKER = (
    DATA + x for x in range(0x1000, 0x1900, 0x100))
REGS = (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
GLOBALS = dict(zip(("10m_pipeline","5m_src","7m_parse","11m_videoSink","12m_parserCaps","13m_TicketQueue"),
                   (PIPELINE,SOURCE,PARSER,OVERLAY,CAPS,QUEUE)))


class Fixture:
    def __init__(self, aap, companion):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.events = []
        self.queue = deque()
        self.locks = set()
        self.state = 1
        self.clock = 0
        self.schedule_worker = True
        self.worker_pending = False
        self.cap = None
        self.stub_names = {}
        self.map_elf(aap,0)
        self.map_elf(companion,BASE)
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
        assert self.call(self.exports["a90_factory_link_filtered"],SOURCE,PARSER,CAPS)==1
        assert self.call(self.exports["a90_factory_queue_pop"],QUEUE)==MARKER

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
            self.uc.reg_write(UC_ARM_REG_R0,QUEUE)
            self.uc.reg_write(UC_ARM_REG_SP,STACK+0xa000)
            self.uc.reg_write(UC_ARM_REG_LR,WORKER_RETURN)
            self.uc.emu_start(self.exports["a90_factory_queue_pop"],WORKER_RETURN,count=300000)
            assert self.uc.reg_read(UC_ARM_REG_PC)==WORKER_RETURN
            assert self.uc.reg_read(UC_ARM_REG_R0)==MARKER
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
            self.clock += a*1000
            self.ret()
            if self.schedule_worker and self.queue:
                self.worker_pending=True
                uc.emu_stop()
            return
        elif name == "gst_element_get_state":
            assert a==PIPELINE
            self.word(b,self.state)
            self.word(c,0)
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
        elif name == "gst_mini_object_unref":
            pass
        else:
            raise AssertionError(f"unexpected external call {name}")
        self.ret()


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

    def fixture(self):
        return Fixture(self.aap,self.companion)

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
        f.call(f.exports["a90_factory_queue_pop"],QUEUE)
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
