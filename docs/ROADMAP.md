# Qualification roadmap

Historical CL02–CL13 reports are archived in this directory. Static findings are not target runtime evidence.

- CL14: trace active GStreamer sink selection, buffer dimensions and overlay geometry.
- CL15: qualify a single crop owner (compositor source rectangle or raw video crop); verify no double cropping or scaling.
- CL16: define version-specific offline implementation and regression tests. Candidate wide configuration: 1280×720 coded frame, 1280×480 visible region, 120 pixels top and bottom. Retain 800×480 mode.
- Verify phone negotiation, decoder performance, layer visibility, focus, rotary input, CarPlay, camera and notifications.
- Resolve supported installation and recovery procedures and signed firmware/application integrity requirements before any deployment.

No target execution or deployment has been verified. CL14–CL15 detailed evidence is not yet archived.
