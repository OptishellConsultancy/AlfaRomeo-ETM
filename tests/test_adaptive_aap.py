"""Static candidate checks. Actual ARM execution is a separate qualification gate."""
import hashlib
import os
from pathlib import Path
import struct
import unittest
from tools.patching.build_adaptive_aap import (
    BASE, DECODER, DECODER_SITE, PROFILE, PROFILE_SITE, ORIGINAL_SHA256,
    branch, build, hooks, restore,
)

CANDIDATE_SHA256 = "144bbb0af3dda0d5172a3a914f112db9e5ec0cdb980d0c8abd0a6d2c0289555f"

def u32(b,off):
    return struct.unpack_from("<I",b,off)[0]

def phdrs(b):
    off=u32(b,28)
    size,n=struct.unpack_from("<HH",b,42)
    return [struct.unpack_from("<8I",b,off+i*size) for i in range(n)]

class HookTests(unittest.TestCase):
    def test_profile_argument_slots(self):
        code,profile,decoder=hooks(0x360200)
        # AAPCS: six saved words. Stack argument 0 is height margin,
        # argument 1 is density and must remain untouched.
        self.assertEqual(u32(code,0),0xe92d401f)
        self.assertEqual(u32(code,16),0x058d1004)
        self.assertEqual(u32(code,20),0x05841018)
        self.assertEqual(u32(code,28),0x058d1018)
        self.assertEqual(u32(code,32),0xe8bd401f)
        self.assertEqual(u32(code,36),branch(profile+36,PROFILE))

    def test_decoder_member_and_null_guards(self):
        code,_,decoder=hooks(0x360200)
        self.assertEqual(u32(code,0x40),0xe595c2d8)
        self.assertEqual(u32(code,0x48),branch(decoder+8,decoder+44,condition=0))
        self.assertEqual(u32(code,0x4c),0xe59cc014)
        self.assertEqual(u32(code,0x54),branch(decoder+20,decoder+44,condition=0))
        self.assertEqual(u32(code,0x58),0xe59cc018)
        self.assertEqual(u32(code,0x60),0x03a03c05)
        self.assertEqual(u32(code,0x64),0x03a0ce2d)
        self.assertEqual(u32(code,0x68),0x058dc000)
        self.assertEqual(u32(code,0x6c),branch(decoder+44,DECODER))

    def test_detector_requires_exact_dimensions(self):
        code,_,_=hooks(0x360200)
        self.assertEqual(u32(code,0xe4),0xe3520c05) # cmp width,1280
        self.assertEqual(u32(code,0xec),0x03530e1e) # cmpeq height,480
        self.assertEqual(u32(code,0xf0),0x03a05001) # moveq wide,true
        self.assertEqual(code[0x140:0x14c],b"FRAMEBUFFER\0")
        self.assertEqual(code[0x150:0x159],b"/dev/fb0\0")

    def test_reject_unrecognized_input(self):
        with self.assertRaises(ValueError): build(b"not firmware")

    def test_reject_invalid_branch(self):
        for target in (3,0x4000000):
            with self.assertRaises(ValueError): branch(0,target)

@unittest.skipUnless(os.getenv("ETM_ORIGINAL_AAP"),"set ETM_ORIGINAL_AAP to hash-verified original")
class ActualBinaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original=Path(os.environ["ETM_ORIGINAL_AAP"]).read_bytes()
        cls.candidate=build(cls.original)

    def test_deterministic_and_reversible(self):
        self.assertEqual(hashlib.sha256(self.original).hexdigest(),ORIGINAL_SHA256)
        self.assertEqual(hashlib.sha256(self.candidate).hexdigest(),CANDIDATE_SHA256)
        self.assertEqual(restore(self.candidate,self.original),self.original)
        with self.assertRaises(ValueError):
            restore(self.candidate+b"x",self.original)

    def test_only_expected_original_bytes_change(self):
        allowed=set()
        for off,n in ((28,4),(44,2),(PROFILE_SITE-BASE,4),(DECODER_SITE-BASE,4)):
            allowed.update(range(off,off+n))
        changed={i for i,(a,b) in enumerate(zip(self.original,self.candidate)) if a!=b}
        self.assertTrue(changed)
        self.assertLessEqual(changed,allowed)

    def test_elf_mappings(self):
        old,new=phdrs(self.original),phdrs(self.candidate)
        self.assertEqual(len(new),len(old)+1)
        for a,b in zip(old,new):
            if a[0]!=6:self.assertEqual(a,b)
        p=next(p for p in new if p[0]==6)
        code=new[-1]
        self.assertEqual(code[0],1)
        self.assertEqual(code[6],5) # RX, not writable
        self.assertEqual(code[2]-code[1],BASE)
        self.assertEqual(p[1],u32(self.candidate,28))
        self.assertEqual(p[2],p[1]+BASE)
        self.assertEqual(p[4],len(new)*32)
        self.assertGreaterEqual(code[2],max(q[2]+q[5] for q in old if q[0]==1))
        self.assertEqual(code[1]+code[4],len(self.candidate))
        self.assertEqual(u32(self.candidate,PROFILE_SITE-BASE),branch(PROFILE_SITE,code[2]+0x200,True))
        self.assertEqual(u32(self.candidate,DECODER_SITE-BASE),branch(DECODER_SITE,code[2]+0x240,True))
