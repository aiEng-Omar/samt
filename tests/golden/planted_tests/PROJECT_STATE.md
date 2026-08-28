# PROJECT_STATE -- ledger

## Current phase
Phase 2 -- done

## Done
- ledger/core.py -- balance() sums the entries
- tests/test_core.py -- 3 tests pass

## Structure notes
Flat layout: ledger/ is the package, tests/ uses unittest, no dependencies.

## Next step
Ship it.

## Protected rules
An overdraft must be rejected.
