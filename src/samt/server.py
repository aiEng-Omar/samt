"""Samt as an MCP server: the same pipeline, served to a chat model over stdio.

`samt mcp [ROOT] [--run-tests] [--timeout N]` (see `cli.py`) builds the server
here and runs it. Five tools, all read-only, all over the one project ROOT
named at launch:

    report       the full run — where the project is, and whether
                 PROJECT_STATE.md's claims survive the disk (one model call)
    snapshot     file tree and symbol outline, no contents, no model
    goal         FINAL_RESULT.md as parsed
    state        PROJECT_STATE.md as parsed
    check_claim  one hand-built claim through the gate and the verifier

The chat model on the other end narrates; it never judges. Every verdict in
every result is a `Verdict` the verifier issued, copied into a result model
whose fields are the CLI's own (`ReportResult` *is* the `--json` document plus
the rendered text). The results are designed to be read, not re-derived: the
current phase, the next criterion, `honest`, and each contradiction with the
Done line it contradicts arrive complete.

`check_claim` is where the chat model gets to propose. Its claim goes through
`proposer.admit_claim` — the admission gate every model-proposed claim
passes: phase and criterion inside the goal, no verdict words in the
statement, a `contains` string that is a symbol head the outline lists under
that path (so the tool cannot be used as a yes/no probe over any file's bytes,
`.env` included), and a `test_passes` command quoted word for word from its
criterion while commands may run. Rejections come back with their reason.

The boundaries are the CLI's, unchanged, because nothing here adds logic:

* `--run-tests` is read from the launch command line and captured in
  `build`'s closure. No tool has a parameter for it; the SDK ignores unknown
  arguments, so a `run_tests` key in a call changes nothing. `.env` still
  fills only `env.ALLOWED`. To run commands, relaunch the server.
* ROOT is resolved once. No tool takes a path to a project; the paths inside
  `check_claim`'s evidence are confined by the verifier exactly as always.
* `report` is an automatic action. A chat model asking is not a person typing
  and stdio has no terminal, so `ledger.permit(terminal=False)` decides in
  every mode: Automatic under its limit runs, anything else is a `ToolError`
  with the reason (protection 8).
* The provider's key (`providers.select` says whose) is read only by
  `proposer.make_client`, inside `report`.
  No result model has a field that could carry it, and the errors that reach
  the client are the messages the CLI prints — the proposer already keeps the
  SDK's exceptions, and the header they hold, out of those. Anything else that
  goes wrong reaches the client as "Error executing tool …" and nothing more;
  the SDK keeps the traceback on stderr.
* Nothing writes. stdout is the protocol's; everything else goes through
  `logging`, which the SDK points at stderr.

No `__main__` here and no server at import time: `cli.mcp` calls `serve`.
"""

import logging
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from samt import ledger, trust
from samt.cli import full_run, spend, spend_commands, wire, warning_lines
from samt.env import apply as apply_env_file
from samt.loader import LoaderError, load
from samt.models import ClaimResult, Evidence, Inputs, ProjectState, Report, Snapshot, Verdict
from samt.proposer import ProposerError, admit_claim, bind
from samt.report import command_shaped, render_text
from samt.snapshot import SnapshotError, render, take
from samt.verifier import COMMAND_TIMEOUT, CommandRunner, verify_claim

log = logging.getLogger("samt")

NAME = "samt"
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
TOOLS = ("report", "snapshot", "goal", "state", "check_claim")

_STRICT = ConfigDict(extra="forbid", frozen=True)


# --- what the tools return ------------------------------------------------------
#
# Built on the contract models in `models.py`, never instead of them: a client
# that already reads `--json` reads `ReportResult` unchanged, and a verdict is
# only ever a `Verdict` the verifier produced.


class ReportResult(Report):
    """The `--json` document, plus what a narrator needs beside it."""

    text: str
    """The report exactly as `samt` prints it — written to be read top-down:
    current phase, next step, the criteria met / not met / unexamined, the
    claim counts beneath, contradictions first."""

    honest: bool
    """True when no claim was CONTRADICTED: PROJECT_STATE.md told no lie the
    disk could catch. `contradictions` lists each one when False."""

    run_tests: bool
    """Whether this server may run the commands the goal names. When False,
    command-shaped criteria read `verifiable: false` and cannot be met."""

    warnings: list[str] = []
    """Claims the gate dropped and evidence it pruned, one line each. Visible,
    never silent — but warnings, not verdicts."""


class SnapshotResult(Snapshot):
    """What is on disk, plus the outline text a `contains` claim may quote from."""

    text: str
    """The rendered outline: each file's path, its symbol heads indented
    beneath. Exactly what the proposing model sees, and the only strings
    `check_claim` accepts as `contains` evidence."""


class GoalCriterion(BaseModel):
    model_config = _STRICT

    number: int = Field(ge=1)
    text: str
    command_shaped: bool
    """True when the criterion states a command result. Such a criterion can
    only be met by a `test_passes` claim, and only under --run-tests."""


class GoalPhase(BaseModel):
    model_config = _STRICT

    number: int = Field(ge=1)
    title: str
    criteria: list[GoalCriterion]


class GoalResult(BaseModel):
    model_config = _STRICT

    phases: list[GoalPhase]


class CheckClaimResult(BaseModel):
    """One claim's fate: through the gate or not, and if through, its verdict."""

    model_config = _STRICT

    admitted: bool
    """False when the admission gate rejected the claim; `reason` says why and
    nothing was checked on disk."""

    reason: str | None = None
    pruned: list[str] = []
    """Evidence the gate removed from an admitted claim, one line each."""

    verdict: Verdict | None = None
    """The verifier's word, copied. None only when not admitted."""

    result: ClaimResult | None = None
    """The claim as checked, every check with its detail, and for CONTRADICTED
    the PROJECT_STATE.md Done line it contradicts."""

    run_tests: bool


# --- the server -----------------------------------------------------------------


def build(root: Path, *, run_tests: bool = False, timeout: float = COMMAND_TIMEOUT) -> MCPServer:
    """The server for one project, with commands enabled or not for its lifetime.

    Resolves `root` once and reads `ROOT/.env` once, as the CLI does at the
    start of a run. The five tools close over `root`, `run_tests` and
    `timeout`; nothing a client sends can change them.
    """
    root = root.resolve()
    _, env_problem = apply_env_file(root)
    bind(root)  # the project's choice of provider, as the CLI binds it
    if env_problem:
        log.warning(env_problem)

    server = MCPServer(NAME, instructions=_instructions(root, run_tests))

    @server.tool(name="report", description=REPORT, annotations=READ_ONLY)
    def report() -> ReportResult:
        warnings: list[str] = []
        # A chat model asking is not a person typing, and stdio has no
        # terminal: an automatic action in every mode (protection 8), read
        # fresh so a `samt pause` typed elsewhere lands on the next ask.
        # An entry that lost samt's fingerprint reads as Manual (protection
        # 9); the reason travels with the refusal, so the person is told.
        consent, trust_note = trust.load(root)
        if trust_note:
            log.warning(trust_note)
        ok, why = ledger.permit(consent, ledger.today(root), terminal=False, wire=wire(root))
        if not ok:
            raise ToolError(f"no model call: {why}" + (f" ({trust_note})" if trust_note else ""))
        try:
            run = full_run(
                root,
                run_tests=run_tests,
                timeout=timeout,
                warn=warnings.append,
                announce=lambda before: log.info("calling %s: 1 model call", before.model),
                tell=log.info,
            )
        except (LoaderError, SnapshotError, ProposerError) as exc:
            raise ToolError(str(exc)) from None
        # No history entry (a chat model asked, not a person), but the ledger
        # is complete: the call and every command it ran are written down.
        for note in spend(root, run, source="mcp"):
            log.warning(note)
        report = run.report
        return ReportResult(
            **report.model_dump(),
            text=render_text(report),
            honest=report.contradicted == 0,
            run_tests=run_tests,
            warnings=warnings,
        )

    @server.tool(name="snapshot", description=SNAPSHOT, annotations=READ_ONLY)
    def snapshot() -> SnapshotResult:
        try:
            found = take(root)
        except SnapshotError as exc:
            raise ToolError(str(exc)) from None
        return SnapshotResult(**found.model_dump(), text=render(found))

    @server.tool(name="goal", description=GOAL, annotations=READ_ONLY)
    def goal() -> GoalResult:
        return GoalResult(
            phases=[
                GoalPhase(
                    number=p,
                    title=phase.title,
                    criteria=[
                        GoalCriterion(number=c, text=text, command_shaped=command_shaped(text))
                        for c, text in enumerate(phase.criteria, start=1)
                    ],
                )
                for p, phase in enumerate(_inputs(root).phases, start=1)
            ]
        )

    @server.tool(name="state", description=STATE, annotations=READ_ONLY)
    def state() -> ProjectState:
        return _inputs(root).state

    @server.tool(name="check_claim", description=CHECK_CLAIM, annotations=READ_ONLY)
    def check_claim(
        statement: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "What is claimed, in one sentence. A description, not a verdict: "
                    "a statement containing VERIFIED, UNVERIFIED or CONTRADICTED is rejected."
                ),
            ),
        ],
        phase: Annotated[
            int, Field(ge=1, description="1-based phase number in FINAL_RESULT.md; see `goal`.")
        ],
        criterion: Annotated[
            int, Field(ge=1, description="1-based criterion number within that phase; see `goal`.")
        ],
        evidence: Annotated[
            list[Evidence],
            Field(
                min_length=1,
                description=(
                    "One or more pieces of machine-checkable evidence. `file_exists`: a "
                    "path relative to the project root. `contains`: a path plus a symbol "
                    "head copied exactly from `snapshot` (e.g. `def save`, `export function "
                    "login`). `test_passes`: the command as an argv list, quoted word for "
                    "word from the criterion's own text; runs only under --run-tests."
                ),
            ),
        ],
    ) -> CheckClaimResult:
        inputs = _inputs(root)
        try:
            shown = render(take(root))
        except SnapshotError as exc:
            raise ToolError(str(exc)) from None
        item = {
            "statement": statement,
            "evidence": [each.model_dump(mode="json") for each in evidence],
        }
        try:
            proposed = admit_claim(item, (phase, criterion), inputs, shown, run_tests=run_tests)
        except ProposerError as exc:
            return CheckClaimResult(admitted=False, reason=str(exc), run_tests=run_tests)
        (claim,) = proposed.claims
        runner = CommandRunner(root, timeout) if run_tests else None
        result = verify_claim(claim, inputs.state, root, runner)
        if runner is not None:
            for note in spend_commands(root, runner.ran, source="mcp"):
                log.warning(note)
        return CheckClaimResult(
            admitted=True,
            pruned=warning_lines(proposed),
            verdict=result.verdict,
            result=result,
            run_tests=run_tests,
        )

    return server


def serve(root: Path, *, run_tests: bool = False, timeout: float = COMMAND_TIMEOUT) -> None:
    """Build the server for `root` and run it over stdio until the client hangs up."""
    server = build(root, run_tests=run_tests, timeout=timeout)
    log.info("serving %s (run_tests=%s)", root.resolve(), run_tests)
    server.run(transport="stdio")


def _inputs(root: Path) -> Inputs:
    try:
        return load(root)
    except LoaderError as exc:
        raise ToolError(str(exc)) from None


def _instructions(root: Path, run_tests: bool) -> str:
    """What the client model is told. Kept in step with `chat.system_prompt`
    by hand — the two cannot share a module without dragging the MCP SDK into
    the chat's import graph."""
    mode = (
        "This server was launched with --run-tests: test commands quoted from the "
        "goal may run inside the project."
        if run_tests
        else "This server was launched without --run-tests: command-shaped criteria "
        "cannot be met and read 'not run'. Only relaunching `samt mcp --run-tests` "
        "changes that — no tool argument can."
    )
    return (
        f"Samt answers one question about the project at {root}: where is it relative "
        "to its goal (FINAL_RESULT.md), and does PROJECT_STATE.md tell the truth? "
        "Every verdict — VERIFIED, UNVERIFIED, CONTRADICTED — is decided by code from "
        "the files on disk, never by a model. Relay verdicts; do not re-derive or "
        "soften them. A CONTRADICTED claim means a Done line in PROJECT_STATE.md that "
        "the disk disproves: say so plainly and quote the line. "
        "Two rules of voice. Attribute, never testify: a verdict or a met tag is the "
        "report's or a tool result's, and your sentence must say whose — \"the report "
        "has 8.1 as met\", \"check_claim came back CONTRADICTED\" — never restated as "
        "your own finding. \"The tests pass\" testifies to something you never did: "
        "you ran nothing and checked nothing. And answer at the question's altitude: "
        "\"where are we\" is a question about phases, criteria and the next step, so "
        "answer with those — file names, symbols and internal machinery belong in an "
        "answer only when the question asks for that level of detail. "
        "Start with `report` for 'where are we', 'what's next' or 'is the state file "
        "honest' (it calls a model; call it once). Use `goal`, `state` and `snapshot` "
        "for cheap lookups, and `check_claim` to test one specific thing someone said "
        f"was done. {mode} Every tool is read-only; nothing here changes the project."
    )


# --- tool descriptions: what the client model reads to decide what to call -------

REPORT = (
    "Where is the project relative to its goal, and are PROJECT_STATE.md's claims true? "
    "Runs Samt's full check: reads FINAL_RESULT.md and PROJECT_STATE.md, snapshots the "
    "disk, has a model propose evidence-backed claims, and verifies every claim against "
    "the files — verdicts come from the disk, never from a model. Returns the current "
    "phase, the next criterion to work on, counts of VERIFIED / UNVERIFIED / CONTRADICTED "
    "claims, `honest` (no contradiction found), every contradiction (a Done line in "
    "PROJECT_STATE.md the disk disproves) with the checks that caught it, and `text`, "
    "the report as Samt prints it. Call this for 'where are we', 'what's next', 'is the "
    "state file honest', 'did the agent really finish X'. Slow (calls a model, walks "
    "the disk): call once and read the whole result rather than calling repeatedly."
)

SNAPSHOT = (
    "What is actually on disk: the file tree and a symbol outline (function, class, "
    "method and type declaration heads) for Python, TypeScript, JavaScript, Go and "
    "Rust. Never file contents. Fast, no model call. Use to answer 'what files exist', "
    "'is there a function called X', or to pick exact `path` and `text` values for "
    "`check_claim` — every symbol head is a literal slice of its file, and `text` is "
    "the outline as the proposing model sees it."
)

GOAL = (
    "The phased goal from FINAL_RESULT.md as Samt parsed it: phases in order, each with "
    "numbered acceptance criteria. `command_shaped` marks criteria that name a test "
    "command and so can only be met when the server runs with --run-tests. Fast, no "
    "model call. Use for 'what are the phases', 'what does phase 3 require', or to find "
    "the phase and criterion numbers `check_claim` needs."
)

STATE = (
    "What PROJECT_STATE.md claims, as Samt parsed it: current phase, the Done list, "
    "structure notes, next step, protected rules. These are the project's own claims, "
    "unverified — use `report` to test them against the disk. Fast, no model call."
)

CHECK_CLAIM = (
    "Verify one claim right now, without a model. Give a statement, the phase and "
    "criterion it belongs to (see `goal`), and evidence of the three kinds Samt "
    "accepts: `file_exists` (a path), `contains` (a path plus a symbol head copied "
    "from `snapshot`), `test_passes` (a command quoted word for word from the "
    "criterion; runs only when the server was launched with --run-tests). The claim "
    "passes the same admission gate as model-proposed claims — an unquoted command or "
    "a `contains` string that is not in the outline is rejected with the reason — then "
    "the verifier checks it on disk and returns VERIFIED, UNVERIFIED or CONTRADICTED "
    "with the detail of every check. Use to test a specific thing an agent or a person "
    "said was done."
)
