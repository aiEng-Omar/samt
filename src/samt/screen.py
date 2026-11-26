"""The shape of every screen samt prints, pure (docs/boundaries/screens.md).

A screen is one title line at column 0, body lines indented two spaces,
and -- when it asks something -- the question last, saying what Enter
does. Before a run that spends money the body is exactly four items with
fixed labels (`Does:`, `Model:`, `Sent:`, `Cost:`): what will happen, which
model and where, what leaves this machine, the cost. A `samt:` prefix stays
only on a line that stands alone outside a screen: a refusal, a
`warning:`, a `notice:`, a hook's line. Nothing here reads the disk, calls
a model, or decides anything: the words a command hands in come out
arranged, wrapped to the width and never wider, with a path or a model id
longer than the width kept whole.

Three tables are kept here so that every command says the same thing in
the same situation (rule 7), so that a warning is a real problem (rule 6),
and so that the user's words reach the screen and samt's internal ones do
not (rule 8): `SAID`, `WARNINGS` and `NEVER_ON_SCREEN`. Each is pinned by
`tests/test_screens.py`. The module imports nothing of samt: `proposer`,
`cli` and the rest read it, and nothing it says is read by a model.
"""

from __future__ import annotations

import re
import sys
import textwrap
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from types import MappingProxyType

WIDTH = 80
"""No line wider than this, broken between words (rule 10)."""

INDENT = "  "
"""A body line's indent under its title."""

PREFIX = "samt: "
"""The prefix of a line that stands alone outside a screen (rule 1)."""

CONTROL: frozenset[int] = frozenset(
    [code for code in range(0x20) if code not in (0x09, 0x0A)] + list(range(0x80, 0xA0))
)
"""The code points no line samt draws may carry: C0 but tab and newline --
ESC among them -- and C1. Found by the security review of 2026-11-25: a
criterion carrying `\\x1b]52;...\\x07\\x1b[2K` reached the terminal as written,
so a goal or state file could write to the clipboard or draw over a
verdict. The window's widgets strip the same set (`watch.harden_widgets`)."""

_CONTROL_TRANSLATE = {code: None for code in CONTROL}


def printable(text: str) -> str:
    """`text` without the code points in `CONTROL`: what is left of an escape
    sequence is its visible tail (`]52;c;...`), harmless and still a sign
    that someone tried. The one rule for every line printed at a terminal
    (`cli.emit`) -- the report, a screen, a warning quoting a file or a
    model -- applied where the line is printed, never to what a verifier
    checks or a model reads."""
    return text.translate(_CONTROL_TRANSLATE)


def emit(*values: object, **options: object) -> None:
    """Every line samt prints at a terminal: `print`, each value passed
    through `printable` first, so a goal, a state file, a file name, a
    command's output or a model's words can carry no escape sequence to the
    terminal (the security review of 2026-11-25, M1). The package's one
    `print`; `tests/test_screens.py` pins that no other is called. `sep`,
    `end`, `file` and `flush` are samt's own and pass as given."""
    print(*(printable(str(value)) for value in values), **options)  # type: ignore[call-overload]


LABELS: tuple[str, ...] = ("Does", "Model", "Sent", "Cost")
"""The four items before a question, in this order (rule 3)."""

COLUMN = len(INDENT) + max(len(label) for label in LABELS) + 3
"""Where an item's text starts: the indent, the widest label, the colon and
two spaces -- column 10 -- so every item's text and every continuation
line of it align."""


@dataclass(frozen=True)
class Item:
    """One of the four items: its label (one of `LABELS`) and its text, in
    one clause or two; wrapped by `Screen.lines` under the label's column."""

    label: str
    text: str


@dataclass(frozen=True)
class Row:
    """A labelled body line -- a file name, a numbered step -- in the shape
    the report gives a path before its words: the label, then the text,
    with every continuation line aligned under the text. The column is set
    by the widest label among the rows of the same body, so the rows of
    one screen line up and a label never pushes its own text out of line."""

    label: str
    text: str


Body = tuple["str | Row", ...]
"""What a screen or a section holds under its title: plain lines, wrapped
at the indent, and rows, aligned (`body_lines`)."""


def body_lines(body: Body) -> list[str]:
    """`body` as indented lines: a plain line wrapped under the indent, a
    `Row` with its label at the indent and its text at the rows' column."""
    labels = [line.label for line in body if isinstance(line, Row)]
    column = len(INDENT) + max((len(label) for label in labels), default=0) + 2
    out: list[str] = []
    for line in body:
        if isinstance(line, Row):
            first = f"{INDENT}{line.label}".ljust(column)
            out.extend(wrap(line.text, indent=" " * column, first=first))
        else:
            out.extend(wrap(line))
    return out


@dataclass(frozen=True)
class Screen:
    """A title, a body and the question last (rule 1). `items` are the four
    of rule 3 when the screen comes before a paid run, else empty; `body`
    is any other indented line or `Row`, given already in the user's words
    and wrapped here; `question` is printed last, as given, and is the one
    line that may not be indented -- it is an `input()` prompt."""

    title: str
    items: tuple[Item, ...] = ()
    body: Body = ()
    question: str | None = None

    def lines(self) -> tuple[str, ...]:
        """The screen as lines, none wider than `WIDTH` unless one word is."""
        out = [self.title]
        for item in self.items:
            first = f"{INDENT}{item.label}:".ljust(COLUMN)
            out.extend(wrap(item.text, indent=" " * COLUMN, first=first))
        out.extend(body_lines(self.body))
        if self.question is not None:
            out.append(self.question)
        return tuple(out)

    def render(self) -> str:
        return "\n".join(self.lines())


@dataclass(frozen=True)
class Section:
    """A titled block after the run (`Created`, `Next`, `The agents`,
    `Result`): the title at column 0 and each line indented, wrapped, a
    `Row` aligned. The order of the lines is the caller's (rule 2: the most
    important first); nothing is sorted here."""

    title: str
    body: Body = ()

    def lines(self) -> tuple[str, ...]:
        return (self.title, *body_lines(self.body))

    def render(self) -> str:
        return "\n".join(self.lines())


def wrap(text: str, indent: str = INDENT, first: str | None = None) -> list[str]:
    """`text` as lines no wider than `WIDTH`, broken between words only: the
    first line starts with `first` (`indent` when None), the rest with
    `indent`. A path or a model id longer than the width stays whole. Where
    it broke is noted while a pane listens (`noting`); what it returns is
    the same either way."""
    lines = textwrap.wrap(
        text,
        width=WIDTH,
        initial_indent=indent if first is None else first,
        subsequent_indent=indent,
        break_long_words=False,
        break_on_hyphens=False,
    )
    breaks: Breaks | None = getattr(_listening, "breaks", None)
    if breaks is not None and lines:
        breaks.starts.add(lines[0])
        breaks.ends.add(lines[-1])
        breaks.broken.update(zip(lines, lines[1:]))
    return lines


@dataclass
class Breaks:
    """Where `wrap` broke a command's lines while it ran in a window's pane:
    each line it broke off, beside the line before it, and the first line of
    each text it was handed. Found while step 9 of the plan
    was built: two sentences of a result section stand under one column, and
    when the first is long enough at `WIDTH` that the second's first word
    would not have fitted on it, the text looks exactly like one sentence
    `wrap` broke -- so the pane, putting broken lines back together for its
    own width, joined `1 approved, 1 deleted` to `Recorded in ...`. These
    sets are what the text cannot say. Nothing printed changes: a terminal
    never listens."""

    broken: set[tuple[str, str]] = field(default_factory=set)
    starts: set[str] = field(default_factory=set)
    ends: set[str] = field(default_factory=set)
    """The last line of each text `wrap` was handed: nothing it broke follows
    it (found 2026-11-12: the draft's note `... c asks for a test of each
    thing.` ended a wrapped text, and the title said after it, `Left out of
    the draft`, was joined to it because its first word would not have fit)."""

    def joins(self, line: str, following: str) -> bool | None:
        """True when `wrap` broke `following` off `line`, False when it began
        a text of its own there or `line` ended one, None when `wrap` never
        made either."""
        if (line, following) in self.broken:
            return True
        if following in self.starts or line in self.ends:
            return False
        return None


_listening = threading.local()


@contextmanager
def noting(breaks: Breaks) -> Iterator[Breaks]:
    """While a command's body runs on this thread for a pane: `wrap` notes
    where it breaks into `breaks`, which the pane reads to reflow."""
    _listening.breaks = breaks
    try:
        yield breaks
    finally:
        del _listening.breaks


_QUOTED = re.compile(r"`[^`]*`")


def overwide(line: str) -> bool:
    """Is `line` wider than the width without the excuse rule 10 allows?
    A line is excused when one whole word -- a path, a model id, or one
    backtick-quoted command such as `` `samt setup C:\\a long\\path` `` --
    accounts for the overrun: the line without that word fits."""
    if len(line) <= WIDTH:
        return False
    words = [*_QUOTED.findall(line), *line.split()]
    return not any(len(line) - len(word) <= WIDTH for word in words)


# --- numbers, money and dates (rule 9) -------------------------------------------


def count(number: int) -> str:
    """A count with a separator at every thousand: `74,445`."""
    return f"{number:,}"


def money(usd: float) -> str:
    """Money in prose: `$0.04`, `$1.90`; under a cent, the words. The exact
    figure stays in the ledger file and the spend table's four decimals."""
    if usd < 0.005:
        return "under a cent" if usd > 0 else "$0.00"
    return f"${usd:.2f}"


def ceiling(usd: float) -> str:
    """A most-it-can-cost figure: rounded up to the cent, so a ceiling never
    reads lower than it is and never as free (`$0.01` for anything under)."""
    cents = -(-int(round(usd * 100_000)) // 1_000)  # up, from a figure rounded to a thousandth of a cent
    return f"${max(cents, 1 if usd > 0 else 0) / 100:.2f}"


def cost_line(
    *,
    priced: str,
    spent: float,
    limit: float | None = None,
    typical: float | None = None,
    most: float | None = None,
    each: bool = False,
    unpriced: str = "",
) -> str:
    """The `Cost:` item before a paid run (rule 3): what it typically costs
    and the most it can, when a price is known; which source prices it
    (`priced`, the ledger's words); and today's spend, against the limit
    when there is one, with the day's calls nothing priced (`unpriced`, the
    ledger's parenthesis). `each` says the ceiling is per call, for a
    session whose number of calls the person decides. Replaced the price
    line's `today $0.0009 so far` on `samt .`, the draft and `samt seal` on
    2026-10-24 (step 5 of the plan)."""
    figures = []
    if typical is not None:
        figures.append(f"typically {money(typical)}")
    if most is not None:
        figures.append(f"at most {ceiling(most)}{' a call' if each else ''}")
    head = ", ".join([*figures, priced])
    line = f"{head}; today {money(spent)} so far"
    if limit is not None:
        line += f" of ${limit:.2f}"
    if unpriced:
        line += f" ({unpriced})"
    return line


ZONE: tzinfo | None = None
"""The zone a moment is shown in: None is this machine's own (decided
2026-10-26: a UTC time with a `Z` showed a user tomorrow's date or the
wrong hour). The tests pin it to UTC, so no string depends on where they
run. Only a screen converts: what is stored, and what a model reads,
stays UTC."""


def _local(stamp: str) -> datetime | None:
    try:
        at = datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return at.replace(tzinfo=timezone.utc).astimezone(ZONE)


def moment(stamp: str) -> str:
    """`2026-10-21T09:15:02Z` as `2026-10-21 02:15` on a machine seven hours
    west of UTC: the stored instant in this machine's time. A stamp that
    does not parse is shown as stored, cut to the minute."""
    at = _local(stamp)
    return at.strftime("%Y-%m-%d %H:%M") if at is not None else f"{stamp[:10]} {stamp[11:16]}Z"


def day(stamp: str) -> str:
    """The date of a stored instant, in this machine's time (`moment`'s rule)."""
    at = _local(stamp)
    return at.strftime("%Y-%m-%d") if at is not None else stamp[:10]


def plural(number: int, word: str, many: str | None = None) -> str:
    """`1 attempt`, `2 attempts`; `many` for a word that does not take an s."""
    return f"{count(number)} {word if number == 1 else (many or word + 's')}"


# --- a paragraph typed at a prompt -------------------------------------------------

class Cancelled(EOFError):
    """Escape at a question in the window, or the window closing on one: end
    of input, so every question that reads `EOFError` as a non-answer reads
    this one the same; and a person who stopped, which is the one thing a
    paragraph must tell apart from a terminal's end of input."""


def paragraph(ask: Callable[[str], str], waiting: Callable[[], bool] | None = None) -> str:
    """One Enter answers (the plan, item 3, decided
    2026-11-04): the first line after `> `, then, with no prompt, only the
    lines already waiting (`waiting`: the rest of a paste, at a terminal
    `typed_ahead`), so a pasted paragraph arrives whole; it ends when nothing
    waits, at an empty line or at end of input. The lines are joined with a
    line ending and stripped. An empty first line is an empty answer, which
    each caller reads as before. `Cancelled` is raised through: what was
    typed before it is not an answer, and would be sent as one.

    An empty line inside a paste -- one with more of the paste still waiting
    -- is kept, so a pasted issue's paragraphs and code arrive as one answer
    (a trial of 2026-11-21: the first blank line of a GitHub issue ended the
    description and the rest answered the questions after it); an empty line
    with nothing waiting ends it.

    In the window nothing is ever waiting (`Bridge.talk`) and the field
    keeps a pasted paragraph's line breaks in its one line as `PASTE_BREAK`,
    given back as line breaks when it is answered (`AnswerField._on_paste`),
    so the first line is the answer. At a terminal, a paste that arrives
    slower than its first line is read ends at the lines that had arrived,
    and the rest is read by the next question, as a terminal's buffer always
    has it."""
    waiting = waiting or typed_ahead
    lines: list[str] = []
    prompt = "> "
    while True:
        try:
            line = ask(prompt)
        except Cancelled:
            raise
        except EOFError:
            break
        if not line.strip():
            if lines and waiting():
                lines.append("")
                prompt = ""
                continue
            break
        lines.append(line.rstrip())
        if not waiting():
            break
        prompt = ""
    return "\n".join(lines).strip()


PASTE_BREAK = "⏎"
"""A pasted line break as the window's one-line field holds it: shown
between the paste's lines, and a line break again in the answer."""


def unbroken(line: str) -> str:
    """An answer typed in the window's field with its pasted line breaks
    given back (`PASTE_BREAK`)."""
    return line.replace(PASTE_BREAK, "\n")


def typed_ahead() -> bool:
    """Whether the terminal already holds input not yet read -- the rest of a
    paste. False off a terminal and wherever it cannot be told: the one
    function here that looks at anything outside its arguments, and it only
    looks."""
    try:
        if not sys.stdin.isatty():
            return False
        if sys.platform == "win32":
            import msvcrt

            return bool(msvcrt.kbhit())
        import select

        return bool(select.select([sys.stdin], [], [], 0)[0])
    except (OSError, ValueError, AttributeError):
        return False


# --- a y or n typed on another keyboard layout --------------------------------------

SWITCH_LAYOUT = f"{INDENT}switch the keyboard to English to answer y or n"
"""Said when the answer to a `[y/N]` or `[Y/n]` question arrives in another
script, before the same question is asked again (decided 2026-11-05,
the plan, item 21): on an Arabic layout a typed `y`
arrives as an Arabic letter, which read as no, and nothing said why."""

YES_NO = ("[y/N]", "[Y/n]")
"""The marks a yes-or-no question ends with (`setup.yes_no`'s convention)."""

WORDS_TOO = "or type what to change"
"""The draft's review is a `[y/N]` question that also takes words (`draft.REVIEW`
says this phrase): there an answer of more than one word is a change, in
whatever language the goal is written, and only one word in another script
-- a y or n on the wrong layout -- is asked again."""

ENTER_IS = (" Enter is yes", " Enter is no")
"""What a yes-or-no question says Enter does, before its mark (`setup.yes_no`)."""


def either_of(words: Sequence[str]) -> str:
    """`y or n`, `y, c or n`: the answers a choice takes, in prose."""
    words = tuple(words)
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} or {words[-1]}"


def choose(
    ask: Callable[[str], str],
    say: Callable[..., None],
    question: str,
    rows: Sequence[str],
    default: int = 0,
    letters: Sequence[str] = (),
) -> int:
    """A choice at a terminal, by the index of its row: the rows printed,
    each after its letter (or its number, without `letters`), then
    `question`. Enter alone is `default`; a row's letter or its number picks
    it; anything else is said and asked again. End of input is `EOFError`,
    as from `ask`."""
    rows, letters = tuple(rows), tuple(letter.lower() for letter in letters)
    if letters and len(letters) != len(rows):
        raise ValueError("one letter per row")
    labels = letters or tuple(f"{number}" for number in range(1, len(rows) + 1))
    for line in body_lines(tuple(Row(label, row) for label, row in zip(labels, rows))):
        say(line)
    while True:
        if letters:
            answer = ask(f"{question} Enter is {letters[default]}: ")
        else:
            answer = ask(f"{question} Enter is {default + 1}; or a number: ")
        answer = answer.strip()
        if not answer:
            return default
        if answer.lower() in letters:
            return letters.index(answer.lower())
        if answer.isdigit() and 1 <= int(answer) <= len(rows):
            return int(answer) - 1
        if letters:
            say(f"{INDENT}{either_of(letters)}, or Enter for {letters[default]}")
        else:
            say(f"{INDENT}a number from 1 to {len(rows)}")


def a_choice(question: str) -> bool:
    """Is `question` drawn as a choice in the window (screens rule 9,
    the plan): a `[y/N]` or `[Y/n]` that takes no words?"""
    return question.rstrip().endswith(YES_NO) and WORDS_TOO not in question


def choice_words(question: str) -> str:
    """A yes-or-no question as a choice says it: without its mark, and without
    what Enter does, which the row marked `▸` shows."""
    words = question.rstrip()
    for mark in YES_NO:
        words = words.removesuffix(mark).rstrip()
    for said in ENTER_IS:
        words = words.removesuffix(said).rstrip()
    return words


def other_script(answer: str) -> bool:
    """Whether `answer` holds a letter of a script that is not Latin -- Arabic,
    Cyrillic, Hebrew, Greek, any. A Latin letter with an accent is Latin; a
    combining accent is a mark of any script. A vowel mark of a script
    (`arabic_fatha`, what `shift+q` sent on an Arabic layout) counts as that
    script's."""
    import unicodedata

    for character in answer:
        if character.isascii():
            continue
        kind = unicodedata.category(character)[0]
        name = unicodedata.name(character, "")
        if kind == "L" and not name.startswith("LATIN"):
            return True
        if kind == "M" and not name.startswith("COMBINING"):
            return True
    return False


def wrong_layout(question: str, answer: str) -> bool:
    """Whether `answer` is no answer to `question`: a yes-or-no question
    (`YES_NO`) answered in another script (`other_script`). Never a yes, and
    never a no either: the person meant y or n and the layout changed it.
    Enter alone and end of input are not here: they keep their meaning. At
    a question that also takes words (`WORDS_TOO`), only one word is."""
    if not question.rstrip().endswith(YES_NO) or not other_script(answer):
        return False
    return WORDS_TOO not in question or len(answer.split()) == 1


def in_latin(ask: Callable[[str], str], say: Callable[[str], None], question: str) -> str:
    """`ask(question)`, asked again after `SWITCH_LAYOUT` for as long as the
    answer is `wrong_layout`: the one rule for every yes-or-no question, at
    the terminal (`setup.read_line`) and in the window (`watch.Bridge.ask`).
    End of input and `Cancelled` are raised through, as `ask` raises them."""
    while True:
        answer = ask(question)
        if not wrong_layout(question, answer):
            return answer
        say(SWITCH_LAYOUT)


# --- the words every command shares (rules 6, 7 and 8) ----------------------------

DOORS: ContextVar[Mapping[str, str] | None] = ContextVar("samt_doors", default=None)
"""Where the window runs a command a line names (`watch.DOORS`), set by the
window on the worker a command's body or a tab's read runs on (item 9 of
the plan); None -- never set -- at a terminal."""


@contextmanager
def doors(places: Mapping[str, str]) -> Iterator[None]:
    """Lines said or read inside name the window's places (`door`)."""
    token = DOORS.set(places)
    try:
        yield
    finally:
        DOORS.reset(token)


def door(command: str, *, terminal: str | None = None, window: str | None = None) -> str:
    """The words a line tells a person to run `command` with: at a terminal
    `terminal` -- the line's own bytes, the command in backticks by default
    -- and in the window `window`, its `{place}` the place that runs the
    command there (`DOORS`), or the place alone. So no pane names a command
    typed in a terminal for what the window does, and no terminal screen
    changes."""
    places = DOORS.get()
    if places is None or command not in places:
        return terminal if terminal is not None else f"`{command}`"
    place = places[command]
    return place if window is None else window.format(place=place)


SAID: Mapping[str, str] = MappingProxyType(
    {
        "not_set_up": "this folder is not set up for samt: {run_setup}",
        "no_key": (
            "no key for {provider}: none in the environment and none stored\n"
            "  {store_one}, or set {variable}"
        ),
        "needs_terminal": "samt {command} spends money and asks first, so it needs a person at a terminal",
        "paused": "paused: nothing automatic runs until {resume}",
        "not_run": "not run; nothing spent",
        "nothing_to_do": "{file}: nothing to do",
    }
)
"""One situation, one message (rule 7): the messages every command shares,
printed through `said`. `not_set_up` and `no_key` are the two every paid
door prints today, through `proposer.no_model` and `proposer.missing_key`;
`nothing_to_do` is `samt init`'s and `samt sync`'s since step 3 (the
init and sync screens); the other three are the words each command takes
as its screen is converted (the plan, Part 4)."""


def said(key: str, **fields: object) -> str:
    """The message for `key`, its fields filled. A key not in the table is a
    bug, not a message. The command a message tells a person to run is
    filled through `door`: in the window, the place that runs it."""
    root = fields.get("root")
    doors_ = {
        "run_setup": door("samt setup", terminal=f"run `samt setup {root}`", window="answer setup's questions first ({place})"),
        "store_one": door(
            "samt setup", terminal=f"run `samt setup {root}` at a terminal to store one", window="store one on {place}"
        ),
        "resume": door("samt resume", window="it is resumed ({place})"),
    }
    return SAID[key].format(**{**doors_, **fields})


def warning(text: str) -> str:
    """A warning as it stands alone on stderr: `samt: warning: ` and the
    text. Only for a real problem the user did not ask for and should look
    at now (rule 6); a dropped finding, a merged claim or a piece of
    information is a body line of its section, never this."""
    return f"{PREFIX}warning: {text}"


WARNINGS: tuple[str, ...] = ()
"""Every warning text, by its constant, once a command's screen is
converted: the test over `warning:` strings in the source counts those
outside this module and lets the count only fall (rule 6). Empty until
the first conversion brings its warnings here."""


NEVER_ON_SCREEN: Mapping[str, str] = MappingProxyType(
    {
        "pair": "these agents and their judge",
        "standing": "how it did on the sample projects; measured / not measured",
        "row": "provider",
        "gate": "kept by code / dropped by code",
        "derived block": "the part of PROJECT_STATE.md samt keeps",
        "sealed read rule": "Claude Code file rule",
        "the checks'": "1 for the checks / none for the checks",
        "P1": "principle 1",
        "destination": "where automatic work goes",
        "off a terminal": "when no one is at the keyboard (a hook, the window, CI)",
        "proven error": "a Done line the disk disproves (and the other kinds by name)",
        "raised error": "code not as claimed (an agent's finding)",
    }
)
"""The words that may not reach a screen or a `--help` text, and what is
said instead (rule 8). Model text is shown as the model wrote it; a
prompt a model reads is not a screen."""

_WORDS = {
    word: re.compile(r"(?<![\w-])" + re.escape(word) + (r"(?![\w-])" if not word.endswith("'") else r"(?!\w)"), re.IGNORECASE)
    for word in NEVER_ON_SCREEN
}


def banned(text: str) -> list[str]:
    """The entries of `NEVER_ON_SCREEN` found in `text` as whole words
    (`row` in "a row of the table", not in "arrow" or "rows"; `pair`, not
    "paired" or "repair"), for the vocabulary test."""
    return [word for word, pattern in _WORDS.items() if pattern.search(text)]


def prefixed(lines: Iterable[str]) -> list[str]:
    """The lines that carry the standalone prefix, for the shape test: in a
    screen none may; in a refusal only the first does."""
    return [line for line in lines if line.startswith(PREFIX)]
