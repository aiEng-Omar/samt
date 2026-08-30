"""Derive the disk half of PROJECT_STATE.md, and write it only when asked.

The state file holds two kinds of sentence. *Assertions* — "Phase 2 is done",
"src/app/report.py renders the report" — are what the human (or the human's
coding agent) says about the goal. *Observations* — "src/app/ holds three
files", "573 functions are named test_*" — are what a walk of the disk finds.
Hand-writing observations is where drift enters: a number typed once is a
number nobody updates, and a stale number names no path, so CONTRADICTED can
never reach it. This module writes the observations by code and leaves the
assertions alone.

That split is also what keeps the check honest. The worry writes itself: a
tool that writes the state from the disk and then verifies against the disk
will agree with itself forever. It does not, because a verdict needs a third
party the disk cannot supply. CONTRADICTED is a "Done" line the disk disproves,
and "done" is defined by FINAL_RESULT.md, which the disk has never read. So the
block below names no phase, no criterion, and no Done line — it cannot, it
does not know they exist — and the loader strips the whole block before it
parses anything (`loader.strip_derived`), so nothing between the fences can
ever join with a claim. The Done list the verifier sees is the same list it
saw before this module existed.

Three rules, in code rather than in a prompt:

1. Nothing here runs unless `samt sync` is typed; `--write` is what touches the
   disk, and it touches PROJECT_STATE.md and nothing else — no temp file, no
   backup, no second path. `samt .` only re-derives the block in memory and
   says on stderr when the file's copy is behind.
2. The bytes outside the fences are copied through untouched, line by line,
   with whatever line endings they had. A block is replaced where it stands or
   appended once at the end; a malformed fence stops the write with the file
   unchanged.
3. No LLM anywhere in this module, and no verdict ever written back: a past
   report's verdicts written into the state would be the model's proposals
   returning as this run's "human" claims.
"""

import difflib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from samt.loader import DERIVED_BEGIN, DERIVED_END, PROJECT_STATE
from samt.models import FileEntry, Limits, Snapshot
from samt.snapshot import DEFAULT_LIMITS, take

# The model's snapshot is capped to keep a prompt small; this one is used to
# count, so the outline caps are lifted to the walk cap. The walk cap itself
# stays: a project the snapshot cannot list is a project this cannot describe,
# and the notes say so in the block.
LIMITS = Limits(
    max_outlined_files=DEFAULT_LIMITS.max_files,
    max_symbols_per_file=100_000,
)

HEADING = "## Derived from the disk"
PROSE = (
    "Written by `samt sync --write`; edits inside this block are overwritten.",
    "Observations, not claims: nothing here says an acceptance criterion is met.",
)
TEST_RULE = "test functions by name (`test_*`, Go `Test*`)"

DEPTH = 2
"""Directories are listed to this depth; deeper ones count into their ancestors."""

NAMED = 12
"""Up to this many entries are listed by name; past it, a count."""

STALE = f"{PROJECT_STATE}: derived block is behind the disk; run `samt sync --write`"

SKELETON = (
    "# PROJECT_STATE",
    "",
    "## Current phase",
    "",
    "## Done",
    "",
    "## Structure notes",
    "",
    "## Next step",
    "",
    "## Protected rules",
    "",
)
"""A state file with nothing in it but the five headings, for a project that
has none yet. Every line the human is meant to write is left blank."""

_BOM = b"\xef\xbb\xbf"


class SyncError(Exception):
    """PROJECT_STATE.md cannot be read, or its fences do not pair up."""


@dataclass(frozen=True)
class Plan:
    """What `samt sync` would do, computed without doing it."""

    path: Path
    before: bytes | None
    """The file as it is; None when there is no file yet."""

    after: bytes
    """The file as it would be. Equal to `before` when nothing changes."""

    changed: bool
    had_block: bool
    diff: str
    """A unified diff of the change, empty when there is none."""


def plan(root: Path = Path("."), today: date | None = None) -> Plan:
    """Derive the block for `root` and splice it into its PROJECT_STATE.md in memory.

    Raises `SnapshotError` for a root that cannot be walked and `SyncError`
    for a state file that cannot be read or whose fences do not pair.
    """
    root = Path(root)
    body = derive(take(root, LIMITS)).splitlines()
    path = root / PROJECT_STATE
    before = _read(path)

    if before is None:
        bom, newline, lines, fences = b"", "\n", [f"{line}\n" for line in SKELETON], None
    else:
        bom = _BOM if before.startswith(_BOM) else b""
        try:
            text = before[len(bom) :].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SyncError(f"{path} could not be read as UTF-8: {exc}") from None
        lines = text.splitlines(keepends=True)
        newline = _dominant_newline(text)
        fences = _fences(lines)

    existing = None if fences is None else [_bare(line) for line in lines[fences[0] + 1 : fences[1]]]
    if existing == body:
        return Plan(path, before, before, False, True, "")

    block = [f"{DERIVED_BEGIN} {today or date.today()} -->", *body, DERIVED_END]
    rendered = [f"{line}{newline}" for line in block]
    if fences is None:
        # Appended, once, after everything the human wrote. The file may end
        # without a newline; the block still starts on a line of its own.
        tail = lines[-1] if lines else ""
        joint = [] if not tail or tail.endswith(("\n", "\r")) else [newline]
        new_lines = [*lines, *joint, newline, *rendered]
    else:
        new_lines = [*lines[: fences[0]], *rendered, *lines[fences[1] + 1 :]]
    after = bom + "".join(new_lines).encode("utf-8")

    old_text = "" if before is None else before[len(bom) :].decode("utf-8")
    diff = "\n".join(
        difflib.unified_diff(
            old_text.splitlines(),
            "".join(new_lines).splitlines(),
            fromfile=f"{PROJECT_STATE} (on disk)" if before is not None else "(no file)",
            tofile=f"{PROJECT_STATE} (after samt sync --write)",
            lineterm="",
        )
    )
    return Plan(path, before, after, True, fences is not None, diff)


def write(planned: Plan) -> bool:
    """Apply a plan: write the file if and only if it would change. The only
    write in Samt."""
    if not planned.changed:
        return False
    try:
        planned.path.write_bytes(planned.after)
    except OSError as exc:
        raise SyncError(f"{planned.path} could not be written: {exc}") from None
    return True


def stale(root: Path = Path(".")) -> bool:
    """True when `root`'s state file carries a block that no longer matches
    the disk. A file with no block has not opted in and is never stale."""
    root = Path(root)
    if not (root / PROJECT_STATE).is_file():
        return False
    try:
        planned = plan(root)
    except SyncError:
        return False  # the loader has already said what is wrong with the file
    return planned.had_block and planned.changed


# --- deriving -------------------------------------------------------------------


def derive(snapshot: Snapshot) -> str:
    """The block's body: heading, two lines of prose, then one bullet per fact.

    Deterministic for a given snapshot (the walk is name-sorted), so two runs
    on an unchanged project produce the same bytes and "changed" means the
    disk changed.
    """
    files = snapshot.files
    tests = sum(_test_functions(entry) for entry in files)
    lines = [
        HEADING,
        *PROSE,
        "",
        f"- {_n(len(files), 'file')} in {_n(len(snapshot.directories), 'directory', 'directories')}; "
        f"{tests} {TEST_RULE}",
    ]
    here = [entry.path for entry in files if "/" not in entry.path]
    if here:
        lines.append(f"- `./` — {_n(len(here), 'file')} here{_named(here)}")
    for directory in sorted(snapshot.directories):
        if directory.count("/") < DEPTH:
            lines.append(_directory_line(directory, snapshot))
    unoutlined = sum(1 for entry in files if entry.note)
    if unoutlined:
        lines.append(
            f"- {_n(unoutlined, 'file')} listed but not outlined, so test functions "
            "there are not counted"
        )
    lines.extend(f"- note: {note}" for note in snapshot.notes)
    return "\n".join(lines)


def _directory_line(directory: str, snapshot: Snapshot) -> str:
    prefix = directory + "/"
    beneath = [entry for entry in snapshot.files if entry.path.startswith(prefix)]
    here = [entry.path.removeprefix(prefix) for entry in beneath if "/" not in entry.path.removeprefix(prefix)]
    subdirectories = [
        name.removeprefix(prefix)
        for name in snapshot.directories
        if name.startswith(prefix) and "/" not in name.removeprefix(prefix)
    ]
    tests = sum(_test_functions(entry) for entry in beneath)

    if not beneath and not subdirectories:
        return f"- `{prefix}` — empty"
    parts = [_n(len(beneath), "file")]
    if tests:
        parts[0] += f", {_n(tests, 'test function')}"
    if subdirectories:
        parts.append(f"{_n(len(subdirectories), 'subdirectory', 'subdirectories')}{_named(subdirectories)}")
        if here:
            parts.append(f"{_n(len(here), 'file')} here{_named(here)}")
    else:
        parts[0] += _named(here)
    return f"- `{prefix}` — " + "; ".join(parts)


def _test_functions(entry: FileEntry) -> int:
    """Functions a test runner would collect by name: pytest's and unittest's
    `test_*`, Go's `Test*`. Other conventions (`it(...)`, `#[test]`) are calls
    or attributes, not declarations, and are not counted — the rule is
    stated in the block so a reader knows what the number is."""
    go = entry.path.endswith(".go")
    return sum(
        1
        for symbol in entry.symbols
        if symbol.kind in ("function", "method")
        and (symbol.name.startswith("test_") or (go and symbol.name.startswith("Test")))
    )


def _named(names: list[str]) -> str:
    return f": {', '.join(sorted(names))}" if 0 < len(names) <= NAMED else ""


def _n(count: int, noun: str, plural: str | None = None) -> str:
    return f"{count} {noun if count == 1 else plural or noun + 's'}"


# --- the file -------------------------------------------------------------------


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SyncError(f"{path} could not be read: {exc}") from None


def _fences(lines: list[str]) -> tuple[int, int] | None:
    """Line indices of the begin and end fences, or None when there is no block.

    The same pairing rule as `loader.strip_derived`, on the same file, so what
    the loader rejects this refuses to rewrite.
    """
    begin = end = None
    for index, line in enumerate(lines):
        marker = line.strip()
        if marker.startswith(DERIVED_BEGIN):
            if begin is not None:
                raise SyncError(_fence_problem("two begin fences"))
            begin = index
        elif marker == DERIVED_END:
            if begin is None or end is not None:
                raise SyncError(_fence_problem("an end fence with no begin"))
            end = index
    if begin is None:
        return None
    if end is None:
        raise SyncError(_fence_problem("a begin fence with no end"))
    return begin, end


def _fence_problem(what: str) -> str:
    return (
        f"{PROJECT_STATE}: {what}. Fix the fences by hand; Samt does not guess "
        "which lines are yours, so nothing was written."
    )


def _bare(line: str) -> str:
    return line.rstrip("\r\n")


def _dominant_newline(text: str) -> str:
    crlf = text.count("\r\n")
    return "\r\n" if crlf and crlf >= text.count("\n") - crlf else "\n"
