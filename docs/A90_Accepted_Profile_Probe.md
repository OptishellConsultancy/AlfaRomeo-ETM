# A90 accepted-profile lookup and diagnostic

Target firmware 090.000.061, original bcm_aap SHA-256
`c467bc7a0e5c2cfde23ea2b9e302ce79cf5606f5f9f188a61888f588af7ecc59`.
Offline only. No firmware packaging or deployment.

## Recovered ABI

Static ARM disassembly with Capstone 5.0.9 and ELF symbols:

- `VideoSink::handleMediaConfiguration(int)` at 0x2b6f50 loads the
  callback object from this+0x34 and dispatches vtable+0x20 at 0x2b6f60,
  leaving r1 (configuration index) unchanged. Callback returns to a
  wrapper that returns zero. A90 callback at 0x160574 is trace-only.
- Callback constructor at 0x160af4 stores its parent at callback+4.
  Parent `C_BCM_AAP_Video_Sink::Init` uses its VideoSink pointer at +8
  (0x160b7c, 0x160c88). This is different from the parent advertised
  resolution member +0x18.
- `VideoSink::getNumberOfConfigurations` at 0x2b6fb8 reads vector begin
  +0x38 and end +0x3c, subtracts and shifts by three. The actual ordered
  vector contains eight-byte entries. Discovery traverses the same
  vector at 0x2b7228 and reads configuration pointer at entry+4
  (0x2b73ac). addSupportedConfiguration stores the pointer at +4
  (0x2b75ec); the other word is a reference counter.
- Registration writes resolution at config+0x14 (0x2b756c), horizontal
  margin +0x1c (0x2b75bc), vertical margin +0x20 (0x2b75b0).
  `codecResolutionToPixels` 0x2b7120 maps enum 1 to 800x480, enum 2 to
  1280x720. The native helper receives raw frame-rate argument 1 at
  0x160d48, converting it to protocol enum 2 (0x2b7560–0x2b75a8).
  Preserve this factory conversion.
- USB path initializes H264 at 0x14cfb8 with surface 30, 800x480.
  Original stream library SHA-256
  `a1edeb511d25e474125998753b480d286c7f6997aa9057ecf8a264f140017815`.
  Its Init at 0xbbc8 checks initialized pipeline state; repeated calls
  must not be assumed to reconfigure. Existing Play/Pause/Stop and
  ticket-worker serialization are not a verified reconfiguration API.

## Native increment

The selection-probe generator adds an ARM leaf that resolves the callback
index through the existing configuration vector, checks index bounds,
null references, vector length and exact allowed margins, and returns
0 (invalid), 1 (800x480), or 2 (1280x720, 240 vertical margin).
This is a classification of configuration, not proof of stream output.

The wrapper calls the leaf, logs the result through native Spy
ShouldLog(category 2) at 0x15e214 and WriteSpy at 0x15e544, restores
callback arguments and original LR, replays the exact overwritten
prologue, and branches back to 0x160578. Only callback entry and ELF
header metadata change in the original file. The added RX mapping is
separate; no original code/data segments are modified elsewhere.
The probe does not change offer order, decoder initialization, camera,
HMI, input, or CarPlay logic. It must be built from stock A90, not
combined with the historical single-wide generator.

The three possible diagnostic messages are:

- ETM_AAP accepted profile invalid
- ETM_AAP accepted profile 800x480 margin 0
- ETM_AAP accepted profile 1280x720 margin 240

The latter cannot occur with the factory 480p-only advertisement.
Both wide and fallback branches have been tested with synthetic
configuration vectors in both orders. Native logging remains subject
to the factory category gate. No target trace has been captured.

## Reproduction and qualification

```sh
python -m pip install unicorn==2.1.4
python -m tools.patching.build_aap_selection_probe /path/to/original/bcm_aap /path/to/bcm_aap.selection_probe
ETM_ORIGINAL_AAP=/path/to/original/bcm_aap ETM_ORIGINAL_LMC=/path/to/LayerManagerControl ETM_ORIGINAL_ILM=/path/to/ilmG25.conf python -m unittest discover -s tests -v
```

Candidate SHA-256:
`3955a62c0f0618892b868f36fff4928853c65624b955636dfb03fd467a7448eb`.

38/38 host tests passed, zero skips, using the recovered originals and
Unicorn 2.1.4. The new ARM tests execute the emitted wrapper and leaf,
intercept only the native logger and unchanged callback continuation,
and check classification, disabled logging, malformed vectors, argument
preservation and stack replay. Actual-original build, byte-diff scope
and rollback checks passed. Capstone and readelf verified the emitted
instructions and ELF mappings. Host CPU emulation does not qualify the
target loader or real callback concurrency or phone negotiation.

## Remaining native gate

Wire the resolved configuration into a verified streaming reconfiguration
mechanism, serialized with the existing ticket worker. Only after that
exists should the factory discovery add the second profile. Then qualify
the crop owner, accepted-mode HMI notification and fallback before any
target installation. Do not treat this diagnostic as a complete backport.
