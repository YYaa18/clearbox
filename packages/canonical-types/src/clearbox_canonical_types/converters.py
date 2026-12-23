"""Bidirectional canonical <-> framework converter contracts and round-trip helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from clearbox_canonical_types.types import deserialize_canonical, serialize_canonical


class LossyConversionError(ValueError):
    """Raised when a canonical value cannot be represented losslessly."""


class CanonicalConverter(ABC):
    """Base contract for converting between canonical types and a plugin's native representation."""

    canonical_type: str

    @abstractmethod
    def to_native(self, value: Any) -> Any:
        """Convert a canonical JSON-safe value into the plugin's internal object."""

    @abstractmethod
    def from_native(self, value: Any) -> Any:
        """Convert the plugin's internal object back into a canonical JSON-safe value."""


class IdentityConverter(CanonicalConverter):
    """Pass-through canonical converter that validates schema on both boundaries."""

    def __init__(self, canonical_type: str) -> None:
        self.canonical_type = canonical_type

    def to_native(self, value: Any) -> Any:
        return deserialize_canonical(self.canonical_type, value)

    def from_native(self, value: Any) -> Any:
        return serialize_canonical(self.canonical_type, value)


def diff_canonical_values(expected: Any, actual: Any, path: str = "$") -> list[dict[str, Any]]:
    """Field-by-field strict diff distinguishing missing, null, bool, int, float, and order."""
    diffs: list[dict[str, Any]] = []
    if type(expected) is not type(actual):
        # Allow exact equality only when both are int vs int or float vs float (never bool == int).
        diffs.append(
            {"path": path, "expected": expected, "actual": actual, "reason": "type_mismatch"}
        )
        return diffs
    if isinstance(expected, dict):
        expected_keys = set(expected.keys())
        actual_keys = set(actual.keys())
        for missing in sorted(expected_keys - actual_keys):
            diffs.append(
                {
                    "path": f"{path}.{missing}",
                    "expected": expected[missing],
                    "actual": "<MISSING>",
                    "reason": "missing_key",
                }
            )
        for extra in sorted(actual_keys - expected_keys):
            diffs.append(
                {
                    "path": f"{path}.{extra}",
                    "expected": "<MISSING>",
                    "actual": actual[extra],
                    "reason": "extra_key",
                }
            )
        for key in sorted(expected_keys & actual_keys):
            diffs.extend(diff_canonical_values(expected[key], actual[key], f"{path}.{key}"))
        return diffs
    if isinstance(expected, list):
        if len(expected) != len(actual):
            diffs.append(
                {
                    "path": f"{path}.length",
                    "expected": len(expected),
                    "actual": len(actual),
                    "reason": "length_mismatch",
                }
            )
        for idx in range(min(len(expected), len(actual))):
            diffs.extend(diff_canonical_values(expected[idx], actual[idx], f"{path}[{idx}]"))
        return diffs
    if expected != actual:
        diffs.append(
            {"path": path, "expected": expected, "actual": actual, "reason": "value_mismatch"}
        )
    return diffs


def assert_canonical_roundtrip(converter: CanonicalConverter, sample: Any) -> Any:
    """Verify canonical -> native -> canonical produces zero field diffs."""
    expected = serialize_canonical(converter.canonical_type, sample)
    native = converter.to_native(expected)
    roundtripped = serialize_canonical(converter.canonical_type, converter.from_native(native))
    diffs = diff_canonical_values(expected, roundtripped)
    if diffs:
        raise LossyConversionError(f"Lossy round-trip for {converter.canonical_type}: {diffs}")
    return roundtripped
