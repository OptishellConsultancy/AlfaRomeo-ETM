"""Offline desktop executable patch. Does not modify the event-handler library."""
import argparse
import hashlib
import io
import struct
from pathlib import Path
from elftools.elf.elffile import ELFFile

ORIGINAL_HASH = "781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74"
ORIGINAL = "_ZN19C_HMI_BaseTransport12GetEHMessageEmm"
REPLACEMENT = "a90_desktop_receive"
COMPANION = "liba90_desktop_owner.so"

def build(original):
    if hashlib.sha256(original).hexdigest() != ORIGINAL_HASH:
        raise ValueError("desktop original hash mismatch")
    elf = ELFFile(io.BytesIO(original))
    if (elf.elfclass, elf.little_endian, elf["e_machine"], elf["e_type"]) != (32, True, "EM_ARM", "ET_EXEC"):
        raise ValueError("unexpected desktop ELF")
    sym = elf.get_section_by_name(".dynsym")
    strings_section = elf.get_section_by_name(".dynstr")
    dynamic = elf.get_section_by_name(".dynamic")
    versions = elf.get_section_by_name(".gnu.version")
    _, first_export = struct.unpack_from("<II", elf.get_section_by_name(".gnu.hash").data())
    index = 0x29
    if sym.get_symbol(index).name != ORIGINAL or sym.get_symbol(index)["st_shndx"] != "SHN_UNDEF":
        raise ValueError("unexpected receive symbol")
    if struct.unpack_from("<H", versions.data(), index*2)[0] not in (0, 1):
        raise ValueError("versioned receive import")
    rel = [r for r in elf.get_section_by_name(".rel.plt").iter_relocations() if r["r_info_sym"] == index]
    if len(rel) != 1 or rel[0]["r_offset"] != 0x5c510 or rel[0]["r_info_type"] != 22:
        raise ValueError("unexpected receive relocation")
    if struct.unpack_from("<I", original, 0x1d768)[0] != 0xebffe31a:
        raise ValueError("unexpected receive instruction")
    out = bytearray(original)
    strings = bytearray(strings_section.data())
    struct.pack_into("<I", out, sym["sh_offset"] + index*16, len(strings))
    strings.extend(REPLACEMENT.encode()+b"\0")
    needed = len(strings)
    strings.extend(COMPANION.encode()+b"\0")
    # Preserve symbol indices and relocation references. Rebuild GNU hash
    # with one bucket, so renamed symbols need no dynsym reordering.
    gh = elf.get_section_by_name(".gnu.hash")
    def gnu_hash(name):
        h = 5381
        for b in name.encode():
            h = (h * 33 + b) & 0xffffffff
        return h
    hashes = [gnu_hash(REPLACEMENT if i == index else sym.get_symbol(i).name)
              for i in range(first_export, sym.num_symbols())]
    if not hashes:
        raise ValueError("empty GNU hash chain")
    bloom = 0
    for h in hashes:
        bloom |= (1 << (h % 32)) | (1 << ((h >> 13) % 32))
    chain = [h & ~1 for h in hashes]
    chain[-1] |= 1
    rebuilt = struct.pack("<6I", 1, first_export, 1, 13, bloom, first_export)
    rebuilt += struct.pack("<%dI" % len(chain), *chain)
    if len(rebuilt) > gh["sh_size"]:
        raise ValueError("GNU hash capacity exceeded")
    out[gh["sh_offset"]:gh["sh_offset"]+gh["sh_size"]] = rebuilt.ljust(gh["sh_size"], b"\0")
    # Move PHDR and dynstr to a new mapped read-only segment. Keep the
    # executable entry, original LOAD addresses and all instructions intact.
    if (elf["e_phoff"], elf["e_phentsize"], elf["e_phnum"]) != (52, 32, 8):
        raise ValueError("unexpected program header layout")
    ph = [list(struct.unpack_from("<8I", original, 52+i*32)) for i in range(8)]
    if ph[1][0] != 6:
        raise ValueError("missing PT_PHDR")
    fileoff = (len(original)+0xffff)&~0xffff
    va = (max(p[2]+p[5] for p in ph if p[0]==1)+0xffff)&~0xffff
    table_size = 9*32
    ph[1] = [6,fileoff,va,va,table_size,table_size,4,4]
    length = table_size+len(strings)
    ph.append([1,fileoff,va,va,length,length,4,0x10000])
    struct.pack_into("<I",out,28,fileoff)
    struct.pack_into("<H",out,44,9)
    tags = {}
    start = dynamic["sh_offset"]
    end = start+dynamic["sh_size"]
    for pos in range(start,end,8):
        tag,value = struct.unpack_from("<II",original,pos)
        if tag == 0:
            if pos+16>end or original[pos:pos+16]!=bytes(16):
                raise ValueError("no spare dynamic entry")
            # Insert companion before existing dependencies for desktop-only
            # symbol lookup. Preserve the order of all factory entries.
            out[start+8:pos+8] = out[start:pos]
            struct.pack_into("<II",out,start,1,needed)
            tags = {k:v+8 for k,v in tags.items()}
            break
        if tag in (5,10):
            tags[tag]=pos+4
    else:
        raise ValueError("missing dynamic terminator")
    if tags.keys() != {5,10}:
        raise ValueError("missing string table tags")
    struct.pack_into("<I",out,tags[5],va+table_size)
    struct.pack_into("<I",out,tags[10],len(strings))
    section = elf["e_shoff"]+elf["e_shentsize"]*elf.get_section_index(".dynstr")
    struct.pack_into("<III",out,section+12,va+table_size,fileoff+table_size,len(strings))
    out.extend(bytes(fileoff-len(out)))
    out.extend(b"".join(struct.pack("<8I",*p) for p in ph))
    out.extend(strings)
    return bytes(out)

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    result=build(a.original.read_bytes())
    with a.output.open("xb") as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest(),a.output)
