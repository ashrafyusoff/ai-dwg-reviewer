"""Unit handling for the rule engine."""
from __future__ import annotations

_LENGTH_TO_MM = {
    "mm": 1.0,
    "millimeter": 1.0,
    "millimetre": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "inch": 25.4,
    "inches": 25.4,
    '"': 25.4,
    "um": 0.001,
    "µm": 0.001,
    "μm": 0.001,
    "micron": 0.001,
    "uin": 0.0000254,
    "µin": 0.0000254,
    "μin": 0.0000254,
}

_ANGLE = {"deg": 1.0, "°": 1.0, "degree": 1.0}


class UnitError(ValueError):
    pass


def normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    u = unit.strip().lower()
    aliases = {
        "millimeters": "mm",
        "millimetres": "mm",
        "inches": "inch",
        "in.": "inch",
        "microns": "um",
        "micrometer": "um",
        "micrometre": "um",
        "µm": "um",
        "μm": "um",
        "µin": "uin",
        "μin": "uin",
        "microinch": "uin",
        "degrees": "deg",
        "°": "deg",
    }
    return aliases.get(u, u)


def convert(value: float, from_unit: str | None, to_unit: str | None) -> float:
    """Convert between length (and roughness) units. Empty units are treated as identical."""
    f, t = normalize_unit(from_unit), normalize_unit(to_unit)
    if not f or not t or f == t:
        return value
    if f in _ANGLE and t in _ANGLE:
        return value
    if f in _LENGTH_TO_MM and t in _LENGTH_TO_MM:
        return value * _LENGTH_TO_MM[f] / _LENGTH_TO_MM[t]
    raise UnitError(f"Cannot convert from '{from_unit}' to '{to_unit}'")
