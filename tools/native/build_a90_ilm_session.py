"""Build the isolated A90 ILM session DSO against the verified target ABI."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile

ILM_HASH = "a0392903444e0546dbb6c726df2b07a0192afbe2aa4cb39b28c72ecdd494cad5"
ILM_SONAME = "libilmControl.so.1.9.1"
ILM_IMPORTS = {
    "ilm_getPropertiesOfSurface", "ilm_getPropertiesOfLayer", "ilm_commitChanges",
    "ilm_surfaceSetSourceRectangle", "ilm_surfaceSetDestinationRectangle",
    "ilm_layerSetSourceRectangle", "ilm_layerSetDestinationRectangle",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ilm_control", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    control = args.ilm_control.resolve(strict=True)
    if hashlib.sha256(control.read_bytes()).hexdigest() != ILM_HASH:
        parser.error(f"A90 libilmControl SHA-256 mismatch: {control}")
    source = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as temporary:
        built = Path(temporary) / "liba90_ilm_session.so"
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target",
                        "arm-linux-gnueabihf.2.23", "-mcpu=cortex_a9",
                        "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-fPIC", "-shared", "-nostdlib", "-Wl,--no-undefined",
                        "-Wl,--allow-shlib-undefined", "-Wl,-soname,liba90_ilm_session.so",
                        str(source / "a90_ilm_geometry.c"), str(source / "a90_ilm_session.c"),
                        str(control), "-o", str(built)], check=True)
        with built.open("rb") as stream:
            elf = ELFFile(stream)
            dynamic = elf.get_section_by_name(".dynamic")
            needed = {tag.needed for tag in dynamic.iter_tags("DT_NEEDED")}
            imports = {symbol.name for symbol in elf.get_section_by_name(".dynsym").iter_symbols()
                       if symbol.name and symbol["st_shndx"] == "SHN_UNDEF"}
            if (elf.elfclass != 32 or elf["e_machine"] != "EM_ARM"
                    or elf["e_flags"] & 0xff000400 != 0x05000400
                    or needed != {ILM_SONAME} or imports != ILM_IMPORTS):
                raise ValueError(f"unexpected ILM session ABI: needed={needed}, imports={imports}")
        data = built.read_bytes()
        with args.output.open("xb") as output:
            output.write(data)
        print(hashlib.sha256(data).hexdigest(), args.output)


if __name__ == "__main__":
    main()
