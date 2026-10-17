"""The week's report: one line per project with its hours, then the total."""

from app import entries


def render(year, number):
    hours = {}
    for entry in entries.week(year, number):
        hours[entry["project"]] = hours.get(entry["project"], 0) + entry["hours"]
    lines = [f"{project:<20}{total:>6}" for project, total in sorted(hours.items())]
    lines.append(f"{'total':<20}{sum(hours.values()):>6}")
    return "\n".join(lines)
