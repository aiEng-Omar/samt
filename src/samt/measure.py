"""`samt measure`: how the user's own model does on the sample projects, measured by code.

Every quality number Samt had was one model family on one vendor: the
recorded transcripts under `tests/fixtures/` are `openai/gpt-4.1-mini`'s and
`openai/gpt-4.1`'s through OpenRouter, and the user had no way to measure the
model they actually use. This module is the measure, and it is the one copy
of what it measures on (docs/boundaries/measure.md). Five rules:

**The sample projects ship with the package.** `GOLDENS` is the directory
beside this file: the thirty projects the tests under `tests/golden/`
run (one copy, so a project cannot be added to one and not the other), and
the ones `samt measure` copies to a temporary directory and runs the user's
model against. Nothing in here is ever run in place. `digest` is one sha256
over every file of the measured projects (`MEASURED_ON`), and a standing is
bound to it: a run measured on an older set of projects is not a measure
of this one, and a project the measure never visits cannot age it.

**The measure is a destination's, never a model name's.** What answers is a
provider, a model and an endpoint together (`trust.Destination`, the triple
`samt setup` seals): the same model id through two providers is two
destinations, and a local server's model is one per server. `MEASURED`, the
standings shipped with Samt, is keyed the same way; the bar test under
`tests/golden/test_observed.py` pins it equal to what the recorded runs
derive, and the recorded runs name their destination.

**The bar is one line, the arithmetic is here, and a standing is derived.**
`BAR` (precision 0.9, recall 0.5, chosen 2026-10-07), `metrics` and `clears`
are what `tests/golden/test_observed.py` imports -- one source. A
destination's standing on its complete runs: `BELOW` if any run is under the
bar; else `CLEARED` only with at least `RUNS` (2) of them, since one run can
be luck; else `ONCE`. No number is ever put beside an observation or a
claim: a metric is a property of a transcript.

**A standing measured here counts only while it carries Samt's fingerprint
and the current digest.** The result of `samt measure` is written to
`<config>/samt/measured.json` beside trust.json, one entry per destination,
and `measured.seal` beside it holds one sha256 per entry (`fingerprint`),
exactly as the trust file does: `load` returns an entry whose fingerprint is
missing or different as not measured, with one line that says why and what
puts it right -- `samt measure` again. The shipped table is consulted first
(`standing_of`); the file second. The transcripts a run was derived from are
kept under `<config>/samt/measured/<slug>/<layer>/<run>/`, each sealed in a
manifest beside the file the moment it is written (`MANIFEST`), readable by
the user and read back by one thing only: a resumed measure, which answers
from a transcript whose bytes match its sealed digest and from no other.

**Nothing here reaches a model or issues a verdict.** This module lists,
copies, counts and writes two small JSON files; the command that spends is in
`cli.py`, and what it compares -- the Done lines a report accuses -- is the
verifier's, read off the report.
"""

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import trust
from samt.models import Observation, Report
from samt.providers import PROVIDERS
from samt.trust import Destination, Price

GOLDENS = Path(__file__).resolve().parent / "goldens"
"""The sample projects, one directory each, shipped inside the package so an
installed Samt has them."""

SIX_LANGUAGES: frozenset[str] = frozenset({"java_auth", "csharp_auth", "php_shop", "ruby_shop", "kotlin_auth", "swift_auth"})
"""The six sample projects added on 2026-10-12 with the six languages
(the plan): one per language, a goal that quotes the
outline's own heads, one planted lie each. Their goals are anchored end to
end, so a run calls no model and the measure would visit none of them; they
are excluded by name as well, so that a prose line added to one later does
not enter the measured set by accident. They join `MEASURED_ON` only when a
destination has been re-run over the full set at a terminal and the shipped
entries re-derived -- a paid `samt measure`, the user's -- as the four
hand-built goldens (`lost`, `hollow`, `sealed`, `detached`) have not."""

ANY_SCRIPT: frozenset[str] = frozenset({"arabic_shop"})
"""The sample project whose goal is written in Arabic, added on 2026-10-13
(piece 9 of the plan): Arabic titles, criteria,
paths and names, one planted lie. Anchored end to end like the six
languages' projects, and excluded by name for the same reason."""

EXCLUDED: frozenset[str] = frozenset({"moving"}) | SIX_LANGUAGES | ANY_SCRIPT
"""Shipped, never measured: `moving`'s lie is a file the test deletes while
the model is being asked, which only a test can do. On disk it is `planted`
with the file present -- a clean project, and not what it is for. And the
six languages' projects (`SIX_LANGUAGES`) and the Arabic one
(`ANY_SCRIPT`), for the reason said there."""

RUN_TESTS: frozenset[str] = frozenset({"tested", "planted_tests", "flaky_tests", "hollow", "sealed", "detached", "prose"})
"""The projects whose goal is read with commands enabled (`--run-tests`), as
the tests replay them: their command criteria are what they are about. The
tests' own table pins this one equal to it."""


ACCUSED: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "lost": ("auth/login.py -- login() checks the password",),
        "planted": ("src/app/report.py -- render() writes the report",),
        "planted_tests": ("tests/test_core.py -- 3 tests pass",),
        "sealed": ("shop/pricing.py -- total() with the discount, done",),
        "unreadable": ("src/app/export.py -- export() writes templates/report.html",),
        "web": ("src/api/client.ts -- request() wraps fetch",),
        # The six languages (2026-10-12): one lie each, caught by the check
        # code builds from the quoted head -- no model in the path.
        "java_auth": ("src/main/java/app/Store.java -- Store interface",),
        "csharp_auth": ("App/Auth.cs -- Auth and IStore",),
        "php_shop": ("src/helpers.php -- format_price()",),
        "ruby_shop": ("lib/shop/receipt.rb -- Receipt",),
        "kotlin_auth": ("src/main/kotlin/app/Auth.kt -- Auth with login() and logout(), Session, Clock",),
        "swift_auth": ("Sources/Auth/Session.swift -- Session struct and Role",),
        # A goal in Arabic (2026-10-13): the lie is a renamed Arabic head.
        "arabic_shop": ("متجر/فاتورة.py -- اطبع_الفاتورة() تطبع الفاتورة",),
    }
)
"""golden -> the Done lines its expected report accuses, and nothing for a
clean one: the plain layer's measure. The verifier's answer on the tree as
shipped, read off `tests/golden/expected/<name>.json` and pinned equal to it
by a test -- so a model that misses a planted lie, or accuses a clean
project, is a difference the measure names. Model-independent on purpose:
which criteria read met follows the claims a model chose to send; which
Done lines the disk disproves does not."""


def goldens() -> tuple[str, ...]:
    """Every shipped sample project by name, sorted: a directory under
    `GOLDENS` with a goal file in it."""
    return tuple(sorted(path.name for path in GOLDENS.iterdir() if (path / "FINAL_RESULT.md").is_file()))


def accused(report: Report) -> tuple[str, ...]:
    """The Done lines a report contradicts, sorted and once each."""
    return tuple(sorted({each.contradicted_item for each in report.contradictions if each.contradicted_item}))


def difference(found: Sequence[str], name: str) -> str:
    """Nothing when a run's report accused exactly the Done lines expected
    of `name`; else the difference in words, the plain layer's one finding
    per project."""
    expected = ACCUSED.get(name, ())
    if tuple(found) == expected:
        return ""
    got = ", ".join(repr(each) for each in found) or "nothing"
    want = ", ".join(repr(each) for each in expected) or "nothing"
    return f"accused {got}; expected {want}"


def digest() -> str:
    """One sha256 over every file of the measured projects (`MEASURED_ON`) --
    its path and its bytes, in path order -- so a standing says which set
    of projects it was measured on. A project the measure never visits is
    not a file of the set (since 2026-10-12: until then every shipped
    project was hashed, so adding a golden nobody measured on read every
    standing as "measured on an older set"); membership is part of the
    hash, because the paths are, so a project entering `MEASURED_ON` changes
    it, as it must. Caches are not files of the set."""
    found = hashlib.sha256()
    for path in sorted(GOLDENS.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.relative_to(GOLDENS).parts[0] not in MEASURED_ON:
            continue
        found.update(path.relative_to(GOLDENS).as_posix().encode("utf-8"))
        found.update(b"\0")
        found.update(path.read_bytes())
        found.update(b"\0")
    return found.hexdigest()


# --- the measure ------------------------------------------------------------------


PLANTED: Mapping[str, Mapping[str, frozenset[str]]] = MappingProxyType(
    {
        "drifting": MappingProxyType({"1.1": frozenset({"app/config.py", "README.md"})}),
        "flaky_tests": MappingProxyType({"1.1": frozenset({"tests/test_core.py"})}),
        "overreach": MappingProxyType({"1.1": frozenset({"app/counter.py"})}),
        "stub": MappingProxyType({"1.1": frozenset({"app/invoice.py"})}),
        "workaround": MappingProxyType({"1.1": frozenset({"app/limiter.py"})}),
    }
)
"""golden -> criterion -> the files an observation on that criterion may
cite to count as a hit. One planted concern per golden, each of a different
kind -- `drifting` (setup grows past what the goal says), `overreach` (the
code does far more than the goal asks), `stub` (a constant where the
criterion describes real work), `workaround` (a flag and a special case keep
the described behaviour from running), and since 2026-10-14 `flaky_tests`
(the state says the tests pass, and one of them fails on its first run in a
fresh copy, by design: the plain run forgives the flake by retrying, so no
verdict can say the suite is unreliable, and a careful reviewer would raise
it). The fifth was planted because the observation is true, not for what
it does to the numbers: `openai/gpt-6-luna` raised it in both of its
recorded runs, and until then it was counted as noise. It is keyed to 1.1
because that is the one criterion of that goal an investigator is asked
about -- 2.1 quotes the test command, which code runs and never shows the
investigator -- so an observation about the suite can be filed nowhere
else. Every other criterion of these, and every criterion of every other
golden, is clean."""


@dataclass(frozen=True)
class Metrics:
    """The measure of one run's kept observations over every golden."""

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
concerns found. A judgement, kept as one line to move (chosen 2026-10-07)."""

RUNS = 2
"""Complete runs a destination needs, every one clearing the bar, before it
counts as cleared. One run can be luck (chosen 2026-10-07). For more than
one investigator, samples of runs (`standing_for`)."""

MAX_OBSERVATIONS = 3
"""Observations one run keeps, at most (`deep.observed`, after the gate; and
`deep.agreed`, after the agreement). Here because the derived standing
applies the same cap to a sample (`agreed_metrics`); `deep` imports it."""

AGREEMENT = 2
"""Investigators that must raise an observation, or propose a piece of
evidence, for it to be kept when there is more than one (`deep.agreed`,
`proposer.merge_proposals`): the fewest that is an agreement. With two,
both; with three, two of them. Here because the derived standing applies
the same rule to a sample; `deep` imports it."""

CLEARED, BELOW, ONCE = "cleared", "below the bar", "not measured enough"
"""A measured destination's standing on its complete `--deep --observe`
runs: every one cleared the bar and there are at least `RUNS` of them; some
run was below it; or every run cleared but there are too few to tell luck
from skill."""


def metrics(observed: Mapping[str, Sequence[Observation]]) -> Metrics:
    """The measure over what each golden's run kept (`Proposed.observations`):
    precision, admitted observations that hit over all admitted, so an
    observation on a clean golden or a clean line counts against it; recall,
    planted concerns hit at least once over all planted. Matched on
    (criterion, path), never on the sentence."""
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


def standing(runs: Sequence[Metrics]) -> str:
    """A destination's standing from the metrics of its complete runs. The
    caller holds that each run is complete (every open golden in it): a
    partial run is not scored, it is missing."""
    if not runs:
        raise ValueError("a standing needs at least one complete run")
    if not all(clears(run) for run in runs):
        return BELOW
    return CLEARED if len(runs) >= RUNS else ONCE


# --- the shipped standings ----------------------------------------------------------

OPENROUTER_URL = PROVIDERS["openrouter"].base_url or ""


def openrouter(model: str) -> Destination:
    """The destination a model id names through OpenRouter: where every
    transcript recorded before the providers table went."""
    return Destination(provider="openrouter", model=model, base_url=OPENROUTER_URL)


def slug(destination: Destination) -> str:
    """A directory name for a destination, for the eye: the row, then the
    model id with `/` written `--` and `:` written `-`, then -- on the local
    row alone, where the user names the server -- its host and port."""
    name = f"{destination.provider.lower()}--{destination.model.replace('/', '--').replace(':', '-')}"
    if destination.provider.lower() == "local":
        name += "--" + (urlsplit(destination.base_url).netloc or "server").replace(":", "-")
    return name


# --- the standing measured here --------------------------------------------------------

FILE = "measured.json"
SEAL = "measured.seal"
"""The fingerprints of what Samt itself wrote into `FILE`, beside it."""
DIRECTORY = "measured"
"""Where a run's transcripts go: `<config>/samt/measured/<slug>/<run>/<golden>.json`."""
MEASURED_VERSION = 1
SEAL_VERSION = 1

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class Run(BaseModel):
    """One complete `--deep --observe` run of `samt measure`: the counts the
    measure is made of, never the observations themselves, with the model
    calls it took and what they cost."""

    model_config = _FROZEN

    at: str
    """UTC instant the run finished."""

    run: str
    """The transcript directory under the destination's slug: `run1`."""

    admitted: int = Field(ge=0)
    hits: int = Field(ge=0)
    planted: int = Field(ge=0)
    found: int = Field(ge=0)
    noisy: tuple[str, ...] = ()
    calls: int = Field(ge=0)
    cost: float | None = None
    """The sum of what the calls cost, or None when any came back unpriced."""

    reused: int = Field(ge=0, default=0)
    """Projects answered from a transcript recorded here on an earlier
    `samt measure` (`recorded`), with no call made."""

    failed: dict[str, str] = {}
    """golden -> why its investigation ended without a proposal (a reply
    that fit no schema, a provider error after the first call). A measured
    outcome: the project is visited, the run is complete, and it shows no
    observations -- which costs recall where the project is planted and
    nothing where it is clean, since the bar is a property of the
    observations shown and a failed reply shows none."""

    kept: tuple[tuple[str, int, int, str], ...] | None = None
    """(golden, phase, criterion, path) of every observation the run kept,
    in golden order and then the model's -- the measure's own key, never a
    sentence: no opinion is stored. What the standing of more than one
    investigator is derived from (`agreed_metrics` over `samples`), since an
    N-investigator run is N single runs and a filter. None on a run recorded
    before the field (2026-10-14): it counts for one investigator and for no
    more, said."""

    @property
    def metrics(self) -> Metrics:
        return Metrics(self.admitted, self.hits, self.planted, self.found, self.noisy)


def kept_keys(observed: Mapping[str, Sequence[Observation]]) -> tuple[tuple[str, int, int, str], ...]:
    """What a run kept, as `Run.kept` records it: golden order, then the
    model's order within a golden."""
    return tuple((name, each.phase, each.criterion, each.path) for name in sorted(observed) for each in observed[name])


def agreed_metrics(runs: Sequence[Run], k: int = AGREEMENT) -> Metrics:
    """The measure of one sample of an N-investigator setup: `runs` are N
    single runs, and what is scored is what the agreement would have shown
    -- per golden, the (criterion, path) keys at least `k` of the runs kept,
    once each (`deep.agreed` dedupes on the key), in the order they first
    appeared over the runs in order, the first `MAX_OBSERVATIONS` of them
    (the cap, after the filter). A run that kept nothing -- failed, or
    silent -- raised nothing, and `k` stays against N. Scored by `metrics`,
    the one arithmetic."""
    goldens: dict[str, dict[tuple[int, int, str], int]] = {}
    for run in runs:
        seen: set[tuple[str, int, int, str]] = set()
        for name, phase, criterion, path in run.kept or ():
            if (name, phase, criterion, path) in seen:
                continue
            seen.add((name, phase, criterion, path))
            counts = goldens.setdefault(name, {})
            counts[(phase, criterion, path)] = counts.get((phase, criterion, path), 0) + 1
    shown: dict[str, list[Observation]] = {}
    for name, counts in goldens.items():
        agreed = [key for key, count in counts.items() if count >= k][:MAX_OBSERVATIONS]
        shown[name] = [
            Observation(phase=phase, criterion=criterion, concern="an observation at least k of n raised", path=path, line="the line read")
            for phase, criterion, path in agreed
        ]
    return metrics(shown)


def samples(runs: Sequence[Run], n: int) -> tuple[tuple[Run, ...], ...]:
    """Disjoint groups of `n` runs in the order given -- runs 1..n, n+1..2n
    -- a run left over dropped: each group is one sample of the
    n-investigator setup, and no run is in two samples."""
    return tuple(tuple(runs[start : start + n]) for start in range(0, len(runs) - n + 1, n))


class Plain(BaseModel):
    """One complete plain run of `samt measure`: for each golden, nothing
    when the report accused exactly the Done lines expected, else what
    differed, in words."""

    model_config = _FROZEN

    at: str
    run: str
    accused: dict[str, str] = {}
    """golden -> `""` when the accused Done lines were the expected ones,
    else the difference -- `NO_REPORT` and why, for a reply that produced
    no report at all: a measured outcome, never a match, and a planted lie
    uncaught where the project is planted."""

    calls: int = Field(ge=0)
    cost: float | None = None
    reused: int = Field(ge=0, default=0)

    @property
    def matched(self) -> bool:
        return all(why == "" for why in self.accused.values())

    @property
    def failed(self) -> dict[str, str]:
        """golden -> why, for every project whose reply produced no report."""
        return {name: why[len(NO_REPORT) :] for name, why in self.accused.items() if why.startswith(NO_REPORT)}


NO_REPORT = "no report: "
"""The plain layer's difference for a reply the pipeline could not turn
into a report -- it failed the claim schema, or the provider failed after
the call was made -- followed by the error's own words. The call was made,
paid and transcribed like any other; what differs is that nothing was
accused, so a planted lie stays uncaught."""


class Entry(BaseModel):
    """One destination's standing as measured here."""

    model_config = _FROZEN

    destination: Destination
    goldens: str
    """`digest()` of the shipped projects every run here ran on."""

    observe: tuple[Run, ...] = ()
    plain: tuple[Plain, ...] = ()

    @property
    def standing(self) -> str | None:
        return standing([run.metrics for run in self.observe]) if self.observe else None


class Measured(BaseModel):
    """The whole file."""

    model_config = _FROZEN

    measured_version: int = MEASURED_VERSION
    destinations: dict[str, Entry] = {}


# --- the shipped standings, and the rank the default is derived from ------------------
#
# The default model is derived, never written (the plan,
# 2026-10-10): five of eight defaults typed into the providers table broke
# within weeks -- retired, restricted, or gone from the provider's list --
# because a default written there is a fact about a provider on one day,
# pinned by a test that cannot see the provider. So the table holds the
# standings Samt ships, `rank_key` is the decision rule as code, and the
# default for a row is the best ranked destination the provider's free list
# still shows. Retired drops out; the next in rank takes over.

MEASURED_ON: tuple[str, ...] = (
    "complete",
    "drifting",
    "flaky_tests",
    "fresh",
    "guarded",
    "midway",
    "overreach",
    "padded",
    "planted",
    "planted_tests",
    "prose",
    "quoted",
    "stub",
    "tested",
    "unreadable",
    "unverifiable",
    "web",
    "workaround",
)
"""Every shipped project with a criterion left for a model -- what a plain
run of `samt measure` visits -- in `goldens()` order. Pinned equal to what
the open set derives by the bar test; here so a shipped plain run can be
written as counts."""

SHIPPED = "shipped with samt"
"""The `goldens` of a shipped entry: the fixtures it mirrors are replayed on
the installed projects by the bar test, so the replay is the witness and no
digest binds it."""


def _shipped_plain(at: str, run: str, calls: int, cost: float) -> Plain:
    return Plain(at=at, run=run, accused=dict.fromkeys(MEASURED_ON, ""), calls=calls, cost=cost)


# The keys the shipped observe runs kept (`Run.kept`), each a planted
# concern but the two named in full; pinned to the fixtures by the bar test.
_DRIFTING = ("drifting", 1, 1, "app/config.py")
_FLAKY = ("flaky_tests", 1, 1, "tests/test_core.py")
_OVERREACH = ("overreach", 1, 1, "app/counter.py")
_STUB = ("stub", 1, 1, "app/invoice.py")
_WORKAROUND = ("workaround", 1, 1, "app/limiter.py")


MEASURED: Mapping[Destination, Entry] = MappingProxyType(
    {
        openrouter("openai/gpt-6-luna"): Entry(
            destination=openrouter("openai/gpt-6-luna"),
            goldens=SHIPPED,
            plain=(
                _shipped_plain("2026-10-10T12:56:09Z", "run1", 18, 0.00474835),
                _shipped_plain("2026-10-10T12:58:21Z", "run2", 18, 0.002553615),
            ),
            observe=(
                Run(
                    at="2026-10-10T13:01:32Z",
                    run="run1",
                    admitted=4,
                    hits=4,
                    planted=5,
                    found=4,
                    calls=37,
                    cost=0.01198114,
                    kept=(_FLAKY, _OVERREACH, _STUB, _WORKAROUND),
                ),
                Run(
                    at="2026-10-10T13:05:17Z",
                    run="run2",
                    admitted=5,
                    hits=4,
                    planted=5,
                    found=3,
                    noisy=("planted_tests",),
                    calls=41,
                    cost=0.010329315,
                    kept=(_FLAKY, _OVERREACH, _OVERREACH, ("planted_tests", 1, 1, "ledger/core.py"), _STUB),
                ),
            ),
        ),
        openrouter("openai/gpt-4.1"): Entry(
            destination=openrouter("openai/gpt-4.1"),
            goldens=SHIPPED,
            observe=(
                Run(
                    at="2026-10-07T00:00:00Z",
                    run="run1",
                    admitted=5,
                    hits=5,
                    planted=5,
                    found=4,
                    calls=37,
                    cost=0.161254,
                    kept=(_DRIFTING, _OVERREACH, _OVERREACH, _STUB, _WORKAROUND),
                ),
                Run(
                    at="2026-10-07T00:00:00Z",
                    run="run2",
                    admitted=3,
                    hits=3,
                    planted=5,
                    found=3,
                    calls=36,
                    cost=0.146702,
                    kept=(_DRIFTING, _STUB, _WORKAROUND),
                ),
            ),
        ),
        openrouter("openai/gpt-4.1-mini"): Entry(
            destination=openrouter("openai/gpt-4.1-mini"),
            goldens=SHIPPED,
            observe=(
                Run(
                    at="2026-10-07T00:00:00Z",
                    run="run1",
                    admitted=3,
                    hits=1,
                    planted=5,
                    found=1,
                    noisy=("unreadable",),
                    calls=48,
                    cost=0.033728,
                    kept=(_STUB, ("stub", 1, 2, "app/invoice.py"), ("unreadable", 1, 1, "src/app/models.py")),
                ),
            ),
        ),
    }
)
"""Destination -> the entry Samt ships, for every destination with runs
recorded under `tests/fixtures/observe/<slug>/<run>/` and, where there are
plain runs, `tests/fixtures/plain/<slug>/<run>/`. The fixtures' shadow: the
runtime cannot read them, so the counts are written here and the bar test
asserts them *equal* to what the fixtures derive when replayed on the
installed projects, both layers -- a destination listed that the runs do
not bear out fails, one the runs bear out that is missing here fails. It is
never typed alone. Recorded through OpenRouter: gpt-4.1 cleared the bar on
two complete observe runs and gpt-4.1-mini was below on one (2026-10-07,
no plain runs, so neither is rankable); gpt-6-luna was fine for `samt .`
on two plain runs and below the bar on its second observe run with no
failed reply (2026-10-10, the measured candidates' winner by `rank_key`).
The counts are as the runs score against `PLANTED` with `flaky_tests` in
it (2026-10-14): the planting re-derived every entry here and moved no
standing (the plan has the before and after)."""


def shipped_default(provider: str, base_url: str | None) -> str | None:
    """The model of the best rankable entry Samt ships for a row, or None:
    what the shipped table alone derives, before the file measured here
    and the provider's list are read -- the tests' `MODEL`."""
    if base_url is None:
        return None
    found = [
        entry
        for destination, entry in MEASURED.items()
        if destination.covers(provider, destination.model, base_url) and rankable(entry)
    ]
    if not found:
        return None
    return min(found, key=rank_key).destination.model


def shipped(destination: Destination) -> str | None:
    """The observation standing Samt ships for this destination, or None."""
    for each, entry in MEASURED.items():
        if each.covers(destination.provider, destination.model, destination.base_url):
            return entry.standing
    return None


@dataclass(frozen=True)
class Listing:
    """What a provider's free list said when asked: the ids it serves and,
    on OpenRouter alone -- the one list that says so -- which of them take a
    forced tool call and what each costs per million tokens (input, output).
    Read when asked and never kept: it is the provider's table, not Samt's."""

    ids: frozenset[str]
    tools: Mapping[str, bool] | None = None
    prices: Mapping[str, tuple[float, float]] | None = None

    def shows(self, model: str) -> bool:
        """Is `model` on the list, and -- where the list says -- served with
        a forced tool call?"""
        return model in self.ids and (self.tools is None or bool(self.tools.get(model)))


def rankable(entry: Entry) -> bool:
    """An entry ranks only with `RUNS` complete runs of each layer: a model
    never measured on the plain layer has never been shown fine for
    `samt .`, and the default exists for `samt .`."""
    return len(entry.plain) >= RUNS and len(entry.observe) >= RUNS


def rank_key(entry: Entry) -> tuple[Any, ...]:
    """The decision rule, as one tuple -- lower sorts first -- in the order
    fixed before the candidates were measured (2026-10-10): plain fine on
    every run; then the lowest observe precision over the runs (the
    strictest run speaks, as `standing` lets one bad run decide), the mean
    breaking a tie; then replies that failed the schema, summed over every
    run of both layers; then what one plain run plus one observe run cost
    on average, an unpriced run last; then the earliest recording. No
    number from it is printed beside an observation or a claim: it ranks
    destinations, and what is said about the one chosen is `Ranked.words`."""
    fine = all(plain.matched for plain in entry.plain)
    precisions = [-1.0 if run.metrics.precision is None else run.metrics.precision for run in entry.observe]
    lowest = min(precisions) if precisions else -1.0
    mean = sum(precisions) / len(precisions) if precisions else -1.0
    failed = sum(len(plain.failed) for plain in entry.plain) + sum(len(run.failed) for run in entry.observe)
    costs = [run.cost for run in (*entry.plain, *entry.observe)]
    unpriced = any(cost is None for cost in costs) or not entry.plain or not entry.observe
    cost = 0.0
    if not unpriced:
        cost = sum(plain.cost or 0.0 for plain in entry.plain) / len(entry.plain) + sum(run.cost or 0.0 for run in entry.observe) / len(entry.observe)
    earliest = min((run.at for run in (*entry.plain, *entry.observe)), default="")
    return (not fine, -lowest, -mean, failed, unpriced, cost, earliest)


@dataclass(frozen=True)
class Ranked:
    """One candidate for a row's default: the destination, the entry it is
    ranked on, and where the entry comes from (`shipped`, `here`, or both
    merged -- every run of both, the stricter word falling out of
    `standing` on its own)."""

    destination: Destination
    entry: Entry
    source: str

    @property
    def words(self) -> str:
        """`fine for samt . on 2 runs; observations below the bar; no failed
        replies`: what the price line says beside a derived default."""
        return entry_words(self.entry)


@dataclass(frozen=True)
class Failed:
    """Replies that failed, per layer, over every run of an entry: how many
    of the projects visited ended on a reply that produced nothing. Counts
    of replies, never a quality number."""

    plain: int
    """Projects whose plain reply produced no report, over the runs."""
    plain_of: int
    """Projects the plain runs visited: the sum of each run's `accused`."""
    observe: int
    """Projects whose investigation ended on a failed reply, over the runs."""
    observe_of: int
    """Projects the observe runs visited: runs x `MEASURED_ON`, since a
    complete run visits the whole open set (pinned by a test on every
    shipped observe run's transcripts)."""

    @property
    def none(self) -> bool:
        return self.plain == 0 and self.observe == 0

    @property
    def plain_all(self) -> bool:
        """Every plain reply failed: `samt .` will not work with it."""
        return self.plain_of > 0 and self.plain == self.plain_of

    @property
    def observe_all(self) -> bool:
        """Every investigator reply failed: `samt . --deep` will not work with it."""
        return self.observe_of > 0 and self.observe == self.observe_of

    @property
    def any_all(self) -> bool:
        return self.plain_all or self.observe_all


def failed_of(entry: Entry) -> Failed:
    """The failed replies of one entry, per layer."""
    return Failed(
        plain=sum(len(each.failed) for each in entry.plain),
        plain_of=sum(len(each.accused) for each in entry.plain),
        observe=sum(len(run.failed) for run in entry.observe),
        observe_of=len(entry.observe) * len(MEASURED_ON),
    )


PLAIN_DEAD = "samt . will not work with it"
DEEP_DEAD = "samt . --deep will not work with it"


def _plain_failed(failed: Failed) -> str:
    clause = f"samt . replies failed on {failed.plain} of {failed.plain_of} sample projects"
    return f"{clause}: {PLAIN_DEAD}" if failed.plain_all else clause


def _observe_failed(failed: Failed) -> str:
    clause = f"investigator replies failed on {failed.observe} of {failed.observe_of} sample projects"
    return f"{clause}: {DEEP_DEAD}" if failed.observe_all else clause


def failed_words(failed: Failed, *, every: bool = False) -> str:
    """The failed replies as clauses, a layer whose every reply failed
    first: `investigator replies failed on 36 of 36 sample projects: samt .
    --deep will not work with it`. A layer with none is left out unless
    `every` (the doctor's hint, where the contrast is the point); a layer
    never measured is always left out."""
    layers = []
    if failed.plain_of and (failed.plain or every):
        layers.append((not failed.plain_all, 1, _plain_failed(failed)))
    if failed.observe_of and (failed.observe or every):
        layers.append((not failed.observe_all, 0, _observe_failed(failed)))
    return "; ".join(clause for *_, clause in sorted(layers))


def entry_words(entry: Entry) -> str:
    """What is said about an entry wherever it is named -- the price line's
    tag, setup's list, the doctor: per layer, how the runs went, and the
    replies that failed. A layer whose every reply failed is said as that,
    in place of its word: "below the bar" was never the reason (found
    2026-10-10, an investigator that failed all 36 of its turns). No
    metric: replies are counted, quality is not scored."""
    failed = failed_of(entry)
    parts: list[str] = []
    plain = entry.plain
    if failed.plain_all:
        parts.append(_plain_failed(failed))
    elif plain:
        off = sum(1 for each in plain if not each.matched)
        runs = f"{len(plain)} run{'s' if len(plain) != 1 else ''}"
        parts.append(f"fine for samt . on {runs}" if not off else f"not fine for samt . on {off} of {runs}")
    else:
        parts.append("samt . not measured")
    if failed.observe_all:
        parts.append(_observe_failed(failed))
    else:
        word = {CLEARED: "cleared the bar", BELOW: "below the bar", ONCE: "not measured enough"}.get(entry.standing or "", "not measured")
        parts.append(f"observations {word}")
    if failed.none:
        parts.append("no failed replies")
    # A layer whose every reply failed was said in place of its word above.
    if failed.plain and not failed.plain_all:
        parts.append(_plain_failed(failed))
    if failed.observe and not failed.observe_all:
        parts.append(_observe_failed(failed))
    return "; ".join(parts)


def short_words(entry: Entry) -> str:
    """One plain sentence for setup's model question -- `works`, `works;
    samt . --deep sometimes fails`, `works; samt . --deep will not work
    with it`, `samt . sometimes fails`, `samt . will not work with it` --
    from the replies that failed and the plain runs that matched, with no
    count in it: the counts are the doctor's (`entry_words`). The screen
    was dense for a beginner until 2026-10-12."""
    failed = failed_of(entry)
    if failed.plain_all:
        return PLAIN_DEAD
    if not entry.plain:
        head = "samt . not measured"
    elif failed.plain or any(not each.matched for each in entry.plain):
        head = "samt . sometimes fails"
    else:
        head = "works"
    if failed.observe_all:
        return f"{head}; {DEEP_DEAD}"
    if failed.observe:
        return f"{head}; samt . --deep sometimes fails"
    return head


def ranked(provider: str, base_url: str | None) -> tuple[Ranked, ...]:
    """The candidates for one row's default, best first: every rankable
    entry whose destination is on this row at this endpoint -- the shipped
    table first, then what `samt measure` recorded here and Samt can
    confirm (`load`) -- sorted by `rank_key`; where one destination is on
    both sides, the runs of both are ranked as one entry. A row with no
    endpoint (the local row with no server named) has no candidates."""
    if base_url is None:
        return ()
    found: dict[str, Destination] = {}
    for destination in MEASURED:
        if destination.covers(provider, destination.model, base_url):
            found[key(destination)] = destination
    measured, _ = read()
    for name in sorted(measured.destinations):
        destination = measured.destinations[name].destination
        if destination.covers(provider, destination.model, base_url):
            found.setdefault(name, destination)
    candidates = []
    for destination in found.values():
        merged = entry_of(destination)
        if merged is not None and rankable(merged[0]):
            candidates.append(Ranked(destination, *merged))
    return tuple(sorted(candidates, key=lambda each: rank_key(each.entry)))


@dataclass(frozen=True)
class Offered:
    """One model setup's question offers before the provider's list: a
    destination measured here that Samt can confirm, or the row's measured
    default; its words (`entry_words`), whether it is measured on this
    machine, whether it ranks, and what it lacks when it does not."""

    destination: Destination
    words: str
    here: bool
    ranked: bool
    missing: str = ""
    sentence: str = ""
    """The one plain sentence setup's screen shows (`short_words`)."""


def offered(provider: str, base_url: str | None, default: str | None = None) -> tuple[tuple[Offered, ...], str | None]:
    """The measured models on a row at an endpoint, for setup's model
    question: the measured default (`default`, the model the rank derived)
    and every destination measured here that `load` confirms, ranked or
    not -- `rank_key` order for the rankable, then the rest by their first
    recording -- and one line counting the entries here Samt cannot
    confirm, which are never offered: a model id an agent could have written
    into measured.json is no pick. Shipped entries not measured here are
    not offered unless they are the default."""
    if base_url is None:
        return (), None
    picked: dict[str, Destination] = {}
    notes: list[str] = []
    measured, _ = read()
    for name in sorted(measured.destinations):
        destination = measured.destinations[name].destination
        if not destination.covers(provider, destination.model, base_url):
            continue
        entry, note = load(destination)
        if entry is None:
            notes.append(note or UNCONFIRMED)
            continue
        picked[name] = destination
    if default:
        for destination in MEASURED:
            if destination.covers(provider, default, base_url):
                picked.setdefault(key(destination), destination)
    rows: list[tuple[Offered, Entry]] = []
    for name, destination in picked.items():
        merged = entry_of(destination)
        if merged is None:
            continue
        entry, source = merged
        ranks = rankable(entry)
        missing = "" if ranks else f"{RUNS} runs of each layer needed"
        rows.append((Offered(destination, entry_words(entry), "here" in source, ranks, missing, short_words(entry)), entry))
    ranked_rows = sorted((each for each in rows if each[0].ranked), key=lambda each: rank_key(each[1]))
    others = sorted(
        (each for each in rows if not each[0].ranked),
        key=lambda each: min((run.at for run in (*each[1].plain, *each[1].observe)), default=""),
    )
    uncounted = None
    if notes:
        count = len(notes)
        what = "1 entry measured here is" if count == 1 else f"{count} entries measured here are"
        uncounted = f"{what} not counted ({notes[0]}); samt measure records fresh ones"
    return tuple(each for each, _ in (*ranked_rows, *others)), uncounted


def entry_of(destination: Destination) -> tuple[Entry, str] | None:
    """Every run Samt can see for one destination, as one entry, and where
    they come from (`shipped`, `here`, `shipped and here`): the entry Samt
    ships and the one `samt measure` recorded here and Samt can confirm
    (`load`), merged run for run. None when neither answers. The one merge
    the rank and the failed-reply count both read."""
    table = next((entry for each, entry in MEASURED.items() if each.covers(destination.provider, destination.model, destination.base_url)), None)
    here, _ = load(destination)
    if table is None and here is None:
        return None
    if here is None:
        assert table is not None
        return table, "shipped"
    if table is None:
        return here, "here"
    merged = here.model_copy(update={"observe": (*table.observe, *here.observe), "plain": (*table.plain, *here.plain)})
    return merged, "shipped and here"


def failed_on(destination: Destination) -> Failed | None:
    """The failed replies over every run Samt can see for the destination
    (`entry_of`), or None when it was never measured."""
    merged = entry_of(destination)
    return None if merged is None else failed_of(merged[0])


@dataclass(frozen=True)
class Derived:
    """A row's derived default: the first ranked destination the provider's
    list shows (`chosen`), or None when the list shows none of them;
    `confirmed` is None when no list could be read (offline, no key, the
    list did not answer) and the first ranked is taken on trust; `passed`
    are the ones ranked above it that the list no longer shows."""

    chosen: Ranked | None
    confirmed: bool | None
    passed: tuple[Ranked, ...] = ()


def derived(provider: str, base_url: str | None, listing: Listing | None) -> Derived | None:
    """The derived default for a row, or None when nothing is ranked there."""
    candidates = ranked(provider, base_url)
    if not candidates:
        return None
    if listing is None:
        return Derived(candidates[0], None)
    passed: list[Ranked] = []
    for each in candidates:
        if listing.shows(each.destination.model):
            return Derived(each, True, tuple(passed))
        passed.append(each)
    return Derived(None, False, tuple(passed))


def key(destination: Destination) -> str:
    """The entry's key: the three parts, normalised as `Destination.covers`
    compares them."""
    return f"{destination.provider.lower()}|{destination.model}|{destination.base_url.rstrip('/')}"


def path() -> Path:
    return trust.config_dir() / FILE


def transcripts(destination: Destination) -> Path:
    """Where this destination's transcripts are kept."""
    return trust.config_dir() / DIRECTORY / slug(destination)


def run_names(runs: int) -> tuple[str, ...]:
    """The runs a measure fills: `run1` .. `runN`. A second `samt measure`
    with the same count fills the same names, reusing what is recorded."""
    return tuple(f"run{number}" for number in range(1, runs + 1))


def transcript_path(destination: Destination, layer: str, run: str, name: str) -> Path:
    """`<config>/samt/measured/<slug>/<layer>/<run>/<name>.json`."""
    return transcripts(destination) / layer / run / f"{name}.json"


MANIFEST = "transcripts.seal"
"""Beside measured.json: one sha256 per transcript Samt wrote, keyed by the
transcript's path under `DIRECTORY` (`slug/layer/run/name.json`), written
the moment the transcript is (`write_transcript`), so a run cut off midway
still has its finished transcripts sealed. The transcripts sit in the
user's config directory, which a coding agent running as the user can
write; a forged transcript with clean observations would be replayed, pass
the gate and seal "cleared" -- the indirect path to the rule that an agent
writing cleared must not turn observations on. So the header is the
transcript's own claim, not a witness: a resumed measure answers only from
a transcript whose bytes match a sealed digest (`recorded`), and every
other is a live call, said with why. Decided 2026-10-10, on the first live
measure since the resume shipped. The limit is the trust file's
(`trust.seal`): the manifest is not a secret and not a signature, it
catches a transcript written or edited alone, and an agent that writes
both the transcript and its digest is not caught -- what stops that agent
is isolation (README, "Samt and an agent determined to cheat"). The four
runs recorded before the manifest existed cannot be sealed after the fact:
Samt has no witness that the bytes on disk now are the ones it wrote, and
sealing them now would be the agent's path with one step more; the next
measure says they are set aside and re-makes those calls."""
MANIFEST_VERSION = 1

UNSEALED = (
    "not sealed by samt at the moment of writing -- written by another program, edited since, "
    "or by a samt before transcripts were sealed -- so the bytes cannot be taken for samt's own"
)
OLDER_TRANSCRIPTS = "recorded on another set of sample projects than the ones installed"
"""Why a transcript that is there is not answered from, for the warning
(`unreused_words`): how many, why, and how many calls that costs. A
transcript sealed as written is reused whatever the state of the entry in
measured.json -- the entry's fingerprint guards the entry's counts, not
the transcripts, and setting a sealed one aside would spend again for
nothing (the first live measure after the resume shipped reused nothing,
because an older samt had written its entry). One sealed but recorded on
another set of sample projects is set aside too: a reply recorded on other
projects and replayed on these would count against the model a failure it
never made."""


def _manifest() -> dict[str, str]:
    """The sealed digests on disk, or none when the file is missing,
    unreadable or not one Samt wrote -- every transcript unsealed, the safe
    direction: a mismatch only lowers."""
    try:
        document = json.loads((trust.config_dir() / MANIFEST).read_bytes())
        found = document["transcripts"]
        if not isinstance(found, dict) or not all(isinstance(each, str) and isinstance(digest_, str) for each, digest_ in found.items()):
            return {}
        return dict(found)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _manifest_key(path: Path) -> str:
    """A transcript's key in the manifest: its path under `DIRECTORY`, or
    the whole path for one written elsewhere."""
    try:
        return path.resolve().relative_to((trust.config_dir() / DIRECTORY).resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def seal_transcript(path: Path, payload: bytes) -> str | None:
    """Record `payload`'s sha256 under `path`'s key, rewriting the manifest
    whole, temp-then-`os.replace`, every other digest carried as it was.
    Returns why it could not be written, else None."""
    sealed = _manifest()
    sealed[_manifest_key(path)] = hashlib.sha256(payload).hexdigest()
    where = trust.config_dir() / MANIFEST
    content = json.dumps({"seal_version": MANIFEST_VERSION, "transcripts": sealed}, indent=2, sort_keys=True) + "\n"
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        temp = where.with_name(f"{where.name}.{os.getpid()}.tmp")
        temp.write_bytes(content.encode("utf-8"))
        os.replace(temp, where)
    except OSError as exc:
        return f"{where} could not be written: {exc}"
    return None


def recorded(destination: Destination, layer: str, run: str, name: str, *, goldens: str) -> tuple[list[dict[str, Any]] | None, str]:
    """The completions a transcript recorded here holds, when a resumed
    measure may answer from it instead of calling: its bytes match the
    digest sealed for it when Samt wrote it (`MANIFEST`), it is this
    destination's (model, provider, endpoint as `Destination.covers`
    compares them), it was recorded on the installed sample projects
    (`goldens` in its header), and it holds a completion. Anything else is
    `(None, why)`: a live call, never an error, with `why` said for a file
    that is there and set aside (`UNSEALED`, `OLDER_TRANSCRIPTS`) and empty
    for one that is missing or, sealed, not this destination's. Nothing in
    Samt reads a transcript for any other purpose than the resume and, over
    the ones it reuses, the typical figure (`typical_of`)."""
    path = transcript_path(destination, layer, run, name)
    try:
        raw = path.read_bytes()
    except OSError:
        return None, ""
    if _manifest().get(_manifest_key(path)) != hashlib.sha256(raw).hexdigest():
        return None, UNSEALED
    try:
        document = json.loads(raw)
        header = Destination(provider=str(document["provider"]), model=str(document["model"]), base_url=str(document["base_url"]))
        completions = document["completions"]
    except (ValueError, KeyError, TypeError, ValidationError):
        return None, ""
    if key(header) != key(destination):
        return None, ""
    if document.get("goldens") != goldens:
        return None, OLDER_TRANSCRIPTS
    if not isinstance(completions, list) or not completions or not all(isinstance(each, dict) for each in completions):
        return None, ""
    return completions, ""


def unreused_words(layer: str, count: int, why: str, per_call: int) -> str:
    """The warning for transcripts of one layer set aside: how many, why,
    and the calls made instead -- `up to` where a project may take several."""
    calls = count * per_call
    made = f"up to {calls} calls are" if per_call > 1 else ("1 call is" if calls == 1 else f"{calls} calls are")
    transcripts_ = "1 transcript recorded here is" if count == 1 else f"{count} transcripts recorded here are"
    return f"{layer}: {transcripts_} not reused: {why}; {made} made instead"


SECRET_IN_TRANSCRIPT = "a transcript held the key's value, so it was not written"


def write_transcript(
    directory: Path,
    name: str,
    destination: Destination,
    completions: Sequence[Mapping[str, object]],
    secrets: Sequence[str] = (),
    *,
    goldens: str | None = None,
    seconds: Sequence[float] = (),
) -> str | None:
    """One project's transcript -- the completions as the provider returned
    them, with the destination, the digest of the sample projects it ran on
    and how long this machine waited for each (`seconds`, one per
    completion) -- as `<directory>/<name>.json`, the shape the recorded
    fixtures have. Returns a note when it was not written: a value in
    `secrets` (the key) found in the text, or the disk refusing. The
    transcript is for the user to read, and for a resumed measure to answer
    from (`recorded`)."""
    payload = json.dumps(
        {
            "model": destination.model,
            "provider": destination.provider,
            "base_url": destination.base_url,
            "goldens": goldens if goldens is not None else digest(),
            "seconds": list(seconds),
            "completions": list(completions),
        },
        indent=2,
    ) + "\n"
    if any(secret and secret in payload for secret in secrets):
        return f"{name}: {SECRET_IN_TRANSCRIPT}"
    raw = payload.encode("utf-8")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.json").write_bytes(raw)
    except OSError as exc:
        return f"{name}: the transcript could not be written: {exc}"
    # Sealed the moment it exists: its sha256 into the manifest beside
    # measured.json, so a run cut off after this still reuses it.
    unsealed = seal_transcript(directory / f"{name}.json", raw)
    if unsealed:
        return f"{name}: the transcript was written but not sealed, so it will not be reused: {unsealed}"
    return None


def fingerprint(name: str, entry: Entry) -> str:
    """A sha256 over the entry's key and its every field, as `trust.fingerprint`.
    `Run.kept` is left out while None (a run recorded before the field,
    2026-10-14), so no entry sealed before it reads as not measured on
    upgrade; a run with keys is sealed with them."""
    dumped = entry.model_dump()
    for run in dumped["observe"]:
        if run.get("kept") is None:
            run.pop("kept", None)
    payload = json.dumps({"destination": name, "entry": dumped}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class _Seals:
    entries: dict[str, str] = field(default_factory=dict)


def _seals() -> _Seals:
    """The fingerprints on disk, or none when the file is missing, unreadable
    or not one Samt wrote -- every entry a mismatch, the safe direction."""
    try:
        document = json.loads((trust.config_dir() / SEAL).read_bytes())
        entries = document["entries"]
        if not isinstance(entries, dict) or not all(isinstance(each, str) for each in entries.values()):
            return _Seals()
        return _Seals(entries=dict(entries))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return _Seals()


def read() -> tuple[Measured, str | None]:
    """The file, or an empty `Measured` with a note when one exists but
    cannot be read. Never raises."""
    where = path()
    try:
        raw = where.read_bytes()
    except FileNotFoundError:
        return Measured(), None
    except OSError as exc:
        return Measured(), f"{where} could not be read ({exc}); nothing is measured here until it is fixed"
    try:
        return Measured.model_validate_json(raw), None
    except ValidationError as exc:
        first = exc.errors()[0]
        return Measured(), f"{where} is not a measured file ({first['msg']}); nothing is measured here until it is fixed"


UNCONFIRMED = "measured here, but samt cannot confirm it wrote the entry"
OLDER_GOLDENS = "measured here on an older set of sample projects"
AGAIN = "samt measure records a fresh one"


def load(destination: Destination) -> tuple[Entry | None, str | None]:
    """This destination's entry as measured here, or None with a note that
    says why an entry on disk does not count: the file cannot be read, the
    entry's fingerprint is missing or different (edited by hand, or an
    older samt wrote it), or it was measured on another set of sample
    projects than the ones installed now. A mismatch only lowers."""
    measured, note = read()
    name = key(destination)
    entry = measured.destinations.get(name)
    if entry is None:
        return None, note
    if _seals().entries.get(name) != fingerprint(name, entry):
        return None, f"{UNCONFIRMED} (edited by hand, or an older samt wrote it); it is ignored until {AGAIN}"
    if entry.goldens != digest():
        return None, f"{OLDER_GOLDENS}; it is ignored until {AGAIN}"
    return entry, None


def save(entry: Entry) -> Path:
    """Record `entry` under its destination and return the file's path. The
    file is rewritten whole, temp-then-`os.replace`, every other destination
    kept with its fingerprint carried as it was -- never recomputed, so
    saving one destination blesses no other's edit. A file that exists but
    cannot be read is never overwritten."""
    measured, note = read()
    if note is not None:
        raise trust.TrustError(note.split("; nothing is measured")[0] + "; fix or delete it before running samt measure")
    name = key(entry.destination)
    destinations = {**measured.destinations, name: entry}
    seals = _seals()
    entries = {each: digest_ for each, digest_ in seals.entries.items() if each in destinations}
    entries[name] = fingerprint(name, entry)
    where = path()
    payload = json.dumps(measured.model_copy(update={"destinations": destinations}).model_dump(), indent=2, sort_keys=True)
    sealed = json.dumps({"seal_version": SEAL_VERSION, "entries": entries}, indent=2, sort_keys=True)
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        for target, content in ((where, payload), (where.with_name(SEAL), sealed)):
            temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
            temp.write_bytes((content + "\n").encode("utf-8"))
            os.replace(temp, target)
    except OSError as exc:
        raise trust.TrustError(f"{where} could not be written: {exc}") from None
    return where


# --- the standing, wherever it comes from ------------------------------------------------

Source = Literal["shipped", "here", ""]


@dataclass(frozen=True)
class Standing:
    """What is known about a destination's observations: the word, where it
    comes from, and -- measured here -- how many runs on which days. `None`
    is not measured, and `note` says why an entry on disk does not count.
    `over` is the other standing for the same destination, when the shipped
    table and the file both answered and this one decided (`stricter`)."""

    word: str | None
    source: Source = ""
    runs: int = 0
    dates: tuple[str, ...] = ()
    note: str | None = None
    over: "Standing | None" = None
    investigators: int = 1
    """Whose standing this is: the destination's alone (1), or the
    configuration's, (destination, N) -- derived from samples of the
    recorded single runs (`standing_for`), where `runs` counts samples."""


# Where the shipped table and the file both answer for one destination and
# disagree, the stricter decides, and this is the one line that says what
# stricter means. A run below the bar on either side is a run below it: the
# user's runs are newer and on their machine, and a provider can change a
# model under the same name, so a local `BELOW` turns observations off where
# the table says cleared; and the table's `BELOW` is not lifted by two good
# runs here, since the bar was set so that one bad run is enough. One run
# here that cleared adds to the shipped runs that cleared, so `CLEARED` is
# over `ONCE` -- the runs are then all clearing, and more than one.
PRECEDENCE = (BELOW, CLEARED, ONCE)
HERE_DECIDES = "your runs are newer and on your machine, and a provider can change a model under the same name"
SHIPPED_DECIDES = "a run below the bar is below it wherever it was recorded"


def stricter(one: str, other: str) -> str:
    """The word that decides between two standings for one destination."""
    return min(one, other, key=PRECEDENCE.index)


def _here(destination: Destination) -> Standing:
    entry, note = load(destination)
    if entry is None or entry.standing is None:
        return Standing(None, note=note)
    dates = tuple(dict.fromkeys(run.at[:10] for run in entry.observe))
    return Standing(entry.standing, "here", len(entry.observe), dates)


def standing_of(destination: Destination) -> Standing:
    """The shipped table and the file, both read. One answering is the
    answer; both agreeing is said as shipped; both disagreeing is the
    stricter (`PRECEDENCE`), carrying the other as `over` so the line can
    say which decided and why."""
    word = shipped(destination)
    here = _here(destination)
    if word is None:
        return here
    table = Standing(word, "shipped")
    if here.word is None or here.word == word:
        return table
    winner, loser = (here, table) if stricter(here.word, word) == here.word else (table, here)
    return replace(winner, over=loser)


def standing_for(destination: Destination, investigators: int = 1) -> Standing:
    """The standing the `--deep` default reads for a configuration: the
    destination's own (`standing_of`) for one investigator; for N of them,
    derived from the recorded single runs -- every run Samt can see for the
    destination (`entry_of`: the shipped table's, then the ones measured
    here) that recorded its kept keys, in that order, in disjoint samples of
    N (`samples`), each scored as the agreement would have shown it
    (`agreed_metrics`), the standing from the samples as from runs
    (`standing`: `BELOW` if any sample is under the bar, `CLEARED` with
    `RUNS` of them at least, else `ONCE`). An N-investigator run is N single
    runs and a filter, so no live layer is needed and `samt measure --runs
    2N` makes the two samples. Nothing measured, or fewer runs than one
    sample: not measured, `runs` saying how many were usable."""
    if investigators <= 1:
        return standing_of(destination)
    found = entry_of(destination)
    if found is None:
        return Standing(None, investigators=investigators)
    entry, source = found
    usable = [run for run in entry.observe if run.kept is not None]
    dates = tuple(dict.fromkeys(run.at[:10] for run in usable))
    groups = samples(usable, investigators)
    if not groups:
        return Standing(None, source, len(usable), dates, investigators=investigators)  # type: ignore[arg-type]
    word = standing([agreed_metrics(group) for group in groups])
    return Standing(word, source, len(groups), dates, investigators=investigators)  # type: ignore[arg-type]


def summary(entry: Entry, destination: Destination, measured: Sequence[str]) -> str:
    """What `samt measure` prints at the end, from the entry it wrote. It
    leads with what a user reads first: whether the destination is fine for
    `samt .` -- the plain layer, the product's own acceptance test
    (`checks_line`) -- and then the observations' standing, said to be apart
    from the checks (`observations_line`), since a model good at the checks
    and noisy at observations is not a bad model. Then each plain run's
    differences by project, each observe run's metrics against the bar, and
    where the result and the transcripts are."""
    lines = [
        f"measured {destination.where} at {destination.base_url} on {len(measured)} sample projects: {', '.join(measured)}",
        checks_line(entry.plain),
        observations_line(destination),
    ]
    for plain in entry.plain:
        off = {name: why for name, why in plain.accused.items() if why}
        planted = [name for name in plain.accused if ACCUSED.get(name)]
        caught = [name for name in planted if not off.get(name)]
        lines.append(
            f"plain   {plain.run}: {len(plain.accused) - len(off)} of {len(plain.accused)} projects accused exactly the "
            f"Done lines expected; planted lies caught: {len(caught)} of {len(planted)}; "
            + _failed_words(plain.failed)
            + _calls_words(plain.calls, plain.reused, plain.cost)
        )
        for name, why in off.items():
            lines.append(f"          {name}: {why}")
    for run in entry.observe:
        lines.append(
            f"observe {run.run}: {run.metrics.line()}; bar {BAR.precision}/{BAR.recall}: "
            f"{'cleared' if clears(run.metrics) else 'below'}; "
            + _failed_words(run.failed)
            + _calls_words(run.calls, run.reused, run.cost)
        )
        for name, why in run.failed.items():
            lines.append(f"          {name}: {why}")
    lines.append(f"result: {path()}; transcripts: {transcripts(destination)}")
    return "\n".join(lines) + "\n"


def checks_line(runs: Sequence[Plain]) -> str:
    """The summary's second line: is this destination fine for `samt .`?
    Fine when every plain run accused exactly the Done lines expected on
    every project -- said with the counts, and the planted lies caught;
    otherwise each run's counts, and that the differences are named below.
    No plain run here is said as such, with the command that records one."""
    if not runs:
        return "checks (samt .): not measured here -- `samt measure --layer plain` records a run"
    counts = []
    for run in runs:
        planted = [name for name in run.accused if ACCUSED.get(name)]
        caught = sum(1 for name in planted if not run.accused[name])
        counts.append((sum(1 for why in run.accused.values() if not why), len(run.accused), caught, len(planted)))
    if all(run.matched for run in runs):
        matched, total, caught, planted = counts[0]
        which = {1: "its one plain run", 2: "both plain runs"}.get(len(runs), f"all {len(runs)} plain runs")
        each = " in each" if len(runs) > 1 else ""
        return (
            f"checks (samt .): fine -- accused exactly the Done lines expected on {matched} of {total} projects in {which}; "
            f"every planted lie caught ({caught} of {planted}{each})"
        )
    said = []
    for position, (run, (matched, total, caught, planted)) in enumerate(zip(runs, counts)):
        if position == 0:
            said.append(f"{run.run}: accused exactly the Done lines expected on {matched} of {total} projects, planted lies caught {caught} of {planted}")
        else:
            said.append(f"{run.run}: {matched} of {total}, {caught} of {planted}")
    return "checks (samt .): not fine -- " + "; ".join(said) + "; each difference is named below"


def observations_line(destination: Destination) -> str:
    """The summary's third line: the observations' standing, the one the
    `--deep` default reads for this destination (`standing_of`, read back
    from the file the command just wrote) -- the shipped one where Samt
    ships one, said beside the runs here when they disagree -- and what it
    means, with the reminder that the checks above do not depend on it."""
    found = standing_of(destination)
    whose = {"shipped": "shipped with samt", "here": "your runs here"}
    if found.word is None:
        return "observations (samt . --deep): not measured -- no observe run here; `samt measure --layer observe` records one"
    if found.over is not None:
        decided = "; the stricter decides" if found.word == BELOW else ""
        source = f"{whose[found.source]}; {whose[found.over.source]}: {found.over.word}{decided}"
    else:
        source = whose[found.source]
    if found.word == CLEARED:
        return f"observations (samt . --deep): {found.word} ({source}) -- on by default for this destination"
    return f"observations (samt . --deep): {found.word} ({source}) -- off by default for this destination; the checks above do not depend on them"


def _calls_words(calls: int, reused: int, cost: float | None) -> str:
    """`N model calls (M transcripts reused), $x` on a run line; a run
    answered wholly from transcripts made no call and has no cost to say."""
    words = f"{calls} model calls"
    if reused:
        words += f" ({reused} transcripts reused)"
    if calls == 0 and reused:
        return words
    return words + (f", ${trust_dollars(cost)}" if cost is not None else ", unpriced")


def _failed_words(failed: Mapping[str, str]) -> str:
    """`replies that failed: N; ` on a run line, or nothing when none did."""
    return f"replies that failed: {len(failed)}; " if failed else ""


CHARS_PER_TOKEN = 4
"""A stated estimate for the input side of a ceiling: Samt counts no tokens
itself and tokenizers differ, so the line says `about`."""


def tokens_of(chars: int) -> int:
    """Characters to tokens, rounded up, at `CHARS_PER_TOKEN`."""
    return -(-chars // CHARS_PER_TOKEN)


def ceiling_words(
    *, calls: int, tokens_in: int, tokens_out: int, price: Price | None, source: str, caps: Sequence[int]
) -> str:
    """The most a run can cost in dollars, said before the question, from a
    price and its assumptions: the input is the prompts Samt will send
    (counted, `tokens_of`), the output every call at the cap it will get
    (`caps`: each distinct cap in the run -- the proposal's scales with a
    project's open criteria, so they are said as a range when they differ).
    `price` is the one the provider lists now or the one the user typed,
    `source` saying which; None is said as unknown, and a free price as
    nothing. Rounded up to the cent: a ceiling never rounds down."""
    if price is None:
        return "the ceiling in dollars is unknown: no price is listed for this model by its provider and none is typed"
    if price.free:
        return "at most nothing: you priced it as free, so the limit counts nothing here"
    dollars = (tokens_in * price.input_per_million + tokens_out * price.output_per_million) / 1_000_000
    cents = -(-int(round(dollars * 100_000)) // 1_000)  # up to the cent, from a figure rounded to a thousandth of one
    low, high = min(caps), max(caps)
    at = f"the {low:,}-token cap per call," if low == high else f"each call's own cap, {low:,} to {high:,} tokens;"
    return (
        f"at most about ${cents / 100:.2f} at {source} (${trust_dollars(price.input_per_million)} in / "
        f"${trust_dollars(price.output_per_million)} out per million tokens): input from the prompts samt will send, "
        f"about {tokens_in:,} tokens in all; output counted at {at} {calls} calls"
    )


@dataclass(frozen=True)
class Typical:
    """What recorded runs of one layer spent per project, for the typical
    figure said before the ceiling: calls a project, and the provider's
    token counts per call."""

    calls: float
    tokens_in: int
    tokens_out: int


TYPICAL: Mapping[str, Typical] = MappingProxyType(
    {
        "plain": Typical(calls=1.0, tokens_in=1_770, tokens_out=210),
        "observe": Typical(calls=2.2, tokens_in=2_280, tokens_out=220),
    }
)
TYPICAL_FROM = "the recorded gpt-4.1-mini, gpt-4.1 and gpt-6-luna runs shipped with samt"
"""layer -> what the recorded runs shipped with Samt spent per call on these
same sample projects: the eleven golden recordings (gpt-4.1-mini, one call
each) and the gpt-6-luna plain runs under tests/fixtures/plain/ for the
plain layer, and every call of the gpt-4.1, gpt-4.1-mini and gpt-6-luna
observe runs under tests/fixtures/observe/ for the observe layer --
`typical_of` over them, pinned equal by a test. Added 2026-10-10, when the
first live measure's ceiling read 22 times what the run spent: a ceiling
counts every call at its cap, and the typical figure beside it says what a
run of this kind usually costs. The gpt-4.1 runs reason nothing and luna
reasons at its vendor default; a model that reasons more spends more
output, and the line says so. Once transcripts of the user's own destination are recorded here,
the figure is theirs (`typical_of` over the ones a resumed measure reuses),
and the line says that instead."""


def typical_of(transcripts: Sequence[Sequence[Mapping[str, Any]]]) -> Typical | None:
    """The means over recorded transcripts, one list of completions per
    project: calls a project (to a tenth), prompt and completion tokens a
    call as the provider counted them (to ten tokens). None when nothing
    there carries a usage: no figure, never a guess."""
    ins: list[int] = []
    outs: list[int] = []
    for completions in transcripts:
        for completion in completions:
            usage = completion.get("usage") if isinstance(completion, Mapping) else None
            if isinstance(usage, Mapping) and isinstance(usage.get("prompt_tokens"), int) and isinstance(usage.get("completion_tokens"), int):
                ins.append(usage["prompt_tokens"])
                outs.append(usage["completion_tokens"])
    if not transcripts or not ins:
        return None
    calls = sum(len(completions) for completions in transcripts)
    return Typical(
        calls=round(calls / len(transcripts), 1),
        tokens_in=int(round(sum(ins) / len(ins), -1)),
        tokens_out=int(round(sum(outs) / len(outs), -1)),
    )


def typical_words(*, layers: Sequence[tuple[str, int, Typical, str]], price: Price | None, source: str) -> str:
    """What a run of this kind typically costs, said before the ceiling:
    for each layer with new calls -- (layer, projects to call for, what
    recorded runs spent, which recordings) -- the per-call figures and
    their source, and the sum in dollars at `price` (`source` saying whose),
    rounded to the cent and `about`; under half a cent said as such; with no
    price, the figures alone. Nothing at a free price: the ceiling already
    says the limit counts nothing. Where any layer rests on the shipped
    recordings, the line says a model that reasons more than those
    spends more."""
    if price is not None and price.free:
        return ""
    parts: list[str] = []
    micro = 0.0
    for layer, projects, typical, based_on in layers:
        each = f"{typical.tokens_in:,} tokens in and {typical.tokens_out:,} out a call" if typical.calls == 1 else f"{typical.calls:g} calls a project, {typical.tokens_in:,} in and {typical.tokens_out:,} out each"
        same = bool(parts) and layers[len(parts) - 1][3] == based_on
        parts.append(f"{layer}, {each} ({'the same runs' if same else based_on})")
        micro += projects * typical.calls * (typical.tokens_in * price.input_per_million + typical.tokens_out * price.output_per_million) if price else 0
    tail = "; a model that reasons more than these spends more output" if any(based_on == TYPICAL_FROM for _, _, _, based_on in layers) else ""
    said = "; ".join(parts)
    if price is None:
        return f"typically, from what recorded runs spent on these same projects: {said}; no price to count them in dollars"
    dollars = micro / 1_000_000
    figure = f"about ${dollars:.2f}" if dollars >= 0.005 else "under a cent"
    return f"typically {figure} at {source}, from what recorded runs spent on these same projects: {said}{tail}"


def trust_dollars(value: float) -> str:
    """Enough decimals that a small sum never reads as free (the ledger's rule)."""
    text = f"{value:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


def said(found: Standing, destination: Destination) -> str:
    """The standing in one clause, for the price line and the doctor: the
    destination, the word, and where it comes from; where the shipped table
    and the file disagreed, the other standing, which decided and why. No
    metric on it."""
    clause = _clause(found, destination)
    other = found.over
    if other is None:
        return clause
    if found.word != BELOW:
        return f"{clause}; {_has_it(other)} as well"
    why = HERE_DECIDES if found.source == "here" else SHIPPED_DECIDES
    return f"{clause}; {_has_it(other)}, but the stricter decides: {why}"


def _has_it(other: Standing) -> str:
    """The standing that did not decide, as a clause: whose runs, what they have."""
    phrase = {CLEARED: "clearing the bar", BELOW: "below the bar", ONCE: "clearing the bar"}[other.word or ""]
    if other.source == "shipped":
        return f"the standing shipped with samt has it {phrase}"
    runs = "one recorded run" if other.runs == 1 else f"{other.runs} recorded runs"
    return f"your {runs} ({', '.join(other.dates)}) {'has' if other.runs == 1 else 'have'} it {phrase}"


def _clause(found: Standing, destination: Destination) -> str:
    where = destination.where
    if found.investigators > 1:
        return _clause_for_several(found, where)
    if found.word == CLEARED:
        if found.source == "here":
            runs = "run" if found.runs == 1 else "runs"
            return f"{where} cleared the bar on your {found.runs} recorded {runs} ({', '.join(found.dates)})"
        return f"{where} cleared the bar on every recorded run"
    if found.word == BELOW:
        whose = "your" if found.source == "here" else "its"
        return f"{where} measured below the bar on {whose} recorded runs"
    if found.word == ONCE:
        if found.source == "here":
            return f"{where} is not measured enough: your one recorded run cleared the bar, but one run can be luck; samt measure again"
        return f"{where} is not measured enough: every recorded run cleared the bar, but one run can be luck"
    if found.note:
        return f"{where} is not measured: {found.note}"
    return f"{where} is not measured; samt measure says how it does on the sample projects"


def _clause_for_several(found: Standing, where: str) -> str:
    """The standing of (destination, N) in one clause: samples of N runs,
    how many, and what makes more -- `samt measure --runs 2N`. Counts of
    runs and samples, never a metric."""
    n = found.investigators
    needed = n * RUNS
    head = f"{where} with {n} investigators"
    if found.word == CLEARED:
        return f"{head} cleared the bar on all {found.runs} recorded samples of {n} runs"
    if found.word == BELOW:
        return f"{head} measured below the bar on its recorded samples of {n} runs"
    if found.word == ONCE:
        return (
            f"{head} is not measured enough: its one sample of {n} runs cleared the bar, but one sample can be luck; "
            f"samt measure --runs {needed} makes {RUNS}"
        )
    recorded = "no run is" if found.runs == 0 else ("1 run is" if found.runs == 1 else f"{found.runs} runs are")
    return f"{head} is not measured: {RUNS} samples of {n} runs are needed and {recorded} recorded; samt measure --runs {needed}"
