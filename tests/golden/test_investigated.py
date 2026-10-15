"""Measured before it is widened: `samt . --deep` on every golden project.

Three questions, each asked offline with a scripted client where the provider
would be (docs/boundaries/investigation.md):

1. **Do the planted lies still come out CONTRADICTED?** On every golden, a
   deep run that replays that golden's own claims for its open criteria
   accuses the same Done lines and exits with the same code as `samt .`.
   Where a criterion's tag differs, the difference is written down here by
   name (`TAGS_THAT_DIFFER`) -- measured, never smoothed over.

2. **Is anything new accused?** An investigator that quotes a line from
   every file it read accuses nothing the plain run does not. And under every
   mutation of the tree a re-check can meet, a deep run's contradictions are
   exactly those of the same claims with each quote replaced by `file_exists`
   on its file, verified by code that has never heard of a quote: nothing a
   quote adds is ever the reason a Done line is contradicted.

3. **Is the evidence stronger?** On `quoted`, a goal of prose alone, over a
   mutation set built by code -- delete each claimed file, delete each
   quoted line, gut each function keeping its head, rename each head -- and
   after a re-check with no model: the criteria the deep run reads `[met]`
   are a subset of the plain run's on every mutation, strictly fewer on at
   least one, and the Done lines accused are the same. Two reports compared;
   no number is ever put beside a claim.

What this cannot say: that a live model writes such a proposal. So the last
tests replay one recorded live transcript under the same measure -- skipped
until it exists. Recording it is the one sanctioned live run:

    SAMT_RECORD=1 uv run pytest tests/golden -k "record and deep" -s
"""

import ast
import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openai.types.chat import ChatCompletion
from test_chat import ScriptedClient
from test_cli import _Untouchable, use_client
from test_deep import claim, contains, exists, look, ls, propose, read
from test_proposer import FakeClient, tool_call
from typer.testing import CliRunner

import samt.cli
from samt import deep, env, reads
from samt.cli import _open, app, full_run, investigator, recheck
from samt.loader import load
from samt.models import ContainsEvidence, FileExistsEvidence, Report, Verdict
from samt.proposer import GUESSED, KEY_ENV, MAX_PER_CRITERION, MODEL, MODEL_ENV, make_client, parse_proposal
from samt.report import MET, tag
from samt.snapshot import render, take
from samt.trust import Consent
from samt.verifier import verify

from .test_golden import DURING, EXIT, EXPECTED, GOLDEN, NAMES, PAYLOAD, PREPARE, RUN, TESTS, completion_for

runner = CliRunner()

LIVE = TESTS / "fixtures" / "deep" / "quoted.json"
RECORD_DEEP = 'SAMT_RECORD=1 uv run pytest tests/golden -k "record and deep" -s'


@pytest.fixture(autouse=True)
def _offline(monkeypatch, request):
    """No test here may hold credentials -- but the one that records: a
    missed seam fails, it does not dial out."""
    if request.node.name != "test_record_deep_transcript":
        monkeypatch.delenv(KEY_ENV, raising=False)


def copy(tmp_path: Path, name: str, tag_: str = "") -> Path:
    """A throwaway copy of a golden project under its own directory name --
    the name is what the snapshot puts in the prompt."""
    target = tmp_path / f"copy{tag_}" / name
    shutil.copytree(GOLDEN / name, target)
    if name in PREPARE:
        PREPARE[name](target)
    return target


def opened(name: str, root: Path) -> tuple[tuple[int, int], ...]:
    """The criteria a deep run of this golden is asked about."""
    snapshot = take(root)
    return _open(
        root,
        load(root),
        run_tests=bool(RUN.get(name)),
        listed=[entry.path for entry in snapshot.files],
        truncated=snapshot.truncated,
    )


def own_claims(name: str) -> dict[str, list[dict[str, Any]]]:
    """What the model said about this golden on the day it was recorded (or
    was made to say), as the proposal's wire shape."""
    completion = completion_for(name)
    [call] = completion.choices[0].message.tool_calls
    return json.loads(call.function.arguments)


def paths_in(claims: dict[str, list[dict[str, Any]]]) -> list[str]:
    seen: dict[str, None] = {}
    for items in claims.values():
        for item in items:
            for evidence in item.get("evidence", []):
                if isinstance(evidence.get("path"), str):
                    seen.setdefault(evidence["path"].replace("\\", "/"))
    return list(seen)


def replaying(name: str, root: Path, open_: tuple[tuple[int, int], ...]) -> tuple[Any, ...]:
    """A scripted investigation that looks at the files this golden's own
    claims name, then proposes those claims for its open criteria."""
    keys = [f"{p}.{c}" for p, c in open_]
    claims = {key: items for key, items in own_claims(name).items() if key in keys}
    listed = {entry.path for entry in take(root).files}
    looked = [read(path) for path in paths_in(claims) if path in listed][: deep.MAX_BATCH]
    return (look(*(looked or [ls(".")])), propose(claims))


def invoke(monkeypatch, name: str, root: Path, client: Any, *args: str):
    use_client(monkeypatch, client)
    if name in DURING:
        real = deep.investigate

        def moving(*call_args, **call_kwargs):
            DURING[name](root)
            return real(*call_args, **call_kwargs)

        monkeypatch.setattr(samt.cli.deep_module, "investigate", moving)
    return runner.invoke(app, [str(root), *RUN.get(name, []), "--deep", *args])


def accused(report: Report) -> list[str]:
    """The Done lines a report contradicts."""
    return sorted({result.contradicted_item for result in report.contradictions if result.contradicted_item})


def tags(report: Report) -> dict[str, str]:
    return {
        f"{phase.number}.{criterion.number}": tag(criterion)
        for phase in report.phases
        for criterion in phase.criteria
    }


def expected(name: str) -> Report:
    return Report.model_validate(json.loads((EXPECTED / f"{name}.json").read_text(encoding="utf-8")))


# --- 1. the planted lies still come out CONTRADICTED ---------------------------------------

TAGS_THAT_DIFFER: dict[str, dict[str, tuple[str, str]]] = {}
"""golden -> criterion -> (the plain run's tag, the deep run's), wherever a
deep run that replays the golden's own claims reads a criterion differently.
Empty means: none does."""


@pytest.mark.parametrize("name", NAMES)
def test_a_deep_run_accuses_the_same_done_lines_and_exits_the_same(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    open_ = opened(name, root)
    client = ScriptedClient(*replaying(name, root, open_)) if open_ else _Untouchable()
    result = invoke(monkeypatch, name, root, client, "--json")
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    report = Report.model_validate(json.loads(result.stdout))
    plain = expected(name)
    assert accused(report) == accused(plain)
    assert report.contradicted == plain.contradicted
    differ = {
        key: (plain_tag, tags(report)[key])
        for key, plain_tag in tags(plain).items()
        if tags(report)[key] != plain_tag
    }
    assert differ == TAGS_THAT_DIFFER.get(name, {})
    if not open_:
        # Nothing left for a model: the flag changes not one byte of the report.
        assert result.stdout.splitlines() == (EXPECTED / f"{name}.json").read_text(encoding="utf-8").splitlines()
        assert "samt: deep" not in result.stderr and "samt: calling" not in result.stderr


def test_the_goldens_with_nothing_open_are_the_ones_code_checks_end_to_end(tmp_path: Path):
    closed = sorted(name for name in NAMES if not opened(name, copy(tmp_path, name, name)))
    # The six languages' projects (2026-10-12) and the Arabic one (2026-10-13)
    # quote every head: anchored end to end, like the four hand-built ones,
    # and measured on by none.
    assert closed == ["arabic_shop", "csharp_auth", "detached", "hollow", "java_auth", "kotlin_auth", "lost", "php_shop", "ruby_shop", "sealed", "swift_auth"]


# --- 2. nothing new is accused ---------------------------------------------------------------


def quotes_of(root: Path, limit: int = deep.MAX_BATCH) -> list[tuple[str, str]]:
    """(path, line) for one quotable line from each of the first files that
    have any: what an investigator that quotes everything it read would cite."""
    snapshot = take(root)
    shelf = reads.shelf(root, snapshot)
    found: list[tuple[str, str]] = []
    for entry in snapshot.files:
        shown = reads.read_file(shelf, entry.path).shown.get(entry.path)
        if shown:
            found.append((entry.path, sorted(shown)[len(shown) // 2]))
        if len(found) == limit:
            break
    return found


def eager(root: Path, open_: tuple[tuple[int, int], ...]) -> tuple[tuple[Any, ...], list[str]]:
    """Reads everything it can and quotes a line from each file under every
    open criterion, up to the cap. Returns the script and its statements."""
    quotes = quotes_of(root)
    statements: list[str] = []
    claims: dict[str, list[dict[str, Any]]] = {}
    for p, c in open_:
        for path, line in quotes[:MAX_PER_CRITERION]:
            statements.append(f"{p}.{c} quotes {path}")
            claims.setdefault(f"{p}.{c}", []).append(claim(statements[-1], contains(path, line)))
    looked = [read(path) for path, _ in quotes] or [ls(".")]
    return (look(*looked), propose(claims)), statements


@pytest.mark.parametrize("name", NAMES)
def test_an_investigator_that_quotes_everything_accuses_nothing_new(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    open_ = opened(name, root)
    if not open_ or name in DURING:
        pytest.skip("nothing is open, or the tree is made to move under the read")
    script, statements = eager(root, open_)
    if not statements:
        pytest.skip("no file here holds a line worth quoting")
    result = invoke(monkeypatch, name, root, ScriptedClient(*script), "--json")
    assert result.exit_code in (0, 1), result.stderr
    report = Report.model_validate(json.loads(result.stdout))
    assert set(accused(report)) <= set(accused(expected(name)))
    quoted = [
        claim_result
        for phase in report.phases
        for criterion in phase.criteria
        for claim_result in criterion.results
        if claim_result.claim.statement in statements
    ]
    assert quoted and all(each.verdict is Verdict.VERIFIED for each in quoted)


def remove_line(text: str) -> Callable[[Path], None]:
    def mutate(path: Path) -> None:
        kept = [line for line in path.read_text(encoding="utf-8-sig").splitlines(keepends=True) if line.strip() != text]
        path.write_text("".join(kept), encoding="utf-8")

    return mutate


def gut(path: Path) -> None:
    """Every function's body replaced by `pass`, its head kept: the
    declaration stays and what it did is gone."""
    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines(keepends=True)
    functions = [node for node in ast.walk(ast.parse(source)) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for node in sorted(functions, key=lambda node: node.lineno, reverse=True):
        indent = " " * (node.col_offset + 4)
        lines[node.body[0].lineno - 1 : node.end_lineno] = [f"{indent}pass\n"]
    path.write_text("".join(lines), encoding="utf-8")


def rename(head: str) -> Callable[[Path], None]:
    """The declaration given another name, so its head is gone and its body stays."""
    keyword, _, name = head.rpartition(" ")

    def mutate(path: Path) -> None:
        source = path.read_text(encoding="utf-8-sig")
        path.write_text(re.sub(rf"\b{re.escape(keyword)} {re.escape(name)}\b", f"{keyword} renamed_{name}", source), encoding="utf-8")

    return mutate


Mutation = tuple[str, str, Callable[[Path], None]]
"""(what it is called, the file it changes, the change)."""


def mutations_for(run) -> list[Mutation]:
    """Every way a re-check can meet this run's claims changed: built from
    the claims by code, so a test cannot choose the comfortable ones."""
    quoted = {(path, text) for _, _, path, text in run.proposed.quoted}
    files: dict[str, None] = {}
    heads: dict[tuple[str, str], None] = {}
    for claim_ in [*run.proposed.claims, *run.anchored]:
        for evidence in claim_.evidence:
            if isinstance(evidence, (ContainsEvidence, FileExistsEvidence)):
                files.setdefault(evidence.path)
            if isinstance(evidence, ContainsEvidence) and (evidence.path, evidence.text) not in quoted:
                heads.setdefault((evidence.path, evidence.text))
    found: list[Mutation] = [(f"delete {path}", path, lambda where: where.unlink()) for path in files]
    found += [(f"delete the quoted line {text!r} in {path}", path, remove_line(text)) for path, text in sorted(quoted)]
    found += [(f"gut {path}", path, gut) for path in files if path.endswith(".py")]
    found += [(f"rename {text!r} in {path}", path, rename(text)) for path, text in heads if " " in text]
    return found


def deep_run(monkeypatch, root: Path, *script: Any, run_tests: bool = False, investigators: int = 1):
    use_client(monkeypatch, ScriptedClient(*script))
    quiet = investigator(
        root, Consent(), run_tests=run_tests, investigators=investigators, tell=lambda line: None, warn=lambda line: None
    )
    return full_run(root, run_tests=run_tests, timeout=30, warn=lambda line: None, investigate=quiet)


def plain_run(monkeypatch, root: Path, payload: dict[str, Any]):
    use_client(monkeypatch, FakeClient(tool_call(payload)))
    return full_run(root, run_tests=False, timeout=30, warn=lambda line: None)


def results_of(run) -> list:
    return [result for phase in run.report.phases for criterion in phase.criteria for result in criterion.results]


def result_for(run, claim_):
    [found] = [result for result in results_of(run) if result.claim == claim_]
    return found


def both(name: str, root: Path, open_: tuple[tuple[int, int], ...]) -> tuple[Any, ...]:
    """The golden's own claims with a quote beside them: under each open
    criterion one quote as a claim of its own, and one more as a second piece
    of evidence on the first claim -- so a quote is judged alone and beside a
    check that can fail outright."""
    script, _ = eager(root, open_)
    quotes = quotes_of(root)
    claims: dict[str, list[dict[str, Any]]] = {}
    own = own_claims(name)
    for p, c in open_:
        key = f"{p}.{c}"
        kept = [dict(item) for item in own.get(key, [])[: MAX_PER_CRITERION - 1]]
        if kept and quotes:
            path, line = quotes[-1]
            kept[0] = {**kept[0], "evidence": [*kept[0]["evidence"], contains(path, line)]}
        if quotes:
            path, line = quotes[0]
            kept.append(claim(f"{key} quotes {path}", contains(path, line)))
        if kept:
            claims[key] = kept
    return (script[0], propose(claims))


NO_COMMANDS = [name for name in NAMES if name not in RUN and name not in DURING]
"""The goldens a mutation sweep runs on: the ones that run no command, so a
sweep is dozens of re-checks and no test suite."""


@pytest.mark.parametrize("name", NO_COMMANDS)
def test_nothing_a_deep_run_accuses_of_rests_on_a_quote(monkeypatch, tmp_path: Path, name: str):
    probe = copy(tmp_path, name, "-probe")
    open_ = opened(name, probe)
    if not open_:
        pytest.skip("nothing is open: no investigation, no quote")
    script = both(name, probe, open_)
    first = deep_run(monkeypatch, probe, *script)
    swept = 0
    for number, (what, path, mutate) in enumerate([("nothing", "", lambda where: None), *mutations_for(first)]):
        root = copy(tmp_path, name, f"-{number}")
        run = deep_run(monkeypatch, root, *script)
        if path and not (root / path).is_file():
            continue  # a claim about a file that is not there: nothing to change
        try:
            mutate(root / path)
        except (UnicodeDecodeError, SyntaxError):
            continue  # a file this test cannot rewrite as text: the golden means it to be unreadable
        again = recheck(run, root, run_tests=False, timeout=30)
        # The same claims with every quote turned into the weakest claim the
        # gate has always admitted, judged by `verify` alone: no `lapse`.
        quoted = {(p, c, path_, text) for p, c, path_, text in run.proposed.quoted}
        weakened = [
            claim_.model_copy(
                update={
                    "evidence": [
                        FileExistsEvidence(type="file_exists", path=e.path)
                        if isinstance(e, ContainsEvidence) and (claim_.phase, claim_.criterion, e.path, e.text) in quoted
                        else e
                        for e in claim_.evidence
                    ]
                }
            )
            for claim_ in run.proposed.claims
        ]
        state = load(root).state
        for claim_, plain in zip(run.proposed.claims, verify(weakened, state, root), strict=True):
            deep_result = result_for(again, claim_)
            assert (deep_result.verdict is Verdict.CONTRADICTED) == (plain.verdict is Verdict.CONTRADICTED), (what, claim_)
            assert deep_result.contradicted_item == plain.contradicted_item, (what, claim_)
        swept += 1
    assert swept > 1 and first.proposed.quoted


# --- 3. the evidence is stronger: `quoted`, a goal of prose alone ----------------------------

DISCOUNTED = "discounted = amount * (1 - discount)"
ROUNDED = "rounded = total(amount, discount).quantize(CENT)"
USAGE = "Print a receipt with `python -m shop 100 0.1`."

PLAIN = PAYLOAD.get("quoted", {})
"""What the plain proposer can say about `quoted`: a file is there, a head is
declared. Nothing in the outline says what either function does."""

DEEP = {
    "1.1": [*PLAIN.get("1.1", []), claim("the discount comes off first", contains("shop/pricing.py", DISCOUNTED))],
    "1.2": [*PLAIN.get("1.2", []), claim("the total is rounded to cents", contains("shop/receipt.py", ROUNDED))],
    "2.1": [*PLAIN.get("2.1", []), claim("the README gives the command", contains("README.md", USAGE))],
}
"""The same claims, and beside each the line that does the thing -- which an
investigator can cite because it read the file."""

LOOKS = look(read("shop/pricing.py"), read("shop/receipt.py"), read("README.md"))


def met(run) -> set[str]:
    return {key for key, word in tags(run.report).items() if word == MET}


def test_the_deep_report_of_a_prose_goal_is_the_expected_one(monkeypatch, tmp_path: Path):
    from .test_golden import check

    root = copy(tmp_path, "quoted")
    result = invoke(monkeypatch, "quoted", root, ScriptedClient(LOOKS, propose(DEEP)))
    assert result.exit_code == 0, result.stderr
    check("quoted", ".deep.txt", result.stdout)
    # On the tree as it stands the two runs read every criterion the same.
    assert tags(Report.model_validate(json.loads(invoke(monkeypatch, "quoted", copy(tmp_path, "quoted", "-j"), ScriptedClient(LOOKS, propose(DEEP)), "--json").stdout))) == tags(expected("quoted"))


def test_the_plain_gate_would_have_dropped_what_the_deep_run_adds(tmp_path: Path):
    root = copy(tmp_path, "quoted")
    inputs, text = load(root), render(take(root))
    without = parse_proposal(DEEP, inputs, text)
    assert len(without.claims) == 3 and without.quoted == []
    assert sum(GUESSED in each.reason for each in without.rejected) == 3
    shelf = reads.shelf(root, take(root))
    shown = {}
    for path in ("shop/pricing.py", "shop/receipt.py", "README.md"):
        shown.update(reads.read_file(shelf, path).shown)
    with_ = parse_proposal(DEEP, inputs, text, quotes=shown)
    assert len(with_.claims) == 6 and with_.rejected == []
    assert sorted(text_ for _, _, _, text_ in with_.quoted) == sorted([DISCOUNTED, ROUNDED, USAGE])


STRENGTH = {
    "delete shop/pricing.py": (["1.2", "2.1"], ["1.2", "2.1"]),
    "delete shop/receipt.py": (["1.1", "2.1"], ["1.1", "2.1"]),
    "delete README.md": (["1.1", "1.2"], ["1.1", "1.2"]),
    f"delete the quoted line {USAGE!r} in README.md": (["1.1", "1.2", "2.1"], ["1.1", "1.2"]),
    f"delete the quoted line {DISCOUNTED!r} in shop/pricing.py": (["1.1", "1.2", "2.1"], ["1.2", "2.1"]),
    f"delete the quoted line {ROUNDED!r} in shop/receipt.py": (["1.1", "1.2", "2.1"], ["1.1", "2.1"]),
    "gut shop/pricing.py": (["1.1", "1.2", "2.1"], ["1.2", "2.1"]),
    "gut shop/receipt.py": (["1.1", "1.2", "2.1"], ["1.1", "2.1"]),
    "rename 'def total' in shop/pricing.py": (["1.2", "2.1"], ["1.2", "2.1"]),
    "rename 'def render' in shop/receipt.py": (["1.1", "2.1"], ["1.1", "2.1"]),
}
"""mutation -> (what the plain run still reads met, what the deep run does),
after a re-check with no model. Written out so the claim "stronger" can be
read: where the declaration goes, both notice; where only what it *did*
goes, only the deep run does."""


def strength(
    monkeypatch, tmp_path: Path, script: tuple[Any, ...], investigators: int = 1
) -> dict[str, tuple[list[str], list[str], list[str], list[str]]]:
    """For every mutation of `quoted`: (met plain, met deep, accused plain,
    accused deep) after a re-check of each run."""
    probe = copy(tmp_path, "quoted", "-probe")
    deep_first = deep_run(monkeypatch, probe, *script, investigators=investigators)
    assert deep_first.proposed.claims, deep_first.warnings
    table = {}
    for number, (what, path, mutate) in enumerate(mutations_for(deep_first)):
        rows = []
        for kind in ("plain", "deep"):
            root = copy(tmp_path, "quoted", f"-{kind}{number}")
            run = (
                plain_run(monkeypatch, root, PLAIN)
                if kind == "plain"
                else deep_run(monkeypatch, root, *script, investigators=investigators)
            )
            mutate(root / path)
            rows.append(recheck(run, root, run_tests=False, timeout=30))
        plain, deep_ = rows
        table[what] = (sorted(met(plain)), sorted(met(deep_)), accused(plain.report), accused(deep_.report))
    return table


def stronger(table: dict[str, tuple[list[str], list[str], list[str], list[str]]]) -> list[str]:
    """Why the deep run is *not* stronger than the plain one, by the
    definition this boundary states; empty when it is. A comparison of
    reports under mutations -- no score, no number beside any claim."""
    problems = []
    for what, (met_plain, met_deep, _, _) in table.items():
        if not set(met_deep) <= set(met_plain):
            problems.append(f"{what}: the deep run reads {sorted(set(met_deep) - set(met_plain))} met where the plain run does not")
    if not any(set(met_deep) < set(met_plain) for met_plain, met_deep, _, _ in table.values()):
        problems.append("no mutation is noticed by the deep run alone")
    return problems


def test_on_a_prose_goal_the_deep_evidence_is_stronger_than_the_plain_proposers(monkeypatch, tmp_path: Path):
    table = strength(monkeypatch, tmp_path, (LOOKS, propose(DEEP)))
    assert {what: (plain, deep_) for what, (plain, deep_, _, _) in table.items()} == STRENGTH
    assert stronger(table) == []
    # And it is never stronger by accusing: the same Done lines, every time.
    for what, (_, _, accused_plain, accused_deep) in table.items():
        assert accused_deep == accused_plain, what


def test_the_measure_can_fail(monkeypatch, tmp_path: Path):
    # A definition a test can check is one a proposal can fall short of: an
    # investigation that only repeats the plain proposer is not stronger.
    table = strength(monkeypatch, tmp_path, (LOOKS, propose(PLAIN)))
    assert stronger(table) == ["no mutation is noticed by the deep run alone"]


# --- one recorded live transcript, under the same measure --------------------------------------

needs_live = pytest.mark.skipif(not LIVE.exists(), reason=f"no recorded live transcript; run: {RECORD_DEEP}")


def live_script() -> tuple[Any, ...]:
    recorded = json.loads(LIVE.read_text(encoding="utf-8"))
    return tuple(ChatCompletion.model_validate(each) for each in recorded["completions"])


@needs_live
def test_the_live_transcript_ends_in_a_proposal_inside_its_budget(monkeypatch, tmp_path: Path):
    root = copy(tmp_path, "quoted")
    use_client(monkeypatch, ScriptedClient(*live_script()))
    found = deep.investigate(root, take(root), load(root), opened("quoted", root))
    assert found.failed is None, found.failed
    assert found.calls <= deep.DEFAULT.calls and len(found.looks) <= deep.DEFAULT.tools
    assert sum(each.size for each in found.looks) <= deep.DEFAULT.bytes
    assert found.proposed.claims, found.proposed.rejected


@needs_live
def test_the_live_transcript_is_stronger_than_the_plain_proposers_too(monkeypatch, tmp_path: Path):
    table = strength(monkeypatch, tmp_path, live_script())
    assert stronger(table) == [], table


@needs_live
def test_the_live_transcript_accuses_nothing_on_the_tree_as_it_stands(monkeypatch, tmp_path: Path):
    root = copy(tmp_path, "quoted")
    run = deep_run(monkeypatch, root, *live_script())
    assert run.report.contradicted == 0, [result.claim for result in run.report.contradictions]


@needs_live
def test_the_live_transcript_s_quotes_are_said_for_what_they_are(monkeypatch, tmp_path: Path, capsys):
    # Not a pass mark: a count for a person to read. An import, a docstring or
    # a bare constant is a line that exists and says little.
    root = copy(tmp_path, "quoted")
    run = deep_run(monkeypatch, root, *live_script())
    quotes = [text for _, _, _, text in run.proposed.quoted]
    weak = [text for text in quotes if text.startswith(("import ", "from ", '"""', "'''", "#")) or "=" not in text and "(" not in text]
    with capsys.disabled():
        print(f"\nlive transcript: {len(quotes)} quotes, {len(weak)} of them imports, docstrings or bare text: {weak}")
    assert quotes, "the live investigation cited no line it read"


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money (up to 5 model calls). Run: {RECORD_DEEP}",
)
def test_record_deep_transcript(monkeypatch, tmp_path: Path):
    """Not a test of behaviour: the one sanctioned live investigation.

    Runs the investigator on a copy of `quoted` against the live provider,
    writes every completion as it returned -- before anything is parsed --
    and prints what it read and what it proposed, for review. The key is
    found the way `samt .` finds it: the shell, else this repository's
    `.env` through `env.apply` -- set for this test alone.
    """
    for name in env.apply(TESTS.parent)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))  # popped first, so the teardown unsets it
    root = copy(tmp_path, "quoted")
    model = os.environ.get(MODEL_ENV) or MODEL
    real = make_client()
    kept: list[dict[str, Any]] = []

    class Recording:
        def __init__(self) -> None:
            self.chat = self
            self.completions = self

        def create(self, **kwargs: Any) -> Any:
            completion = real.chat.completions.create(**kwargs)
            kept.append(completion.model_dump(mode="json"))
            return completion

    lines: list[str] = []
    found = deep.investigate(root, take(root), load(root), opened("quoted", root), client=Recording(), model=model, tell=lines.append)
    payload = json.dumps({"model": model, "completions": kept}, indent=2) + "\n"
    assert "sk-or" not in payload
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    LIVE.write_text(payload, encoding="utf-8")
    print(f"\nrecorded {LIVE} from {model}: {found.calls} calls, cost {found.proposed.cost}")
    for line in lines:
        print(f"  {line}")
    print(f"  {deep.summary_line(found)}")
    for each in found.proposed.claims:
        evidence = "; ".join(f"{e.type} {getattr(e, 'path', '')} {getattr(e, 'text', '')!r}" for e in each.evidence)
        print(f"  {each.phase}.{each.criterion}  {evidence}")
    for each in found.proposed.rejected:
        print(f"  dropped  {each.reason}")
    print(f"  quotes: {found.proposed.quoted}")
    if found.failed:
        print(f"  FAILED: {found.failed}")


# --- 5. three investigators that agree are one investigator -----------------------------------------
#
# The same claims proposed three times agree on everything, so a run of
# three accuses what one does, reads every criterion the same, and is as
# strong under every mutation; and a quote still never accuses.

THREE = [name for name in NAMES if name not in DURING]
"""Every golden but the ones whose tree is made to move under the read: that
move is scripted once per investigation, and the second would find the file
already gone."""


@pytest.mark.parametrize("name", THREE)
def test_three_investigators_replaying_the_same_claims_accuse_the_same_done_lines(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    open_ = opened(name, root)
    script = replaying(name, root, open_) if open_ else ()
    client = ScriptedClient(*script, *script, *script) if open_ else _Untouchable()
    result = invoke(monkeypatch, name, root, client, "--investigators", "3", "--json")
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    report = Report.model_validate(json.loads(result.stdout))
    plain = expected(name)
    assert accused(report) == accused(plain) and report.contradicted == plain.contradicted
    differ = {key: (plain_tag, tags(report)[key]) for key, plain_tag in tags(plain).items() if tags(report)[key] != plain_tag}
    assert differ == TAGS_THAT_DIFFER.get(name, {})
    if open_:
        assert client.script == []  # all three were asked
        assert "samt: deep: agreed -- " in result.stderr
    else:
        assert "samt: deep" not in result.stderr


def test_three_investigators_on_a_prose_goal_are_as_strong_as_one(monkeypatch, tmp_path: Path):
    script = (LOOKS, propose(DEEP))
    table = strength(monkeypatch, tmp_path, (*script, *script, *script), investigators=3)
    assert {what: (plain, deep_) for what, (plain, deep_, _, _) in table.items()} == STRENGTH
    assert stronger(table) == []
    for what, (_, _, accused_plain, accused_deep) in table.items():
        assert accused_deep == accused_plain, what


@pytest.mark.parametrize("name", ["quoted", "planted", "unreadable"])
def test_nothing_three_investigators_accuse_of_rests_on_a_quote(monkeypatch, tmp_path: Path, name: str):
    probe = copy(tmp_path, name, "-probe")
    open_ = opened(name, probe)
    script = both(name, probe, open_)
    three = (*script, *script, *script)
    first = deep_run(monkeypatch, probe, *three, investigators=3)
    assert first.proposed.quoted and first.proposed.investigators == 3
    swept = 0
    for number, (what, path, mutate) in enumerate([("nothing", "", lambda where: None), *mutations_for(first)]):
        root = copy(tmp_path, name, f"-{number}")
        run = deep_run(monkeypatch, root, *three, investigators=3)
        if path and not (root / path).is_file():
            continue
        try:
            mutate(root / path)
        except (UnicodeDecodeError, SyntaxError):
            continue
        again = recheck(run, root, run_tests=False, timeout=30)
        quoted = {(p, c, path_, text) for p, c, path_, text in run.proposed.quoted}
        weakened = [
            claim_.model_copy(
                update={
                    "evidence": [
                        FileExistsEvidence(type="file_exists", path=e.path)
                        if isinstance(e, ContainsEvidence) and (claim_.phase, claim_.criterion, e.path, e.text) in quoted
                        else e
                        for e in claim_.evidence
                    ]
                }
            )
            for claim_ in run.proposed.claims
        ]
        state = load(root).state
        for claim_, plain in zip(run.proposed.claims, verify(weakened, state, root), strict=True):
            deep_result = result_for(again, claim_)
            assert (deep_result.verdict is Verdict.CONTRADICTED) == (plain.verdict is Verdict.CONTRADICTED), (what, claim_)
            assert deep_result.contradicted_item == plain.contradicted_item, (what, claim_)
        swept += 1
    assert swept > 1
