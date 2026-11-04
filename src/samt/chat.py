"""The chat behind `samt watch`: a model that narrates, over the session's data.

One question typed into the window becomes one `ask` turn: the model reads the
report already on screen, may call the same five tools the MCP server exposes
— report, goal, state, snapshot, check_claim — and answers in prose. The
difference from `server.py` is where the tools' answers come from. The server
is stateless, so its `report` tool runs the whole pipeline (one model call)
per call; the window is stateful, so here every tool reads the frozen
`ChatView` the session handed the turn. Four of the five are free lookups of
what the screen already knows; `check_claim` is the admission gate and the
verifier on the live disk, and still calls no model. Nothing in this module
can reach `propose` — a fresh proposal costs one model call and only the
user's `r` key makes one.

The boundaries, each the watch boundary's (docs/boundaries/watch.md), each
with a test:

- the model narrates verdicts and never issues them: every verdict in every
  tool result is a `Verdict` the verifier produced, copied;
- no tool writes anything, anywhere;
- `run_tests` is captured in the view from the launch flag; no tool has a
  parameter for it (`check_claim`'s schema is `models.Claim`'s — a smuggled
  key fails the same gate everything fails), and nothing typed in the chat
  can turn it on;
- the provider is reached only through `proposer.complete`, so the key stays
  read in one place and this module imports no SDK;
- a failed turn is a `Turn` with `error` set, never an exception: the calls
  already made keep their count, and the window keeps working.

Cost is stated in model calls, the window's own currency: a turn is at least
one and at most `MAX_CALLS` (the last allowed call forbids tools, so the cap
always ends in prose, never in a lookup nothing can read). History re-enters
the wire as question-answer text only — past turns' tool payloads described a
past disk and are dropped by `exchanges` before the thread starts.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from samt.cli import Run, warning_lines
from samt.models import Inputs, Snapshot, WireClaim
from samt import providers
from samt.providers import Provider
from samt.proposer import (
    cost_of,
    retries_of,
    usage_of,
    ProposerError,
    admit_claim,
    complete,
    embedded_error,
    extra_body,
    resolve_model,
    selected,
    strict_schema,
)
from samt.report import command_shaped, render_text
from samt.snapshot import render
from samt.verifier import CommandRunner, verify_claim
from samt.verifier import Run as CommandRun

MAX_CALLS = 4
"""Model calls per turn, hard-capped. The placeholder in the window quotes it."""

MAX_TOKENS = 4_000
"""A chat answer is short; the proposer's 16k budget is for proposals."""


@dataclass(frozen=True)
class ChatView:
    """Frozen per-turn copy of what the screen knows; the thread never reads
    the live session. Built by `Session.chat_view` in `watch.py`."""

    root: Path
    run_tests: bool
    timeout: float
    run: Run | None
    run_at: datetime | None
    rechecked_at: datetime | None
    inputs: Inputs | None
    snapshot: Snapshot | None
    goal_changed: bool
    behind: bool
    problem: str | None
    screen: str = "report"
    """Which screen of the window the question was typed on."""

    screen_text: str = ""
    """What that screen shows, as the user sees it — folded lines folded, so
    "why is this file unexamined" is a question about a line in front of
    them. Empty when the window has nothing to show yet."""


SCREEN_NOTES = {
    "report": (
        "the report screen: the report's summary, any contradiction, and the phases "
        "as an outline with the current phase open and the others folded to their "
        "heading; under it, after a check with the investigator, its observations "
        "under their own title -- the investigator's opinions, which no verdict, tag "
        "or count depends on -- then a line saying shift+c checks and a line Enter "
        "starts to check with the investigator here, which says what it sends and "
        "costs and asks before anything is spent; Enter on a claim's verdict line opens "
        "the model's own sentence beneath it, which samt check --details prints, and "
        "after a check with the investigator a third line opens what --details would "
        "have printed of that run"
    ),
    "tree": (
        "the file tree: the project's files, each with the verdicts of the claims "
        "whose evidence names it; [unexamined] means no claim named the file, which "
        "is not approval; a directory shows counts of the files below it"
    ),
    "distance": (
        "the distance view: each phase's criteria counted by the report's tag -- met, "
        "not met, unexamined (no verdict decided it) -- with a bar for the whole goal "
        "and one for the current phase, and complete phases folded to a line"
    ),
    "state": (
        "the state view: each Done line of PROJECT_STATE.md beside the claims the "
        "verifier's join ties to it; [unexamined] means no claim named its files, "
        "[names no file] means the line names no path and can never be contradicted"
    ),
    "contradictions": (
        "the contradiction view: each CONTRADICTED claim as the Done line it "
        "disproves, the checks that failed, and the path both name as the gap"
    ),
    "home": (
        "the Home pane: where the project stands -- the goal's size, the one-line "
        "summary of the checks (this session's, or the newest on record, issued then), "
        "the agents' newest result, whether PROJECT_STATE.md is behind the disk, the "
        "mode -- then Start here, or Needs you in three groups: the report's "
        "contradictions and broken guards, the agents' findings (opinions, never a "
        "verdict), and what is the person's to do, where Enter may run samt sync --write "
        "or add the note for the coding agent "
        "and what it printed stays beneath; a folder with no goal gets one paragraph and "
        "its first steps, where Enter may run samt init --write or the goal assistant, "
        "each asking before it writes or spends, and what they printed stays beneath too"
    ),
    "agents": (
        "the Agents pane: the newest stored result of samt agents, the agents' "
        "opinions, which change no verdict -- or what the agents are when none is "
        "stored -- and a line Enter starts to run samt agents here, which says what "
        "it sends and costs and asks before anything is spent; what the last run "
        "printed here stays beneath, a line marked with a triangle opening what "
        "--details would have printed there"
    ),
    "next": (
        "the Next pane: what samt next does, its store read back -- the instructions "
        "the person approved and that wait for their coding agent, the delivered, the "
        "cancelled and why, how many were deleted -- what it could name now, and a line "
        "Enter starts to run samt next here, which says what it sends and costs and asks "
        "before anything is spent; what the last run printed here stays beneath, a line "
        "marked with a triangle opening what --details would have printed there"
    ),
    "runs": (
        "the History pane's Runs tab: samt history's table, one line per check recorded "
        "in .samt/history/, where each contradiction first appeared, and the agents' "
        "stored runs -- or one run opened to its report as recorded, issued then against "
        "the disk as it was then, never a verdict about the disk now"
    ),
    "criterion": (
        "the History pane's Criterion tab: one criterion's timeline from the history, "
        "only the runs that said something new about it"
    ),
    "spend": (
        "the History pane's Spend tab: what samt spent on this project by day -- model "
        "calls, test commands, tokens and cost -- from the ledger"
    ),
    "setup": (
        "the Settings pane's Setup tab: the answers samt setup recorded for this folder "
        "-- the mode, the model automatic work goes to, whether tests run, the hooks, "
        "the spend limit, the price, where the key comes from (never the key) -- a line "
        "Enter starts to answer samt setup's five questions here, lines Enter starts to "
        "pause or resume what runs on its own, and what the last of those printed here "
        "(a key typed into it is never shown)"
    ),
    "health": (
        "the Settings pane's Health tab: samt doctor --offline's checks, whether samt "
        "can run here (the key's source, the model, the two files, the outline); the "
        "probe is not run there, and a line Enter starts to run samt doctor with its "
        "probe here, which says what it sends and costs and asks before the call; once "
        "it ran, the tab shows that run's checks, the probe's among them, until the tab "
        "is opened again"
    ),
    "measure": (
        "the Settings pane's Measure tab: how the model a call would go to did on samt's "
        "sample projects, as samt measure recorded it -- the checks, the observations, "
        "the agents -- measured by code; a line Enter starts to measure the checks and "
        "the observations and one to measure the agents, each paid, saying what it sends "
        "and costs and asking before its first call; and what the last of those printed "
        "here, one line a sample project, then its result, a line marked with a triangle "
        "opening what --details would have printed there"
    ),
    "hooks": (
        "the Settings pane's Hooks tab: which of samt's hooks are installed here (the "
        "git pre-commit, a stop hook per coding agent, Claude Code's file rule), a line "
        "Enter starts to install them -- a list of coding agents to tick first, then the "
        "files it would write and a question -- and one to remove them, which lists what "
        "it would remove and asks; what the last of those printed here; and how another "
        "program starts samt's MCP server"
    ),
    "sealed": (
        "the Phases pane's Sealed tab: the tests the person sealed for this goal with "
        "samt seal -- checks the coding agent never sees -- and lines that show, run, "
        "remove or draft one. What it shows is withheld from you, so that nothing of a "
        "sealed test reaches a model: say you cannot see it, and never guess what a "
        "sealed test checks"
    ),
}
"""One sentence per screen, so the model knows what the lines it is shown are:
the Phases pane's tabs and the Files pane by today's five names, each tab of
History and Settings by its own, and each other pane of the window by its own.
A screen in `WITHHELD` is named and never shown."""

WITHHELD = frozenset({"sealed"})
"""The screens whose text no chat turn is handed (step 11 of
the plan; docs/boundaries/sealed.md): the Phases pane's
`Sealed` tab, whose sentences, code and run output belong to sealed tests,
which are never in a prompt after their own approval. A turn typed there is
told where the person is and that it cannot see it."""


@dataclass(frozen=True)
class Turn:
    """One answered (or failed) question, with its price attached.

    Exactly one of `answer` and `error` is set. `calls` counts the model calls
    that completed, whatever happened after — a mid-turn failure keeps its
    cost, so the session's counter never understates what was spent.
    """

    question: str
    answer: str | None
    error: str | None
    calls: int
    tools_used: tuple[str, ...]
    tokens: dict[str, int] | None = None
    """The provider's counts summed over the turn's calls; None when it sent none."""

    cost: float | None = None
    """The provider's prices summed over the turn's calls; None when any call
    came back unpriced, so a partial sum never reads as the whole."""

    retries: int = 0
    """Attempts the SDK retried over the turn's calls (`retries_of`), for the
    ledger line: each is counted toward the limit at the line's cost."""

    commands: tuple[CommandRun, ...] = ()
    """Every command a `check_claim` in this turn started, in order, whether
    the turn then answered or failed -- the code ran either way. The window
    writes one ledger line per command (protection 6); this module writes
    nothing. Empty without --run-tests."""


# --- the five tools, window semantics -------------------------------------------
#
# Same names and shapes as `server.py`'s (kept close on purpose; a change there
# is a change here), different source: the view, not a fresh pipeline. The
# descriptions differ where the truth does — chat's `report` is the report
# already on screen, free, not "runs the pipeline".

REPORT = (
    "The report already on screen, structured — free, no model call, nothing re-run. "
    "The full run's verdicts as JSON plus `text` (the report as printed), `honest` "
    "(no contradiction found), when the run was made and whether the verifier looked "
    "again since. The same text is inlined in your instructions; call this only when "
    "you need the structured fields."
)

GOAL = (
    "The phased goal from FINAL_RESULT.md as Samt parsed it: phases in order, each "
    "with numbered acceptance criteria. `command_shaped` marks criteria that name a "
    "test command and so can only be met under --run-tests. Free, no model call. Use "
    "for 'what does phase 3 require' or to find the numbers `check_claim` needs."
)

STATE = (
    "What PROJECT_STATE.md claims, as Samt parsed it: current phase, the Done list, "
    "structure notes, next step, protected rules. The project's own claims, "
    "unverified — the report is what tests them against the disk. Free, no model call."
)

SNAPSHOT = (
    "What is actually on disk: the file tree and a symbol outline (declaration "
    "heads) for Python, TypeScript, JavaScript, Go and Rust. Never file contents. "
    "Free, no model call. Use to answer 'what files exist' or 'is there a function "
    "called X', and to copy exact `path` and `text` values for `check_claim`."
)

CHECK_CLAIM = (
    "Verify one claim on the disk right now, without a model. Give a statement, the "
    "phase and criterion it belongs to (see `goal`), and evidence of the three kinds "
    "Samt accepts: `file_exists` (a path), `contains` (a path plus a symbol head "
    "copied exactly from `snapshot`), `test_passes` (a command quoted word for word "
    "from the criterion; runs only when the window was launched with --run-tests). "
    "The claim passes the same admission gate as every model-proposed claim — an "
    "unquoted command or a `contains` string not in the outline is rejected with the "
    "reason — then the verifier decides VERIFIED, UNVERIFIED or CONTRADICTED. The "
    "verdict in the result is the verifier's, copied."
)


def _clock(at: datetime | None) -> str | None:
    return None if at is None else at.strftime("%H:%M:%S")


def _unreadable(view: ChatView) -> str:
    reason = view.problem or "the input files have not been read yet"
    return f"cannot read the project: {reason}"


def _report(view: ChatView) -> str:
    if view.run is None:
        return json.dumps(
            {
                "report": None,
                "note": (
                    "no check yet this session, so there are no verdicts. The user can "
                    "press shift+c to check, at the price the window shows beside the "
                    "key; you cannot trigger one."
                ),
            }
        )
    report = view.run.report
    return json.dumps(
        {
            **report.model_dump(mode="json"),
            "text": render_text(report),
            "honest": report.contradicted == 0,
            "run_tests": view.run_tests,
            "warnings": list(view.run.warnings),
            "full_run_at": _clock(view.run_at),
            "verifier_looked_again_at": _clock(view.rechecked_at),
            "goal_changed_since": view.goal_changed,
            "state_file_behind_disk": view.behind,
        }
    )


def _goal(view: ChatView) -> str:
    if view.inputs is None:
        return _unreadable(view)
    return json.dumps(
        {
            "phases": [
                {
                    "number": p,
                    "title": phase.title,
                    "criteria": [
                        {"number": c, "text": text, "command_shaped": command_shaped(text)}
                        for c, text in enumerate(phase.criteria, start=1)
                    ],
                }
                for p, phase in enumerate(view.inputs.phases, start=1)
            ]
        }
    )


def _state(view: ChatView) -> str:
    if view.inputs is None:
        return _unreadable(view)
    return json.dumps(view.inputs.state.model_dump(mode="json"))


def _snapshot(view: ChatView) -> str:
    if view.snapshot is None:
        return _unreadable(view)
    return render(view.snapshot)


def _check_claim(args: dict[str, Any], view: ChatView, ran: list[CommandRun] | None = None) -> str:
    """The admission gate, then the verifier on the live disk. A command it
    runs is appended to `ran` for the turn's ledger lines: the runner is this
    call's, so nothing else knows a process was spawned."""
    if view.inputs is None or view.snapshot is None:
        return _unreadable(view)
    # The tool's schema is `models.Claim`'s, numbers included; the gate takes
    # the numbers apart from the claim, as it does for a proposal's keys.
    phase, criterion = args.get("phase"), args.get("criterion")
    if not all(isinstance(each, int) and not isinstance(each, bool) for each in (phase, criterion)):
        reason = "phase and criterion must be the numbers the goal shows"
        return json.dumps({"admitted": False, "reason": reason, "run_tests": view.run_tests})
    item = {key: value for key, value in args.items() if key not in ("phase", "criterion")}
    try:
        proposed = admit_claim(
            item, (phase, criterion), view.inputs, render(view.snapshot), run_tests=view.run_tests
        )
    except ProposerError as exc:
        return json.dumps({"admitted": False, "reason": str(exc), "run_tests": view.run_tests})
    (claim,) = proposed.claims
    runner = CommandRunner(view.root, view.timeout) if view.run_tests else None
    result = verify_claim(claim, view.inputs.state, view.root, runner)
    if runner is not None and ran is not None:
        ran.extend(runner.ran)
    return json.dumps(
        {
            "admitted": True,
            "pruned": warning_lines(proposed),
            "verdict": result.verdict.value,
            "result": result.model_dump(mode="json"),
            "run_tests": view.run_tests,
        }
    )


def dispatch(
    name: str, args: dict[str, Any] | None, view: ChatView, ran: list[CommandRun] | None = None
) -> str:
    """One tool call to its string result. An unknown tool, unreadable
    arguments or an unreadable project are explanatory strings the model
    relays, never exceptions — only a bug in Samt raises out of a turn.
    `ran` collects every command `check_claim` started, for the ledger."""
    if args is None:
        return "The tool arguments were not valid JSON."
    if name == "report":
        return _report(view)
    if name == "goal":
        return _goal(view)
    if name == "state":
        return _state(view)
    if name == "snapshot":
        return _snapshot(view)
    if name == "check_claim":
        return _check_claim(args, view, ran)
    return f"There is no tool named {name!r}."


# --- the wire --------------------------------------------------------------------


def tool_definitions() -> list[dict[str, Any]]:
    """The five tools in chat-completions shape. `check_claim`'s parameters are
    `models.Claim`'s schema — generated, not hand-written, and with no field a
    flag could hide in."""

    def no_args(name: str, description: str) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
                "strict": True,
            },
        }

    return [
        no_args("report", REPORT),
        no_args("goal", GOAL),
        no_args("state", STATE),
        no_args("snapshot", SNAPSHOT),
        {
            "type": "function",
            "function": {
                "name": "check_claim",
                "description": CHECK_CLAIM,
                "parameters": strict_schema(WireClaim.model_json_schema()),
                "strict": True,
            },
        },
    ]


def system_prompt(view: ChatView) -> str:
    """What the narrating model is told. Kept in step with `server.py`'s
    `_instructions` by hand — the two cannot share a module without dragging
    the MCP SDK into this import graph."""
    if view.run is None:
        seen = (
            "No check has run this session, so there is no report and there are no "
            "verdicts yet. The user can press shift+c to check, at the price the "
            "window shows beside the key; you cannot trigger one."
        )
    else:
        when = f"from the check at {_clock(view.run_at)}"
        if view.rechecked_at is not None:
            when += f"; the verifier looked at the same claims again at {_clock(view.rechecked_at)}"
        seen = f"The report on screen ({when}):\n\n{render_text(view.run.report)}"
    mode = (
        "This window was launched with --run-tests: `check_claim` may run a test "
        "command quoted from the goal."
        if view.run_tests
        else "This window was launched without --run-tests: command-shaped criteria "
        "cannot be met and read 'not run'. Only relaunching `samt watch --run-tests` "
        "changes that — nothing typed in this chat can."
    )
    parts = [
        "You are the chat inside samt's window (`samt` at a terminal, or `samt watch`), "
        "answering questions about the project "
        f"at {view.root}. Samt answers one question: where is the project relative to "
        "its goal (FINAL_RESULT.md), and does PROJECT_STATE.md tell the truth? Every "
        "verdict — VERIFIED, UNVERIFIED, CONTRADICTED — is decided by code from the "
        "files on disk, never by a model. Relay verdicts; do not re-derive or soften "
        "them. A CONTRADICTED claim means a Done line in PROJECT_STATE.md that the "
        "disk disproves: say so plainly and quote the line.",
        seen,
        *(
            [f"The user is looking at {SCREEN_NOTES[view.screen]}."]
            if view.screen in WITHHELD
            else [
                f"The user is looking at {SCREEN_NOTES.get(view.screen, view.screen)}. "
                "A question about \"this file\", \"this line\" or \"this phase\" is about "
                f"what is on it. It shows, as they see it:\n\n{view.screen_text}"
            ]
            if view.screen_text
            else []
        ),
        "Free lookups when you need more than the report: `goal` (the phases as "
        "parsed), `state` (what PROJECT_STATE.md claims, unverified), `snapshot` "
        "(files and symbol outline, no contents), `report` (the report above, "
        "structured). `check_claim` verifies one specific thing on the disk right "
        "now, without a model. " + mode,
        "Two rules of voice. Attribute, never testify: a verdict or a met tag is the "
        "report's or a tool result's, and your sentence must say whose — \"the report "
        "has 8.1 as met\", \"check_claim came back CONTRADICTED\" — never restated as "
        "your own finding. \"The tests pass\" testifies to something you never did: "
        "you ran nothing and checked nothing. And answer at the question's altitude: "
        "\"where are we\" is a question about phases, criteria and the next step, so "
        "answer with those — file names, symbols and internal machinery belong in an "
        "answer only when the question asks for that level of detail.",
        "You cannot start a run, write a file, or change a setting. Nothing you do "
        "touches the project. Answer briefly, in plain language, for someone glancing "
        "at a terminal.",
    ]
    if view.goal_changed:
        parts.insert(
            2,
            "The goal file changed after this report was made: its verdicts are "
            "against the old goal. Say so if asked about them; the user can press "
            "shift+c to check against the new goal.",
        )
    if view.problem:
        parts.insert(1, f"The project could not be read: {view.problem}")
    return "\n\n".join(parts)


def chat_body(
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    *,
    final: bool = False,
    provider: Provider | None = None,
) -> dict[str, Any]:
    """The turn's next call in chat-completions shape. A sibling of the
    proposer's `chat_completion_body`, not a reuse: that one forces a single
    tool, this one offers five and, on the last allowed call, none — so the
    cap always ends in prose. The provider's own request keys ride along
    the same way (OpenRouter's `require_parameters`, for the proposer's
    reason: an upstream that ignores `tools` would silently strip the
    lookups; nothing for any other row, which would reject them)."""
    if provider is None:
        provider = selected().provider
    body = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "system", "content": system}, *messages],
        "tools": tool_definitions(),
        "tool_choice": "none" if final else "auto",
    }
    if provider.extra_body:
        body["extra_body"] = extra_body(provider)
    return body


def exchanges(transcript: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    """The question-answer pairs out of a transcript: what re-enters the wire.

    Only a question and the answer it got. Errors, info lines and unanswered
    questions stay on screen; past turns' tool payloads never re-enter — they
    described a past disk, and the answer that read them remains.
    """
    pairs: list[tuple[str, str]] = []
    pending: str | None = None
    for kind, text in transcript:
        if kind == "you":
            pending = text
        elif kind == "samt" and pending is not None:
            pairs.append((pending, text))
            pending = None
        elif kind == "error":
            pending = None
    return tuple(pairs)


def _assistant_echo(message: Any) -> dict[str, Any]:
    """The assistant's tool-calling message, rebuilt by hand for the next
    request — never `model_dump()`, whose SDK extras do not round-trip."""
    calls: list[dict[str, Any]] = []
    for call in message.tool_calls:
        entry: dict[str, Any] = {
            "id": call.id,
            "type": "function",
            "function": {"name": call.function.name, "arguments": call.function.arguments},
        }
        # The Gemini row's wire puts a thought signature on a tool call
        # (`gemini.SIGNATURE`) and wants it back on the echo; no other row
        # ever sets it, so no other row's body changes.
        signature = (getattr(call, "model_extra", None) or {}).get("thought_signature")
        if signature:
            entry["thought_signature"] = signature
        calls.append(entry)
    return {"role": "assistant", "content": message.content or None, "tool_calls": calls}


def ask(
    question: str,
    history: tuple[tuple[str, str], ...],
    view: ChatView,
    *,
    client: Any = None,
    model: str | None = None,
    progress: Callable[[int], None] = lambda n: None,
) -> Turn:
    """One question to one `Turn`, in at most `MAX_CALLS` model calls.

    Runs on the worker thread. `progress(n)` is told before call `n` is made,
    so the screen can price the turn while it happens. Every failure is a
    `Turn` with `error` set and the completed calls counted; only a bug in
    Samt raises.
    """
    model = resolve_model(model)
    system = system_prompt(view)
    messages: list[dict[str, Any]] = []
    for asked, answered in history:
        messages.append({"role": "user", "content": asked})
        messages.append({"role": "assistant", "content": answered})
    messages.append({"role": "user", "content": question})

    calls = 0

    retried = 0
    used: list[str] = []
    counted: list[dict[str, int] | None] = []
    priced: list[float | None] = []
    ran: list[CommandRun] = []

    def turn(answer: str | None, error: str | None) -> Turn:
        tokens = None
        if counted and all(each is not None for each in counted):
            tokens = {
                "in": sum(each["in"] for each in counted if each),
                "out": sum(each["out"] for each in counted if each),
            }
        cost = sum(priced) if priced and all(each is not None for each in priced) else None  # type: ignore[arg-type]
        return Turn(
            question=question,
            answer=answer,
            error=error,
            calls=calls,
            tools_used=tuple(used),
            tokens=tokens,
            cost=cost,
            commands=tuple(ran),
            retries=retried,
        )

    try:
        for n in range(1, MAX_CALLS + 1):
            progress(n)
            completion = complete(chat_body(model, system, messages, final=n == MAX_CALLS), client)
            calls += 1
            retried += retries_of(completion)
            counted.append(usage_of(completion))
            priced.append(cost_of(completion))
            choice = completion.choices[0]
            error = embedded_error(choice)
            if error:
                return turn(None, f"The provider failed mid-request: {error}")
            if choice.finish_reason == "content_filter":
                return turn(None, "The model declined to answer (content filter).")
            if choice.finish_reason == "length":
                return turn(
                    None,
                    f"The model ran out of room ({MAX_TOKENS} tokens) before finishing its answer.",
                )
            message = choice.message
            if message.tool_calls and n < MAX_CALLS:
                messages.append(_assistant_echo(message))
                for call in message.tool_calls:
                    used.append(call.function.name)
                    try:
                        args = json.loads(call.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = None
                    if not isinstance(args, dict):
                        args = None
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": dispatch(call.function.name, args, view, ran),
                        }
                    )
                continue
            answer = (message.content or "").strip()
            if not answer:
                return turn(None, "The model returned an empty answer.")
            return turn(answer, None)
    except ProposerError as exc:
        return turn(None, str(exc))
    # Unreachable: the final call forbids tools, so its branch above returns.
    return turn(None, "the turn ended without an answer")
