"""The one command: point Samt at a project, get the report.

`samt [ROOT] [--json] [--run-tests] [--timeout N]` runs the pipeline in
order — load the two input files, snapshot the disk, ask the model for claims,
verify them, fold the verdicts into a report, print it — and exits with a code
a hook can act on:

    0  a report was produced and nothing was CONTRADICTED
    1  a report was produced and at least one claim was CONTRADICTED
    2  no report could be produced: a missing input file, an unwalkable root,
       no credentials, a provider failure, or a bug in Samt itself

Stdout carries the report and nothing else, so a `--json` consumer either gets
a whole document or nothing. Every message goes to stderr, prefixed `samt:`.

`samt mcp [ROOT] [--run-tests] [--timeout N]` serves the same pipeline to an
MCP client over stdio (see `server.py`). It is dispatched here by name before
Typer sees the arguments, because `samt [ROOT]` and `samt mcp` cannot share
one Click group — an optional positional would swallow the word `mcp` — and
`samt .` must keep working exactly as it does. A project directory literally
named `mcp` is reached as `samt ./mcp`.

`samt sync [ROOT] [--write]` is the one thing in Samt that writes, and it
writes one file: the fenced block of PROJECT_STATE.md that `sync.py` derives
from the disk. Without `--write` it prints the diff and exits 1 if there is
one, like `git diff --exit-code`; with it, it writes and exits 0. Dispatched
by name like `mcp`, for the same reason. It calls no model and needs no key.
`samt .` never writes; it re-derives the block in memory and warns on stderr
when the file's copy is behind.

This module and `server.py` are the two allowed to see every stage. The stages
keep their own boundaries — the verifier still cannot reach the model, the
proposer still cannot reach the disk — and this file adds no logic of its own:
`pipeline` orders the calls, once, for both entry points, and `run` translates
outcomes into exit codes.

`--run-tests` is the one switch that lets Samt execute anything, and the two
commands here are the only places it is read — always from the command line,
never from a tool argument, an environment variable or a file in the project.
It reaches three stages as three plain arguments: the proposer is told
commands may run (and prunes them otherwise), the verifier is handed a
`CommandRunner` (and has none otherwise), the report is told how to label
command criteria. See CLAUDE.md, "Command execution". That includes
`ROOT/.env`, which is read before anything needs a credential: it may set the
two names in `env.ALLOWED` and nothing else, so it can spare the user an
`export` without gaining a say in what Samt runs.
"""

import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, TextIO

import typer

from samt.env import apply as apply_env_file
from samt.loader import LoaderError, load
from samt.models import Report
from samt.proposer import Proposed, ProposerError, propose
from samt.report import build, render_json, render_text
from samt.snapshot import SnapshotError, render, take
from samt.sync import STALE, SyncError, stale
from samt.sync import plan as plan_sync
from samt.sync import write as write_sync
from samt.verifier import COMMAND_TIMEOUT, CommandRunner, verify

EXIT_OK = 0
EXIT_CONTRADICTED = 1
EXIT_NO_REPORT = 2
EXIT_WOULD_CHANGE = 1
"""`samt sync` without --write: the file is behind the disk. The same number
as CONTRADICTED on purpose — for a hook, both mean "the state file is wrong"."""

# `add_completion=False`: one command, two inputs, nothing else — no
# `--install-completion` options. `pretty_exceptions_show_locals=False`: Typer
# would otherwise print local variables on a crash, and the proposer's locals
# include the SDK client that holds the API key.
app = typer.Typer(add_completion=False, pretty_exceptions_show_locals=False)

# The inputs `samt` and `samt mcp` share, defined once so the two commands
# cannot drift: same help, same bounds, same default.
RootArgument = Annotated[
    Path,
    typer.Argument(
        help="Project directory holding FINAL_RESULT.md and PROJECT_STATE.md.",
        show_default="current directory",
    ),
]
RunTestsOption = Annotated[
    bool,
    typer.Option(
        "--run-tests",
        help=(
            "Run the test commands FINAL_RESULT.md names (pytest, npm test, "
            "cargo test, ...) inside ROOT, so criteria like '`pytest tests/` "
            "passes' can be met. Off by default: running a project's tests "
            "runs its code, so pass this only for a project you trust as much "
            "as if you typed the command yourself."
        ),
    ),
]
TimeoutOption = Annotated[
    float,
    typer.Option(
        "--timeout",
        min=1,
        help=(
            "Seconds each command may take under --run-tests before its whole "
            "process tree is killed. Worst case wall time is one timeout per "
            "distinct command."
        ),
    ),
]


@app.command()
def run(
    root: RootArgument = Path("."),
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the report as JSON instead of text."),
    ] = False,
    run_tests: RunTestsOption = False,
    timeout: TimeoutOption = COMMAND_TIMEOUT,
) -> None:
    """Where is this project relative to its goal, and what is the next step?

    Reads FINAL_RESULT.md (the phased goal) and PROJECT_STATE.md (the claimed
    state) from ROOT, checks the project's files against them, and prints a
    report. Every verdict comes from the files on disk, never from the model.

    Credentials: OPENROUTER_API_KEY from the environment, or from ROOT/.env
    when the environment does not set it. SAMT_MODEL picks the model.

    Exit codes: 0 no contradiction. 1 at least one claim CONTRADICTED by the
    disk. 2 no report could be produced.

    `samt mcp [ROOT]` serves the same checks to an MCP client (Claude Code,
    Cursor) over stdio.
    """
    _utf8(sys.stdout)
    _utf8(sys.stderr)
    # Before anything reads a credential, and outside the try: a `.env` that is
    # missing, unreadable or full of variables Samt does not know is never a
    # reason to fail a run.
    _, env_problem = apply_env_file(root)
    if env_problem:
        print(f"samt: warning: {env_problem}", file=sys.stderr)
    try:
        report = pipeline(root, run_tests=run_tests, timeout=timeout, warn=_warn)
    except (LoaderError, SnapshotError, ProposerError) as exc:
        print(f"samt: {exc}", file=sys.stderr)
        raise typer.Exit(code=EXIT_NO_REPORT) from None
    except Exception:
        # A bug, not an outcome. Still exit 2 — a hook must never mistake a
        # crash for a contradiction — and hide nothing: the traceback follows.
        print("samt: internal error, this is a bug in Samt", file=sys.stderr)
        traceback.print_exc()
        raise typer.Exit(code=EXIT_NO_REPORT) from None

    print(render_json(report) if json_output else render_text(report), end="")
    raise typer.Exit(code=EXIT_CONTRADICTED if report.contradicted else EXIT_OK)


def pipeline(
    root: Path, *, run_tests: bool, timeout: float, warn: Callable[[str], None]
) -> Report:
    """The whole run, in order, for both entry points.

    Raises what the stages raise (`LoaderError`, `SnapshotError`,
    `ProposerError`); the caller decides what an error looks like. `warn`
    receives one line per dropped claim and pruned evidence as soon as the
    proposal is parsed — before verification, so a crash further on cannot
    swallow them. Dropped claims are visible, never silent, but they are
    warnings, not outcomes: the verdicts come from the report alone.
    """
    # Cheapest failure first: a missing input file is found in milliseconds,
    # before any walk of the disk and before anything reaches the network.
    inputs = load(root)
    # A state file that opted into `samt sync` and fell behind is a fact
    # about the file, said once here. Not a verdict: the block holds no claim.
    if stale(root):
        warn(STALE)
    snapshot_text = render(take(root))
    proposed = propose(snapshot_text, inputs, run_tests=run_tests)
    for line in warning_lines(proposed):
        warn(line)
    runner = CommandRunner(root, timeout) if run_tests else None
    results = verify(proposed.claims, inputs.state, root, runner)
    return build(results, inputs, run_enabled=run_tests)


def warning_lines(proposed: Proposed) -> list[str]:
    """One line per pruned evidence and per dropped claim, in claim order."""
    total = len(proposed.claims) + len(proposed.rejected)
    lines: list[tuple[int, str]] = []
    for each in proposed.pruned:
        what = (
            f"contains evidence {each.text!r} in {each.path}"
            if each.path is not None
            else f"test_passes evidence `{each.text}`"
        )
        lines.append(
            (each.index, f"claim {each.index + 1} of {total}: dropped {what} -- {each.reason}")
        )
    for each in proposed.rejected:
        lines.append((each.index, f"dropped claim {each.index + 1} of {total}: {each.reason}"))
    return [line for _, line in sorted(lines, key=lambda pair: pair[0])]


def _warn(line: str) -> None:
    print(f"samt: warning: {line}", file=sys.stderr)


def _utf8(stream: TextIO) -> None:
    """Make `stream` UTF-8 where it can be reconfigured; leave anything else alone.

    Windows consoles default to a legacy codepage that cannot encode the em
    dashes people put in phase titles, and the report passes user text through
    untouched. Elsewhere this is a no-op in effect.
    """
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8")
    except (ValueError, OSError):
        pass  # a closed or exotic stream is not worth failing the run over


# --- samt mcp -----------------------------------------------------------------

mcp_app = typer.Typer(add_completion=False, pretty_exceptions_show_locals=False)


@mcp_app.command()
def mcp(
    root: RootArgument = Path("."),
    run_tests: RunTestsOption = False,
    timeout: TimeoutOption = COMMAND_TIMEOUT,
) -> None:
    """Serve Samt to an MCP client (Claude Code, Cursor) over stdio.

    Five read-only tools over the project in ROOT: report, snapshot, goal,
    state and check_claim. Local only -- no network port, no account. The
    server serves this one project for its lifetime; no tool can point it
    elsewhere.

    --run-tests is decided here, at launch, and nowhere else: no tool
    argument, chat message, environment variable or file in the project can
    turn command execution on. To change it, relaunch.

    Credentials as for `samt`: OPENROUTER_API_KEY from the environment or
    ROOT/.env. The key is used by the server process and never leaves it.
    """
    _utf8(sys.stderr)  # stdout is the protocol's; the SDK owns it
    if not root.is_dir():
        print(f"samt: {root} is not a directory", file=sys.stderr)
        raise typer.Exit(code=EXIT_NO_REPORT)
    # Lazy on purpose: `samt .` never loads the MCP SDK.
    from samt.server import serve

    serve(root, run_tests=run_tests, timeout=timeout)


# --- samt sync ----------------------------------------------------------------

sync_app = typer.Typer(add_completion=False, pretty_exceptions_show_locals=False)


@sync_app.command()
def sync(
    root: RootArgument = Path("."),
    write: Annotated[
        bool,
        typer.Option(
            "--write",
            help=(
                "Write the block into ROOT/PROJECT_STATE.md (creating the file, "
                "with empty sections, if there is none). Without this flag "
                "nothing is written: the diff is printed and the exit code says "
                "whether there is one."
            ),
        ),
    ] = False,
) -> None:
    """Derive the disk half of PROJECT_STATE.md: files, directories, counts.

    The result is one fenced block (`<!-- samt:derived begin -->` ... `<!--
    samt:derived end -->`), replaced where it stands or appended once at the
    end. Everything you wrote is left byte for byte as it was. The block holds
    observations, never claims: it names no phase and no criterion, and `samt`
    ignores it when it reads the state file, so a Done line still has to be
    yours.

    No model is called and no key is needed. Exit codes: 0 the file is up to
    date (or was just written). 1 the file is behind the disk and --write was
    not given. 2 nothing could be derived.
    """
    _utf8(sys.stdout)
    _utf8(sys.stderr)
    try:
        planned = plan_sync(root)
    except (SnapshotError, SyncError) as exc:
        print(f"samt: {exc}", file=sys.stderr)
        raise typer.Exit(code=EXIT_NO_REPORT) from None
    except Exception:
        print("samt: internal error, this is a bug in Samt", file=sys.stderr)
        traceback.print_exc()
        raise typer.Exit(code=EXIT_NO_REPORT) from None

    name = planned.path.name
    if not planned.changed:
        print(f"samt: {name}: derived block up to date", file=sys.stderr)
        raise typer.Exit(code=EXIT_OK)
    if write:
        try:
            write_sync(planned)
        except SyncError as exc:
            print(f"samt: {exc}", file=sys.stderr)
            raise typer.Exit(code=EXIT_NO_REPORT) from None
        did = "created" if planned.before is None else "written"
        print(f"samt: {name}: derived block {did}", file=sys.stderr)
        raise typer.Exit(code=EXIT_OK)
    print(planned.diff)
    print(f"samt: {name} is behind the disk; pass --write to apply", file=sys.stderr)
    raise typer.Exit(code=EXIT_WOULD_CHANGE)


def main() -> None:
    """Console-script entry point: `samt = "samt.cli:main"` in pyproject.toml."""
    if sys.argv[1:2] == ["mcp"]:
        mcp_app(sys.argv[2:], prog_name="samt mcp")
    elif sys.argv[1:2] == ["sync"]:
        sync_app(sys.argv[2:], prog_name="samt sync")
    else:
        app()
