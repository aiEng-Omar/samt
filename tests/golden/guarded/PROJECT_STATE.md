# PROJECT_STATE -- notes

## Current phase
Phase 2

## Done
- notes/store.py -- save() writes notes as JSON

## Structure notes
A package, one JSON file for storage. The CSV export was drafted as a guard:
it already worked when the goal was written.

## Next step
Write cli.py with main().

## Protected rules
A saved note is never rewritten in place.
