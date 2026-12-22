# Giorgio ETM — Fullscreen & Performance Edition

## Desktop previews

Captured in a desktop browser using HTML5 assets extracted from the A90
firmware candidate. The inputs shown here are simulated. [Run the preview](#desktop-preview)

**Performance Pages.** The packaged 1280×480 view with mock oil pressure, boost and torque.

![Packaged A90 Performance view showing mock readings of 49.3 psi oil pressure, 13.8 psi boost and 156 Nm torque](docs/images/a90-performance-desktop.png)

**Android Auto sidebar.** Factory fallback and the sidebar response to a mock fullscreen decision. A test pattern substitutes for phone video.

![Android Auto sidebar desktop preview comparing 800-pixel fallback with the mock 1280-pixel fullscreen decision](docs/images/a90-android-auto-sidebar-desktop.png)

Firmware development for the A90 infotainment unit in a 2018 Alfa Romeo Giulia with an 8.8-inch, 1280×480 display and rotary controller. The project targets native fullscreen Android Auto through the ETM’s own HMI and native Performance Pages backed by vehicle telemetry.

The factory baseline is `090.000.061`. [`090.128.001`](docs/Custom_Release.md) is the planned release identifier. Development is currently offline. Vehicle deployment and qualification are pending.

## What the build contains

The current builder packages the desktop-only `liba90_fullscreen.so.1`, a launcher for the factory desktop manager, the Android Auto sidebar assets, and a **Car → Performance** menu entry. The desktop companion excludes the streaming-worker imports owned by `bcm_aap`. The build reads back the HMI assets from the filesystem image before repacking.

## Offline development

- **Android Auto.** The GStreamer test crops a synthetic 1280×720 frame to 1280×480, exercises the 800×480 fallback, and verifies restoration of factory geometry on disconnect. The packaged overlay still needs the native fullscreen state publisher and factory decoded-frame callbacks. Phone projection on the A90 remains unverified. [Software projection test](tests/a90_software_image/a90_software_projection.c) · [A90 fullscreen plan](docs/A90_Fullscreen_Plan.md)
- **Performance Pages.** The packaged view shows **Unavailable** until a verified data source provides valid oil pressure, boost and torque. The Car menu route and Back were checked in a browser with the factory PageManager. A 2.0 GME decoder can replay diagnostic captures offline. Live acquisition and target validation are pending. [Source view](tools/hmi/performance.html) · [Performance Pages roadmap](docs/ROADMAP.md#performance-pages-work)

## Offline build

The FFC repack pipeline produces a development candidate and verifies its segment checksums and hashes. Vehicle installation via USB requires OEM-signed firmware. Use generated test keys for offline validation and keep stock firmware, build outputs and keys out of Git. [Offline workflow](docs/Offline_Build_And_Verification_Workflow.md) · [Deployment integrity](docs/A90_Deployment_Integrity_Analysis.md)

On Windows, open `build.bat` to launch the WSL build GUI. Select the stock firmware, its manifest and the companion library. Choose **Build** or **Build + Sign** for optional test signing.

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
