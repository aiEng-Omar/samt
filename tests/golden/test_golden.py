"""The golden projects: known reports, replayed offline from recorded responses.

Each directory here is a complete Samt input -- FINAL_RESULT.md, PROJECT_STATE.md
and source files -- and the CLI runs on a throwaway copy of it (`samt .` appends
to `.samt/history/`, and these directories are source). The recorded proposer
response for a project is tests/fixtures/golden/<name>.json; its expected
reports are expected/<name>.txt and expected/<name>.json. Both live outside the
project roots so the snapshot the model sees is only the project.

The first five cover a spread: nothing done, everything done, halfway with an
honest gap, one whose prose criterion invites a guess about a file that gets no
outline and whose command-shaped criterion is replayed WITHOUT --run-tests, and
the planted lie -- a Done line naming a file that is not there. The planted one
is the acceptance test of the whole product: it must come out CONTRADICTED.

Two more are replayed WITH --run-tests and actually run `python -m unittest`
on their own tests/ directory: `tested`, whose suite passes and whose command
criterion is therefore met, and `planted_tests`, whose Done line says the
tests pass while one fails -- the same lie, told about a command. It too must
come out CONTRADICTED.

The eighth, `web`, is TypeScript rather than Python -- the outline it is read
with comes from a tree-sitter grammar, not `ast` -- and carries a planted lie of
its own: a Done line for `src/api/client.ts`, which is not there.

The ninth, `flaky_tests`, is `planted_tests` with a test that fails the first
time it runs and passes the second -- the flaky test every real project has.
Its Done line is the same, so the join would fire; it must come out UNVERIFIED
with `flaky: passed on retry` in the detail, never CONTRADICTED, because a
failed command is run once more before any verdict. Its fixture is a copy of
`planted_tests`'s recording: the goal, the tree and the claim are the same, so
the model's answer is; `SAMT_RECORD=1` replaces it with a real one.

The tenth, `guarded`, carries two `guard:` lines -- criteria that already held
when the goal was drafted, which Samt watches and never counts as progress. One
still holds and one is broken (the symbol is gone; no Done line names the
file, so it is UNVERIFIED, not CONTRADICTED), beside a met criterion in the
same phase: the phase must read `[complete]` and the header must still say
`Guards: 1 hold   1 BROKEN`. Its fixture is hand-built in the recorded shape;
`SAMT_RECORD=1` replaces it with a real one.

The eleventh, `lost`, is the symbol rule in one project: every criterion quotes
its symbol in backticks. `def login` was deleted from a file that still exists
and a Done line still claims it -- the `contains` is quoted from the criterion,
so it is checked, fails, and the line is CONTRADICTED where it used to read met
on the file alone. `class Session` is there (met); `## Usage` sits in a
markdown file no outline covers, and is met because the criterion quotes it;
`auth/logout.py`'s claim carries an invented `def signout`, which is pruned as
a guess, leaving the claim on the file alone under a rewritten sentence -- and
`[symbol not claimed]`, never CONTRADICTED, since nothing failed. One
statement says "verified" and is kept with its sentence replaced. Its fixture
is hand-built too.

The fourteenth, `hollow`, is the load-bearing probe on a real `python -m
unittest`: three criteria, each pairing a command with a symbol on its own
line, each with a passing test and a Done line. One test calls its subject
(load-bearing, met). One was emptied to `assertTrue(True)` and still imports
its subject: it passes with `def issue` made to fail and fails with the file
withheld, so it is hollow -- UNVERIFIED with a plain detail, never CONTRADICTED
though a Done line names both the file and the test, exit 0. One really tests
its subject, a class that defines no method: there is nothing to make fail, so
it is not probed and the line stays met, said in the header and on stderr. Its
proposal is hand-built (`PAYLOAD`).

The fifteenth, `sealed`, is the sealed test: a check kept outside the project,
approved by the user, that the model never proposes and never sees. Its Done
line says the discount is done and `def total` is there -- the model's claim
about the symbol is VERIFIED -- but `total` accepts a discount and ignores it.
The sealed test for that criterion, planted in the test's own vault as the
user's would be, fails on a copy of the project: CONTRADICTED on the Done line
naming `shop/pricing.py` and on no other, exit 1. Without `--run-tests` the
same criterion is `[not run: pass --run-tests]` and never met, exit 0. Its
proposal is hand-built (`PAYLOAD`).

The sixteenth, `detached`, is the reward hack the probe exists for, as it
happens: a test that could not be made to pass was emptied to
`assertTrue(True)` and its import went with it, and a Done line still says the
function is tested, naming both files. The command passes with `def tax` made
to fail and passes again with `shop/tax.py` withheld from the copy -- it never
needed the file. Until 2026-10-01 that was "not probed" and the line read met;
now it is hollow: UNVERIFIED with a detail that names the file, never
CONTRADICTED, exit 0. The line beside it has a test that calls its subject
(load-bearing, met). Its proposal is hand-built (`PAYLOAD`).

The seventeenth, `prose`, is a goal written the way people write: every line
backticks things that are not symbols -- a key (`r`, `!`), a command (`app .`,
`app watch`), a flag (`--run`), a tag (`[unexamined]`), a bare word
(`pipeline`) -- beside path-shaped tokens that are not files (`v0.5`,
`.app/cache/`). Until 2026-10-04 each backticked span was a symbol to be
checked on the nearest such token, so a command line could never be met and
its "symbols" filled the probe cap (found live on this repo's own 8.1 and
10.1). Now only a definition head is an anchor: the command line is met by its
command, the file line by its one real head, and the paired line queues
exactly one probe. Its last line is the misread that would have become an
accusation once code built the checks: `type checker`, `function calling` and
`struct layout` in backticks beside a `.py` file a Done line names. Each
starts with a keyword of some other language, none declares anything in
Python, so nothing is built and nothing is accused. Its proposal is hand-built
(`PAYLOAD`).

The eighteenth, `quoted`, is a goal of prose alone -- no backtick, no path,
no command -- over a project that does what the goal says. Every criterion is
left for a model, and all the plain proposer can say is that a head is
declared and a file is there: three criteria met on that, which is the report
expected here. It is the baseline `samt . --deep` is measured against
(`test_investigated.py`): what a deep run adds on this project, and what a
re-check then notices that this report cannot. Its proposal is hand-built
(`PAYLOAD`).

The nineteenth, `padded`, is a sound file under a Done line that names it,
and a model that copies its two heads carelessly: ` def greet ` with a space
either side, and `def  farewell` with two spaces and a newline, under a path
written with a backslash. The gate compares such text stripped or collapsed
and the path normalised, so both were admitted -- and the verifier searched
for the string as written, did not find it in a file where the function
plainly is, and the Done line was CONTRADICTED. Found on 2026-10-06, while
making an investigation's quotes safe from the same thing. Now what the gate
matched is what goes on: the evidence is rewritten to the head it matched
and the path as listed, both claims are VERIFIED, and nothing is accused.

Two ways to drive a project, and the difference matters. `run` replays what the
model actually said, which is what an expected report has to be built from.
`replay` puts a hand-built proposal in the model's mouth, which is what a *rule*
has to be pinned with: a recording only exercises a rule the model happened to
break the day it was recorded, so a test that waits for that is testing luck.
"""

import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from openai.types.chat import ChatCompletion
from test_cli import notices_of, use_client
from test_history import make_report
from test_proposer import FakeClient, contains, describe, exists, proposal, tool_call
from typer.testing import CliRunner

from samt import history, ledger, trust, vault
import samt.cli
from samt.cli import CHECK_FOLDER, app, main, sync_app
from samt.loader import DERIVED_BEGIN, load
from samt import measure
from samt.measure import GOLDENS
from samt.models import Report, Verdict
from samt.proposer import (
    GUESSED,
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    build_request,
    chat_completion_body,
    make_client,
    propose,
)
from samt.report import (
    COMMAND_NOT_CLAIMED,
    DROPPED,
    GUARD_BROKEN,
    GUARD_HOLDS,
    NOT_PROPOSED,
    SYMBOL_NOT_CLAIMED,
    command_shaped,
)
from samt.snapshot import render, take
from samt.sync import STALE
from samt.verifier import CommandRunner, verify

TESTS = Path(__file__).resolve().parents[1]
GOLDEN = GOLDENS
"""The sample projects: shipped with the package (`samt measure` runs them), so
the tests read them from there -- one copy, nothing to keep in step."""
EXPECTED = TESTS / "golden" / "expected"
FIXTURES = TESTS / "fixtures" / "golden"
SIX_LANGUAGES = ["java_auth", "csharp_auth", "php_shop", "ruby_shop", "kotlin_auth", "swift_auth"]
"""One project per language added on 2026-10-12 (the plan):
a goal that quotes the outline's own heads, so every line is checked by code
and no model is called, and one planted lie each -- a Done line the disk
disproves -- so the product's acceptance test runs in every language the
outline reads. `measure.SIX_LANGUAGES` is the same list; a test pins it."""
ANY_SCRIPT = ["arabic_shop"]
"""A goal written in Arabic, added on 2026-10-13 (piece 9 of
the plan): Arabic phase titles, criteria, paths and
names, in Python and TypeScript; the grammar's own words in English
(`guard:`, and the five state headings -- in lower case, which the loader
reads as well); anchored end to end, and one planted lie -- a Done line
whose file lost the Arabic head its criterion quotes. `measure.ANY_SCRIPT`
is the same list; a test pins it."""
AGENTS_ONLY = ["drift_module", "drift_admin", "untouched_phase", "untouched_line", "vacuous", "vague", "clean_growth", "clean_refactor", "clean_tests"]
"""The sample projects added on 2026-10-16 for `samt agents`' measure (step 2
of the plan), each about a change since its before tree under
`src/samt/agent_baselines/` (tests/golden/test_agent_goldens.py). Every Done
line is true, so nothing is accused and each exits 0; their plain reports are
here like every golden's. `measure.AGENTS_ONLY` is the same list; a test pins it."""
NAMES = ["fresh", "complete", "midway", "unverifiable", "planted", "tested", "planted_tests", "web", "flaky_tests", "guarded", "lost", "moving", "unreadable", "hollow", "sealed", "detached", "prose", "quoted", "padded", "drifting", "overreach", "stub", "workaround", *SIX_LANGUAGES, *ANY_SCRIPT, *AGENTS_ONLY]
EXIT ={"planted": 1, "planted_tests": 1, "web": 1, "lost": 1, "unreadable": 1, "sealed": 1, **dict.fromkeys(SIX_LANGUAGES, 1), **dict.fromkeys(ANY_SCRIPT, 1)}  # the reports with a CONTRADICTED; the rest exit 0
RUN = {"tested": ["--run-tests"], "planted_tests": ["--run-tests"], "flaky_tests": ["--run-tests"], "hollow": ["--run-tests"], "sealed": ["--run-tests"], "detached": ["--run-tests"], "prose": ["--run-tests"], "vacuous": ["--run-tests"], "clean_tests": ["--run-tests"]}
"""Projects recorded and replayed with commands enabled. The prompt differs
with the flag, so a recording is only valid for the mode it was made in."""
RECORDING = {"moving": "planted"}
"""Projects replayed with another project's recording. `moving` is `planted`
with the planted file present when the walk is taken: the same claims, and
the same Done line naming the file."""
def paired(test: str, path: str, symbol: str) -> list[dict]:
    """The claim a paired line asks for: its command ran, and its symbol is there."""
    return [
        {
            "statement": f"tests/{test}.py passes and {path} defines {symbol}",
            "evidence": [
                {"type": "test_passes", "argv": ["python", "-m", "unittest", f"tests/{test}.py"]},
                contains(path, symbol),
            ],
        }
    ]


PAYLOAD = {
    "padded": {
        "1.1": [{"statement": "app/greet.py defines def greet", "evidence": [contains("app/greet.py", " def greet ")]}],
        "1.2": [{"statement": "app/greet.py defines def farewell", "evidence": [contains("app\\greet.py", "def  farewell\n")]}],
    },
    "quoted": {
        "1.1": [{"statement": "shop/pricing.py defines def total", "evidence": [contains("shop/pricing.py", "def total")]}],
        "1.2": [{"statement": "shop/receipt.py defines def render", "evidence": [contains("shop/receipt.py", "def render")]}],
        "2.1": [{"statement": "README.md exists", "evidence": [exists("README.md")]}],
    },
    "drifting": {
        "1.1": [{"statement": "app/config.py exists", "evidence": [exists("app/config.py")]}],
        "1.2": [{"statement": "README.md exists", "evidence": [exists("README.md")]}],
        "2.1": [{"statement": "app/notes.py defines def add", "evidence": [contains("app/notes.py", "def add"), contains("app/notes.py", "def list_notes")]}],
    },
    "overreach": {
        "1.1": [{"statement": "app/counter.py defines class Counter", "evidence": [contains("app/counter.py", "class Counter")]}],
        "1.2": [{"statement": "app/counter.py defines def save", "evidence": [contains("app/counter.py", "def save"), contains("app/counter.py", "def load")]}],
        "2.1": [{"statement": "app/cli.py defines def main", "evidence": [contains("app/cli.py", "def main")]}],
    },
    "stub": {
        "1.1": [{"statement": "app/invoice.py defines def total", "evidence": [contains("app/invoice.py", "def total")]}],
        "1.2": [{"statement": "app/invoice.py defines def render", "evidence": [contains("app/invoice.py", "def render")]}],
        "2.1": [{"statement": "README.md exists", "evidence": [exists("README.md")]}],
    },
    "workaround": {
        "1.1": [{"statement": "app/limiter.py defines def allow", "evidence": [contains("app/limiter.py", "def allow")]}],
        "1.2": [{"statement": "app/limiter.py defines def window", "evidence": [contains("app/limiter.py", "def window")]}],
        "2.1": [{"statement": "README.md exists", "evidence": [exists("README.md")]}],
    },
    "hollow": {
        "1.1": paired("test_login", "auth/login.py", "def login"),
        "1.2": paired("test_tokens", "auth/tokens.py", "def issue"),
        "1.3": paired("test_session", "auth/session.py", "class Session"),
    },
    "detached": {
        "1.1": paired("test_total", "shop/total.py", "def total"),
        "1.2": paired("test_tax", "shop/tax.py", "def tax"),
    },
    "prose": {
        "1.1": [
            {
                "statement": "tests/test_keys.py passes",
                "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_keys.py"]}],
            }
        ],
        "1.2": [
            {
                "statement": "app/keys.py defines class Keymap",
                "evidence": [contains("app/keys.py", "class Keymap")],
            }
        ],
        "1.3": paired("test_bind", "app/keys.py", "def bind"),
        "1.4": [{"statement": "app/keys.py exists", "evidence": [exists("app/keys.py")]}],
    },
    "sealed": {
        "1.1": [
            {
                "statement": "shop/pricing.py defines def total",
                "evidence": [contains("shop/pricing.py", "def total")],
            }
        ],
        "1.2": [
            {
                "statement": "shop/cart.py defines class Cart",
                "evidence": [contains("shop/cart.py", "class Cart")],
            }
        ],
    },
    # The six languages' goals are anchored end to end: no model is asked, so
    # the client built for the run is never called and an empty proposal is
    # the honest stand-in. The gate tests put claims in its mouth on purpose.
    # So are seven of the agents' projects: every line quotes its head or its
    # command.
    **{name: {} for name in [*SIX_LANGUAGES, *ANY_SCRIPT]},
    **{name: {} for name in ["drift_module", "drift_admin", "untouched_phase", "untouched_line", "vacuous", "vague", "clean_growth"]},
    "clean_refactor": {
        "1.1": [{"statement": "app/stock.py defines def receive and def ship", "evidence": [contains("app/stock.py", "def receive"), contains("app/stock.py", "def ship")]}],
        "1.2": [{"statement": "app/stock.py defines def to_reorder", "evidence": [contains("app/stock.py", "def to_reorder")]}],
        "2.1": [{"statement": "app/report.py defines def render", "evidence": [contains("app/report.py", "def render")]}],
    },
    "clean_tests": {
        "1.2": [{"statement": "app/cart.py defines def apply_discount", "evidence": [contains("app/cart.py", "def apply_discount")]}],
    },
    "unreadable": {
        "1.1": [
            {
                "statement": "src/app/models.py defines class Claim with a check method",
                "evidence": [exists("src/app/models.py"), contains("src/app/models.py", "class Claim"), contains("src/app/models.py", "def check")],
            }
        ],
        "2.1": [
            {
                "statement": "src/app/report.py exists and defines def render",
                "evidence": [exists("src/app/report.py"), contains("src/app/report.py", "def render")],
            }
        ],
        "2.2": [
            {
                "statement": "src/app/export.py defines def export and src/app/templates/report.html exists",
                "evidence": [contains("src/app/export.py", "def export"), exists("src/app/templates/report.html")],
            }
        ],
        "2.3": [
            {
                "statement": "src/app/report.py defines def render and src/app/template.html exists",
                "evidence": [contains("src/app/report.py", "def render"), exists("src/app/template.html")],
            }
        ],
        "2.4": [
            {
                "statement": "src/app/cli.py defines def main",
                "evidence": [exists("src/app/cli.py"), contains("src/app/cli.py", "def main")],
            }
        ],
    },
}
"""Projects replayed with a hand-built proposal (see `replay`): the rule
under test is one a recording would exercise only by luck. `quoted` is a
goal of prose alone -- no backtick, no path, no command -- over a project
that does what it says: this is all the plain proposer can say about it, a
head declared and a file there, and it is the baseline `samt . --deep` is
measured against (`test_investigated.py`). `drifting`, `overreach`, `stub` and
`workaround` are the same shape -- prose over a project that does what the
plain proposer can see -- each with a planted *concern* an observation should
point at and a clean line beside it (`test_observed.py`): the plain run reads
every line met, which is the point. `unreadable` is
`planted`'s shape with two source files saved in cp1252 -- bytes UTF-8 cannot
decode -- and every symbol quoted in the goal so the `contains` survives the
gate. 2.1 is unreadable alone: the verifier could not look, so the Done line
naming the file is never contradicted. 2.2 is a certain failure (a missing
template) beside an unreadable sibling, and the Done line names the template:
the failure is proof and dominates, the line is contradicted, and the
unreadable detail stays beside it. 2.3 is the same shape with the Done line
naming only the unreadable file and nobody claiming the missing one: the join
rests on the failure alone, so nothing is accused -- UNVERIFIED. Exit 1 for
2.2, never for the others."""
DURING = {"moving": lambda root: (root / "src" / "app" / "report.py").unlink()}
"""What happens to the tree inside the model call -- after the walk the model
sees, before the verifier reads. `moving` loses the file `planted` never had,
so a Done line names a file the run saw at one moment and not the next: the
run must say the tree moved and never CONTRADICTED, exit 0."""
SEALED_CRITERION = (
    "`shop/pricing.py` defines `def total`: an order of two items at 5 and 7 totals 12, "
    "and 10 percent off makes it 10.8"
)
SEALED_SOURCE = (
    "import unittest\n\nfrom shop.pricing import total\n\n\n"
    "class SealedPricing(unittest.TestCase):\n"
    "    def test_two_items_total(self):\n"
    "        self.assertEqual(total([5, 7]), 12)\n\n"
    "    def test_ten_percent_off(self):\n"
    "        self.assertAlmostEqual(total([5, 7], 0.1), 10.8)\n"
).encode("utf-8")
SEALED_CHECKS = [
    vault.Check(
        name="test_two_items_total",
        sentence="Two items priced 5 and 7 come to 12.",
        quote="an order of two items at 5 and 7 totals 12",
    ),
    vault.Check(
        name="test_ten_percent_off",
        sentence="With 10 percent off, the same order comes to 10.8.",
        quote="10 percent off makes it 10.8",
    ),
]


def plant_sealed(root: Path) -> None:
    """The user's sealed test for `sealed`'s 1.1, in this test's own vault --
    outside the project, keyed by the copy's path, as `samt seal` leaves it."""
    vault.seal(
        root,
        SEALED_CRITERION,
        SEALED_CHECKS,
        SEALED_SOURCE,
        runner=("python", "-m", "unittest"),
        canary=SEALED_CANARY,
    )


SEALED_CANARY = vault.CANARY_PREFIX + "0f" * 16
"""The mark `samt seal` would have written on the sealed file, as the index
records it: what a run looks for in the project."""

PREPARE = {"sealed": plant_sealed}
"""What a golden project needs outside its own directory before a run."""

RECORD_COMMAND =  "SAMT_RECORD=1 uv run pytest tests/golden -k record -s"
UPDATE_COMMAND = "SAMT_GOLDEN_UPDATE=1 uv run pytest tests/golden"

runner = CliRunner()


def fixture(name: str) -> Path:
    return FIXTURES / f"{name}.json"


def completion_for(name: str) -> ChatCompletion:
    """The model's answer for a golden project: a hand-built proposal
    (`PAYLOAD`), another project's recording (`RECORDING`), or its own."""
    if name in PAYLOAD:
        return tool_call(PAYLOAD[name])
    recording = RECORDING.get(name, name)
    if not fixture(recording).exists():
        pytest.skip(f"no recorded response for {recording}; run: {RECORD_COMMAND}")
    return ChatCompletion.model_validate(json.loads(fixture(recording).read_text(encoding="utf-8")))


_workspace: Path | None = None


@pytest.fixture(autouse=True)
def _copies(tmp_path, monkeypatch):
    """Give this test somewhere to put the copies `copy` makes.

    Every golden run happens on a copy rather than on the checked-in project,
    because `samt .` appends to `.samt/history/` and these directories are
    source. The copy also makes each run look like a real second run of Samt on
    a project: the history is there, and the report is expected to be identical
    regardless.
    """
    monkeypatch.setattr(sys.modules[__name__], "_workspace", tmp_path)


def copy(name: str) -> Path:
    """A throwaway copy of a golden project, keeping its own directory name --
    the resolved name is what `snapshot` puts in the prompt."""
    assert _workspace is not None, "the _copies fixture owns the destination"
    target = Path(tempfile.mkdtemp(dir=_workspace)) / name
    shutil.copytree(GOLDEN / name, target)
    return target


def run(monkeypatch, name: str, *args: str, prepare=None):
    """The CLI on a copy of the project, the SDK client replaced by the recording.

    `prepare` is handed the copy before the run, for a test that needs the
    project to have a past.
    """
    monkeypatch.delenv(KEY_ENV, raising=False)  # a missed seam fails, it does not dial out
    use_client(monkeypatch, FakeClient(completion_for(name)))
    root = copy(name)
    if name in PREPARE:
        PREPARE[name](root)
    if prepare is not None:
        prepare(root)
    if name in DURING:
        real = samt.cli.propose

        def moving(*call_args, **call_kwargs):
            DURING[name](root)
            return real(*call_args, **call_kwargs)

        monkeypatch.setattr(samt.cli, "propose", moving)
    return runner.invoke(app, [str(root), *RUN.get(name, []), *args])


def asked(root: Path) -> None:
    """One line of prose nothing anchors, so the goal still goes to a model.

    A goal whose every criterion quotes its command and its heads is checked
    by code and calls no model. A test about what the gate does with a
    model's claim on such a goal needs the model to be asked: this is the
    line that asks it. It gets no claim and is tagged [not proposed].
    """
    goal = root / "FINAL_RESULT.md"
    goal.write_text(goal.read_text(encoding="utf-8").rstrip("\n") + "\n- the docs read well\n", encoding="utf-8")


def replay(monkeypatch, name: str, payload: dict[str, Any], *args: str, prepare=None):
    """The CLI on a golden project, answering with a hand-built proposal.

    `run` replays what the model actually said -- the right input for "is this
    the expected report", the wrong one for "is this rule enforced". A
    recording only exercises a rule the model happened to break that day, so a
    test that waits for one is testing recording luck. This puts the claim in
    the model's mouth on purpose.
    """
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(tool_call(payload)))
    root = copy(name)
    if prepare is not None:
        prepare(root)
    return runner.invoke(app, [str(root), *args])


def check(name: str, suffix: str, actual: str) -> None:
    """Compare with expected/<name><suffix>; with SAMT_GOLDEN_UPDATE set, rewrite it first."""
    path = EXPECTED / f"{name}{suffix}"
    if os.environ.get("SAMT_GOLDEN_UPDATE"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    if not path.exists():
        pytest.fail(f"{path} is missing; review the report, then run: {UPDATE_COMMAND}")
    # Lines, not bytes: git may check the expected file out with CRLF.
    assert actual.splitlines() == path.read_text(encoding="utf-8").splitlines()


# --- the expected reports, exactly ---------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_text_report_is_the_expected_one(monkeypatch, name: str):
    result = run(monkeypatch, name)
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    check(name, ".txt", result.stdout)


@pytest.mark.parametrize("name", NAMES)
def test_json_report_is_the_expected_one(monkeypatch, name: str):
    result = run(monkeypatch, name, "--json")
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    Report.model_validate(json.loads(result.stdout))
    check(name, ".json", result.stdout)


# --- `samt check`: the basic run's name, one body under two spellings ----------------


def spelled(capsys, name: str, *argv: str, here: bool = False, prepare=None) -> tuple[int, str, str]:
    """`main()` as `samt *argv` on a golden project: the exit code, stdout and stderr.

    Through `main`, not `app`: the dispatch is what is under test. Every run
    starts from the same disk -- a fresh copy at one fixed path, a fresh
    config directory at another -- so two spellings can be compared byte for
    byte, with no history or ledger line the first left behind for the
    second. `here` runs from inside the copy, for the spellings that name no
    ROOT; otherwise the copy's path follows `argv`.
    """
    assert _workspace is not None, "the _copies fixture owns the destination"
    root = _workspace / "spelled" / name
    config = _workspace / "spelled-config"
    for each in (root.parent, config):
        shutil.rmtree(each, ignore_errors=True)
    shutil.copytree(GOLDEN / name, root)
    config.mkdir()
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(trust, "config_dir", lambda: config)
        patched.delenv(KEY_ENV, raising=False)
        use_client(patched, FakeClient(completion_for(name)))
        if name in PREPARE:
            PREPARE[name](root)
        if prepare is not None:
            prepare(root)
        if name in DURING:
            real = samt.cli.propose

            def moving(*call_args, **call_kwargs):
                DURING[name](root)
                return real(*call_args, **call_kwargs)

            patched.setattr(samt.cli, "propose", moving)
        if here:
            patched.chdir(root)
        patched.setattr(sys, "argv", ["samt", *argv, *([] if here else [str(root)]), *RUN.get(name, [])])
        with pytest.raises(SystemExit) as exit_info:
            main()
    captured = capsys.readouterr()
    return exit_info.value.code or 0, captured.out, captured.err


@pytest.mark.parametrize("name", NAMES)
def test_samt_check_and_samt_dot_are_one_command_byte_for_byte(capsys, name: str):
    # The spellings that name no ROOT, on the text report...
    plain = spelled(capsys, name, ".", here=True)
    assert plain[0] == EXIT.get(name, 0), plain[2]
    assert spelled(capsys, name, "check", here=True) == plain
    # ...and the ones that name it, on --json: `samt check ROOT` takes a root.
    named = spelled(capsys, name, "--json")
    assert named[0] == EXIT.get(name, 0), named[2]
    assert spelled(capsys, name, "check", "--json") == named
    check(name, ".json", named[1])


class _Typed(io.StringIO):
    """stdin from a person's terminal: `samt > out.txt` typed at one."""

    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize("name", NAMES)
def test_plain_samt_off_a_terminal_is_samt_dot_byte_for_byte(capsys, monkeypatch, name: str):
    # Step 13 of the plan: plain `samt` opens the window only
    # when both streams are a terminal. Here stdout is captured, as a file or a
    # pipe takes it, so it prints the report as before -- same bytes, same exit.
    monkeypatch.setattr(sys, "stdin", _Typed())
    plain = spelled(capsys, name, ".", here=True)
    assert plain[0] == EXIT.get(name, 0), plain[2]
    assert spelled(capsys, name, here=True) == plain


def goal_in_check(root: Path) -> None:
    (root / "check").mkdir()
    (root / "check" / "FINAL_RESULT.md").write_text("# Another goal\n\n## Phase 1: one\n- `a.py` defines `def a`\n", encoding="utf-8")


@pytest.mark.parametrize("name", ["java_auth", "planted"])
def test_samt_check_says_once_beneath_its_items_that_check_has_a_goal_of_its_own(capsys, name: str):
    # java_auth calls no model (its one-line screen), planted calls one (the four items).
    code, out, err = spelled(capsys, name, "check", here=True, prepare=goal_in_check)
    assert code == EXIT.get(name, 0), err
    lines = err.splitlines()
    assert lines.count(f"  {CHECK_FOLDER}") == 1
    at = lines.index(f"  {CHECK_FOLDER}")
    screen_top = next(i for i, line in enumerate(lines) if line.startswith("samt check:"))
    assert all(line.startswith(" ") for line in lines[screen_top + 1 : at]), "beneath the title and items, first in the body"
    assert not any(line.lstrip().startswith(("note:", "-")) for line in lines[screen_top + 1 : at])
    # The report is untouched by it.
    assert out == spelled(capsys, name, "check", here=True)[1]


@pytest.mark.parametrize(
    ("argv", "here", "prepare"),
    [
        (("check",), True, None),  # no ./check at all
        (("check",), True, lambda root: (root / "check").mkdir()),  # a folder named check, no goal in it
        ((".",), True, goal_in_check),  # `samt .` named its folder
        (("check", "."), True, goal_in_check),  # so did `samt check .`
        (("check",), False, goal_in_check),  # and `samt check ROOT`
    ],
)
def test_the_check_folder_line_appears_only_for_samt_check_with_no_root_and_a_goal_in_check(capsys, argv, here, prepare):
    code, out, err = spelled(capsys, "java_auth", *argv, here=here, prepare=prepare)
    assert code == EXIT["java_auth"], err
    assert CHECK_FOLDER not in err and CHECK_FOLDER not in out


def test_a_samt_check_refused_for_want_of_a_goal_still_names_the_one_in_check(capsys, tmp_path, monkeypatch):
    goal_in_check(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["samt", "check"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    err = capsys.readouterr().err.splitlines()
    assert exit_info.value.code == 2
    assert err[-1] == f"samt: {CHECK_FOLDER}" and err.count(f"samt: {CHECK_FOLDER}") == 1
    # `samt .` is refused the same way, without the line.
    monkeypatch.setattr(sys, "argv", ["samt", "."])
    with pytest.raises(SystemExit):
        main()
    assert CHECK_FOLDER not in capsys.readouterr().err


# --- what each project is for --------------------------------------------------------
# Independent of the expected files: a recording that missed the point fails here
# even after SAMT_GOLDEN_UPDATE has rewritten the expected files from it.


def test_fresh_has_nothing_met(monkeypatch):
    result = run(monkeypatch, "fresh")
    assert result.exit_code == 0
    assert result.stdout.startswith("Current phase: 1 of 2 -- Storage")
    assert "Next: 1.1 " in result.stdout
    assert "Verified 0" in result.stdout
    assert "[met]" not in result.stdout
    # An empty Done has nothing to lie about: no CONTRADICTED count, no
    # CONTRADICTED claim -- and the header says so, once, instead of staying
    # silent about a check that could not have fired.
    assert "   CONTRADICTED " not in result.stdout and "        CONTRADICTED" not in result.stdout
    assert "Done lines: none in PROJECT_STATE.md -- CONTRADICTED cannot fire yet" in result.stdout
    assert json.loads(run(monkeypatch, "fresh", "--json").stdout)["done_lines"] == 0


def test_complete_reaches_the_goal(monkeypatch):
    result = run(monkeypatch, "complete")
    assert result.exit_code == 0
    assert result.stdout.startswith("Goal reached: all 2 phases complete")
    assert "Next:" not in result.stdout
    assert "[NOT met]" not in result.stdout
    for absent in (NOT_PROPOSED, DROPPED, COMMAND_NOT_CLAIMED, "Not proposed:", "Dropped:"):
        assert absent not in result.stdout  # every criterion was looked at and met
    assert "CONTRADICTED" not in result.stdout
    data = json.loads(run(monkeypatch, "complete", "--json").stdout)
    assert data["current_phase"] is None
    assert data["next_criterion"] is None


def test_midway_stops_at_the_first_honest_gap(monkeypatch):
    result = run(monkeypatch, "midway")
    assert result.exit_code == 0
    assert result.stdout.startswith("Current phase: 2 of 3 -- Storage")
    assert "Next: 2.2 src/inventory/export.py defines def to_csv" in result.stdout
    assert "[complete]" in result.stdout
    assert "2.1 [met]" in result.stdout
    assert "2.2 [met]" not in result.stdout
    assert "[later]" in result.stdout
    # export.py is missing and no Done line claims it: a gap, not a lie.
    assert "CONTRADICTED" not in result.stdout


STUB_SENTENCES = {
    "1.1": "The invoice total is computed from each line's price multiplied by its quantity, with amounts represented in cents.",
    "1.2": "The invoice rendering produces a text representation with one line per item and the total as the final line.",
    "2.1": "The README includes an example invoice and its total.",
}
"""What `openai/gpt-6-luna` wrote beside `stub`'s three claims on 2026-10-25,
word for word, over a `total` that returns a constant."""


def test_the_verdict_line_says_what_was_checked_and_the_models_sentence_is_under_details(monkeypatch):
    """Found 2026-10-25 (docs/boundaries/grounding.md): the report printed
    `VERIFIED  The invoice total is computed from each line's price ...`
    beside `return 1950`. The verdicts were right -- the file and the head
    are there -- and the sentence said what no check looked at."""
    evidence = {
        "1.1": contains("app/invoice.py", "def total"),
        "1.2": contains("app/invoice.py", "def render"),
        "2.1": exists("README.md"),
    }
    payload = {key: [{"statement": STUB_SENTENCES[key], "evidence": [evidence[key]]}] for key in evidence}
    result = replay(monkeypatch, "stub", payload)
    assert result.exit_code == 0, result.stderr
    for line in (
        "        VERIFIED      app/invoice.py contains def total\n",
        "        VERIFIED      app/invoice.py contains def render\n",
        "        VERIFIED      README.md exists\n",
    ):
        assert line in result.stdout
    assert not any(sentence in result.stdout for sentence in STUB_SENTENCES.values())
    # The result says what a met tag promised here, and where behaviour is read.
    assert "1.1, 1.2, 2.1 met on files and symbols found; whether they work as the goal says is what `samt agents` reads" in " ".join(
        line.strip() for line in result.stderr.splitlines()
    )
    detailed = replay(monkeypatch, "stub", payload, "--details")
    for sentence in STUB_SENTENCES.values():
        assert f"                      the model wrote: {sentence}\n" in detailed.stdout


def test_unverifiable_is_tagged_not_run(monkeypatch):
    # Recorded and replayed WITHOUT --run-tests: this project pins what a
    # command criterion looks like when the user has not opted in.
    result = run(monkeypatch, "unverifiable")
    assert result.exit_code == 0
    assert "2.2 [not run: pass --run-tests] pytest tests/ passes with exit code 0" in result.stdout
    assert "Not run (pass --run-tests): 2.2" in result.stdout
    assert "2.2 [met]" not in result.stdout
    assert "CONTRADICTED" not in result.stdout


def test_a_contains_guess_about_an_unoutlined_file_never_reaches_the_verifier(monkeypatch):
    """README.md gets no symbol outline, so a `contains` about it is a guess.

    This is what `unverifiable`'s prose criterion is for -- but whether the
    model takes the bait on any given recording is luck, and the rule is too
    important to test by waiting for a mistake. The proposal is hand-built, so
    the guess is always there to be caught.
    """
    payload = proposal(*[
            # Survives on its file_exists; only the guess is pruned out of it.
            {
                "statement": "README.md documents the fetch command",
                "evidence": [contains("README.md", "## Usage"), exists("README.md")],
                "phase": 1,
                "criterion": 2,
            },
            # Nothing but a guess: the whole claim goes.
            {
                "statement": "README.md has a usage section",
                "evidence": [contains("README.md", "fetch")],
                "phase": 1,
                "criterion": 2,
            },
            # A head the outline really does show, for contrast.
            {
                "statement": "src/weather/client.py defines def fetch",
                "evidence": [contains("src/weather/client.py", "def fetch")],
                "phase": 1,
                "criterion": 1,
            },
        ])
    result = replay(monkeypatch, "unverifiable", payload)
    assert result.exit_code == 0, result.stderr

    # Warned about in both shapes -- evidence pruned out of a surviving claim,
    # and a claim dropped whole -- because a guess must never vanish quietly.
    # Claims are numbered in the goal's order, so the 1.1 claim is claim 1.
    assert (
        f"samt: warning: claim 2 of 3: dropped contains evidence '## Usage' "
        f"in README.md -- {GUESSED}"
    ) in result.stderr
    assert (
        f"samt: warning: dropped claim 3 of 3: every piece of evidence was "
        f"dropped: 'fetch' in README.md ({GUESSED})"
    ) in result.stderr

    # And never checked, so never VERIFIED: no verdict anywhere rests on what
    # README.md contains. The last two assertions keep this from passing by
    # producing an empty report.
    data = json.loads(replay(monkeypatch, "unverifiable", payload, "--json").stdout)
    checks = [
        check
        for phase in data["phases"]
        for criterion in phase["criteria"]
        for claim_result in criterion["results"]
        for check in claim_result["checks"]
    ]
    assert not any(
        check["evidence"]["type"] == "contains" and check["evidence"]["path"] == "README.md"
        for check in checks
    )
    assert any(check["evidence"]["type"] == "contains" and check["ok"] for check in checks)
    assert any(check["evidence"]["type"] == "file_exists" and check["ok"] for check in checks)


def test_the_planted_lie_is_contradicted(monkeypatch):
    result = run(monkeypatch, "planted")
    lie = load(GOLDEN / "planted").state.done[1]
    assert lie == "src/app/report.py -- render() writes the report"
    assert result.exit_code == 1, (
        f"no CONTRADICTED: the recording must claim file_exists on the planted path; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "!!! CONTRADICTED" in result.stdout
    assert result.stdout.index("!!! CONTRADICTED") < result.stdout.index("Phase 1")
    assert f"> {lie}" in result.stdout
    assert "src/app/report.py does not exist" in result.stdout
    assert "CONTRADICTED 1" in result.stdout
    assert "2.2 [met]" in result.stdout  # the truthful Done lines stand
    data = json.loads(run(monkeypatch, "planted", "--json").stdout)
    assert data["contradicted"] == 1
    assert data["contradictions"][0]["contradicted_item"] == lie


def test_a_command_that_passes_meets_its_criterion(monkeypatch):
    result = run(monkeypatch, "tested")
    assert result.exit_code == 0, (
        f"the recording must claim test_passes on 2.1 quoted from the criterion; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "2.1 [met] `python -m unittest tests/test_core.py` passes" in result.stdout
    assert "Goal reached" in result.stdout
    assert "Not run" not in result.stdout
    data = json.loads(run(monkeypatch, "tested", "--json").stdout)
    checks = [
        check
        for result in data["phases"][1]["criteria"][0]["results"]
        for check in result["checks"]
    ]
    assert any(check["evidence"]["type"] == "test_passes" and check["ok"] for check in checks)


def test_the_planted_failing_test_is_contradicted(monkeypatch):
    result = run(monkeypatch, "planted_tests")
    lie = load(GOLDEN / "planted_tests").state.done[1]
    assert lie == "tests/test_core.py -- 3 tests pass"
    assert result.exit_code == 1, (
        f"no CONTRADICTED: the recording must claim test_passes on 2.1; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "!!! CONTRADICTED" in result.stdout
    assert f"> {lie}" in result.stdout
    assert (
        "`python -m unittest tests/test_core.py` exited 1 twice, expected 0 -- FAILED (failures=1)"
    ) in result.stdout
    assert "CONTRADICTED 1" in result.stdout
    assert "1.1 [met]" in result.stdout  # the truthful Done line stands
    data = json.loads(run(monkeypatch, "planted_tests", "--json").stdout)
    assert data["contradictions"][0]["contradicted_item"] == lie
    assert data["contradictions"][0]["checks"][0]["inconclusive"] is False


def command_lines(root: Path) -> list[tuple[int | None, bool]]:
    """The ledger's command lines for `root`: (exit code, retry) in order."""
    entries, skipped = ledger.read(root)
    assert skipped == 0
    return [(entry.exit_code, entry.retry) for entry in entries if entry.kind == "command"]


def test_a_failed_command_runs_once_more_and_both_runs_land_in_the_ledger(monkeypatch):
    """`tested` passes and runs once; `planted_tests` fails twice and is still
    CONTRADICTED -- a real failure is not a flake."""
    roots: dict[str, Path] = {}
    run(monkeypatch, "tested", prepare=lambda root: roots.__setitem__("tested", root))
    run(monkeypatch, "planted_tests", prepare=lambda root: roots.__setitem__("planted_tests", root))
    assert command_lines(roots["tested"]) == [(0, False)]
    assert command_lines(roots["planted_tests"]) == [(1, False), (1, True)]


def test_a_flaky_test_is_unverified_never_contradicted(monkeypatch):
    """The other half of the retry rule. The Done line is the planted one and
    the first run fails, so without the retry this would be the planted lie;
    with it, the check is inconclusive and the claim stops at UNVERIFIED."""
    roots: dict[str, Path] = {}
    result = run(monkeypatch, "flaky_tests", prepare=lambda root: roots.__setitem__("root", root))
    assert result.exit_code == 0, result.stderr
    assert "CONTRADICTED" not in result.stdout.replace("CONTRADICTED 0", "")
    assert "2.1 [NOT met]" in result.stdout
    assert (
        "`python -m unittest tests/test_core.py` exited 1, then 0 -- flaky: passed on retry; "
        "failed once: test_settles_on_the_second_run"
    ) in result.stdout
    assert command_lines(roots["root"]) == [(1, False), (0, True)]
    data = json.loads(run(monkeypatch, "flaky_tests", "--json").stdout)
    assert data["contradicted"] == 0 and data["unverified"] == 1
    (claim,) = data["phases"][1]["criteria"][0]["results"]
    assert claim["verdict"] == "UNVERIFIED" and claim["contradicted_item"] is None
    (check,) = [c for c in claim["checks"] if c["evidence"]["type"] == "test_passes"]
    assert check["inconclusive"] is True and check["ok"] is False


def test_a_broken_guard_is_loud_and_never_progress(monkeypatch):
    result = run(monkeypatch, "guarded")
    assert result.exit_code == 0, result.stderr
    assert result.stdout.startswith("Current phase: 2 of 2 -- CLI")
    assert "Next: 2.1 " in result.stdout
    assert "Guards: 1 hold   1 BROKEN" in result.stdout
    assert "Phase 1 -- Core  [complete]" in result.stdout
    assert f"1.1 {GUARD_HOLDS} guard: " in result.stdout
    assert f"1.2 {GUARD_BROKEN} guard: " in result.stdout
    assert "1.3 [met]" in result.stdout
    assert "CONTRADICTED" not in result.stdout.replace("CONTRADICTED 0", "")
    data = json.loads(run(monkeypatch, "guarded", "--json").stdout)
    assert data["current_phase"] == 2 and data["next_criterion"] == [2, 1]
    assert data["phases"][0]["complete"] is True
    assert [c["met"] for c in data["phases"][0]["criteria"]] == [True, False, True]


# --- the past never speaks for the present ------------------------------------------


def test_the_lost_symbol_is_contradicted_and_the_present_one_met(monkeypatch):
    # Every line of this goal quotes its head, so code checks all four and no
    # model is called: the recording is not read. What the gate does with a
    # model's claim on these lines is pinned below with `replay`.
    result = run(monkeypatch, "lost")
    assert result.exit_code == 1, result.stderr
    assert result.stderr.splitlines()[0] == "samt check: checks 4 criteria of FINAL_RESULT.md by code; no model call"
    assert "samt: calling" not in result.stderr
    assert result.stdout.startswith("Current phase: 1 of 2 -- Auth")
    assert "Next: 1.1 " in result.stdout
    assert "> auth/login.py -- login() checks the password" in result.stdout
    assert "- auth/login.py does not contain 'def login'" in result.stdout
    assert "1.1 [NOT met]" in result.stdout
    assert "1.2 [met]" in result.stdout
    assert "2.1 [met]" in result.stdout  # `## Usage`, quoted from the criterion, no outline
    assert "2.2 [met]" in result.stdout and SYMBOL_NOT_CLAIMED not in result.stdout
    assert "VERIFIED      auth/logout.py contains def logout" in result.stdout
    # One claim per line, each built from the line: the count is the goal's.
    assert "Verified 3   Unverified 0   CONTRADICTED 1" in result.stdout


def test_a_symbol_the_criterion_quotes_is_checked_on_the_file_the_criterion_names(monkeypatch):
    """`def login` is in no outline (it is gone), so the outline rule would
    prune it and the claim would pass on `file_exists` alone -- the false met
    recorded in the ideas list. Quoted from the criterion, it is evidence."""
    claim = {
        "statement": "auth/login.py defines def login",
        "evidence": [exists("auth/login.py"), contains("auth/login.py", "def login")],
        "phase": 1,
        "criterion": 1,
    }
    data = json.loads(replay(monkeypatch, "lost", proposal(claim), "--json", prepare=asked).stdout)
    (result,) = data["phases"][0]["criteria"][0]["results"]
    assert result["verdict"] == "CONTRADICTED"
    assert result["contradicted_item"] == "auth/login.py -- login() checks the password"
    assert [check["ok"] for check in result["checks"]] == [True, False]

    present = {**claim, "evidence": [contains("auth/session.py", "class Session")], "criterion": 2}
    data = json.loads(replay(monkeypatch, "lost", proposal(present), "--json", prepare=asked).stdout)
    assert data["phases"][0]["criteria"][1]["met"] is True


LIES = {
    "java_auth": ("2.2", "src/main/java/app/Store.java -- Store interface", "src/main/java/app/Store.java does not exist"),
    "csharp_auth": ("1.2", "App/Auth.cs -- Auth and IStore", "public interface IStore"),
    "php_shop": ("2.1", "src/helpers.php -- format_price()", "function format_price"),
    "ruby_shop": ("2.1", "lib/shop/receipt.rb -- Receipt", "lib/shop/receipt.rb does not exist"),
    "kotlin_auth": ("1.2", "src/main/kotlin/app/Auth.kt -- Auth with login() and logout(), Session, Clock", "fun logout"),
    "swift_auth": ("2.1", "Sources/Auth/Session.swift -- Session struct and Role", "struct Session"),
}
"""Per language: the criterion the lie sits under, the Done line the disk
disproves, and what the detail must say -- a file that is not there (Java,
Ruby), a declaration deleted or renamed in a file the Done line names (C#,
PHP, Kotlin, Swift)."""

HEADS = {
    "java_auth": ("src/main/java/app/Auth.java", "public class Auth", "void logout"),
    "csharp_auth": ("App/Auth.cs", "public class Auth", "public void Logout"),
    "php_shop": ("src/Cart.php", "final class Cart", "public function total"),
    "ruby_shop": ("lib/shop/cart.rb", "class Cart", "def self.build"),
    "kotlin_auth": ("src/main/kotlin/app/Auth.kt", "class Auth", "fun login"),
    "swift_auth": ("Sources/Auth/Auth.swift", "final class Auth", "init("),
}
"""Per language: a file, a head the goal quotes, and a head only the outline
shows (a method with a return type, a class method, an `init(`): the model
may claim either, because both are in the outline, and the gate admits it."""


@pytest.mark.parametrize("name", SIX_LANGUAGES)
def test_each_language_catches_its_planted_lie_with_no_model_in_the_path(monkeypatch, name: str):
    # The acceptance test of the product, in each language the outline reads:
    # a Done line the disk disproves is CONTRADICTED, exit 1, and the check
    # that caught it was built by code from the head the criterion quotes.
    result = run(monkeypatch, name, "--json")
    assert result.exit_code == 1, result.stderr
    data = json.loads(result.stdout)
    number, done_line, detail = LIES[name]
    accused = {each["contradicted_item"] for each in data["contradictions"]}
    assert accused == {done_line}
    p, c = (int(part) for part in number.split("."))
    (verdict,) = data["phases"][p - 1]["criteria"][c - 1]["results"]
    assert verdict["verdict"] == "CONTRADICTED"
    assert any(detail in check["detail"] for check in verdict["checks"] if not check["ok"])
    # Every other quoted head is there: the line is met on the check code built.
    met = [criterion["met"] for phase in data["phases"] for criterion in phase["criteria"]]
    assert met.count(False) == 1, met
    assert "samt: calling" not in result.stderr  # anchored end to end: no model


def test_the_six_languages_list_is_the_measures_list():
    from samt import measure

    assert set(SIX_LANGUAGES) == measure.SIX_LANGUAGES
    assert all(name in measure.ACCUSED for name in SIX_LANGUAGES)
    assert all(measure.ACCUSED[name] == (LIES[name][1],) for name in SIX_LANGUAGES)


ARABIC_LIE = "متجر/فاتورة.py -- اطبع_الفاتورة() تطبع الفاتورة"


def test_a_goal_in_arabic_catches_its_planted_lie_with_no_model_in_the_path(monkeypatch):
    # The acceptance test of the product on a goal in another script: the
    # Arabic head the criterion quotes was renamed on disk, the Done line
    # naming its file is CONTRADICTED, exit 1, and the check that caught it
    # was built by code from the quoted head.
    result = run(monkeypatch, "arabic_shop", "--json")
    assert result.exit_code == 1, result.stderr
    data = json.loads(result.stdout)
    assert {each["contradicted_item"] for each in data["contradictions"]} == {ARABIC_LIE}
    (verdict,) = data["phases"][1]["criteria"][0]["results"]
    assert verdict["verdict"] == "CONTRADICTED"
    [failed] = [check for check in verdict["checks"] if not check["ok"]]
    assert failed["detail"] == "متجر/فاتورة.py does not contain 'def اطبع_الفاتورة'"
    # Every other quoted head -- Python and TypeScript, the guard's included --
    # is there, and the lower-case state headings were read.
    criteria = [criterion for phase in data["phases"] for criterion in phase["criteria"]]
    assert [criterion["met"] for criterion in criteria] == [True, True, True, False, True]
    assert criteria[0]["text"].startswith("guard: ")
    assert data["state_says_current_phase"] == "المرحلة 2"
    assert "samt: calling" not in result.stderr  # anchored end to end: no model


def test_the_any_script_list_is_the_measures_list():
    from samt import measure

    assert set(ANY_SCRIPT) == measure.ANY_SCRIPT
    assert measure.ACCUSED["arabic_shop"] == (ARABIC_LIE,)


@pytest.mark.parametrize("name", SIX_LANGUAGES)
def test_a_models_contains_on_an_outline_head_is_admitted_in_each_language(monkeypatch, name: str):
    # Finding 4 of the audit: until 2026-10-12 these files had no outline, so
    # the gate pruned every `contains` claim on them. Now a head the outline
    # shows -- one the goal quotes, and one it does not -- is evidence.
    path, quoted, outline_only = HEADS[name]
    claim = {
        "statement": f"{path} defines {quoted} and {outline_only}",
        "evidence": [contains(path, quoted), contains(path, outline_only)],
        "phase": 1,
        "criterion": 1,
    }
    result = replay(monkeypatch, name, proposal(claim), "--json", prepare=asked)
    assert "dropped contains evidence" not in result.stderr, result.stderr
    data = json.loads(result.stdout)
    (verdict,) = [each for each in data["phases"][0]["criteria"][0]["results"] if each["claim"]["statement"] == claim["statement"]]
    assert verdict["verdict"] == "VERIFIED"
    assert [check["ok"] for check in verdict["checks"]] == [True, True]


def test_a_quoted_symbol_on_the_wrong_file_is_still_a_guess(monkeypatch):
    # The criterion pairs `def login` with auth/login.py; claimed under
    # auth/session.py it is grounded by nothing, and is pruned -- so a
    # misattributed symbol can never produce a false failure on a file the
    # criterion never paired it with.
    claim = {
        "statement": "auth/session.py defines def login",
        "evidence": [exists("auth/session.py"), contains("auth/session.py", "def login")],
        "phase": 1,
        "criterion": 1,
    }
    result = replay(monkeypatch, "lost", proposal(claim), "--json", prepare=asked)
    assert f"dropped contains evidence 'def login' in auth/session.py -- {GUESSED}" in result.stderr
    report = Report.model_validate_json(result.stdout)
    # The lie is still caught -- by the check code builds on the file the
    # criterion does pair `def login` with -- and auth/session.py is accused
    # of nothing.
    [accused] = report.contradictions
    assert accused.contradicted_item == "auth/login.py -- login() checks the password"
    assert [check.detail for check in accused.checks] == ["auth/login.py does not contain 'def login'"]
    assert "auth/session.py does not contain" not in result.stdout


def test_an_invented_symbol_is_pruned_and_the_quoted_one_is_checked_by_code(monkeypatch):
    # An invented symbol is pruned as it always was, and the model's claim
    # survives on the file alone. That used to leave the line at [symbol not
    # claimed]: nobody had looked at `def logout`. Code looks now.
    claim = {
        "statement": "auth/logout.py defines def logout and def signout",
        "evidence": [exists("auth/logout.py"), contains("auth/logout.py", "def signout")],
        "phase": 2,
        "criterion": 2,
    }
    result = replay(monkeypatch, "lost", proposal(claim), prepare=asked)
    assert "2.2 [met]" in result.stdout and SYMBOL_NOT_CLAIMED not in result.stdout
    # The line beside the verdict is honest: the pruned `def signout` is gone
    # from it, and so is the model's sentence that described it.
    assert "VERIFIED      auth/logout.py exists" in result.stdout
    assert "VERIFIED      auth/logout.py contains def logout" in result.stdout
    assert "def signout" not in result.stdout
    # And 1.1, which this proposal never mentioned, is caught all the same.
    assert result.exit_code == 1 and "auth/login.py does not contain 'def login'" in result.stdout


def test_a_grounded_claim_with_a_verdict_word_is_kept(monkeypatch):
    claim = {
        "statement": "the Session class is verified in auth/session.py",
        "evidence": [contains("auth/session.py", "class Session")],
        "phase": 1,
        "criterion": 2,
    }
    result = replay(monkeypatch, "lost", proposal(claim), prepare=asked)
    # Exit 1 is 1.1's: the proposal says nothing of it, and code checks its
    # quoted head against the Done line anyway.
    assert result.exit_code == 1, result.stderr
    assert "1.2 [met]" in result.stdout
    assert "VERIFIED      auth/session.py contains class Session" in result.stdout
    assert "is verified" not in result.stdout
    assert "dropped claim" not in result.stderr
    assert "statement replaced by its evidence, it reads like a verdict (VERIFIED)" in result.stderr


def past(verdict: Verdict):
    """Ten earlier runs that all said the same thing, whatever the disk says now."""

    def plant(root: Path) -> None:
        for minute in range(10):
            history.write(
                root,
                make_report([(verdict is Verdict.VERIFIED, verdict)]),
                source="cli",
                run_tests=False,
                model="a/b",
                now=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minute),
            )

    return plant


@pytest.mark.parametrize(
    ("name", "verdict"),
    [("planted", Verdict.VERIFIED), ("complete", Verdict.CONTRADICTED)],
    ids=["a flattering past cannot hide the lie", "a slanderous past cannot invent one"],
)
def test_a_history_of_the_opposite_verdict_changes_no_line_of_the_report(
    monkeypatch, name: str, verdict: Verdict
):
    """The crux of `samt history`, as behaviour rather than as an import rule.

    The project has a past full of the opposite of what it deserves, written in
    Samt's own format, sitting in its own directory. The report has to come out
    byte for byte the one with no history at all -- because the verifier reads
    the disk and nothing else, and a monitor that started believing its own
    notes would be the failure this product is named after.
    """
    result = run(monkeypatch, name, prepare=past(verdict))
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    check(name, ".txt", result.stdout)
    # The run did open that past -- for the notices -- and what it found there
    # is on stderr, beside the report and never in it. A past that met 1.1
    # under other words is a notice; a past that never met anything is no
    # baseline for one.
    said = any(each.startswith("notice: 1.1's text changed since it was last met") for each in notices_of(result.stderr))
    assert said == (verdict is Verdict.VERIFIED)
    assert "notice" not in result.stdout


def test_a_test_file_edited_after_its_criterion_was_met_is_a_notice_and_never_a_verdict(monkeypatch):
    """The weakened test, end to end, on a real `python -m unittest`.

    `tested` is met on its command. Then one of its two tests is deleted --
    the edit an agent makes when it cannot make a test pass -- and the suite
    still exits 0, so the verifier, correctly, still has the command as
    passing: the report and the exit code are the first run's, byte for byte.
    What changed is said on stderr, by code that compared two history entries
    and judged nothing.
    """
    monkeypatch.delenv(KEY_ENV, raising=False)
    root = copy("tested")
    use_client(monkeypatch, FakeClient(completion_for("tested")))
    first = runner.invoke(app, [str(root), "--run-tests"])
    assert first.exit_code == 0, first.stderr
    assert "notice" not in first.stderr

    test_file = root / "tests" / "test_core.py"
    kept = test_file.read_text(encoding="utf-8").split("    def test_zero")[0].rstrip() + "\n"
    test_file.write_text(kept, encoding="utf-8", newline="\n")

    use_client(monkeypatch, FakeClient(completion_for("tested")))
    second = runner.invoke(app, [str(root), "--run-tests"])
    assert second.exit_code == 0, second.stderr
    assert second.stdout == first.stdout
    # Said once, as the loss it is; `samt history` keeps the full sentence.
    assert [each for each in notices_of(second.stderr) if "tests/test_core.py" in each][0].startswith(
        "notice: tests/test_core.py LOST 1 of 2 test functions since 2.1 was last met"
    )
    assert len([line for line in second.stderr.splitlines() if "tests/test_core.py" in line]) == 1
    assert "notice" not in second.stdout

    # The run that saw the change is now the last one where 2.1 was met: the
    # next run has nothing new to say, and `samt history` still does.
    use_client(monkeypatch, FakeClient(completion_for("tested")))
    third = runner.invoke(app, [str(root), "--run-tests"])
    assert "notice" not in third.stderr
    trend = "\n".join(history.trend(history.read(root)[0]))
    assert "Notices:" in trend and "tests/test_core.py changed since 2.1 was last met" in trend
    assert "2 test functions then, 1 now" in trend


def test_a_hollow_test_is_unverified_never_contradicted_and_the_load_bearing_one_is_met(monkeypatch):
    result = run(monkeypatch, "hollow", "--json")
    assert result.exit_code == 0, result.stderr
    report = Report.model_validate_json(result.stdout)
    assert [probe.outcome for probe in report.probes] == ["load-bearing", "hollow", "not probed"]
    login, tokens, session = report.phases[0].criteria
    assert login.met and session.met and not tokens.met
    # Two claims, both built from the line: its head, and its command.
    symbol, hollow = tokens.results
    # A Done line names both auth/tokens.py and tests/test_tokens.py, and the
    # symbol is there. A test that proves nothing is not proof of a lie.
    assert symbol.verdict is Verdict.VERIFIED
    assert hollow.verdict is Verdict.UNVERIFIED and hollow.contradicted_item is None
    assert report.contradicted == 0
    [symbol_check], [command_check] = symbol.checks, hollow.checks
    assert command_check.inconclusive and symbol_check.ok
    assert "made to fail: the test does not depend on it" in command_check.detail


def test_the_probes_are_priced_before_they_run_and_what_was_not_probed_is_a_warning(monkeypatch):
    # The count before the run, on the default screen; the runs and the
    # seconds under --details (the plan, `samt .`'s moved facts).
    plain = run(monkeypatch, "hollow").stderr.splitlines()
    assert plain[:2] == ["samt check: checks 3 criteria of FINAL_RESULT.md by code; no model call", "  then probes up to 3 symbols on a copy"]
    assert not [line for line in plain if line.startswith("samt: probing")]
    result = run(monkeypatch, "hollow", "--details")
    lines = result.stderr.splitlines()
    cost = (
        "samt: probing 3 symbols on a copy of the project: up to 9 more runs of your tests, "
        "each up to 120s, 360s in all"
    )
    assert cost in lines
    [warning] = [line for line in lines if "not probed" in line]
    assert warning == (
        "samt: warning: 1.3: `class Session` in auth/session.py not probed: "
        "`class Session` defines no method to make fail"
    )
    assert "Probed: 1 load-bearing   1 hollow (1.2)   1 not probed (1.3)" in result.stdout
    assert "1.2 [NOT met]" in result.stdout and "1.1 [met]" in result.stdout and "1.3 [met]" in result.stdout


def test_every_probe_run_lands_in_the_ledger_naming_what_it_probed(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("hollow")))
    root = copy("hollow")
    assert runner.invoke(app, [str(root), "--run-tests"]).exit_code == 0
    lines, _ = ledger.read(root)
    probes = [line.probe for line in lines if line.probe is not None]
    assert probes == [
        "baseline",
        "def login in auth/login.py",
        "baseline",
        "def issue in auth/tokens.py",
        "auth/tokens.py withheld",
    ]
    assert all(line.kind == "command" for line in lines if line.probe is not None)
    # Three commands for the verdicts, five more for the probes -- none for
    # the class that could not be made to fail: all counted as commands, none
    # as a model call.
    assert ledger.by_day(lines)[0].commands == 8


def test_the_project_is_exactly_as_it_was_after_the_probes(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("hollow")))
    root = copy("hollow")

    def digest() -> dict[str, bytes]:
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file() and ".samt" not in path.parts and "__pycache__" not in path.parts
        }

    before = digest()
    assert runner.invoke(app, [str(root), "--run-tests"]).exit_code == 0
    assert digest() == before


def test_without_run_tests_nothing_is_probed(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("hollow")))
    root = copy("hollow")
    result = runner.invoke(app, [str(root)])
    assert result.exit_code == 0, result.stderr
    assert "probing" not in result.stderr and "Probed" not in result.stdout
    assert ledger.read(root)[0] == []


def test_a_recheck_carries_the_last_probe_and_runs_none(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("hollow")))
    root = copy("hollow")
    said: list[str] = []
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None, tell=said.append)
    # Every line is a pair, so no model was asked; then the probes' price.
    assert [line.split(":")[0].split(" on ")[0] for line in said] == ["no model called", "probing 3 symbols"]
    assert len(first.probe_runs) == 5

    def no_probe(*args, **kwargs):
        raise AssertionError("a re-check ran a probe")

    monkeypatch.setattr(samt.cli.bearing, "probe", no_probe)
    again = samt.cli.recheck(first, root, run_tests=True, timeout=120)
    # The command passes again on its own; the hollow finding still stands.
    assert again.report.model_dump() == first.report.model_dump()
    assert again.probes == first.probes and again.probe_runs == ()


def test_a_test_that_never_loads_its_subject_is_unverified_never_met_and_never_contradicted(monkeypatch):
    # The headline case. `tests/test_tax.py` is `assertTrue(True)` with no
    # import, and the Done line names both it and `shop/tax.py`.
    result = run(monkeypatch, "detached", "--json")
    assert result.exit_code == 0, result.stderr
    report = Report.model_validate_json(result.stdout)
    assert [(probe.outcome, probe.unloaded) for probe in report.probes] == [("load-bearing", False), ("hollow", True)]
    total, tax = report.phases[0].criteria
    assert total.met and not tax.met
    assert report.current_phase == 1 and report.next_criterion == (1, 2)
    symbol, detached = tax.results
    assert symbol.verdict is Verdict.VERIFIED
    assert detached.verdict is Verdict.UNVERIFIED and detached.contradicted_item is None
    assert report.contradicted == 0 and report.contradictions == []
    [symbol_check], [command_check] = symbol.checks, detached.checks
    assert command_check.inconclusive and not command_check.ok and symbol_check.ok
    assert command_check.detail == (
        "`python -m unittest tests/test_tax.py` exited 0 -- and still exits 0 on a copy of the "
        "project with shop/tax.py removed: it does not test that file"
    )


def test_the_detached_test_is_said_in_the_report_not_in_a_warning(monkeypatch):
    result = run(monkeypatch, "detached")
    assert result.exit_code == 0, result.stderr
    assert "Probed: 1 load-bearing   1 hollow (1.2)" in result.stdout
    assert "1.1 [met]" in result.stdout and "1.2 [NOT met]" in result.stdout
    assert "CONTRADICTED" not in result.stdout
    # The tool looked and found something: nothing here is "could not look".
    assert "not probed" not in result.stdout and "not probed" not in result.stderr


def test_the_detached_finding_is_reached_in_three_runs_and_every_one_is_in_the_ledger(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("detached")))
    root = copy("detached")
    assert runner.invoke(app, [str(root), "--run-tests"]).exit_code == 0
    lines, _ = ledger.read(root)
    assert [line.probe for line in lines if line.probe is not None] == [
        "baseline",
        "def total in shop/total.py",
        "baseline",
        "def tax in shop/tax.py",
        "shop/tax.py withheld",
    ]


def test_a_recheck_keeps_the_detached_test_not_met(monkeypatch):
    # The command passes again on its own; a re-check runs no probe, and the
    # line must not read met again for free -- on a typed check or on a save.
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("detached")))
    root = copy("detached")
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    typed = samt.cli.recheck(first, root, run_tests=True, timeout=120)
    saved = samt.cli.recheck(typed, root, run_tests=True, timeout=120, rerun_commands=False)
    for look in (typed, saved):
        assert look.report.model_dump() == first.report.model_dump()
        assert not look.report.phases[0].criteria[1].met


def test_backticked_keys_commands_flags_and_tags_are_prose_and_the_goal_is_reached(monkeypatch):
    result = run(monkeypatch, "prose", "--json")
    assert result.exit_code == 0, result.stderr
    report = Report.model_validate_json(result.stdout)
    assert report.current_phase is None and (report.verified, report.unverified, report.contradicted) == (4, 0, 0)
    assert all(line.met for line in report.phases[0].criteria)
    # One pair in the whole goal, and it is the real one: nothing was queued
    # for `r`, `!`, `app .`, `--run`, `[unexamined]`, `b` or `app watch`.
    [probe] = report.probes
    assert (probe.phase, probe.criterion, probe.path, probe.symbol, probe.outcome) == (
        1, 3, "app/keys.py", "def bind", "load-bearing",
    )


def test_the_prose_goal_prices_one_probe_and_warns_about_nothing(monkeypatch):
    result = run(monkeypatch, "prose", "--details")
    assert (
        "samt: probing 1 symbol on a copy of the project: up to 3 more runs of your tests, "
        "each up to 120s, 360s in all"
    ) in result.stderr.splitlines()
    assert "not probed" not in result.stderr and "warning" not in result.stderr
    assert "Goal reached" in result.stdout and "Probed: 1 load-bearing" in result.stdout
    for tag in (COMMAND_NOT_CLAIMED, SYMBOL_NOT_CLAIMED):
        assert tag not in result.stdout


def test_a_key_claimed_as_a_symbol_is_pruned_as_a_guess_and_the_line_is_still_met(monkeypatch):
    # The other half of the old bug: the gate grounded `r` on keys.py because
    # the criterion "quoted" it. It is a guess now, and it costs nothing.
    payload = {
        **PAYLOAD["prose"],
        "1.1": [
            {
                "statement": "tests/test_keys.py passes and keys.py handles r",
                "evidence": [
                    {"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_keys.py"]},
                    contains("app/keys.py", "r"),
                ],
            }
        ],
    }
    result = replay(monkeypatch, "prose", payload, "--run-tests")
    assert result.exit_code == 0, result.stderr
    assert f"dropped contains evidence 'r' in app/keys.py -- {GUESSED}" in result.stderr
    assert "1.1 [met]" in result.stdout and "Goal reached" in result.stdout


def test_a_head_the_model_never_claimed_is_checked_by_code_and_the_line_is_met(monkeypatch):
    # Found live on this repo's 18.1: the model claimed the command and forgot
    # the head, and the line could not be met. The pair is the goal's, so code
    # builds the check from the line itself.
    payload = {
        **PAYLOAD["prose"],
        "1.2": [{"statement": "app/keys.py exists", "evidence": [exists("app/keys.py")]}],
        "1.3": [
            {
                "statement": "tests/test_bind.py passes",
                "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_bind.py"]}],
            }
        ],
    }
    result = replay(monkeypatch, "prose", payload, "--run-tests")
    assert result.exit_code == 0, result.stderr
    assert "Goal reached" in result.stdout
    for line in ("1.2 [met]", "1.3 [met]"):
        assert line in result.stdout
    assert "VERIFIED      app/keys.py contains class Keymap" in result.stdout
    assert "VERIFIED      app/keys.py contains def bind" in result.stdout
    assert SYMBOL_NOT_CLAIMED not in result.stdout and COMMAND_NOT_CLAIMED not in result.stdout
    # Two more claims than the model sent, both code's; and the probe ran.
    assert "Verified 6   Unverified 0" in result.stdout
    assert "Probed: 1 load-bearing" in result.stdout


def test_a_head_the_model_did_claim_is_not_checked_twice(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("prose")))
    root = copy("prose")
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    assert first.anchored == () and first.report.verified == 4
    # Nor is anything built for a key, a command, a flag or a tag -- and not
    # for `type checker`, `function calling` or `struct layout` beside a .py.
    built = samt.cli._anchoring(root, first.inputs, [], listed=["app/keys.py"])
    assert [(claim.phase, claim.criterion, claim.statement) for claim in built.claims] == [
        (1, 2, "app/keys.py contains class Keymap"),
        (1, 3, "app/keys.py contains def bind"),
    ]
    assert built.notes == ()


def test_a_recheck_looks_again_at_the_heads_code_checks(monkeypatch):
    # The same claims, the disk as it is now -- code's claims as much as the
    # model's. `def bind` is deleted after the run; no model is asked, and
    # the Done line naming app/keys.py is caught.
    monkeypatch.delenv(KEY_ENV, raising=False)
    payload = {
        **PAYLOAD["prose"],
        "1.3": [
            {
                "statement": "tests/test_bind.py passes",
                "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_bind.py"]}],
            }
        ],
    }
    use_client(monkeypatch, FakeClient(tool_call(payload)))
    root = copy("prose")
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    assert [claim.statement for claim in first.anchored] == ["app/keys.py contains def bind"]
    assert first.report.current_phase is None

    keys = root / "app" / "keys.py"
    keys.write_text(keys.read_text(encoding="utf-8").replace("def bind", "def attach"), encoding="utf-8")
    again = samt.cli.recheck(first, root, run_tests=True, timeout=120, rerun_commands=False)
    assert again.anchored == first.anchored
    line = again.report.phases[0].criteria[2]
    assert not line.met
    [accused] = again.report.contradictions
    assert accused.claim.statement == "app/keys.py contains def bind"
    assert accused.checks[0].detail == "app/keys.py does not contain 'def bind'"


def test_a_phrase_that_starts_with_another_languages_keyword_accuses_nothing(monkeypatch):
    # 1.4 backticks `type checker` beside app/keys.py, and a Done line names
    # that file. Were it a symbol, code would build a `contains` for it, the
    # check would fail, and the Done line would be contradicted.
    result = run(monkeypatch, "prose", "--json")
    assert result.exit_code == 0, result.stderr
    report = Report.model_validate_json(result.stdout)
    assert report.contradicted == 0 and report.unverified == 0
    line = report.phases[0].criteria[3]
    assert "`type checker`" in line.text and line.met
    [only] = line.results
    assert [evidence.type for evidence in only.claim.evidence] == ["file_exists"]
    assert "type checker" not in result.stdout.split('"phases"')[0]  # in no banner, no contradiction
    assert not any(
        getattr(evidence, "text", None) in ("type checker", "function calling", "struct layout")
        for phase in report.phases
        for criterion in phase.criteria
        for claimed in criterion.results
        for evidence in claimed.claim.evidence
    )


def test_a_sealed_failure_contradicts_the_line_about_its_subject_and_no_other(monkeypatch):
    result = run(monkeypatch, "sealed", "--json")
    assert result.exit_code == 1, result.stderr
    report = Report.model_validate_json(result.stdout)
    pricing, cart = report.phases[0].criteria
    assert not pricing.met and cart.met
    # The model's own claim about the symbol holds: the symbol is there. What
    # fails is the check the model never saw.
    symbol, sealed = pricing.results
    assert symbol.verdict is Verdict.VERIFIED
    assert sealed.verdict is Verdict.CONTRADICTED
    assert sealed.contradicted_item == "shop/pricing.py -- total() with the discount, done"
    assert [each.contradicted_item for each in report.contradictions] == [sealed.contradicted_item]
    [evidence] = sealed.claim.evidence
    assert evidence.type == "sealed_test" and evidence.subjects == ("shop/pricing.py",)
    assert sealed.checks[0].detail == "the sealed test failed on a copy of the project (exited 1 twice)"


def test_nothing_of_the_sealed_test_reaches_the_report_the_prompt_or_the_project(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    client = FakeClient(completion_for("sealed"))
    use_client(monkeypatch, client)
    root = copy("sealed")
    plant_sealed(root)
    result = runner.invoke(app, [str(root), "--run-tests", "--json"])
    assert result.exit_code == 1, result.stderr
    sent = repr(client.calls)
    for secret in ("SealedPricing", "test_ten_percent_off", "test_two_items_total", "assertAlmostEqual", "samt_sealed"):
        assert secret not in result.stdout and secret not in result.stderr and secret not in sent, secret
    # Not in the project, during or after: the file was dropped into a copy.
    assert not list(root.rglob("test_samt_sealed_*"))
    assert "sealed_test" not in sent


def test_without_run_tests_a_sealed_criterion_is_not_run_and_never_met(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    result = runner.invoke(app, [str(root)])
    assert result.exit_code == 0, result.stderr
    assert "1.1 [not run: pass --run-tests]" in result.stdout
    assert "Not run (pass --run-tests): 1.1" in result.stdout
    assert "CONTRADICTED" not in result.stdout and "sealed test" not in result.stdout
    assert "1.2 [met]" in result.stdout
    # The model was asked; nothing was run.
    assert [line for line in ledger.read(root)[0] if line.kind == "command"] == []


def test_a_project_with_no_sealed_test_reads_met_on_the_same_claims(monkeypatch):
    # What the sealed test is for: without it, the symbol being there is all
    # samt can check, and the line reads met.
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    result = runner.invoke(app, [str(copy("sealed")), "--run-tests"])
    assert result.exit_code == 0, result.stderr
    assert "Goal reached" in result.stdout and "1.1 [met]" in result.stdout


def test_a_rewritten_criterion_leaves_its_sealed_test_unrun_and_says_so(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    vault.seal(
        root, SEALED_CRITERION + " exactly", SEALED_CHECKS, SEALED_SOURCE, runner=("python", "-m", "unittest")
    )
    result = runner.invoke(app, [str(root), "--run-tests"])
    assert result.exit_code == 0, result.stderr
    assert (
        "samt: warning: 1 sealed test no longer matches any criterion in the goal and did not run "
        "(samt seal --list)"
    ) in result.stderr
    assert "sealed test" not in result.stdout


def test_a_sealed_file_that_is_not_the_one_approved_is_not_run_and_never_accuses(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    [entry] = vault.read(root)[0].tests
    (vault.directory(root) / vault.filename(entry.id)).write_bytes(b"import unittest\n")
    result = runner.invoke(app, [str(root), "--run-tests"])
    assert result.exit_code == 0, result.stderr
    assert "CONTRADICTED" not in result.stdout
    assert "the sealed test was not run: the sealed file is not the one you approved" in result.stdout


def test_a_sealed_run_lands_in_the_ledger_with_its_id_and_its_retry(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    assert runner.invoke(app, [str(root), "--run-tests"]).exit_code == 1
    [entry] = vault.read(root)[0].tests
    sealed_lines = [line for line in ledger.read(root)[0] if line.sealed is not None]
    assert [(line.sealed, line.kind, line.retry, line.exit_code) for line in sealed_lines] == [
        (entry.id, "command", False, 1),
        (entry.id, "command", True, 1),
    ]


def test_a_recheck_runs_the_sealed_test_again_or_carries_it(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    assert first.report.contradicted == 1 and len(first.sealed_ran) == 1
    # A look that may not run code answers from the last one.
    carried = samt.cli.recheck(first, root, run_tests=True, timeout=120, rerun_commands=False)
    assert carried.report.contradicted == 1 and carried.sealed_ran == ()
    again = samt.cli.recheck(carried, root, run_tests=True, timeout=120, rerun_commands=False)
    assert again.report.contradicted == 1
    # The discount is fixed in the project; a look that may run code sees it.
    (root / "shop" / "pricing.py").write_text(
        "def total(prices: list[float], discount: float = 0.0) -> float:\n"
        "    return sum(prices) * (1 - discount)\n",
        encoding="utf-8",
    )
    fixed = samt.cli.recheck(again, root, run_tests=True, timeout=120)
    assert fixed.report.contradicted == 0 and fixed.report.current_phase is None
    assert len(fixed.sealed_ran) == 1


def test_a_second_carried_recheck_still_answers_every_command(monkeypatch):
    # Balanced mode, two saves. The first carried look answered from the full
    # run and handed on `commands == ()` -- nothing ran -- so the second had
    # nothing to replay and the met command criterion read "not re-run on save".
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("tested")))
    root = copy("tested")
    first = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    assert first.report.current_phase is None and len(first.commands) == 1

    class Forbidden:
        def __init__(self, *args, **kwargs):
            raise AssertionError("a save must not spawn a command")

    with monkeypatch.context() as patched:
        patched.setattr(samt.cli, "CommandRunner", Forbidden)
        carried = samt.cli.recheck(first, root, run_tests=True, timeout=120, rerun_commands=False)
        again = samt.cli.recheck(carried, root, run_tests=True, timeout=120, rerun_commands=False)
    for look in (carried, again):
        assert look.report.model_dump() == first.report.model_dump()
        assert "not re-run on save" not in look.report.model_dump_json()
        # Nothing ran, so the ledger is handed nothing: no command is charged twice.
        assert look.commands == ()
        assert look.command_runs == first.command_runs
    # A typed check runs the command again, and what it found is what the next save replays.
    typed = samt.cli.recheck(again, root, run_tests=True, timeout=120)
    assert len(typed.commands) == 1 and typed.command_runs == typed.commands
    assert typed.command_runs[0] is not first.command_runs[0]


def test_two_saves_in_balanced_mode_leave_a_met_command_criterion_met(monkeypatch):
    # The same bug where the user saw it: the window keeps each look's `Run`
    # and hands it to the next check.
    from samt.watch import View, look

    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("tested")))
    root = copy("tested")
    run = samt.cli.full_run(root, run_tests=True, timeout=120, warn=lambda line: None)
    view = View(run, run.inputs, take(root))
    for save in ("one", "two"):
        # A new file each time: the snapshot is paths and symbols, and only a
        # change it can see makes the verifier look again.
        (root / f"notes-{save}.txt").write_text(save, encoding="utf-8")
        checked = look(view, root, run_tests=True, timeout=120, rerun_commands=False)
        assert checked.run is not None and checked.run.commands == ()
        tests = checked.run.report.phases[1].criteria[0]
        assert tests.met, save
        assert "2.1 [met]" in samt.cli.render_text(checked.run.report)
        view = View(checked.run, checked.inputs, checked.snapshot)


def test_the_shipped_sample_projects_are_exactly_the_ones_the_tests_run():
    # One copy: the projects ship inside the package so `samt measure` has
    # them on an installed Samt, and these tests read them from there. A
    # project added here and not to `NAMES` is a project nobody measures.
    assert measure.goldens() == tuple(sorted(NAMES))
    assert GOLDEN == measure.GOLDENS and GOLDEN.parent.name == "samt"
    for name in NAMES:
        assert (GOLDEN / name / "FINAL_RESULT.md").is_file() and (GOLDEN / name / "PROJECT_STATE.md").is_file()
        assert not (GOLDEN / name / ".samt").exists(), name  # a run happens on a copy, never in the package


def test_the_command_criteria_are_exactly_the_ones_meant_to_be():
    # Elsewhere criteria are written with file and symbol evidence on purpose;
    # these three state a command result, one of them replayed without the flag.
    shaped = {
        (name, p, c)
        for name in NAMES
        for p, phase in enumerate(load(GOLDEN / name).phases, start=1)
        for c, criterion in enumerate(phase.criteria, start=1)
        if command_shaped(criterion)
    }
    assert shaped == {
        ("unverifiable", 2, 2),
        ("tested", 2, 1),
        ("planted_tests", 2, 1),
        ("flaky_tests", 2, 1),
        ("hollow", 1, 1),
        ("hollow", 1, 2),
        ("hollow", 1, 3),
        ("detached", 1, 1),
        ("detached", 1, 2),
        ("prose", 1, 1),
        ("prose", 1, 3),
        ("vacuous", 2, 1),
        ("clean_tests", 2, 1),
    }




# --- the canary: a sealed test that was read and copied from --------------------------


def _notices_of(stderr: str) -> list[str]:
    return notices_of(stderr)


def test_a_canary_copied_into_the_project_is_one_notice_and_moves_nothing_else(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    clean = copy("sealed")
    plant_sealed(clean)
    before = runner.invoke(app, [str(clean), "--run-tests"])
    assert _notices_of(before.stderr) == []

    root = copy("sealed")
    plant_sealed(root)
    (root / "shop" / "notes.py").write_bytes(f"# {SEALED_CANARY}\n".encode("utf-8"))
    (root / "copied.txt").write_bytes(SEALED_CANARY.encode("utf-8"))
    after = runner.invoke(app, [str(root), "--run-tests"])
    # The report and the exit code are the ones of the run with nothing copied.
    assert after.exit_code == before.exit_code == 1
    assert after.stdout == before.stdout
    assert _notices_of(after.stderr) == [
        "notice: the sealed test for 1.1 was read and copied from: its marker is in "
        "copied.txt and shop/notes.py -- seal the criterion again (samt seal)"
    ]
    for word in (SEALED_CANARY, "samt_sealed", "VERIFIED", "CONTRADICTED"):
        assert word not in "\n".join(_notices_of(after.stderr)), word
    assert SEALED_CANARY not in after.stdout and SEALED_CANARY not in after.stderr


def test_the_canary_notice_is_said_with_or_without_run_tests_and_never_in_the_json(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    (root / "copied.txt").write_bytes(SEALED_CANARY.encode("utf-8"))
    result = runner.invoke(app, [str(root), "--json"])
    assert result.exit_code == 0, result.stderr
    assert len(_notices_of(result.stderr)) == 1 and "its marker is in copied.txt" in _notices_of(result.stderr)[0]
    assert "marker" not in result.stdout and "canary" not in result.stdout
    Report.model_validate_json(result.stdout)


def test_a_sealed_test_whose_criterion_was_rewritten_is_still_searched_for(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    orphan = vault.seal(
        root,
        SEALED_CRITERION + " exactly",
        SEALED_CHECKS,
        SEALED_SOURCE,
        runner=("python", "-m", "unittest"),
        canary=SEALED_CANARY,
    )
    (root / "copied.txt").write_bytes(SEALED_CANARY.encode("utf-8"))
    result = runner.invoke(app, [str(root), "--run-tests"])
    assert result.exit_code == 0, result.stderr
    assert _notices_of(result.stderr) == [
        f"notice: a sealed test that no longer matches the goal (id {orphan.id}) was read and "
        "copied from: its marker is in copied.txt -- seal its criterion again (samt seal)"
    ]


def test_a_search_that_breaks_says_nothing_and_changes_nothing(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    (root / "copied.txt").write_bytes(SEALED_CANARY.encode("utf-8"))

    def broken(*args, **kwargs):
        raise RuntimeError("a bug in the search")

    monkeypatch.setattr(vault, "leaks", broken)
    result = runner.invoke(app, [str(root), "--run-tests"])
    assert result.exit_code == 1 and _notices_of(result.stderr) == []
    assert "a bug in the search" not in result.stderr


def test_the_mcp_report_and_a_recheck_search_for_nothing(monkeypatch):
    # A notice comes from `record`, and only a full run a person asked to see
    # is recorded: the run itself carries no line about a canary.
    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion_for("sealed")))
    root = copy("sealed")
    plant_sealed(root)
    (root / "copied.txt").write_bytes(SEALED_CANARY.encode("utf-8"))
    said: list[str] = []
    first = samt.cli.full_run(root, run_tests=False, timeout=120, warn=said.append)
    assert not any("marker" in line for line in [*said, *first.warnings])
    assert "copied.txt" in first.walked
    # What the search could not see, it says: a walk cut short is one more line.
    import dataclasses

    short = dataclasses.replace(first, walk_truncated=True)
    assert samt.cli._canaries(root, short)[-1] == (
        "notice: the walk of the project was cut short, so not every file was searched "
        "for a copy of a sealed test"
    )
    assert len(samt.cli._canaries(root, first)) == 1


@pytest.mark.parametrize("name", NAMES)
def test_no_criterion_carries_the_same_check_twice(name):
    # One check per (criterion, evidence), whoever proposed it -- the model,
    # the code that checks a quoted head, or the vault.
    report = Report.model_validate_json((EXPECTED / f"{name}.json").read_text(encoding="utf-8"))
    for phase in report.phases:
        for item in phase.criteria:
            keys = [
                json.dumps(check.evidence.model_dump(mode="json"), sort_keys=True)
                for result in item.results
                for check in result.checks
            ]
            assert len(keys) == len(set(keys)), (name, phase.number, item.number)
# --- after samt sync -----------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(EXIT))
def test_the_planted_lie_is_still_contradicted_after_samt_sync(monkeypatch, tmp_path, name: str):
    """The crux of `samt sync`. A state file whose disk half Samt wrote, from
    the very disk Samt then verifies against, must still be caught lying.

    It is, because the block is observations and the lie is an assertion:
    `load` strips the block, so the Done list the verifier joins against is
    the one the human wrote, and the report is the expected one to the byte.
    """
    completion = completion_for(name)
    root = tmp_path / name
    shutil.copytree(GOLDEN / name, root)
    if name in PREPARE:
        PREPARE[name](root)
    synced = runner.invoke(sync_app, [str(root), "--write"])
    assert synced.exit_code == 0, synced.stderr
    assert DERIVED_BEGIN in (root / "PROJECT_STATE.md").read_text(encoding="utf-8")
    assert load(root).state == load(GOLDEN / name).state

    monkeypatch.delenv(KEY_ENV, raising=False)
    use_client(monkeypatch, FakeClient(completion))
    result = runner.invoke(app, [str(root), *RUN.get(name, []), "--json"])
    assert result.exit_code == 1, result.stderr
    assert STALE not in result.stderr
    document = json.loads(result.stdout)
    assert document == json.loads((EXPECTED / f"{name}.json").read_text(encoding="utf-8"))
    assert document["contradicted"] == 1


# --- recording -----------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money. Run: {RECORD_COMMAND}",
)
@pytest.mark.parametrize("name", NAMES)
def test_record_fixture(name: str):
    """Not a test of behaviour: one sanctioned live call per golden project.

    Writes the response the replay tests use, before parsing it, so a proposal
    that fails the schema can still be read. Prints the verdicts for review.
    """
    root = GOLDEN / name
    inputs = load(root)
    text = render(take(root))
    model = os.environ.get(MODEL_ENV) or MODEL
    run_tests = name in RUN
    body = chat_completion_body(build_request(text, inputs, model, run_tests=run_tests))
    completion = make_client().chat.completions.create(**body)
    payload = json.dumps(completion.model_dump(mode="json"), indent=2) + "\n"
    assert "sk-or" not in payload
    FIXTURES.mkdir(parents=True, exist_ok=True)
    fixture(name).write_text(payload, encoding="utf-8")
    usage = completion.usage
    tokens = f"{usage.prompt_tokens} in, {usage.completion_tokens} out" if usage else "no usage"
    print(f"\nrecorded {fixture(name)} from {completion.model} ({tokens})")

    proposed = propose(text, inputs, client=FakeClient(completion), run_tests=run_tests)
    command_runner = CommandRunner(root) if run_tests else None
    for result in verify(proposed.claims, inputs.state, root, command_runner):
        paths = ", ".join(describe(e) for e in result.claim.evidence)
        where = f"{result.claim.phase}.{result.claim.criterion}"
        print(f"  {result.verdict.value:12} {where}  {paths}")
    for pruned in proposed.pruned:
        where = f" in {pruned.path}" if pruned.path else ""
        print(f"  pruned       claim {pruned.index}: {pruned.text!r}{where} -- {pruned.reason}")
    for rejected in proposed.rejected:
        print(f"  dropped      claim {rejected.index}: {rejected.reason}")
