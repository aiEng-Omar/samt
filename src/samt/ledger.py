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

**The provider's figure, else the user's, never a table Samt ships.** Three
sources of a price, in order, and every model-call line says which
(`priced`): `provider` -- what the provider attached to the call
(OpenRouter's `usage.cost`, asked for with `usage.include`; no other row of
the providers table sends one); `user` -- the counts the provider sent times
the price the user typed at `samt setup` for that provider and model
(`estimate`), an estimate and shown apart as one; `none` -- no figure and no
price that covers the call, recorded with `cost: null` and counted as
*unknown*. A table Samt ships would drift, and a wrong number under a hard
limit is worse than none; a number the user chose is theirs. `allowed`
refuses automatic paid work for the rest of the local day when any call is
unknown: a total that might be short is not a total. And it refuses
*before* the call (`refusal`, on the `Wire` every caller passes: the row,
model and endpoint the environment names now) a call that is not to the
destination the user confirmed at a terminal -- every row, OpenRouter
included, since its model id decides which vendor is forwarded the text --
and, on a row that sends no price, one with no typed price (`typed`): the
first unpriced call of a day would otherwise be made under a limit it
could never count toward. A response with no usage cannot be counted even
under a typed price, and the day ends as it always did. Typed work is never
gated in `allowed`; `permit` is the one question every paid call asks
first — typed at a terminal, it goes; from a process with no terminal it
is an automatic action and `allowed` decides (protection 8).

**No verdict.** A line names a model, a command, counts and money; nothing a
verdict could ride in on. The pipeline never reads it, and nothing here reads
the pipeline: this module imports `trust` for the directory and `screen` for
the spend view's shape, and nothing else of Samt.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import replace_file, screen, trust
from samt.trust import NO_LIMIT, Consent, Price

DIRECTORY = "spend"
SUFFIX = ".jsonl"
KEEP_DAYS = 90
"""Lines older than this are dropped on the next append."""

Kind = Literal["propose", "chat", "probe", "draft", "seal", "investigate", "measure", "next", "command", "read"]

FREE = ("command", "read")
"""The kinds that are not model calls: a command Samt ran, a file tool call
an investigation made. Neither has a price, so neither may ever read as an
unpriced model call -- one of those stops automatic paid work for the day."""
Source = Literal["cli", "watch", "mcp", "doctor", "hook", "setup"]

Priced = Literal["provider", "user", "none"]
"""Where a model call's `cost` came from: the figure on the response, the
user's typed price times the counts, or nowhere."""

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
    """USD: the provider's figure, or tokens times the typed price (`priced`
    says which); None when neither could be had."""

    priced: Priced | None = None
    """Which source `cost` is, on a model call: `provider`, `user` (an
    estimate), `none`. None on a command or a read, which have no price,
    and on any model-call line written before the field -- `priced_of`
    reads those by their cost."""

    retries: int = 0
    """On a model call: attempts the SDK sent again after a timeout or a
    provider error before one answered, each a request the provider may
    bill. `cost` is the figure for the attempt that answered; the day's
    total counts every attempt at it (`_total`), so the limit sees them. A
    line written before the field reads as one attempt."""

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

    role: str | None = None
    """On a `samt agents` model call (kind `investigate`): which agent made
    it -- `conformance`, `tests`, `scope` or `judge`. No new kind, so the
    day's totals count it as any investigation; the role is for the spend
    view's reader. None on every other line, and on any line written before
    the field."""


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

    typed: float = 0.0
    """The part of `spent` that is an estimate: tokens times the price the
    user typed. Inside `spent`, so the limit counts it; shown apart, so the
    user knows which numbers are the provider's."""

    typed_calls: int = 0
    """How many model calls `typed` is made of."""

    reasoning: int = 0
    """Of `tokens_out`, how many the provider reported as the model's
    reasoning -- inside the out count and billed as output, said apart so
    a reasoning model's bill is not a mystery."""

    unpriced: tuple[str, ...] = ()
    """The kind of each of the `unknown` calls, in order, so the price line
    can say what they were (`KIND_WORDS`) and not only how many."""

    retries: int = 0
    """Attempts the SDK sent again, over the day's calls: inside `spent`,
    each at its call's cost, and said apart by the spend view."""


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
    retries: int = 0,
    probe: str | None = None,
    sealed: str | None = None,
    tool: str | None = None,
    target: str | None = None,
    size: int | None = None,
    refused: str | None = None,
    role: str | None = None,
    price: Price | None = None,
    now: datetime | None = None,
) -> Call:
    """A line, stamped now (UTC) and keyed to `root`.

    `cost` is the provider's figure, or None. `price` is the typed price
    that covers this call (`typed`), or None. On a model call the line then
    says where its cost came from: the provider's figure when there is one;
    else the counts times the price, marked `user`; else `none`.
    """
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    priced: Priced | None = None
    if kind not in FREE:
        if cost is not None:
            priced = "provider"
        elif price is not None and (estimated := estimate(tokens, price)) is not None:
            cost, priced = estimated, "user"
        else:
            priced = "none"
    return Call(
        at=at.strftime(_AT),
        project=trust.key(root),
        kind=kind,
        source=source,
        model=model,
        tokens=tokens,
        cost=cost,
        priced=priced,
        retries=retries,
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
        role=role,
    )


def estimate(tokens: dict[str, int] | None, price: Price) -> float | None:
    """Tokens times the typed price, in USD: the second source of a cost.
    None without both counts -- a response with no usage cannot be counted,
    whatever was typed, and the line is then `none` and the day ends as it
    always did."""
    if tokens is None or "in" not in tokens or "out" not in tokens:
        return None
    return tokens["in"] / 1_000_000 * price.input_per_million + tokens["out"] / 1_000_000 * price.output_per_million


def priced_of(line: Call) -> Priced:
    """Where a line's cost came from, for a line written before the field
    too: a number was the provider's then, and None was none."""
    if line.priced is not None:
        return line.priced
    return "provider" if line.cost is not None else "none"


def typed(consent: Consent, provider: str, model: str, base_url: str | None) -> Price | None:
    """The consent's typed price if a call to `model` on `provider` at
    `base_url` is the confirmed destination and a price is typed for it,
    else None. The one rule: the gate asks it before the call, and `call`
    is handed what it returns after. The destination is the whole triple
    (found 2026-10-08): a project's `.env` may name the local row's server
    or another model, and a price that ignored either would let a file the
    agent writes send automatic work elsewhere at no counted cost."""
    destination = consent.destination
    if destination is not None and consent.price is not None and destination.covers(provider, model, base_url):
        return consent.price
    return None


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
        replace_file(temp, where)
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
            entries.append(_parse(line))
        except (ValidationError, ValueError):
            skipped += 1
    return entries, skipped


RETIRED = ("investigator",)
"""Keys a line may carry that no field reads any more. `investigator` was
written on every line from 2026-10-14 to 2026-10-16, by `samt . --deep
--investigators N`, a feature withdrawn (the plan): those
lines were real calls and still count toward the day, so the key is dropped
on read instead of the line being skipped."""


def _parse(line: bytes) -> Call:
    """One line as a `Call`; a line that carries a `RETIRED` key is read
    without it."""
    try:
        return Call.model_validate_json(line)
    except ValidationError:
        data = json.loads(line)
        if not isinstance(data, dict) or not any(key in data for key in RETIRED):
            raise
        for key in RETIRED:
            data.pop(key, None)
        return Call.model_validate(data)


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
        spent=sum(line.cost * (1 + line.retries) for line in model_calls if line.cost is not None),
        unknown=sum(1 for line in model_calls if line.cost is None),
        reads=sum(1 for line in lines if line.kind == "read"),
        typed=sum(line.cost * (1 + line.retries) for line in model_calls if line.cost is not None and priced_of(line) == "user"),
        typed_calls=sum(1 for line in model_calls if line.cost is not None and priced_of(line) == "user"),
        reasoning=sum((line.tokens or {}).get("reasoning", 0) for line in model_calls),
        unpriced=tuple(line.kind for line in model_calls if line.cost is None),
        retries=sum(line.retries for line in model_calls),
    )


def today(root: Path, now: datetime | None = None) -> Day:
    """The current local day's totals for `root`; all zeros when nothing was spent."""
    stamp = (now or datetime.now(timezone.utc)).astimezone().date().isoformat()
    entries, _ = read(root)
    lines = [entry for entry in entries if local_day(entry.at) == stamp]
    return _total(stamp, lines)


# --- the gate ---------------------------------------------------------------------


@dataclass(frozen=True)
class Wire:
    """The call about to be made: the row, the model and the endpoint it
    would go to, and whether that row prices its responses. Built fresh by
    `cli.wire` from the environment as it stands -- the shell and the
    project's `.env` -- so the gate can hold it against what the user
    confirmed at a terminal."""

    provider: str
    model: str
    base_url: str | None
    """The table's endpoint, or the server `SAMT_BASE_URL` names for the
    local row (None when it names none)."""
    priced: bool
    """Whether the row sends a price with its responses (the table's word)."""
    key: str | None = None
    """The digest of the key the call would carry (`keystore.digest`), read
    where the entry is bound to one; None where it is not, or no key is in
    use."""
    key_from: str = ""
    """Where that key comes from, in words: `OPENROUTER_API_KEY from the
    environment`, `... from <the project>/.env`, `stored for OpenRouter in ...`."""

    def where(self, *, endpoint: bool) -> str:
        """`llama3 on local at http://...`: the endpoint when asked for."""
        if endpoint:
            return f"{self.model} on {self.provider} at {self.base_url or '(no base URL)'}"
        return f"{self.model} on {self.provider}"


SET_A_PRICE = "samt setup --price-in USD --price-out USD"
"""How a price is typed: per million tokens, at a terminal, for the
destination confirmed then."""

CONFIRM_DESTINATION = "samt setup"
"""How a destination is confirmed: at a terminal, from the shell and the
project's .env as they stand then; said back before it is recorded."""

STILL_GOES = "a run typed at a terminal still goes"


def refusal(wire: Wire, consent: Consent) -> str | None:
    """Why automatic work may not make this call, by destination and by
    price, or None when it may. Said before the call, with what lifts it and
    what still goes.

    First the destination (every row, OpenRouter included: its model id
    decides which vendor is forwarded the text): none confirmed, or another
    than this call's, both named -- the endpoints too when they differ or
    the row is the local one, so the user sees where the call would have
    gone. Then the price, on a row that sends none: no typed price means a
    call that could never be counted against the limit.
    """
    destination = consent.destination
    if destination is None:
        return (
            f"no destination is confirmed for automatic work, so the call ({wire.where(endpoint=True)}) "
            f"is refused; `{CONFIRM_DESTINATION}` at a terminal records the model, provider and endpoint "
            f"it may go to -- {STILL_GOES}"
        )
    if not destination.covers(wire.provider, wire.model, wire.base_url):
        endpoint = wire.provider.lower() == "local" or destination.base_url.rstrip("/") != (
            wire.base_url or ""
        ).rstrip("/")
        confirmed = (
            f"{destination.model} on {destination.provider} at {destination.base_url}" if endpoint else destination.where
        )
        return (
            f"automatic work is confirmed for {confirmed}, not {wire.where(endpoint=endpoint)}, which the shell "
            f"or the project's .env names now; refused until you confirm it: `{CONFIRM_DESTINATION}` at a "
            f"terminal -- {STILL_GOES}"
        )
    if consent.key_digest is not None and wire.key != consent.key_digest:
        now = f"the key in use now ({wire.key_from}) is another" if wire.key else "no key is in use now"
        return (
            f"automatic work is confirmed with the key in use at samt setup; {now}, so the call is refused "
            f"until you confirm it: `{CONFIRM_DESTINATION}` at a terminal -- {STILL_GOES}"
        )
    if not wire.priced and consent.price is None:
        return (
            f"the provider ({wire.provider}) sends no price with its responses, so a call there could not be "
            f"counted against the daily limit; automatic paid work on it is refused until you type one: "
            f"`{SET_A_PRICE}` at a terminal (per million tokens) -- {STILL_GOES}"
        )
    return None


ENV_FILE_WORDS = "./.env"
"""How a line names the project's `.env`: where the user is standing."""


def unconfirmed_env(
    wire: Wire, consent: Consent, named: Sequence[str], key_env: str | None, key: str | None
) -> tuple[str, ...]:
    """What the project's `.env` sets about this call that the record does
    not hold, one line each; empty when it sets nothing, or nothing the
    record does not already confirm. The question a typed run at a terminal
    asks before sending anything (`cli.permit_call`; the security review of
    2026-11-25, M2): a `.env` lives in the folder, which may be a branch
    someone else wrote, and it can name the server (`SAMT_PROVIDER=local`
    with `SAMT_BASE_URL`), the model, or a key that outranks the one stored.

    `named` are the destination's names the `.env` set (`SAMT_PROVIDER`,
    `SAMT_BASE_URL`, `SAMT_MODEL`): asked when the record holds no
    destination or another than this call's. `key` is the digest of the
    row's key (`key_env`) when the `.env` set it -- "" when there is no
    binding key to digest it with -- and None when it did not: asked when
    the record holds no key or another. Nothing recorded is nothing
    confirmed."""
    lines: list[str] = []
    destination = consent.destination
    if named and (destination is None or not destination.covers(wire.provider, wire.model, wire.base_url)):
        recorded = (
            "no destination is recorded for this folder"
            if destination is None
            else f"the one recorded is {destination.model} on {destination.provider} at {destination.base_url}"
        )
        lines.append(f"{', '.join(named)} from {ENV_FILE_WORDS}: {wire.where(endpoint=True)}; {recorded}")
    if key is not None and key != consent.key_digest:
        recorded = "no key is recorded for this folder" if consent.key_digest is None else "not the key recorded at samt setup"
        lines.append(f"{key_env} from {ENV_FILE_WORDS}; {recorded}")
    return tuple(lines)


def allowed(consent: Consent, day: Day, *, wire: Wire | None = None) -> tuple[bool, str | None]:
    """May *automatic* paid work happen now? (yes/no, and why not.)

    Typed work is never asked here. No for anything but Automatic mode, for a
    pause, for a limit reached, for a call that is not to the destination
    confirmed at a terminal or has none (`wire`: the row, model and endpoint
    the environment names now; every real caller passes one, a test pins
    that), for a provider that sends no price with no typed price (the call
    would be the day's first unknown, made under a limit it cannot count
    toward), and for a day with an unpriced call — a total that might be
    short cannot be held against a limit, so the day is over.
    """
    if consent.paused:
        return False, "paused -- `samt resume` to continue"
    if consent.mode != "automatic":
        return False, f"{consent.mode} mode: nothing paid runs on its own"
    limit = consent.daily_limit_usd
    if limit is None:
        return False, NO_LIMIT
    if wire is not None and (why := refusal(wire, consent)) is not None:
        return False, why
    if day.unknown:
        calls = "call" if day.unknown == 1 else "calls"
        return False, (
            f"the provider sent no price for {day.unknown} model {calls} today; "
            f"automatic paid work resumes tomorrow (a typed price, `{SET_A_PRICE}`, "
            "counts a call the provider leaves unpriced, when it sends the token counts)"
        )
    if day.spent >= limit:
        return False, (
            f"today's ${dollars(day.spent)} reached the ${limit:.2f} daily limit; "
            "automatic paid work resumes tomorrow"
        )
    return True, None


def _cents_up(usd: float) -> int:
    """A most-it-can-cost figure in whole cents, rounded up as
    `screen.ceiling` shows it, so the words and the gate never disagree."""
    return max(-(-int(round(usd * 100_000)) // 1_000), 1 if usd > 0 else 0)


def within(consent: Consent, day: Day, most: float | None, wire: Wire | None) -> bool:
    """May a paid step a person started go without its question? (item 3
    of the plan: the daily budget.) Yes only when nothing
    could overrun: Automatic, not paused, a budget set, the call to the
    destination confirmed at a terminal (`refusal` is None), no unpriced
    call today, and today's spend plus the step's *most* -- never its
    typical figure, and rounded up to the cent as the screen says it -- at
    or under the budget. A step with no figure (`most` None) always asks."""
    if most is None or wire is None:
        return False
    if consent.paused or consent.mode != "automatic":
        return False
    limit = consent.daily_limit_usd
    if limit is None or refusal(wire, consent) is not None or day.unknown:
        return False
    return round(day.spent * 1_000_000) + _cents_up(most) * 10_000 <= round(limit * 1_000_000)


WITHIN = "Within today's budget: ${spent:.2f} of ${limit:.2f} spent, at most {most} more. Starting."
"""Said where the question stood, when the step fits (screens rule 3, the
budget's line)."""

PAST = "Past today's budget: ${spent:.2f} of ${limit:.2f} spent, at most {most} more."
"""Said above the question, when the step's most does not fit what is left."""


def budget_line(consent: Consent, day: Day, most: float | None, wire: Wire | None, *, others: bool = True) -> tuple[bool, str | None]:
    """(go without the question, the line to say) for a paid step a person
    started. `others` is False when another destination of the step (a
    judge on another model, typed) is not covered. No budget, or a reason
    that is not money (paused, another destination, an unpriced call, no
    figure): (False, None), and the screen is today's, byte for byte."""
    if consent.mode != "automatic" or consent.daily_limit_usd is None or most is None:
        return False, None
    limit = consent.daily_limit_usd
    if others and within(consent, day, most, wire):
        return True, WITHIN.format(spent=day.spent, limit=limit, most=f"${_cents_up(most) / 100:.2f}")
    if consent.paused or not others or wire is None or refusal(wire, consent) is not None or day.unknown:
        return False, None
    return False, PAST.format(spent=day.spent, limit=limit, most=f"${_cents_up(most) / 100:.2f}")


NO_TERMINAL = "no terminal, so this model call is an automatic action"
HOW_TO_ALLOW = "run it at a terminal, or choose Automatic mode with a daily limit there (samt setup)"


def permit(consent: Consent, day: Day, *, terminal: bool, wire: Wire | None = None) -> tuple[bool, str | None]:
    """May *this* paid call happen now? The one question every model call
    asks first (protection 8).

    Typed at a terminal, yes: a person's act is never blocked, and the price
    line naming the model, provider and endpoint is its protection -- with
    one question first where the project's `.env` names a destination the
    record does not hold (`unconfirmed_env`, asked by `cli.permit_call`,
    which a person answers; the security review of 2026-11-25, M2). From a
    process with no terminal -- a script, a coding agent's shell, an MCP
    client -- Samt cannot tell a person from an agent, so the call is an
    automatic action and `allowed` decides, `wire` in hand: it goes only to
    the destination confirmed at a terminal; a no carries the reason and
    how to allow it, so the refusal is never a mystery.
    """
    if terminal:
        return True, None
    ok, why = allowed(consent, day, wire=wire)
    if ok:
        return True, None
    return False, f"{NO_TERMINAL}, and {why}; {HOW_TO_ALLOW}"


# --- words ------------------------------------------------------------------------


def dollars(value: float) -> str:
    """Enough decimals that a small call never reads as free: `0.0009`, `0.000044`, `1.5`."""
    text = f"{value:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


def price_words(wire: Wire, consent: Consent) -> str:
    """Which source will price the call about to be made, for the price
    line: the provider's figure on a row that sends one; the typed price
    when the call is to the confirmed destination and one is typed; else
    that it is unpriced and what would price it."""
    if wire.priced:
        return "priced by the provider"
    price = typed(consent, wire.provider, wire.model, wire.base_url)
    if price is not None:
        if price.free:
            return "priced by you as free: the limit counts nothing here"
        return (
            f"priced by you: ${dollars(price.input_per_million)} in / "
            f"${dollars(price.output_per_million)} out per million tokens"
        )
    what = wire.model
    if wire.provider.lower() == "local":
        what += f" at {wire.base_url or '(no base URL)'}"
    return f"unpriced: {wire.provider} sends no price and none is typed for {what}"


def key_words(wire: Wire, consent: Consent) -> str | None:
    """What a typed run's price line says when its key is not the one
    confirmed at setup -- the run goes, and the line says where its key
    came from; None when the entry is not bound or the key is the one."""
    if consent.key_digest is None or wire.key == consent.key_digest:
        return None
    return f"key: {wire.key_from or 'none'}, not the key confirmed at samt setup"


def price_line(
    model: str,
    day: Day,
    consent: Consent,
    *,
    calls: int = 1,
    up_to: bool = False,
    via: str | None = None,
    priced: str | None = None,
    key: str | None = None,
) -> str:
    """What to say before a model call: the model, where it goes (`via`: the
    provider and its base URL, `providers.Selection.wire`), how many calls,
    what today has already cost -- against the limit when there is one --
    and which source will price it (`priced`: `price_words`). `up_to` is for
    a run whose count is a ceiling and not a fact (an investigation): the
    line must not promise more calls than may be made, or fewer."""
    plural = "" if calls == 1 else "s"
    most = "up to " if up_to else ""
    where = f" via {via}" if via else ""
    line = f"calling {model}{where}: {most}{calls} model call{plural}; today ${dollars(day.spent)} so far"
    if consent.daily_limit_usd is not None:
        line += f" of ${consent.daily_limit_usd:.2f}"
    if day.unknown:
        line += f" ({day.unknown} unpriced{unpriced_words(day)})"
    if priced:
        line += f"; {priced}"
    if key:
        line += f"; {key}"
    return line


@dataclass(frozen=True)
class Usage:
    """What a call or a run is expected to take, for a figure said before
    it: how many calls, and the tokens each sends and gets back."""

    calls: float
    tokens_in: int
    tokens_out: int


def dollars_for(usage: Usage, price: Price | None) -> float | None:
    """`usage` at `price`, in dollars; None with no price, or a free one --
    a figure then would read as a cost the limit never counts."""
    if price is None or price.free:
        return None
    return usage.calls * (usage.tokens_in * price.input_per_million + usage.tokens_out * price.output_per_million) / 1_000_000


KIND_WORDS: Mapping[str, str] = MappingProxyType(
    {
        "propose": "samt check call",
        "investigate": "samt check --deep call",
        "chat": "chat turn",
        "probe": "doctor probe",
        "draft": "goal assistant call",
        "seal": "samt seal call",
        "measure": "samt measure call",
        "next": "next instruction call",
    }
)
"""What each paid kind is called on the price line, singular."""


def retried_words(retries: int) -> str:
    """`retried once`, `retried twice`, `retried 3 times`."""
    return {1: "retried once", 2: "retried twice"}.get(retries, f"retried {retries} times")


def unpriced_words(day: Day) -> str:
    """`: 1 doctor probe, 2 samt . calls` after the count, naming the day's
    unpriced calls by kind so the user can tell which call it was; nothing
    for a day that carries no kinds."""
    if not day.unpriced:
        return ""
    counted: dict[str, int] = {}
    for kind in day.unpriced:
        counted[kind] = counted.get(kind, 0) + 1
    parts = [f"{n} {KIND_WORDS.get(kind, kind + ' call')}{'s' if n != 1 else ''}" for kind, n in counted.items()]
    return ": " + ", ".join(parts)


def spend(usd: float) -> str:
    """The spend table's money: four decimals (`$0.1571`), the exact figure
    staying in the ledger file; a sum that is not nothing but would read as
    `$0.0000` is said as under the smallest step, never as free."""
    if 0 < usd < 0.00005:
        return "under $0.0001"
    return f"${usd:.4f}"


def render_days(root: Path, days: list[Day], skipped: int = 0) -> str:
    """`samt history --spend`: a title naming the project and the window,
    one row per local day, oldest first, and the total; beneath them what
    the figures are -- the provider's, the part typed at a price, the calls
    with no price, the reasoning, the SDK's retries, an investigation's
    reads -- and where the ledger is (docs/boundaries/screens.md, rules 1,
    9 and 10; step 8 of the plan). The `typed` column is there
    only when a typed price was used."""
    lines = [f"What samt spent on {Path(root).resolve()}, by day (the last {KEEP_DAYS} days)"]
    notes: list[str] = []
    if not days:
        notes.append("nothing recorded yet: no model call and no test command")
    else:
        typed = any(day.typed_calls for day in days)
        headers = ("day", "model calls", "test commands", "tokens in / out", "cost", *(("typed",) if typed else ()), "unpriced")
        rows = [
            (
                day.day,
                screen.count(day.calls),
                screen.count(day.commands),
                f"{screen.count(day.tokens_in)} / {screen.count(day.tokens_out)}",
                spend(day.spent),
                *((spend(day.typed) if day.typed_calls else "",) if typed else ()),
                screen.count(day.unknown) if day.unknown else "",
            )
            for day in days
        ]
        rows.append(
            (
                "total",
                screen.count(sum(day.calls for day in days)),
                screen.count(sum(day.commands for day in days)),
                "",
                spend(sum(day.spent for day in days)),
                *((spend(sum(day.typed for day in days)),) if typed else ()),
                "",
            )
        )
        widths = [max(len(row[index]) for row in (headers, *rows)) for index in range(len(headers))]
        for row in (headers, *rows):
            cells = [row[0].ljust(widths[0]), *(cell.rjust(width) for cell, width in zip(row[1:], widths[1:]))]
            lines.append((screen.INDENT + "  ".join(cells)).rstrip())
        if typed:
            said = 'cost is what the provider reported, and "typed" the part of it counted at a price you typed: an estimate.'
        else:
            said = 'cost is what the provider reported; "typed" would mark the part counted at a price you typed, an estimate.'
        unknown = sum(day.unknown for day in days)
        if unknown:
            said += f" {screen.plural(unknown, 'call')} had no price and {'counts' if unknown == 1 else 'count'} as $0."
        notes.append(said)
        reasoned = sum(day.reasoning for day in days)
        if reasoned:
            notes.append(f"{screen.count(reasoned)} of the out tokens were the model's reasoning, billed as output.")
        retried = sum(day.retries for day in days)
        if retried:
            notes.append(
                f"the SDK sent {screen.plural(retried, 'attempt')} again after a timeout or a provider error, "
                "each counted at its call's cost."
            )
        looked = [day for day in days if day.reads]
        if looked:
            # Apart from the table: a read is neither a call nor a command, and
            # most ledgers hold none.
            each = ", ".join(f"{screen.count(day.reads)} on {day.day}" for day in looked)
            notes.append(
                f"An investigation also read files {screen.plural(sum(day.reads for day in looked), 'time')} ({each}); reads are free."
            )
    if skipped:
        notes.append(f"{screen.plural(skipped, 'unreadable line')} skipped.")
    for note in notes:
        lines.extend(screen.wrap(note))
    # On its own line and whole, the path beside its label (rule 10 excuses it).
    lines.append(f"{screen.INDENT}Ledger: {file(root)}")
    return "\n".join(lines) + "\n"
