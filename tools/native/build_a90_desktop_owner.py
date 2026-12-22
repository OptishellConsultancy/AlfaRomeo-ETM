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
PTHREAD_HASH = "2a8e68e51d84f578ba1040410ce5b61836fd3eeeea8224964f608310c996c855"
LOADER_HASH = "679136f35a8bb3202782e77b6a9b478d638b10cd250c591a48c32a4833bfbfa4"
DL_HASH = "47e7fd34ee06a6a0f66d8425c08c90bcabb74ed0b104a70772e0b5e4d36feec5"
EVENT_HASH = "80cd27f7ab6537c357f323cc724310ad5d6b154c2784ecb8bca40c1c6546dc02"
DESKTOP_HASH = "781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74"
EVENT_IMPORTS = {"_ZN19C_HMI_BaseTransport12GetEHMessageEmm",
                 "_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm"}
EXPORTS = {"a90_owner_surface_open", "a90_owner_dispatch", "a90_owner_observe_frame",
           "a90_owner_surface_close", "a90_owner_poll_fd", "a90_owner_selection_token",
           "a90_owner_sidebar_policy"}
ILM_IMPORTS = {"ilm_getPropertiesOfSurface", "ilm_getPropertiesOfLayer",
               "ilm_surfaceSetSourceRectangle", "ilm_surfaceSetDestinationRectangle",
               "ilm_layerSetSourceRectangle", "ilm_layerSetDestinationRectangle",
               "ilm_commitChanges"}


def audit(output, ilm, libc, pthread=None, event=None, loader=None, desktop_hash=DESKTOP_HASH):
    available = {name for path in (ilm, libc) + ((pthread,) if pthread else ()) + ((event,) if event else ())
                 for name, (index, _) in symbols(path).items() if index != "SHN_UNDEF"}
    if event:
        dl = libc.parent / "libdl.so.2"
        verify(dl, DL_HASH)
        available.update(name for name, (index, _) in symbols(dl).items() if index != "SHN_UNDEF")
    if loader:
        verify(loader, LOADER_HASH)
        if symbols(loader).get("__tls_get_addr", ("SHN_UNDEF", None))[0] == "SHN_UNDEF":
            raise ValueError("loader does not export TLS resolver")
        available.add("__tls_get_addr")
    syms = symbols(output)
    exports = {name for name, (index, bind) in syms.items()
               if index != "SHN_UNDEF" and bind == "STB_GLOBAL"}
    imports = {name for name, (index, _) in syms.items() if index == "SHN_UNDEF"}
    required = EXPORTS | ({"a90_desktop_notification_wait"} if pthread else set())
    if event:
        required |= {"a90_desktop_receive", "a90_desktop_scoped_take",
                     "a90_desktop_caller_take", "a90_desktop_companion_accepted"}
        data = output.read_bytes()
        if data.count(desktop_hash.encode()) != 1 or data.count(EVENT_HASH.encode()) != 1:
            raise ValueError("companion does not embed the expected executable guard")
        if not EVENT_IMPORTS <= exports or EVENT_IMPORTS & imports or "dlsym" not in imports:
            raise ValueError("missing event-handler interposition exports")
    if not required <= exports or not ILM_IMPORTS <= imports or imports - available:
        raise ValueError(f"unexpected desktop symbols: {sorted(imports - available)}")
    with output.open("rb") as f:
        elf = ELFFile(f)
        needed = {tag.needed for tag in elf.get_section_by_name(".dynamic").iter_tags("DT_NEEDED")}
        with ilm.open("rb") as original:
            soname = next(ELFFile(original).get_section_by_name(".dynamic").iter_tags("DT_SONAME")).soname
        if (elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or
                not elf["e_flags"] & 0x400 or needed != ({soname, "libc.so.6"} | ({"libpthread.so.0"} if pthread else set()) | ({"libhmi_event_handler.so.25", "libdl.so.2"} if event else set()))):
            raise ValueError(f"unexpected desktop ARM ABI or dependencies: machine={elf['e_machine']}, class={elf.elfclass}, flags={elf['e_flags']:#x}, needed={sorted(needed)}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ilm", type=Path)
    p.add_argument("libc", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pthread", type=Path)
    p.add_argument("--event", type=Path)
    p.add_argument("--accept-test-executable", metavar="SHA256",
                   help="test only: accept this executable instead of the factory desktop")
    a = p.parse_args()
    loader = None
    desktop_hash = DESKTOP_HASH
    if a.accept_test_executable:
        desktop_hash = a.accept_test_executable.lower()
        if not a.event or len(desktop_hash) != 64 or set(desktop_hash) - set("0123456789abcdef") \
                or desktop_hash == DESKTOP_HASH or "test" not in a.output.name:
            p.error("--accept-test-executable needs --event, a non-factory SHA256 and 'test' in the output name")
    if a.event:
        loader = a.libc.parent / "ld-linux-armhf.so.3"
        verify(loader, LOADER_HASH)
        if not a.pthread:
            p.error("--event requires --pthread")
        verify(a.event, EVENT_HASH)
        verify(a.libc.parent / "libdl.so.2", DL_HASH)
    if a.pthread:
        verify(a.pthread, PTHREAD_HASH)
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
                         "a90_ilm_geometry.c", "a90_frame_margin.c") + (("a90_desktop_receive_wait.c",) if a.pthread else ()) + (("a90_desktop_receive_adapter.c", "a90_sha256.c") if a.event else ()):
                obj = str(Path(tmp) / (name + ".o"))
                subprocess.run(driver + ["-std=c11", "-O2", "-Wall", "-Wextra",
                               "-Werror", "-fPIC"] + (["-DA90_INTERPOSE", f'-DA90_DESKTOP_SHA256="{desktop_hash}"'] if a.event else []) + ["-c", str(source / name), "-o", obj],
                               check=True)
                objects.append(obj)
            event_link = Path(tmp) / "libhmi_event_handler.so"
            if a.event:
                event_link.symlink_to(a.event.resolve())
            subprocess.run(driver + ["-shared", "-nostdlib", "-Wl,--no-as-needed", "-Wl,--allow-shlib-undefined",
                           "-Wl,-soname,liba90_desktop_owner.so", "-o", str(a.output),
                           *objects, str(a.ilm.resolve()), str(a.libc.resolve())] +
                           ([str(a.pthread.resolve())] if a.pthread else []) + ([str(event_link), str((a.libc.parent / "libdl.so.2").resolve())] if a.event else []), check=True)
        audit(a.output, a.ilm, a.libc, a.pthread, a.event, loader, desktop_hash)
    except BaseException:
        a.output.unlink(missing_ok=True)
        raise
    print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output)


if __name__ == "__main__":
    main()
