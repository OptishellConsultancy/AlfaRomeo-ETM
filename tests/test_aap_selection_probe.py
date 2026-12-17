import hashlib
import os
import struct
import unittest
from pathlib import Path

from tools.patching import build_aap_selection_probe as probe
from tools.patching.build_adaptive_aap import BASE, branch

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
    from unicorn.arm_const import (
        UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    )
except ImportError:
    Uc = None


def execute(configs, index, *, begin=0x10100, end=None, callback=0x10000,
            parent=0x10040, sink=0x10080, enabled=True):
    """Execute the actual emitted ARM wrapper with synthetic native objects.

    Only existing logger calls and entry into the unchanged factory callback
    are intercepted. No Python implementation of the resolver is used.
    """
    start = 0x360200
    emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    emu.mem_map(0x360000, 0x1000)
    emu.mem_write(start, probe.hooks(start))
    emu.mem_map(0x10000, 0x1000)
    emu.mem_map(0x20000, 0x1000)
    for page in {target & ~0xfff for target in (probe.SHOULD_LOG, probe.WRITE_SPY, probe.CALLBACK+4)}:
        emu.mem_map(page, 0x1000)

    def word(address, value):
        emu.mem_write(address, struct.pack("<I",value))

    if callback:
        word(callback+4,parent)
    if parent:
        word(parent+8,sink)
    if sink:
        word(sink+0x38,begin)
        word(sink+0x3c,begin+8*len(configs) if end is None else end)
    if begin:
        for i, cfg in enumerate(configs):
            address = 0x10200+i*0x40
            word(begin+8*i+4,address if cfg else 0)
            if cfg:
                for off, field in zip((0x14,0x1c,0x20),cfg):
                    word(address+off,field)

    regs = (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4)
    initial = (callback,index & 0xffffffff,0x1234,0x5678,0x9abc)
    for reg, value in zip(regs,initial):
        emu.reg_write(reg,value)
    emu.reg_write(UC_ARM_REG_LR,0x12345678)
    emu.reg_write(UC_ARM_REG_SP,0x20800)
    calls = []

    def stub(uc, address, size, userdata):
        if address == probe.SHOULD_LOG:
            calls.append(("gate",uc.reg_read(UC_ARM_REG_R0)))
            uc.reg_write(UC_ARM_REG_R0,int(enabled))
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        elif address == probe.WRITE_SPY:
            p = uc.reg_read(UC_ARM_REG_R0)
            calls.append(("log",bytes(uc.mem_read(p,64)).split(b"\0")[0]))
            for reg in regs[:4]:
                uc.reg_write(reg,0xdead)
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        elif address == probe.CALLBACK+4:
            calls.append(("factory",tuple(uc.reg_read(reg) for reg in regs),
                          uc.reg_read(UC_ARM_REG_SP),
                          struct.unpack("<I",uc.mem_read(0x207fc,4))[0]))
            uc.emu_stop()

    emu.hook_add(UC_HOOK_CODE,stub)
    emu.emu_start(start,0,count=200)
    assert calls[-1] == ("factory",initial,0x207fc,0x12345678),calls
    return calls[:-1]


@unittest.skipUnless(Uc is not None,"install unicorn==2.1.4 to execute ARM probe")
class EmulatedProbeTests(unittest.TestCase):
    def assert_profile(self, configs, index, expected, **kw):
        self.assertEqual(execute(configs,index,**kw),[("gate",2),("log",probe.MESSAGES[expected][:-1])])

    def test_vector_order_not_fixed_index(self):
        for configs in ([(1,0,0),(2,0,240)],[(2,0,240),(1,0,0)]):
            for i,cfg in enumerate(configs):
                self.assert_profile(configs,i,cfg[0])

    def test_stock_single_profile(self):
        self.assert_profile([(1,0,0)],0,1)
        self.assert_profile([(1,0,0)],1,0)

    def test_invalid_index_vector_and_pointer(self):
        for index, kw in ((-1,{}),(2,{}),(0,{"begin":0}),(0,{"end":0x100f8}),
                          (0,{"end":0x10101}),(0,{"callback":0}),
                          (0,{"parent":0}),(0,{"sink":0})):
            with self.subTest(index=index,kw=kw):
                self.assert_profile([(1,0,0)],index,0,**kw)
        self.assert_profile([],0,0)
        self.assert_profile([None],0,0)

    def test_wrong_geometry(self):
        for cfg in ((1,0,240),(2,0,0),(2,1,240),(3,0,0)):
            self.assert_profile([cfg],0,0)

    def test_logger_gate(self):
        self.assertEqual(execute([(1,0,0)],0,enabled=False),[("gate",2)])


class BinaryTests(unittest.TestCase):
    def test_reject_wrong_input(self):
        with self.assertRaises(ValueError):
            probe.build(b"wrong")

    @unittest.skipUnless(os.getenv("ETM_ORIGINAL_AAP"),"factory image required")
    def test_exact_original_and_rollback(self):
        original = Path(os.environ["ETM_ORIGINAL_AAP"]).read_bytes()
        output = probe.build(original)
        self.assertEqual(hashlib.sha256(output).hexdigest(),"3955a62c0f0618892b868f36fff4928853c65624b955636dfb03fd467a7448eb")
        self.assertEqual(probe.restore(output,original),original)
        with self.assertRaises(ValueError):
            probe.restore(output+b"x",original)
        allowed=set(range(28,32))|set(range(44,46))|set(range(probe.CALLBACK-BASE,probe.CALLBACK-BASE+4))
        self.assertLessEqual({i for i,(a,b) in enumerate(zip(original,output)) if a!=b},allowed)
        self.assertEqual(struct.unpack_from("<I",output,probe.CALLBACK-BASE)[0],branch(probe.CALLBACK,0x360200))
