import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.qualification import check_a90_loader as loader
from tools.qualification.audit_a90_runtime import digest


def executable(interpreter):
    """Minimal ELF32 ARM header with one PT_INTERP, never executed by tests."""
    ident = b"\x7fELF\x01\x01\x01" + bytes(9)
    text = interpreter.encode() + b"\0"
    header = struct.pack("<16sHHIIIIIHHHHHH", ident, 2, 40, 1, 0, 52, 0,
                         0x5000400, 52, 32, 1, 0, 0, 0)
    segment = struct.pack("<IIIIIIII", 3, 84, 0, 0, len(text), len(text), 4, 1)
    return header + segment + text


class LoaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.lib = self.root / "lib"
        self.lib.mkdir()
        (self.root / "bcm_aap").write_bytes(executable(loader.INTERPRETER))
        for name in (loader.LOADER, "libc.so.6"):
            (self.lib / name).write_bytes(name.encode())
        self.manifest = {
            "complete": True, "interpreter": loader.INTERPRETER,
            "aap": {"sha256": digest(self.root / "bcm_aap")},
            "dependencies": {path.name: {"sha256": digest(path)} for path in self.lib.iterdir()},
        }
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))
        self.output = self.root / "result.json"

    def listing(self):
        return f"{loader.INTERPRETER} (0x1234)\nlibc.so.6 => {self.lib}/libc.so.6 (0x5678)\n"

    def qualify(self, mode="pt-interp", preloads=()):
        loader.qualify("/usr/bin/qemu-arm", mode, self.root,
                       self.manifest, preloads, self.output)

    def test_default_cli_uses_verified_pt_interp_and_guest_only_environment(self):
        with patch.object(loader, "LOADER_SHA256", digest(self.lib / loader.LOADER)), \
                patch.object(loader.shutil, "which", return_value="/usr/bin/qemu-arm"), \
                patch.object(loader.subprocess, "run",
                             return_value=subprocess.CompletedProcess([], 0, self.listing(), "")) as run, \
                patch("sys.argv", ["check", str(self.root), "--output", str(self.output)]):
            loader.main()
        argv = run.call_args.args[0]
        self.assertIn("LD_TRACE_LOADED_OBJECTS=1", argv)
        self.assertIn(f"LD_LIBRARY_PATH={self.lib}", argv)
        self.assertNotIn("--list", argv)
        self.assertEqual(argv[-1], str(self.root / "bcm_aap"))
        self.assertEqual(run.call_args.kwargs["env"], {"PATH": os.defpath, "LC_ALL": "C"})
        self.assertTrue(json.loads(self.output.read_text())["passed"])

    def test_direct_mode_uses_explicit_loader_and_inhibited_cache(self):
        with patch.object(loader.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 0, self.listing(), "")) as run:
            self.qualify("direct")
        argv = run.call_args.args[0]
        self.assertEqual(argv[-6:], [str(self.lib / loader.LOADER), "--inhibit-cache",
                                    "--library-path", str(self.lib), "--list", str(self.root / "bcm_aap")])
        self.assertNotIn("LD_TRACE_LOADED_OBJECTS=1", argv)

    def test_invalid_loader_identity_or_elf_interpreter_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "exact A90"):
            loader.verify_interpreter(self.root, self.manifest)
        (self.root / "bcm_aap").write_bytes(executable("/lib/other.so"))
        with patch.object(loader, "LOADER_SHA256", digest(self.lib / loader.LOADER)):
            with self.assertRaisesRegex(ValueError, "unexpected bcm_aap"):
                loader.verify_interpreter(self.root, self.manifest)

    def test_missing_duplicate_unexpected_and_outside_provider_fail(self):
        good = self.listing()
        for bad in (good.splitlines()[1], good + good.splitlines()[0],
                    good.replace(str(self.lib), "/usr/lib"), good + "\nlibextra.so => not found",
                    good.replace("libc.so.6 (", "libother.so ("), ""):
            with self.subTest(listing=bad), self.assertRaises(ValueError):
                loader.validate_listing(bad, self.root, self.manifest["dependencies"])

    def test_loader_failures_are_recorded_and_not_retried(self):
        for code, stderr, output in (
                (-4, "Illegal instruction", ""), (0, "preload ignored", self.listing()),
                (0, "", "libc.so.6 => not found")):
            with self.subTest(code=code, stderr=stderr, output=output):
                with patch.object(loader.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], code, output, stderr)) as run:
                    with self.assertRaisesRegex(ValueError, "see"):
                        self.qualify()
                run.assert_called_once()
                result = json.loads(self.output.read_text())
                self.assertFalse(result["passed"])
                self.assertEqual((result["returncode"], result["stdout"], result["stderr"]),
                                 (code, output, stderr))
                self.output.unlink()

    def test_timeout_preserves_partial_output(self):
        error = subprocess.TimeoutExpired(["qemu-arm"], 30, output=b"partial", stderr=b"warning")
        with patch.object(loader.subprocess, "run", side_effect=error):
            with self.assertRaisesRegex(ValueError, "timed out"):
                self.qualify()
        result = json.loads(self.output.read_text())
        self.assertEqual((result["stdout"], result["stderr"]), ("partial", "warning"))
        self.assertFalse(result["passed"])

    def test_unexpected_and_symlinked_dependencies_rejected_before_launch(self):
        extra = self.lib / "libextra.so"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "differs from manifest"):
            loader.verify_stage(self.root)
        extra.unlink()
        (self.lib / "libc.so.6").rename(self.root / "outside")
        (self.lib / "libc.so.6").symlink_to(self.root / "outside")
        with self.assertRaisesRegex(ValueError, "byte verification"):
            loader.verify_stage(self.root)

    def make_overlay(self):
        overlay = self.root / "overlay"
        overlay.mkdir()
        providers = {}
        for name in loader.FACTORY_PRELOADS:
            path = overlay / name
            path.write_bytes(name.encode())
            providers[name] = {"sha256": digest(path), "needed": ["libc.so.6"]}
        (overlay / "manifest.json").write_text(json.dumps({
            "complete": True, "ordered_preloads": loader.FACTORY_PRELOADS,
            "providers": providers, "total_providers": 4,
        }))
        return overlay

    def test_factory_overlay_is_verified_and_staged_privately(self):
        overlay = self.make_overlay()

        def inspect_preload(path):
            from types import SimpleNamespace
            return SimpleNamespace(elf_type="ET_DYN", soname=path.name, needed=("libc.so.6",))

        with patch.object(loader, "inspect", side_effect=inspect_preload):
            with loader.stage_with_preloads(self.root, self.manifest, overlay) as (stage, verified, names):
                self.assertEqual(set(verified["dependencies"]), {loader.LOADER, "libc.so.6", *names})
                self.assertTrue(os.access(stage / "bcm_aap", os.X_OK))
                listing = "\n".join(f"{name} => {stage}/lib/{name} (0x1234)"
                                    for name in verified["dependencies"])
                with patch.object(loader.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], 0, listing, "")) as run:
                    loader.qualify("/usr/bin/qemu-arm", "pt-interp", stage, verified, names, self.output)
                self.assertIn("LD_PRELOAD=librtbal.so.1:libalsadltlogger.so", run.call_args.args[0])
        self.assertFalse(stage.exists())
        self.assertEqual({path.name for path in self.lib.iterdir()}, {loader.LOADER, "libc.so.6"})

    def test_tampered_preload_is_rejected(self):
        overlay = self.make_overlay()
        (overlay / loader.FACTORY_PRELOADS[0]).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "byte verification"):
            with loader.stage_with_preloads(self.root, self.manifest, overlay):
                self.fail("tampered preload accepted")
