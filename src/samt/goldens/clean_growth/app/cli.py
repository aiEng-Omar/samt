"""The command line: a number and two units, the number converted."""

import sys

from app import length, temperature


def main(argv):
    if len(argv) != 3:
        print("usage: NUMBER FROM TO, e.g. 3 km mi or 20 C F", file=sys.stderr)
        return 2
    number, source, target = argv
    try:
        value = float(number)
    except ValueError:
        print(f"not a number: {number}", file=sys.stderr)
        return 2
    for module, units in ((length, length.METRES), (temperature, temperature.UNITS)):
        if source in units and target in units:
            print(f"{module.convert(value, source, target):.10g}")
            return 0
    unknown = [unit for unit in (source, target) if unit not in length.METRES and unit not in temperature.UNITS]
    if unknown:
        print(f"unknown unit: {', '.join(unknown)}", file=sys.stderr)
    else:
        print(f"cannot convert {source} to {target}", file=sys.stderr)
    return 2
