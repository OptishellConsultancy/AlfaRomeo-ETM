"""Prepare an offline sidebar overlay for the stock A90 090.000.061 HTML5 tree."""

import argparse
import hashlib
from pathlib import Path


STOCK_INDEX_SHA256 = "56204dc4ce5d2d56d9ac6343069089b1d496999096cb97cc4faeaa9a6cf08685"
ASSETS = Path(__file__).resolve().parent
STYLESHEET = "css/projection/a90-sidebar.css"
SCRIPT = "js/hlf/projection/a90-sidebar.js"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_index", type=Path)
    parser.add_argument("output_dir", type=Path, help="directory for the offline overlay")
    args = parser.parse_args()

    index = args.stock_index.read_bytes()
    actual = hashlib.sha256(index).hexdigest()
    if actual != STOCK_INDEX_SHA256:
        parser.error(f"{args.stock_index}: expected stock SHA-256 {STOCK_INDEX_SHA256}, got {actual}")
    newline = b"\r\n" if b"\r\n" in index else b"\n"
    for closing, tag in (
        (b"</head>", f'<link rel="stylesheet" href="{STYLESHEET}">'),
        (b"</body>", f'<script src="{SCRIPT}"></script>'),
    ):
        if index.count(closing) != 1:
            parser.error(f"{args.stock_index}: expected one {closing.decode()} tag")
        index = index.replace(closing, b"    " + tag.encode("ascii") + newline + closing)

    files = (
        ("index.html", index),
        (STYLESHEET, (ASSETS / "a90-sidebar.css").read_bytes()),
        (SCRIPT, (ASSETS / "a90-sidebar.js").read_bytes()),
    )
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
