"""Offline, version-bound bcm_aap 090.000.061 candidate (not a flash image).

Reuse the single factory VideoSink profile and its stored resolution member.
The two call-site hooks share that member, not independent screen queries.
"""
import argparse
import hashlib
import struct
from pathlib import Path

ORIGINAL_SHA256 = "c467bc7a0e5c2cfde23ea2b9e302ce79cf5606f5f9f188a61888f588af7ecc59"
PROFILE_SITE = 0x160D58
DECODER_SITE = 0x14CFB8
BASE = 0x10000
PROFILE = 0x2B7504
DECODER = 0x13A0F0
GETENV = 0x13B0B0
SYSCALL = 0x13B098

def branch(src, dst, link=False, condition=14):
    delta = dst - src - 8
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError("ARM branch out of range")
    return (condition << 28) | (0x0B000000 if link else 0x0A000000) | ((delta >> 2) & 0xffffff)

def mov_address(reg, address):
    lo, hi = address & 0xffff, address >> 16
    return [0xe3000000 | ((lo & 0xf000) << 4) | (reg << 12) | (lo & 0xfff),
            0xe3400000 | ((hi & 0xf000) << 4) | (reg << 12) | (hi & 0xfff)]

def word_bytes(words):
    return struct.pack("<" + "I" * len(words), *words)

def align(n, a):
    return (n + a - 1) & -a

def hooks(start):
    # Non-overlapping functions within the new RX mapping; no existing data reused.
    profile, decoder, detect = start, start + 0x40, start + 0x80
    env, fb = start + 0x140, start + 0x150
    p = [
        0xe92d401f,                         # push {r0-r4,lr}
        branch(profile+4, detect, True),     # bool detectWide()
        0xe3500001,                         # cmp r0,#1
        0x03a01002,                         # moveq r1,#2
        0x058d1004,                         # streq r1,[sp,#4] (saved profile enum)
        0x05841018,                         # streq r1,[r4,#24] (session resolution)
        0x03a010f0,                         # moveq r1,#240
        0x058d1018,                         # streq r1,[sp,#24] (original sp: height margin)
        0xe8bd401f,                         # pop {r0-r4,lr}
        branch(profile+36, PROFILE),        # original call, identical return address
    ]
    d = [
        0xe595c2d8,                         # ldr ip,[r5,#728] (AAP sink)
        0xe35c0000,                         # cmp ip,#0
        branch(decoder+8,decoder+44,condition=0),
        0xe59cc014,                         # ldr ip,[ip,#20] (video sink)
        0xe35c0000,
        branch(decoder+20,decoder+44,condition=0),
        0xe59cc018,                         # ldr ip,[ip,#24] (selected enum)
        0xe35c0002,                         # cmp ip,#2
        0x03a03c05,                         # moveq r3,#1280
        0x03a0ce2d,                         # moveq ip,#720
        # store only when enum==2; null branches must skip this instruction
        0x058dc000,                         # streq ip,[sp]
        branch(decoder+44,DECODER),          # tail call original h264StreamingInit
    ]
    q=[]
    def emit(*w):
        q.extend(w)
    def call(dst):
        emit(branch(detect+4*len(q),dst,True))
    # Reuse factory CarPlay's FRAMEBUFFER / /dev/fb0 lookup and FBIOGET_VSCREENINFO.
    # Linux ARM EABI syscall numbers: open=5, ioctl=54, close=6.
    emit(0xe92d4070, 0xe24dd0a0)              # push {r4-r6,lr}; sub sp,#160
    emit(*mov_address(0,env)); call(GETENV)
    emit(0xe3500000)                          # cmp r0,#0
    # conditional MOVW/MOVT when getenv returns NULL
    emit(*(w & 0x0fffffff for w in mov_address(0,fb)))
    emit(0xe1a01000,0xe3a00005,0xe3a02000,0xe3a03000)
    call(SYSCALL)                            # open(path,O_RDONLY,0)
    emit(0xe3500000)
    fail_branch=len(q);emit(0)
    emit(0xe1a04000,0xe3a05000,0xe3a00036,0xe1a01004,0xe3042600,0xe1a0300d)
    call(SYSCALL)                            # ioctl(fd,0x4600,sp)
    emit(0xe3500000)
    close_branch=len(q);emit(0)
    emit(0xe59d2000,0xe3520c05,0x059d3004,0x03530e1e,0x03a05001)
    close=detect+4*len(q)
    emit(0xe3a00006,0xe1a01004);call(SYSCALL)
    emit(0xe1a00005)                         # return bool, ignore close result
    done_branch=len(q);emit(0)
    fail=detect+4*len(q)
    emit(0xe3a00000)
    done=detect+4*len(q)
    emit(0xe28dd0a0,0xe8bd8070)
    q[fail_branch]=branch(detect+4*fail_branch,fail,condition=4) # bmi
    q[close_branch]=branch(detect+4*close_branch,close,condition=1) # bne
    q[done_branch]=branch(detect+4*done_branch,done)
    if detect+4*len(q)>env:
        raise ValueError("Detector overlaps strings")
    blob=bytearray(0x160)
    for at,words in ((profile,p),(decoder,d),(detect,q)):
        off=at-start;blob[off:off+4*len(words)]=word_bytes(words)
    blob[0x140:0x14c]=b"FRAMEBUFFER\0"
    blob[0x150:0x159]=b"/dev/fb0\0"
    return bytes(blob),profile,decoder

def build(original):
    if hashlib.sha256(original).hexdigest()!=ORIGINAL_SHA256:
        raise ValueError("Original bcm_aap SHA256 mismatch")
    if original[:7]!=b"\x7fELF\x01\x01\x01":
        raise ValueError("Unexpected ELF format")
    phoff=struct.unpack_from("<I",original,28)[0]
    entsize,count=struct.unpack_from("<HH",original,42)
    if (phoff,entsize,count)!=(52,32,9):
        raise ValueError("Unexpected program headers")
    ph=[list(struct.unpack_from("<8I",original,phoff+i*32)) for i in range(count)]
    loads=[p for p in ph if p[0]==1]
    last_va=max(p[2]+p[5] for p in loads)
    # Keep kernel load_addr+e_phoff valid (including Linux 4.1 AT_PHDR).
    # Append an RX segment with the relocated PHDR table and code. Original
    # PT_LOAD mappings, PT_NOTE, dynamic symbols and original section table stay intact.
    fileoff=align(max(len(original),last_va-BASE),0x10000)
    va=fileoff+BASE
    blob,profile,decoder=hooks(va+0x200)
    new_size=0x200+len(blob); table_size=(count+1)*32
    phdr=next(p for p in ph if p[0]==6)
    phdr[1:6]=[fileoff,va,va,table_size,table_size]
    # Append PT_LOAD after the existing entries (all LOAD addresses ascending).
    ph.append([1,fileoff,va,va,new_size,new_size,5,0x10000])
    out=bytearray(original)
    struct.pack_into("<I",out,28,fileoff)
    struct.pack_into("<H",out,44,count+1)
    for site,expected,dest in ((PROFILE_SITE,PROFILE,profile),(DECODER_SITE,DECODER,decoder)):
        off=site-BASE
        if struct.unpack_from("<I",original,off)[0]!=branch(site,expected,True):
            raise ValueError("Call-site preimage mismatch")
        struct.pack_into("<I",out,off,branch(site,dest,True))
    out.extend(bytes(fileoff-len(out)))
    out.extend(b"".join(struct.pack("<8I",*p) for p in ph))
    out.extend(bytes(0x200-table_size));out.extend(blob)
    return bytes(out)

def restore(candidate, original):
    # Exact original serves as rollback source; refuse an unrelated candidate.
    if candidate!=build(original):
        raise ValueError("Candidate does not match the deterministic patch")
    return original

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--restore-from",type=Path)
    a=p.parse_args()
    original=a.original.read_bytes()
    result=restore(a.restore_from.read_bytes(),original) if a.restore_from else build(original)
    with a.output.open("xb") as f:f.write(result)
    print(hashlib.sha256(result).hexdigest())

if __name__=="__main__":
    main()
