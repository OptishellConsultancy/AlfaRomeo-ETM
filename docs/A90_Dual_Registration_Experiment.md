# A90 dual-profile registration experiment (offline only)

The AAP producer gate can emit the tested dual-registration hook as an
offline ARM executable. The default FFC builder still stages the desktop
companion and HTML5 assets. The dual-profile executable needs the separate
worker and a recovery-capable bench before vehicle qualification.

## Exact stock and donor evidence

A90 090.000.061 `bcm_aap` SHA-256:
`c467bc7a0e5c2cfde23ea2b9e302ce79cf5606f5f9f188a61888f588af7ecc59`.
B66 donor SHA-256:
`e55a130c849f38279be724be012b2b8f47a6c66e87530acbdab2ab51c16d9f9a`.

Re-examined A90 argument preparation at 0x160d1c–0x160d58 and
VideoSink registration at 0x2b7504–0x2b7694. B66 wide and small
registration calls at 0x1663bc and 0x1661ac respectively use a
different ABI with five stack arguments; copying that call frame is
incorrect. In A90, r2=1 is converted to frame-rate enum 2 at
0x2b7560–0x2b7568. The two native enum validators accept both profiles.
The original call result is discarded at 0x160d5c.

The hook preserves the original four-argument stack frame. It uses the
historical framebuffer detector and checks desktop readiness through
the producer gate before calling the A90 registration with wide enum 2,
horizontal margin 0, vertical margin 240,
density 174 on a detected 1280x480 panel. Then it tail-calls the original
small registration with every original argument. It leaves the cached
resolution member and decoder startup untouched. Unknown/small panel or
open/ioctl failure executes only the original registration.

## Evidence and limits

`tests/test_a90_dual_registration.py` runs exact stock argument
preparation, the experimental ARM instructions, stock registration,
enum validators, vector append/growth/refcount operations (including
empty initial vector), and existing accepted-profile resolver under
Unicorn 2.1.4. The fixture maps the generated candidate plus an exact
stock control. Framebuffer calls,
allocation/deletion, protobuf construction and initial object state are
synthetic. The returned vector is read back from the actual factory
routine, including density, margins, frame rate and preserved arguments;
both accepted indexes must resolve to the correct profiles. Stock
control, configured framebuffer, non-wide dimensions, failed open,
failed ioctl, and a missing desktop endpoint are covered. No phone negotiation, protobuf serialization,
C++ exception unwinding across the experimental hook, full service
startup, actual framebuffer discovery, target decoding or display
routing is established by these tests.

Reproduce from the repo root:

    ETM_ORIGINAL_AAP=/path/to/verified/bcm_aap python -m unittest discover -s tests -p test_a90_dual_registration.py -v

Build the offline executable with:

    python -m tools.patching.build_a90_aap_gate /path/to/verified/bcm_aap /tmp/bcm_aap --dual-profile

Before packaging it, qualify Stage 1 on a recovery-capable bench, then
qualify the registration lifecycle
(including exceptions), real panel detection and phone negotiation.
The accepted-profile and single-crop-owner constraints remain unchanged.

Local result: 114/114 regression tests (107 prior + 7 registration
tests), zero failures, errors or skips, using the four exact original
inputs, exact target libraries and A90_RUNTIME_STAGE from the supplied
Stage 1 runtime ZIP. ZIP SHA-256
`b365b6af7a646f3dd13f26402efdf80ef2fc33bb12612a385943cb572ca1c8b9`;
all 76 payload hashes independently matched. QEMU was unavailable in
this environment; its prior eager-relocation result is not rerun here.
