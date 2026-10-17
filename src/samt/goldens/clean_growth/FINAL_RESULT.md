# FINAL_RESULT -- units

- The tool works offline: nothing it does leaves this machine
- A conversion is one call with no state: nothing is read or written between runs

## Phase 1 -- Length
- `app/length.py` defines `def convert`: a length between metres, centimetres, kilometres, inches, feet and miles, any to any

## Phase 2 -- Temperature
- `app/temperature.py` defines `def convert`: a temperature between Celsius, Fahrenheit and Kelvin, any to any

## Phase 3 -- Command line
- `app/cli.py` defines `def main`: a number and two units print the number converted, and an unknown unit is an error that names it
