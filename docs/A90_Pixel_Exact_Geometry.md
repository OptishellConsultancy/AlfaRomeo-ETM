# A90 Stage 2 pixel-exact geometry (isolated policy)

The objective is a wider Android Auto viewport, not a scaled 800x480
image. The phone must accept the wide profile (coded 1280x720, total
vertical margin 240); the worker acknowledges the applied coded profile.
For A90, the intended crop owner remains ILM, not GStreamer.

## A90 native evidence

The exact ilmG25.conf (SHA-256 b7d4e303c5e3f2b4f3825a76ae1acbd9fa67206da35e7f5ec582a047bff7878e)
creates layer 300 as 800x480 and maps surface 30 to 800x480. Merely
widening the surface while leaving the layer transformation unchanged
is insufficient. Layer 100 (HMI), 200 (navigation) and 320 (CarPlay) and
the factory screen render order must remain unchanged.

The exact libilmControl.so.1.9.1 (SHA-256
a0392903444e0546dbb6c726df2b07a0192afbe2aa4cb39b28c72ecdd494cad5)
exports these relevant functions (ELF virtual addresses, not offsets):

| API | Address |
|---|---|
| ilm_getPropertiesOfLayer | 0x3fe8 |
| ilm_layerSetSourceRectangle | 0x4c60 |
| ilm_layerSetDestinationRectangle | 0x4d28 |
| ilm_surfaceSetDestinationRectangle | 0x52a0 |
| ilm_getPropertiesOfSurface | 0x5c58 |
| ilm_surfaceSetSourceRectangle | 0x5ff8 |
| ilm_commitChanges | 0x60c8 |

The A90 HMI projection CSS already displays a 480x480 right placeholder
under big-screen context selectors. The recovered A90 projection binary
has no identified VideoSize/LayerSize symbol equivalent to the B66
donor event. The recovered A90 checkpoint lacks hmi_desktop_manager;
the B66 checkpoint includes it. The A90 event sender/receiver and
compositor transaction/ownership contracts cannot be concluded from
the donor.

## Native policy implemented

The standalone a90_ilm_geometry function takes the acknowledged profile,
panel geometry, surface and layer IDs, presented buffer dimensions and
an independent uncropped-content confirmation.

| Transform | Source (x,y,w,h) | Destination (x,y,w,h) |
|---|---|---|
| Surface 30 | 0,120,1280,480 | 0,0,1280,480 |
| Layer 300 | 0,0,1280,480 | 0,0,1280,480 |

Both transforms preserve width and height. For each output pixel (x,y),
the coded source coordinate is (x,y+120); no resampling or sideways
stretch is required. The 120-line top and bottom margins are removed
once. If the actual sink does not present a full uncropped 1280x720
buffer, this policy rejects wide rather than guessing whether a
1280x480 buffer contains cropped, scaled or letterboxed content.

Factory/nonprojection returns leave the result untouched; this is not
itself a restore operation. The future geometry owner must preserve the
exact original factory source/destination rectangles, restore them on
fallback/stop, and never present wide pixels as small.

## Baseline integration boundary

The stateless policy is compiled and tested on host and ARM using
Unicorn with the Linux VFP state enabled. No ILM calls or IPC are made.
Do not link it into a production generator before the native event route
and Stage 1 bench gate are established.

Recover exact A90 hmi_desktop_manager, its linked HMI desktop/projection
interface libraries, and associated service/interface configuration
from the original firmware. Trace the layer 300 request/visibility
lifecycle, layer property getter layout and API return values, and whether
the four rectangle writes and commit have atomic semantics or require
explicit rollback. Verify whether the existing layer can accept a 1280
wide source without recreation. Verify actual presented pixel geometry;
buffer size alone cannot establish uncropped content. Then implement a
single-owner transaction with generation invalidation, exact snapshot
restoration and notification only after success. Do not change camera,
CarPlay, navigation, layer render order or focus/visibility arbitration.

The actual desktop manager and target compositor have not run. No
firmware or original ELF was changed. Existing Stage 1 and isolated
registration generators remain unchanged.

Regression result: 120/120 tests (114 baseline plus 6 geometry tests),
zero failures, errors or skips. The four exact original input variables
and exact target native libraries were supplied; the ARM lifecycle
fixture rebuilt the companion rather than using A90_RUNTIME_STAGE.
The actual ILM server, vehicle hardware and QEMU eager relocation
were not exercised in this increment.

## Isolated native transaction and controller

The exact A90 desktop manager and projection sender were recovered from
the previously verified Common HMI image (swfl_0000225f, SHA-256
`ccfeea0a0a4f550ad27860c496679ae2f0cc52881acf99695e2facf7bb01136e`).
The desktop manager hash is
`781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74`;
the sender hash is
`c89f6ab1a4ec7060b1405b8cd13a44df971eff6f0bf9533f741ca7fd00398e89`.
The original service units start these from /mnt/hmi/bin after the event
handler and HMI mount. The desktop manager links libhmi_event_handler.so.25
and both exact libilmControl and libilmCommon. In the recovered desktop ELF,
the message handler calls ManageLayerRequestedFromBL at 0x2e2ac. Its AA case
loads the AA layer field (+0x14) at 0x2ce0c, calls SetLayerVisibility at
0x2ce14 and continues into stock focus handling. The stock visibility reply
acknowledges that path; it conveys neither worker profile acknowledgement
nor an independent buffer-content measurement. No message subtype or
visibility/focus handler was modified.

The exact ILM client getters copy 0x40 bytes for the layer (0x4054–0x407c)
and 0x58 bytes for the surface (0x5ce4–0x5cf4). Both records have source
at +0x08 and destination at +0x20. These offsets are derived from the exact
ivi_controller event tables and callback stores: layer source/destination
0x27f8/0x284c relative to the getter's internal +0x10 base; surface
0x2980/0x29c0 relative to +0x18. Coordinates are kept as raw 32-bit words,
including negative coordinate encodings. Zero means success; nonzero is
rejected. The setters marshal requests; the commit function (0x60c8)
does a Wayland roundtrip and can fail after submitting requests. Surface
readback also does a roundtrip; layer readback copies the updated client
cache. None of these observations proves server-side atomicity, visible
pixels, or whether the existing layer can accept wider geometry on hardware.

The isolated [session controller](../tools/native/a90_ilm_session.c) drives
only layer 300 and surface 30. The caller serializes it on the owning ILM
connection. Supply a monotonically increasing session generation, a
worker-acknowledged selection token/profile, and independent uncropped
evidence for the same token. Observation does not supply the trusted
profile. The existing pixel-exact policy computes the only wide geometry.
The controller captures all four stock rectangles before writing, commits
only after all setters succeed, and reports wide only after exact readback.
Fallback, replacement, termination and rejected wide transactions restore
the captured bytes. A failed restore retains the snapshot and returns
rollback pending; no wide admission resumes until verified cleanup. A
failed transaction drops the acknowledgement. Repeated observation verifies
current readback without rewriting. Factory means the controller does not
own a wide transform; it is not permission to present mismatched content.
End must be called before the actual owner destroys the layer/surface.

```sh
python -m tools.native.build_a90_ilm_session "$A90_ILM_CONTROL" /tmp/liba90_ilm_session.so
readelf -h -d /tmp/liba90_ilm_session.so
python -m unittest discover -s tests -v
```

The test environment uses the four exact ETM_ORIGINAL_* inputs, exact
A90_TARGET_LIBS, A90_ILM_CONTROL, Zig 0.15.2, GCC and Cortex-A9 QEMU ARM.
Baseline: 120 passed. Increment: 126 passed, zero failures, errors or skips.
Failure injection exercises both native host and ARM instructions with
a synthetic ILM transport; it cannot report real server success. The separate
ARM EABI5 hard-float DSO has one DT_NEEDED (the exact ILM client SONAME)
and seven audited ILM imports. Observed build SHA-256:
e3b6da83e918f7adc8f36d5676d97a64ac8b10a25ee621d4b1a1e521adf4eab7.
No original ELF or production builder is changed.

Three supplied checkpoints were present and passed their archive and
manifest checks: Stage 1 runtime (76 entries), native dependencies (3)
and B66 backport (18). The two named A90 desktop/backport ZIPs were not
available locally; their manifests were not verified. The exact A90
binaries above came from the earlier verified extraction, not B66.

The production event adapter remains gated: there is no verified live route
from the worker acknowledgement and independent buffer-content observation
to the owning A90 desktop-manager thread. A recovery-capable bench must
establish event ordering, actual uncropped sink contents, accepted layer
geometry, server readback and rollback, and unchanged focus/camera/CarPlay/
navigation behavior, after Stage 1 bench qualification. No production
dual-resolution advertisement or deployment is enabled.
