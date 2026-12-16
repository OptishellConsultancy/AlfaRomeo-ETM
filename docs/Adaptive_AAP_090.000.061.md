# Adaptive Android Auto executable candidate — 090.000.061

2026-12-16. Offline-only development; not an installation candidate.

## Reproduced baseline

All 14 original ETM_SW_A90 volumes were materialized and reconstructed. ZIP extraction produced GIORGIO_L1_19163A.090_000_061.bin (1479547218 bytes), MD5 effa07ebd112066f08416c911af6e002. All 21 manifest SHA256 data-block comparisons passed. HIGH image SHA256 855d0d2f19b1ab1b8ca748a2a07edcae14d1a7bf00f4ad1864894e224e09023a; Common image ccfeea0a0a4f550ad27860c496679ae2f0cc52881acf99695e2facf7bb01136e. Recovered bcm_aap, libh264streaming and projection.css match the previous reports.

## Changes

- Original profile call at ELF VA 0x160d58 registers one profile via 0x2b7504. r4 is the C_BCM_AAP_Video_Sink instance; its resolution member is +24. Wrapper queries native framebuffer geometry with existing libc getenv and syscall PLT entries (0x13b0b0, 0x13b098). Uses the factory CarPlay convention FRAMEBUFFER or /dev/fb0, FBIOGET_VSCREENINFO. Exactly 1280x480 selects enum 2 and height margin 240. Other dimensions or query failure retain the original enum, margins, density 160 and other parameters. No change to frame rate. The member holds the selected advertised profile, not independent confirmation of phone acceptance.
- Incoming AAPCS args: r0=this, r1=resolution, r2=frame rate, r3=width margin, original sp+0=height margin, sp+4=density, sp+8=additional decoder depth, sp+12=aspect. ARM wrapper saves 24 bytes; writes wide height margin at new sp+24 only. It restores original call registers except the selected resolution and tail-calls the original function.
- USB flow constructs the sink, stores this+728 at 0x14cda4, invokes its Init at 0x14cdac and LaunchSink at 0x14ce0c before decoder setup at 0x14cfb8. Sink stores the video-sink pointer at +20 (0x1550e8). Decoder hook reads this same object's +24 member via r5+728, sink+20; enum 2 selects width 1280 and coded height 720. Missing pointers or other enums leave 800x480 unchanged. Surface 30, flags, output pointer and input path unchanged. The sourceVideoConfigCallback at 0x160574 remains the factory trace-only function, so the patch relies on a single advertised profile; actual phone selection and SPS still require verification.
- Original ELF has no suitable verified unused executable space. Builder appends a separate RX PT_LOAD, relocates the program header table into that segment and preserves all existing PT_LOAD mappings, PT_NOTE, entry point, dynamic imports and section table. New segment file offset 0x350000, VA 0x360000; PHDR address remains BASE+e_phoff. Two BL instructions and e_phoff/e_phnum are the only changed original bytes. This ELF layout must be qualified on the original ARM loader; it is not an existing factory extension mechanism. No RWX segment, no changes to unrelated instructions, no integrity bypass.

## Build and validation

```sh
python tools/patching/build_adaptive_aap.py /path/to/original/bcm_aap /path/to/bcm_aap.adaptive
ETM_ORIGINAL_AAP=/path/to/original/bcm_aap python -m unittest discover -s tests -v
python tools/patching/build_adaptive_aap.py /path/to/original/bcm_aap /path/to/restored --restore-from /path/to/bcm_aap.adaptive
```

Original SHA256 c467bc7a0e5c2cfde23ea2b9e302ce79cf5606f5f9f188a61888f588af7ecc59 (3343860 bytes).
Candidate SHA256 144bbb0af3dda0d5172a3a914f112db9e5ec0cdb980d0c8abd0a6d2c0289555f (3474272 bytes).
Host tests 15/15 passed (7 existing, 8 new including 3 against actual original). LLVM 19 ARM disassembly checked hook instructions, target branches, argument slots and conditional path; readelf checked ELF headers. Exact original restoration verified byte-for-byte. No ARM execution or phone negotiation performed. Neither original nor modified proprietary binaries are in Git.

## Remaining

- Establish actual AAP framebuffer identity and resolution in both panel variants, kernel/loader acceptance of the new segment, and actual negotiated profile/SPS.
- Streaming library still couples coded caps to render rectangle; crop/output geometry is not implemented. Qualify only one crop owner (source 0,120,1280,480 if full symmetric 720p buffers reach compositor).
- Remove the HMI sidebar only during confirmed wide projection. Preserve factory fallback, control and camera behavior.
- Integrated offline/bench runtime, supported packaging, authentication and recovery remain outstanding. No flashable firmware was built.
