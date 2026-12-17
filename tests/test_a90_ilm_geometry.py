"""Native host and ARM instruction tests of offline pixel-exact ILM policy."""
import ctypes as C
import io
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/native/a90_ilm_geometry.c"
FIELDS = ("profile", "panel_width", "panel_height", "surface_id", "layer_id",
          "buffer_width", "buffer_height", "uncropped")
WIDE = (2, 1280, 480, 30, 300, 1280, 720, 1)
RECTS = (0, 120, 1280, 480, 0, 0, 1280, 480, 0, 0, 1280, 480, 0, 0, 1280, 480)
SENTINEL = bytes([0xa5]) * 64


class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        host = Path(cls.temp.name)/"geometry.so"
        if not shutil.which("gcc"):
            raise unittest.SkipTest("requires GCC")
        subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-std=c11", "-fPIC",
                        "-shared", str(SOURCE), "-o", str(host)], check=True)
        cls.host = C.CDLL(str(host)).a90_ilm_geometry
        cls.host.argtypes = (C.c_void_p, C.c_void_p)
        cls.host.restype = C.c_int
        # Standalone, import-free ARM object. No target libraries needed
        # for this mathematical policy; no production DSO is linked.
        arm = Path(cls.temp.name)/"geometry.elf"
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target",
                        "arm-linux-gnueabihf.2.23", "-mcpu=cortex_a9",
                        "-O2", "-marm", "-fno-pic", "-fno-pie", "-no-pie",
                        "-Wall", "-Wextra", "-Werror", "-nostdlib",
                        "-Wl,-e,a90_ilm_geometry", str(SOURCE), "-o", str(arm)], check=True)
        cls.arm = arm.read_bytes()

    def both(self, args, result, rects=None):
        expected = struct.pack("<16I", *rects) if rects else SENTINEL
        raw = struct.pack("<8I", *args) if args else bytes(32)
        inp = C.create_string_buffer(raw)
        out = C.create_string_buffer(SENTINEL, 64)
        self.assertEqual(self.host(inp if args else None, out), result)
        self.assertEqual(out.raw, expected)
        elf = ELFFile(io.BytesIO(self.arm))
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.reg_write(UC_ARM_REG_C1_C0_2, 0xf00000)
        uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        loads = [p for p in elf.iter_segments() if p["p_type"] == "PT_LOAD"]
        lo = min(p["p_vaddr"] for p in loads) & ~0xfff
        hi = (max(p["p_vaddr"] + p["p_memsz"] for p in loads) + 0xfff) & ~0xfff
        uc.mem_map(lo, hi-lo)
        for p in loads:
            uc.mem_write(p["p_vaddr"], p.data())
        base = 0x1000000
        uc.mem_map(base, 0x3000)
        uc.mem_write(base, raw)
        uc.mem_write(base+0x100, SENTINEL)
        uc.reg_write(UC_ARM_REG_R0, base if args else 0)
        uc.reg_write(UC_ARM_REG_R1, base+0x100)
        uc.reg_write(UC_ARM_REG_SP, base+0x2000)
        uc.reg_write(UC_ARM_REG_LR, base+0x200)
        uc.emu_start(elf["e_entry"], base+0x200, count=1000)
        self.assertEqual(uc.reg_read(UC_ARM_REG_PC), base+0x200)
        self.assertEqual(uc.reg_read(UC_ARM_REG_R0), result & 0xffffffff)
        self.assertEqual(bytes(uc.mem_read(base+0x100,64)), expected)

    def change(self, **fields):
        return tuple(fields.get(n,v) for n,v in zip(FIELDS,WIDE))

    def test_wide_exact_rectangles(self):
        self.both(WIDE, 1, RECTS)
        # Equal source/destination extents at both ILM levels establish
        # the mathematical absence of horizontal or vertical scaling.
        sx, sy, sw, sh, dx, dy, dw, dh, lx, ly, lw, lh, tx, ty, tw, th = RECTS
        self.assertEqual((sw,sh),(dw,dh))
        self.assertEqual((lw,lh),(tw,th))
        self.assertEqual((sx,sy,dx,dy,lx,ly,tx,ty),(0,120,0,0,0,0,0,0))
        self.assertEqual(sy+sh,600)
        self.assertEqual(720-(sy+sh),120)

    def test_fallback_and_idle_leave_factory_geometry(self):
        for profile in (0,1):
            for panel in (800,1280):
                self.both(self.change(profile=profile,panel_width=panel,
                                      buffer_width=800,buffer_height=480),0)

    def test_other_surfaces_and_layers_pass_through(self):
        for fields in ({"surface_id":32},{"surface_id":10},{"layer_id":320},
                       {"layer_id":100}):
            self.both(self.change(**fields),0)

    def test_wrong_panel_and_unknown_profile_rejected(self):
        for fields in ({"panel_width":800},{"panel_height":720},
                       {"panel_width":0},{"profile":3}):
            self.both(self.change(**fields),-1)

    def test_no_double_crop_or_guessed_surface_content(self):
        for fields in ({"buffer_height":480},{"buffer_width":800},
                       {"buffer_height":0},{"uncropped":0},{"uncropped":2}):
            self.both(self.change(**fields),-1)

    def test_null_input(self):
        self.both(None,-1)
