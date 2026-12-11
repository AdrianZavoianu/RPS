"""Version and integrity contract for the existing IMPORT_DATA document.

This module has no persistence or spreadsheet dependencies. Validation returns
the contract's refusal messages; import callers decide how to present them.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

SCHEMA_VERSION = "rps.result-package.v0"
LEGACY_WARNING = "Legacy package: no version or digest"

# Derived from result_config and import_database_json; see docs/RESULT_PACKAGE.md.
STORAGE_UNITS = {"length": "mm", "force": "kN", "acceleration": "g", "drift": "ratio"}
CONVENTIONS = {
    "story_sort_order": "0 is the top story, increasing downward",
    "directions": ["X", "Y"],
    "envelope": "abs is the largest magnitude over the case's steps; max and min keep their sign",
    "results_matrix_keys": "{case}_{X|Y}, values JSON-encoded strings",
}
DEFAULT_RIGHTS = {
    "statement": "Results produced by the user's own analysis; no third-party data redistributed."
}
REQUIRED_FIELDS = ("producer", "units", "conventions", "provenance", "rights", "digest")


def _integral_floats(value: Any) -> Any:
    """Normalize JSON numbers recursively without interpreting string payloads."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _integral_floats(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_integral_floats(item) for item in value]
    return value


def canonical_bytes(document: dict[str, Any]) -> bytes:
    """Return UTF-8 canonical bytes, excluding only the top-level digest key.

    Integral floats (including negative zero) become ints. Embedded JSON strings
    remain strings. Non-finite numbers raise ValueError, as required by v0.
    The input document is never modified.
    """
    payload = {key: value for key, value in document.items() if key != "digest"}
    return json.dumps(
        _integral_floats(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(document: dict[str, Any]) -> str:
    """Return the lowercase SHA-256 hex digest of the document's canonical bytes."""
    return hashlib.sha256(canonical_bytes(document)).hexdigest()


def is_legacy(document: dict[str, Any]) -> bool:
    """A missing schema_version alone selects the unchanged legacy import path."""
    return "schema_version" not in document


def validate(document: dict[str, Any]) -> list[str]:
    """Return refusals in version, required-field, unit, then digest order.

    Legacy documents always pass. An unsupported version stops v0-specific
    checks. This implements the import rules, not a general JSON Schema engine;
    producers can additionally validate against the published schema.
    """
    if is_legacy(document):
        return []
    if document["schema_version"] != SCHEMA_VERSION:
        return [f"Unsupported result package version: {document['schema_version']}"]

    errors = [f"v0 package missing {field}" for field in REQUIRED_FIELDS if field not in document]
    if "units" in document:
        units = document["units"]
        for quantity, expected in STORAGE_UNITS.items():
            value = units.get(quantity) if isinstance(units, dict) else units
            if value != expected:
                errors.append(
                    f"Unit {value} for {quantity} is not the storage unit {expected}; "
                    "convert before export"
                )
        if isinstance(units, dict):
            for quantity in sorted(units.keys() - STORAGE_UNITS.keys()):
                errors.append(
                    f"Unit {units[quantity]} for {quantity} is not the storage unit None; "
                    "convert before export"
                )

    if "digest" in document:
        try:
            matches = document["digest"] == digest(document)
        except (TypeError, ValueError):
            # Unrepresentable canonical bytes cannot have a verified digest.
            matches = False
        if not matches:
            errors.append("Package digest mismatch")
    return errors


def attach_v0_fields(document: dict[str, Any], producer: dict[str, str]) -> dict[str, Any]:
    """Return a separate v0 document, preserving every existing payload value.

    The caller supplies the producer, including its export timestamp. No clock
    or application configuration is read here, keeping the contract reproducible.
    """
    package = deepcopy(document)
    package.update(
        schema_version=SCHEMA_VERSION,
        producer=deepcopy(producer),
        units=STORAGE_UNITS.copy(),
        conventions=deepcopy(CONVENTIONS),
    )
    package.setdefault("provenance", {"run_manifest": None, "fidelity": None, "notes": ""})
    package.setdefault("rights", DEFAULT_RIGHTS.copy())
    package["digest"] = digest(package)
    return package
