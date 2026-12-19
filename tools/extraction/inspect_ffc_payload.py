"""Read-only FFC payload diagnostics. No firmware output is generated."""
import argparse, hashlib, json, binascii, zlib
from pathlib import Path
from collections import Counter
from lxml import etree

def inspect(xml, binary):
    root=etree.parse(str(xml), etree.XMLParser(resolve_entities=False,no_network=True))
    if root.docinfo.doctype: raise ValueError('DOCTYPE not supported')
    results=[]; ranges=[]; total=Counter(); whole=hashlib.sha256()
    with binary.open('rb') as f:
        for b in root.findall('./MM-FFC/FLASH/DATABLOCK'):
            base=int(b.findtext('.//SD[@SI="SOURCE-ABS-START-ADDRESS"]'),16)
            h=hashlib.sha256(); segments=[]
            for s in b.findall('./BINARY-SEGMENTS/BINARY-SEGMENT'):
                start=base+int(s.findtext('SOURCE-START-ADDRESS'),16)
                end=base+int(s.findtext('SOURCE-END-ADDRESS'),16)+1
                if not 0<=start<end<=binary.stat().st_size: raise ValueError('Invalid range')
                ranges.append((start,end)); f.seek(start); remaining=end-start
                crc0=0; crcffff=65535; crc32=0; additive=0; prefix=b''
                while remaining:
                    data=f.read(min(remaining,1024*1024))
                    if not data: raise ValueError('Truncated segment')
                    if not prefix: prefix=data[:32]
                    remaining-=len(data); h.update(data)
                    crc0=binascii.crc_hqx(data,crc0); crcffff=binascii.crc_hqx(data,crcffff)
                    crc32=zlib.crc32(data,crc32); additive=(additive+sum(data))&65535
                expected=int(s.findtext('CHECKSUM'),16)
                candidates={'crc16_xmodem':crc0,'crc16_ccitt_false':crcffff,'crc32_low16':crc32&65535,'sum8_mod65536':additive}
                matches=[k for k,v in candidates.items() if v==expected]; total.update(matches)
                segments.append(dict(name=s.findtext('SHORT-NAME'),bytes=end-start,prefix=prefix.hex(),gzip_magic_offsets=[i for i in range(len(prefix)-2) if prefix[i:i+3]==b'\x1f\x8b\x08'],checksum_matches=matches))
            results.append(dict(id=b.get('ID'),raw_sha256_match=h.hexdigest()==b.findtext('.//FW-CHECKSUM').lower(),segments=segments))
        cursor=0
        for start,end in sorted(ranges):
            if start!=cursor: raise ValueError('Gap or overlap')
            cursor=end
        if cursor!=binary.stat().st_size: raise ValueError('Size mismatch')
        f.seek(0)
        for chunk in iter(lambda:f.read(1024*1024),b''): whole.update(chunk)
    return dict(block_count=len(results),segment_count=len(ranges),raw_block_matches=sum(b['raw_sha256_match'] for b in results),checksum_candidate_matches=dict(total),container_digest_match=whole.hexdigest()==root.findtext('ContainerDigest/CDValue').lower(),blocks=results)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('manifest',type=Path); p.add_argument('binary',type=Path); a=p.parse_args(); print(json.dumps(inspect(a.manifest,a.binary),indent=2))
