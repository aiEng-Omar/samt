# PROJECT_STATE -- inventory

## Current phase
Phase 2

## Done
- src/inventory/models.py -- class Item
- src/inventory/store.py -- save() writes items as JSON

## Structure notes
src layout. Storage is one JSON file.

## Next step
Write export.py with to_csv(), then the CLI.

## Protected rules
Items are immutable once saved.
