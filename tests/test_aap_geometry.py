"""Offline ARM instruction-subset execution with mocked ILM calls, not target emulation."""
import hashlib
import os
import struct
import unittest
from pathlib import Path
from tools.patching.build_aap_geometry import *


def execute(surface, screen, source, errors=None):
    """Execute actual emitted words; intercept only the three factory API calls."""
    start=0x70200;code=hook(start);r=[0]*16;mem={};calls=[];errors=errors or {}
    r[:4]=[surface,0,0,screen[0]];r[4:8]=[41,51,61,71];r[13]=0x100000;r[14]=0xDEAD0000;mem[r[13]]=screen[1]
    pc=start;z=False
    def rolimm(w):
        v=w&255;n=((w>>8)&15)*2
        return ((v>>n)|(v<<(32-n)))&0xffffffff if n else v
    for _ in range(100):
        if pc==0xDEAD0000:return r[0],calls,r[4:8],r[13]
        if pc in (PROPS,SOURCE,DEST):
            if pc==PROPS:
                calls.append(('props',r[0]));mem[r[1]+24],mem[r[1]+28]=source
            else:calls.append(('source' if pc==SOURCE else 'dest',*r[:4],mem[r[13]]))
            r[0]=errors.get(pc,0);pc=r[14];continue
        w=struct.unpack_from('<I',code,pc-start)[0];cond=w>>28;nextpc=pc+4
        if (cond==0 and not z) or (cond==1 and z):pc=nextpc;continue
        assert cond in (0,1,14)
        if w&0x0e000000==0x0a000000:
            if w&0x01000000:r[14]=nextpc
            nextpc=pc+8+4*(((w&0xffffff)^0x800000)-0x800000)
        elif w==0xe92d40f0:
            r[13]-=20
            for i,v in enumerate([4,5,6,7,14]):mem[r[13]+4*i]=r[v]
        elif w==0xe8bd80f0:
            for i,v in enumerate([4,5,6,7]):r[v]=mem[r[13]+4*i]
            nextpc=mem[r[13]+16];r[13]+=20
        elif w&0x0fff0000 in (0x059d0000,0x058d0000):
            reg=(w>>12)&15;a=r[13]+(w&4095)
            if w&0x00100000:r[reg]=mem[a]
            else:mem[a]=r[reg]
        else:
            op=(w>>21)&15;rn=(w>>16)&15;rd=(w>>12)&15;v=rolimm(w) if w&0x02000000 else r[w&15]
            if op==10:z=(r[rn]==v)
            elif op==13:r[rd]=v
            elif op==4:r[rd]=r[rn]+v
            elif op==2:r[rd]=r[rn]-v
            else:raise AssertionError(hex(w))
        pc=nextpc
    raise AssertionError('Hook failed to return')

class GeometryTests(unittest.TestCase):
    def test_coded_frame(self):
        self.assertEqual(execute(30,(1280,480),(1280,720)),(0,[('props',30),('source',30,0,120,1280,480),('dest',30,0,0,1280,480)],[41,51,61,71],0x100000))
    def test_active_frame(self):
        self.assertEqual(execute(30,(1280,480),(1280,480))[1][1:], [('source',30,0,0,1280,480),('dest',30,0,0,1280,480)])
    def test_fallback(self):
        self.assertEqual(execute(30,(1280,480),(800,480))[1][1:], [('source',30,0,0,800,480),('dest',30,0,0,800,480)])
    def test_other_surface_and_small_display(self):
        for id_,size in [(32,(1280,480)),(10,(1280,480)),(30,(800,480))]:
            self.assertEqual(execute(id_,size,(0,0))[1], [('dest',id_,0,0,*size)])
    def test_unknown_geometry_rejected(self):
        self.assertEqual(execute(30,(1280,480),(1920,1080))[:2],(1,[('props',30)]))
    def test_error_propagation(self):
        for api,count in [(PROPS,1),(SOURCE,2),(DEST,3)]:
            result=execute(30,(1280,480),(1280,720),{api:7})
            self.assertEqual(result[0],7);self.assertEqual(len(result[1]),count)
    def test_input_rejected(self):
        for f in (build,patch_config):
            with self.assertRaises(ValueError):f(b'wrong')

@unittest.skipUnless(os.getenv('ETM_ORIGINAL_LMC') and os.getenv('ETM_ORIGINAL_ILM'),'factory files required')
class OriginalTests(unittest.TestCase):
    def test_build_and_restore(self):
        o=Path(os.environ['ETM_ORIGINAL_LMC']).read_bytes();p=build(o)
        self.assertEqual(hashlib.sha256(p).hexdigest(),'b1ea04280737492ea71bbddd149796db21cbf6e13dc1b649acdfc527f8ecf281')
        self.assertEqual(restore(p,o),o)
        diff={i for i,(a,b) in enumerate(zip(o,p)) if a!=b}
        self.assertLessEqual(diff,set(range(28,32))|set(range(44,46))|set(range(SITE-BASE,SITE-BASE+4)))
    def test_config_scope(self):
        o=Path(os.environ['ETM_ORIGINAL_ILM']).read_bytes();p=patch_config(o)
        self.assertEqual(hashlib.sha256(p).hexdigest(),'e28090726262d3629fb813e2410512f8ba490112d3375f5f8f5a853fb4c4e7d6')
        self.assertEqual(o.rsplit(b':32\n',1)[1],p.rsplit(b':32\n',1)[1])
        self.assertIn(b'wait notNullSurface 30',p)
