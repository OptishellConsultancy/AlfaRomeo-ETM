"""Capture the packaged A90 Technical Dials at 1280×480 in QtWebKit."""

import argparse
import json
from pathlib import Path
import tempfile

from PyQt5.QtCore import QEventLoop, QTimer, QUrl
from PyQt5.QtWebKitWidgets import QWebView
from PyQt5.QtWidgets import QApplication

from a90_obdgraphs import snapshot as obdgraphs_snapshot
from preview_a90_hmi import extract_hmi, read_assets


def capture(firmware, manifest, output, snapshot=None):
    app = QApplication([])
    view = QWebView()
    view.resize(1280, 480)
    with tempfile.TemporaryDirectory(prefix="a90-capture-") as temporary:
        directory = Path(temporary)
        image = directory / "hmi.ext4"
        digest = extract_hmi(firmware, manifest, image)
        read_assets(image, directory, ("performance.html", "performance.css", "performance.js"))
        loop = QEventLoop()
        loaded = []

        def finished(ok):
            loaded.append(ok)
            loop.quit()

        view.loadFinished.connect(finished)
        view.show()
        view.load(QUrl.fromLocalFile(str(directory / "performance.html")))
        QTimer.singleShot(10000, loop.quit)
        if not loaded:
            loop.exec_()
        frame = view.page().mainFrame()
        idle = frame.evaluateJavaScript("""
            typeof window.a90PerformancePage === 'object' &&
            getComputedStyle(document.body).backgroundColor !== 'rgba(0, 0, 0, 0)' &&
            ['oil-pressure', 'boost-pressure', 'engine-torque'].every(function (id) {
                return document.getElementById(id).textContent === 'Unavailable';
            })
        """)
        if loaded != [True] or idle is not True:
            raise ValueError("the packaged Performance page did not load in its idle state")
        if snapshot is not None:
            frame.evaluateJavaScript("window.a90PerformancePage.render(" + json.dumps(snapshot) + ")")
        app.processEvents()
        readings = frame.evaluateJavaScript("""
            ['oil-pressure', 'boost-pressure', 'engine-torque'].map(function (id) {
                return document.getElementById(id).textContent;
            })
        """)
        output.parent.mkdir(parents=True, exist_ok=True)
        image = view.grab()
        if image.width() != 1280 or image.height() != 480 or not image.save(str(output), "PNG"):
            raise ValueError(f"could not save 1280×480 PNG to {output}")
    print(f"{output}: 1280×480, compressed HMI SHA-256 {digest}")
    print(f"Oil pressure, boost, torque: {', '.join(readings)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--obdgraphs-log", type=Path, help="recorded 2.0 GME ObdGraphs trip export")
    parser.add_argument("--elapsed-ms", type=int, help="capture time since the first record in the trip")
    parser.add_argument("--max-age-ms", type=int, default=1000, help="freshness limit for trip records")
    args = parser.parse_args()
    if (args.obdgraphs_log is None) != (args.elapsed_ms is None):
        parser.error("--obdgraphs-log and --elapsed-ms must be provided together")
    try:
        sample = (obdgraphs_snapshot(args.obdgraphs_log, args.elapsed_ms, args.max_age_ms)
                  if args.obdgraphs_log else None)
        capture(args.firmware, args.manifest, args.output, sample)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Capture failed: {error}\n")
