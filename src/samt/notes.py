"""The note for the user's coding agent: what `samt init` offers to put where the agent reads.

Samt's core check is conditional on a convention. CONTRADICTED is a Done line
in PROJECT_STATE.md that the disk disproves — and nothing in Samt writes a
Done line, by rule (the sync boundary, the init boundary), so the lines come
from the user or from the user's coding agent. An agent that was never told
to write one never does, and a project whose state file has no Done lines can
never have a claim contradicted: every failure is UNVERIFIED, the planted lie
is never caught, and the product's differentiator is dead for everyone but
the developer whose own CLAUDE.md carries the rule. Found on 2026-10-07
(the plan, item 6).

The fix is a note, not a file. Rule 6 of CLAUDE.md puts a rule with the
rules, never in the state file, and rule 7 forbids a new file for the user to
maintain — so the note goes where the agent already reads its rules: CLAUDE.md
(Claude Code), AGENTS.md (Codex, Cursor, Copilot, OpenCode and the others that read
it), GEMINI.md (Gemini CLI). Nothing new to maintain: one paste, kept by
nobody. What the note says is the minimum that makes the check live — what
the two files are, what a Done line is, that every Done line names the files
it touched, and that Samt checks every one against the disk — and nothing
that would help an agent pass a check without doing the work: no verdict
word, no word about how a check is made beyond "against the disk". A test
pins both.

The user's file is theirs. The note is one marked block
(`<!-- samt:agent begin <digest> -->` … `<!-- samt:agent end -->`) appended
at the end; every line outside it is kept byte for byte, line endings and a
BOM included, and no other file is touched. The digest in the first marker is
over the block's own lines, so a second run can tell three things apart
without a record anywhere else: a block that is still what Samt wrote
(`current`), a block Samt wrote under an earlier wording (`older`, replaced
in place), and a block the user edited by hand (`edited`, reported and never
overwritten — what they wrote there is now their rule). A marker without its
partner is `broken`, reported and left.

The writes are the caller's to ask for: `install` creates a file only when
the caller names one that does not exist, and `samt init` names one only on
a typed answer at a terminal. No model, no key, no `.env`: this module
imports nothing that reaches one, and a test pins it.
"""

import hashlib
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from samt.loader import FINAL_RESULT, PROJECT_STATE, unwritable

FILES: tuple[tuple[str, str], ...] = (
    ("CLAUDE.md", "Claude Code"),
    ("AGENTS.md", "Codex, Cursor, Copilot, OpenCode and the others that read it"),
    ("GEMINI.md", "Gemini CLI"),
)
"""Where a coding agent reads its rules, and which agents read each. Closed:
`install` refuses any other name, so Samt can never write a fourth file."""

NAMES: tuple[str, ...] = tuple(name for name, _ in FILES)
READERS: dict[str, str] = dict(FILES)

DEFAULT = "AGENTS.md"
"""The one file `samt init` offers to create when none of the three exists:
the cross-agent convention, read by the most tools."""

BEGIN = "<!-- samt:agent begin "
"""The first marker, completed by the digest and ` -->`."""

END = "<!-- samt:agent end -->"

NOTE: tuple[str, ...] = (
    "## Samt",
    "",
    f"This project is measured by Samt against `{FINAL_RESULT}`, the goal: phases,",
    "each with the acceptance criteria that must be true when it is finished.",
    "Build toward the goal; never edit the goal to match the code.",
    "",
    f"`{PROJECT_STATE}` is the state: where the project is now. After any task",
    "that creates or changes files, append one line to its `## Done` section",
    "naming the files you touched and what you did to them, in your own words.",
    "Samt checks every Done line against the disk, so a Done line is the one",
    "record of your work that can be checked; a change with no Done line is a",
    "change nobody can check. Write what you did, never counts: the fenced",
    f"block at the end of `{PROJECT_STATE}` is written by `samt sync --write`,",
    "never by hand.",
)
"""The note, as the lines of the block. Changing a word changes the digest,
so every block written under the old wording reads `older` and is replaced on
the next `samt init --write` at a terminal; a block the user touched is not."""

FIRST_MESSAGE = f"Build this project as {FINAL_RESULT} describes, phase by phase."
"""The first message to send the coding agent, given on Home once the guide
has set the folder up and in `samt init --write`'s closing *Next*
(the plan, item 1, decided 2026-11-10). Fixed words:
it names the goal file and no project text, carries no verdict word, and is
never a condition of anything -- no check reads the order the work was done
in (agent rule 6). Samt never sends it (rule 4): the person pastes it,
edits it, or sends something else. Wrapped only on screen, copied as one line."""

FOR_AGENT: dict[str, str] = {"claude": "CLAUDE.md", "codex": "AGENTS.md", "copilot": "AGENTS.md", "gemini": "GEMINI.md"}
"""The rules file each coding agent `hooks.detect` names reads: the guide's
note row offers that file where exactly one agent is found here (`READERS`
says the same from the file's side)."""

Status = Literal["none", "current", "older", "edited", "broken"]
"""What a file that exists holds: no block; Samt's block as it is now; Samt's
block under an earlier wording; a block whose body no longer matches the
digest its marker carries; a marker without its partner (or a file that is
not text, or not a file)."""


class NotesError(Exception):
    """A note cannot be written where it was asked for."""


@dataclass(frozen=True)
class Note:
    """One of the three files as it stands."""

    name: str
    readers: str
    exists: bool
    status: Status | None
    """None when the file does not exist."""

    span: tuple[int, int] | None
    """Line indexes of the first and last marker, when a well-formed block is there."""


def digest(lines: Sequence[str]) -> str:
    """Twelve hex characters over the lines joined by `\\n`, each stripped of a
    trailing `\\r`: the same block read back under CRLF digests the same."""
    text = "\n".join(line.rstrip("\r") for line in lines)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def block() -> list[str]:
    """The block as written: the digest marker, the note, the end marker."""
    return [f"{BEGIN}{digest(NOTE)} -->", *NOTE, END]


def inspect(root: Path, name: str) -> Note:
    """What `root/name` holds, read and never written."""
    path = Path(root) / name
    readers = READERS.get(name, "")
    if not path.exists():
        return Note(name=name, readers=readers, exists=False, status=None, span=None)
    if not path.is_file():
        return Note(name=name, readers=readers, exists=True, status="broken", span=None)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return Note(name=name, readers=readers, exists=True, status="broken", span=None)
    status, span = _status(text.splitlines())
    return Note(name=name, readers=readers, exists=True, status=status, span=span)


def _status(lines: list[str]) -> tuple[Status, tuple[int, int] | None]:
    begins = [i for i, line in enumerate(lines) if line.strip().startswith(BEGIN)]
    ends = [i for i, line in enumerate(lines) if line.strip() == END]
    if not begins and not ends:
        return "none", None
    if len(begins) != 1 or len(ends) != 1 or ends[0] <= begins[0]:
        return "broken", None
    first, last = begins[0], ends[0]
    marker = lines[first].strip()
    if not marker.endswith(" -->"):
        return "broken", None
    recorded = marker[len(BEGIN) : -len(" -->")].strip()
    body = lines[first + 1 : last]
    if list(body) == list(NOTE):
        return "current", (first, last)
    if recorded == digest(body):
        return "older", (first, last)
    return "edited", (first, last)


def plan(root: Path) -> tuple[Note, ...]:
    """The three files as they stand, in `NAMES` order."""
    return tuple(inspect(root, name) for name in NAMES)


def without(found: Sequence[Note]) -> tuple[str, ...] | None:
    """Where a note is wanted and `samt init --write` would ask for it: the
    rules files here that hold no block, in `NAMES` order; an empty tuple when
    none of the three is here, so which agent is the question; None when there
    is nothing to ask. A block a person edited, or a marker without its partner,
    is theirs and asks nothing."""
    present = [note for note in found if note.exists]
    if not present:
        return ()
    return tuple(note.name for note in present if note.status == "none") or None


def installed(root: Path) -> list[Note]:
    """Every file that holds a block, whatever its state: what `samt doctor`
    reports as the note being there."""
    return [note for note in plan(root) if note.status in ("current", "older", "edited")]


def install(root: Path, name: str) -> str:
    """Put the block in `root/name`: appended to a file without one, replacing
    an `older` block in place, or as the whole of a file that does not exist.
    Returns the line to tell the user. Raises `NotesError` for a name outside
    `NAMES`, a `current`, `edited` or `broken` block, a file that is a link or
    resolves outside the project (`loader.unwritable`), or a write that fails.
    Nothing else in `root` is read or written."""
    if name not in NAMES:
        raise NotesError(f"{name} is not a file a coding agent reads; one of {', '.join(NAMES)}")
    note = inspect(root, name)
    path = Path(root) / name
    why = unwritable(path)
    if why:
        raise NotesError(why)
    new = block()
    if not note.exists:
        try:
            path.write_bytes(("\n".join(new) + "\n").encode("utf-8"))
        except OSError as exc:
            raise NotesError(f"{path} could not be written: {exc}") from None
        return f"{name} created with the note for your coding agent"
    if note.status == "current":
        raise NotesError(f"{name} already holds the note; nothing to do")
    if note.status == "edited":
        raise NotesError(f"{name}: the note was edited by hand; left as yours")
    if note.status == "broken":
        raise NotesError(f"{name}: a samt:agent marker without its partner; left as it is")
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text = raw[len(bom) :].decode("utf-8")
    newline = _dominant_newline(text)
    lines = text.splitlines(keepends=True)
    if note.status == "older" and note.span is not None:
        first, last = note.span
        lines[first : last + 1] = [line + newline for line in new]
        said = f"{name}: Samt's note updated (the block only; your text is untouched)"
    else:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        if lines and lines[-1].strip():
            lines.append(newline)
        lines.extend(line + newline for line in new)
        said = f"{name}: the note for your coding agent added at the end (one marked block; your text is untouched)"
    try:
        path.write_bytes(bom + "".join(lines).encode("utf-8"))
    except OSError as exc:
        raise NotesError(f"{path} could not be written: {exc}") from None
    return said


TRAP = "agents that read AGENTS.md first (OpenCode and others) never see the note in CLAUDE.md"
"""The first-match trap, in one clause: said by doctor's hint and init's
question whenever `shadowed` finds it."""


def shadowed(found: Sequence[Note]) -> Note | None:
    """The first-match trap: AGENTS.md is here without a block while CLAUDE.md
    holds the note. OpenCode reads AGENTS.md first and CLAUDE.md only when
    there is none (opencode.ai/docs/rules), and others that prefer AGENTS.md
    do the same, so for them the note in CLAUDE.md does not exist. Returns the
    AGENTS.md note to add it to, or None."""
    by_name = {note.name: note for note in found}
    agents, claude = by_name.get("AGENTS.md"), by_name.get("CLAUDE.md")
    if agents is not None and agents.exists and agents.status == "none":
        if claude is not None and claude.status in ("current", "older"):
            return agents
    return None


def offer_line(note: Note, trapped: bool = False) -> str:
    """The question for a file that exists and holds no block. Enter is yes:
    the block is one appended section, free, and the whole point of the first
    minute -- unlike the draft's paid offer. `trapped` adds why this file in
    particular: `shadowed` found the first-match trap on it."""
    lines = [_wrap(f"{note.name} has no note for your coding agent ({note.readers}).", first="")]
    if trapped:
        lines.append(_wrap(f"{TRAP[0].upper()}{TRAP[1:]}."))
    lines.append("  samt adds one marked block at the end; your text is untouched.")
    lines.append(ADD_IT)
    return "\n".join(lines)


ADD_IT = "Add it? Enter is yes [Y/n] "
"""`offer_line`'s question. With `CHOOSE`, the two questions about the
note: the window knows a person answered one by its line."""


def _wrap(text: str, indent: str = "  ", first: str | None = None) -> str:
    """`text` as lines of at most 80 columns, broken between words only
    (`setup.wrap`'s rule, kept here so notes imports nothing more)."""
    return textwrap.fill(
        text,
        width=80,
        initial_indent=indent if first is None else first,
        subsequent_indent=indent,
        break_long_words=False,
        break_on_hyphens=False,
    )


SHORT_READERS: dict[str, str] = {
    "CLAUDE.md": "Claude Code",
    "AGENTS.md": "Codex, Cursor, Copilot, OpenCode",
    "GEMINI.md": "Gemini CLI",
}
"""The readers column of `choices_lines`, short enough for one row each;
`READERS` keeps the full phrase for the questions that name one file."""


def choices_lines() -> list[str]:
    """What is said before `choose`'s question when none of the three files
    exists: the question first, what the note is for, then one numbered
    row per agent and the file it reads, aligned. Found on 2026-10-08 by a
    trial run: offering AGENTS.md alone meant a Claude Code user said yes,
    CLAUDE.md was never written, and the agent never read the note -- the
    silent failure the note exists to end."""
    lines = [
        "Which coding agent works on this project?",
        f"  No {', '.join(NAMES[:-1])} or {NAMES[-1]} here. samt adds a short note to",
        "  the file your agent reads, telling it to record its work so that samt",
        "  can check it. A number creates that file with the note in it.",
    ]
    choices = [*((name, SHORT_READERS[name]) for name in NAMES), (OTHER_WRITES, OTHER)]
    width = max(len(readers) for _, readers in choices)
    for number, (target, readers) in enumerate(choices, start=1):
        lines.append(f"  {number}  {readers:<{width}}  {target}")
    lines.append(f"  ({OTHER_READERS}: choice 4.)")
    return lines


OTHER_WRITES = "the note is printed to paste"
"""What the fourth choice does, in the file column."""


OTHER = "another agent"
"""The fourth choice: an agent that keeps its own rules file. Samt writes no
file it does not know; the note is printed to paste."""

OTHER_READERS = "Cline, Windsurf, Kiro and others keep their own rules file"

CHOICES: tuple[str, ...] = (*NAMES, OTHER)

CHOOSE = "Agent? one or more numbers, for example 1 3; Enter or `none` skips the note: "

NONE = "none"
"""The typed answer that skips the note without a second question."""

ENTER_AGAIN = (
    "  Without the note, your coding agent is never told to write a Done line,",
    "  and samt cannot catch a false \"done\".",
    "  A number creates the file with the note; Enter again, or `none`, skips it.",
)
"""Said once when Enter answers the choice, before the one more try: the
owner pressed Enter here by habit on 2026-10-12 and no CLAUDE.md was
written, so CONTRADICTED could never fire; a beginner will do the same.
A second Enter is an answer. `none` typed skips without this."""


def choose(ask: Callable[[str], str], say: Callable[[str], None]) -> tuple[str, ...]:
    """Which files to create, from the numbers typed: `1 3` is CLAUDE.md and
    GEMINI.md, in `NAMES` order and never twice; the last number is `OTHER`,
    which creates nothing (`paste_lines` is said instead). `none` and end
    of input are none; Enter is asked once more with what the note is for
    (`ENTER_AGAIN`), and a second Enter is none; anything that is not a
    number from the list is said and asked again. The number typed is the
    yes (decided 2026-10-21, the plan question 5): the screen
    says a number creates the file, and no `[y/N]` question follows."""
    for line in choices_lines():
        say(line)
    asked_again = False
    while True:
        try:
            answer = ask(CHOOSE).strip()
        except EOFError:
            return ()
        if answer.lower() == NONE:
            return ()
        if not answer:
            if asked_again:
                return ()
            asked_again = True
            for line in ENTER_AGAIN:
                say(line)
            continue
        tokens = answer.replace(",", " ").split()
        if all(token.isdigit() and 1 <= int(token) <= len(CHOICES) for token in tokens):
            picked = {int(token) - 1 for token in tokens}
            return tuple(name for index, name in enumerate(CHOICES) if index in picked)
        say(f"  numbers 1 to {len(CHOICES)}, or `none` for no file")


def paste_lines() -> list[str]:
    """What is said for `OTHER`: the note itself, without Samt's markers (a
    file Samt will never read needs none), and where it goes."""
    return [
        "The note, to paste into your agent's own rules file; nothing is written:",
        "",
        *NOTE,
        "",
    ]


def offer(ask: Callable[[str], str], note: Note, trapped: bool = False) -> bool:
    """Ask `offer_line` at a terminal (the caller checks). Enter and y are yes;
    end of input is no, never a hang."""
    try:
        answer = ask(offer_line(note, trapped)).strip().lower()
    except EOFError:
        return False
    return answer in ("", "y", "yes")


def _dominant_newline(text: str) -> str:
    crlf = text.count("\r\n")
    return "\r\n" if crlf and crlf >= text.count("\n") - crlf else "\n"
