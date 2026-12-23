# A90 fullscreen Android Auto and Technical Dials

The target is one A90 090.000.061 build for the 8.8-inch Giulia display.
It must fill the display with native Android Auto and show live oil
pressure, boost, and torque in an A90 Technical Dials page informed by
the Gen 3 B66 screen.

## Order of work

The original `build/a90-gui-projection-bench` package is the baseline for
loader and packaging comparisons. The combined candidate is built under
`build/a90-telemetry-bench`.

| Work item | Change | Evidence required to close it |
|---|---|---|
| **1. Projection session startup** | Reproduce the existing reset closing the connection. Use the existing endpoint helpers to attach a fresh worker connection to each A90 projection session and surface lifetime. | A regression calls the factory Start and Stop hooks twice and confirms that the second session reaches playback. A stale frame or completion from the first session cannot affect the second. |
| **2. Stock fallback and sidebar** | Advertise wide only when the worker and desktop are ready. Keep the small profile usable without a desktop connection. Publish confirmed crop state to the browser. | With the desktop absent, the phone sees the stock offer. After an interrupted wide session, verify the actual recovery path and geometry readback. The sidebar follows crop confirmation, focus, and interruption. |
| **3. B66 reference and A90 telemetry source** | Start alongside item 1. Record the Gen 3 dial behavior and trace the vehicle service behind each gauge. Check for an equivalent A90 service or an authorized read-only diagnostic path. | One source record per gauge with the exact ECU variant, units, freshness, and a real response or signal observation. If an internal path is missing, resolve the adapter decision before committing to a source. |
| **4. Technical Dials view and live publisher** | Build the three-dial A90 view using the B66 reference. Bind the verified signals to the existing decoder, then publish snapshots through the factory browser bridge. | Recorded real responses replay through the production decoder and page. Each dial handles unavailable and stale data independently. Re-entering the page uses a fresh snapshot. |
| **5. Combined build and acceptance** | Build through the Python GUI's shared packaging backend. Extract the worker, desktop, browser, and telemetry entry points from the result and run the integration regressions. | Record the FFC hash, readback, test results, and real A90 acceptance on that same build. Track OEM signing separately. |

The projection bench build now provisions the worker and desktop connection.
The desktop owner listens when the packaging wrapper enables the feature
and the stock desktop identity check passes. The wide registration hook
checks connectivity first. The worker reconnects after the factory reset.
The ARM fixture verifies automatic reconnection, stale notice rejection,
and the stock playback path when the listener is down. The fixture uses
emulated factory services, so target startup and decoder behavior still need
qualification. The bench build connects the sidebar to the desktop's confirmed
crop state. WSL QtWebKit tests cover marker creation, removal, expiry, and
camera interruption.

The B66 reference trace now identifies the donor vehicle function IDs
for the three gauges and the oil-pressure status inputs. The A90 dial
view is packaged with verified donor boost and torque scale markings.
The bench build carries a native snapshot publisher and the page reads its
snapshots while visible. The next telemetry task is verifying an A90 source
for the three signals and connecting it to the publisher.
[B66 evidence](B66_Backport.md#performance-pages)

## Build and inspect the offline candidate

Open `build.bat` on Windows. In the Python GUI, select the stock firmware,
stock manifest, and `build/arm/liba90_fullscreen.so.1`. Supply the extracted
A90 root filesystem directory containing `lib` and `usr/lib` in
**A90 runtime root (optional projection bench)**. Select a new output
directory and click **Build**. Build the companion first with
`make -C tools/native` in WSL. The projection bench path uses the
repository's existing `pyelftools` and `ziglang` build environment.

The GUI and Make call the same backend. The projection bench includes the
dual-profile executable, streaming library, and worker bridge in both
A90 application partitions. It also includes the HMI companion, sidebar
subscriber, Performance page, and telemetry publisher. The worker builder checks its imports
against exact A90 libraries. The packager reads back each installed file
and checks the ext4 image before repacking. The result is an offline
candidate. Its remaining target checks and telemetry acquisition work are tracked below.

```bash
make -C tools/native
make -C tools/packaging build STOCK_BIN=/path/to/stock.bin \
  MANIFEST=/path/to/ETM_FFC.xml COMPANION="$PWD/build/arm/liba90_fullscreen.so.1" \
  A90_RUNTIME_ROOT=/path/to/a90/ev_fs OUT_DIR="$PWD/build/a90-gui-projection-bench"
make -C tools/packaging verify OUT_DIR="$PWD/build/a90-gui-projection-bench"
```

## Android Auto runtime

1. The ARM integration fixture drives the patched factory session hooks
   against emulated services, including Start, Stop, and reconnect. It
   checks that a stale notice cannot change geometry and that the stock
   profile remains usable with no desktop listener. It uses `A90_IPC_LIBC`
   set to the exact target `libc.so.6`, beside `libpthread.so.0`.
   Repeat the sequence on the unit and observe the phone's actual selection,
   decoded frame, and desktop geometry.
2. The bench launcher enables a local Linux abstract endpoint in the
   guarded desktop companion. The stock AAP service runs as `media` and
   the desktop as `hmi`. Both check kernel peer credentials and pin the
   peer PID for the connection. The desktop assigns a fresh surface
   lifetime per connection and receives on its existing ILM owner thread.
3. Wire admission and teardown to the factory Android Auto lifecycle. Make
   the wide offer conditional on both display detection and runtime
   readiness before the phone selects a profile. Keep the 800×480 path
   usable when the desktop connection is absent. If the connection drops
   during wide playback, restore the factory geometry and use a fresh
   selection before resuming. Test whether the phone returns to the small
   offer through the normal Start sequence. Preserve factory focus and
   visibility events.
4. The ILM owner publishes a timestamp in
   `/var/volatile/tmp/a90-projection-status/wide` while the confirmed crop
   belongs to the current connection and selection. The browser reads this
   short-lived marker and applies it through
   `a90ProjectionSidebar.apply(epoch, policy, remainingMs)`. Existing
   focus, camera, and popup checks take precedence. Only the optional
   projection bench installs the reader. Verify the packaged path on A90
   hardware with a real phone.

## Gen 3 Technical Dials on A90

1. Use the B66 filesystem and event references to identify the exact
   Technical Dials page and its three source signals. Record the menu
   entry, gauge order, units, scales, precision, and missing-data behavior.
   The A90 view already has three dials and preserves the existing
   factory menu and Back routing. The donor handler trace confirms engine
   oil pressure and its validity inputs, along with boost and torque.
   Verify the internal A90 unit conversions and oil-pressure scale before
   adding an oil pointer.
2. Trace the matching vehicle-service interfaces in the A90 build. If a
   signal requires read-only diagnostics, identify the transport and
   supported ECU variants before enabling requests. The existing 2.0 GME
   decoder consumes correlated diagnostic responses and handles unit
   conversion and expiry. Confirm each reading against independent
   instrumentation. Decide on any outside adapter only after checking the
   interfaces available on this A90.
3. Attach the verified source to `/mnt/hmi/bin/a90_gme_telemetry --publish
   /var/volatile/tmp/a90-projection-status MAXIMUM_AGE_MS`, running as `hmi`.
   Send one `MONOTONIC_MS PCM|TCM DID_HEX UDS_HEX|-` record per correlated
   response or per-signal read failure. Use the ETM's monotonic clock at
   receipt. Close the stream on disconnect and start a new publisher on
   reconnect. The publisher decodes and atomically replaces a snapshot in
   the HMI status directory. The QtWebKit page subtracts the snapshot's age
   from each reading's remaining lifetime and stops polling on page exit.
   The build ships the publisher without starting it. Confirm the contract
   with real responses, source interruption, and re-entry after expiry.

## Acceptance

The combined bench package has SHA-256
`3ab777845af776eeb55b5c21537ae5425493d1b66cdc9d6f3858a8e669dc44e8`.
The FFC verification passed for all 82 segments and 21 blocks. The Python
suite passed 172 tests, and both Node HMI suites passed. QEMU ran the packaged
ARM telemetry publisher against the factory A90 libraries. A desktop
QtWebKit fixture exercised the packaged menu and dial view with its status
file, covering all three readings, expiry, page exit and re-entry, and EOF.
That integration test used fixture responses. The README uses example values
to show the populated page. The recorded-data capture below uses measured
torque from a public vehicle log.

Run the host and ARM suites against the artifact produced by the backend.
Record which behaviors were exercised in software and which were observed
on A90 hardware. An authorized A90 bench or vehicle with a real phone and
live vehicle electronics must pass full-width projection, fallback,
reconnect, all three live gauges, and factory rotary, audio, CarPlay,
camera, and notification checks on the same build. Save the two README
captures from that run and record its build hash.

## Recorded vehicle data capture

[The recorded-data capture](images/a90-technical-dials-recorded-torque.png) shows **486 Nm** at 414,289 ms from the first sample in a
public My Giulia recording of a tuned 2.0 GME. The log contains 2,649 measured
torque samples. It contains a manifold intake pressure channel and lacks
the measured boost pressure, atmospheric pressure, and oil pressure channels
used by this build. [Forum post with the original export](https://forum.alfaholicy.org/en/posts/2385994/) · [Pinned signal definitions](https://github.com/tzebrowski/ObdMetrics/blob/6fced6dcf3271fe3e22b1ae61eff3eda64b71b2f/src/main/resources/giulia_2.0_gme.json)

The export SHA-256 is `86171c61c3384e0ab6b41b90435ccbbc9576f05198f89c924fc8126a6454e24e`.
The capture uses `performance.html`, `performance.css`, and `performance.js`
extracted from the manifest-verified `CUSTOM.bin`. Its compressed HMI segment
SHA-256 is `c57dc32b1428261e74a47b501229d4e1a09b99e757dbb136e69e88e9be13e22b`.
The stock A90 ARM QtWebKit 5.6.2 library SHA-256 is
`088a2d4c2f822453997cb1e2344ce04bfb66e462ef2a3659700dc114b9838bf0`.
QEMU runs the Qt libraries and the capture helper on WSL with the stock
font files. The recording enters through the page's display API. This
checks the rendered gauge and needle against recorded data. Live telemetry
acquisition and raw diagnostic response validation require their own capture.

To prepare the same snapshot and verify the HMI assets in WSL:

```bash
python3 -m tools.verification.a90_obdgraphs trip.log 414289 1000 > snapshot.json
python3 - "$PWD/build/a90-telemetry-bench" <<'PY'
from pathlib import Path
import sys
from tools.verification.preview_a90_hmi import extract_hmi, read_assets

package = Path(sys.argv[1])
page = package / 'qt-capture'
page.mkdir(exist_ok=True)
image = page / 'hmi.ext4'
print(extract_hmi(package / 'CUSTOM.bin', package / 'CUSTOM_FFC.xml', image))
read_assets(image, page, ('performance.html', 'performance.css', 'performance.js'))
PY
```

The ARM helper is [`capture_a90_stock_qt.cpp`](../tools/verification/capture_a90_stock_qt.cpp).
Use Qt 5 development headers to compile it and link against the A90 libraries
with GNU ARM `ld`. Stock application partition `swfl_0000225e` supplies
`/system/qt5`. Run with `QT_QPA_PLATFORM=offscreen`, `QT_PLUGIN_PATH` pointing
to its `plugins` directory, and `QT_QPA_FONTDIR` pointing to `lib/fonts`.
Pass the extracted HTML path, output PNG path, and `snapshot.json`. The
expected output is `Qt 5.6.2 | Unavailable, Unavailable, 486` and a 1280×480
PNG. The [idle capture](images/a90-technical-dials-idle.png) shows the
disconnected state in desktop QtWebKit.
