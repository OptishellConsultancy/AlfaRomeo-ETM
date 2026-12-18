"""Build the isolated A90 desktop companion from verified factory libraries."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile
from .build_a90_factory_bridge import LIBC_HASH, symbols, verify

ILM_HASH = "a0392903444e0546dbb6c726df2b07a0192afbe2aa4cb39b28c72ecdd494cad5"
EXPORTS = {"a90_owner_surface_open", "a90_owner_dispatch", "a90_owner_observe",
           "a90_owner_surface_close", "a90_owner_poll_fd", "a90_owner_selection_token"}
ILM_IMPORTS = {"ilm_getPropertiesOfSurface", "ilm_getPropertiesOfLayer",
               "ilm_surfaceSetSourceRectangle", "ilm_surfaceSetDestinationRectangle",
               "ilm_layerSetSourceRectangle", "ilm_layerSetDestinationRectangle",
               "ilm_commitChanges"}


def audit(output, ilm, libc, pthread=None):
    available = {name for path in (ilm, libc) + ((pthread,) if pthread else ())
                 for name, (index, _) in symbols(path).items() if index != "SHN_UNDEF"}
    syms = symbols(output)
    exports = {name for name, (index, bind) in syms.items()
               if index != "SHN_UNDEF" and bind == "STB_GLOBAL"}
    imports = {name for name, (index, _) in syms.items() if index == "SHN_UNDEF"}
    required = EXPORTS | ({"a90_desktop_notification_wait"} if pthread else set())
    if not required <= exports or not ILM_IMPORTS <= imports or imports - available:
        raise ValueError(f"unexpected desktop symbols: {sorted(imports - available)}")
    with output.open("rb") as f:
        elf = ELFFile(f)
        needed = {tag.needed for tag in elf.get_section_by_name(".dynamic").iter_tags("DT_NEEDED")}
        with ilm.open("rb") as original:
            soname = next(ELFFile(original).get_section_by_name(".dynamic").iter_tags("DT_SONAME")).soname
        if (elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or
                not elf["e_flags"] & 0x400 or needed != ({soname, "libc.so.6"} | ({"libpthread.so.0"} if pthread else set()))):
            raise ValueError("unexpected desktop ARM ABI or dependencies")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ilm", type=Path)
    p.add_argument("libc", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pthread", type=Path)
    p.add_argument("--pthread-sha256")
    a = p.parse_args()
    if bool(a.pthread) != bool(a.pthread_sha256):
        p.error("--pthread and --pthread-sha256 must be supplied together")
    if a.pthread:
        verify(a.pthread, a.pthread_sha256)
    verify(a.ilm, ILM_HASH)
    verify(a.libc, LIBC_HASH)
    if a.output.exists():
        p.error("output already exists")
    source = Path(__file__).resolve().parent
    driver = [sys.executable, "-m", "ziglang", "cc",
              "-target", "arm-linux-gnueabihf.2.23", "-mcpu=cortex_a9"]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            objects = []
            for name in ("a90_projection_desktop_owner.c", "a90_ilm_session.c",
                         "a90_ilm_geometry.c") + (("a90_desktop_receive_wait.c",) if a.pthread else ()):
                obj = str(Path(tmp) / (name + ".o"))
                subprocess.run(driver + ["-std=c11", "-O2", "-Wall", "-Wextra",
                               "-Werror", "-fPIC", "-c", str(source / name), "-o", obj],
                               check=True)
                objects.append(obj)
            subprocess.run(driver + ["-shared", "-nostdlib", "-Wl,--allow-shlib-undefined",
                           "-Wl,-soname,liba90_desktop_owner.so", "-o", str(a.output),
                           *objects, str(a.ilm.resolve()), str(a.libc.resolve())] +
                           ([str(a.pthread.resolve())] if a.pthread else []), check=True)
        audit(a.output, a.ilm, a.libc, a.pthread)
    except BaseException:
        a.output.unlink(missing_ok=True)
        raise
    print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output)


if __name__ == "__main__":
    main()
