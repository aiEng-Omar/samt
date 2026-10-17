"""Temperatures, any unit to any, through Kelvin."""

UNITS = ("C", "F", "K")


def to_kelvin(value, unit):
    if unit == "C":
        return value + 273.15
    if unit == "F":
        return (value - 32) * 5 / 9 + 273.15
    if unit == "K":
        return value
    raise KeyError(unit)


def convert(value, source, target):
    """`value` in `source` units, in `target` units."""
    kelvin = to_kelvin(value, source)
    if target == "C":
        return kelvin - 273.15
    if target == "F":
        return (kelvin - 273.15) * 9 / 5 + 32
    if target == "K":
        return kelvin
    raise KeyError(target)
