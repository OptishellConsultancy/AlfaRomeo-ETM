# Giorgio ETM — Fullscreen & Performance Edition

**Fullscreen Android Auto**

![Android Auto navigation and media across the full 1280×480 view, with the Alfa Romeo sidebar hidden.](docs/images/a90-android-auto-fullscreen-preview.png)

*Layout reference at the A90’s 1280×480 aspect ratio, cropped from Google’s widescreen demo. The intended result fills the panel with phone projection and hides the Alfa Romeo sidebar. [Google’s widescreen demo](https://blog.google/products-and-platforms/platforms/android/new-ways-to-stay-connected-and-entertained-in-your-car/)*

**Technical Dials**

![Packaged Technical Dials at 1280×480 showing oil pressure, turbo boost, and engine torque with example readings.](docs/images/a90-technical-dials-preview.png)

*The page from `CUSTOM.bin`, rendered with the stock A90 QtWebKit engine in WSL. Example values show all three dials in their populated state. [Recorded-data capture and verification](docs/A90_Feature_Completion.md#recorded-vehicle-data-capture)*

Firmware development for the A90 infotainment unit in a 2018 Alfa Romeo Giulia with an 8.8-inch, 1280×480 display and rotary controller. The project targets native fullscreen Android Auto through the ETM’s own HMI and native Performance Pages backed by vehicle telemetry.

The factory baseline is `090.000.061`. [`090.128.001`](docs/Custom_Release.md) is the planned release identifier. Development is currently offline. Vehicle deployment and qualification are pending.

OEM signing is required for installation. The build, compositor tests, and UI rendering can be verified offline. A head-unit session with a phone and a verified live telemetry source are still needed to qualify both features on the vehicle.

## What the build contains

The current builder packages the desktop-only `liba90_fullscreen.so.1`, a launcher for the factory desktop manager, the Android Auto sidebar assets, and a **Car → Performance** menu entry. The desktop companion excludes the streaming-worker imports owned by `bcm_aap`. The build reads back the HMI assets from the filesystem image before repacking.

## Offline development

- **Android Auto.** The projection bench build opens a local worker connection and checks desktop readiness before advertising wide. The desktop owner checks the acknowledged profile, decoded margins, and ILM surface size before applying the 1280×480 crop, then publishes the confirmed state to the sidebar. Offline tests cover reconnect, 800×480 fallback, geometry restoration, and QtWebKit sidebar behavior. Actual phone and head unit display behavior still need A90 qualification. [Software projection test](tests/a90_software_image/a90_software_projection.c) · [A90 feature completion plan](docs/A90_Feature_Completion.md)
- **Performance Pages.** The bench build includes the Technical Dials view and a publisher that accepts correlated 2.0 GME diagnostic responses. The page shows **Unavailable** for readings without a valid, fresh sample. A verified A90 acquisition source and live comparison against vehicle readings are pending. [Source view](tools/hmi/performance.html) · [Performance Pages plan](docs/A90_Feature_Completion.md#gen-3-technical-dials-on-a90)

## Offline build

The FFC repack pipeline produces a development candidate and verifies its segment checksums and hashes. Vehicle installation via USB requires OEM-signed firmware. Use generated test keys for offline validation and keep stock firmware, build outputs and keys out of Git. [Offline workflow](docs/Offline_Build_And_Verification_Workflow.md) · [Deployment integrity](docs/A90_Deployment_Integrity_Analysis.md)

On Windows, open `build.bat` to launch the WSL build GUI. Select the stock firmware, its manifest and the companion library. Choose **Build** or **Build + Sign** for optional test signing.

Supply the extracted A90 runtime root in **A90 runtime root (optional projection bench)** to include the Android Auto worker in both application partitions. This candidate is for offline qualification. [Build instructions and feature completion plan](docs/A90_Feature_Completion.md)

From the repository root in WSL or Linux:

```bash
make -C tools/native
make -C tools/packaging build STOCK_BIN=/path/to/stock.bin \
  MANIFEST=/path/to/ETM_FFC.xml COMPANION="$PWD/build/arm/liba90_fullscreen.so.1"
make -C tools/packaging verify
```

The companion build uses GNU Make and an ARMv7-A hard-float cross-compiler (`arm-linux-gnueabihf-gcc`). Packaging uses Python 3 with `lxml`, `e2fsprogs`, `gzip` and `openssl`.

## Desktop preview

Generate a standalone browser preview from a freshly built candidate in WSL or Linux:

```bash
python3 tools/verification/preview_a90_hmi.py out/CUSTOM.bin out/CUSTOM_FFC.xml
```

Open `build/a90-desktop-preview.html` in a desktop browser. The tool checks the
HMI payload against the manifest and extracts the packaged HTML5 assets. The
preview lets you feed and pause mock Performance readings, switch projection
sizes and exercise the Android Auto sidebar during interruptions. It uses a
test pattern for phone video and runs without the native ETM services.

To render the packaged view in WSL or Linux with PyQt5 QtWebKit installed:

```bash
QT_QPA_PLATFORM=offscreen python3 tools/verification/capture_a90_performance.py \
  out/CUSTOM.bin out/CUSTOM_FFC.xml build/a90-technical-dials-idle.png
```

Add `--obdgraphs-log trip.log --elapsed-ms 414289` to render a snapshot from a compatible trip export. The [recorded-data capture procedure](docs/A90_Feature_Completion.md#recorded-vehicle-data-capture) uses the stock ARM QtWebKit libraries.

### Open the stock A90 renderer in a desktop window

On WSLg or Linux with a Wayland session, use `qemu-arm`, the ARM cross-compiler,
`ziglang`, and Qt 5 development headers. Give the launcher the extracted stock
root filesystem, the `system` directory from the stock application partition
`swfl_0000225e`, and the Qt header directory containing `QtWidgets`.

```bash
bash tools/verification/run_a90_hmi_qemu.sh out/CUSTOM.bin out/CUSTOM_FFC.xml \
  /path/to/ev_fs /path/to/extracted/system /path/to/qt5-headers
```

The launcher checks the packaged HMI against the manifest and opens Technical
Dials at 1280×480 using the stock ARM QtWebKit 5.6.2 libraries. An optional
sixth argument takes a `snapshot.json` from the recorded-data workflow. Close
the window to exit. The launcher emulates the rendering process. A full ETM
boot, factory services, and phone projection are outside this desktop run.

## Verification

Run the Python test suite and the GStreamer software projection fixture from the repository root:

```bash
python3 -m unittest discover -s tests -v
node tests/test_a90_performance_page.js
node tests/test_a90_sidebar_hmi.js
docker build -f tests/a90_software_image/Dockerfile -t a90-software-projection .
docker run --rm a90-software-projection
```

The fixture should report a 1280×480 crop, an 800×480 fallback and restoration of factory geometry on disconnect. Check for GStreamer plugin setup errors if the fixture fails before rendering. [Software fixture](tests/a90_software_image/a90_software_projection.c)

## Repository guide

| Path | Contents |
| --- | --- |
| [`tools/native/`](tools/native) | ARM companion, projection geometry and telemetry decoding |
| [`tools/packaging/`](tools/packaging) and [`tools/extraction/`](tools/extraction) | Offline FFC builder, container tooling and test signing |
| [`tools/patching/`](tools/patching) | Version-specific patch generators |
| [`tools/qualification/`](tools/qualification) and [`tests/`](tests) | Offline checks and regression fixtures |
| [`docs/`](docs/README.md) | Engineering notes, roadmap and verification evidence |

See the [engineering charter](AGENTS.md) for firmware handling and recovery requirements.
