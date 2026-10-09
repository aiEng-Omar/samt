"""`samt measure`: how the user's own model does on the sample projects, measured by code.

Every quality number Samt had was one model family on one vendor: the
recorded transcripts under `tests/fixtures/` are `openai/gpt-4.1-mini`'s and
`openai/gpt-4.1`'s through OpenRouter, and the user had no way to measure the
model they actually use. This module is the measure, and it is the one copy
of what it measures on.

**The sample projects ship with the package.** `GOLDENS` is the directory
beside this file: the twenty-three projects the tests under `tests/golden/`
run (one copy, so a project cannot be added to one and not the other), and
the ones `samt measure` copies to a temporary directory and runs the user's
model against. Nothing in here is ever run in place.

Nothing here reaches a model: this module lists, copies and counts. The
command that spends is in `cli.py`.
"""

from pathlib import Path

GOLDENS = Path(__file__).resolve().parent / "goldens"
"""The sample projects, one directory each, shipped inside the package so an
installed Samt has them."""


def goldens() -> tuple[str, ...]:
    """Every shipped sample project by name, sorted: a directory under
    `GOLDENS` with a goal file in it."""
    return tuple(sorted(path.name for path in GOLDENS.iterdir() if (path / "FINAL_RESULT.md").is_file()))
