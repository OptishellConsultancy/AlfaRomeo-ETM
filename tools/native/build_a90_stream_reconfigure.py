"""Build the original worker component against exact recovered Gen2 libraries.

Requires ziglang==0.15.2. Output is a separate offline ARM shared object;
it is not an integrated firmware patch and must not be installed on a vehicle.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys

LIBRARIES = {
    "libgstreamer-1.0.so.0.801.0": "c75ba3871ca083f5971344114b8195124a1b793afa1e5817df529e8bac36b13b",
    "libgobject-2.0.so.0.4600.2": "31b5f904a0566b5021d308c324e7fc73d118efae5b50f2a3d98f6d52fa61edda",
    "libgstvideo-1.0.so.0.801.0": "0a6ac7ed82c1b353588758be279308cc217d2f73cf4bba50f6f9d700fc6c629d",
}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("target_lib_directory", type=Path)
    p.add_argument("output", type=Path)
    a=p.parse_args()
    libraries=[]
    for name, expected in LIBRARIES.items():
        path=(a.target_lib_directory/name).resolve()
        actual=hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            p.error(f"A90 library SHA256 mismatch: {name}")
        libraries.append(str(path))
    if a.output.exists():
        p.error("output already exists")
    source=Path(__file__).with_name("a90_stream_reconfigure.c").resolve()
    subprocess.run([sys.executable,"-m","ziglang","cc","-target","arm-linux-gnueabihf.2.23",
        "-mcpu=cortex_a9","-std=c11","-O2","-Wall","-Wextra","-Werror",
        "-fPIC","-shared","-nostdlib","-Wl,--no-undefined","-Wl,--allow-shlib-undefined",
        "-Wl,-soname,liba90_stream_reconfigure.so","-o",str(a.output),
        str(source),*libraries],check=True)
    print(hashlib.sha256(a.output.read_bytes()).hexdigest(),a.output)


if __name__=="__main__":
    main()
