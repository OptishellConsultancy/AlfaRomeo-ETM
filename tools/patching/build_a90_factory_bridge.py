"""Offline A90 streaming ELF integration; redirect only five factory imports.

The original stock bytes are required and never overwritten. No firmware
packaging, installation or integrity-check mechanism is modified.
"""
import argparse
import hashlib
import io
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from tools.native.build_a90_factory_bridge import FACTORY_HASH

HOOKS = {
    "gst_element_link_filtered": "a90_factory_link_filtered",
    "g_async_queue_pop": "a90_factory_queue_pop",
    "g_async_queue_try_pop": "a90_factory_queue_try_pop",
    "g_async_queue_push": "a90_factory_queue_push",
    "gst_object_unref": "a90_factory_object_unref",
}
COMPANION = "liba90_factory_bridge.so"


def align(value, alignment):
    return (value + alignment - 1) & -alignment


def build(original):
    if hashlib.sha256(original).hexdigest() != FACTORY_HASH:
        raise ValueError("Original A90 streaming library SHA256 mismatch")
    elf = ELFFile(io.BytesIO(original))
    if (elf.elfclass, elf.little_endian, elf["e_machine"], elf["e_type"]) != (32, True, "EM_ARM", "ET_DYN"):
        raise ValueError("unexpected factory ELF")
    dynsym = elf.get_section_by_name(".dynsym")
    dynstr = elf.get_section_by_name(".dynstr")
    dynamic = elf.get_section_by_name(".dynamic")
    versions = elf.get_section_by_name(".gnu.version")
    rel_plt = elf.get_section_by_name(".rel.plt")
    # GNU hash indexes exported symbols only. Renaming undefined imports must
    # not require changing either the hash or the original relocation table.
    gnu_hash = elf.get_section_by_name(".gnu.hash")
    if elf.get_section_by_name(".hash") is not None or gnu_hash is None:
        raise ValueError("unexpected symbol hash format")
    _, symoffset = struct.unpack_from("<II", gnu_hash.data())
    jump_slots = {r["r_info_sym"] for r in rel_plt.iter_relocations() if r["r_info_type"] == 22}
    strings = bytearray(dynstr.data())
    out = bytearray(original)
    found = set()
    for index, symbol in enumerate(dynsym.iter_symbols()):
        if symbol.name not in HOOKS:
            continue
        if (symbol["st_shndx"] != "SHN_UNDEF" or index >= symoffset
            or index not in jump_slots or struct.unpack_from("<H", versions.data(), 2 * index)[0] not in (0, 1)):
            raise ValueError(f"unexpected factory import: {symbol.name}")
        if symbol.name in found:
            raise ValueError("duplicate factory import")
        found.add(symbol.name)
        struct.pack_into("<I", out, dynsym["sh_offset"] + index * dynsym["sh_entsize"], len(strings))
        strings.extend(HOOKS[symbol.name].encode("ascii") + b"\0")
    if found != HOOKS.keys():
        raise ValueError("missing factory imports")
    needed_offset = len(strings)
    strings.extend(COMPANION.encode("ascii") + b"\0")

    phoff, phsize, phnum = elf["e_phoff"], elf["e_phentsize"], elf["e_phnum"]
    if phsize != 32 or phnum != 6:
        raise ValueError("unexpected factory program headers")
    ph = [list(struct.unpack_from("<8I", original, phoff + 32 * i)) for i in range(phnum)]
    if any(p[0] == 6 for p in ph):
        raise ValueError("unexpected PT_PHDR")
    fileoff = align(len(original), 0x10000)
    va = align(max(p[2] + p[5] for p in ph if p[0] == 1), 0x10000)
    # Place the relocated PHDR table and expanded dynstr in one read-only LOAD.
    # All original executable/data segments, GOT and relocation records stay.
    table_size = (phnum + 1) * phsize
    string_offset = align(table_size, 16)
    length = string_offset + len(strings)
    ph.append([1, fileoff, va, va, length, length, 4, 0x10000])
    struct.pack_into("<I", out, 28, fileoff)
    struct.pack_into("<H", out, 44, phnum + 1)
    tags = {}
    for offset in range(dynamic["sh_offset"], dynamic["sh_offset"] + dynamic["sh_size"], 8):
        tag, value = struct.unpack_from("<II", original, offset)
        if tag == 0:
            # Use existing spare entries; DT_NULL remains immediately afterward.
            if offset + 16 > dynamic["sh_offset"] + dynamic["sh_size"] or original[offset:offset + 16] != bytes(16):
                raise ValueError("no dynamic table capacity")
            struct.pack_into("<II", out, offset, 1, needed_offset)
            break
        if tag in (5, 10):
            tags[tag] = offset + 4
    else:
        raise ValueError("missing dynamic terminator")
    if tags.keys() != {5, 10}:
        raise ValueError("missing string-table tags")
    struct.pack_into("<I", out, tags[5], va + string_offset)
    struct.pack_into("<I", out, tags[10], len(strings))
    section_index = elf.get_section_index(".dynstr")
    section = elf["e_shoff"] + elf["e_shentsize"] * section_index
    struct.pack_into("<III", out, section + 12, va + string_offset, fileoff + string_offset, len(strings))
    out.extend(bytes(fileoff - len(out)))
    out.extend(b"".join(struct.pack("<8I", *p) for p in ph))
    out.extend(bytes(string_offset - table_size))
    out.extend(strings)
    return bytes(out)


def restore(candidate, original):
    if candidate != build(original):
        raise ValueError("candidate mismatch")
    return original


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    result = build(a.original.read_bytes())
    with a.output.open("xb") as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest(), a.output)
