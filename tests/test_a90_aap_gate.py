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
from tools.patching import build_a90_aap_gate as gate


START = 0x360200
RETURN = 0x12345000
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4)


def execute(offset, profile=1, ack=1):
    emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for page in {START & ~0xfff, 0x10000, 0x20000, RETURN,
                 gate.CONTROL_PLT & ~0xfff, gate.CALLBACK & ~0xfff,
                 gate.PLAY_ENTRY & ~0xfff, gate.START_RESET & ~0xfff}:
        emu.mem_map(page, 0x1000)
    emu.mem_write(START, gate.hooks(START))
    def word(address, value):
        emu.mem_write(address, struct.pack("<I", value))
    for address, value in ((0x10004, 0x10040), (0x10048, 0x10080),
                           (0x100b8, 0x10100), (0x100bc, 0x10108),
                           (0x10104, 0x10200), (0x10214, profile),
                           (0x1021c, 0), (0x10220, 240 if profile == 2 else 0)):
        word(address, value)
    initial = (0x10000, 0, 0x2345, 0x3456, 0x4567)
    for reg, value in zip(REGS, initial):
        emu.reg_write(reg, value)
    emu.reg_write(UC_ARM_REG_LR, RETURN)
    emu.reg_write(UC_ARM_REG_SP, 0x20800)
    calls = []
    def stub(uc, address, size, userdata):
        if address == gate.CONTROL_PLT:
            calls.append(("control", uc.reg_read(UC_ARM_REG_R0)))
            for reg in REGS[:4]:
                uc.reg_write(reg, 0xdead)
            uc.reg_write(UC_ARM_REG_R0, ack)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif address == gate.CALLBACK+4:
            assert tuple(uc.reg_read(r) for r in REGS[:4]) == initial[:4]
            calls.append(("trace",))
            # Replay the stock callback's return (original prologue pushed LR).
            sp = uc.reg_read(UC_ARM_REG_SP)
            uc.reg_write(UC_ARM_REG_SP, sp+4)
            uc.reg_write(UC_ARM_REG_R0, 0xdead)
            uc.reg_write(UC_ARM_REG_PC, struct.unpack("<I", uc.mem_read(sp,4))[0])
        elif address in (gate.PLAY_ENTRY+4, gate.START_RESET+4, gate.STOP_RESET+4):
            calls.append(("factory", address, tuple(uc.reg_read(r) for r in REGS),
                          uc.reg_read(UC_ARM_REG_SP)))
            uc.emu_stop()
        elif address == RETURN:
            calls.append(("return", uc.reg_read(UC_ARM_REG_R0),
                          uc.reg_read(UC_ARM_REG_R4), uc.reg_read(UC_ARM_REG_SP)))
            uc.emu_stop()
    emu.hook_add(UC_HOOK_CODE, stub)
    emu.emu_start(START+offset, 0, count=250)
    return calls


class ArmTests(unittest.TestCase):
    def test_profile_callback_ack_and_reject(self):
        for profile, op, ack, status in ((1,1,1,0), (2,2,1,0), (1,1,0,0xffffffff),
                                         (3,3,0,0xffffffff)):
            with self.subTest(profile=profile, ack=ack):
                self.assertEqual(execute(0, profile, ack),
                                 [("control",op), ("trace",), ("return",status,0x4567,0x20800)])

    def test_play_early_rejection_and_register_preservation(self):
        self.assertEqual(execute(0x200, ack=0), [("control",5),("return",0x10000,0x4567,0x20800)])
        self.assertEqual(execute(0x200), [("control",5),("factory",gate.PLAY_ENTRY+4,
                          (0x10000,0,0x2345,0x3456,0x4567),0x207f8)])

    def test_explicit_play_selector(self):
        self.assertEqual(execute(0x280), [("control",0),("return",1,0x4567,0x20800)])

    def test_session_resets_replay_original_instruction(self):
        for offset, address, r3 in ((0x2a0, gate.START_RESET, 0x940),
                                   (0x2e0, gate.STOP_RESET, 0xe0d8)):
            self.assertEqual(execute(offset), [("control",4),("factory",address+4,
                              (0x10000,0,0x2345,r3,0x4567),0x20800)])


@unittest.skipUnless(os.getenv("ETM_ORIGINAL_AAP"), "factory image required")
class ElfTests(unittest.TestCase):
    def test_changes_exact_symbols_code_and_metadata(self):
        original = Path(os.environ["ETM_ORIGINAL_AAP"]).read_bytes()
        candidate = gate.build(original)
        self.assertEqual(gate.restore(candidate, original), original)
        with self.assertRaises(ValueError):
            gate.restore(candidate+b"x", original)
        a, b = (ELFFile(io.BytesIO(x)) for x in (original,candidate))
        sa, sb = (e.get_section_by_name(".dynsym") for e in (a,b))
        changed = set()
        for index, (x,y) in enumerate(zip(sa.iter_symbols(),sb.iter_symbols())):
            if x.name in gate.HOOKS:
                self.assertEqual(y.name, gate.HOOKS[x.name])
                self.assertEqual(x["st_value"],0)
                changed.add(index)
            else:
                self.assertEqual(x.entry,y.entry)
                self.assertEqual(x.name,y.name)
        self.assertEqual(len(changed),3)
        for section in (".rel.plt",".rel.dyn",".gnu.hash",".gnu.version"):
            self.assertEqual(a.get_section_by_name(section).data(),b.get_section_by_name(section).data())
        needs = lambda e: [t.needed for t in e.get_section_by_name(".dynamic").iter_tags() if t.entry.d_tag == "DT_NEEDED"]
        self.assertEqual(needs(b),needs(a)+[gate.COMPANION])
        last = list(b.iter_segments())[-1]
        self.assertEqual(last["p_type"],"PT_LOAD")
        self.assertEqual(last["p_flags"],5)
        start = last["p_vaddr"]+0x200
        allowed = set(range(28,32)) | set(range(44,46))
        for address,(before,after) in gate.patches(start).items():
            offset = address-gate.BASE
            self.assertEqual(struct.unpack_from("<I",original,offset)[0],before)
            self.assertEqual(struct.unpack_from("<I",candidate,offset)[0],after)
            allowed.update(range(offset,offset+4))
        for index in changed:
            offset=sa["sh_offset"]+index*sa["sh_entsize"]
            allowed.update(range(offset,offset+4))
        d=a.get_section_by_name(".dynamic")
        for off in range(d["sh_offset"],d["sh_offset"]+d["sh_size"],8):
            tag=struct.unpack_from("<I",original,off)[0]
            if tag in (5,10,0):
                allowed.update(range(off,off+8))
            if tag==0:
                break
        section=a["e_shoff"]+a["e_shentsize"]*a.get_section_index(".dynstr")
        allowed.update(range(section+12,section+24))
        self.assertLessEqual({i for i,(x,y) in enumerate(zip(original,candidate)) if x!=y},allowed)

    def test_hash_gate(self):
        with self.assertRaises(ValueError):
            gate.build(b"wrong")
