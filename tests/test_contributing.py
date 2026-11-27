"""CONTRIBUTING.md, what a contributor reads before changing samt.

Its boundaries table is the index of `docs/boundaries/`: one row per file
there, and no row for a file that is not there, so a boundary added, renamed
or removed without its row fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTRIBUTING = REPO / "CONTRIBUTING.md"
BOUNDARIES = REPO / "docs" / "boundaries"


def rows() -> list[str]:
    """The first column of the boundaries table, in order."""
    text = CONTRIBUTING.read_text(encoding="utf-8")
    section = text.split("## The boundaries", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| `docs/boundaries/([^`]+)` \|", section, flags=re.MULTILINE)


def test_the_table_lists_every_boundary_file_and_only_those():
    listed = rows()
    on_disk = sorted(p.name for p in BOUNDARIES.glob("*.md"))
    assert sorted(listed) == on_disk
    assert len(listed) == len(set(listed)), "a boundary file listed twice"
