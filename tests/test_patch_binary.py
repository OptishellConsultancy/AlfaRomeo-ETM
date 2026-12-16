import unittest
from tools.patching.patch_binary import digest, transform

class PatchTests(unittest.TestCase):
    def setUp(self):
        self.original = b"abcdefgh"
        self.patched = b"abXYefgh"
        self.spec = dict(original_sha256=digest(self.original),
                         patched_sha256=digest(self.patched),
                         edits=[dict(offset=2,before="6364",after="5859")])

    def test_roundtrip(self):
        self.assertEqual(transform(self.original,self.spec),self.patched)
        self.assertEqual(transform(self.patched,self.spec,True),self.original)

    def test_wrong_input(self):
        with self.assertRaises(ValueError):
            transform(b"bad",self.spec)

    def test_wrong_original_bytes(self):
        self.spec["edits"][0]["before"]="0000"
        with self.assertRaises(ValueError):
            transform(self.original,self.spec)

    def test_overlap(self):
        self.spec["edits"] *= 2
        with self.assertRaises(ValueError):
            transform(self.original,self.spec)

    def test_wrong_output_hash(self):
        self.spec["patched_sha256"]="0"*64
        with self.assertRaises(ValueError):
            transform(self.original,self.spec)

    def test_out_of_bounds(self):
        self.spec["edits"][0]["offset"]=8
        with self.assertRaises(ValueError):
            transform(self.original,self.spec)

    def test_length_change(self):
        self.spec["edits"][0]["after"]="00"
        with self.assertRaises(ValueError):
            transform(self.original,self.spec)

if __name__ == "__main__":
    unittest.main()
