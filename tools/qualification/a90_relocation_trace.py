"""Validate glibc 2.23 ldd -r style evidence from the exact A90 interpreter."""
import re

from tools.native.build_a90_factory_bridge import FACTORY_FUNCTIONS, FACTORY_GLOBALS
from tools.patching import build_a90_aap_gate as aap
from tools.patching import build_a90_factory_bridge as stream
from tools.qualification.audit_a90_runtime import inspect


VERSION = re.compile(r"checking for version `([^']+)' in file (.+) \[0\] required by file (.+) \[0\]")
BINDING = re.compile(r"binding file (.+) \[0\] to (.+) \[0\]: (?:normal|protected) symbol `([^']+)'(?: \[[^\]]+\])?")
RELOCATION = "relocation processing: "


def validate_trace(stderr, root, dependencies, interpreter):
    """Reject warnings, lazy passes, missing version checks and unexpected providers."""
    executable = root / "bcm_aap"
    files = {str(root / "lib" / name): name for name in dependencies}
    loader_name = interpreter.rsplit("/", 1)[-1]
    files.update({str(executable): executable.name, interpreter: loader_name})
    relocations, versions, bindings = set(), set(), set()

    def module(path):
        if path not in files:
            raise ValueError(f"relocation trace names an out-of-stage object: {path}")
        return files[path]

    for raw in stderr.splitlines():
        if not raw.strip():
            continue
        line = re.fullmatch(r"\s*\d+:\s*(.*)", raw)
        if not line:
            raise ValueError(f"unexpected loader diagnostic: {raw.strip()}")
        message = line[1].strip()
        if not message:
            continue
        match = VERSION.fullmatch(message)
        if match:
            version, provider, consumer = match.groups()
            versions.add((module(consumer), module(provider), version))
            continue
        match = BINDING.fullmatch(message)
        if match:
            consumer, provider, symbol = match.groups()
            bindings.add((module(consumer), module(provider), symbol))
            continue
        if message.startswith(RELOCATION):
            relocations.add(module(message[len(RELOCATION):]))
            continue
        raise ValueError(f"unexpected loader diagnostic: {message}")

    objects = {name: root / "lib" / name for name in dependencies}
    objects[executable.name] = executable
    # Trace mode emits a relocation pass for every object except the already
    # self-relocated interpreter. Version checks still include that provider.
    expected = objects.keys() - {loader_name}
    if relocations != expected:
        raise ValueError(f"unexpected eager relocation set: missing={sorted(expected - relocations)}, "
                         f"extra={sorted(relocations - expected)}")

    expected_versions = {(name, provider, version)
                         for name, path in objects.items()
                         for provider, version in inspect(path).requires}
    if versions != expected_versions:
        raise ValueError(f"version-check mismatch: missing={sorted(expected_versions - versions)}, "
                         f"extra={sorted(versions - expected_versions)}")

    streaming = "libh264streaming.so.0.1"
    companion = aap.COMPANION
    expected_bindings = {
        *((executable.name, companion, symbol) for symbol in aap.HOOKS.values()),
        *((streaming, companion, symbol) for symbol in stream.HOOKS.values()),
        *((companion, streaming, symbol) for symbol in FACTORY_GLOBALS | FACTORY_FUNCTIONS),
    }
    bridge_imports = {(consumer, symbol) for consumer, _, symbol in expected_bindings}
    actual_bridge = {(consumer, provider, symbol) for consumer, provider, symbol in bindings
                     if (consumer, symbol) in bridge_imports}
    if expected_bindings != actual_bridge:
        raise ValueError(f"bridge binding mismatch: missing={sorted(expected_bindings - actual_bridge)}, "
                         f"extra={sorted(actual_bridge - expected_bindings)}")
    return {"relocated_objects": sorted(relocations), "version_checks": len(versions),
            "symbol_bindings": len(bindings), "bridge_bindings": sorted(expected_bindings)}
