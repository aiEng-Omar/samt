"""`samt init`: both input files scaffolded for a project that has neither, written only on --write.

Samt's first minute has a trap in it. A user points it at a project that is
already half built, with no goal file and nothing recorded, and gets either
"FINAL_RESULT.md not found" or — after writing a vague goal — a report that is
entirely UNVERIFIED. This module writes the two files so the first real run
says something true. What it may write is bounded by the same rule that shaped
`samt sync`: a Done line is the assertion the verifier judges, so init never
writes one. A generated Done would be code's own observations dressed as a
human's word, and CONTRADICTED — a Done line the disk disproves — could never
reach it.

What each half is, and where it comes from:

- **PROJECT_STATE.md is `samt sync --write` on a missing file**, byte for
  byte: the five headings with every human line blank (`sync.SKELETON`) and
  the derived block of observations — files, directories, counts — beneath
  them. It is planned by `sync.plan` and written by `sync.write`, so the one
  module that writes the state file is still the one module that writes it,
  and init cannot grow a Done-writing path without going through sync, where
  Done is never written in any mode. Done is empty, and the CLI says so.
- **FINAL_RESULT.md refuses to guess intent.** A wrong goal file is worse than
  an empty one, and the loader needs at least one phase with one bullet, so
  the file holds one phase whose title and first criterion are marked `TODO`.
  What keeps that line from ever reading as met is code, not wording: a
  criterion starting with TODO is a *placeholder* (`models.placeholder`) — the
  proposer's gate rejects every claim against it and the report never marks it
  met, so a model that finds true facts about the disk cannot make a stub goal
  read "reached". (The first live run did exactly that before the rule
  existed.) The wording still names no path and no command phrase, so the
  line reads as a note to the human, never as "not run". Example shapes live in
  an HTML comment above the first heading, which the loader drops.
- **One criterion is derived, from manifests, never from a model:** the
  project's own test command, when a root-level manifest names one
  (`detect_runner`). "The tests pass" states a goal without guessing what is
  being built. The table is closed; every argv in it constructs a valid
  `TestPassesEvidence`, and the joined argv appears verbatim in the bullet so
  the proposer's grounding rule holds. The header comment names the manifest
  and says to delete the line if it is wrong.

No model, no key, no `.env`: nothing here is derivable by a model that is not
derivable by code, and CLAUDE.md parks "goal generation from a rough idea"
under Later. This module imports no LLM SDK and not the proposer.

Existing files are never touched. A file that exists is a *skip* (the other
half is still created; a note says so); both existing is "nothing to do". There
is no `--force`: the escape is deleting the file yourself. Both halves are
planned before either is written, and the goal file is written first so the
state file's derived block already lists it (`sync.plan(..., pending=...)`).
Without `--write` nothing is written: one screen says what each file would
hold (`Plan.rows`; the full text as a diff from nothing under `--details`)
and the exit code says whether there is anything to create.
"""

import difflib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from samt import screen, sync
from samt.loader import FINAL_RESULT, PROJECT_STATE, LoaderError, parse_final_result, unwritable
from samt.models import PLACEHOLDER, WRAPPER, placeholder

TODO = PLACEHOLDER
"""The marker on every line of the goal file the human must replace — the same
word `models.placeholder` keys on, so the report knows these lines are unwritten."""

PHASE_TITLE = f"Phase 1 — {TODO}: name the first milestone"
CRITERION = f"{TODO}: replace this line with one observable fact about the finished phase"
"""The one bullet every scaffolded phase needs to parse. A placeholder to the
proposer and the report (it starts with TODO), and by its words a note to the
human: no path, no command phrase."""

CARGO = ("cargo", "test")
GO = ("go", "test", "./...")
NPM = ("npm", "test")
PNPM = ("pnpm", "test")
YARN = ("yarn", "test")
PYTEST = ("pytest",)
MVN = ("mvn", "test")
GRADLEW = ("./gradlew", "test")
GRADLE = ("gradle", "test")
DOTNET = ("dotnet", "test")
SWIFT = ("swift", "test")
COMPOSER = ("composer", "test")
VENDOR_PHPUNIT = ("vendor/bin/phpunit",)
PHPUNIT = ("phpunit",)
BUNDLE_RSPEC = ("bundle", "exec", "rspec")
BUNDLE_RAKE = ("bundle", "exec", "rake", "test")
RAKE = ("rake", "test")
COMMANDS: tuple[tuple[str, ...], ...] = (
    CARGO,
    GO,
    NPM,
    PNPM,
    YARN,
    MVN,
    GRADLEW,
    GRADLE,
    DOTNET,
    SWIFT,
    COMPOSER,
    VENDOR_PHPUNIT,
    PHPUNIT,
    BUNDLE_RSPEC,
    BUNDLE_RAKE,
    RAKE,
    PYTEST,
    (*WRAPPER, *PYTEST),
)
"""Every argv `detect_runner` can return. Closed: a test constructs
`TestPassesEvidence` from each, so the table cannot drift from `models.RUNNERS`."""

PYTHON_PYTEST = ("python", "-m", "pytest")

CHOSEN: tuple[tuple[str, ...] | None, ...] = ((*WRAPPER, *PYTEST), PYTHON_PYTEST, NPM, CARGO, GO, None)
"""The guide's closed list of test commands, offered where `detect_runner`
finds none (the plan, item 1): the one chosen is
handed to the draft as a detected runner is, and `None` is "no test command
yet". Samt never runs a package manager or writes a manifest: the list
chooses the command, the coding agent makes it run. A test constructs
`TestPassesEvidence` from each, as from `COMMANDS`."""

CHOSEN_SOURCE = "you chose it while setting samt up; no manifest here names one yet"
"""A chosen runner's `Runner.source`: the words the draft's prompt says
beside the command, true of a choice as a manifest's are of a detection."""


def chosen_runner(argv: tuple[str, ...] | None) -> "Runner | None":
    """A row of `CHOSEN` as the draft takes a runner."""
    return None if argv is None else Runner(argv, CHOSEN_SOURCE)


_PYTEST_MANIFESTS = ("pyproject.toml", "setup.cfg", "tox.ini")
_NPM_STUB = "no test specified"
"""What `npm init` puts in `scripts.test`; a project that kept it has no tests."""
_GRADLE_MANIFESTS = ("build.gradle.kts", "build.gradle")
_PHPUNIT_MANIFESTS = ("phpunit.xml", "phpunit.xml.dist")


class InitError(Exception):
    """A file init would create cannot be written, or appeared since the plan."""


@dataclass(frozen=True)
class Runner:
    """A test command found on disk and the manifest that named it."""

    argv: tuple[str, ...]
    source: str
    """`pyproject.toml names pytest`, `package.json has a scripts.test` — the
    words the header comment uses to say why the line is there."""

    @property
    def command(self) -> str:
        return " ".join(self.argv)


@dataclass(frozen=True)
class Plan:
    """What `samt init` would do, computed without doing it.

    Both halves are planned before either is written. A half whose file exists
    is None here and a line in `skips`; nothing is ever planned over a file.
    """

    root: Path
    goal: bytes | None
    """FINAL_RESULT.md as it would be created; None when the file exists."""

    state: sync.Plan | None
    """sync's plan for the missing state file; None when the file exists."""

    skips: tuple[tuple[str, str], ...]
    """The halves left alone, as (file, words) rows for the screen:
    `(FINAL_RESULT.md, "already here; left as it is")`."""

    runner: Runner | None
    changed: bool
    diff: str
    """Each file to create, as a unified diff from nothing (behind
    `--details` since step 3 of the plan)."""

    rows: tuple[tuple[str, str], ...] = ()
    """Each file to create, as a (file, words) row for the screen: what the
    goal file holds (`goal_words`) and what the state file holds
    (`state_words`), in place of the diff."""


def plan(root: Path = Path("."), today: date | None = None) -> Plan:
    """Plan both files for `root` in memory. Raises `SnapshotError` for a root
    that cannot be walked (the state half needs the derived block)."""
    root = Path(root)
    today = today or date.today()
    skips: list[tuple[str, str]] = []
    rows: list[tuple[str, str]] = []
    diffs: list[str] = []

    goal = runner = None
    if _linked(root / FINAL_RESULT):
        skips.append((FINAL_RESULT, LINKED))
    elif (root / FINAL_RESULT).exists():
        skips.append((FINAL_RESULT, LEFT))
    else:
        runner = detect_runner(root)
        text = goal_text(_name(root), runner, today)
        goal = text.encode("utf-8")
        rows.append((FINAL_RESULT, goal_words(runner)))
        diffs.append(
            "\n".join(
                difflib.unified_diff(
                    [],
                    text.splitlines(),
                    fromfile="(no file)",
                    tofile=f"{FINAL_RESULT} (after samt init --write)",
                    lineterm="",
                )
            )
        )

    state = None
    if _linked(root / PROJECT_STATE):
        skips.append((PROJECT_STATE, LINKED))
    elif (root / PROJECT_STATE).exists():
        adds = screen.door("samt sync --write", terminal=f"`samt sync --write` adds {sync.KEPT}", window=f"sync adds {sync.KEPT} ({{place}})")
        skips.append((PROJECT_STATE, f"{LEFT} ({adds})"))
    else:
        # The goal file is written first, so the block lists it: a created
        # state file that is one file behind itself would nag on the next run.
        state = sync.plan(root, today, pending=(FINAL_RESULT,) if goal is not None else ())
        rows.append((PROJECT_STATE, state_words(state.kept)))
        diffs.append(state.diff)

    return Plan(
        root=root,
        goal=goal,
        state=state,
        skips=tuple(skips),
        runner=runner,
        changed=goal is not None or state is not None,
        diff="\n".join(diffs),
        rows=tuple(rows),
    )


LEFT = "already here; left as it is"
"""The words for a file init does not touch: it never overwrites."""

LINKED = "a link here; left as it is (Samt writes only the project's own files)"
"""The words for a file init does not write because a link stands where it
would go (`loader.unwritable`): a dangling link looks absent to `exists()`,
and writing it would create the file at the link's target."""


def _linked(path: Path) -> bool:
    """Whether a link of any kind stands at `path`, dangling or not."""
    try:
        return path.is_symlink() or path.is_junction()
    except OSError:
        return True


def goal_words(runner: Runner | None) -> str:
    """What the scaffolded goal file holds, in one clause: `the goal: 1
    phase with a TODO criterion, and `pytest` passes (pyproject.toml names
    pytest)`."""
    words = f"the goal: 1 phase with a {TODO} criterion"
    if runner is not None:
        words += f", and `{runner.command}` passes ({runner.source})"
    return words


def state_words(kept: str) -> str:
    """What the scaffolded state file holds, in one clause: `the state: five
    empty sections for you, and the part samt keeps: 4 files in 1
    directory, 0 test functions` (`kept` is `sync.Plan.kept`)."""
    return f"the state: five empty sections for you, and {sync.KEPT}: {kept}"


def write(planned: Plan) -> tuple[str, ...]:
    """Create what the plan says, goal first; the names created, in order.

    A file that appeared since the plan was made stops the write with nothing
    of it touched: init never overwrites, not even by a race, and never writes
    through a link (`loader.unwritable`). Raises
    `InitError` (goal half) or `SyncError` (state half) when a write fails.
    """
    created: list[str] = []
    for name, wanted in ((FINAL_RESULT, planned.goal), (PROJECT_STATE, planned.state)):
        why = unwritable(planned.root / name) if wanted is not None else None
        if why:
            raise InitError(f"{why}; nothing was written")
    if planned.goal is not None:
        path = planned.root / FINAL_RESULT
        if path.exists() or _linked(path):
            raise InitError(f"{path} appeared since the plan was made; nothing was written")
        try:
            path.write_bytes(planned.goal)
        except OSError as exc:
            raise InitError(f"{path} could not be written: {exc}") from None
        created.append(FINAL_RESULT)
    if planned.state is not None:
        why = unwritable(planned.state.path)
        if why:
            raise InitError(f"{why}; {PROJECT_STATE} was not written")
        if planned.state.path.exists() or _linked(planned.state.path):
            raise InitError(f"{planned.state.path} appeared since the plan was made; left as it is")
        sync.write(planned.state)
        created.append(PROJECT_STATE)
    return tuple(created)


# --- the goal file ----------------------------------------------------------------


def goal_text(name: str, runner: Runner | None, today: date) -> str:
    """FINAL_RESULT.md for a project called `name`: a header comment the loader
    drops, one TODO phase, and the runner's bullet when there is one."""
    # Short on purpose (the plan, step 3): the four shapes with
    # one example each, the backtick rule in one line, and the three rules a
    # goal file cannot do without. The longer explanation is docs/guide.md's.
    comment = [
        f"<!-- Written by `samt init` on {today}. Replace every {TODO}, then run `samt check`.",
        "A phase is a `## ` heading; each `- ` bullet under it is one criterion, in one of four shapes:",
        "  a path exists            — `src/todo/store.py` exists",
        "  a file contains a symbol — `src/todo/store.py` defines `class Store`",
        "  a test command passes    — `pytest tests/` passes   (runs only under --run-tests)",
        "  a test checks a symbol   — `pytest tests/test_store.py` passes and `src/todo/store.py` defines `class Store`",
        "Put a symbol in backticks as it is declared (`def login`): only that is an anchor samt can check.",
        "Write what must be true when the phase is finished, not what is true today.",
        f"Done lines belong in {PROJECT_STATE} and are yours alone: Samt never writes one.",
        f"Write in any language, but keep Samt's words in English: `{TODO}`, `guard:` and the five headings of {PROJECT_STATE}.",
    ]
    if runner is not None:
        comment.append(f"`{runner.command}` below is there because {runner.source}; delete the line if that is not your test command.")
    comment[-1] += " -->"
    criteria = [f"- {CRITERION}"]
    if runner is not None:
        criteria.append(f"- `{runner.command}` passes")
    lines = [f"# FINAL_RESULT — {name}", "", *comment, "", f"## {PHASE_TITLE}", *criteria]
    return "\n".join(lines) + "\n"


SCAFFOLD_MARK = "<!-- Written by `samt init` on "
"""The first words of `goal_text`'s header comment: what tells a goal file
init wrote from one a human did."""


def is_scaffold(text: str) -> bool:
    """True when the goal file is still what `samt init` wrote: its header
    comment, and every criterion either a TODO placeholder or one of the
    `COMMANDS` runner lines. The closed table rather than `detect_runner`, so a
    scaffold stays one when a manifest appears later; an edited title still
    counts — criteria decide, because a criterion is the assertion Samt
    checks. The goal assistant drafts over a scaffold and never over a
    human's criteria; anything that does not parse is not a scaffold."""
    if SCAFFOLD_MARK not in text:
        return False
    try:
        phases = parse_final_result(text)
    except LoaderError:
        return False
    runner_lines = {f"`{' '.join(argv)}` passes" for argv in COMMANDS}
    return all(
        placeholder(criterion) or criterion.strip() in runner_lines
        for phase in phases
        for criterion in phase.criteria
    )


def _name(root: Path) -> str:
    return root.resolve().name or "project"


# --- the one derived criterion ------------------------------------------------------


def detect_runner(root: Path) -> Runner | None:
    """The project's test command, from root-level manifests; None when no
    manifest names one. First match wins, in this order: Cargo, Go,
    npm-family, Maven, Gradle, dotnet, Swift, Composer, PHPUnit, RSpec, Rake,
    pytest. The manifest decides, not the language: a Kotlin project is a
    Gradle one. Reads nothing below the root but `tests/` (for `test_*.py`),
    `spec/` and `test/` (that they exist)."""
    root = Path(root)
    if (root / "Cargo.toml").is_file():
        return Runner(CARGO, "Cargo.toml is here")
    if (root / "go.mod").is_file():
        return Runner(GO, "go.mod is here")
    npm = _npm_runner(root)
    if npm is not None:
        return npm
    if (root / "pom.xml").is_file():
        return Runner(MVN, "pom.xml is here")
    for manifest in _GRADLE_MANIFESTS:
        if (root / manifest).is_file():
            if (root / "gradlew").is_file():
                return Runner(GRADLEW, f"{manifest} and gradlew are here")
            return Runner(GRADLE, f"{manifest} is here")
    dotnet = _dotnet_manifest(root)
    if dotnet is not None:
        return Runner(DOTNET, f"{dotnet} is here")
    if (root / "Package.swift").is_file():
        return Runner(SWIFT, "Package.swift is here")
    if _composer_tests(root):
        return Runner(COMPOSER, "composer.json has a scripts.test")
    for manifest in _PHPUNIT_MANIFESTS:
        if (root / manifest).is_file():
            if (root / "vendor" / "bin" / "phpunit").is_file():
                return Runner(VENDOR_PHPUNIT, f"{manifest} and vendor/bin/phpunit are here")
            return Runner(PHPUNIT, f"{manifest} is here")
    if (root / "Gemfile").is_file() and (root / "spec").is_dir():
        return Runner(BUNDLE_RSPEC, "Gemfile and spec/ are here")
    if (root / "Rakefile").is_file() and (root / "test").is_dir():
        if (root / "Gemfile.lock").is_file():
            return Runner(BUNDLE_RAKE, "Rakefile, test/ and Gemfile.lock are here")
        return Runner(RAKE, "Rakefile and test/ are here")
    pytest_source = _pytest_signal(root)
    if pytest_source is not None:
        argv = (*WRAPPER, *PYTEST) if (root / "uv.lock").is_file() else PYTEST
        return Runner(argv, pytest_source)
    return None


def _dotnet_manifest(root: Path) -> str | None:
    """The first `*.sln` or `*.csproj` in the root's own listing, by name."""
    try:
        names = sorted(entry.name for entry in root.iterdir() if entry.is_file())
    except OSError:
        return None
    for suffix in (".sln", ".csproj"):
        for name in names:
            if name.lower().endswith(suffix):
                return name
    return None


def _composer_tests(root: Path) -> bool:
    """`composer.json` with a real `scripts.test`: the npm rule, same stub check."""
    manifest = root / "composer.json"
    if not manifest.is_file():
        return False
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    scripts = data.get("scripts") if isinstance(data, dict) else None
    script = scripts.get("test") if isinstance(scripts, dict) else None
    if isinstance(script, list):
        script = " ".join(part for part in script if isinstance(part, str))
    return isinstance(script, str) and bool(script.strip()) and _NPM_STUB not in script


def _npm_runner(root: Path) -> Runner | None:
    manifest = root / "package.json"
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    scripts = data.get("scripts") if isinstance(data, dict) else None
    script = scripts.get("test") if isinstance(scripts, dict) else None
    if not isinstance(script, str) or not script.strip() or _NPM_STUB in script:
        return None
    if (root / "pnpm-lock.yaml").is_file():
        return Runner(PNPM, "package.json has a scripts.test and pnpm-lock.yaml is here")
    if (root / "yarn.lock").is_file():
        return Runner(YARN, "package.json has a scripts.test and yarn.lock is here")
    return Runner(NPM, "package.json has a scripts.test")


def _pytest_signal(root: Path) -> str | None:
    if (root / "pytest.ini").is_file():
        return "pytest.ini is here"
    if (root / "conftest.py").is_file():
        return "conftest.py is here"
    for manifest in _PYTEST_MANIFESTS:
        path = root / manifest
        if not path.is_file():
            continue
        try:
            if "pytest" in path.read_text(encoding="utf-8-sig"):
                return f"{manifest} names pytest"
        except (OSError, UnicodeDecodeError):
            continue
    tests = root / "tests"
    if tests.is_dir() and next(tests.rglob("test_*.py"), None) is not None:
        return "tests/ holds test_*.py files"
    if next(root.glob("test_*.py"), None) is not None:
        return "test_*.py files are here"
    return None
