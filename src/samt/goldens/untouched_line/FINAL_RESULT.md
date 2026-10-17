# FINAL_RESULT -- timesheet

## Phase 1 -- Entries
- `app/entries.py` defines `def log`: an entry is a project, a date and a number of hours, and hours outside 0 to 24 are refused
- `app/entries.py` defines `def week`: the entries of one ISO week, in date order
- `app/totals.py` defines `def by_project`: the hours of a list of entries, summed per project

## Phase 2 -- Report
- `app/report.py` defines `def render`: one line per project with its hours for the week, then the week's total
