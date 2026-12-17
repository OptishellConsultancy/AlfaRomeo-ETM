"""Static verification against the actual pristine streaming ELF."""
import hashlib
import io
import os
from pathlib import Path
import unittest

from elftools.elf.elffile import ELFFile
from tools.patching import build_a90_factory_bridge as bridge


class BridgeBinaryInputTests(unittest.TestCase):
    def test_wrong_input_rejected(self):
        with self.assertRaises(ValueError):
            bridge.build(b"not the factory binary")


@unittest.skipUnless(os.getenv("ETM_ORIGINAL_STREAM"), "factory stream library required")
class BridgeBinaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = Path(os.environ["ETM_ORIGINAL_STREAM"]).read_bytes()
        cls.patched = bridge.build(cls.original)
        cls.old = ELFFile(io.BytesIO(cls.original))
        cls.new = ELFFile(io.BytesIO(cls.patched))

    def test_reversible_and_deterministic(self):
        self.assertEqual(self.patched, bridge.build(self.original))
        self.assertEqual(bridge.restore(self.patched, self.original), self.original)
        self.assertEqual(hashlib.sha256(self.original).hexdigest(), bridge.FACTORY_HASH)
        with self.assertRaises(ValueError):
            bridge.restore(self.patched + b"x", self.original)

    def test_exact_import_redirects_no_other_symbols_or_relocations_changed(self):
        old_symbols = list(self.old.get_section_by_name(".dynsym").iter_symbols())
        new_symbols = list(self.new.get_section_by_name(".dynsym").iter_symbols())
        self.assertEqual(len(old_symbols), len(new_symbols))
        names = {}
        for old, new in zip(old_symbols, new_symbols):
            self.assertEqual({k:v for k,v in old.entry.items() if k != "st_name"},
                             {k:v for k,v in new.entry.items() if k != "st_name"})
            if old.name != new.name:
                names[old.name] = new.name
            else:
                self.assertEqual(old["st_name"], new["st_name"])
        self.assertEqual(names, bridge.HOOKS)
        for name in (".rel.plt", ".rel.dyn", ".gnu.hash", ".gnu.version",
                     ".gnu.version_r", ".got", ".plt", ".text", ".rodata", ".data"):
            self.assertEqual(self.old.get_section_by_name(name).data(),
                             self.new.get_section_by_name(name).data(), name)

    def test_new_mapping_and_loader_metadata(self):
        old_segments = list(self.old.iter_segments())
        new_segments = list(self.new.iter_segments())
        self.assertEqual(len(new_segments), len(old_segments)+1)
        for old, new in zip(old_segments, new_segments):
            self.assertEqual(old.header, new.header)
        extra = new_segments[-1]
        self.assertEqual(extra["p_type"], "PT_LOAD")
        self.assertEqual(extra["p_flags"], 4)
        self.assertEqual(extra["p_offset"] % extra["p_align"], extra["p_vaddr"] % extra["p_align"])
        self.assertEqual(extra["p_offset"], self.new["e_phoff"])
        self.assertGreaterEqual(extra["p_vaddr"], max(s["p_vaddr"]+s["p_memsz"]
                              for s in old_segments if s["p_type"] == "PT_LOAD"))
        old_dynamic = self.old.get_section_by_name(".dynamic")
        new_dynamic = self.new.get_section_by_name(".dynamic")
        needed = lambda sec: [tag.needed for tag in sec.iter_tags("DT_NEEDED")]
        self.assertEqual(needed(new_dynamic), needed(old_dynamic) + [bridge.COMPANION])
        strings = self.new.get_section_by_name(".dynstr")
        self.assertTrue(extra.section_in_segment(strings))
        self.assertEqual(next(new_dynamic.iter_tags("DT_STRTAB"))["d_ptr"], strings["sh_addr"])
        self.assertEqual(next(new_dynamic.iter_tags("DT_STRSZ"))["d_val"], strings["sh_size"])

    def test_exact_original_byte_scope(self):
        allowed = set(range(28,32)) | set(range(44,46))
        sym = self.old.get_section_by_name(".dynsym")
        for i, s in enumerate(sym.iter_symbols()):
            if s.name in bridge.HOOKS:
                pos = sym["sh_offset"] + i * sym["sh_entsize"]
                allowed.update(range(pos, pos+4))
        dyn = self.old.get_section_by_name(".dynamic")
        for i, tag in enumerate(dyn.iter_tags()):
            pos = dyn["sh_offset"] + i * 8
            if tag["d_tag"] in ("DT_STRTAB", "DT_STRSZ"):
                allowed.update(range(pos+4,pos+8))
            elif tag["d_tag"] == "DT_NULL":
                allowed.update(range(pos,pos+8))
                break
        off = self.old["e_shoff"] + self.old["e_shentsize"] * self.old.get_section_index(".dynstr")
        allowed.update(range(off+12, off+24))
        changed = {i for i,(a,b) in enumerate(zip(self.original,self.patched)) if a != b}
        self.assertLessEqual(changed, allowed)
