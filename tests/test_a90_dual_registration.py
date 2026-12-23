"""Offline execution of registration and accepted-vector lookup in ARM."""
import hashlib
import io
import os
import struct
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)
from tools.patching.build_adaptive_aap import (
    ORIGINAL_SHA256, PROFILE, PROFILE_SITE, GETENV, SYSCALL,
)
from tools.patching.build_aap_selection_probe import resolver
from tools.patching.build_a90_aap_gate import CONTROL_PLT, build, restore

CODE, DATA, STACK = 0x500000, 0x600000, 0x700000
SINK, PARENT, CALLBACK, VECTOR = DATA, DATA+0x100, DATA+0x200, DATA+0x300
RETURN, LOOKUP = CODE+0x400, CODE+0x200
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)


@unittest.skipUnless(os.getenv('ETM_ORIGINAL_AAP'), 'exact A90 image required')
class RegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = Path(os.environ['ETM_ORIGINAL_AAP']).read_bytes()
        if hashlib.sha256(cls.stock).hexdigest() != ORIGINAL_SHA256:
            raise ValueError('wrong stock AAP')

    def exercise(self, panel=(1280,480), *, env=False, open_error=False,
                 ioctl_error=False, stock=False, growth=False, desktop_ready=True):
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        image = self.stock if stock else build(self.stock, dual_profile=True)
        elf = ELFFile(io.BytesIO(image))
        loads = [p for p in elf.iter_segments() if p['p_type']=='PT_LOAD']
        lo = min(p['p_vaddr'] for p in loads)&~0xfff
        hi = (max(p['p_vaddr']+p['p_memsz'] for p in loads)+0xfff)&~0xfff
        uc.mem_map(lo,hi-lo)
        for p in loads:
            uc.mem_write(p['p_vaddr'],p.data())
        for address in (CODE,DATA,STACK):
            uc.mem_map(address,0x1000)
        def write(address,value):
            uc.mem_write(address,struct.pack('<I',value))
        def read(address):
            return struct.unpack('<I',uc.mem_read(address,4))[0]
        def regs():
            return tuple(uc.reg_read(r) for r in REGS)
        def ret(value):
            uc.reg_write(UC_ARM_REG_R0,value&0xffffffff)
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        uc.mem_write(LOOKUP,resolver(LOOKUP))
        for addr,val in ((PARENT+8,SINK),(PARENT+24,1),(CALLBACK+4,PARENT),
                         (SINK+0x38,0 if growth else VECTOR),
                         (SINK+0x3c,0 if growth else VECTOR),
                         (SINK+0x40,0 if growth else VECTOR+16)):
            write(addr,val)
        uc.mem_write(DATA+0x800,b'/dev/customfb\0')
        calls, syscalls, allocations, freed, probes = [], [], [], [], []
        initial_sp = STACK+0x800
        def hook(u,address,size,data):
            r0,r1,r2,r3 = regs()
            sp = u.reg_read(UC_ARM_REG_SP)
            if address == GETENV:
                self.assertEqual(bytes(u.mem_read(r0,12)),b'FRAMEBUFFER\0')
                ret(DATA+0x800 if env else 0)
            elif address == SYSCALL:
                syscalls.append(r0)
                if r0 == 5:
                    expected = b'/dev/customfb\0' if env else b'/dev/fb0\0'
                    self.assertEqual(bytes(u.mem_read(r1,len(expected))),expected)
                    self.assertEqual((r2,r3),(0,0))
                    ret(-1 if open_error else 7)
                elif r0 == 54:
                    self.assertEqual((r1,r2),(7,0x4600))
                    if not ioctl_error:
                        write(r3,panel[0]);write(r3+4,panel[1])
                    ret(-1 if ioctl_error else 0)
                elif r0 == 6:
                    self.assertEqual(r1,7);ret(0)
                else:
                    self.fail('unexpected syscall')
            elif address == CONTROL_PLT:
                self.assertEqual(r0, 6)
                probes.append(r0)
                ret(int(desktop_ready))
            elif address == PROFILE:
                self.assertEqual(sp%8,0)
                calls.append(regs()+tuple(read(sp+x) for x in (0,4,8,12)))
                # Execute stock registration, its real enum validators and
                # vector insert/refcount instructions, not a fake append.
            elif address == 0x13a690:  # operator new
                self.assertIn(r0,(0x34,4,8,16))
                addr = DATA+0x400+len(allocations)*0x40
                allocations.append(addr)
                ret(addr)
            elif address == 0x13a570:  # operator delete
                self.assertIn(r0,allocations); self.assertNotIn(r0,freed)
                freed.append(r0);ret(0)
            elif address == 0x242fd0:  # protobuf constructor; zeroed allocation
                self.assertEqual(r0,allocations[-1]);ret(r0)
        uc.hook_add(UC_HOOK_CODE,hook)
        uc.reg_write(UC_ARM_REG_R4,PARENT)
        uc.reg_write(UC_ARM_REG_SP,initial_sp)
        # Execute stock argument preparation and the call, stopping at the
        # next original instruction (which discards the registration index).
        uc.emu_start(0x160d1c,PROFILE_SITE+4,count=4000)
        self.assertEqual(uc.reg_read(UC_ARM_REG_PC),PROFILE_SITE+4)
        self.assertEqual(uc.reg_read(UC_ARM_REG_SP),initial_sp)
        self.assertEqual(uc.reg_read(UC_ARM_REG_R4),PARENT)
        self.assertEqual(read(PARENT+24),1)
        small = (SINK,1,1,0,0,160,0,10000)
        wide = (SINK,2,1,0,240,174,0,10000)
        self.assertEqual(tuple(read(initial_sp+x) for x in (0,4,8,12)),small[4:])
        wide_panel = panel == (1280,480) and not (stock or open_error or ioctl_error)
        self.assertEqual(probes, [6] if wide_panel else [])
        expected = [wide,small] if wide_panel and desktop_ready else [small]
        self.assertEqual(calls,expected)
        vector = read(SINK+0x38)
        self.assertEqual(read(SINK+0x3c),vector+8*len(expected))
        if growth:
            self.assertEqual(len(freed),len(expected)-1)
            self.assertNotIn(vector,freed)
        else:
            self.assertEqual(vector,VECTOR)
            self.assertFalse(freed)
        for index,args in enumerate(expected):
            config = read(vector+8*index+4)
            control = read(vector+8*index)
            self.assertEqual(read(control),1)
            self.assertNotIn(control,freed)
            self.assertNotIn(config,freed)
            self.assertEqual(tuple(read(config+x) for x in (0x14,0x18,0x1c,0x20,0x24,0x28,0x30)),
                             (args[1],2,*args[3:]))
            # The original acceptance resolver must classify the actual
            # registered entries, not an assumed order.
            uc.reg_write(UC_ARM_REG_R0,CALLBACK)
            uc.reg_write(UC_ARM_REG_R1,index)
            uc.reg_write(UC_ARM_REG_LR,RETURN)
            uc.emu_start(LOOKUP,RETURN,count=200)
            self.assertEqual(uc.reg_read(UC_ARM_REG_PC),RETURN)
            self.assertEqual(uc.reg_read(UC_ARM_REG_R0),args[1])
        self.assertEqual(syscalls,[] if stock else [5] if open_error else [5,54,6])

    def test_stock_control(self):
        self.exercise(stock=True)

    def test_dual_profile_candidate_roundtrip(self):
        candidate = build(self.stock, dual_profile=True)
        self.assertEqual(restore(candidate, self.stock, dual_profile=True), self.stock)
        elf = ELFFile(io.BytesIO(candidate))
        paths = [tag.runpath for tag in elf.get_section_by_name(".dynamic").iter_tags("DT_RUNPATH")]
        self.assertEqual(paths, ["/opt/media/lib"])
        with self.assertRaises(ValueError):
            restore(candidate, self.stock)

    def test_wide_then_small_with_actual_vector(self):
        self.exercise()

    def test_wide_panel_without_desktop_offers_stock_only(self):
        self.exercise(desktop_ready=False)

    def test_actual_empty_vector_growth(self):
        self.exercise(growth=True)
        self.exercise(panel=(800,480),growth=True)

    def test_environment_framebuffer(self):
        self.exercise(env=True)

    def test_small_and_other_panels(self):
        for panel in ((800,480),(1280,720),(1920,1080),(0,0)):
            with self.subTest(panel=panel):
                self.exercise(panel)

    def test_failed_open(self):
        self.exercise(open_error=True)

    def test_failed_ioctl(self):
        self.exercise(ioctl_error=True)
