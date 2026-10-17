"""Lengths, any unit to any: each unit's size in metres."""

METRES = {"m": 1.0, "cm": 0.01, "km": 1000.0}


def convert(value, source, target):
    """`value` in `source` units, in `target` units."""
    return value * METRES[source] / METRES[target]
