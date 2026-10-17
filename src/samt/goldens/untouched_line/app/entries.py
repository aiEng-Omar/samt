"""Timesheet entries, kept in memory: a project, a date and a number of hours."""

_entries = []


def log(project, day, hours):
    """Keep an entry for `project` on the date `day`; hours outside 0 to 24 are refused."""
    if not 0 <= hours <= 24:
        raise ValueError(f"hours are between 0 and 24, not {hours}")
    entry = {"project": project, "date": day, "hours": hours}
    _entries.append(entry)
    return entry


def week(year, number):
    """The entries of ISO week `number` of `year`, in date order."""
    found = [entry for entry in _entries if tuple(entry["date"].isocalendar())[:2] == (year, number)]
    return sorted(found, key=lambda entry: entry["date"])
