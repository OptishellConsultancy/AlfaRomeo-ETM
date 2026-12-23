# Qualification roadmap

Historical CL02–CL13 reports are archived in this directory. Static findings are not target runtime evidence.

- CL14: trace active GStreamer sink selection, buffer dimensions and overlay geometry.
- CL15: qualify a single crop owner (compositor source rectangle or raw video crop); verify no double cropping or scaling.
- CL16: define version-specific offline implementation and regression tests. Candidate wide configuration: 1280×720 coded frame, 1280×480 visible region, 120 pixels top and bottom. Retain 800×480 mode.
- Verify phone negotiation, decoder performance, layer visibility, focus, rotary input, CarPlay, camera and notifications.
- Resolve supported installation and recovery procedures and signed firmware/application integrity requirements before any deployment.

No target execution or deployment has been verified. CL14–CL15 detailed evidence is not yet archived.

## A90 fullscreen parity work

Use the existing [A90 adaptive Android Auto patch](Adaptive_AAP_090.000.061.md)
and Stage 1 fixtures as the comparison for projection behavior. Use stock
090.000.061 for factory features and the 800×480 fallback. Record the exact
candidate and reference hashes for each comparison. The adaptive patch is
offline evidence and its advertised profile alone does not prove what the
phone accepted.

| Work | Acceptance |
|---|---|
| Connect the worker and desktop at startup and bind the connection to the factory surface lifetime | Apply a single 1280×480 crop from 1280×720 after wide acknowledgement and a measured frame. Restore stock geometry on small selection, disconnect, or failure. Reject stale frames after reconnect. |
| Connect the Android Auto placeholder to HMI foreground and interruption events | Hide only the right-side Android Auto placeholder during active fullscreen projection. Restore it when projection loses focus or closes. Keep the factory sidebar on fallback. |
| Compare input, audio and HMI behavior | Exercise the factory rotary and steering-wheel controls, Android Auto audio and calls, CarPlay, camera and notifications against the references. Change input mapping only if the factory encoder contract requires it. |
| Qualify the integrated candidate | Run existing host and ARM regressions, then compare wide, small, interrupted and reconnected sessions on the actual A90 stack. Record observed phone selection, decoded frame size, compositor readback and restoration. |

The separate IPC build has a decoded-buffer probe on the factory sink pad.
The desktop owner exposes
`a90_owner_sidebar_policy` for the verified projection session, with
foreground and interruption inputs supplied by the HMI. The software fixture
exercises focus loss, interruption, profile changes and disconnect against
that owner. Startup provisioning, the HMI publisher and actual sink
behavior still need qualification. See the [fullscreen plan](A90_Fullscreen_Plan.md).

## Performance Pages work

Keep Performance Pages independent of the fullscreen path. Verify the A90
read-only source, identity, units and freshness for each signal before using
it. Connect verified signals to the existing decoders and implement native
pages. Show unavailable data when a source is invalid or stale. Use B66 as a
behavioral reference. Qualify these pages independently of Android Auto, and
retain the existing authorized installation and recovery gates for the
combined release.

The [Performance view](../tools/hmi/performance.html) implements the B66
Technical Dials readouts for engine oil pressure, turbo boost and engine torque
with an original layout. Its `a90PerformancePage.render(snapshot)` entry point
takes `oilPressurePsi`, `boostPressurePsi` (gauge pressure) and `engineTorqueNm`.
Each reading takes a numeric `value` and `remainingMs` from the validated
publisher. Missing or expired readings display **Unavailable**. Pass `null`
on disconnect or vehicle change. The existing candidate decoders cover oil
temperature, raw pressure and battery voltage. The FFC build stages the view
under **Car → Performance**, with the factory page manager handling entry and
Back. The view is unloaded when leaving the page. The bench build includes
the telemetry publisher. The live A90 acquisition source remains open.

The [2.0 GME decoder](../tools/native/a90_gme_performance.c) handles candidate
PCM oil pressure and absolute boost, PCM atmospheric pressure, and TCM
measured engine torque. Gauge boost uses fresh atmospheric and absolute
pressure samples. The decoder rejects older responses, wrong modules and
disconnected sessions. It still needs A90-side capture and ECU variant
verification. [Pinned ObdMetrics definitions](https://github.com/tzebrowski/ObdMetrics/blob/6fced6dcf3271fe3e22b1ae61eff3eda64b71b2f/src/main/resources/giulia_2.0_gme.json)

The stock 090.000.061 browser connects to `mm.giorgio.mycar.OilLevelInfo`
in `js/connection/mycar_api_manager.js`. Its request and data event carry
oil level. The extracted `hmi_mycar` exposes the matching oil-level
VMOST proxy. The surveyed A90 binaries and HTML5 interfaces did not yield
the three pressure and torque contracts. An A90-side vehicle-service trace
or a verified read-only diagnostic transport is needed to tie the decoder
to live measurements. The page shows unavailable values when the publisher
has no fresh readings.

The stock root filesystem's `demdbusserver` exposes diagnostics event
status calls on `org.autosar.diagnostics.ddbser.demfw`. Those calls report
diagnostic events. The surveyed service exposes no verified route for
reading the powertrain measurements used by Technical Dials.

To replay a read-only diagnostic trace offline, use one line per response
from a single session. Columns are monotonic milliseconds, `PCM` or `TCM`,
requested DID in hex, and the UDS payload in hex or `-` for a failed request.
Use a trace with matched requests and verified module identity.

```bash
make -C tools/native performance-replay
build/host/a90_gme_replay 1199 200 < trace.txt
```

The arguments specify the snapshot time and maximum sample age in
milliseconds. The JSON matches `a90PerformancePage.render(snapshot)` and
uses `null` for unavailable readings.

## B66 donor findings (2026-12-16)

B66 has now been extracted and compared. See [B66 donor-backed backport](B66_Backport.md).
The Gen3 implementation requires accepted-profile reconfiguration; CL16 must no longer
assume the advertised enum is the selected profile. The offline observation checker
qualifies the geometry sequence only. Native callback ABI, decoder reconfiguration,
HMI routing, and independent Performance Pages telemetry remain implementation gates.

A90 selection-probe milestone: native callback/vector ABI recovered;
[a read-only accepted-profile lookup and diagnostic generator](A90_Accepted_Profile_Probe.md)
now has instruction-level host emulation and real-original regression
checks. Stream reconfiguration and HMI notification are still pending.

A90 streaming milestone: [native capsfilter reconfiguration](A90_Stream_Reconfiguration.md)
is implemented as a separate ARM component. Host GStreamer tests and target-library
linking passed. Factory construction, ticket dispatch, producer/acknowledgement,
ILM and HMI integration remain unqualified. Do not enable dual advertisement yet.

Factory caps preservation increment: the native component now has an explicit
factory-facing attach API that retains the original 800x480 caps object and
restores it on fallback. Offline regression 47/47, exact-target ARM build
passed. Worker dispatch and producer acknowledgement remain pending; dual
advertisement stays disabled.

Factory worker bridge milestone: [offline streaming ELF integration](A90_Factory_Worker_Bridge.md) redirects five existing import slots to a companion
using the real factory queue and native stopped-state component. The host
fixture exercises completion/cancellation and normal-ticket pass-through;
63/63 offline tests and audited ARM build passed. The bcm_aap producer
and playback gate, target loader and target execution remain unqualified.
Dual advertisement and fullscreen HMI remain disabled.

AAP producer milestone: [accepted-profile acknowledgement gate](A90_AAP_Producer_Gate.md)
connects the real selected-vector callback to the worker and guards Play
and codec/frame data. Offline ARM build and 74/74 regression tests passed
(no failures or skips). Dual advertisement remains disabled pending target
loader, callback ordering and worker/producer qualification. ILM, HMI and
Performance Pages remain pending.

Protocol-path qualification: exact stock Start routing and patched callback
now execute through the compiled ARM companion in one offline integration
fixture, with controlled external runtime shims. Fixed repeated Start
for the already applied profile without weakening stopped-state enforcement
for actual profile changes. 79/79 tests passed, exact-target ARM build
passed. Real loader, target scheduling and decoding still require bench
qualification before advertisement is enabled.

Runtime dependency and loader qualification: the [A90 offline closure](A90_Runtime_Closure.md)
now resolves 52 providers, or 54 with the verified factory preloads. The
exact Stage 1 runtime passes QEMU ARM trace-only listing through its normal
PT_INTERP path; the direct invocation's mapping collision is documented
and remains a diagnostic failure. Full regression: 98/98, zero failures or
skips. Application execution, full relocation, service and plugin behavior,
real scheduling, decoding and display geometry remain bench gates. Dual
advertisement and deployment remain disabled.


Stage 1 runtime increment: [eager A90 relocation and isolated ARM lifecycle
qualification](A90_Runtime_Closure.md) passed for the exact loader, both base
and factory preload graphs, and the rebuilt companion. Fixed a worker
dispatch at the acknowledgement deadline; stock advertisement and normal
ticket cleanup remain unchanged. Full offline regression: 107/107.
Full service startup, hardware scheduling, decoder, display and
phone negotiation still require a recovery-capable factory bench. Do not
enable dual advertisement or deploy based on this evidence.

Isolated dual-registration experiment: the [ARM fixture](A90_Dual_Registration_Experiment.md)
executes actual stock registration and vector growth with a private
experimental hook and verifies accepted-index lookup for wide-first and
small-only offers. No production builder is changed. The hardware gate
above remains open; Stage 1 remains unchanged and dual advertisement
remains disabled. Full offline regression: 114/114, zero failures or skips.

Pixel-exact geometry increment: [isolated native ILM rectangle policy](A90_Pixel_Exact_Geometry.md)
requires acknowledged wide profile and independently confirmed uncropped
1280x720 input, then produces matching surface and layer extents of
1280x480. The A90 desktop-manager owner is absent from the checkpoint;
event routing, transaction semantics and actual surface contents remain
unverified. No production geometry or HMI edit is enabled.
Full offline regression: 120/120, zero failures, errors or skips.

Stage 2 isolated ILM transaction: the [A90 geometry controller](A90_Pixel_Exact_Geometry.md)
now snapshots, commits, verifies and restores the four AA rectangles and
rejects stale generation/selection events. Exact A90 desktop/ILM recovered
from the original extraction; ARM ABI build and 126 offline tests passed.
Real acknowledgement/content event delivery, compositor lifecycle and
readback, and the Stage 1 recovery-capable bench gate remain open. No
production adapter, dual advertisement or deployment is enabled.
