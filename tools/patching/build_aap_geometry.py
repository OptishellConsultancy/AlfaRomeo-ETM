"""Offline, version-bound IVI geometry candidate. No firmware installation.

Extend only the factory fullscreen command's surface call. Keep its original
commit/error path and use the same original source-size offsets as originsize.
"""
import argparse
import hashlib
import struct
from pathlib import Path
from tools.patching.build_adaptive_aap import BASE, align, branch, word_bytes

ORIGINAL_SHA256 = '59e6fa60d1e9b44099295143e4b0a7d638b6f69502705c9d35b226654e934f78'
SITE = 0x204a8
DEST = 0x19f70
SOURCE = 0x1a0a8
PROPS = 0x1a33c
CONFIG_SHA256 = 'b7d4e303c5e3f2b4f3825a76ae1acbd9fa67206da35e7f5ec582a047bff7878e'


def patch_config(original):
    if hashlib.sha256(original).hexdigest() != CONFIG_SHA256:
        raise ValueError('Unexpected factory ilmG25.conf')
    # Do not change other layers. Wait for valid original surface dimensions.
    for old, new in ((b'create layer 300 800 480', b'create s_layer 300 screensize 0'),
                     (b'wait layer 300\n#set surface 30 source originsize\nset surface 30 destination region 0 0 800 480',
                      b'wait layer 300\nwait notNullSurface 30\nset surface 30 destination fullscreen 0')):
        if original.count(old) != 1:
            raise ValueError('Configuration preimage mismatch')
        original = original.replace(old, new)
    return original


def hook(start):
    w=[]; labels={}; pending=[]
    def emit(*ops): w.extend(ops)
    def label(name): labels[name]=start+4*len(w)
    def jump(name, cond=14): pending.append((len(w),name,cond)); emit(0)
    def call(addr): emit(branch(start+4*len(w),addr,True))
    # Factory call ABI: r0=id,r1=x,r2=y,r3=screenW,[sp]=screenH.
    # All other surfaces/screen sizes use original call unchanged.
    emit(0xe350001e); jump('original',1)  # cmp r0,#30
    emit(0xe3530c05); jump('original',1)  # cmp r3,#1280
    emit(0xe59dc000,0xe35c0e1e); jump('original',1)  # cmp ip,#480
    emit(0xe92d40f0,0xe24dd064,0xe1a04000)  # save r4-r7,lr; 100B local
    emit(0xe28d1008); call(PROPS)  # properties at sp+8, outgoing height at sp
    emit(0xe3500000); jump('exit',1)
    # Original originsize at 0x1fe6c..84 reads struct+24,+28.
    emit(0xe59d5020,0xe59d6024)  # original width,height
    emit(0xe3a07000,0xe3550c05); jump('wide',0)
    emit(0xe3550e32); jump('invalid',1)  # cmp r5,#800
    emit(0xe3560e1e); jump('invalid',1)
    jump('apply')
    label('wide')
    emit(0xe3560e1e); jump('apply',0)  # already 480 lines
    emit(0xe3560e2d); jump('invalid',1)  # 720 coded lines
    emit(0xe3a07078)  # y=120
    label('apply')
    emit(0xe1a00004,0xe3a01000,0xe1a02007,0xe1a03005,0xe3a0ce1e,0xe58dc000)
    call(SOURCE)
    emit(0xe3500000); jump('exit',1)
    emit(0xe1a00004,0xe3a01000,0xe3a02000,0xe1a03005,0xe3a0ce1e,0xe58dc000)
    call(DEST); jump('exit')
    label('invalid');emit(0xe3a00001)  # nonzero: existing error path; do not scale unknown geometry
    label('exit');emit(0xe28dd064,0xe8bd80f0)
    label('original');emit(branch(start+4*len(w),DEST))
    for i,name,cond in pending:w[i]=branch(start+4*i,labels[name],condition=cond)
    return word_bytes(w)


def build(original):
    if hashlib.sha256(original).hexdigest()!=ORIGINAL_SHA256:raise ValueError('Original LayerManagerControl SHA256 mismatch')
    phoff=struct.unpack_from('<I',original,28)[0]; entsize,count=struct.unpack_from('<HH',original,42)
    if (phoff,entsize,count)!=(52,32,9):raise ValueError('Unexpected ELF headers')
    ph=[list(struct.unpack_from('<8I',original,phoff+32*i)) for i in range(count)]
    fileoff=align(max(len(original),max(p[2]+p[5] for p in ph if p[0]==1)-BASE),0x10000)
    va=fileoff+BASE; code=hook(va+0x200); size=0x200+len(code)
    phdr=next(p for p in ph if p[0]==6); table_size=(count+1)*32
    phdr[1:6]=[fileoff,va,va,table_size,table_size]
    ph.append([1,fileoff,va,va,size,size,5,0x10000])
    out=bytearray(original)
    if struct.unpack_from('<I',out,SITE-BASE)[0]!=branch(SITE,DEST,True):raise ValueError('Factory call preimage mismatch')
    struct.pack_into('<I',out,SITE-BASE,branch(SITE,va+0x200,True))
    struct.pack_into('<I',out,28,fileoff);struct.pack_into('<H',out,44,count+1)
    out.extend(bytes(fileoff-len(out)));out.extend(b''.join(struct.pack('<8I',*p) for p in ph));out.extend(bytes(0x200-table_size));out.extend(code)
    return bytes(out)


def restore(candidate, original):
    if candidate!=build(original):raise ValueError('Candidate does not match deterministic patch')
    return original

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('original',type=Path);p.add_argument('output',type=Path);p.add_argument('--config',action='store_true');a=p.parse_args()
    data=(patch_config if a.config else build)(a.original.read_bytes())
    with a.output.open('xb') as f:f.write(data)
    print(hashlib.sha256(data).hexdigest())
