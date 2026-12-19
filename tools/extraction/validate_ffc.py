"""Read-only FFC manifest and container consistency checks; requires lxml."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
from lxml import etree

DS = '{http://www.w3.org/2000/09/xmldsig#}'
SHA = 'http://www.w3.org/2001/04/xmlenc#sha256'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(manifest, binary=None):
    root = etree.parse(str(manifest), etree.XMLParser(resolve_entities=False, no_network=True))
    require(not root.docinfo.doctype, 'DOCTYPE not supported')
    node = root.getroot()
    version = node.get('MODELVERSION')
    require(node.tag == 'MM-SIGNED-FFC' and version in ('1.0.0', '2.0.0'), 'Unsupported format')
    blocks = node.findall('./MM-FFC/FLASH/DATABLOCK')
    sessions = node.findall('./MM-FFC/FLASH/SESSION')
    ids = {b.get('ID') for b in blocks}
    require(blocks and None not in ids and len(ids) == len(blocks), 'Invalid block IDs')
    for ref in node.findall('.//DATABLOCK-REF'):
        require(ref.get('ID-REF') in ids, 'Unknown block reference')
    ranges = []
    for b in blocks:
        base = int(b.findtext('.//SD[@SI="SOURCE-ABS-START-ADDRESS"]'), 16)
        require(re.fullmatch('[0-9a-fA-F]{64}', b.findtext('.//FW-CHECKSUM') or ''), 'Invalid block digest')
        for s in b.findall('./BINARY-SEGMENTS/BINARY-SEGMENT'):
            start, end, target, target_end = [int(s.findtext(k), 16) for k in ('SOURCE-START-ADDRESS','SOURCE-END-ADDRESS','TARGET-START-ADDRESS','TARGET-END-ADDRESS')]
            require(0 <= start <= end and 0 <= target <= target_end, 'Invalid segment range')
            require(re.fullmatch('[0-9a-fA-F]{4}', s.findtext('CHECKSUM') or ''), 'Invalid segment checksum field')
            ranges.append((base + start, base + end + 1))
    cursor = 0
    for start, end in sorted(ranges):
        require(start == cursor, f'Gap or overlap at {start:#x}, expected {cursor:#x}')
        cursor = end
    digest = node.findtext('ContainerDigest/CDValue')
    require(node.find('ContainerDigest/CDMethod').get('Algorithm') == SHA and re.fullmatch('[0-9a-fA-F]{64}', digest or ''), 'Invalid container digest')
    sig = node.find(DS+'Signature')
    ref = sig.find(DS+'SignedInfo/'+DS+'Reference')
    require(ref.get('URI') == '' and ref.find(DS+'DigestMethod').get('Algorithm') == SHA, 'Unsupported reference')
    require([t.get('Algorithm') for t in ref.findall(DS+'Transforms/'+DS+'Transform')] == ['http://www.w3.org/2000/09/xmldsig#enveloped-signature'], 'Unsupported transforms')
    expected = base64.b64decode(ref.findtext(DS+'DigestValue'), validate=True)
    prev = sig.getprevious()
    prev.tail = (prev.tail or '') + (sig.tail or '')
    node.remove(sig)
    require(hashlib.sha256(etree.tostring(root, method='c14n', with_comments=False)).digest() == expected, 'XML reference digest mismatch')
    if binary is not None:
        require(binary.stat().st_size == cursor, 'Binary size mismatch')
        h = hashlib.sha256()
        with binary.open('rb') as f:
            for chunk in iter(lambda: f.read(1024*1024), b''):
                h.update(chunk)
        require(h.hexdigest() == digest.lower(), 'Binary digest mismatch')
    return dict(version=version, sessions=len(sessions), blocks=len(blocks), segments=len(ranges), expected_bytes=cursor, xml_reference_digest='match', binary_digest='match' if binary else 'not checked', block_and_segment_checksums='syntax only', rsa_signature='not verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('binary', type=Path, nargs='?')
    args = parser.parse_args()
    print(json.dumps(validate(args.manifest, args.binary), indent=2))
