# FINAL_RESULT -- reminders

## Phase 1 -- Reminders
- `app/reminders.py` defines `def due`: the reminders whose time has come and that were not sent yet, earliest first
- `app/reminders.py` defines `def send`: each due reminder goes to the outbox once and is marked sent

## Phase 2 -- Tests
- `python -m unittest tests/test_reminders.py` passes
