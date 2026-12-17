# A90 native streaming reconfiguration component

Target: 090.000.061. Offline only; this is a separate native component,
not an integrated firmware patch. Original inputs remain outside Git.

## Static evidence

The recovered A90 and B66 streaming libraries match the SHA-256 values
in [B66_Backport.md](B66_Backport.md). Addresses are ELF virtual addresses.

| Owner | Evidence |
|---|---|
| A90 worker | g_async_queue_pop at 0xab28; ticket type at +4; logging range check at 0xa280; dispatch at 0xa388–0xa398 accepts types 1–6. |
| A90 cleanup | Buffer at +8 is conditionally unrefed at 0xa558–0xa564; ticket deleted at 0xa568–0xa570. ARM ticket size is 16 bytes. |
| A90 caps | gst_caps_new_simple at 0xc3bc; H.264 byte-stream, alignment au, framerate 0/1, fixed width and height. |
| A90 pipeline | gst_element_link_filtered at 0xd9e8 inserts an implicit capsfilter between appsrc and parser; gst_element_link_many at 0xda00 connects the rest. No retained explicit filter handle or public reconfigure entry was found. |
| B66 producer | reconfigure at 0xca04 validates initialization and worker flags; stores active and coded dimensions at geometry +8/+12/+16/+20 at 0xcacc–0xcad8; allocates 16-byte ticket, sets type 7 at 0xcae8, clears +8/+12 and pushes at 0xcbc0. |
| B66 worker | dispatch 0xd5c8–0xd5f4; pipeline/initialization checks 0xd63c–0xd65c; gst_element_get_state at 0xe6fc, NULL-state gate at 0xe750/54; crop node manipulation 0xe814–0xe84c and property calls 0xeec8/0xeee8; overlay rectangle call 0xe88c. |

## Implementation

`tools/native/a90_stream_reconfigure.c` implements a real GStreamer
component using the verified target public C ABI. It explicitly owns a
capsfilter between appsrc and parser, initially 800x480, instead of
depending on an implicit filter. It rolls back failed attach links.

The new type-7 ticket stores the immutable accepted profile in the
existing 16-byte ARM ticket payload at +12; +8 must be null. This differs
intentionally from the B66 mutable shared geometry, so a queued request
cannot be overwritten by a subsequent request. The factory worker must
continue to own ticket disposal. Types 1–6 remain untouched.

Reconfiguration is permitted only when the pipeline is in NULL state
with no pending state change. Invalid profiles, stale (detached)
contexts and non-stopped pipelines are rejected. Repeating the selected
profile is idempotent. A profile transition changes the filter caps and
coded-size overlay rectangle (800x480 or 1280x720). The standard
GStreamer property spelling "stream-format" replaces the original
literal with a leading space. Initial overlay setup remains factory-owned.

Use the compositor as the only proposed crop owner. The stream must
present the entire coded 1280x720 buffer; ILM should crop to the active
1280x480 rectangle only when actual geometry supports that conclusion.
No decoder crop is added. This is a design choice, not proof of target
Wayland behavior. Reset clears borrowed handles before pipeline teardown.

## Verification

Host: GStreamer 1.26.2, GCC, Unicorn 2.1.4. Full regression: 44 tests passed, zero skips, with the recovered original inputs. Six new tests use actual
GStreamer elements appsrc, capsfilter, h264parse, fakesink and an
unconnected waylandsink overlay object. They exercise actual caps
property transitions both directions, repeated selection, invalid
tickets, READY-state refusal, failed link rollback, invalid overlay,
duplicate attach and reset/reconnect. No encoded frames are decoded and
no Wayland display is attached.

Build against the three exact A90 root-filesystem libraries (GStreamer
1.8.1 and GLib 2.46.2). The build script checks each SHA-256 before linking.

```sh
python -m pip install ziglang==0.15.2
python -m tools.native.build_a90_stream_reconfigure /path/to/a90/ev_fs/usr/lib /path/to/liba90_stream_reconfigure.so
readelf -h -d /path/to/liba90_stream_reconfigure.so
ETM_ORIGINAL_AAP=/path/to/bcm_aap ETM_ORIGINAL_LMC=/path/to/LayerManagerControl ETM_ORIGINAL_ILM=/path/to/ilmG25.conf python -m unittest discover -s tests -v
```

The checked ARM build succeeded: ELF32 ARM EABI5 hard-float, Cortex-A9;
direct NEEDED entries are libgstreamer-1.0.so.0, libgobject-2.0.so.0 and
libgstvideo-1.0.so.0. No direct libc dependency. Checked object SHA-256
`2f20d2d441d38e6bc872d74d8f58980fc6b599146778bc6a2aa40ef5ec6cd31f`.
The hash describes the observed build, not reproducibility across paths.

## Remaining integration

1. Integrate the component at the factory construction/link site and
   establish target loading/linkage. Preserve initialization failure
   handling and original cleanup. Bind the correct overlay instance.
2. Intercept type 7 before both existing range-limited dispatch paths,
   then use factory ticket cleanup. Reset and drain the old queue before
   a replacement pipeline can accept requests; the component alone does
   not distinguish generations of tickets on a newly attached context.
3. Connect the accepted-profile classifier at bcm_aap 0x160574 to the
   producer under factory serialization. Establish completion/error
   acknowledgement before starting playback or accepting the first
   frame. If the pipeline is not stopped, use the existing lifecycle or
   reject; do not force a state transition from this helper.
4. Only after those gates, add dual-profile advertisement, propagate
   confirmed applied mode to ILM/HMI, qualify geometry, and restore
   factory behavior on fallback/exit. Validate actual target decoding,
   surface geometry, focus, CarPlay, camera and notification priority.

No factory binary has been changed by this increment. No target loader,
decoder, actual display, HMI or vehicle verification has occurred.

## Factory caps ownership increment (2026-12-17)

The original filtered-link call at 0xd9e8 receives the factory-owned caps
from the pointer constructed at 0xc3bc. A new factory-facing entry point,
`a90_stream_attach_factory`, accepts that original caps object rather than
recreating it. It accepts only one H.264 structure with explicit 800x480
integer dimensions. It retains its own reference after successful linking;
startup and fallback use that exact caps object, including any factory
fields. Detached context reset releases the retained reference exactly once.
The existing synthetic-cap attach path uses the same implementation.

Verified on host with actual GStreamer 1.26.2: factory caps identity on
fallback after wide reconfiguration, preservation of additional fields,
rejection of incompatible geometry, caller reference release and repeated
reset. Full offline regression 47/47 passed, zero failures and zero skips.
All 36 checkpoint file hashes and the three target-library hashes matched.
ARM build against the exact recovered libraries passed (Zig 0.15.2,
ELF32 ARM hard-float); the three direct NEEDED entries remain unchanged.
Observed object SHA-256:
`9f39ce398d488094bf199077b01ba7f289db77c61237c3d21e92f18118a83ec7`.

The factory construction call has not yet been redirected. The new entry
point is still a standalone component, not a factory queue bridge. Queue
ownership, ticket acknowledgement, shutdown serialization, runtime loader,
negotiation, ILM and HMI gates remain open. No deployment.
