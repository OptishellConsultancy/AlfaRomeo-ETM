"""Build the offline A90 producer gate, with optional dual-profile negotiation."""
import argparse
import hashlib
import io
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from tools.patching.build_adaptive_aap import (
    BASE, ORIGINAL_SHA256, PROFILE, PROFILE_SITE, align, branch, word_bytes,
)
from tools.patching.build_aap_selection_probe import resolver, CALLBACK, CALLBACK_PROLOGUE
from tools.qualification.a90_dual_registration import registration

HOOKS = {
    "h264StreamingPlay": "a90_aap_control",
    "h264StreamingPushData": "a90_aap_push",
    "h264StreamingStop": "a90_aap_stop",
}
COMPANION = "liba90_factory_bridge.so"
CONTROL_PLT = 0x13b578
PLAY_ENTRY = 0x160738
PLAY_CALL = 0x160794
START_RESET = 0x166000
STOP_RESET = 0x166034
MEDIA_RESULT = 0x2b6f64
PUSH_RESULT = 0x166094
NOP = 0xe1a00000
REGISTRATION_OFFSET = 0x340


def patches(start, *, dual_profile=False):
    result = {
        CALLBACK: (CALLBACK_PROLOGUE, branch(CALLBACK, start)),
        PLAY_ENTRY: (0xe92d4010, branch(PLAY_ENTRY, start + 0x200)),
        PLAY_CALL: (branch(PLAY_CALL, CONTROL_PLT, True), branch(PLAY_CALL, start + 0x280, True)),
        START_RESET: (0xe3003940, branch(START_RESET, start + 0x2a0)),
        STOP_RESET: (0xe30e30d8, branch(STOP_RESET, start + 0x2e0)),
        MEDIA_RESULT: (0xe3a00000, NOP),
        PUSH_RESULT: (0xe3a00001, NOP),
    }
    if dual_profile:
        result[PROFILE_SITE] = (
            branch(PROFILE_SITE, PROFILE, True),
            branch(PROFILE_SITE, start + REGISTRATION_OFFSET, True),
        )
    return result


def hooks(start, *, dual_profile=False):
    result = bytearray(0x328)

    def install(offset, words):
        data = word_bytes(words)
        result[offset:offset+len(data)] = data

    # Preserve original callback arguments and callee-saved registers;
    # return protocol status after executing the original trace callback.
    install(0, [
        0xe92d401f, branch(start+4, start+0x100, True),
        0xe3500000, 0x03a00003,
        branch(start+16, CONTROL_PLT, True),
        0xe3500001, 0x03a04000, 0x13e04000,
        0xe89d000f, branch(start+36, start+0x320, True),
        0xe1a00004, 0xe28dd010, 0xe8bd8010,
    ])
    lookup = resolver(start+0x100)
    assert len(lookup) <= 0x100
    result[0x100:0x100+len(lookup)] = lookup
    # Check before the original semaphore notification; the actual Play
    # call checks again under the native producer lock.
    install(0x200, [
        0xe92d401f, 0xe3a00005,
        branch(start+0x208, CONTROL_PLT, True), 0xe3500001,
        0xe8bd401f, 0x112fff1e, 0xe92d4010,
        branch(start+0x21c, PLAY_ENTRY+4),
    ])
    install(0x280, [0xe3a00000, branch(start+0x284, CONTROL_PLT)])
    for offset, address, original in (
        (0x2a0, START_RESET, 0xe3003940),
        (0x2e0, STOP_RESET, 0xe30e30d8),
    ):
        install(offset, [
            0xe92d401f, 0xe3a00004,
            branch(start+offset+8, CONTROL_PLT, True),
            0xe8bd401f, original, branch(start+offset+20, address+4),
        ])
    install(0x320, [CALLBACK_PROLOGUE, branch(start+0x324, CALLBACK+4)])
    if dual_profile:
        result.extend(bytes(REGISTRATION_OFFSET - len(result)))
        result.extend(registration(start + REGISTRATION_OFFSET, CONTROL_PLT))
    return bytes(result)


def build(original, *, dual_profile=False):
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("Original A90 bcm_aap SHA256 mismatch")
    elf = ELFFile(io.BytesIO(original))
    if (elf.elfclass, elf.little_endian, elf["e_machine"], elf["e_type"]) != (32, True, "EM_ARM", "ET_EXEC"):
        raise ValueError("unexpected factory ELF")
    dynsym = elf.get_section_by_name(".dynsym")
    dynstr = elf.get_section_by_name(".dynstr")
    dynamic = elf.get_section_by_name(".dynamic")
    versions = elf.get_section_by_name(".gnu.version")
    rel_plt = elf.get_section_by_name(".rel.plt")
    # This executable hashes even undefined entries. Every redirected entry
    # has zero value and no definition, so it cannot satisfy a lookup.
    # Relocations use the symbol index and new name; the original hash
    # chains remain valid for all actual definitions.
    gnu_hash = elf.get_section_by_name(".gnu.hash")
    if elf.get_section_by_name(".hash") is not None or gnu_hash is None:
        raise ValueError("unexpected symbol hash format")
    jump_slots = {r["r_info_sym"] for r in rel_plt.iter_relocations() if r["r_info_type"] == 22}
    strings = bytearray(dynstr.data())
    out = bytearray(original)
    found = set()
    for index, symbol in enumerate(dynsym.iter_symbols()):
        if symbol.name not in HOOKS:
            continue
        if (symbol["st_shndx"] != "SHN_UNDEF" or symbol["st_value"] != 0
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
    new_tags = [(1, needed_offset)]
    if dual_profile:
        # This library is new, so the stock ld.so cache has no entry for it.
        new_tags.append((29, len(strings)))
        strings.extend(b"/opt/media/lib\0")

    phoff, phsize, phnum = elf["e_phoff"], elf["e_phentsize"], elf["e_phnum"]
    if phsize != 32 or phnum != 9:
        raise ValueError("unexpected factory program headers")
    ph = [list(struct.unpack_from("<8I", original, phoff + 32 * i)) for i in range(phnum)]
    fileoff = align(max(len(original), max(p[2] + p[5] for p in ph if p[0] == 1) - BASE), 0x10000)
    va = fileoff + BASE
    start = va + 0x200
    code = hooks(start, dual_profile=dual_profile)
    # RX append contains relocated PHDR, bounded hooks and expanded dynstr.
    # Existing GOT, relocation records, and all unrelated instructions stay.
    table_size = (phnum + 1) * phsize
    string_offset = align(0x200 + len(code), 16)
    length = string_offset + len(strings)
    phdr = next(p for p in ph if p[0] == 6)
    phdr[1:6] = [fileoff, va, va, table_size, table_size]
    ph.append([1, fileoff, va, va, length, length, 5, 0x10000])
    for address, (expected, replacement) in patches(start, dual_profile=dual_profile).items():
        if struct.unpack_from("<I", original, address - BASE)[0] != expected:
            raise ValueError(f"unexpected instruction at {address:#x}")
        struct.pack_into("<I", out, address - BASE, replacement)
    struct.pack_into("<I", out, 28, fileoff)
    struct.pack_into("<H", out, 44, phnum + 1)
    tags = {}
    for offset in range(dynamic["sh_offset"], dynamic["sh_offset"] + dynamic["sh_size"], 8):
        tag, value = struct.unpack_from("<II", original, offset)
        if tag == 0:
            # Use existing spare entries; DT_NULL remains immediately afterward.
            capacity = 8 * (len(new_tags) + 1)
            if (offset + capacity > dynamic["sh_offset"] + dynamic["sh_size"] or
                    original[offset:offset + capacity] != bytes(capacity)):
                raise ValueError("no dynamic table capacity")
            for slot, (key, value) in enumerate(new_tags):
                struct.pack_into("<II", out, offset + slot * 8, key, value)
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
    out.extend(bytes(0x200 - table_size))
    out.extend(code)
    out.extend(bytes(string_offset - 0x200 - len(code)))
    out.extend(strings)
    return bytes(out)


def restore(candidate, original, *, dual_profile=False):
    if candidate != build(original, dual_profile=dual_profile):
        raise ValueError("candidate mismatch")
    return original


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--dual-profile", action="store_true",
                   help="offer wide and stock profiles on a 1280x480 panel in an offline candidate")
    a = p.parse_args()
    result = build(a.original.read_bytes(), dual_profile=a.dual_profile)
    with a.output.open("xb") as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest(), a.output)
