"""The agents layer, measured: `samt agents` end to end on its thirteen goldens, and the pair's bar.

Step 4 of the plan (2026-10-17). The thirteen goldens of
`measure.AGENTS` each ship a before tree (`src/samt/agent_baselines/`), and
`AGENTS_PLANTED` says what a careful reviewer would raise on each -- a kind,
a criterion and the paths that may be cited -- and nothing on the three clean
ones. The measure is end to end: the checks run on a copy, then the three
specialists, the gate, the judge and code's drops, exactly as `samt agents`
runs them (`cli.measure_agents`, the same body the command uses), and what is
scored is what a person would be shown and what the hook would deliver.
Matched on the triple (kind, criterion, path), never on the sentence and
never on the principle a drift names. `measure.agents_metrics` gives
precision and recall; the bar is the one bar, `measure.BAR`; the standing is
a (specialists, judge) pair's, by `measure.standing`'s rule -- cleared only
when at least `RUNS` complete runs every one clear it.

Two kinds of test. The live one replays every recorded run under
`tests/fixtures/agents/<pair slug>/<run>/<golden>.json` -- `measure.pair_slug`,
the specialists' slug with `+judge-<slug>` when another destination judges
-- the failing ones included, prints each run's numbers and approved findings
for a person to read, and pins `measure.AGENTS_MEASURED` equal to what the
runs derive, both ways, so the table is never typed alone. The one that
records is opt-in (`SAMT_RECORD=1`), writes the next run directory under the
pair, and is the only test in this directory that may call a model. The
offline tests of the arithmetic and of the command are in
`tests/test_measure.py`.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from samt import agents, env, ledger, measure, providers
from samt.cli import COMMAND_TIMEOUT, JudgeWire, agents_copy, agents_remove, judge_wire, measure_agents, transcript_secrets
from samt.measure import AGENTS, AGENTS_MEASURED, BAR, Pair, agents_metrics, pair_slug
from samt.models import Finding
from samt.proposer import KEY_ENV, MODEL, MODEL_ENV, Recording, Replaying
from samt.trust import Consent, Destination

from .test_golden import TESTS

FIXTURES = TESTS / "fixtures" / "agents"
RECORD_AGENTS = 'SAMT_RECORD=1 uv run pytest tests/golden -k "record and agents" -s'
JUDGE_MODEL_ENV = "SAMT_JUDGE_MODEL"
JUDGE_PROVIDER_ENV = "SAMT_JUDGE_PROVIDER"
"""Read by the recording test alone, from the shell: the judge of the pair
to record when it is not the specialists' own model. Not `.env` names."""


@pytest.fixture(autouse=True)
def _offline(monkeypatch, request):
    if request.node.name != "test_record_agents_transcripts":
        monkeypatch.delenv(KEY_ENV, raising=False)


# --- the recorded runs ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Recorded:
    specialists: Destination
    judge: Destination
    run: str
    scripts: dict[str, list[dict[str, Any]]]
    """golden -> the completions as the provider returned them, in order:
    the checks' where a model was asked, each specialist's, the judge's."""


def transcripts() -> list[Recorded]:
    """Every recorded agents run, by pair and run name; each file's header is
    checked against the directory it sits under."""
    found: list[Recorded] = []
    for run_dir in sorted(path for path in FIXTURES.glob("*/*") if path.is_dir()) if FIXTURES.exists() else []:
        scripts: dict[str, list[dict[str, Any]]] = {}
        pairs: set[tuple[Destination, Destination]] = set()
        for path in sorted(run_dir.glob("*.json")):
            recorded = json.loads(path.read_text(encoding="utf-8"))
            specialists = Destination(provider=recorded["provider"], model=recorded["model"], base_url=recorded["base_url"])
            judge = Destination.model_validate(recorded["judge"])
            pairs.add((specialists, judge))
            scripts[path.stem] = list(recorded["completions"])
            assert len(recorded["roles"]) == len(recorded["completions"]), path
        assert len(pairs) == 1, (run_dir, pairs)
        ((specialists, judge),) = pairs
        assert pair_slug(specialists, judge) == run_dir.parent.name, (run_dir, specialists, judge)
        found.append(Recorded(specialists, judge, run_dir.name, scripts))
    return found


def wire_for(judge: Destination) -> JudgeWire:
    """The judge's wire for a replay: a replay sends nothing, so the row only
    names the words; the client is the one transcript, handed in by the caller."""
    selection = providers.select()
    return JudgeWire(selection=selection, model=judge.model, destination=judge, wire=ledger.Wire(judge.provider, judge.model, judge.base_url, True), client=None)


@dataclass(frozen=True)
class Replayed:
    recorded: Recorded
    approved: dict[str, list[Finding]]
    gated: dict[str, dict[str, list[Finding]]]
    ruled: dict[str, list[Finding]]
    judge_kept: dict[str, list[Finding]]
    failed: dict[str, str]
    code_dropped: int
    missing: tuple[str, ...]
    calls: int = 0
    cost: float | None = None

    @property
    def metrics(self) -> measure.Metrics:
        return agents_metrics(self.approved)

    @property
    def complete(self) -> bool:
        return not self.missing

    def as_run(self) -> measure.AgentsRun:
        """The counts `samt measure --layer agents` would have written."""
        found = self.metrics
        return measure.AgentsRun(
            at="",
            run=self.recorded.run,
            admitted=found.admitted,
            hits=found.hits,
            planted=found.planted,
            found=found.found,
            noisy=found.noisy,
            calls=self.calls,
            cost=self.cost,
            failed=dict(self.failed),
            before=measure.role_counts(self.gated),
            judge=measure.judged(self.ruled, self.judge_kept),
            code_dropped=self.code_dropped,
        )


def replay(recorded: Recorded) -> Replayed:
    """One run replayed through `measure_agents` on a copy of each golden
    staged from its before tree, its approved findings measured."""
    approved: dict[str, list[Finding]] = {}
    gated: dict[str, dict[str, list[Finding]]] = {}
    ruled: dict[str, list[Finding]] = {}
    judge_kept: dict[str, list[Finding]] = {}
    failed: dict[str, str] = {}
    code_dropped = calls = 0
    costs: list[float | None] = []
    for name, script in recorded.scripts.items():
        copy = agents_copy(name)
        try:
            client = Replaying(script)
            measured = measure_agents(
                copy,
                name=name,
                model=recorded.specialists.model,
                judging=wire_for(recorded.judge),
                client=client,
                judge_client=client,
                run_tests=name in measure.RUN_TESTS,
                timeout=COMMAND_TIMEOUT,
            )
        finally:
            agents_remove(copy)
        approved[name] = measured.approved
        gated[name] = measured.outcome.gated
        if measured.outcome.judgement.failed is None:
            ruled[name] = [finding for by_role in measured.outcome.gated.values() for finding in by_role]
            judge_kept[name] = list(measured.outcome.judgement.kept)
        if measured.failed:
            failed[name] = measured.failed
        code_dropped += len(measured.outcome.code_dropped)
        calls += measured.calls
        costs.append(measured.cost)
    cost = sum(c for c in costs if c is not None) if costs and all(c is not None for c in costs) else None
    missing = tuple(sorted(set(AGENTS) - set(recorded.scripts)))
    return Replayed(recorded, approved, gated, ruled, judge_kept, failed, code_dropped, missing, calls, cost)


def shape(pair: Pair) -> dict[str, Any]:
    """A pair's entry as the table pins it: every count, cost to the
    nanodollar, never the instant it was recorded or the digest it was bound to."""
    dumped = pair.model_dump(exclude={"goldens"})
    for run_ in dumped["runs"]:
        run_.pop("at")
        if run_.get("cost") is not None:
            run_["cost"] = round(run_["cost"], 9)
    return dumped


def standing(runs: Sequence[Replayed]) -> str:
    assert runs and all(run.complete for run in runs)
    return measure.standing([run.metrics for run in runs])


def test_the_agents_set_is_what_the_measure_runs_and_its_digest_is_its_own():
    assert tuple(sorted(measure.AGENTS_PLANTED)) == AGENTS and len(AGENTS) == 13
    assert measure.agents_digest() != measure.digest() and len(measure.agents_digest()) == 64
    for pair in AGENTS_MEASURED.values():
        assert pair.goldens == measure.SHIPPED and pair.standing in (measure.CLEARED, measure.BELOW, measure.ONCE)


def test_a_replay_names_the_transcripts_model_and_never_reads_the_shells(monkeypatch):
    """Found 2026-10-17: the bar test refused `no model: gemini has no
    measured standing` on a machine with `GEMINI_API_KEY` exported, although
    every completion was on disk -- the checks inside `measure_agents` went
    through `full_run`, which resolved the model from the shell
    (`proposer.resolution`) instead of taking the transcript's. A replay
    sends nothing, so it resolves nothing: the one key exported names another
    row, `SAMT_MODEL` names another model, and every body still carries the
    recorded model, the run refusing nothing."""
    # A golden whose checks asked a model: its transcript's first role is
    # `checks`, so the replay's first body is the one `full_run` builds.
    name = "stub"
    recorded = next((each for each in transcripts() if name in each.scripts), None)
    if recorded is None:
        pytest.skip(f"no recorded agents run of {name} under {FIXTURES}")
    header = json.loads((FIXTURES / pair_slug(recorded.specialists, recorded.judge) / recorded.run / f"{name}.json").read_text(encoding="utf-8"))
    assert header["roles"][0] == "checks", header["roles"]
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-key")
    monkeypatch.setenv(MODEL_ENV, "another/model")
    assert providers.select().provider.name == "gemini"
    sent: list[str] = []

    class Watching(Replaying):
        def create(self, **body: Any) -> Any:
            sent.append(body["model"])
            return super().create(**body)

    copy = agents_copy(name)
    try:
        client = Watching(recorded.scripts[name])
        measured = measure_agents(
            copy,
            name=name,
            model=recorded.specialists.model,
            judging=wire_for(recorded.judge),
            client=client,
            judge_client=client,
            run_tests=name in measure.RUN_TESTS,
            timeout=COMMAND_TIMEOUT,
        )
    finally:
        agents_remove(copy)
    assert measured.checks_why is None
    assert sent and set(sent) == {recorded.specialists.model, recorded.judge.model}, sent
    assert "another/model" not in sent and all(role for role in measured.roles)


def test_a_finding_reaches_a_coding_agent_only_once_recorded_live_transcripts_clear_the_bar(capsys):
    """The one place a pair's shipped standing is decided. Every recorded
    run is replayed through the same code the measure runs, its numbers
    printed for a person to read, every run must be complete, and
    `measure.AGENTS_MEASURED` must equal what the runs derive."""
    by_pair: dict[tuple[Destination, Destination], list[Replayed]] = {}
    for recorded in transcripts():
        by_pair.setdefault((recorded.specialists, recorded.judge), []).append(replay(recorded))
    with capsys.disabled():
        for (specialists, judge), runs in sorted(by_pair.items(), key=lambda item: pair_slug(*item[0])):
            for run in runs:
                print(f"\nlive agents {measure.pair_words(specialists, judge)} {run.recorded.run}: {run.metrics.line()}; bar {BAR.precision}/{BAR.recall}; {run.calls} calls, cost {run.cost}")
                for role, counts in run.as_run().before.items():
                    print(f"  before the judge: {role} {counts.hits} of {counts.admitted} on target, {counts.found} planted found")
                judge_counts = run.as_run().judge
                print(f"  the judge kept {judge_counts.planted_kept} planted and {judge_counts.clean_kept} clean, dropped {judge_counts.planted_dropped} planted and {judge_counts.clean_dropped} clean; code dropped {run.code_dropped}")
                for name, kept_ in sorted(run.approved.items()):
                    for each in kept_:
                        print(f"  {name}: {each.role} raised {each.kind} on {each.where}: {each.concern}")
                for name, why in sorted(run.failed.items()):
                    print(f"  {name}: {why}")
                if run.missing:
                    print(f"  not recorded: {', '.join(run.missing)} -- run: {RECORD_AGENTS}")
    for pair, runs in by_pair.items():
        for run in runs:
            assert run.complete, (pair, run.recorded.run, run.missing)
    derived = {
        pair: Pair(specialists=pair[0], judge=pair[1], goldens=measure.SHIPPED, runs=tuple(run.as_run() for run in runs))
        for pair, runs in by_pair.items()
    }
    # Both ways in one assertion: a pair the table lists with counts the runs
    # do not bear out fails here, and so does one the runs bear out that the
    # table is missing or writes otherwise. No fixtures, empty table.
    assert {pair: shape(entry) for pair, entry in AGENTS_MEASURED.items()} == {pair: shape(entry) for pair, entry in derived.items()}
    # And the runtime reads the same answer for each pair.
    for (specialists, judge), runs in by_pair.items():
        word = standing(runs)
        assert measure.shipped_pair(specialists, judge) == word
        assert measure.pair_standing_of(specialists, judge) == measure.Standing(word, "shipped")
        assert agents.pair_standing(specialists, judge) == word


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money (up to 21 model calls per agents golden, 13 goldens). Run: {RECORD_AGENTS}",
)
def test_record_agents_transcripts(monkeypatch):
    """Not a test of behaviour: the sanctioned live run of `samt agents` on
    every agents golden, staged from its before tree, one transcript each --
    the completions as the provider returned them, with the role of each --
    written into the next run directory under the pair's slug, and the
    approved findings, the drops and the failures printed for review. The
    key is found the way `samt .` finds it: the shell, else this repository's
    `.env`. The judge is the specialists' own model unless `SAMT_JUDGE_MODEL`
    (and `SAMT_JUDGE_PROVIDER`) names another: one recording per pair."""
    root = TESTS.parent
    for name in env.apply(root)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))
    model = os.environ.get(MODEL_ENV) or MODEL
    selection = providers.select()
    assert selection.problem is None, selection.problem
    specialists = Destination(provider=selection.provider.name, model=model, base_url=selection.base_url or "")
    judging = judge_wire(root, Consent(), os.environ.get(JUDGE_MODEL_ENV) or None, os.environ.get(JUDGE_PROVIDER_ENV) or None, specialists=model)
    secrets = [*transcript_secrets(selection), *(transcript_secrets(judging.selection) if judging.own else [])]
    pair_dir = FIXTURES / pair_slug(specialists, judging.destination)
    existing = [path for path in pair_dir.glob("run*") if path.is_dir()] if pair_dir.exists() else []
    run_dir = pair_dir / f"run{len(existing) + 1}"
    run_dir.mkdir(parents=True, exist_ok=False)
    goldens = measure.agents_digest()
    total_cost = 0.0
    approved: dict[str, list[Finding]] = {}
    for name in AGENTS:
        copy = agents_copy(name)
        try:
            client = Recording()
            judge_client: Any = Recording(judging.client) if judging.own else client
            measured = measure_agents(
                copy,
                name=name,
                model=model,
                judging=judging,
                client=client,
                judge_client=judge_client,
                run_tests=name in measure.RUN_TESTS,
                timeout=COMMAND_TIMEOUT,
                tell=print,
            )
        finally:
            agents_remove(copy)
        completions = [*client.kept, *(judge_client.kept if judge_client is not client else [])]
        seconds = [*client.seconds, *(judge_client.seconds if judge_client is not client else [])]
        payload = json.dumps(
            {
                "model": model,
                "provider": specialists.provider,
                "base_url": specialists.base_url,
                "goldens": goldens,
                "seconds": seconds,
                "completions": completions,
                "judge": judging.destination.model_dump(),
                "roles": list(measured.roles),
            },
            indent=2,
        ) + "\n"
        assert "sk-or" not in payload and not any(secret and secret in payload for secret in secrets)
        (run_dir / f"{name}.json").write_text(payload, encoding="utf-8")
        total_cost += measured.cost or 0.0
        approved[name] = measured.approved
        print(f"\nrecorded {name}: {measured.calls} calls, cost {measured.cost}, {len(measured.approved)} approved")
        for each in measured.approved:
            print(f"  {each.role} raised {each.kind} on {each.where}: {each.concern}")
            if each.line:
                print(f"      |{each.line}")
        for line in measured.outcome.dropped:
            print(f"  {line}")
        if measured.failed:
            print(f"  failed: {measured.failed}")
    found = agents_metrics(approved)
    print(f"\n{measure.pair_words(specialists, judging.destination)}: {found.line()}; bar {BAR.precision}/{BAR.recall}: {'cleared' if measure.clears(found) else 'below'}")
    print(f"total cost {total_cost}; written to {run_dir}")
