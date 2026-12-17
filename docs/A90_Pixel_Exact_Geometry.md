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

## Integration boundary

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
