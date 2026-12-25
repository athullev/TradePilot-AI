"""
Immutable profile manifests and rulebook consistency (spec B1 version discipline).

The shipped ``rulebook_1.1.0-proposed.json`` is a consistency aid: its
strings are data, never executed. Earlier versions are kept unchanged and
digest-checked for historical reproducibility (``RULEBOOK_HISTORY``). ``verify_rulebook`` compares the typed
registries with it and returns every discrepancy; configuration load fails
on an unknown predicate, unsupported version or a cycle.
"""

from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

RULEBOOK_VERSION = "1.1.0-proposed"
RULEBOOK_PATH = Path(__file__).with_name("rulebook_1.1.0-proposed.json")
RULEBOOK_SHA256 = "ecf79c04d13a8721fef70e2ebfcbe55090605f77f1d6ee6927ec74b27a048d34"
SUPPORTED_VERSIONS = (RULEBOOK_VERSION,)
# Immutable earlier rulebooks: (file, reviewed digest). Never edited; snapshots that recorded
# them stay reproducible against their own digest.
RULEBOOK_HISTORY = {
    "1.0.0-proposed": (Path(__file__).with_name("rulebook_1.0.0-proposed.json"),
                       "fd09f92d5d48ebc6935d00fc9808d0045bb0b6ec1a8d5ca00351ddc4eb236e23"),
    RULEBOOK_VERSION: (RULEBOOK_PATH, RULEBOOK_SHA256),
}


class ConfigurationError(ValueError):
    pass


def _digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def profile_manifest(name: str) -> Dict[str, Any]:
    from .patterns import classic, modern
    from .patterns.predicates import ALL_PREDICATES, GATE_CLASSES

    module = {"CLASSIC_PROFILE": classic, "MODERN_PROFILE": modern}[name]
    if module.VERSION not in SUPPORTED_VERSIONS:
        raise ConfigurationError(f"Unsupported profile version {module.VERSION}.")
    templates = []
    for t in module.REGISTRY.values():
        for gate in t.tests:
            if gate not in ALL_PREDICATES:
                raise ConfigurationError(f"Unknown predicate {gate} in {t.id}.")
        templates.append(t.descriptor())
    return {"profile": name, "version": module.VERSION, "templates": templates,
            "predicates": {g: GATE_CLASSES[g] for g in sorted(module.PREDICATES)}}


@functools.lru_cache(maxsize=1)
def manifest_digests() -> Dict[str, str]:
    out = {name: _digest(profile_manifest(name)) for name in ("CLASSIC_PROFILE", "MODERN_PROFILE")}
    out["COMPARISON_PROFILE"] = _digest({"coordinator_only": True, "runs": ["CLASSIC_PROFILE", "MODERN_PROFILE"],
                                         "merge": False, "version": RULEBOOK_VERSION})
    out["rulebook_sha256"] = rulebook_sha256()
    return out


def rulebook_sha256() -> str:
    return hashlib.sha256(RULEBOOK_PATH.read_bytes()).hexdigest()


def load_rulebook(version: str = RULEBOOK_VERSION) -> Dict[str, Any]:
    if version not in RULEBOOK_HISTORY:
        raise ConfigurationError(f"Unknown rulebook version {version}.")
    path, _ = RULEBOOK_HISTORY[version]
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != version:
        raise ConfigurationError(f"Unsupported rulebook version {data.get('schema_version')}.")
    return data


def verify_rulebook() -> List[str]:
    """Discrepancies between the typed registries and the rulebook (empty list = consistent)."""
    from .patterns import classic, modern
    from .patterns.predicates import ALL_PREDICATES, GATE_CLASSES

    problems: List[str] = []
    if rulebook_sha256() != RULEBOOK_SHA256:
        problems.append("Rulebook file digest differs from the reviewed copy.")
    for version, (path, digest) in RULEBOOK_HISTORY.items():
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"Historical rulebook {version} is missing or was modified.")
    data = load_rulebook()
    for gate_id, gate in data["gates"].items():
        if gate_id not in ALL_PREDICATES:
            problems.append(f"Gate {gate_id} has no typed predicate.")
        elif GATE_CLASSES[gate_id] != gate["classification"]:
            problems.append(f"Gate {gate_id} class {GATE_CLASSES[gate_id]} != rulebook {gate['classification']}.")
    for gate_id in ALL_PREDICATES:
        if gate_id not in data["gates"]:
            problems.append(f"Predicate {gate_id} is not in the rulebook.")
    for pid, pattern in data["patterns"].items():
        registry = classic.REGISTRY if pid.startswith("C") else modern.REGISTRY
        t = registry.get(pid)
        if t is None:
            problems.append(f"Pattern {pid} missing from its registry.")
            continue
        if list(t.tests) != pattern["tests"]:
            problems.append(f"{pid} tests {list(t.tests)} != {pattern['tests']}.")
        if list(t.labels) != pattern["labels"]:
            problems.append(f"{pid} labels differ.")
        if list(t.children) != pattern["children"]:
            problems.append(f"{pid} children differ.")
        if t.pages != pattern["pages"]:
            problems.append(f"{pid} pages {t.pages} != {pattern['pages']}.")
    profiles = data["profiles"]
    if sorted(profiles["CLASSIC_PROFILE"]["templates"]) != sorted(classic.REGISTRY):
        problems.append("Classic template set differs from the rulebook.")
    named_modern = sorted(k for k, t in modern.REGISTRY.items() if t.top_level)
    if sorted(profiles["MODERN_PROFILE"]["templates"]) != named_modern:
        problems.append("Modern named template set differs from the rulebook.")
    if profiles["MODERN_PROFILE"].get("promote_reference_only_bases") is not False:
        problems.append("Rulebook allows promoting reference-only bases.")
    for base, tests in profiles["MODERN_PROFILE"].get("local_base_tests", {}).items():
        t = modern.REGISTRY.get(base)
        if t is None or t.top_level:
            problems.append(f"Local base {base} missing or promoted to top level.")
        elif list(t.tests) != tests:
            problems.append(f"Local base {base} tests {list(t.tests)} != {tests}.")
    return problems
