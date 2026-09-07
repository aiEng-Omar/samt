"""`samt doctor`: can Samt run here? Asked once, before a real run pays to find out.

A bad key, a model OpenRouter will not route with tools, or an empty credit
balance shows up today as a failed `samt .`: exit 2 and a provider message to
interpret, after a whole snapshot and prompt were built and paid for. Doctor
asks the same questions first, plainly, and answers each on one line:

    .env      where the credential and the model may come from, never a value
    key       present, and from where (the shell or `.env`); missing; empty
    model     the name that would be sent, and where it came from
    provider  one fixed probe: does the key work, does this model accept a
              forced strict tool call, what did that cost
    goal      FINAL_RESULT.md parses; phases, criteria, how many need
              --run-tests, how many are still TODO
    state     PROJECT_STATE.md parses; how many Done items it claims
    outline   which of this project's files the symbol outline can read

Doctor diagnoses Samt's own ability to run in this project. It never says a
word about the project's progress, and four rules keep that structural:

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

Every line carries one of four statuses. Only FAIL moves the exit code; `skip`
is a check that did not run and says why, which is neither a pass nor a nag
— the report's `[not run]` idea. A missing key is a FAIL and the file checks
still run, so everything is fixed in one pass. The exit code speaks about
Samt's environment, never the project, which is why doctor may exit 1 where
`samt history` never does.
"""

import json
import os
from collections import Counter
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from samt.env import ENV_FILE
from samt.env import names as env_names
from samt.languages import LANGUAGES, for_path, unavailable
from samt.loader import (
    FINAL_RESULT,
    PROJECT_STATE,
    LoaderError,
    parse_final_result,
    parse_project_state,
    read_input,
)
from samt.models import FileEntry, command_shaped, placeholder
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    ProposerError,
    has_key,
    probe,
    resolve_model,
)
from samt.snapshot import COUNT_LIMITS, take

_NO_EXTENSION = "(no extension)"

DOCTOR_VERSION = 1
"""The `--json` contract. Bump when a key changes meaning, not when one is added."""


class Status(str, Enum):
    """One word per line. Only FAIL moves the exit code."""

    OK = "ok"
    WARN = "warn"
    FAIL = "FAIL"
    SKIP = "skip"


Name = Literal[".env", "key", "model", "provider", "goal", "state", "outline"]
NAMES: tuple[str, ...] = (".env", "key", "model", "provider", "goal", "state", "outline")
NAME_WIDTH = max(len(name) for name in NAMES)
"""A constant, so lines printed one at a time stay aligned with each other."""


class Check(BaseModel):
    """One line of the diagnosis: what was looked at, how it went, and why.

    `tokens` is set on the provider line only, the probe's own count as the
    provider sent it, so a `--json` consumer can read the cost as a number.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Name
    status: Status
    detail: str = Field(min_length=1)
    tokens: dict[str, int] | None = None


# --- credentials --------------------------------------------------------------


def credentials(root: Path, *, env_applied: Sequence[str], env_problem: str | None) -> list[Check]:
    """The `.env`, `key` and `model` lines.

    `env_applied` and `env_problem` are what `env.apply` returned when the CLI
    read `ROOT/.env` at startup — the names it set, never a value. Nothing
    here reads a value either: presence is asked, names are printed.
    """
    root = Path(root)
    declared = env_names(root)
    return [
        _env_check(root, env_applied, env_problem, declared),
        _key_check(env_applied, declared),
        _model_check(env_applied),
    ]


def _env_check(
    root: Path, env_applied: Sequence[str], env_problem: str | None, declared: Sequence[str]
) -> Check:
    if env_problem:
        return Check(name=".env", status=Status.WARN, detail=env_problem)
    if not (root / ENV_FILE).exists():
        return Check(name=".env", status=Status.OK, detail="none; the shell's environment is used")
    if env_applied:
        return Check(name=".env", status=Status.OK, detail=f"read; set {', '.join(env_applied)}")
    why = (
        "the shell already exports what it names"
        if declared
        else "it names nothing Samt reads"
    )
    return Check(name=".env", status=Status.OK, detail=f"read; set nothing ({why})")


def _key_check(env_applied: Sequence[str], declared: Sequence[str]) -> Check:
    if KEY_ENV in env_applied:
        if has_key():
            return Check(name="key", status=Status.OK, detail=f"{KEY_ENV} from {ENV_FILE}")
        return Check(name="key", status=Status.FAIL, detail=f"{KEY_ENV} in {ENV_FILE} is empty")
    if has_key():
        also = f" ({ENV_FILE} also names it; the shell wins)" if KEY_ENV in declared else ""
        return Check(name="key", status=Status.OK, detail=f"{KEY_ENV} from the environment{also}")
    if KEY_ENV in os.environ:
        return Check(name="key", status=Status.FAIL, detail=f"{KEY_ENV} is exported but empty")
    return Check(
        name="key",
        status=Status.FAIL,
        detail=f"missing: set {KEY_ENV} in the shell or ROOT/{ENV_FILE}",
    )


def _model_check(env_applied: Sequence[str]) -> Check:
    model = resolve_model()
    if MODEL_ENV in env_applied and os.environ.get(MODEL_ENV):
        source = f"{MODEL_ENV} from {ENV_FILE}"
    elif os.environ.get(MODEL_ENV):
        source = f"{MODEL_ENV} from the environment"
    elif MODEL_ENV in os.environ:
        source = f"default; {MODEL_ENV} is set but empty"
    else:
        source = "default"
    return Check(name="model", status=Status.OK, detail=f"{model} ({source})")


# --- the provider -------------------------------------------------------------


def skipped(reason: str) -> Check:
    """The provider line when no probe was made: `--offline`, or no key."""
    return Check(name="provider", status=Status.SKIP, detail=reason)


def calling_line(model: str) -> str:
    """Printed and flushed before the probe, so the price is on screen first."""
    return f"calling {model} once: a fixed probe, no project content is sent"


def live(model: str, client: Any = None) -> Check:
    """`proposer.probe` as one line.

    Every failure is the message a real run would print for the same cause —
    the credentials, the credit, a model nobody routes with tools — so what
    doctor says is what `samt .` would have said, minus the wait. `client`
    exists so tests can stand a fake where the SDK would be.
    """
    try:
        result = probe(model, client)
    except ProposerError as exc:
        return Check(name="provider", status=Status.FAIL, detail=str(exc))
    detail = "forced strict tool call accepted"
    if result.provider:
        detail += f" via {result.provider}"
    if result.answered_by and result.answered_by != model:
        detail += f" (answered as {result.answered_by})"
    if result.usage:
        detail += f"; {result.usage['in']} tokens in, {result.usage['out']} out"
    else:
        detail += "; no token count returned"
    if result.cost is not None:
        detail += f" (${_dollars(result.cost)})"
    return Check(name="provider", status=Status.OK, detail=detail, tokens=result.usage)


def _dollars(cost: float) -> str:
    """Enough decimals that a probe never reads as free: `0.0001`, `0.000044`."""
    text = f"{cost:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


# --- the two input files ------------------------------------------------------


def inputs(root: Path) -> list[Check]:
    """The `goal` and `state` lines, each file read and parsed on its own, so
    a missing goal file does not hide a broken state file."""
    root = Path(root)
    return [_goal_check(root), _state_check(root)]


def _goal_check(root: Path) -> Check:
    try:
        phases = parse_final_result(read_input(root / FINAL_RESULT))
    except LoaderError as exc:
        return Check(name="goal", status=Status.FAIL, detail=str(exc))
    criteria = [criterion for phase in phases for criterion in phase.criteria]
    todo = sum(1 for criterion in criteria if placeholder(criterion))
    written = len(criteria) - todo
    commands = sum(
        1 for criterion in criteria if not placeholder(criterion) and command_shaped(criterion)
    )
    detail = (
        f"{FINAL_RESULT}: {_n(len(phases), 'phase')}, {_n(len(criteria), 'criterion', 'criteria')}; "
        f"{commands} need --run-tests, {_n(todo, 'TODO placeholder')}"
    )
    if written == 0:
        return Check(
            name="goal",
            status=Status.WARN,
            detail=f"{detail} -- every criterion is a TODO placeholder: `samt .` calls no model until one is written",
        )
    if commands == written:
        return Check(
            name="goal",
            status=Status.WARN,
            detail=(
                f"{detail} -- every written criterion names a command result: "
                "plain `samt .` calls no model, pass --run-tests"
            ),
        )
    return Check(name="goal", status=Status.OK, detail=detail)


def _state_check(root: Path) -> Check:
    try:
        state = parse_project_state(read_input(root / PROJECT_STATE))
    except LoaderError as exc:
        return Check(name="state", status=Status.FAIL, detail=str(exc))
    return Check(
        name="state",
        status=Status.OK,
        detail=f"{PROJECT_STATE}: five sections present, {_n(len(state.done), 'Done item')}",
    )


# --- the outline --------------------------------------------------------------

_NOTE_LABELS: tuple[tuple[str, str], ...] = (
    ("minified", "minified, not outlined"),
    ("budget spent", "outline budget spent, not outlined"),
    ("could not be read as text", "not text, not outlined"),
    ("could not be read", "could not be read, not outlined"),
    ("over the outline size limit", "over the outline size limit, not outlined"),
    ("not valid Python", "not valid Python, not outlined"),
    ("syntax errors", "outlined with syntax errors"),
    ("outline truncated", "outline truncated"),
    ("not quotable", "some symbols omitted"),
)
"""`FileEntry.note` texts (`snapshot.py`, `languages.py`) to the label doctor
groups them under. Order matters where one text contains another."""

_LIST_LIMIT = 8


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
        Check(
            name="outline",
            status=Status.OK,
            detail=f"{_n(len(files), 'file')}; {with_symbols} with symbols",
        )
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
                Check(
                    name="outline",
                    status=Status.WARN,
                    detail=f"{language.name}: {_n(len(entries), 'file')}, parser unavailable ({reason})",
                )
            )
            continue
        declared = sum(1 for entry in entries if entry.symbols)
        nothing = [entry.path for entry in entries if not entry.symbols and entry.note is None]
        empty.extend(nothing)
        parts = [_n(len(entries), "file"), f"{declared} with symbols"]
        if nothing:
            parts.append(f"{len(nothing)} nothing declared")
        checks.append(
            Check(name="outline", status=Status.OK, detail=f"{language.name}: {', '.join(parts)}")
        )

    if unknown:
        ranked = sorted(unknown.items(), key=lambda pair: (-pair[1], pair[0]))
        checks.append(
            Check(
                name="outline",
                status=Status.OK,
                detail="no symbols, not a language Samt outlines: "
                + _listed([f"{count} {name}" for name, count in ranked], "more kinds"),
            )
        )
    if empty:
        checks.append(
            Check(name="outline", status=Status.OK, detail="nothing declared: " + _listed(empty, "more"))
        )

    noted: Counter[str] = Counter()
    for entry in files:
        if entry.note is None or "parser unavailable" in entry.note:
            continue  # a dark language has its own line above
        noted[_note_label(entry.note)] += 1
    for label, count in sorted(noted.items(), key=lambda pair: (-pair[1], pair[0])):
        checks.append(Check(name="outline", status=Status.OK, detail=f"{label}: {_n(count, 'file')}"))

    for note in snapshot.notes:
        if any(note.startswith(f"{name} files not outlined") for name in dark):
            continue  # the reason is already on that language's line
        checks.append(Check(name="outline", status=Status.WARN, detail=note))
    return checks


def _note_label(note: str) -> str:
    for text, label in _NOTE_LABELS:
        if text in note:
            return label
    return note


def _listed(items: Sequence[str], rest: str) -> str:
    shown = ", ".join(items[:_LIST_LIMIT])
    left = len(items) - _LIST_LIMIT
    return f"{shown} (+{left} {rest})" if left > 0 else shown


# --- the fold and the renderers -----------------------------------------------


def exit_code(checks: Sequence[Check]) -> int:
    """1 when any check FAILed, else 0 — the CLI's `EXIT_CONTRADICTED` and
    `EXIT_OK` numbers, meaning here "Samt cannot run as things stand" and
    "it can". Warnings and skips are neither."""
    return 1 if any(check.status is Status.FAIL for check in checks) else 0


def render_line(check: Check) -> str:
    return f"{check.name:<{NAME_WIDTH}}  {check.status.value:<4}  {check.detail}"


def render_text(checks: Sequence[Check]) -> str:
    return "\n".join(render_line(check) for check in checks)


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
