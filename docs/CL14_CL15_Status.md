# CL14–CL15 status

Root UBI recovered from firmware 090.000.061 at absolute offset 0x1028A411, second segment of swfl_00002465. First segment is nine bytes and was incorrectly selected previously. Gzip EOF verified, output 104857600 bytes, UBI# magic, SHA256 cef530336d25e82a22e7ba1af7f7e2285fa0e90a53fb93bf350dd437c5b8a80e matches CL05–CL07. Reproduction: tools/extraction/extract_root.py (equivalent extraction executed locally; committed CLI not separately executed yet).

Candidate geometry: 1280×720 coded, source (0,120,1280,480), destination (0,0,1280,480). Small display unchanged. Compositor crop preferred only if full coded buffer reaches compositor; otherwise qualify raw crop. No double crop.

Earlier CL14 reported application-owned surface default and alternate sink-owned surface; exact branch addresses and runtime selection require independent disassembly verification. Neither recovered media nor AAP environment defines AUXIN_GST_WAYLANDSINK_IVI. Inherited runtime settings unknown.

Next: read UBIFS service configuration and compositor binaries; trace sink selection and source rectangle ownership. No firmware modifications or target runtime tests.
