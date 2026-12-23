# B66 donor-backed A90 backport

Scope: offline Android Auto and Performance Pages investigation. B66 is a Gen3 reference, not a replacement firmware for the Gen2 A90 platform. The observations below are from the earlier extraction/disassembly; the extracted files were subsequently recovered and hash-verified for native component work.

## Static donor evidence

| Component | A90 SHA-256 | B66 SHA-256 |
|---|---|---|
| bcm_aap | c467bc7a0e5c2cfde23ea2b9e302ce79cf5606f5f9f188a61888f588af7ecc59 | e55a130c849f38279be724be012b2b8f47a6c66e87530acbdab2ab51c16d9f9a |
| libh264streaming.so.0.1 | a1edeb511d25e474125998753b480d286c7f6997aa9057ecf8a264f140017815 | ad76bfb6f2d93b5090a46379bbde7aa9e76c4864972498a966fe9017ec739105 |

B66 root UBI SHA-256: 125abacab16d6f25d1213468c41e2f959c15f0392845ef4d7ba3da6f062fe562.
ELF virtual addresses (not file offsets):

- B66 GetScreenResolution at 0x141a90 queries FRAMEBUFFER or /dev/fb0 using FBIOGET_VSCREENINFO. The video sink Init at 0x165f04 checks 1280x480, offers enum 2 (1280x720, margin 0/240, density 174) at 0x1663bc, then enum 1 (800x480, margin 0/0, density 160) at 0x1661ac. Small display offers enum 1 only. Both use frame rate enum 2.
- B66 starts streaming with 800x480 at 0x14af80. The accepted-profile callback at 0x16516c looks up the profile index, subtracts margins at 0x165250/54 and invokes h264StreamingReconfigure at 0x165268 with active width, active height, coded width, coded height. It then sends a video-size event at 0x165338. A90 callback at 0x160574 is trace-only (40 bytes), and A90 has one profile registration at 0x160d58.
- B66 streaming reconfigure entry 0xca04 stores dimensions and queues reconfiguration. Crop support exists in that library; A90 lacks its reconfigure interface. A90 also has a separate GStreamer videocrop plugin. Do not combine stream and compositor cropping. Donor imports h264StreamingConnectToTouch, h264StreamingReconfigure and two implFBLog overloads missing from the surveyed A90 inventory. A SONAME match does not establish ABI compatibility.
- B66 hmi_bl_mdprojection onVideoSizeEvent at 0xd7b14 leads to Send_VideoSize at 0x188ecc. Desktop manager calls setLayerResolution at 0x3b3cc; ILM handler at 0x41b50 applies source and destination rectangles and emits LayerSizeUpdated. B66 fullscreen CSS hides androidautoRightPlaceholder. A90 has no equivalent video-size event established and uses HMI ABI 25 instead of 30.

The historical A90 binary candidate is **not** a negotiated-mode implementation. Its single wide advertisement and decoder initialization use the requested enum, not the accepted index. Its compositor hook uses surface dimensions as a proxy for content. Do not add a second advertisement to that candidate until acceptance handling exists; otherwise fallback may use incorrect coded dimensions. Do not hide the sidebar on framebuffer size alone.

## Offline qualification tool

Run `python -m tools.qualification.check_aap_session observations.json`.
The input is an ordered JSON array of normalized observations from independent capture points (or explicitly synthetic test data). No collector or target instrumentation is implemented. A pass establishes consistency of the supplied observations only, not authenticity or runtime validation.

| Event | Fields |
|---|---|
| start | panel: [width,height] or null if detection failed |
| offer | profiles: array of [enum,coded width,coded height,total horizontal margin,total vertical margin] in advertised index order |
| accept | index: actual accepted zero-based index, mapped from the protocol callback |
| decoder | coded: [w,h], active: [w,h], observed after reconfiguration; initial factory startup is not this event |
| frame | sps: [w,h], dimensions established from the encoded frame, before projection margin crop |
| geometry | stream_crop and compositor_crop: independent booleans; buffer: [w,h]; source and destination: [x,y,w,h] |
| hmi | sidebar_hidden: true only for actual wide suppression (false means factory behavior, including small display) |
| end | sidebar_restored: true if factory HMI restored |

The wide profile requires one crop owner: either 1280x720 presented buffer and (0,120,1280,480) compositor source, or already-cropped 1280x480 and zero compositor offset. Destination is 1280x480 in both. Fallback is 800x480 without scaling or forced sidebar suppression. Confirm complete acceptance/decoder/frame/geometry/HMI sequence again on reselection; sessions must end and restore factory HMI before reconnect.

A single valid input is not the qualification matrix. Capture wide acceptance, wide fallback, small panel, failed detection, reselection both directions and reconnect; additionally qualify rotary/focus, audio, CarPlay, camera, notifications, and startup latency on a bench. The checker does not verify any of those additional behaviors.

## Performance Pages

The recovered B66 `fs225f/data/HTML5/html/performance/performance.html`
(SHA-256 `31c21d11647353d76ce5e50709446c2b8c240768d96b5ce2430710d054cae06e`)
contains the Technical Gauges panel with oil, boost, and torque in that
order. The oil element uses the `per_OilLevel` localization key, while
the native handler reads engine oil pressure.

In the matching B66 `hmi_mycar` (SHA-256
`69db46eeae060c853587ed06c61080553e33f2825767fa6bd28ff97748b5847b`),
`onEngineOilPressure_update` at `0xaba4c` reads
`CPxyVehicle::CEngineOilPressure`, `COilPressureSts`, and
`COilPressureFailSts`. The boost handler at `0xabf34` reads
`CBoostPressureIndication`. The torque handler at `0xad17c` reads
`CEngineTorque`. The surveyed A90 `hmi_mycar` exports oil level and
lacks these pressure and torque proxies. This identifies the Gen 3
signals to trace through the vehicle service. Their availability,
units, and values on the receiving A90 still need evidence.

The B66 `CPxyVehicle::init()` registers these read-only vehicle proxy
functions. The IDs come from the arguments to `initProxyData` for the
object offsets identified in the constructor.

| Signal | Object offset | Function ID | Registration call |
|---|---:|---:|---:|
| Measured engine torque | `0x24f4` | `0x3de` | `0xd8020` |
| Engine oil pressure | `0x2674` | `0x3e1` | `0xd805c` |
| Oil pressure fault | `0x27f4` | `0x3e4` | `0xd8098` |
| Oil pressure status | `0x2874` | `0x3e5` | `0xd80ac` |
| Boost pressure indication | `0x2b74` | `0x3eb` | `0xd8124` |

The stock A90 vehicle-proxy initializers in MyCar, Phone, Miscellaneous,
Navigation, Settings, Video, and EcoDrive each register 49 functions.
None of those tables contains the five B66 IDs above. This is static
evidence about the clients. The signals available from the vehicle service
at runtime still need verification. The B66 HTML sets 0–30 psi for boost and 0–600 Nm for torque,
with L/H endpoints for oil pressure. The A90 view uses those reference
markings with its own dial styling. The oil readout remains numeric
pending a verified oil-pressure scale.

B66 contains native performance pages and hmi_mycar handlers for boost (0xabf34), engine torque (0xad17c), torque vector (0xad80c), torque split (0xad8c8), gearbox temperature (0xadb38), water temperature (0xac558), consumption history (0xac7a8). A90 localization entries exist but the performance HTML/JS and corresponding surveyed telemetry proxy symbols do not. A90 hmi_mycar depends on HMI core ABI 25; B66 depends on core/event-handler ABI 30. Do not transplant the executable or fabricate telemetry. Next investigate the vmost interface IDs and available read-only vehicle-service contracts on A90 before developing an independent UI.

## Next native implementation gate

Recover hash-verified binaries, establish A90 callback argument ABI and profile-index semantics from the library call sites, then implement the accepted-profile path (including a verified reconfiguration mechanism) before ILM and HMI integration. Keep the existing generators unchanged until those facts are known. No supported installation or recovery procedure established.

Historical run: 26 host tests pass, 5 original-binary tests skipped because the extracted originals are absent. Seven new tests exercise synthetic observations. Earlier donor disassembly is recorded above, not rerun in this workspace.
