"""Prepare an offline sidebar overlay for the stock A90 090.000.061 HTML5 tree."""

import argparse
import hashlib
from pathlib import Path


STOCK_INDEX_SHA256 = "56204dc4ce5d2d56d9ac6343069089b1d496999096cb97cc4faeaa9a6cf08685"
ASSETS = Path(__file__).resolve().parent
STYLESHEET = "css/projection/a90-sidebar.css"
SCRIPT = "js/hlf/projection/a90-sidebar.js"
RUNTIME_FEED = "js/hlf/projection/a90-sidebar-feed.js"
PERFORMANCE_MENU_CSS = "css/apps/a90-performance-menu.css"
PERFORMANCE_MENU_JS = "js/hlf/apps/a90-performance-menu.js"
PERFORMANCE_DIR = "html/apps/performance"


def insert_before(index, anchor, fragment, newline):
    if index.count(anchor) != 1:
        raise ValueError(f"expected one insertion point for {anchor[:60]!r}")
    return index.replace(anchor, fragment.replace(b"\n", newline) + newline + anchor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_index", type=Path)
    parser.add_argument("output_dir", type=Path, help="directory for the offline overlay")
    parser.add_argument("--with-performance", action="store_true",
                        help="include the Performance view and its Car menu entry")
    parser.add_argument("--with-runtime-sidebar", action="store_true",
                        help="connect the sidebar to the local desktop status publisher")
    args = parser.parse_args()

    index = args.stock_index.read_bytes()
    actual = hashlib.sha256(index).hexdigest()
    if actual != STOCK_INDEX_SHA256:
        parser.error(f"{args.stock_index}: expected stock SHA-256 {STOCK_INDEX_SHA256}, got {actual}")
    newline = b"\r\n" if b"\r\n" in index else b"\n"
    styles = [STYLESHEET]
    scripts = [SCRIPT]
    assets = [(STYLESHEET, "a90-sidebar.css"), (SCRIPT, "a90-sidebar.js")]
    if args.with_runtime_sidebar:
        scripts.append(RUNTIME_FEED)
        assets.append((RUNTIME_FEED, "a90-sidebar-feed.js"))
    if args.with_performance:
        styles.append(PERFORMANCE_MENU_CSS)
        scripts.append(PERFORMANCE_MENU_JS)
        assets += [(PERFORMANCE_MENU_CSS, "a90-performance-menu.css"),
                   (PERFORMANCE_MENU_JS, "a90-performance-menu.js")]
        assets += [(f"{PERFORMANCE_DIR}/{name}", name)
                   for name in ("performance.html", "performance.css", "performance.js")]
        eco_section = b'\t\t\t\t\t<section id="ecoDrive"></section>'
        menu_end = newline.join((b"\t\t\t\t\t\t</ul>", b"\t\t\t\t\t</div>", eco_section))
        try:
            index = insert_before(index, menu_end, b'''\t\t\t\t\t\t\t<li id="appA90Performance" class="appMenuElem" moveTo="a90PerformancePage" evs="a90PerformanceSelected">
                                <div class="a90PerformanceMenuIcon" aria-hidden="true">Nm</div>
                            </li>''', newline)
            index = insert_before(index, eco_section, f'''                    <div id="a90PerformancePage" class="emptyTemplate" parent="appsMain" title="Performance" prev="">
                        <iframe id="a90PerformanceFrame" data-src="{PERFORMANCE_DIR}/performance.html" title="Performance" tabindex="-1"></iframe>
                    </div>'''.encode("ascii"), newline)
        except ValueError as error:
            parser.error(f"{args.stock_index}: {error}")

    try:
        for path in styles:
            index = insert_before(index, b"</head>",
                                  f'    <link rel="stylesheet" href="{path}">'.encode("ascii"), newline)
        for path in scripts:
            index = insert_before(index, b"</body>",
                                  f'    <script src="{path}"></script>'.encode("ascii"), newline)
    except ValueError as error:
        parser.error(f"{args.stock_index}: {error}")

    files = [("index.html", index)] + [(path, (ASSETS / name).read_bytes())
                                      for path, name in assets]
    for path, contents in files:
        destination = args.output_dir / path
        if destination.exists() and destination.read_bytes() != contents:
            parser.error(f"{destination}: existing file differs from the staged overlay")
    for path, contents in files:
        destination = args.output_dir / path
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(contents)
        print(destination)


if __name__ == "__main__":
    main()
