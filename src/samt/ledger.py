"""The ledger: every model call and every command Samt ran, with its cost, outside the repo.

Protection 6 of the consent boundary (CLAUDE.md): whatever spends money or
runs code leaves one line here — a proposal, a chat turn, the doctor's probe,
a test command — with what the provider counted and what it said the call
cost. `samt history --spend` reads it back, and the daily limit of Automatic
mode is counted in it. An investigation (`samt . --deep`) leaves one line per
model call, as it returns, and one per file tool call (`read`): the tool, what
it was aimed at, how many bytes came back, and the refusal if there was one --
never the text. A `read` costs nothing and is not a model call. Three rules:

**Beside the trust file, never in `.samt/`.** If the ledger lived inside the
project, anything working there — a coding agent included — could reset the
day's spend by deleting a directory, and protection 4 would be defeatable from
inside the repo. One file per project under `<config>/samt/spend/`, named by a
hash of the project's key, appended line by line.

**The provider's price, never a table.** `cost` is what the provider attached
to the call (OpenRouter's `usage.cost`, asked for with `usage.include`; no
other row of the providers table sends one); a call that came back unpriced
is recorded with `cost: null` and counted as *unknown*. `allowed` refuses
automatic paid work for the rest of the local day when any call is unknown:
a total that might be short is not a total. And it refuses *before* the
call on a provider whose table row says it sends no price (`unpriced`, the
row's name, passed by every caller): the first unpriced call of a day would
otherwise be made under a limit it could never count toward. A price the
user types is planned (the plan, piece 2); until it
lands, Automatic mode is OpenRouter's, and the refusal says so. Typed work
is never gated in `allowed`; `permit` is the one question every paid call
asks first — typed at a terminal, it goes; from a process with no terminal
it is an automatic action and `allowed` decides (protection 8).

**No verdict.** A line names a model, a command, counts and money; nothing a
verdict could ride in on. The pipeline never reads it, and nothing here reads
the pipeline: this module imports `trust` for the directory and nothing else
of Samt.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import trust
from samt.trust import NO_LIMIT, Consent

DIRECTORY = "spend"
SUFFIX = ".jsonl"
KEEP_DAYS = 90
"""Lines older than this are dropped on the next append."""

Kind = Literal["propose", "chat", "probe", "draft", "seal", "investigate", "command", "read"]

FREE = ("command", "read")
"""The kinds that are not model calls: a command Samt ran, a file tool call
an investigation made. Neither has a price, so neither may ever read as an
unpriced model call -- one of those stops automatic paid work for the day."""
Source = Literal["cli", "watch", "mcp", "doctor", "hook"]

_AT = "%Y-%m-%dT%H:%M:%SZ"
_AT_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"


class Call(BaseModel):
    """One line of the ledger: a model call or a command, and what it cost."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at: str = Field(pattern=_AT_PATTERN)
    """UTC, to the second. Days are counted in the user's local calendar."""

    project: str
    """`trust.key` of the project, so a line says which folder it was about."""

    kind: Kind
    source: Source
    model: str | None = None
    tokens: dict[str, int] | None = None
    cost: float | None = None
    """USD, as the provider reported it; None when it did not."""

    argv: tuple[str, ...] | None = None
    exit_code: int | None = None
    seconds: float | None = None
    retry: bool = False
    """A command's second run, after its first failed (`verifier.run_with_retry`).
    Each attempt is a line of its own; a line written before this field parses
    as a first run."""

    probe: str | None = None
    """Set on a command a load-bearing probe ran on a copy of the project:
    what that run was probing -- `baseline`, `def login in src/auth.py`,
    `src/auth.py withheld`. Still `kind="command"`: it is the user's tests
    running, counted with the rest, and never a model call. None on every
    other line, and on any line written before the field."""

    sealed: str | None = None
    """Set on a run of a sealed test on a copy of the project: the test's
    id, which says nothing about the test. Still `kind="command"`."""

    tool: str | None = None
    """On a `read` line: which of an investigation's tools ran --
    `read_file`, `search`, `list_dir`."""

    target: str | None = None
    """On a `read` line: what the tool was aimed at -- the listed path, or
    the model's own string made printable and capped (`reads.neutral`).
    Never file text."""

    size: int | None = None
    """On a `read` line: the bytes of text the tool returned to the model."""

    refused: str | None = None
    """On a `read` line: the fixed reason nothing was served, when the tool
    refused."""


@dataclass(frozen=True)
class Day:
    """One local calendar day's totals."""

    day: str
    calls: int
    commands: int
    tokens_in: int
    tokens_out: int
    spent: float
    """The sum of the prices the provider sent."""

    unknown: int
    """Model calls that came back unpriced; while one exists the day's total is a floor."""

    reads: int = 0
    """File tool calls an investigation made. Counted apart: not model calls,
    not commands."""


# --- where ----------------------------------------------------------------------


def directory() -> Path:
    return trust.config_dir() / DIRECTORY


def file(root: Path) -> Path:
    digest = hashlib.sha256(trust.key(root).encode("utf-8")).hexdigest()[:16]
    return directory() / f"{digest}{SUFFIX}"


# --- writing ----------------------------------------------------------------------


def call(
    root: Path,
    kind: Kind,
    *,
    source: Source,
    model: str | None = None,
    tokens: dict[str, int] | None = None,
    cost: float | None = None,
    argv: tuple[str, ...] | None = None,
    exit_code: int | None = None,
    seconds: float | None = None,
    retry: bool = False,
    probe: str | None = None,
    sealed: str | None = None,
    tool: str | None = None,
    target: str | None = None,
    size: int | None = None,
    refused: str | None = None,
    now: datetime | None = None,
) -> Call:
    """A line, stamped now (UTC) and keyed to `root`."""
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return Call(
        at=at.strftime(_AT),
        project=trust.key(root),
        kind=kind,
        source=source,
        model=model,
        tokens=tokens,
        cost=cost,
        argv=argv,
        exit_code=exit_code,
        seconds=None if seconds is None else round(seconds, 3),
        retry=retry,
        probe=probe,
        sealed=sealed,
        tool=tool,
        target=target,
        size=size,
        refused=refused,
    )


def append(root: Path, entry: Call, *, keep_days: int = KEEP_DAYS, now: datetime | None = None) -> str | None:
    """Add one line. Never raises: a ledger that could not be written is a note
    for the user, and every verdict and exit code stays exactly as it was."""
    where = file(root)
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        with where.open("ab") as handle:
            handle.write(entry.model_dump_json().encode("utf-8") + b"\n")
    except OSError as exc:
        return f"ledger not written: {exc}"
    return _prune(where, keep_days, now or datetime.now(timezone.utc))


def _prune(where: Path, keep_days: int, now: datetime) -> str | None:
    """Drop lines older than `keep_days`, only when the first line is: the file
    is small and append-only, so this is rarely more than one read."""
    try:
        with where.open("rb") as handle:
            first = handle.readline()
        if not first or _age_days(json.loads(first).get("at", ""), now) <= keep_days:
            return None
        kept = [
            line
            for line in where.read_bytes().splitlines()
            if line.strip() and _age_days(_at_of(line), now) <= keep_days
        ]
        temp = where.with_name(f"{where.name}.{os.getpid()}.tmp")
        temp.write_bytes(b"".join(line + b"\n" for line in kept))
        os.replace(temp, where)
    except (OSError, ValueError):
        return None  # pruning is a courtesy; the line is already written
    return None


def _at_of(line: bytes) -> str:
    try:
        return str(json.loads(line).get("at", ""))
    except ValueError:
        return ""


def _age_days(at: str, now: datetime) -> float:
    try:
        then = datetime.strptime(at, _AT).replace(tzinfo=timezone.utc)
    except ValueError:
        return 0.0  # an unreadable stamp is kept, not guessed old
    return (now - then).total_seconds() / 86400


# --- reading ----------------------------------------------------------------------


def read(root: Path) -> tuple[list[Call], int]:
    """Every readable line, oldest first, and how many lines were not."""
    try:
        raw = file(root).read_bytes()
    except OSError:
        return [], 0
    entries: list[Call] = []
    skipped = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            entries.append(Call.model_validate_json(line))
        except ValidationError:
            skipped += 1
    return entries, skipped


def local_day(at: str) -> str:
    """The user's calendar day a UTC stamp falls on, as `YYYY-MM-DD`."""
    return datetime.strptime(at, _AT).replace(tzinfo=timezone.utc).astimezone().date().isoformat()


def by_day(entries: list[Call]) -> list[Day]:
    """Totals per local day, oldest first."""
    buckets: dict[str, list[Call]] = {}
    for entry in entries:
        buckets.setdefault(local_day(entry.at), []).append(entry)
    return [_total(day, lines) for day, lines in sorted(buckets.items())]


def _total(day: str, lines: list[Call]) -> Day:
    model_calls = [line for line in lines if line.kind not in FREE]
    return Day(
        day=day,
        calls=len(model_calls),
        commands=sum(1 for line in lines if line.kind == "command"),
        tokens_in=sum((line.tokens or {}).get("in", 0) for line in model_calls),
        tokens_out=sum((line.tokens or {}).get("out", 0) for line in model_calls),
        spent=sum(line.cost for line in model_calls if line.cost is not None),
        unknown=sum(1 for line in model_calls if line.cost is None),
        reads=sum(1 for line in lines if line.kind == "read"),
    )


def today(root: Path, now: datetime | None = None) -> Day:
    """The current local day's totals for `root`; all zeros when nothing was spent."""
    stamp = (now or datetime.now(timezone.utc)).astimezone().date().isoformat()
    entries, _ = read(root)
    lines = [entry for entry in entries if local_day(entry.at) == stamp]
    return _total(stamp, lines)


# --- the gate ---------------------------------------------------------------------


def unpriced_reason(provider: str) -> str:
    """Why automatic paid work is refused on a provider that sends no price:
    said before the call, with what still goes and what is planned."""
    return (
        f"the provider ({provider}) sends no price with its responses, so a call there "
        "could not be counted against the daily limit; automatic paid work on it is "
        "refused until Samt can take a typed price (planned, not built) -- a run typed "
        "at a terminal still goes"
    )


def allowed(consent: Consent, day: Day, *, unpriced: str | None = None) -> tuple[bool, str | None]:
    """May *automatic* paid work happen now? (yes/no, and why not.)

    Typed work is never asked here. No for anything but Automatic mode, for a
    pause, for a limit reached, for a provider that sends no price
    (`unpriced` names it: the call would be the day's first unknown, made
    under a limit it cannot count toward), and for a day with an unpriced
    call — a total that might be short cannot be held against a limit, so
    the day is over.
    """
    if consent.paused:
        return False, "paused -- `samt resume` to continue"
    if consent.mode != "automatic":
        return False, f"{consent.mode} mode: nothing paid runs on its own"
    limit = consent.daily_limit_usd
    if limit is None:
        return False, NO_LIMIT
    if unpriced:
        return False, unpriced_reason(unpriced)
    if day.unknown:
        calls = "call" if day.unknown == 1 else "calls"
        return False, (
            f"the provider sent no price for {day.unknown} model {calls} today; "
            "automatic paid work resumes tomorrow"
        )
    if day.spent >= limit:
        return False, (
            f"today's ${dollars(day.spent)} reached the ${limit:.2f} daily limit; "
            "automatic paid work resumes tomorrow"
        )
    return True, None


NO_TERMINAL = "no terminal, so this model call is an automatic action"
HOW_TO_ALLOW = "run it at a terminal, or choose Automatic mode with a daily limit there (samt setup)"


def permit(
    consent: Consent, day: Day, *, terminal: bool, unpriced: str | None = None
) -> tuple[bool, str | None]:
    """May *this* paid call happen now? The one question every model call
    asks first (protection 8).

    Typed at a terminal, yes: a person's act is never blocked. From a process
    with no terminal -- a script, a coding agent's shell, an MCP client --
    Samt cannot tell a person from an agent, so the call is an automatic
    action and `allowed` decides; a no carries the reason and how to allow
    it, so the refusal is never a mystery. `unpriced` is the provider's name
    when its row sends no price, and `allowed`'s refusal then.
    """
    if terminal:
        return True, None
    ok, why = allowed(consent, day, unpriced=unpriced)
    if ok:
        return True, None
    return False, f"{NO_TERMINAL}, and {why}; {HOW_TO_ALLOW}"


# --- words ------------------------------------------------------------------------


def dollars(value: float) -> str:
    """Enough decimals that a small call never reads as free: `0.0009`, `0.000044`, `1.5`."""
    text = f"{value:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


def price_line(
    model: str, day: Day, consent: Consent, *, calls: int = 1, up_to: bool = False, via: str | None = None
) -> str:
    """What to say before a model call: the model, where it goes (`via`: the
    provider and its base URL, `providers.Selection.wire`), how many calls,
    and what today has already cost -- against the limit when there is one.
    `up_to` is for a run whose count is a ceiling and not a fact (an
    investigation): the line must not promise more calls than may be made,
    or fewer."""
    plural = "" if calls == 1 else "s"
    most = "up to " if up_to else ""
    where = f" via {via}" if via else ""
    line = f"calling {model}{where}: {most}{calls} model call{plural}; today ${dollars(day.spent)} so far"
    if consent.daily_limit_usd is not None:
        line += f" of ${consent.daily_limit_usd:.2f}"
    if day.unknown:
        line += f" ({day.unknown} unpriced)"
    return line


def render_days(root: Path, days: list[Day], skipped: int = 0) -> str:
    """`samt history --spend`: one row per local day, oldest first."""
    if not days:
        return f"no model calls or commands recorded for {Path(root).resolve()}\n(ledger: {file(root)})\n"
    header = f"{'day':<10}  {'calls':>5}  {'commands':>8}  {'tokens in/out':>16}  {'cost':>10}  unpriced"
    rows = [header]
    for day in days:
        rows.append(
            f"{day.day:<10}  {day.calls:>5}  {day.commands:>8}  "
            f"{f'{day.tokens_in}/{day.tokens_out}':>16}  {'$' + dollars(day.spent):>10}  "
            f"{day.unknown if day.unknown else ''}"
        )
    total = sum(day.spent for day in days)
    rows.append(f"{'total':<10}  {sum(d.calls for d in days):>5}  {sum(d.commands for d in days):>8}  {'':>16}  {'$' + dollars(total):>10}")
    looked = [day for day in days if day.reads]
    if looked:
        # Apart from the table: a read is neither a call nor a command, and
        # most ledgers hold none.
        each = ", ".join(f"{day.day} {day.reads}" for day in looked)
        rows.append(f"(file reads by an investigation, not model calls: {each})")
    if skipped:
        rows.append(f"({skipped} unreadable line{'s' if skipped != 1 else ''} skipped)")
    rows.append(f"(ledger: {file(root)}; keeps {KEEP_DAYS} days)")
    return "\n".join(rows) + "\n"
