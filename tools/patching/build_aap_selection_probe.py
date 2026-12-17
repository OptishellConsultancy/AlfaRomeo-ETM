"""A90 read-only accepted-video-profile diagnostic (offline binary candidate).

The factory advertisement and decoder are unchanged. The callback reads the
actual VideoConfiguration entry and logs the recognized profile or invalid
selection through the existing gated Spy logger, then executes the original
callback. This probe is independent of the historical adaptive candidate.
"""
import argparse
import hashlib
import struct
from pathlib import Path

from tools.patching.build_adaptive_aap import (
    BASE, ORIGINAL_SHA256, align, branch, mov_address, word_bytes,
)

CALLBACK = 0x160574
CALLBACK_PROLOGUE = 0xe52de004  # str lr,[sp,#-4]!
SHOULD_LOG = 0x15e214
WRITE_SPY = 0x15e544
MESSAGES = (
    b"ETM_AAP accepted profile invalid\0",
    b"ETM_AAP accepted profile 800x480 margin 0\0",
    b"ETM_AAP accepted profile 1280x720 margin 240\0",
)


def resolver(start):
    """AAPCS leaf: (callback*, index) -> 0 invalid, 1 small, 2 wide.

    Read the real ordered vector, not the C_BCM_AAP_Video_Sink advertised
    resolution member. No writes and no calls; only caller-saved registers.
    """
    w = []
    branches = []

    def emit(*words):
        w.extend(words)

    def reject(cond):
        branches.append((len(w), cond))
        emit(0)

    emit(0xe3500000)  # cmp r0,#0
    reject(0)
    emit(0xe3510000)  # cmp r1,#0
    reject(4)         # negative signed index
    emit(0xe5900004, 0xe3500000)  # parent
    reject(0)
    emit(0xe5900008, 0xe3500000)  # VideoSink
    reject(0)
    emit(0xe5902038, 0xe590303c, 0xe3520000)  # vector begin/end
    reject(0)
    emit(0xe0533002)  # subs r3,r3,r2
    reject(3)         # unsigned end < begin
    emit(0xe3130007)  # tst r3,#7
    reject(1)
    emit(0xe15101a3)  # cmp r1,r3,lsr #3
    reject(2)         # unsigned index >= entry count
    emit(0xe0822181, 0xe5922004, 0xe3520000)  # vector entry and config*
    reject(0)
    emit(0xe5920014, 0xe592101c, 0xe5923020, 0xe3510000)
    reject(1)         # nonzero horizontal margin
    emit(0xe3500001)  # enum 1
    emit(0x03530000, 0x012fff1e)  # cmpeq r3,#0; bxeq lr
    emit(0xe3500002)
    reject(1)
    emit(0xe35300f0, 0x012fff1e)  # vertical margin 240
    invalid = start + 4*len(w)
    emit(0xe3a00000, 0xe12fff1e)
    for i, cond in branches:
        w[i] = branch(start+4*i, invalid, condition=cond)
    return word_bytes(w)


def hooks(start):
    resolve_at = start + 0x100
    msg_at = start + 0x200
    messages = []
    pos = msg_at
    for msg in MESSAGES:
        messages.append(pos)
        pos += len(msg)
    w = []

    def emit(*words):
        w.extend(words)

    def call(target):
        emit(branch(start+4*len(w), target, True))

    emit(0xe92d401f)  # push r0-r4,lr; preserve factory callback arguments
    call(resolve_at)
    emit(0xe1a04000, 0xe3a00002)  # save classification, native log category
    call(SHOULD_LOG)
    emit(0xe3500000)
    quiet = len(w)
    emit(0)
    emit(*mov_address(0, messages[0]))
    emit(0xe3540001)
    emit(*(x & 0x0fffffff for x in mov_address(0, messages[1])))
    emit(0xe3540002)
    emit(*(x & 0x0fffffff for x in mov_address(0, messages[2])))
    call(WRITE_SPY)
    restore_at = start+4*len(w)
    emit(0xe8bd401f, CALLBACK_PROLOGUE)
    emit(branch(start+4*len(w), CALLBACK+4))
    w[quiet] = branch(start+4*quiet, restore_at, condition=0)
    wrapper = word_bytes(w)
    lookup = resolver(resolve_at)
    assert len(wrapper) <= 0x100 and len(lookup) <= 0x100
    return wrapper.ljust(0x100,b"\0") + lookup.ljust(0x100,b"\0") + b"".join(MESSAGES)


def build(original):
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("Original bcm_aap SHA256 mismatch")
    if original[:7] != b"\x7fELF\x01\x01\x01":
        raise ValueError("Unexpected ELF")
    phoff = struct.unpack_from("<I", original, 28)[0]
    entsize, count = struct.unpack_from("<HH", original, 42)
    if (phoff, entsize, count) != (52, 32, 9):
        raise ValueError("Unexpected program headers")
    ph = [list(struct.unpack_from("<8I",original,phoff+32*i)) for i in range(count)]
    last_va = max(p[2]+p[5] for p in ph if p[0] == 1)
    fileoff = align(max(len(original),last_va-BASE),0x10000)
    va = fileoff+BASE
    start = va+0x200
    code = hooks(start)
    size = 0x200+len(code)
    table_size = (count+1)*32
    phdr = next(p for p in ph if p[0] == 6)
    phdr[1:6] = [fileoff,va,va,table_size,table_size]
    ph.append([1,fileoff,va,va,size,size,5,0x10000])
    offset = CALLBACK-BASE
    if struct.unpack_from("<I",original,offset)[0] != CALLBACK_PROLOGUE:
        raise ValueError("Callback preimage mismatch")
    out = bytearray(original)
    struct.pack_into("<I",out,offset,branch(CALLBACK,start))
    struct.pack_into("<I",out,28,fileoff)
    struct.pack_into("<H",out,44,count+1)
    out.extend(bytes(fileoff-len(out)))
    out.extend(b"".join(struct.pack("<8I",*p) for p in ph))
    out.extend(bytes(0x200-table_size))
    out.extend(code)
    return bytes(out)


def restore(candidate, original):
    if candidate != build(original):
        raise ValueError("Candidate mismatch")
    return original


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("output",type=Path)
    a = p.parse_args()
    result = build(a.original.read_bytes())
    with a.output.open("xb") as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest())
