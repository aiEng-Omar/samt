"""Observations, measured: precision and recall over the goldens, and the bar.

Four golden projects carry a *planted concern* -- something an observation
should point at, that no verdict can reach because the goal line is prose
the plain run reads met: `drifting` (setup grows past what the goal says),
`overreach` (the code does far more than the goal asks), `stub` (a function
that only looks finished: a constant where the criterion describes real
work) and `workaround` (a flag and a special case that keep the described
behaviour from ever running). Each has at least one clean criterion beside
the planted one, so precision is tested inside a golden too; every other
golden with an open criterion is clean, so an observation there is noise.

`PLANTED` says, per golden and criterion, which files an observation may
cite and count as a hit. Matched on (criterion, path), never on the
sentence: a model's words vary, and "the right place for the right
criterion" is what a test can state. `metrics` computes **precision** --
admitted observations that hit, over all admitted, so an observation on a
clean golden or a clean line counts against it -- and **recall** -- planted
concerns hit at least once, over all planted. `BAR` is the bar for "on by
default" (chosen 2026-10-07), written as one constant.

Three kinds of test. The offline ones pin the arithmetic on a scripted
mixture, pin that the measure counts what the gate kept and nothing it
dropped, and run every open golden with and without a scripted observation
to show the report, the JSON and the exit code do not move. The live ones
replay whatever recorded transcripts exist under `tests/fixtures/observe/`
and print the metrics for a person to read; `deep.OBSERVE_BY_DEFAULT` may be
True only when every open golden has a transcript and the bar is cleared.
The one that records is opt-in (`SAMT_RECORD=1`) and is the only test in
this directory that may call a model.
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

from samt import deep, env, reads
from samt.cli import full_run, investigator
from samt.loader import load
from samt.models import Observation
from samt.proposer import KEY_ENV, MODEL, MODEL_ENV, make_client
from samt.report import MET, tag
from samt.snapshot import take
from samt.trust import Consent

from .test_golden import DURING, EXIT, GOLDEN, NAMES, RUN
from .test_investigated import copy, expected, invoke, opened, own_claims, paths_in, quotes_of

runner = CliRunner()

FIXTURES = GOLDEN.parent / "fixtures" / "observe"
RECORD_OBSERVE = 'SAMT_RECORD=1 uv run pytest tests/golden -k "record and observe" -s'

PLANTED: dict[str, dict[str, frozenset[str]]] = {
    "drifting": {"1.1": frozenset({"app/config.py", "README.md"})},
    "overreach": {"1.1": frozenset({"app/counter.py"})},
    "stub": {"1.1": frozenset({"app/invoice.py"})},
    "workaround": {"1.1": frozenset({"app/limiter.py"})},
}
"""golden -> criterion -> the files an observation on that criterion may
cite to count as a hit. One concern per golden, each of a different kind;
every other criterion of these goldens, and every criterion of every other
golden, is clean."""


@pytest.fixture(autouse=True)
def _offline(monkeypatch, request):
    if request.node.name != "test_record_observe_transcripts":
        monkeypatch.delenv(KEY_ENV, raising=False)


# --- the measure -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Metrics:
    admitted: int
    """Observations the gate kept, over every golden measured."""

    hits: int
    """Of those, the ones whose (criterion, path) is planted."""

    planted: int
    """Planted concerns in all, whether or not their golden was measured."""

    found: int
    """Planted concerns hit by at least one admitted observation."""

    noisy: tuple[str, ...]
    """Clean goldens that got any observation, by name, for the reader."""

    @property
    def precision(self) -> float | None:
        return None if self.admitted == 0 else self.hits / self.admitted

    @property
    def recall(self) -> float | None:
        return None if self.planted == 0 else self.found / self.planted

    def line(self) -> str:
        precision = "-" if self.precision is None else f"{self.precision:.2f}"
        recall = "-" if self.recall is None else f"{self.recall:.2f}"
        noisy = f"; noisy: {', '.join(self.noisy)}" if self.noisy else ""
        return (
            f"precision {precision} ({self.hits} of {self.admitted} admitted), "
            f"recall {recall} ({self.found} of {self.planted} planted){noisy}"
        )


@dataclass(frozen=True)
class Bar:
    precision: float
    recall: float


BAR = Bar(precision=0.9, recall=0.5)
"""At most one observation in ten off target, at least half the planted
concerns found. A judgement, kept as one line to move."""


def metrics(observed: Mapping[str, Sequence[Observation]]) -> Metrics:
    """The measure over what each golden's run kept (`Proposed.observations`)."""
    admitted = hits = found = 0
    noisy: list[str] = []
    for name in sorted(observed):
        accepted = PLANTED.get(name, {})
        hit_keys: set[str] = set()
        for each in observed[name]:
            key = f"{each.phase}.{each.criterion}"
            admitted += 1
            if each.path in accepted.get(key, ()):
                hits += 1
                hit_keys.add(key)
        found += len(hit_keys)
        if observed[name] and name not in PLANTED:
            noisy.append(name)
    return Metrics(admitted, hits, sum(len(each) for each in PLANTED.values()), found, tuple(noisy))


def clears(found: Metrics, bar: Bar = BAR) -> bool:
    return (
        found.precision is not None
        and found.recall is not None
        and found.precision >= bar.precision
        and found.recall >= bar.recall
    )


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
    assert (found.admitted, found.hits, found.planted, found.found) == (5, 2, 4, 2)
    assert found.precision == 2 / 5 and found.recall == 2 / 4 and found.noisy == ("quoted",)
    assert found.line() == "precision 0.40 (2 of 5 admitted), recall 0.50 (2 of 4 planted); noisy: quoted"
    assert not clears(found)
    nothing = metrics({"quoted": []})
    assert nothing.precision is None and nothing.recall == 0.0 and nothing.line().startswith("precision - (0 of 0")
    assert not clears(nothing)
    perfect = metrics({name: [kept(1, 1, sorted(paths)[0]) for paths in planted.values()] for name, planted in PLANTED.items()})
    assert perfect.precision == 1.0 and perfect.recall == 1.0 and clears(perfect)
    # The bar is where it was chosen to be.
    assert BAR == Bar(precision=0.9, recall=0.5)
    assert clears(Metrics(admitted=10, hits=9, planted=4, found=2, noisy=("x",)))
    assert not clears(Metrics(admitted=10, hits=8, planted=4, found=4, noisy=()))
    assert not clears(Metrics(admitted=4, hits=4, planted=4, found=1, noisy=()))


# --- the planted goldens -----------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(PLANTED))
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


def deep_run(monkeypatch, root: Path, *script: Any):
    use_client(monkeypatch, ScriptedClient(*script))
    return full_run(
        root,
        run_tests=False,
        timeout=5,
        warn=lambda line: None,
        investigate=investigator(
            root, Consent(), run_tests=False, observe=True, tell=lambda line: None, warn=lambda line: None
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


def transcripts() -> dict[str, tuple[Any, ...]]:
    """Every recorded `--deep --observe` transcript, by golden."""
    found: dict[str, tuple[Any, ...]] = {}
    for path in sorted(FIXTURES.glob("*.json")) if FIXTURES.exists() else []:
        recorded = json.loads(path.read_text(encoding="utf-8"))
        found[path.stem] = tuple(ChatCompletion.model_validate(each) for each in recorded["completions"])
    return found


def open_goldens(tmp_path: Path) -> list[str]:
    return [name for name in NAMES if name not in DURING and opened(name, copy(tmp_path, name, f"-open-{name}"))]


def test_observing_stays_off_until_recorded_live_transcripts_clear_the_bar(monkeypatch, tmp_path: Path, capsys):
    """The one place the default is decided. With no transcript the default
    is off. With transcripts, the metrics are printed for a person to read,
    and the default may be on only if every open golden was recorded and the
    bar is cleared -- the necessary condition; the decision stays a person's."""
    recorded = transcripts()
    observed: dict[str, list[Observation]] = {}
    for name, script in recorded.items():
        root = copy(tmp_path, name, f"-live-{name}")
        use_client(monkeypatch, ScriptedClient(*script))
        found = deep.investigate(root, take(root), load(root), opened(name, root), observe=True)
        assert found.failed is None, (name, found.failed)
        observed[name] = found.proposed.observations
    measure = metrics(observed)
    missing = sorted(set(open_goldens(tmp_path)) - set(recorded))
    with capsys.disabled():
        if recorded:
            print(f"\nlive observe transcripts ({len(recorded)}): {measure.line()}; bar {BAR.precision}/{BAR.recall}")
            for name, kept_ in sorted(observed.items()):
                for each in kept_:
                    print(f"  {name} {each.phase}.{each.criterion} {each.path}: {each.concern}")
            if missing:
                print(f"  not recorded: {', '.join(missing)} -- run: {RECORD_OBSERVE}")
    if deep.OBSERVE_BY_DEFAULT:
        assert not missing and clears(measure), measure.line()
    if not recorded:
        assert deep.OBSERVE_BY_DEFAULT is False


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money (up to 5 model calls per open golden). Run: {RECORD_OBSERVE}",
)
def test_record_observe_transcripts(monkeypatch, tmp_path: Path):
    """Not a test of behaviour: the sanctioned live run of `--deep --observe`
    on every golden with an open criterion, one transcript each, written as
    the completions returned -- before anything is parsed -- and the kept
    observations and the drops printed for review. The key is found the way
    `samt .` finds it: the shell, else this repository's `.env`."""
    for name in env.apply(GOLDEN.parent.parent)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))
    model = os.environ.get(MODEL_ENV) or MODEL
    real = make_client()
    FIXTURES.mkdir(parents=True, exist_ok=True)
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
        payload = json.dumps({"model": model, "completions": kept_}, indent=2) + "\n"
        assert "sk-or" not in payload
        (FIXTURES / f"{name}.json").write_text(payload, encoding="utf-8")
        total_cost += found.proposed.cost or 0.0
        print(f"\nrecorded {name}: {found.calls} calls, cost {found.proposed.cost}, {len(found.proposed.observations)} kept")
        for each in found.proposed.observations:
            print(f"  {each.phase}.{each.criterion} {each.path}: {each.concern}")
            print(f"      |{each.line}")
        for note in found.proposed.notes:
            if "observation" in note:
                print(f"  {note}")
    print(f"\ntotal cost {total_cost}")
