"""Read the two input files and turn them into typed data.

`FINAL_RESULT.md` gives the goal (phases + acceptance criteria); `PROJECT_STATE.md`
gives the claimed state. Everything downstream reads the result of `load()`,
never the markdown.

The parser is deliberately dumb — one rule for bullets, applied to both files:

    "- foo"       starts a new item
    "  bar"       continues the current item (joined with a space)
    ""            ends the current item
    anything else is the section's free text, not an item

That is the whole grammar. When a document needs something this cannot express,
the fix is to simplify the document, not to grow this file (CLAUDE.md).

One thing is removed before the grammar runs: the block `samt sync` writes,
between two HTML-comment fences. The derived block holds observations about
the disk (paths, counts), never assertions about the goal. Stripping it here —
not in the sync command, not in the prompt — is what guarantees a line inside
it can never become a "Done" item. A second pair of fences, the retired report
block's, is stripped the same way forever: a state file written by an older
Samt must never turn its pointer bullets into claims. See `sync.py` for why
that matters.

No LLM anywhere in this module: it reads disk and returns data.
"""

import os
from collections.abc import Iterator
from pathlib import Path

from samt.models import Inputs, Phase, ProjectState, placeholder

FINAL_RESULT = "FINAL_RESULT.md"
PROJECT_STATE = "PROJECT_STATE.md"

# The fences around the block `samt sync` maintains. The begin fence carries a
# date after the marker (`<!-- samt:derived begin 2026-08-30 -->`), so it is
# matched by prefix; the end fence is matched whole. The report pair belonged
# to the retired report block (`samt sync --report --write`, gone with the
# consent boundary); it stays here forever so an old file is still stripped,
# and `sync.py` removes such a block on the next `--write`.
DERIVED_BEGIN = "<!-- samt:derived begin"
DERIVED_END = "<!-- samt:derived end -->"
REPORT_BEGIN = "<!-- samt:report begin"
REPORT_END = "<!-- samt:report end -->"

# begin-prefix -> (its end fence, its name in error messages)
_FENCES = {
    DERIVED_BEGIN: (DERIVED_END, "derived"),
    REPORT_BEGIN: (REPORT_END, "report"),
}
_ENDS = {end: kind for _, (end, kind) in _FENCES.items()}

# Heading -> field on ProjectState. All five are required, matched in any
# letter case; they are the grammar's words, like `## ` itself, and stay
# English in a file written in any other language. The error names every
# missing one, the five, and the headings found that are none of them, so a
# typo'd or translated heading fails loudly instead of silently emptying a
# section.
_STATE_SECTIONS = {
    "Current phase": "current_phase",
    "Done": "done",
    "Structure notes": "structure_notes",
    "Next step": "next_step",
    "Protected rules": "protected_rules",
}
_STATE_SECTIONS_BY_LOWER = {h.casefold(): field for h, field in _STATE_SECTIONS.items()}


class LoaderError(Exception):
    """An input file is missing, empty, or does not match the documented format."""


def casefolds(root: Path) -> bool:
    """True when the disk under `root` folds case: a name spelled in another
    case reaches the same file. Asked of the disk, never of the OS's name --
    a Windows drive mounted under WSL folds, a case-sensitive volume on macOS
    does not. The root's own name is tried first, then the entries under it,
    the first with a letter in its name against its case-swapped twin
    (`os.path.samefile`); with no letter anywhere, `os.path.normcase`'s rule.
    Never raises: a root that cannot be looked at does not fold.

    The one fact the verifier's CONTRADICTED join and the investigator's
    lookup take from the disk (`models.same_tail`, `reads.Shelf.listed`):
    where the file system says two spellings are one file, Samt's two string
    comparisons say so too, and where it tells them apart, so does Samt.
    """
    try:
        resolved = Path(root).resolve(strict=True)
        if not resolved.is_dir():
            return False
        for candidate in _lettered(resolved):
            return os.path.samefile(candidate, candidate.with_name(candidate.name.swapcase()))
    except OSError:
        return False
    return os.path.normcase("A") != "A"


def _lettered(root: Path) -> Iterator[Path]:
    """The root, then its entries, each only if its name has a letter whose
    case can be swapped."""
    if root.name.swapcase() != root.name:
        yield root
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name.swapcase() != entry.name:
                yield Path(entry.path)


def load(root: Path = Path(".")) -> Inputs:
    """Read both input files from `root` and parse them.

    Raises `LoaderError` — with a message naming the file and the problem — for
    anything the caller can fix by editing the markdown.
    """
    root = Path(root)
    goal = read_input(root / FINAL_RESULT)
    phases = parse_final_result(goal)
    state = parse_project_state(read_input(root / PROJECT_STATE))
    return Inputs(phases=phases, state=state, principles=parse_principles(goal))


def parse_principles(text: str) -> list[str]:
    """The project's principles: the `- ` bullets of FINAL_RESULT.md's
    preamble -- between the `# ` title and the first `## ` heading, the
    stretch `_sections` drops whole (the plan, corrected
    2026-10-17). The same bullet rule as everywhere else, applied to those
    lines; prose and HTML comments there stay dropped, and a bullet that
    starts with `TODO` is unwritten (`models.placeholder`).

    A principle is never a criterion: no anchor, no command, no verdict. It
    reaches `samt agents`' scope specialist and its judge, and nothing else
    reads it, so a goal file whose preamble is its title alone -- every goal
    file before this -- parses to exactly the phases it always did.
    """
    preamble: list[str] = []
    commented = False
    for line in text.splitlines():
        if line.startswith("## "):
            break
        if commented:
            commented = "-->" not in line
            continue
        if "<!--" in line:
            commented = "-->" not in line[line.index("<!--") + 4 :]
            continue
        preamble.append(line)
    items, _ = _items(preamble)
    return [item for item in items if not placeholder(item)]


def parse_final_result(text: str) -> list[Phase]:
    """Parse FINAL_RESULT.md into its phases, in document order."""
    phases = []
    for title, lines in _sections(text):
        criteria, _ = _items(lines)
        if not criteria:
            raise LoaderError(
                f"{FINAL_RESULT}: phase {title!r} has no acceptance criteria. "
                "Give it at least one '- ' bullet stating something observable."
            )
        phases.append(Phase(title=title, criteria=criteria))
    if not phases:
        raise LoaderError(
            f"{FINAL_RESULT} has no phases: expected at least one '## ' heading."
        )
    return phases


def parse_project_state(text: str) -> ProjectState:
    """Parse PROJECT_STATE.md into its five sections.

    The derived block is stripped first, so whatever it contains — bullets,
    a `## ` heading of its own, a path — is invisible to every section below.
    """
    found: dict[str, str | list[str]] = {}
    strays: list[str] = []
    for title, lines in _sections(strip_derived(text)):
        field = _STATE_SECTIONS_BY_LOWER.get(title.strip().casefold())
        if field is None:
            strays.append(title)  # the user's business, unless a section is missing
            continue
        items, free_text = _items(lines)
        # Only `done` is a list — CONTRADICTED attaches to one item at a time.
        found[field] = items if field == "done" else free_text
    missing = [heading for heading, field in _STATE_SECTIONS.items() if field not in found]
    if missing:
        raise LoaderError(_missing_sections(missing, strays))
    return ProjectState(**found)


def _missing_sections(missing: list[str], strays: list[str]) -> str:
    """Every heading that is missing, the five the file needs, and the
    headings found that are none of them -- in another language, or a typo,
    most often the very section that is missing. One message, so the whole
    fix is in front of the person who reads it (2026-10-13, piece 9 of
    the plan: until then only the first missing
    heading was named)."""
    named = [f"'## {heading}'" for heading in missing]
    if len(named) == 1:
        what = f"the {named[0]} section"
    else:
        what = f"the {', '.join(named[:-1])} and {named[-1]} sections"
    expected = ", ".join(f"'## {heading}'" for heading in _STATE_SECTIONS)
    message = f"{PROJECT_STATE} is missing {what}. It needs these five headings, in any letter case: {expected}."
    if strays:
        noun = "a heading that is" if len(strays) == 1 else "headings that are"
        shown = ", ".join(f"'## {title}'" for title in strays)
        message += f" Found {noun} none of them: {shown}."
    return message


def strip_derived(text: str) -> str:
    """Remove every fenced block (derived, and a retired report block), fences
    included, line by line.

    Raises `LoaderError` for a fence without its partner, a begin inside a
    block, or an end of the wrong kind: the user's own lines are on either
    side, and guessing where a block ends means guessing which of them to drop.
    """
    kept: list[str] = []
    inside: str | None = None
    for line in text.splitlines():
        marker = line.strip()
        begun = next((kind for begin, (_, kind) in _FENCES.items() if marker.startswith(begin)), None)
        if begun is not None:
            if inside is not None:
                raise LoaderError(_fence_problem("a second begin fence inside a block"))
            inside = begun
        elif marker in _ENDS:
            if inside is None:
                raise LoaderError(_fence_problem("an end fence with no begin"))
            if _ENDS[marker] != inside:
                raise LoaderError(
                    _fence_problem("an end fence of the wrong kind inside a block")
                )
            inside = None
        elif inside is None:
            kept.append(line)
    if inside is not None:
        raise LoaderError(_fence_problem("a begin fence with no end"))
    return "\n".join(kept)


def _fence_problem(what: str) -> str:
    pairs = ", ".join(f"`{begin} ... -->` / `{end}`" for begin, (end, _) in _FENCES.items())
    return (
        f"{PROJECT_STATE}: {what} ({pairs}). "
        "Fix the fences by hand; Samt does not guess which lines are yours."
    )


# --- the dumb bits ------------------------------------------------------------


def outside(path: Path) -> str | None:
    """Why the input file `path` (in the project root, `path.parent`) is not
    read: it is a link whose target is outside the project; None when it is
    the project's own (a link to a file inside it included) or not there.

    A cloned repository can ship FINAL_RESULT.md or PROJECT_STATE.md as a
    link to a file elsewhere on the machine, and their text goes to the
    model, to the MCP client and, for the state file, back to the disk under
    `samt sync --write` (the security review of 2026-11-25, L3). Read
    through `read_input` and `sync`'s own reader, so neither follows one."""
    try:
        if not path.is_symlink():
            return None
        target = path.resolve()
        root = path.parent.resolve()
    except (OSError, RuntimeError):
        return f"{path} is a link that could not be followed; Samt reads only the project's own files"
    if root in target.parents:
        return None
    return f"{path} is a link to {target}, outside the project; Samt reads only the project's own files"


def unwritable(path: Path) -> str | None:
    """Why Samt does not write `path`, a file in the project root it would
    create or change: a link of any kind, whatever it points at -- dangling
    included, which `exists()` calls absent and a write would create at its
    target -- a hard link (another name for the same file, possibly outside
    the project), or a path that resolves outside the project. None when it
    is the project's own file, or not there at all.

    A cloned repository can ship CLAUDE.md, AGENTS.md, GEMINI.md or the two
    input files as a link, and `samt init --write` and the agent note write
    them (the follow-up to L1 of the security review of 2026-11-25). Asked
    before each write, never once for a whole run: a write is refused, not
    redirected."""
    try:
        if path.is_symlink() or path.is_junction():
            return f"{path} is a link; Samt writes only the project's own files, never through a link"
        if path.exists() and path.stat().st_nlink > 1:
            return f"{path} has another name on this disk (a hard link); Samt writes only the project's own files"
        root = path.parent.resolve()
        target = path.resolve()
    except (OSError, RuntimeError):
        return f"{path} could not be resolved; Samt writes only the project's own files"
    if target.parent != root:
        return f"{path} resolves to {target}, outside the project; Samt writes only the project's own files"
    return None


def read_input(path: Path) -> str:
    """One input file's text, or `LoaderError` naming the file: not found,
    unreadable, or empty. `load` reads both files through it; `samt doctor`
    reads each on its own, so a missing goal file cannot hide a bad state
    file."""
    why = outside(path)
    if why:
        raise LoaderError(why)
    # utf-8-sig: plain UTF-8 plus a BOM if an editor left one, so a stray BOM
    # cannot hide the first heading.
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise LoaderError(
            f"{path} not found. Samt needs {path.name} in the project root."
        ) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise LoaderError(f"{path} could not be read: {exc}") from None
    if not text.strip():
        raise LoaderError(f"{path} is empty.")
    return text


def _sections(text: str) -> list[tuple[str, list[str]]]:
    """Split on '## ' headings into (heading, body lines), in document order.

    Anything before the first '## ' (the document's '# ' title) is dropped.
    """
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def _items(lines: list[str]) -> tuple[list[str], str]:
    """Apply the bullet rule to one section's body: (items, free text)."""
    items: list[str] = []
    free_text: list[str] = []
    item_open = False
    for line in lines:
        if line.startswith("- "):
            items.append(line[2:].strip())
            item_open = True
        elif not line.strip():
            item_open = False
        elif line[0].isspace() and item_open:
            items[-1] += " " + line.strip()
        else:
            item_open = False
            free_text.append(line.strip())
    return items, "\n".join(free_text).strip()
