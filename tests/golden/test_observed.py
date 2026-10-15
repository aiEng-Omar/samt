"""Observations, measured: precision and recall over the goldens, and the bar.

Five golden projects carry a *planted concern* -- something an observation
should point at, that no verdict can reach. Four are prose end to end, so
every line is open and the plain run reads every line met: `drifting`
(setup grows past what the goal says), `overreach` (the code does far more
than the goal asks), `stub` (a function that only looks finished: a
constant where the criterion describes real work) and `workaround` (a flag
and a special case that keep the described behaviour from ever running).
The fifth, `flaky_tests` (planted 2026-10-14), has one open line and a
command line code runs: the state says the tests pass, one test fails on
its first run by design, and the plain run forgives the flake by retrying
-- so nothing a verdict can reach says the suite is unreliable, and the
observation is true (`measure.PLANTED` says why it is keyed to 1.1). Each
has at least one clean criterion beside the planted one, so precision is
tested inside a golden too; every other golden with an open criterion is
clean, so an observation there is noise.

`measure.PLANTED` says, per golden and criterion, which files an observation
may cite and count as a hit. Matched on (criterion, path), never on the
sentence: a model's words vary, and "the right place for the right
criterion" is what a test can state. `measure.metrics` computes
**precision** -- admitted observations that hit, over all admitted, so an
observation on a clean golden or a clean line counts against it -- and
**recall** -- planted concerns hit at least once, over all planted.
`measure.BAR` is the bar for "on by default" (chosen 2026-10-07), written
as one constant. All of it lives in `samt.measure` since 2026-10-09, where
`samt measure` computes the same numbers for the user's own destination;
this file imports it, so there is one source.

Three kinds of test. The offline ones pin the arithmetic on a scripted
mixture, pin that the measure counts what the gate kept and nothing it
dropped, and run every open golden with and without a scripted observation
to show the report, the JSON and the exit code do not move. The live ones
replay every recorded run under `tests/fixtures/observe/<model>/<run>/`,
the failing ones included, print the metrics per model and run for a person
to read, and derive each model's standing: cleared only when at least `RUNS`
complete runs every one clear the bar, since one run can be luck. The one
that records is opt-in (`SAMT_RECORD=1`), writes the next run directory
under its model, and is the only test in this directory that may call a
model.
"""

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from openai.types.chat import ChatCompletion
from test_chat import ScriptedClient
from test_cli import use_client
from test_deep import look, ls, observation, observe, read
from typer.testing import CliRunner

from samt import deep, env, measure, providers, reads
from samt.cli import full_run, investigator
from samt.loader import load
from samt.measure import BAR, BELOW, CLEARED, ONCE, PLANTED, RUNS, Bar, Metrics, clears, metrics, openrouter, slug
from samt.models import Observation
from samt.proposer import KEY_ENV, MODEL, MODEL_ENV, make_client
from samt.report import MET, tag
from samt.snapshot import take
from samt.trust import Consent, Destination

from .test_golden import DURING, EXIT, GOLDEN, NAMES, RUN, TESTS
from .test_investigated import copy, expected, invoke, opened, own_claims, paths_in, quotes_of

runner = CliRunner()

FIXTURES = TESTS / "fixtures" / "observe"
RECORD_OBSERVE = 'SAMT_RECORD=1 uv run pytest tests/golden -k "record and observe" -s'


@pytest.fixture(autouse=True)
def _offline(monkeypatch, request):
    if request.node.name != "test_record_observe_transcripts":
        monkeypatch.delenv(KEY_ENV, raising=False)


# --- the measure (`samt.measure`, imported) ------------------------------------------------------


def kept(phase: int, criterion: int, path: str, line: str = "a line long enough to be a quote") -> Observation:
    return Observation(phase=phase, criterion=criterion, concern="an opinion", path=path, line=line)


def test_the_metrics_are_computed_as_stated():
    mixture = {
        "drifting": [kept(1, 1, "app/config.py"), kept(1, 1, "app/notes.py")],  # one hit, one wrong file
        "stub": [kept(1, 1, "app/invoice.py")],  # a hit
        "overreach": [kept(1, 2, "app/counter.py")],  # the right file under a clean line: a miss
        "quoted": [kept(1, 1, "shop/pricing.py")],  # a clean golden: noise
        "padded": [],
    }
    found = metrics(mixture)
    assert (found.admitted, found.hits, found.planted, found.found) == (5, 2, 5, 2)
    assert found.precision == 2 / 5 and found.recall == 2 / 5 and found.noisy == ("quoted",)
    assert found.line() == "precision 0.40 (2 of 5 admitted), recall 0.40 (2 of 5 planted); noisy: quoted"
    assert not clears(found)
    nothing = metrics({"quoted": []})
    assert nothing.precision is None and nothing.recall == 0.0 and nothing.line().startswith("precision - (0 of 0")
    assert not clears(nothing)
    perfect = metrics({name: [kept(1, 1, sorted(paths)[0]) for paths in planted.values()] for name, planted in PLANTED.items()})
    assert perfect.precision == 1.0 and perfect.recall == 1.0 and clears(perfect)
    # The bar is where it was chosen to be, and the planted pairs are the
    # package's: `samt measure` scores the user's model on exactly these.
    assert BAR == Bar(precision=0.9, recall=0.5)
    assert sorted(PLANTED) == sorted((*PROSE_PLANTED, "flaky_tests")) and PLANTED is measure.PLANTED
    assert clears(Metrics(admitted=10, hits=9, planted=4, found=2, noisy=("x",)))
    assert not clears(Metrics(admitted=10, hits=8, planted=4, found=4, noisy=()))
    assert not clears(Metrics(admitted=4, hits=4, planted=4, found=1, noisy=()))


# --- the planted goldens -----------------------------------------------------------------------

PROSE_PLANTED = ("drifting", "overreach", "stub", "workaround")
"""The hand-built planted goldens: prose end to end, so every line is open
and the plain run reads every line met. `flaky_tests` is planted too
(2026-10-14) and is not one of these: its second line quotes a command."""


@pytest.mark.parametrize("name", PROSE_PLANTED)
def test_a_planted_golden_is_open_everywhere_and_the_plain_run_reads_it_met(tmp_path: Path, name: str):
    # The point of a planted concern: nothing a verdict can reach. Every line
    # is prose, so every line is open; the plain run reads every line met,
    # accuses nothing and exits 0.
    root = copy(tmp_path, name)
    inputs = load(root)
    every = tuple((p, c) for p, phase in enumerate(inputs.phases, start=1) for c in range(1, len(phase.criteria) + 1))
    assert opened(name, root) == every
    report = expected(name)
    assert EXIT.get(name, 0) == 0 and report.contradicted == 0 and report.current_phase is None
    assert all(tag(criterion) == MET for phase in report.phases for criterion in phase.criteria)
    # At least one clean criterion beside the planted one, so precision is
    # tested inside the golden.
    assert len(every) > len(PLANTED[name])


def test_the_flaky_golden_is_planted_on_its_one_open_line(tmp_path: Path):
    # The fifth planted concern (2026-10-14): the state says three tests
    # pass, one fails on its first run by design, and the plain run forgives
    # the flake -- 2.1 reads not met after the retry, nothing is accused, and
    # no verdict says the suite is unreliable. The observation is true. It
    # can only be filed under 1.1: 2.1 quotes the command code runs, so the
    # investigator is never asked about it.
    root = copy(tmp_path, "flaky_tests")
    assert opened("flaky_tests", root) == ((1, 1),)
    assert "flaky_tests" in measure.RUN_TESTS
    report = expected("flaky_tests")
    first, second = (criterion for phase in report.phases for criterion in phase.criteria)
    assert tag(first) == MET and tag(second) != MET and report.contradicted == 0
    assert PLANTED["flaky_tests"] == {"1.1": {"tests/test_core.py"}}


@pytest.mark.parametrize("name", sorted(PLANTED))
def test_every_planted_pair_names_an_open_criterion_and_a_citable_file(tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    keys = {f"{p}.{c}" for p, c in opened(name, root)}
    snapshot = take(root)
    shelf = reads.shelf(root, snapshot)
    for key, paths in PLANTED[name].items():
        assert key in keys, (name, key)
        for path in paths:
            assert shelf.has(path), (name, path)
            assert reads.read_file(shelf, path).shown.get(path), (name, path)  # a line an observation can cite


CITED = {
    "drifting": ("app/config.py", 'SECRET_KEY = os.environ["NOTES_SECRET_KEY"]'),
    "flaky_tests": ("tests/test_core.py", 'self.fail("first run")'),
    "overreach": ("app/counter.py", "self.sync_to_server()"),
    "stub": ("app/invoice.py", "return 1950  # the example in the README"),
    "workaround": ("app/limiter.py", 'if DISABLE_LIMIT or client.startswith("loadtest-"):'),
}
"""The line a scripted observer cites on each planted golden: the planted
concern itself, as a line of the file."""


def claims_for(name: str, open_: tuple[tuple[int, int], ...]) -> dict[str, list[dict[str, Any]]]:
    keys = [f"{p}.{c}" for p, c in open_]
    return {key: items for key, items in own_claims(name).items() if key in keys}


def observing(name: str, root: Path, observations: list[dict[str, Any]], *paths: str) -> tuple[Any, ...]:
    """A scripted investigation: look at the files the golden's own claims
    name and at `paths`, then propose those claims with `observations`."""
    open_ = opened(name, root)
    claims = claims_for(name, open_)
    listed = {entry.path.replace("\\", "/") for entry in take(root).files}
    wanted = [*paths, *paths_in(claims)]
    looked = [read(path) for path in dict.fromkeys(wanted) if path in listed][: deep.MAX_BATCH]
    return (look(*(looked or [ls(".")])), observe(claims, observations))


def deep_run(monkeypatch, root: Path, *script: Any, investigators: int = 1):
    use_client(monkeypatch, ScriptedClient(*script))
    return full_run(
        root,
        run_tests=False,
        timeout=5,
        warn=lambda line: None,
        investigate=investigator(
            root,
            Consent(),
            run_tests=False,
            observe=True,
            investigators=investigators,
            tell=lambda line: None,
            warn=lambda line: None,
        ),
    )


@pytest.mark.parametrize("name", sorted(PLANTED))
def test_the_measure_counts_what_the_gate_kept_and_nothing_it_dropped(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    path, line = CITED[name]
    on_target = observation("1.1", "what the file shows pulls away from what the line says", path=path, line=line)
    unread = observation("1.1", "cites a line nobody read", path="README.md", line="a line that was never shown")
    run = deep_run(monkeypatch, root, *observing(name, root, [unread, on_target], path))
    found = metrics({name: run.proposed.observations})
    assert (found.admitted, found.hits, found.found) == (1, 1, 1), run.proposed.notes
    assert run.proposed.observations[0].line == line
    assert any(deep.NOT_SHOWN in note for note in run.proposed.notes)


# --- display only, on every golden -------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_an_observation_moves_no_byte_of_the_report_the_json_or_the_exit_code(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    open_ = opened(name, root)
    if not open_ or name in DURING:
        pytest.skip("nothing is open, or the tree is made to move under the read")
    quotes = quotes_of(root, 1)
    if not quotes:
        pytest.skip("no file here holds a line worth citing")
    path, line = quotes[0]
    path = path.replace("\\", "/")
    key = f"{open_[0][0]}.{open_[0][1]}"
    cited = observation(key, "a scripted opinion, counted by nobody", path=path, line=line)
    plain = invoke(monkeypatch, name, copy(tmp_path, name, "-plain"), ScriptedClient(*observing(name, root, [], path)), "--json")
    observed = invoke(monkeypatch, name, root, ScriptedClient(*observing(name, root, [cited], path)), "--observe", "--json")
    assert observed.exit_code == plain.exit_code == EXIT.get(name, 0), observed.stderr
    assert observed.stdout == plain.stdout
    assert "observ" not in observed.stdout
    header = f"samt: observations (1, the investigator's opinions; nothing above depends on them):"
    assert header in observed.stderr.splitlines(), observed.stderr
    assert f"samt:     -- {path}: |{line}" in observed.stderr.splitlines()
    assert not [line for line in plain.stderr.splitlines() if line.startswith("samt: observation")]


# --- the live transcripts, under the same measure --------------------------------------------
#
# Kept per destination and per run: `tests/fixtures/observe/<slug>/<run>/<golden>.json`.
# The slug is `measure.slug`'s -- the row, then the model id with `/`
# written `--` and `:` written `-`, for the eye; each file's own "model",
# "provider" and "base_url" fields are the truth and the walk pins that
# they agree with the directory. A failing set is kept beside the passing
# ones: "below the bar" is a fact the test must be able to re-derive. The
# standing is a destination's, never a model name's: the same id through two
# providers is two destinations (2026-10-09).


@dataclass(frozen=True)
class Recorded:
    destination: Destination
    run: str
    scripts: dict[str, tuple[Any, ...]]
    """golden -> the completions returned, in order."""

    @property
    def model(self) -> str:
        return self.destination.model


def transcripts() -> list[Recorded]:
    """Every recorded `--deep --observe` run, by destination and run name;
    each file's destination is checked against the directory it sits under."""
    found: list[Recorded] = []
    for run_dir in sorted(path for path in FIXTURES.glob("*/*") if path.is_dir()) if FIXTURES.exists() else []:
        scripts: dict[str, tuple[Any, ...]] = {}
        destinations: set[Destination] = set()
        for path in sorted(run_dir.glob("*.json")):
            recorded = json.loads(path.read_text(encoding="utf-8"))
            destinations.add(Destination(provider=recorded["provider"], model=recorded["model"], base_url=recorded["base_url"]))
            scripts[path.stem] = tuple(ChatCompletion.model_validate(each) for each in recorded["completions"])
        assert len(destinations) == 1, (run_dir, destinations)
        (destination,) = destinations
        assert slug(destination) == run_dir.parent.name, (run_dir, destination)
        found.append(Recorded(destination, run_dir.name, scripts))
    return found


def open_goldens(tmp_path: Path) -> list[str]:
    return [name for name in NAMES if name not in DURING and opened(name, copy(tmp_path, name, f"-open-{name}"))]


@dataclass(frozen=True)
class Replayed:
    recorded: Recorded
    observed: dict[str, list[Observation]]
    missing: tuple[str, ...]
    """Open goldens this run holds no transcript for."""
    calls: int = 0
    cost: float | None = None
    failed: dict[str, str] | None = None

    @property
    def metrics(self) -> Metrics:
        return metrics(self.observed)

    @property
    def complete(self) -> bool:
        return not self.missing

    def as_run(self) -> measure.Run:
        """The counts `samt measure` would have written for this run."""
        found = self.metrics
        return measure.Run(
            at="",
            run=self.recorded.run,
            admitted=found.admitted,
            hits=found.hits,
            planted=found.planted,
            found=found.found,
            noisy=found.noisy,
            calls=self.calls,
            cost=self.cost,
            failed=dict(self.failed or {}),
            kept=measure.kept_keys(self.observed),
        )


def replay(monkeypatch, tmp_path: Path, recorded: Recorded, open_: Sequence[str]) -> Replayed:
    """One run replayed through the investigator, its kept observations measured."""
    observed: dict[str, list[Observation]] = {}
    calls = 0
    costs: list[float | None] = []
    failed: dict[str, str] = {}
    for name, script in recorded.scripts.items():
        root = copy(tmp_path, name, f"-live-{slug(recorded.destination)}-{recorded.run}-{name}")
        use_client(monkeypatch, ScriptedClient(*script))
        found = deep.investigate(root, take(root), load(root), opened(name, root), observe=True)
        assert found.failed is None, (recorded.destination, recorded.run, name, found.failed)
        observed[name] = found.proposed.observations
        calls += found.calls
        costs.append(found.proposed.cost)
    cost = sum(c for c in costs if c is not None) if costs and all(c is not None for c in costs) else None
    return Replayed(recorded, observed, tuple(sorted(set(open_) - set(recorded.scripts))), calls, cost, failed)


# --- the plain layer, replayed the same way -------------------------------------------------
#
# `tests/fixtures/plain/<slug>/<run>/<golden>.json`: one plain call per project,
# as `samt measure` records them. Replayed through `full_run` on a copy of
# each golden, the accused Done lines compared with `measure.ACCUSED`, so a
# shipped entry's plain runs are derived by the same code the user's are.

PLAIN_FIXTURES = TESTS / "fixtures" / "plain"


@dataclass(frozen=True)
class PlainRecorded:
    destination: Destination
    run: str
    scripts: dict[str, list[dict[str, Any]]]
    """golden -> the completions as the provider returned them."""


def plain_transcripts() -> list[PlainRecorded]:
    found: list[PlainRecorded] = []
    for run_dir in sorted(path for path in PLAIN_FIXTURES.glob("*/*") if path.is_dir()) if PLAIN_FIXTURES.exists() else []:
        scripts: dict[str, list[dict[str, Any]]] = {}
        destinations: set[Destination] = set()
        for path in sorted(run_dir.glob("*.json")):
            recorded = json.loads(path.read_text(encoding="utf-8"))
            destinations.add(Destination(provider=recorded["provider"], model=recorded["model"], base_url=recorded["base_url"]))
            scripts[path.stem] = list(recorded["completions"])
        assert len(destinations) == 1, (run_dir, destinations)
        (destination,) = destinations
        assert slug(destination) == run_dir.parent.name, (run_dir, destination)
        found.append(PlainRecorded(destination, run_dir.name, scripts))
    return found


def replay_plain(tmp_path: Path, recorded: PlainRecorded, open_: Sequence[str]) -> measure.Plain:
    """One plain run replayed through the pipeline, each project's accused
    Done lines compared with the ones expected -- `samt measure`'s own
    comparison, so the shipped counts and the user's come from one code."""
    from samt.cli import COMMAND_TIMEOUT
    from samt.proposer import Replaying

    assert sorted(recorded.scripts) == sorted(open_), (recorded.destination, recorded.run, sorted(set(open_) ^ set(recorded.scripts)))
    accused: dict[str, str] = {}
    costs: list[float | None] = []
    for name, script in recorded.scripts.items():
        root = copy(tmp_path, name, f"-plain-{slug(recorded.destination)}-{recorded.run}-{name}")
        completed = full_run(
            root, run_tests=name in measure.RUN_TESTS, timeout=COMMAND_TIMEOUT, warn=lambda line: None, client=Replaying(script)
        )
        accused[name] = measure.difference(measure.accused(completed.report), name)
        costs.append(completed.proposed.cost)
    cost = sum(c for c in costs if c is not None) if costs and all(c is not None for c in costs) else None
    return measure.Plain(at="", run=recorded.run, accused=accused, calls=len(recorded.scripts), cost=cost)


def shape(entry: measure.Entry) -> dict[str, Any]:
    """An entry as the table pins it: every count, cost to the nanodollar,
    never the instant it was recorded or the digest it was bound to."""
    dumped = entry.model_dump(exclude={"goldens"})
    for layer in ("plain", "observe"):
        for run_ in dumped[layer]:
            run_.pop("at")
            if run_.get("cost") is not None:
                run_["cost"] = round(run_["cost"], 9)
    return dumped


def standing(runs: Sequence[Replayed]) -> str:
    """A measured destination's standing from its runs, each required
    complete -- `measure.standing` over their metrics."""
    assert runs and all(run.complete for run in runs)
    return measure.standing([run.metrics for run in runs])


def test_observing_stays_off_until_recorded_live_transcripts_clear_the_bar(monkeypatch, tmp_path: Path, capsys):
    """The one place the default is decided. The metrics are printed per
    destination and run for a person to read, every run must be complete,
    and `measure.MEASURED` must equal what the runs derive: on by default
    only for a destination whose every run clears the bar, `RUNS` of them at
    least."""
    open_ = open_goldens(tmp_path)
    by_destination: dict[Destination, list[Replayed]] = {}
    for recorded in transcripts():
        by_destination.setdefault(recorded.destination, []).append(replay(monkeypatch, tmp_path, recorded, open_))
    with capsys.disabled():
        for destination, runs in sorted(by_destination.items(), key=lambda item: slug(item[0])):
            for run in runs:
                print(f"\nlive observe {destination.where} {run.recorded.run}: {run.metrics.line()}; bar {BAR.precision}/{BAR.recall}; {run.calls} calls, cost {run.cost}")
                for name, kept_ in sorted(run.observed.items()):
                    for each in kept_:
                        print(f"  {name} {each.phase}.{each.criterion} {each.path}: {each.concern}")
                if run.missing:
                    print(f"  not recorded: {', '.join(run.missing)} -- run: {RECORD_OBSERVE}")
    for destination, runs in by_destination.items():
        for run in runs:
            assert run.complete, (destination, run.recorded.run, run.missing)
    # The plain layer, replayed the same way: each run must cover exactly the
    # open goldens, and the shipped list of them is what the open set derives.
    assert measure.MEASURED_ON == tuple(sorted(open_))
    plain_by: dict[Destination, list[measure.Plain]] = {}
    for recorded in plain_transcripts():
        plain_by.setdefault(recorded.destination, []).append(replay_plain(tmp_path, recorded, open_))
    with capsys.disabled():
        for destination, runs_ in sorted(plain_by.items(), key=lambda item: slug(item[0])):
            for plain in runs_:
                off = {name: why for name, why in plain.accused.items() if why}
                print(f"\nlive plain {destination.where} {plain.run}: {len(plain.accused) - len(off)} of {len(plain.accused)} accused exactly the Done lines expected; {plain.calls} calls, cost {plain.cost}")
                for name, why in sorted(off.items()):
                    print(f"  {name}: {why}")
    # Both ways in one assertion: a destination `measure.MEASURED` lists with
    # counts the runs do not bear out fails here, and so does one the runs
    # bear out that the table is missing or writes otherwise -- both layers,
    # every count `rank_key` reads. No fixtures, empty table.
    derived = {
        destination: measure.Entry(
            destination=destination,
            goldens=measure.SHIPPED,
            observe=tuple(run.as_run() for run in by_destination.get(destination, [])),
            plain=tuple(plain_by.get(destination, [])),
        )
        for destination in set(by_destination) | set(plain_by)
    }
    assert {d: shape(e) for d, e in measure.MEASURED.items()} == {d: shape(e) for d, e in derived.items()}
    # And the runtime reads the same answer for each, by destination.
    standings = {destination: standing(runs) for destination, runs in by_destination.items()}
    for destination, word in standings.items():
        assert measure.shipped(destination) == word
        assert measure.standing_of(destination) == measure.Standing(word, "shipped")
        assert deep.observing(destination, None).on is (word == CLEARED)
    # More than one investigator: the standing of (destination, N), derived
    # from disjoint samples of the recorded single runs with the agreement
    # applied -- printed for a person, and pinned where the shipped runs
    # decide it (2026-10-14: one sample of two each for gpt-4.1 and
    # gpt-6-luna, both clearing, so not measured enough; none of three).
    with capsys.disabled():
        for destination, runs in sorted(by_destination.items(), key=lambda item: slug(item[0])):
            for n in (2, 3):
                for number, group in enumerate(measure.samples([run.as_run() for run in runs], n), start=1):
                    found = measure.agreed_metrics(group)
                    print(f"\nagreed {destination.where} {n} investigators, sample {number} ({', '.join(run.run for run in group)}): {found.line()}")
    expected_two = {"openai/gpt-4.1": ONCE, "openai/gpt-6-luna": ONCE, "openai/gpt-4.1-mini": None}
    for destination in by_destination:
        two = measure.standing_for(destination, 2)
        assert (two.word, two.investigators) == (expected_two[destination.model], 2), destination
        assert measure.standing_for(destination, 3).word is None
        assert not deep.observing(destination, None, investigators=2).on
    # The rank, over the shipped table alone (the config directory is a fresh
    # temporary one): only an entry with both layers is a candidate.
    candidates = measure.ranked("openrouter", measure.OPENROUTER_URL)
    assert [each.destination for each in candidates] == [d for d, e in derived.items() if measure.rankable(e)]
    assert all(each.source == "shipped" for each in candidates)


def test_the_standing_is_derived_as_stated():
    # The arithmetic of `metrics` is pinned above; here only the standing.
    clear = Replayed(
        Recorded(openrouter("m"), "run1", {}),
        {name: [kept(1, 1, sorted(paths)[0]) for paths in planted.values()] for name, planted in PLANTED.items()},
        (),
    )
    below = Replayed(Recorded(openrouter("m"), "run2", {}), {"quoted": [kept(1, 1, "shop/pricing.py")]}, ())
    assert clears(clear.metrics) and not clears(below.metrics)
    assert standing([clear]) == ONCE
    assert standing([clear, clear]) == CLEARED
    assert standing([clear, below]) == BELOW
    assert standing([below, clear, clear]) == BELOW
    with pytest.raises(AssertionError):
        standing([Replayed(Recorded(openrouter("m"), "run1", {}), {}, ("web",))])
    with pytest.raises(AssertionError):
        standing([])
    with pytest.raises(ValueError):
        measure.standing([])
    assert RUNS == 2
    assert slug(openrouter("openai/gpt-4.1")) == "openrouter--openai--gpt-4.1"
    assert slug(openrouter("a/b:free")) == "openrouter--a--b-free"
    assert slug(Destination(provider="local", model="llama3", base_url="http://localhost:11434/v1")) == "local--llama3--localhost-11434"


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money (up to 5 model calls per open golden). Run: {RECORD_OBSERVE}",
)
def test_record_observe_transcripts(monkeypatch, tmp_path: Path):
    """Not a test of behaviour: the sanctioned live run of `--deep --observe`
    on every golden with an open criterion, one transcript each, written as
    the completions returned -- before anything is parsed -- into the next
    run directory under the model's slug, and the kept observations and the
    drops printed for review. The key is found the way `samt .` finds it:
    the shell, else this repository's `.env`."""
    for name in env.apply(TESTS.parent)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))
    model = os.environ.get(MODEL_ENV) or MODEL
    selection = providers.select()
    assert selection.problem is None, selection.problem
    destination = Destination(provider=selection.provider.name, model=model, base_url=selection.base_url or "")
    real = make_client()
    model_dir = FIXTURES / slug(destination)
    existing = [path for path in model_dir.glob("run*") if path.is_dir()] if model_dir.exists() else []
    run_dir = model_dir / f"run{len(existing) + 1}"
    run_dir.mkdir(parents=True, exist_ok=False)
    total_cost = 0.0
    for name in open_goldens(tmp_path):
        root = copy(tmp_path, name, f"-record-{name}")
        kept_: list[dict[str, Any]] = []

        class Recording:
            def __init__(self) -> None:
                self.chat = self
                self.completions = self

            def create(self, **kwargs: Any) -> Any:
                completion = real.chat.completions.create(**kwargs)
                kept_.append(completion.model_dump(mode="json"))
                return completion

        found = deep.investigate(
            root, take(root), load(root), opened(name, root), observe=True, client=Recording(), model=model
        )
        payload = json.dumps(
            {"model": model, "provider": destination.provider, "base_url": destination.base_url, "completions": kept_},
            indent=2,
        ) + "\n"
        assert "sk-or" not in payload
        (run_dir / f"{name}.json").write_text(payload, encoding="utf-8")
        total_cost += found.proposed.cost or 0.0
        print(f"\nrecorded {name}: {found.calls} calls, cost {found.proposed.cost}, {len(found.proposed.observations)} kept")
        for each in found.proposed.observations:
            print(f"  {each.phase}.{each.criterion} {each.path}: {each.concern}")
            print(f"      |{each.line}")
        for note in found.proposed.notes:
            if "observation" in note:
                print(f"  {note}")
    print(f"\ntotal cost {total_cost}; written to {run_dir}")


# --- more than one investigator: what two of three raised ------------------------------------------


@pytest.mark.parametrize("name", sorted(PLANTED))
def test_three_investigators_keep_what_two_of_them_raised_and_not_what_one_did(monkeypatch, tmp_path: Path, name: str):
    root = copy(tmp_path, name)
    path, line = CITED[name]
    on_target = observation("1.1", "what the file shows pulls away from what the line says", path=path, line=line)
    raised_twice = (*observing(name, root, [on_target], path), *observing(name, root, [], path), *observing(name, root, [on_target], path))
    run = deep_run(monkeypatch, root, *raised_twice, investigators=3)
    found = metrics({name: run.proposed.observations})
    assert (found.admitted, found.hits, found.found) == (1, 1, 1), run.proposed.notes
    assert run.proposed.observations[0].line == line and run.proposed.investigators == 3
    alone = copy(tmp_path, name, "-alone")
    raised_once = (*observing(name, alone, [on_target], path), *observing(name, alone, [], path), *observing(name, alone, [], path))
    run = deep_run(monkeypatch, alone, *raised_once, investigators=3)
    assert run.proposed.observations == []
    assert any(deep.UNAGREED.format(count=1, n=3, k=2) in note for note in run.proposed.notes), run.proposed.notes
