# CL14 sink initialization

Direct inspection with llvm-objdump of libh264streaming.so.0.1. Root UBI SHA256 independently checked: cef530336d25e82a22e7ba1af7f7e2285fa0e90a53fb93bf350dd437c5b8a80e.

- .init_array contains 0x7660. At 0x766c PC-relative base resolves to 0x2d8e8.
- 0x76e4 resolves string 0x1bd5c imxeglvivsink; 0x76e8 calls string constructor 0x7624 with object base+0x14.
- 0x770c resolves string 0x1bd6c waylandsink; 0x7710 calls same constructor with object base+0x30.
- 0xbc80 resolves same base; 0xbc84 and 0xbc88 load pointer and length at offsets 0x14 and 0x18. 0xbc94 copies string into stack object. 0xbca8 resolves GOT entry 0x2d878, relocation m_vsinkAspect; 0xbcb0 calls assignment helper. This establishes initial configuration derived from imxeglvivsink. Subsequent reassignment and factory argument provenance still need full control-flow trace.
- 0xc5f8 and 0xc600 load pointer and length from r6; 0xc610 copies to stack string; 0xc618 loads pointer as r0; 0xc61c resolves video_sink (element name) as r1; 0xc620 calls factory.
- 0xbcf4 getenv, 0xbd04 compares ASCII 1, 0xbd08 branches to 0xbee8. This branch bypasses application surface creation path. Runtime environment unobserved.

Reproduce with llvm-objdump -d --start-address=0x7660 --stop-address=0x7734 LIB and corresponding ranges above; readelf -rW LIB; readelf -x .init_array LIB. PC-relative string address = instruction address + 8 + literal word (modulo 2^32).

No target execution, firmware modifications or compositor qualification.
