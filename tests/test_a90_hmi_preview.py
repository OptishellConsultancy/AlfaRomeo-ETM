import gzip
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.verification import preview_a90_hmi


class A90HmiPreviewTest(unittest.TestCase):
    def test_extraction_checks_the_full_hmi_block(self):
        image = b"test HMI image"
        payload = gzip.compress(image)
        trailer = b"second HMI segment"
        digest = hashlib.sha256(payload + trailer).hexdigest()
        manifest = f"""
<MM-FFC><FLASH><DATABLOCK ID="swfl_0000225f">
    <SD SI="SOURCE-ABS-START-ADDRESS">2</SD>
    <FW-CHECKSUM>{digest}</FW-CHECKSUM>
    <BINARY-SEGMENTS>
        <BINARY-SEGMENT>
            <SHORT-NAME>swfl_0000225f_41800000</SHORT-NAME>
            <SOURCE-START-ADDRESS>0</SOURCE-START-ADDRESS>
            <SOURCE-END-ADDRESS>{len(payload)-1:X}</SOURCE-END-ADDRESS>
        </BINARY-SEGMENT>
        <BINARY-SEGMENT>
            <SHORT-NAME>other</SHORT-NAME>
            <SOURCE-START-ADDRESS>{len(payload):X}</SOURCE-START-ADDRESS>
            <SOURCE-END-ADDRESS>{len(payload)+len(trailer)-1:X}</SOURCE-END-ADDRESS>
        </BINARY-SEGMENT>
    </BINARY-SEGMENTS>
</DATABLOCK></FLASH></MM-FFC>
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / "CUSTOM.bin"
            xml = root / "CUSTOM_FFC.xml"
            result = root / "hmi.ext4"
            xml.write_text(manifest, encoding="utf-8")
            binary.write_bytes(b"AB" + payload + trailer)
            payload_hash = preview_a90_hmi.extract_hmi(binary, xml, result)
            self.assertEqual(result.read_bytes(), image)
            self.assertEqual(payload_hash, hashlib.sha256(payload).hexdigest())

            binary.write_bytes(b"AB" + payload + trailer[:-1] + b"!")
            with self.assertRaisesRegex(ValueError, "does not match"):
                preview_a90_hmi.extract_hmi(binary, xml, result)
