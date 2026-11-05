"""`samt doctor`: can Samt run here? Asked once, before a real run pays to find out.

A bad key, a model the provider will not serve with tools, or an empty credit
balance shows up today as a failed `samt .`: exit 2 and a provider message to
interpret, after a whole snapshot and prompt were built and paid for. Doctor
asks the same questions first, plainly, in three groups:

    connection
      .env      where the credential and the model may come from, never a value
      endpoint  which provider won and from what (`providers.select`), its
                base URL, and what its row says a run there may hit
      key       present, and from where (the shell or `.env`); missing; empty
      model     the name that would be sent, and where it came from
      provider  one fixed probe: does the key work, did the model answer in
                the shape samt needs, what the table says of `strict` there --
                whether the provider holds a reply to that shape -- what it
                cost, and whether a probe on this provider is recorded in
                Samt's tests
    project
      goal      FINAL_RESULT.md parses; phases, criteria, how many need
                --run-tests, how many are still TODO
      state     PROJECT_STATE.md parses; how many Done items it claims — and a
                warning when none: nothing in it can be checked against the
                disk until one is written
      agent     whether the note for the user's coding agent (`notes.py`) is
                in CLAUDE.md, AGENTS.md or GEMINI.md; a skip when none is here
    outline
      files     how many of this project's files the symbol outline can read,
                then one line per language, and the files it cannot read, by why

and closes with one line about Samt's own readiness. Doctor diagnoses Samt's
ability to run in this project. It never says a word about the project's
progress, and four rules keep that structural:

- **No verdict, no claim.** This module imports neither the verifier nor the
  report nor the history module, and quotes neither a criterion nor a Done
  line — the only text a verdict word could ride in on. The probe's tool is
  not `propose_claims`; its answer is checked for shape and dropped.
- **No project content on the wire.** `proposer.probe_request` takes no root:
  a fixed system line, a fixed user line, one tiny strict tool. The call is
  the real run's wire shape (`chat_completion_body`) with nothing of the
  user's in it, so it can establish that the wire works without sending a
  byte of their files. The provider is reached only through `proposer.probe`.
- **Nothing written.** No file, no `.samt/`, no history entry: doctor goes
  through neither `cli.full_run` nor `cli.record`.
- **The key never leaves `os.environ`.** Presence is asked (`proposer.has_key`),
  names are printed (`env.apply`, `env.names`), values never.

Every check line carries one of four statuses, first, in a fixed column, so
`grep '^  FAIL'` finds every failed check in CI. Only FAIL moves the exit
code; `skip` is a check that did not run and says why, which is neither a
pass nor a nag — the report's `[not run]` idea. Advice and the pre-call
notice are continuation lines under the check they belong to, and the two
lists that would overflow a narrow terminal are folded to a count unless
`--verbose` is typed; nothing depends on the terminal's width, so the text
is byte-stable between runs. A missing key is a FAIL and the file checks
still run, so everything is fixed in one pass. The exit code and the last
line speak about Samt's readiness, never the project, which is why doctor
may exit 1 where `samt history` never does.
"""

import json
import os
import textwrap
from collections import Counter
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from samt.env import ENV_FILE
from samt.env import names as env_names
from samt.languages import LANGUAGES, PROBED, for_path, probeable, unavailable
from samt.loader import (
    FINAL_RESULT,
    PROJECT_STATE,
    LoaderError,
    parse_final_result,
    parse_project_state,
    read_input,
)
from samt.models import SOURCE_KINDS, FileEntry, anchored, command_shaped, placeholder, quoted_commands, symbol_anchors
from samt import keystore, measure, notes, providers, screen, trust
from samt.models import TIMEOUT_HINT, timeout_words
from samt.providers import Selection
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    UNNAMED,
    ProbeFailed,
    ProposerError,
    Resolution,
    credential,
    has_key,
    keys_found,
    no_model,
    not_set_up,
    probe,
    resolution,
    resolve_model,
    selected,
)
from samt.snapshot import COUNT_LIMITS, NO_OUTLINE, NO_OUTLINE_KIND, take
from samt.trust import Destination

_NO_EXTENSION = "(no extension)"

DOCTOR_VERSION = 1
"""The `--json` contract. Bump when a key changes meaning, not when one is added."""


class Status(str, Enum):
    """One word per line. Only FAIL moves the exit code."""

    OK = "ok"
    WARN = "warn"
    FAIL = "FAIL"
    SKIP = "skip"


Name = Literal[
    ".env", "endpoint", "key", "model", "listed", "measured", "provider", "goal", "state", "agent", "probes", "timeout", "outline"
]
Group = Literal["connection", "project", "outline"]
GROUPS: tuple[str, ...] = ("connection", "project", "outline")

# The text grid, fixed so lines printed one at a time stay aligned and CI
# output is byte-stable: an indent, the status, the label, the detail.
INDENT = "  "
STATUS_WIDTH = 4
NAME_WIDTH = 10
CONTINUATION = " " * (len(INDENT) + STATUS_WIDTH + 2 + NAME_WIDTH + 2)
WRAP = 80
"""Advice wraps at a fixed width, never at the terminal's."""
SHOWN = 3
"""How many of a folded list's items the default line names."""


class Check(BaseModel):
    """One line of the diagnosis: what was looked at, how it went, and why.

    `name` is the kind of check and `group` its heading — the stable keys a
    consumer greps or reads; `label` is the word in the name column, which
    for the outline's detail lines is a language or a bucket. `hint` is
    advice, printed as a continuation line under the check. `items` is the
    full list behind a folded detail (`--verbose` prints it; JSON always
    carries it). `tokens` is set on the provider line only, the probe's own
    count as the provider sent it, so a consumer can read the cost as a number.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Name
    group: Group
    label: str = Field(min_length=1)
    status: Status
    detail: str = Field(min_length=1)
    hint: str | None = None
    items: list[str] | None = None
    tokens: dict[str, int] | None = None
    cost: float | None = None
    """Set on the provider line only: the probe's price as the provider sent
    it, so the CLI can put the call in the ledger and a consumer can read it."""

    retries: int | None = None
    """On the provider line, when the SDK retried the probe: how many
    attempts beyond the one that answered, each a request the provider may
    bill, for the ledger line. None everywhere else, so the JSON document
    carries it only where it says something."""


def _check(name: Name, status: Status, detail: str, **rest: Any) -> Check:
    group: Group = (
        "connection" if name in (".env", "endpoint", "key", "model", "listed", "measured", "provider")
        else "project" if name in ("goal", "state", "agent", "probes", "timeout")
        else "outline"
    )
    return Check(name=name, group=group, label=rest.pop("label", name), status=status, detail=detail, **rest)


# --- credentials --------------------------------------------------------------


def credentials(root: Path, *, env_applied: Sequence[str], env_problem: str | None, listing: bool = True) -> list[Check]:
    """The `.env`, `endpoint`, `key` and `model` lines: `connection` and
    then the model as `proposer.resolution` resolves it for `root` -- the
    provider's list read on the derived path unless `listing` is False
    (`--offline`). The command itself asks `connection` and `model_line`
    apart, so the list is read only when a probe would follow."""
    found = resolution(None, Path(root), listing=listing)
    return [*connection(root, env_applied=env_applied, env_problem=env_problem), model_line(found, env_applied, Path(root))]


def connection(root: Path, *, env_applied: Sequence[str], env_problem: str | None) -> list[Check]:
    """The `.env`, `endpoint` and `key` lines.

    `env_applied` and `env_problem` are what `env.apply` returned when the CLI
    read `ROOT/.env` at startup — the names it set, never a value. Nothing
    here reads a value either: presence is asked, names are printed. The
    provider is `proposer.selected(root)`'s answer, read here once so the lines
    describe one selection.
    """
    root = Path(root)
    declared = env_names(root)
    selection = selected(root)
    return [
        _env_check(root, env_applied, env_problem, declared),
        _endpoint_check(selection),
        _key_check(root, selection, env_applied, declared),
    ]


def source_words(selection: Selection) -> str:
    """How the row was chosen (`Selection.source`), with where the key is
    kept beside it when the single key stored chose it: `the key stored for
    OpenRouter (in Windows Credential Manager)` (item 16 of
    the plan). From the record alone: the store is
    not asked."""
    if not selection.stored or selection.provider.key_env is None:
        return selection.source
    held = keystore.held().get(selection.provider.key_env)
    return selection.source if held is None else f"{selection.source} ({held.label})"


def _endpoint_check(selection: Selection) -> Check:
    """Which provider won and from what, with its base URL — the lever a
    `.env` holds, printed before the first call — and, as advice, what the
    table says a run there may hit (a forced tool call not documented, a
    local server that answers in prose) or that `SAMT_BASE_URL` is ignored."""
    if selection.problem:
        return _check("endpoint", Status.FAIL, selection.problem)
    provider = selection.provider
    hint = "; ".join(each for each in (selection.note, *selection.passed) if each) or None
    if hint is None and provider.forcing != "documented":
        hint = provider.note
    return _check("endpoint", Status.OK, f"{selection.wire} ({source_words(selection)})", hint=hint)


def _env_check(
    root: Path, env_applied: Sequence[str], env_problem: str | None, declared: Sequence[str]
) -> Check:
    if env_problem:
        return _check(".env", Status.WARN, env_problem)
    if not (root / ENV_FILE).exists():
        return _check(".env", Status.OK, "none; the shell's environment is used")
    if env_applied:
        return _check(".env", Status.OK, f"read; set {', '.join(env_applied)}")
    why = (
        "the shell already exports what it names"
        if declared
        else "it names nothing Samt reads"
    )
    return _check(".env", Status.OK, f"read; set nothing ({why})")


def _key_check(root: Path, selection: Selection, env_applied: Sequence[str], declared: Sequence[str]) -> Check:
    """The selected provider's key: present and from where -- the shell, the
    project's `.env`, the key `samt setup` stored (`proposer.credential`'s
    order) -- or not, and never its value. A local server reads none, and
    the line says so rather than failing. A store that holds the key but did
    not answer is a FAIL in its own words, with what to do. A missing key
    names `samt setup` and the project's own `.env` as a path."""
    provider = selection.provider
    key_env = provider.key_env
    if key_env is None:
        return _check("key", Status.OK, f"none needed ({provider.label} reads no key)")
    env_file = Path(root).resolve() / ENV_FILE
    stored = key_env in keystore.held()
    if os.environ.get(key_env):
        unused = "; a key is stored too, unused: the environment wins" if stored else ""
        if key_env in env_applied:
            return _bound(root, selection, _check("key", Status.OK, f"{key_env} from {env_file}{unused}"))
        also = f" ({ENV_FILE} also names it; the shell wins)" if key_env in declared else ""
        return _bound(root, selection, _check("key", Status.OK, f"{key_env} from the environment{also}{unused}"))
    empty = None
    if key_env in env_applied:
        empty = f"{key_env} in {env_file} is empty"
    elif key_env in os.environ:
        empty = f"{key_env} is exported but empty"
    found = credential(selection)
    if found.source == "store":
        detail = f"{found.words} (samt setup --forget-key removes it)"
        return _bound(root, selection, _check("key", Status.OK, detail + (f"; {empty}, so the stored key is used" if empty else "")))
    if found.problem:
        return _check("key", Status.FAIL, f"stored for {provider.label}: {found.problem}", hint=found.advice or None)
    if empty:
        return _check("key", Status.FAIL, empty)
    stores = screen.door("samt setup", terminal="samt setup at a terminal stores one", window="setup stores one ({place})")
    return _check("key", Status.FAIL, f"missing: {stores}, or set {key_env} in the shell or {env_file}")


UNBOUND = "automatic work here is not bound to a key; samt setup at a terminal binds it"
NOT_THE_BOUND_KEY = (
    "not the key confirmed at samt setup: automatic work with it is refused until samt setup at a terminal "
    "confirms it"
)


def _bound(root: Path, selection: Selection, check: Check) -> Check:
    """A key present, held against the one confirmed at setup (the
    destination's key digest): the same key is said; another is a hint,
    and a `warn` where the mode is Automatic -- automatic calls with it are
    refused; an Automatic entry with no digest (recorded before the binding)
    is a `warn` naming setup, which binds it. Never the value."""
    consent, _ = trust.load(root)
    if consent.key_digest is None:
        if consent.mode == "automatic" and consent.destination is not None:
            return check.model_copy(update={"status": Status.WARN, "hint": UNBOUND})
        return check
    found = credential(selection)
    name = selection.provider.key_env
    same = found.value is not None and name is not None and keystore.digest(name, found.value) == consent.key_digest
    if same:
        return check.model_copy(update={"detail": f"{check.detail}; the key confirmed at samt setup"})
    status = Status.WARN if consent.mode == "automatic" else check.status
    return check.model_copy(update={"status": status, "hint": NOT_THE_BOUND_KEY})


def model_line(found: Resolution, env_applied: Sequence[str], root: Path | None = None) -> Check:
    """The `model` line: the model a call would go to and where it came from
    (`proposer.resolution`): `SAMT_MODEL` from the shell or from `.env`;
    chosen at `samt setup`; the measured default, and whether the provider's
    list confirmed it. `FAIL` when nothing names one, with the refusal every
    paid door prints (`proposer.no_model`: the one message naming `samt
    setup ROOT`, and what was found as the hint). Where the measured default
    outranks the model chosen at setup, the resolution's note is the hint
    -- the words `samt .` prints beside its price -- and the status stays
    `ok`: a statement about rank, not a fault (found 2026-10-10)."""
    if found.model == UNNAMED:
        selection = selected()
        if selection.problem:
            return _check("model", Status.FAIL, no_model(found, selection))
        return _check("model", Status.FAIL, not_set_up(root), hint=keys_found(found, selection))
    if found.kind == "environment":
        source = f"{MODEL_ENV} from {ENV_FILE}" if MODEL_ENV in env_applied else f"{MODEL_ENV} from the environment"
    else:
        source = found.source
        if MODEL_ENV in os.environ and not os.environ.get(MODEL_ENV):
            source += f"; {MODEL_ENV} is set but empty"
    return _check("model", Status.OK, f"{found.model} ({source})", hint=found.note)


LISTED_HINT = f"set {MODEL_ENV} to one of them, or pick one at samt setup"
NO_TOOLS_HINT = "a run there ends in `answered in prose`, exit 2; pick a model the list serves with tool_choice"


def listed(model: str, listing: measure.Listing | None, why: str, selection: Selection) -> Check:
    """The `listed` line: is the model on the provider's free list, read
    before the probe so no paid call goes to a model the provider says it
    does not have? `ok` with the list's size (and, on OpenRouter alone,
    that the list serves it with `tool_choice`); `FAIL` when the list does
    not hold it, naming the closest ids (`providers.closest`), or holds it
    with no `tool_choice`; `skip` when no list could be read -- `--offline`,
    no key, a list that did not answer -- with why: a list that cannot be
    read is no evidence against the model, and the probe decides. Only
    `FAIL` moves the exit code, and a `FAIL` here skips the probe."""
    label = selection.label
    if model == UNNAMED:
        return _check("listed", Status.SKIP, "not checked: no model")
    if listing is None:
        return _check("listed", Status.SKIP, f"not checked: {why}")
    count = f"{len(listing.ids)} model{'s' if len(listing.ids) != 1 else ''}"
    if listing.shows(model):
        tools = "; tool_choice supported" if listing.tools is not None else ""
        return _check("listed", Status.OK, f"{model} is on {label}'s list ({count}){tools}")
    if model in listing.ids:
        return _check("listed", Status.FAIL, f"{label} lists {model} but routes it with no tool_choice", hint=NO_TOOLS_HINT)
    near = providers.closest(model, listing.ids)
    nearest = f"; closest: {', '.join(near)}" if near else ""
    return _check("listed", Status.FAIL, f"{label} does not list {model} ({count}){nearest}", hint=LISTED_HINT if near else None)


NOT_MEASURED_HINT = (
    "samt measure (a paid run of the sample projects, at a terminal) says how it does; "
    "observations stay off by default until it clears the bar"
)
OFF_BY_DEFAULT_HINT = "observations are off by default for it"


def measured(selection: Selection, model: str | None = None) -> Check:
    """How the destination a call would go to -- this row, this model, this
    endpoint -- did on the sample projects, in the measure's own words
    (`measure.said`): the standing Samt ships, the one `samt measure`
    recorded on this machine, the stricter where both answer and disagree
    (said with why), else that it is not measured. `warn` for the last, for
    an entry here that does not count, and for a destination whose every
    reply on one layer failed -- a mode of Samt that will not work with it
    (found 2026-10-10: "below the bar" for an investigator that failed all
    36 of its turns). Replies that failed are counted in the hint, in the
    measure's words (`measure.failed_words`), so this module names no flag
    of the investigation. No metric on the line. `skip` when no model
    resolves: the `model` line already says the folder is not set up, and
    no standing is anyone's (until 2026-10-25 it named `(no model: set
    SAMT_MODEL)` as if it were a model)."""
    if model == UNNAMED:
        return _check("measured", Status.SKIP, "not checked: no model")
    destination =Destination(provider=selection.provider.name, model=model or resolve_model(), base_url=selection.base_url or "")
    found = measure.standing_of(destination)
    detail = measure.said(found, destination)
    failed = measure.failed_on(destination)
    rate = measure.failed_words(failed, every=True) if failed is not None and not failed.none else None
    if failed is not None and failed.any_all:
        return _check("measured", Status.WARN, detail, hint=rate)
    if found.word is None:
        return _check("measured", Status.WARN, detail, hint=_joined(NOT_MEASURED_HINT, rate))
    if found.word != measure.CLEARED:
        return _check("measured", Status.OK, detail, hint=_joined(OFF_BY_DEFAULT_HINT, rate))
    return _check("measured", Status.OK, detail, hint=rate)


def _joined(*parts: str | None) -> str | None:
    """Hint clauses, the ones present, in order."""
    present = [part for part in parts if part]
    return "; ".join(present) or None


# --- the provider -------------------------------------------------------------


def skipped(reason: str) -> Check:
    """The provider line when no probe was made: `--offline`, or no key."""
    return _check("provider", Status.SKIP, reason)


def calling_line(model: str, wire: str) -> str:
    """The pre-call notice with the model and where it goes named, on
    stderr, printed and flushed before the probe in text mode and under
    `--json` alike, so the price and the endpoint are on screen first. In
    text mode it is the one line before the checks: they are printed once
    every check is in, the summary first (step 8 of the plan,
    2026-10-25; until then a continuation under the `listed` line)."""
    return f"calling {model} via {wire} once: a fixed probe, no project content is sent"


UNRECORDED = "unrecorded: no probe on {name} is recorded in Samt's tests yet"
"""Said on the provider line until a probe fixture exists for that row
(`providers.RECORDED`): the shape the tests replay is then a real one."""


def live(model: str, client: Any = None, selection: Selection | None = None) -> Check:
    """`proposer.probe` as one line: what the wire showed and what the table
    says.

    Every failure is the message a real run would print for the same cause —
    the credentials, the credit, a model nobody serves with tools — so what
    doctor says is what `samt .` would have said, minus the wait. A call
    that came back as a tool call says the model *answered in the shape samt
    needs*, setup's probe's words for the same reply; what
    `strict` meant on that wire is the table's word for the provider
    (`providers.strict_words`), since a one-field probe cannot prove
    enforcement — arguments outside the schema are the one case that shows
    it absent, and that is a FAIL from the probe. `client` exists so tests
    can stand a fake where the SDK would be; `selection` likewise.
    """
    if selection is None:
        selection = selected()
    try:
        result = probe(model, client)
    except ProbeFailed as exc:
        # A reply came back and was billed: the FAIL keeps its count and
        # cost, so the ledger line is priced and the day stays whole.
        return _check("provider", Status.FAIL, str(exc), tokens=exc.usage, cost=exc.cost, retries=exc.retries or None)
    except ProposerError as exc:
        return _check("provider", Status.FAIL, str(exc))
    provider = selection.provider
    parts = [ANSWERED, providers.strict_words(provider)]
    if result.provider:
        parts.append(f"via {result.provider}")
    if result.answered_by and result.answered_by != model:
        parts.append(f"answered as {result.answered_by}")
    if result.usage:
        counted = f"{result.usage['in']} tokens in, {result.usage['out']} out"
    else:
        counted = "no token count returned"
    if result.cost is not None:
        counted += f" (${_dollars(result.cost)})"
    parts.append(counted)
    if provider.name not in providers.RECORDED:
        parts.append(UNRECORDED.format(name=provider.name))
    return _check("provider", Status.OK, "; ".join(parts), tokens=result.usage, cost=result.cost, retries=result.retries or None)


ANSWERED = "answered in the shape samt needs"
"""The provider line's first words after a probe that came back as a tool
call: setup's probe says the same (`setup.probe_lines`). Until 2026-11-04
"forced tool call honoured"."""


def _dollars(cost: float) -> str:
    """Enough decimals that a probe never reads as free: `0.0001`, `0.000044`."""
    text = f"{cost:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


# --- the two input files ------------------------------------------------------


def inputs(root: Path) -> list[Check]:
    """The `goal`, `state` and `agent` lines, each file read and parsed on its
    own, so a missing goal file does not hide a broken state file."""
    root = Path(root)
    found = notes.plan(root)
    holding = [note.name for note in found if note.status == "current"]
    return [
        _goal_check(root),
        _state_check(root, holding),
        _agent_check(found),
        _probes_check(root),
        _timeout_check(root),
    ]


def _timeout_check(root: Path) -> Check:
    """The limit each test command gets here, and where it comes from
    (`models.timeout_words`): the answer `samt setup` recorded for this
    project, or the default with the way to remember another (2026-10-13,
    piece 7 of the plan). A number and its source,
    `ok` either way: a slow suite's user reads it before the first run
    rather than from the timed-out header on every run after."""
    consent, _ = trust.load(root)
    words = timeout_words(consent.timeout)
    if consent.timeout is None:
        return _check("timeout", Status.OK, words, hint=f"{TIMEOUT_HINT}; --timeout SECONDS on one run")
    return _check("timeout", Status.OK, words)


def _probes_check(root: Path) -> Check:
    """Probes and sealed tests are Python only (`languages.PROBED`), and a
    paired line -- a command and a symbol on one criterion -- whose subject
    is in another language reads `not probed` on every run. Said here, by
    criterion number and file kind, never by the line's text, so a Kotlin
    or Ruby user learns it before the first run rather than from a header
    count (2026-10-12, the plan). A goal that cannot be
    read is the `goal` line's to say."""
    languages = ", ".join(sorted(PROBED))
    try:
        phases = parse_final_result(read_input(root / FINAL_RESULT))
    except LoaderError:
        return _check("probes", Status.OK, f"probes and sealed tests: {languages} only")
    elsewhere: list[str] = []
    kinds: set[str] = set()
    for p, phase in enumerate(phases, start=1):
        for c, criterion in enumerate(phase.criteria, start=1):
            if placeholder(criterion) or not quoted_commands(criterion):
                continue
            for path, _symbol in symbol_anchors(criterion):
                if not probeable(path.as_posix()):
                    elsewhere.append(f"{p}.{c}")
                    kinds.add(path.suffix.lower() or path.name)
                    break
    if not elsewhere:
        return _check(
            "probes",
            Status.OK,
            f"probes and sealed tests: {languages} only; no paired line here names another language",
        )
    noun = "paired line" if len(elsewhere) == 1 else "paired lines"
    verb = "names" if len(elsewhere) == 1 else "name"
    return _check(
        "probes",
        Status.WARN,
        f"probes and sealed tests: {languages} only -- {len(elsewhere)} {noun} in this goal "
        f"{verb} {' and '.join(sorted(kinds))} files and will read \"not probed\" ({', '.join(elsewhere)})",
        hint=(
            "the command on each such line is still run and judged; only whether the test "
            "depends on the symbol cannot be asked there yet"
        ),
    )


def _goal_check(root: Path) -> Check:
    try:
        phases = parse_final_result(read_input(root / FINAL_RESULT))
    except LoaderError as exc:
        return _check("goal", Status.FAIL, str(exc))
    criteria = [criterion for phase in phases for criterion in phase.criteria]
    todo = sum(1 for criterion in criteria if placeholder(criterion))
    written = len(criteria) - todo
    commands = sum(
        1 for criterion in criteria if not placeholder(criterion) and command_shaped(criterion)
    )
    # A criterion naming no file and no command can only be checked as
    # something weaker than it says. Its number is named, never its text: a
    # criterion is the one line a verdict word could ride in on.
    vague = [
        f"{p}.{c}"
        for p, phase in enumerate(phases, start=1)
        for c, criterion in enumerate(phase.criteria, start=1)
        if not placeholder(criterion) and not anchored(criterion)
    ]
    detail = (
        f"{FINAL_RESULT}: {_n(len(phases), 'phase')}, {_n(len(criteria), 'criterion', 'criteria')}; "
        f"{commands} need --run-tests, {todo} TODO"
    )
    if vague:
        detail += f"; {len(vague)} name no file or command"
    if written == 0:
        return _check(
            "goal",
            Status.WARN,
            detail,
            hint="every criterion is a TODO placeholder: `samt check` calls no model until one is written",
        )
    if commands == written:
        return _check(
            "goal",
            Status.WARN,
            detail,
            hint="every criterion names a command result: plain `samt check` calls no model; pass --run-tests",
        )
    if vague:
        return _check(
            "goal",
            Status.WARN,
            detail,
            hint=(
                "samt can only check something weaker than it says; anchor each to a "
                f"path, a symbol or a command ({', '.join(vague)})"
            ),
        )
    return _check("goal", Status.OK, detail)


def _state_check(root: Path, holding: Sequence[str] = ()) -> Check:
    """`holding` names the rules files that carry the note as it is now, so
    the hint on an empty Done does not send the user to `samt init` for a
    note the `agent` line says is installed (trial, 2026-10-08)."""
    try:
        state = parse_project_state(read_input(root / PROJECT_STATE))
    except LoaderError as exc:
        return _check("state", Status.FAIL, str(exc))
    detail = f"{PROJECT_STATE}: five sections present, {_n(len(state.done), 'Done item')}"
    if not state.done:
        # Nothing claimed means nothing the disk can be held against. Said in
        # the file's terms, not the report's: no verdict word rides here.
        if holding:
            how = f"the note in {', '.join(holding)} asks your coding agent to write one per change"
        else:
            how = (
                "a coding agent writes one per change once it has the note (`samt init --write` "
                "at a terminal offers it)"
            )
        return _check(
            "state",
            Status.WARN,
            detail,
            hint=f"no Done line yet, so nothing in it can be checked against the disk; {how}",
        )
    return _check("state", Status.OK, detail)


def _agent_check(found: Sequence[notes.Note]) -> Check:
    """Does the user's coding agent know the two files exist? The note
    (`notes.py`) in CLAUDE.md, AGENTS.md or GEMINI.md: `ok` where a file
    holds it, `warn` where a rules file is here without it or holds an older
    or hand-edited block, `skip` when none of the three files is here -- there
    is nothing to check, which is neither a pass nor a nag."""
    present = [note for note in found if note.exists]
    names = notes.NAMES
    if not present:
        return _check(
            "agent",
            Status.SKIP,
            f"no {', '.join(names[:-1])} or {names[-1]} here to hold the note for a coding agent",
        )
    holding = [note for note in present if note.status == "current"]
    others = [note for note in present if note.status != "current"]
    detail = ", ".join(f"{note.name} holds the note for your coding agent" for note in holding) or (
        f"no note for your coding agent in {', '.join(note.name for note in present)}"
    )
    if not others:
        return _check("agent", Status.OK, detail)
    said = {
        "none": "has no note",
        "older": "holds an older note",
        "edited": "holds a note edited by hand (left as yours)",
        "broken": "holds a samt:agent marker without its partner",
    }
    # The first-match trap, named: AGENTS.md without the note beside a
    # CLAUDE.md that holds it means OpenCode and the others that read
    # AGENTS.md first never see it.
    trapped = notes.shadowed(found)
    parts = []
    for note in others:
        if note.status not in said:
            continue
        clause = f"{note.name} {said[note.status]}"
        if note is trapped:
            clause += f", and {notes.TRAP}"
        parts.append(clause)
    hint = "; ".join(parts)
    if any(note.status in ("none", "older") for note in others):
        hint += " -- `samt init --write` at a terminal offers to add or update it"
    return _check("agent", Status.WARN, detail, hint=hint)


# --- the outline --------------------------------------------------------------

_NOTE_BUCKETS: tuple[tuple[str, str, str], ...] = (
    ("minified", "minified", "not outlined"),
    ("budget spent", "budget", "not outlined, outline budget spent"),
    ("could not be read as text", "binary", "not outlined, not text"),
    ("could not be read", "unreadable", "not outlined"),
    ("over the outline size limit", "oversized", "not outlined, over the size limit"),
    ("not valid Python", "syntax", "not outlined, not valid Python"),
    ("syntax errors", "syntax", "outlined with syntax errors"),
    ("outline truncated", "truncated", "outline truncated"),
    ("not quotable", "omitted", "some symbols omitted"),
)
"""`FileEntry.note` texts (`snapshot.py`, `languages.py`) to the label and
description doctor groups them under. Order matters where one text contains
another."""


def outline(root: Path) -> list[Check]:
    """One summary line, one line per language present, the files with no
    symbols grouped by why, and one warn per snapshot note.

    Walks with `snapshot.COUNT_LIMITS`, the counting caps `samt sync` uses
    rather than the prompt caps, because this is a count. Only languages
    present in the project are reported: doctor answers about this project,
    and asking about every grammar would load ones the project never needs.
    """
    snapshot = take(Path(root), COUNT_LIMITS)
    files = snapshot.files
    with_symbols = sum(1 for entry in files if entry.symbols)
    checks = [
        _check("outline", Status.OK, f"{_n(len(files), 'file')}, {with_symbols} with symbols", label="files")
    ]

    by_language: dict[str, list[FileEntry]] = {}
    unknown: Counter[str] = Counter()
    for entry in files:
        language = for_path(entry.path)
        if language is None:
            unknown[Path(entry.path).suffix.lower() or _NO_EXTENSION] += 1
        else:
            by_language.setdefault(language.name, []).append(entry)

    dark: set[str] = set()
    empty: list[str] = []
    for language in LANGUAGES:
        entries = by_language.get(language.name)
        if not entries:
            continue
        reason = unavailable(language)
        if reason is not None:
            dark.add(language.name)
            checks.append(
                _check(
                    "outline",
                    Status.WARN,
                    f"{_n(len(entries), 'file')}, parser unavailable ({reason})",
                    label=language.name,
                )
            )
            continue
        declared = sum(1 for entry in entries if entry.symbols)
        nothing = [entry.path for entry in entries if not entry.symbols and entry.note is None]
        empty.extend(nothing)
        parts = [_n(len(entries), "file"), f"{declared} with symbols"]
        if nothing:
            parts.append(f"{len(nothing)} nothing declared")
        checks.append(_check("outline", Status.OK, ", ".join(parts), label=language.name))

    if unknown:
        ranked = sorted(unknown.items(), key=lambda pair: (-pair[1], pair[0]))
        items = [f"{count} {name}" for name, count in ranked]
        shown = ", ".join(items[:SHOWN])
        more = f" (+{_n(len(items) - SHOWN, 'kind')})" if len(items) > SHOWN else ""
        # A source kind among them is the consequence a user must hear: no
        # symbol can be checked in such a file, only that it exists and a
        # quoted command (2026-10-12, the plan).
        source = sorted(name for name in unknown if name in SOURCE_KINDS)
        consequence = (
            f"; {', '.join(source)}: no symbol can be checked there, only that a file exists and a quoted command"
            if source
            else ""
        )
        checks.append(
            _check(
                "outline",
                Status.OK,
                f"{_n(sum(unknown.values()), 'file')} in {_n(len(items), 'kind')} Samt does not outline: {shown}{more}{consequence}",
                label="other",
                items=items,
            )
        )
    if empty:
        checks.append(
            _check(
                "outline",
                Status.OK,
                f"{_n(len(empty), 'file')} declare{'s' if len(empty) == 1 else ''} nothing at top level",
                label="empty",
                items=empty,
            )
        )

    noted: Counter[tuple[str, str]] = Counter()
    for entry in files:
        if entry.note is None or "parser unavailable" in entry.note or entry.note.startswith(NO_OUTLINE):
            continue  # a dark language has its own line above; a kind with no outline is on `other`
        noted[_bucket(entry.note)] += 1
    for (label, description), count in sorted(noted.items(), key=lambda pair: (-pair[1], pair[0])):
        checks.append(_check("outline", Status.OK, f"{_n(count, 'file')}, {description}", label=label))

    for note in snapshot.notes:
        if any(note.startswith(f"{name} files not outlined") for name in dark):
            continue  # the reason is already on that language's line
        if note.endswith(NO_OUTLINE_KIND):
            continue  # a kind with no outline is counted on the `other` line
        checks.append(_check("outline", Status.WARN, note, label="note"))
    return checks


def _bucket(note: str) -> tuple[str, str]:
    for text, label, description in _NOTE_BUCKETS:
        if text in note:
            return label, description
    return "note", note


# --- the fold and the renderers -----------------------------------------------


def exit_code(checks: Sequence[Check]) -> int:
    """1 when any check FAILed, else 0 — the CLI's `EXIT_CONTRADICTED` and
    `EXIT_OK` numbers, meaning here "Samt cannot run as things stand" and
    "it can". Warnings and skips are neither."""
    return 1 if any(check.status is Status.FAIL for check in checks) else 0


def render_line(check: Check) -> str:
    """The check's own line: indent, status, label, detail — the status first
    and in a fixed column, so the eye and `grep` find it the same way."""
    return f"{INDENT}{check.status.value:<{STATUS_WIDTH}}  {check.label:<{NAME_WIDTH}}  {check.detail}"


def render_hint(text: str) -> list[str]:
    """Advice under a check: indented to the detail column, wrapped at `WRAP`."""
    return textwrap.wrap(text, width=WRAP, initial_indent=CONTINUATION, subsequent_indent=CONTINUATION)


def render_check(check: Check, verbose: bool = False) -> list[str]:
    lines = [render_line(check)]
    if check.hint:
        lines.extend(render_hint(check.hint))
    if verbose and check.items:
        lines.extend(CONTINUATION + item for item in check.items)
    return lines


def summary_line(checks: Sequence[Check]) -> str:
    """The first line: Samt's readiness, and only that. The same fold as
    `exit_code`, with the failed and warned labels named."""
    failed = [check.label for check in checks if check.status is Status.FAIL]
    warned = [check.label for check in checks if check.status is Status.WARN]
    # The provider's skip alone: that is the one check whose not running
    # leaves Samt's own readiness untested. The agent line's skip is a
    # project with no rules file, which says nothing about Samt.
    skips = [check.detail for check in checks if check.status is Status.SKIP and check.name == "provider"]
    if failed:
        return (
            f"{Status.FAIL.value:<{STATUS_WIDTH}}  samt is not ready to run here; "
            f"{_n(len(failed), 'check')} failed ({', '.join(failed)})"
        )
    parts = []
    if warned:
        parts.append(f"{_n(len(warned), 'warning')} ({', '.join(warned)})")
    if skips:
        parts.append(f"provider not tested ({skips[0]})")
    status = Status.WARN if warned else Status.OK
    tail = "; " + "; ".join(parts) if parts else ""
    return f"{status.value:<{STATUS_WIDTH}}  samt is ready to run here{tail}"


def render_text(checks: Sequence[Check], verbose: bool = False) -> str:
    """Every line the command prints in text mode, in order: the summary
    line, since it is the verdict on whether samt can run here, then a
    heading per group and its checks (the summary was last until step 8 of
    the plan, 2026-10-25)."""
    lines: list[str] = [summary_line(checks)]
    current = None
    for check in checks:
        if check.group != current:
            current = check.group
            lines.append(current)
        lines.extend(render_check(check, verbose))
    return "\n".join(lines)


def render_json(checks: Sequence[Check], *, version: str, offline: bool) -> str:
    """The checks as one document. `version` is Samt's own, handed in by the
    CLI (the one module that may ask the history module for it)."""
    document = {
        "doctor_version": DOCTOR_VERSION,
        "samt_version": version,
        "offline": offline,
        "checks": [check.model_dump(mode="json", exclude_none=True) for check in checks],
    }
    return json.dumps(document, indent=2)


def _n(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or singular + "s")
    return f"{count} {word}"
