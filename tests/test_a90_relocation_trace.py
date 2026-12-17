import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools.native.build_a90_factory_bridge import FACTORY_FUNCTIONS, FACTORY_GLOBALS
from tools.patching import build_a90_aap_gate as aap
from tools.patching import build_a90_factory_bridge as stream
from tools.qualification import check_a90_loader as loader
from tools.qualification.a90_relocation_trace import validate_trace


class EagerRelocationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.aap = self.root / "bcm_aap"
        self.bridge = self.root / "lib" / aap.COMPANION
        self.stream = self.root / "lib/libh264streaming.so.0.1"
        self.dependencies = {name: {"sha256": "fixture"} for name in
                             (loader.LOADER, self.stream.name, self.bridge.name)}
        self.lines = [
            *(f"12: relocation processing: {module}" for module in (self.bridge, self.stream, self.aap)),
            f"12: checking for version `GLIBC_2.4' in file {loader.INTERPRETER} [0] required by file {self.aap} [0]",
            *(self.binding(self.aap, self.bridge, name) for name in aap.HOOKS.values()),
            *(self.binding(self.stream, self.bridge, name) for name in stream.HOOKS.values()),
            *(self.binding(self.bridge, self.stream, name) for name in FACTORY_GLOBALS | FACTORY_FUNCTIONS),
        ]
        patcher = patch("tools.qualification.a90_relocation_trace.inspect", side_effect=self.inspect)
        patcher.start()
        self.addCleanup(patcher.stop)

    def inspect(self, path):
        return SimpleNamespace(requires=((loader.LOADER, "GLIBC_2.4"),) if path == self.aap else ())

    @staticmethod
    def binding(consumer, provider, name):
        return f"12: binding file {consumer} [0] to {provider} [0]: normal symbol `{name}'"

    def validate(self, lines):
        return validate_trace("\n".join(lines), self.root, self.dependencies, loader.INTERPRETER)

    def test_requires_every_eager_pass_and_version_check(self):
        result = self.validate(self.lines)
        self.assertEqual(len(result["relocated_objects"]), 3)
        self.assertEqual(result["version_checks"], 1)
        for lines in (self.lines[1:], self.lines[:3] + self.lines[4:]):
            with self.assertRaises(ValueError):
                self.validate(lines)

    def test_rejects_lazy_trace_and_loader_diagnostics(self):
        for diagnostic in ("12: undefined symbol: wrong", "relocation error",
                           f"12: relocation processing: {self.aap} (lazy)",
                           f"12: calling init: {self.bridge}"):
            with self.subTest(diagnostic=diagnostic), self.assertRaises(ValueError):
                self.validate([*self.lines, diagnostic])

    def test_rejects_wrong_bridge_provider_and_unverified_object_paths(self):
        binding = self.binding(self.aap, self.bridge, "a90_aap_push")
        wrong = self.binding(self.aap, self.stream, "a90_aap_push")
        with self.assertRaisesRegex(ValueError, "bridge binding mismatch"):
            self.validate([wrong if line == binding else line for line in self.lines])
        with self.assertRaisesRegex(ValueError, "out-of-stage"):
            self.validate([*self.lines, self.binding(self.aap, "/usr/lib/libc.so.6", "memcpy")])

    def test_cli_runner_configures_trace_only_eager_processing_and_saves_evidence(self):
        listing = "\n".join(f"{name} => {self.root}/lib/{name} (0x1234)"
                            for name in self.dependencies)
        output = self.root / "result.json"
        result = subprocess.CompletedProcess([], 0, listing, "\n".join(self.lines))
        with patch.object(loader.subprocess, "run", return_value=result) as run:
            loader.qualify("qemu-arm", "pt-interp", self.root, {"dependencies": self.dependencies},
                           (), output, relocate=True)
        args = run.call_args.args[0]
        self.assertTrue({"LD_WARN=1", "LD_BIND_NOW=1", "LD_TRACE_LOADED_OBJECTS=1",
                         "LD_DEBUG=reloc:versions:bindings"} <= set(args))
        report = json.loads(output.read_text())
        self.assertTrue(report["passed"])
        self.assertEqual(report["relocation"]["symbol_bindings"], 17)
        self.assertEqual(report["stderr"], result.stderr)

    def test_eager_diagnostics_fail_even_when_loader_exits_zero(self):
        listing = "\n".join(f"{name} => {self.root}/lib/{name} (0x1234)"
                            for name in self.dependencies)
        output = self.root / "result.json"
        result = subprocess.CompletedProcess([], 0, listing, "12: mapping failed")
        with patch.object(loader.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(ValueError, "mapping failed"):
                loader.qualify("qemu-arm", "pt-interp", self.root, {"dependencies": self.dependencies},
                               (), output, relocate=True)
        report = json.loads(output.read_text())
        self.assertFalse(report["passed"])
        self.assertEqual(report["returncode"], 0)
