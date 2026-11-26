"""The measure's own module: the shipped projects, the standing, and the file beside trust.json.

The arithmetic of `metrics` and `clears` is pinned in
`tests/golden/test_observed.py`, which imports it from here so that the test
and `samt measure` share one source. This file pins what is new with the
command: the shipped set and its digest, the standing keyed by a destination
rather than a model name, the stricter of the shipped table and the file
deciding where both answer, and the file -- round-tripped, sealed with a fingerprint, bound to the digest of
the projects it was measured on, and read as "not measured" when any of
that is off. `tests/conftest.py` redirects `trust.config_dir`, so nothing
here touches the developer's own file.
"""

import json
from pathlib import Path

import openai  # at collection time: boundary tests drop it from sys.modules, and a later import is another module
import pytest

from samt import measure, screen, trust
from samt.measure import (
    BELOW,
    CLEARED,
    GOLDENS,
    ONCE,
    Entry,
    Plain,
    Run,
    Standing,
    key,
    openrouter,
    said,
    slug,
    standing_of,
)
from samt.trust import Destination

OPENAI = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
LOCAL = Destination(provider="local", model="llama3", base_url="http://localhost:11434/v1")


def run(number: int, *, hits: int = 4, admitted: int = 4, found: int = 4, at: str = "2026-10-09T10:00:00Z", failed: dict[str, str] | None = None) -> Run:
    return Run(at=at, run=f"run{number}", admitted=admitted, hits=hits, planted=4, found=found, calls=40, cost=0.5, failed=failed or {})


def entry(destination: Destination = OPENAI, *runs: Run, goldens: str | None = None) -> Entry:
    return Entry(destination=destination, goldens=measure.digest() if goldens is None else goldens, observe=tuple(runs))


# --- the shipped projects -------------------------------------------------------------------


def test_the_shipped_projects_are_inside_the_package_and_the_digest_follows_their_bytes(tmp_path: Path, monkeypatch):
    assert GOLDENS.parent.name == "samt" and GOLDENS.name == "goldens"
    assert "planted" in measure.goldens() and "moving" in measure.goldens()
    assert measure.EXCLUDED == {"moving"} | measure.SIX_LANGUAGES | measure.ANY_SCRIPT | measure.AGENTS_ONLY and measure.EXCLUDED < set(measure.goldens())
    assert measure.SIX_LANGUAGES == {"java_auth", "csharp_auth", "php_shop", "ruby_shop", "kotlin_auth", "swift_auth"}
    assert measure.ANY_SCRIPT == {"arabic_shop"}
    assert not (measure.SIX_LANGUAGES | measure.ANY_SCRIPT | measure.AGENTS_ONLY) & set(measure.MEASURED_ON)
    assert measure.RUN_TESTS < set(measure.goldens())
    before = measure.digest()
    assert before == measure.digest() and len(before) == 64
    # A copy with one byte changed is another set; a cache is not a file of the set.
    copied = tmp_path / "goldens"
    import shutil

    shutil.copytree(GOLDENS, copied, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(measure, "GOLDENS", copied)
    assert measure.digest() == before
    (copied / "planted" / "__pycache__").mkdir()
    (copied / "planted" / "__pycache__" / "x.pyc").write_bytes(b"cache")
    assert measure.digest() == before
    # A project the measure never visits is not a file of the set (2026-10-12):
    # a byte under an excluded golden, or a new golden beside them, leaves
    # every standing measured here standing.
    (copied / "moving" / "extra.txt").write_bytes(b"not measured on")
    (copied / "kotlin_auth" / "FINAL_RESULT.md").write_bytes(b"# changed\n\n## Phase 1 -- x\n- y\n")
    (copied / "brand_new" ).mkdir()
    (copied / "brand_new" / "FINAL_RESULT.md").write_bytes(b"# new\n\n## Phase 1 -- x\n- y\n")
    assert measure.digest() == before
    # A measured project's byte moves it, and so does membership: the paths
    # are hashed, so a name joining MEASURED_ON is another set.
    goal = copied / "planted" / "FINAL_RESULT.md"
    goal.write_bytes(goal.read_bytes() + b"\n- one more line\n")
    changed = measure.digest()
    assert changed != before
    monkeypatch.setattr(measure, "MEASURED_ON", (*measure.MEASURED_ON, "kotlin_auth"))
    assert measure.digest() != changed


# --- the destination is the key ------------------------------------------------------------------


def test_the_standing_is_a_destinations_never_a_model_names():
    through_openrouter = openrouter("openai/gpt-4.1")
    assert measure.shipped(through_openrouter) == CLEARED
    # The same id through another row, or at another endpoint, is another destination.
    assert measure.shipped(Destination(provider="openai", model="openai/gpt-4.1", base_url="https://api.openai.com/v1")) is None
    assert measure.shipped(Destination(provider="openrouter", model="openai/gpt-4.1", base_url="https://other.example/v1")) is None
    # Matched as `Destination.covers` matches: the row case-folded, a trailing slash forgiven.
    assert measure.shipped(Destination(provider="OpenRouter", model="openai/gpt-4.1", base_url=measure.OPENROUTER_URL + "/")) == CLEARED
    assert key(Destination(provider="OpenRouter", model="m", base_url="https://x/v1/")) == key(Destination(provider="openrouter", model="m", base_url="https://x/v1"))
    assert key(OPENAI) != key(Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v2"))
    assert slug(OPENAI) == "openai--gpt-5" and slug(LOCAL) == "local--llama3--localhost-11434"
    assert slug(Destination(provider="local", model="a/b:c", base_url="http://10.0.0.5:8000/v1")) == "local--a--b-c--10.0.0.5-8000"


def test_every_shipped_standing_is_one_of_the_three_words():
    assert {entry.standing for entry in measure.MEASURED.values()} <= {CLEARED, BELOW, ONCE}
    assert all(each.provider == "openrouter" and each.base_url == measure.OPENROUTER_URL for each in measure.MEASURED)
    assert all(entry.destination == each and entry.goldens == measure.SHIPPED for each, entry in measure.MEASURED.items())


# --- the rank: the default is derived, never written ----------------------------------

URL = measure.OPENROUTER_URL


def plain_run(number: int, *, off: tuple[str, ...] = (), failed: tuple[str, ...] = (), cost: float | None = 0.01, at: str = "2026-10-09T10:00:00Z") -> Plain:
    accused = dict.fromkeys(measure.MEASURED_ON, "")
    for name in off:
        accused[name] = "accused nothing; expected 'x'"
    for name in failed:
        accused[name] = f"{measure.NO_REPORT}a reply that fit nothing"
    return Plain(at=at, run=f"run{number}", accused=accused, calls=18, cost=cost)


def full(destination: Destination = OPENAI, *, plain=None, observe=None) -> Entry:
    """A rankable entry: two complete runs of each layer, fine and perfect unless told otherwise."""
    return Entry(
        destination=destination,
        goldens=measure.digest(),
        plain=tuple(plain if plain is not None else (plain_run(1), plain_run(2))),
        observe=tuple(observe if observe is not None else (run(1), run(2))),
    )


def test_an_entry_ranks_only_with_two_complete_runs_of_each_layer():
    assert measure.rankable(full())
    assert not measure.rankable(entry(OPENAI, run(1), run(2)))  # observe alone: never shown fine for samt .
    assert not measure.rankable(Entry(destination=OPENAI, goldens=measure.digest(), plain=(plain_run(1), plain_run(2))))
    assert not measure.rankable(full(plain=[plain_run(1)]))
    assert not measure.rankable(full(observe=[run(1)]))
    shipped = {each.model: measure.rankable(entry_) for each, entry_ in measure.MEASURED.items()}
    assert shipped == {"openai/gpt-6-luna": True, "openai/gpt-4.1": False, "openai/gpt-4.1-mini": False}


def test_the_rank_key_is_the_decision_rule_in_order():
    rank_key = measure.rank_key
    fine = full()
    # 1. Plain fine on every run beats any precision: a model that misses a
    # planted lie is not a default, whatever its observations do.
    noisy = full(observe=[run(1, hits=2), run(2, hits=2)])  # precision 0.5 twice
    off = full(plain=[plain_run(1), plain_run(2, off=("planted",))])  # precision 1.0 twice, one lie missed
    assert rank_key(noisy) < rank_key(off)
    # 2. Among the fine, the lowest run's precision decides, the mean breaks a tie.
    uneven = full(observe=[run(1, hits=4), run(2, hits=2)])  # 1.0 and 0.5
    even = full(observe=[run(1, hits=3), run(2, hits=3)])  # 0.75 and 0.75
    better_mean = full(observe=[run(1, hits=4), run(2, hits=3)])  # 1.0 and 0.75
    assert rank_key(even) < rank_key(uneven)
    assert rank_key(better_mean) < rank_key(even)
    # A run that showed nothing has no precision and ranks under one that showed something wrong.
    nothing = full(observe=[run(1, admitted=0, hits=0, found=0), run(2, admitted=0, hits=0, found=0)])
    assert rank_key(noisy) < rank_key(nothing)
    # 3. Then replies that failed the schema, over every run of both layers.
    failed = full(observe=[run(1), run(2, failed={"stub": "a reply that fit nothing"})])
    assert rank_key(fine) < rank_key(failed)
    # 4. Then the cost of one plain run plus one observe run, the mean of each; an unpriced run last.
    cheap = full(plain=[plain_run(1, cost=0.001), plain_run(2, cost=0.001)])
    unpriced = full(observe=[run(1).model_copy(update={"cost": None}), run(2)])
    assert rank_key(cheap) < rank_key(fine) < rank_key(unpriced)
    # 5. Then the earliest recording.
    older = full(plain=[plain_run(1, at="2026-10-01T00:00:00Z"), plain_run(2)])
    assert rank_key(older) < rank_key(fine)
    # The key is the rule, readable: fine first, precision, mean, failed, unpriced, cost, earliest.
    assert rank_key(fine) == (False, -1.0, -1.0, 0, False, 0.01 + 0.5, "2026-10-09T10:00:00Z")
    # The shipped winner says itself in words, and no number is among them.
    [luna] = [entry_ for each, entry_ in measure.MEASURED.items() if each.model == "openai/gpt-6-luna"]
    said = measure.Ranked(luna.destination, luna, "shipped").words
    assert said == "fine for samt check on 2 runs; observations below the bar; no failed replies"
    assert measure.Ranked(OPENAI, off, "here").words == "not fine for samt check on 1 of 2 runs; observations cleared the bar; no failed replies"
    assert measure.Ranked(OPENAI, failed, "here").words.endswith("; investigator replies failed on 1 of 36 sample projects")


ALL_FAILED = dict.fromkeys(measure.MEASURED_ON, "a reply that fit nothing")


def test_the_words_say_failed_replies_per_layer_and_where_a_layer_cannot_work():
    # Found 2026-10-10: a model whose investigator failed every turn read as
    # "below the bar", which is true and tells the user nothing -- `samt .
    # --deep` will not work with it at all. One function says it, for the
    # rank, setup's list and the doctor.
    words = measure.entry_words
    assert words(full()) == "fine for samt check on 2 runs; observations cleared the bar; no failed replies"
    # Some failed on each layer: a clause each, counted over every run's projects.
    some = full(plain=[plain_run(1, failed=("stub",)), plain_run(2)], observe=[run(1, failed={"stub": "x", "web": "y"}), run(2)])
    assert words(some) == (
        "not fine for samt check on 1 of 2 runs; observations cleared the bar; "
        "samt check replies failed on 1 of 36 sample projects; investigator replies failed on 2 of 36 sample projects"
    )
    # Every investigator reply failed: the observation word is dropped -- "below the bar" was never the reason.
    deep_dead = full(observe=[run(1, admitted=0, hits=0, found=0, failed=ALL_FAILED), run(2, admitted=0, hits=0, found=0, failed=ALL_FAILED)])
    assert words(deep_dead) == (
        "fine for samt check on 2 runs; investigator replies failed on 36 of 36 sample projects: samt check --deep will not work with it"
    )
    # Every plain reply failed: the same for samt check itself.
    plain_dead = full(plain=[plain_run(1, failed=measure.MEASURED_ON), plain_run(2, failed=measure.MEASURED_ON)])
    assert words(plain_dead) == (
        "samt check replies failed on 36 of 36 sample projects: samt check will not work with it; observations cleared the bar"
    )
    # A layer never measured is said as such, and has no failure clause.
    assert words(entry(OPENAI, run(1), run(2))) == "samt check not measured; observations cleared the bar; no failed replies"
    assert words(Entry(destination=OPENAI, goldens="x", plain=(plain_run(1),))) == "fine for samt check on 1 run; observations not measured; no failed replies"
    # No metric among the words: replies are counted, quality is not scored.
    assert "precision" not in words(some) and "recall" not in words(some)


def test_an_observe_run_visits_every_measured_project_so_its_count_is_runs_times_the_set():
    # The observe layer's n is runs x len(MEASURED_ON): a complete run visits
    # the whole open set (the measure boundary), and every shipped observe
    # run under tests/fixtures/observe/ holds exactly one transcript per
    # project of it -- no field in the schema has to carry the count.
    fixtures = Path(__file__).resolve().parent / "fixtures" / "observe"
    for slug_dir in sorted(fixtures.iterdir()):
        for run_dir in sorted(slug_dir.iterdir()):
            assert sorted(each.stem for each in run_dir.glob("*.json")) == list(measure.MEASURED_ON), run_dir
    failed = measure.failed_of(full(observe=[run(1, failed={"stub": "x"}), run(2)]))
    assert (failed.observe, failed.observe_of, failed.plain, failed.plain_of) == (1, 36, 0, 36)


def test_failed_on_merges_the_shipped_runs_with_the_ones_measured_here():
    luna = measure.openrouter("openai/gpt-6-luna")
    shipped = measure.failed_on(luna)
    assert shipped is not None and (shipped.observe, shipped.observe_of, shipped.plain, shipped.plain_of) == (0, 36, 0, 36)
    assert measure.failed_on(OPENAI) is None  # nothing shipped, nothing here
    # Measured here too: every run of both sides is counted, as the rank merges them.
    here = full(luna, observe=[run(1, failed={"stub": "x"}), run(2)])
    measure.save(here)
    merged = measure.failed_on(luna)
    assert (merged.observe, merged.observe_of, merged.plain, merged.plain_of) == (1, 72, 0, 72)
    found, source = measure.entry_of(luna)
    assert source == "shipped and here" and len(found.observe) == 4
    # An entry here that samt cannot confirm is not counted.
    measure.path().write_text(measure.path().read_text(encoding="utf-8").replace('"x"', '"edited"'), encoding="utf-8")
    assert measure.failed_on(luna).observe_of == 36


def test_short_words_is_one_plain_sentence_per_model_without_counts():
    luna = measure.openrouter("openai/gpt-6-luna")
    assert measure.short_words(measure.MEASURED[luna]) == "works"
    for destination, entry in measure.MEASURED.items():
        sentence = measure.short_words(entry)
        assert not any(ch.isdigit() for ch in sentence), (destination, sentence)
        assert sentence.split(";")[0] in ("works", "samt check sometimes fails", "samt check not measured", measure.PLAIN_DEAD), (destination, sentence)
        assert "; samt . --deep" in sentence or ";" not in sentence, (destination, sentence)


def test_offered_is_the_measured_default_and_every_model_measured_here_ranked_first_then_by_date():
    luna = measure.openrouter("openai/gpt-6-luna")
    deep = measure.openrouter("deepseek/deepseek-v4.1-flash")
    mimo = measure.openrouter("xiaomi/mimo-v2.6-flash")
    young = measure.openrouter("z/one-run-only")
    # Nothing measured here: the default alone.
    rows, uncounted = measure.offered("openrouter", URL, luna.model)
    assert [each.destination.model for each in rows] == [luna.model] and uncounted is None
    assert rows[0].here is False and rows[0].ranked and rows[0].words == measure.entry_words(measure.MEASURED[luna])
    # Measured here: ranked by the rule, then the unrankable by date.
    measure.save(full(deep, observe=[run(1, hits=2), run(2, hits=2, failed={"stub": "x"})]))  # below luna's lowest run
    measure.save(full(mimo, observe=[run(1, admitted=0, hits=0, found=0, failed=ALL_FAILED), run(2, admitted=0, hits=0, found=0, failed=ALL_FAILED)]))
    measure.save(Entry(destination=young, goldens=measure.digest(), plain=(plain_run(1, at="2026-10-01T00:00:00Z"),)))
    rows, uncounted = measure.offered("openrouter", URL, luna.model)
    assert [each.destination.model for each in rows] == [luna.model, deep.model, mimo.model, young.model]
    assert [each.here for each in rows] == [False, True, True, True]
    assert [each.ranked for each in rows] == [True, True, True, False]
    assert rows[3].missing == "2 runs of each layer needed"
    assert rows[2].words.endswith("investigator replies failed on 36 of 36 sample projects: samt check --deep will not work with it")
    # One plain sentence each for setup's screen, no count in it: the counts are the doctor's.
    assert rows[0].sentence == "works"
    assert rows[2].sentence.endswith(measure.DEEP_DEAD) and not any(ch.isdigit() for ch in rows[2].sentence)
    # Another row, another endpoint: not offered here.
    measure.save(full(OPENAI))
    assert all(each.destination.provider == "openrouter" for each in measure.offered("openrouter", URL, luna.model)[0])
    # An entry samt cannot confirm is counted in one line and never offered: a model id an agent wrote is no pick.
    where = measure.path()
    where.write_text(where.read_text(encoding="utf-8").replace("z/one-run-only", "z/agent-wrote-this"), encoding="utf-8")
    rows, uncounted = measure.offered("openrouter", URL, luna.model)
    assert "z/agent-wrote-this" not in [each.destination.model for each in rows]
    # One short line in the user's words (decided 2026-10-26); the whole note
    # is `samt doctor`'s measured line.
    assert uncounted == "1 result samt measure saved here is not used (samt cannot confirm it wrote it); samt measure makes new ones."
    assert measure.uncounted_words([measure.UNCONFIRMED, measure.UNCONFIRMED]).startswith("2 results samt measure saved here are not used (samt cannot confirm it wrote them)")
    assert "older set of sample projects" in measure.uncounted_words([measure.OLDER_GOLDENS])
    assert "samt doctor says why" in measure.uncounted_words(["the file cannot be read", measure.OLDER_GOLDENS])


def test_ranked_is_by_row_and_endpoint_shipped_first_then_here_and_one_destination_on_both_sides_is_one_entry():
    found = measure.ranked("openrouter", URL)
    assert [each.destination.model for each in found] == ["openai/gpt-6-luna"] and found[0].source == "shipped"
    assert measure.ranked("openai", "https://api.openai.com/v1") == ()
    assert measure.ranked("local", None) == ()
    # Measured here on another row: ranked there, at that endpoint alone.
    measure.save(full(OPENAI))
    [mine] = measure.ranked("openai", "https://api.openai.com/v1")
    assert mine.destination == OPENAI and mine.source == "here"
    assert measure.ranked("openai", "https://api.openai.com/v2") == ()
    # A better entry here outranks the shipped one; the row is matched as `covers` matches.
    measure.save(full(openrouter("x/better")))
    assert [each.destination.model for each in measure.ranked("OpenRouter", URL + "/")] == ["x/better", "openai/gpt-6-luna"]
    # One destination on both sides is ranked as one entry, every run of both: the stricter word falls out.
    measure.save(full(openrouter("openai/gpt-6-luna")))
    both = next(each for each in measure.ranked("openrouter", URL) if each.destination.model == "openai/gpt-6-luna")
    assert both.source == "shipped and here" and len(both.entry.observe) == 4 and len(both.entry.plain) == 4
    assert both.entry.standing == BELOW and "below the bar" in both.words
    # An entry here that samt cannot confirm is no candidate: the shipped one stands alone again.
    document = json.loads(measure.path().read_text(encoding="utf-8"))
    for name in document["destinations"]:
        document["destinations"][name]["observe"][0]["hits"] = 0
    measure.path().write_text(json.dumps(document), encoding="utf-8")
    found = measure.ranked("openrouter", URL)
    assert [(each.destination.model, each.source) for each in found] == [("openai/gpt-6-luna", "shipped")]
    # An entry here with one layer only is a standing, never a candidate.
    measure.save(entry(openrouter("y/observed"), run(1), run(2)))
    assert [each.destination.model for each in measure.ranked("openrouter", URL)] == ["openai/gpt-6-luna"]


def test_the_derived_default_is_the_first_ranked_the_list_shows():
    assert measure.derived("openai", "https://api.openai.com/v1", None) is None
    trusted = measure.derived("openrouter", URL, None)
    assert trusted is not None and trusted.chosen is not None
    assert trusted.chosen.destination.model == "openai/gpt-6-luna" and trusted.confirmed is None and trusted.passed == ()
    listing = measure.Listing(ids=frozenset({"openai/gpt-6-luna", "other"}), tools={"openai/gpt-6-luna": True})
    confirmed = measure.derived("openrouter", URL, listing)
    assert confirmed is not None and confirmed.chosen is not None and confirmed.confirmed is True
    # The top not on the list: the next in rank, the passed one named. None on it: nothing chosen.
    measure.save(full(openrouter("x/better")))
    gone = measure.derived("openrouter", URL, listing)
    assert gone is not None and gone.chosen is not None and gone.chosen.destination.model == "openai/gpt-6-luna"
    assert [each.destination.model for each in gone.passed] == ["x/better"] and gone.confirmed is True
    none = measure.derived("openrouter", URL, measure.Listing(ids=frozenset({"other"})))
    assert none is not None and none.chosen is None and none.confirmed is False
    assert [each.destination.model for each in none.passed] == ["x/better", "openai/gpt-6-luna"]
    # On OpenRouter the list says which ids take a forced tool call; one that does not is passed.
    no_tools = measure.Listing(ids=frozenset({"x/better", "openai/gpt-6-luna"}), tools={"x/better": False, "openai/gpt-6-luna": True})
    skipped = measure.derived("openrouter", URL, no_tools)
    assert skipped is not None and skipped.chosen is not None and skipped.chosen.destination.model == "openai/gpt-6-luna"
    # A list with no such column shows every id it has.
    assert measure.Listing(ids=frozenset({"a"})).shows("a") and not measure.Listing(ids=frozenset({"a"})).shows("b")
    assert not measure.Listing(ids=frozenset({"a"}), tools={}).shows("a")


# --- the file: round trip, fingerprint, digest ---------------------------------------------------


def test_nothing_measured_here_is_said_as_not_measured_with_no_note():
    assert measure.load(OPENAI) == (None, None)
    assert standing_of(OPENAI) == Standing(None)
    assert said(standing_of(OPENAI), OPENAI) == "gpt-5 on openai is not measured; samt measure says how it does on the sample projects"
    assert not measure.path().exists()


def test_save_round_trips_under_the_redirected_config_dir_and_derives_the_standing():
    where = measure.save(entry(OPENAI, run(1), run(2)))
    assert where == trust.config_dir() / measure.FILE and where.with_name(measure.SEAL).exists()
    loaded, note = measure.load(OPENAI)
    assert note is None and loaded == entry(OPENAI, run(1), run(2))
    assert loaded.standing == CLEARED
    found = standing_of(OPENAI)
    assert found == Standing(CLEARED, "here", 2, ("2026-10-09",))
    assert said(found, OPENAI) == "gpt-5 on openai cleared the bar on your 2 recorded runs (2026-10-09)"
    # One run clears: not enough. One run below: below.
    measure.save(entry(OPENAI, run(1)))
    assert standing_of(OPENAI).word == ONCE
    assert said(standing_of(OPENAI), OPENAI).startswith("gpt-5 on openai is not measured enough: your one recorded run cleared the bar")
    measure.save(entry(OPENAI, run(1), run(2, hits=1, at="2026-10-10T10:00:00Z")))
    assert standing_of(OPENAI) == Standing(BELOW, "here", 2, ("2026-10-09", "2026-10-10"))
    assert said(standing_of(OPENAI), OPENAI) == "gpt-5 on openai did not clear the bar on the sample projects (your 2 runs)"
    # Plain runs alone are a record, not a standing.
    measure.save(Entry(destination=LOCAL, goldens=measure.digest(), plain=(Plain(at="2026-10-09T10:00:00Z", run="run1", accused={"planted": ""}, calls=18),)))
    assert measure.load(LOCAL)[0].plain[0].matched and standing_of(LOCAL).word is None
    # Saving one destination keeps the other.
    assert measure.load(OPENAI)[0] is not None


def test_a_shipped_standing_alone_is_said_as_shipped():
    through_openrouter = openrouter("openai/gpt-4.1-mini")
    assert standing_of(through_openrouter) == Standing(BELOW, "shipped")
    assert said(standing_of(through_openrouter), through_openrouter) == "openai/gpt-4.1-mini on openrouter did not clear the bar on the sample projects (the runs shipped with samt)"
    assert said(Standing(CLEARED, "shipped"), through_openrouter) == "openai/gpt-4.1-mini on openrouter cleared the bar on every recorded run"
    assert said(Standing(ONCE, "shipped"), through_openrouter).endswith("every recorded run cleared the bar, but one run can be luck")


def test_where_the_shipped_table_and_the_file_disagree_the_stricter_decides_in_both_directions():
    # Shipped cleared, measured below here: the user's runs decide, and the
    # line says so and why -- newer, this machine, a model can change under
    # its name.
    cleared = next(each for each, entry_ in measure.MEASURED.items() if entry_.standing == CLEARED)
    measure.save(entry(cleared, run(1), run(2, hits=1, at="2026-10-10T10:00:00Z")))
    found = standing_of(cleared)
    assert found.word == BELOW and found.source == "here" and found.runs == 2
    assert found.over == Standing(CLEARED, "shipped")
    assert said(found, cleared) == (
        f"{cleared.where} did not clear the bar on the sample projects (your 2 runs); the standing shipped with samt has it clearing "
        "the bar, but the stricter decides: your runs are newer and on your machine, and a provider can change a model "
        "under the same name"
    )
    # Shipped below, cleared here: the shipped standing decides, and the line
    # says the user's runs and why they do not lift it.
    below = next(each for each, entry_ in measure.MEASURED.items() if entry_.standing == BELOW and not entry_.plain)
    measure.save(entry(below, run(1), run(2)))
    found = standing_of(below)
    assert found.word == BELOW and found.source == "shipped"
    assert found.over == Standing(CLEARED, "here", 2, ("2026-10-09",))
    assert said(found, below) == (
        f"{below.where} did not clear the bar on the sample projects (the runs shipped with samt); your 2 recorded runs (2026-10-09) have it clearing "
        "the bar, but the stricter decides: a run below the bar is below it wherever it was recorded"
    )
    # One run here that cleared adds to the shipped runs that cleared: cleared, said with the run.
    measure.save(entry(cleared, run(1)))
    found = standing_of(cleared)
    assert found == Standing(CLEARED, "shipped", over=Standing(ONCE, "here", 1, ("2026-10-09",)))
    assert said(found, cleared) == f"{cleared.where} cleared the bar on every recorded run; your one recorded run (2026-10-09) has it clearing the bar as well"
    # Agreement is said once, as shipped; nothing here is still shipped alone.
    measure.save(entry(below, run(1), run(2, hits=1)))
    assert standing_of(below) == Standing(BELOW, "shipped")
    assert standing_of(openrouter("nobody/measured-this")) == Standing(None)
    # The precedence is one closed line, and only the three words are in it.
    assert measure.PRECEDENCE == (BELOW, CLEARED, ONCE)
    assert measure.stricter(CLEARED, BELOW) == BELOW and measure.stricter(ONCE, CLEARED) == CLEARED and measure.stricter(ONCE, ONCE) == ONCE


@pytest.mark.parametrize("edit", ["hits", "run", "goldens", "destination"])
def test_an_entry_edited_by_hand_reads_as_not_measured_with_one_line_that_says_why(edit: str):
    measure.save(entry(OPENAI, run(1), run(2)))
    document = json.loads(measure.path().read_text(encoding="utf-8"))
    (name,) = document["destinations"]
    stored = document["destinations"][name]
    if edit == "hits":
        stored["observe"][0]["hits"] = 4  # it already is; make it a lie the other way
        stored["observe"][1]["hits"] = 0
        stored["observe"][1]["found"] = 0
    elif edit == "run":
        stored["observe"].append(stored["observe"][0])
    elif edit == "goldens":
        stored["goldens"] = "0" * 64
    else:
        stored["destination"]["model"] = "gpt-6"
    measure.path().write_text(json.dumps(document, indent=2), encoding="utf-8")
    loaded, note = measure.load(OPENAI)
    assert loaded is None
    assert note is not None and measure.UNCONFIRMED in note and measure.AGAIN in note and "fingerprint" not in note
    found = standing_of(OPENAI)
    assert found.word is None and found.note == note
    assert said(found, OPENAI) == f"gpt-5 on openai is not measured: {note}"


def test_an_entry_sealed_with_the_retired_kept_keys_still_reads_as_measured():
    # `samt measure` wrote `Run.kept` from 2026-10-14 to 2026-10-16, for the
    # withdrawn standing of more than one investigator, and sealed it: the
    # seal hashed the entry with `kept` where it was set and without it
    # where it was None. Written out here as that code wrote it, so the
    # entry a user measured then is still read, and its standing derived.
    import hashlib

    name = key(OPENAI)
    stored = entry(OPENAI, run(1), run(2)).model_dump()
    stored["observe"][0]["kept"] = [["stub", 1, 1, "app/invoice.py"]]
    stored["observe"][1]["kept"] = None
    sealed = json.loads(json.dumps(stored))
    sealed["observe"][1].pop("kept")
    digest = hashlib.sha256(json.dumps({"destination": name, "entry": sealed}, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    measure.path().parent.mkdir(parents=True, exist_ok=True)
    measure.path().write_text(json.dumps({"measured_version": 1, "destinations": {name: stored}}), encoding="utf-8")
    (trust.config_dir() / measure.SEAL).write_text(json.dumps({"seal_version": 1, "entries": {name: digest}}), encoding="utf-8")
    loaded, note = measure.load(OPENAI)
    assert note is None and loaded is not None and loaded.observe[0].kept == (("stub", 1, 1, "app/invoice.py"),)
    assert standing_of(OPENAI) == Standing(CLEARED, "here", 2, ("2026-10-09",))
    # A run recorded now leaves it None, and an entry without it seals as before the field existed.
    assert run(1).kept is None
    plain = entry(OPENAI, run(1)).model_dump()
    plain["observe"][0].pop("kept")
    assert measure.fingerprint(name, entry(OPENAI, run(1))) == hashlib.sha256(
        json.dumps({"destination": name, "entry": plain}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def test_an_entry_added_by_hand_or_without_its_seal_grants_nothing(tmp_path: Path):
    # Written by hand, the right shape: no fingerprint, so not measured.
    document = {"measured_version": 1, "destinations": {key(OPENAI): entry(OPENAI, run(1), run(2)).model_dump()}}
    measure.path().parent.mkdir(parents=True, exist_ok=True)
    measure.path().write_text(json.dumps(document), encoding="utf-8")
    assert measure.load(OPENAI)[0] is None and measure.UNCONFIRMED in (measure.load(OPENAI)[1] or "")
    # Sealed by Samt, then the seal file lost or damaged: not measured, never an error.
    measure.save(entry(OPENAI, run(1), run(2)))
    assert measure.load(OPENAI)[0] is not None
    seal = trust.config_dir() / measure.SEAL
    seal.write_text("not json", encoding="utf-8")
    assert measure.load(OPENAI)[0] is None
    seal.unlink()
    assert measure.load(OPENAI)[0] is None
    # The next save restores it, and only for what it writes.
    measure.save(entry(OPENAI, run(1), run(2)))
    assert measure.load(OPENAI)[0] is not None


def test_a_standing_measured_on_an_older_set_of_projects_does_not_count():
    measure.save(entry(OPENAI, run(1), run(2), goldens="f" * 64))
    loaded, note = measure.load(OPENAI)
    assert loaded is None and note is not None and measure.OLDER_GOLDENS in note and measure.AGAIN in note
    assert said(standing_of(OPENAI), OPENAI) == f"gpt-5 on openai is not measured: {note}"
    # Measured on the installed set: counts.
    measure.save(entry(OPENAI, run(1), run(2)))
    assert standing_of(OPENAI).word == CLEARED


def test_saving_one_destination_never_blesses_anothers_edited_entry():
    measure.save(entry(OPENAI, run(1), run(2)))
    measure.save(entry(LOCAL, run(1), run(2)))
    document = json.loads(measure.path().read_text(encoding="utf-8"))
    document["destinations"][key(LOCAL)]["observe"][1]["hits"] = 0
    measure.path().write_text(json.dumps(document), encoding="utf-8")
    measure.save(entry(OPENAI, run(1), run(2), run(3)))
    assert measure.load(OPENAI)[0] is not None and measure.load(LOCAL)[0] is None


def test_a_file_that_cannot_be_read_is_not_measured_and_never_overwritten():
    measure.path().parent.mkdir(parents=True, exist_ok=True)
    measure.path().write_text("{not json", encoding="utf-8")
    loaded, note = measure.load(OPENAI)
    assert loaded is None and note is not None and "nothing is measured here" in note
    with pytest.raises(trust.TrustError):
        measure.save(entry(OPENAI, run(1), run(2)))
    assert measure.path().read_text(encoding="utf-8") == "{not json"


def test_transcripts_live_beside_the_result_under_the_destinations_slug_by_layer_and_run():
    where = measure.transcripts(OPENAI)
    assert where == trust.config_dir() / measure.DIRECTORY / "openai--gpt-5"
    assert measure.transcript_path(OPENAI, "plain", "run2", "stub") == where / "plain" / "run2" / "stub.json"
    assert measure.run_names(3) == ("run1", "run2", "run3")


# --- the plain layer's table -------------------------------------------------------------------


def test_the_accused_table_is_what_the_expected_reports_accuse_and_run_tests_is_the_tests_table():
    from golden.test_golden import EXIT, EXPECTED, NAMES, RUN

    from samt.models import Report

    for name in NAMES:
        report = Report.model_validate(json.loads((EXPECTED / f"{name}.json").read_text(encoding="utf-8")))
        assert measure.accused(report) == measure.ACCUSED.get(name, ()), name
        assert EXIT.get(name, 0) == (1 if measure.ACCUSED.get(name) else 0), name
    assert set(measure.ACCUSED) <= set(NAMES)
    assert measure.RUN_TESTS == frozenset(RUN)
    assert measure.difference(measure.ACCUSED["planted"], "planted") == ""
    assert measure.difference((), "planted") == "accused nothing; expected 'src/app/report.py -- render() writes the report'"
    assert measure.difference(("x -- y",), "fresh") == "accused 'x -- y'; expected nothing"


# --- the command -------------------------------------------------------------------------------

from test_chat import ScriptedClient  # noqa: E402
from test_cli import _Untouchable, runner, tagged, use_client  # noqa: E402
from typer.testing import CliRunner  # noqa: E402

import samt.setup  # noqa: E402
from samt import deep, ledger  # noqa: E402
from samt.cli import EXIT_NO_REPORT, EXIT_OK, MEASURE_NEEDS_TERMINAL, MEASURE_NOT_RUN, MEASURE_QUESTION, MEASURE_TITLE, main, measure_app, progress_line  # noqa: E402
from samt.proposer import KEY_ENV, MODEL, MODEL_ENV, forget_listings  # noqa: E402

OPEN = 18
"""Sample projects with a criterion left for a model: every shipped one but
the four code checks end to end (`detached`, `hollow`, `lost`, `sealed`) and
`moving`, which only a test can run."""

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "observe" / "openrouter--openai--gpt-4.1"


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)


def item(stderr: str, label: str) -> str:
    """One of the four items of the measure's screen (step 8 of
    the plan), its wrapped lines joined back into one."""
    lines = stderr.splitlines()
    start = next(at for at, line in enumerate(lines) if line.startswith(f"  {label}:"))
    text = [lines[start][screen.COLUMN :]]
    for line in lines[start + 1 :]:
        if not line.startswith(" " * screen.COLUMN):
            break
        text.append(line.strip())
    return " ".join(text)


def flat(text: str) -> str:
    """Every line joined into one, every run of spaces one space: a sentence
    asserted whole wherever the screen wrapped or aligned it."""
    return " ".join(text.split())


def details_of(destination: Destination | None = None) -> str:
    """The `Result` `samt measure --details` prints for what is recorded now
    for `destination` (the default model through OpenRouter): each run
    against the bar, which the default screen leaves to the flag."""
    from samt.cli import measure_result

    where = destination or measure.openrouter(MODEL)
    entry, _ = measure.load(where)
    assert entry is not None
    return measure_result([measure.summary(entry, where)], calls=0, costs=[], reused=0, details=True).render()


def running(stderr: str) -> list[str]:
    """The lines under `Running`: one per project per layer per run, and the
    lines said under a project (a failed reply, a difference, a retry)."""
    lines = stderr.splitlines()
    return lines[lines.index("Running") + 1 :] if "Running" in lines else []


class Listing(_Untouchable):
    """A client that answers the provider's model listing (for the ceiling in
    dollars) and nothing else: a measure that is not confirmed calls no model."""

    lists_models = True

    def __init__(self, *models):
        from types import SimpleNamespace

        self.models = SimpleNamespace(list=lambda: list(models))


def test_the_transcript_check_holds_the_key_wherever_it_came_from(monkeypatch):
    # A transcript holding the key's value is never written; the key may be
    # one samt setup stored, which is in no environment variable.
    import samt.cli
    from samt import keystore, providers

    monkeypatch.delenv(KEY_ENV, raising=False)
    assert samt.cli.transcript_secrets(providers.select()) == []
    keystore.write(KEY_ENV, "sk-or-stored-secret")
    assert samt.cli.transcript_secrets(providers.select()) == ["sk-or-stored-secret"]
    monkeypatch.setenv(KEY_ENV, "sk-or-shell-secret")
    assert samt.cli.transcript_secrets(providers.select()) == ["sk-or-shell-secret"]


def test_measure_needs_a_terminal_and_a_key_and_spends_nothing_without_them(tmp_path: Path, monkeypatch, no_terminal, keyed):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path)])
    assert result.exit_code == EXIT_NO_REPORT
    assert f"samt: {MEASURE_NEEDS_TERMINAL}" in result.stderr.splitlines()
    assert ledger.read(tmp_path)[0] == [] and not measure.path().exists()
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)
    monkeypatch.delenv(KEY_ENV)
    result = runner.invoke(measure_app, [str(tmp_path)])
    assert result.exit_code == EXIT_NO_REPORT
    # The one no-key message every paid door prints (screen.SAID; test_screens
    # pins it across the commands), the folder as it was given.
    lines = result.stderr.splitlines()
    assert lines[0] == "samt: no key for OpenRouter: none in the environment and none stored"
    assert lines[1] == f"  run `samt setup {tmp_path}` at a terminal to store one, or set {KEY_ENV}"
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "draft"])
    assert result.exit_code == EXIT_NO_REPORT and "--layer takes plain, observe or agents, not draft" in result.stderr


def test_before_anything_is_spent_the_count_the_ceiling_the_price_and_the_question_are_said(tmp_path: Path, monkeypatch, tty, keyed):
    # The four items of rule 3 before the question (step 8 of
    # the plan): what will happen and the most model calls, the
    # model on its provider and base URL, what is sent, the cost.
    use_client(monkeypatch, Listing())
    result = runner.invoke(measure_app, [str(tmp_path)], input="\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stderr.splitlines()
    assert lines[0] == MEASURE_TITLE and [line[2:7] for line in lines if line[2:7] in ("Does:", "Model", "Sent:", "Cost:")] == ["Does:", "Model", "Sent:", "Cost:"]
    assert item(result.stderr, "Does") == f"{OPEN} sample projects, 2 layers (the checks, the observations), 2 runs each; up to {OPEN * 12} model calls"
    assert item(result.stderr, "Model") == f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1)"
    assert item(result.stderr, "Sent") == "the sample projects shipped with samt; nothing of this project"
    assert item(result.stderr, "Cost") == "priced by the provider (no listed price to estimate with); today $0.00 so far"
    assert result.stdout == MEASURE_QUESTION
    assert lines[-1] == f"samt: {MEASURE_NOT_RUN}"
    assert ledger.read(tmp_path)[0] == [] and not measure.path().exists()
    # The names of the projects appear once, under --details, with what each
    # layer takes and where the result goes.
    assert "flaky_tests" not in result.stderr
    detailed = flat(runner.invoke(measure_app, [str(tmp_path), "--details"], input="\n").stderr)
    assert "the sample projects for the checks and the observations: complete, drifting, flaky_tests, fresh," in detailed
    assert f"the checks: 2 runs, 1 model call per project, at most {OPEN * 2} calls" in detailed
    assert f"the observations: 2 runs, up to 5 model calls per project, at most {OPEN * 10} calls" in detailed
    assert f"the result goes to {measure.path()}; the transcripts to {measure.transcripts(measure.openrouter(MODEL))}" in detailed
    # One layer, one run: the ceiling follows.
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="n\n")
    assert item(result.stderr, "Does") == f"{OPEN} sample projects, 1 layer (the observations), 1 run each; up to {OPEN * 5} model calls"


def scripted_runs(*runs: str) -> list:
    """The recorded gpt-4.1 transcripts, in the order the command visits the
    projects: every completion of every project of each run, sorted by name."""
    script = []
    for run in runs:
        for path in sorted((FIXTURES / run).glob("*.json")):
            from openai.types.chat import ChatCompletion

            recorded = json.loads(path.read_text(encoding="utf-8"))
            script.extend(ChatCompletion.model_validate(each) for each in recorded["completions"])
    return script


def test_an_observe_measure_replays_the_recorded_runs_offline_and_reproduces_the_standing(tmp_path: Path, monkeypatch, tty):
    # The same transcripts the bar test derives CLEARED from, replayed through
    # the command against a destination Samt ships no standing for: the
    # user's own measure must come to the same word, and the runtime must
    # then read it.
    import sys

    monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1")
    mine = Destination(provider="openai", model="openai/gpt-4.1", base_url="https://api.openai.com/v1")
    assert measure.shipped(mine) is None and deep.observing(mine, None).on is False
    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs):
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    client = Listening(*scripted_runs("run1", "run2"))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "2", "--details"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []  # every recorded completion was consumed: the runs were complete
    # Said before the first call: the count, the ceiling, where the calls go, that they are unpriced.
    first = said[0]
    assert item(first, "Does") == f"{OPEN} sample projects, 1 layer (the observations), 2 runs each; up to {OPEN * 10} model calls"
    assert item(first, "Model").startswith("openai/gpt-4.1 on OpenAI (https://api.openai.com/v1)")
    assert "unpriced: openai sends no price and none is typed for openai/gpt-4.1" in item(first, "Cost")
    assert first.splitlines()[-1] == progress_line("observe", "run1", 1, OPEN, "complete", 0.0, reused=False)
    # The standing, written and sealed, bound to the installed projects, read by the runtime.
    entry, note = measure.load(mine)
    assert note is None and entry is not None and entry.goldens == measure.digest()
    assert [run.run for run in entry.observe] == ["run1", "run2"] and entry.standing == CLEARED
    # The bar test's numbers (observation.md, five planted concerns): run 1 precision 1.00 and recall 0.80, run 2 precision 1.00 and recall 0.60.
    assert entry.observe[0].metrics.line().startswith("precision 1.00 (") and "recall 0.80" in entry.observe[0].metrics.line()
    assert entry.observe[1].metrics.line().startswith("precision 1.00 (") and "recall 0.60" in entry.observe[1].metrics.line()
    assert all(run.cost is not None and run.calls > 0 for run in entry.observe)
    assert standing_of(mine).word == CLEARED and standing_of(mine).source == "here"
    assert deep.observing(mine, None).on is True
    assert "cleared the bar on your 2 recorded runs" in deep.observing(mine, None).line
    # The transcripts, beside the result, name the destination they were recorded through.
    where = measure.transcripts(mine) / "observe"
    assert sorted(path.name for path in where.iterdir()) == ["run1", "run2"]
    assert len(list((where / "run1").glob("*.json"))) == OPEN
    one = json.loads((where / "run1" / "stub.json").read_text(encoding="utf-8"))
    assert (one["model"], one["provider"], one["base_url"]) == ("openai/gpt-4.1", "openai", "https://api.openai.com/v1")
    assert one["goldens"] == measure.digest() and one["completions"]
    # Every call in ROOT's ledger as kind `measure`, every read as `read`; nothing written into ROOT.
    entries, _ = ledger.read(tmp_path)
    assert sum(1 for each in entries if each.kind == "measure") == sum(run.calls for run in entry.observe)
    assert sum(1 for each in entries if each.kind == "read") > 0
    assert not (tmp_path / ".samt").exists()
    # The result on stdout: the standing in words, then under --details each run against the bar.
    out = flat(result.stdout)
    assert f"{measure.OBSERVATIONS_LABEL} cleared the bar (your runs here); on by default for this model" in out
    assert "the observations, run 1: precision 1.00 (5 of 5 admitted), recall 0.80 (4 of 5 planted); the bar (precision 0.9, recall 0.5): cleared;" in out
    assert "the observations, run 2: precision 1.00 (3 of 3 admitted), recall 0.60 (3 of 5 planted)" in out
    assert f"; recorded in {measure.path()}" in out
    # A hand edit afterwards falls back to not measured, as for the trust file.
    document = json.loads(measure.path().read_text(encoding="utf-8"))
    (name,) = document["destinations"]
    document["destinations"][name]["observe"][1]["found"] = 4
    measure.path().write_text(json.dumps(document), encoding="utf-8")
    assert deep.observing(mine, None).on is False and measure.UNCONFIRMED in deep.observing(mine, None).line


def test_a_plain_measure_compares_the_accused_done_lines_and_counts_the_planted_lies_caught(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for

    names = [name for name in measure.goldens() if name not in measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}]
    assert len(names) == OPEN
    client = ScriptedClient(*(completion_for(name) for name in names))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    entry, note = measure.load(measure.openrouter(MODEL))
    assert note is None and entry is not None and entry.observe == ()
    [plain] = entry.plain
    assert sorted(plain.accused) == names and plain.matched and plain.calls == OPEN
    # The result, on stdout: the checks' row first, then the observations' --
    # the shipped standing for this model stands; the plain runs are a record beside it.
    out = flat(result.stdout)
    checks = f"{measure.CHECKS_LABEL} fine: accused exactly the Done lines expected on {OPEN} of {OPEN} projects, every planted lie caught (4 of 4), on its one run"
    observations = f"{measure.OBSERVATIONS_LABEL} did not clear the bar (the runs shipped with samt); off by default for this model; the checks do not depend on them"
    assert checks in out and observations in out and out.index(checks) < out.index(observations)
    # One line a project under `Running`, and what the run made last.
    assert running(result.stderr)[0] == progress_line("plain", "run1", 1, OPEN, names[0], 0.0, reused=False)
    assert len(running(result.stderr)) == OPEN
    assert f"{OPEN} model calls" in out and f"recorded in {measure.path()}" in out
    entries, _ = ledger.read(tmp_path)
    assert sum(1 for each in entries if each.kind == "measure") == OPEN
    assert sum(1 for each in entries if each.kind == "command") > 0  # the projects read with commands enabled ran theirs
    assert len(list((measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1").glob("*.json"))) == OPEN


def test_a_proposal_that_misses_a_planted_lie_is_a_difference_the_summary_names(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for
    from test_proposer import tool_call

    names = [name for name in measure.goldens() if name not in measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}]
    # On `planted` the model claims only the first phase's file and never looks at the lie.
    blind = tool_call({"1.1": [{"statement": "the models file is there", "evidence": [{"type": "file_exists", "path": "src/app/models.py"}]}]})
    use_client(monkeypatch, ScriptedClient(*(blind if name == "planted" else completion_for(name) for name in names)))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    [plain] = measure.load(measure.openrouter(MODEL))[0].plain
    assert not plain.matched and plain.accused["planted"] == "accused nothing; expected 'src/app/report.py -- render() writes the report'"
    out = flat(result.stdout)
    assert f"not fine: run 1: {OPEN - 1} of {OPEN} projects as expected, 3 of 4 planted lies caught; each difference is named below" in out
    # The difference is named on the default screen, never only under --details.
    assert "planted, the checks run 1: accused nothing; expected 'src/app/report.py -- render() writes the report'" in out


def test_a_pause_typed_elsewhere_stops_the_measure_and_counts_no_run(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for

    names = [name for name in measure.goldens() if name not in measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}]

    class Pausing(ScriptedClient):
        def create(self, **kwargs):
            trust.pause(tmp_path)  # another terminal, while the first project is being asked
            return super().create(**kwargs)

    use_client(monkeypatch, Pausing(*(completion_for(name) for name in names)))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    assert any(line.startswith("samt: measure: stopped -- paused") and "not counted" in line for line in result.stderr.splitlines())
    assert measure.load(measure.openrouter(MODEL)) == (None, None)
    [stayed] = list((measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1").glob("*.json"))  # its transcripts stay
    assert sum(1 for each in ledger.read(tmp_path)[0] if each.kind == "measure") == 1
    # Sealed the moment it was written, so a run cut off midway still reuses what it finished.
    import hashlib

    sealed = json.loads((trust.config_dir() / measure.MANIFEST).read_text(encoding="utf-8"))["transcripts"]
    assert sealed == {f"{measure.slug(measure.openrouter(MODEL))}/plain/run1/{stayed.name}": hashlib.sha256(stayed.read_bytes()).hexdigest()}


def test_measure_is_dispatched_before_typer_sees_it(monkeypatch, capsys):
    import re
    import sys

    monkeypatch.setattr(sys, "argv", ["samt", "measure", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    out = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    assert "samt measure" in out and "--layer" in out and "--runs" in out


def test_the_summary_says_a_shipped_standing_beside_the_runs_here_when_they_differ():
    through_openrouter = measure.openrouter("openai/gpt-4.1-mini")
    good = Entry(destination=through_openrouter, goldens=measure.digest(), observe=(run(1), run(2)))
    measure.save(good)  # as the command does before it prints the summary
    said = measure.summary(good, through_openrouter)
    rows = dict(said.rows)
    assert list(rows) == [measure.CHECKS_LABEL, measure.OBSERVATIONS_LABEL]
    assert rows[measure.OBSERVATIONS_LABEL] == (
        "did not clear the bar (the runs shipped with samt; your runs here: cleared; the stricter decides); "
        "off by default for this model; the checks do not depend on them"
    )
    cleared = next(each for each, entry_ in measure.MEASURED.items() if entry_.standing == CLEARED)
    worse = Entry(destination=cleared, goldens=measure.digest(), observe=(run(1), run(2, hits=1)))
    measure.save(worse)
    assert dict(measure.summary(worse, cleared).rows)[measure.OBSERVATIONS_LABEL] == (
        "did not clear the bar (your runs here; the runs shipped with samt: cleared; the stricter decides); "
        "off by default for this model; the checks do not depend on them"
    )
    # Each run against the bar, and the transcripts, under --details.
    assert said.details[0] == (
        "the observations, run 1: precision 1.00 (4 of 4 admitted), recall 1.00 (4 of 4 planted); "
        "the bar (precision 0.9, recall 0.5): cleared; 40 model calls, $0.5"
    )
    assert said.details[-1] == f"transcripts: {measure.transcripts(through_openrouter)}" and said.problems == ()
    none = Entry(destination=OPENAI, goldens=measure.digest(), plain=(Plain(at="2026-10-09T10:00:00Z", run="run1", accused={"stub": ""}, calls=1, cost=None),))
    said = measure.summary(none, OPENAI)
    assert said.details[0] == "the checks, run 1: 1 of 1 projects accused exactly the Done lines expected; planted lies caught: 0 of 0; 1 model call, unpriced"
    assert dict(said.rows)[measure.OBSERVATIONS_LABEL] == "not measured: no observations run here; `samt measure --layer observe` records one"


def test_the_summary_leads_with_whether_the_destination_is_fine_for_samt_dot_then_the_observations():
    # The first live measure's summary said "below the bar" and nothing a
    # user reads first, for a model that accused exactly the expected lines
    # on 18 of 18 projects in both plain runs. A model good at the checks
    # and noisy at observations must not read as a bad model: the checks
    # come first, in their own words, and the observations after, said to
    # be apart from them.
    def plain(number: int, accused: dict[str, str]) -> Plain:
        return Plain(at="2026-10-10T09:28:27Z", run=f"run{number}", accused=accused, calls=len(accused), cost=0.01)

    clean = {name: "" for name in ("complete", "drifting", "planted", "stub", "unreadable", "web")}
    fine = Entry(destination=OPENAI, goldens=measure.digest(), plain=(plain(1, clean), plain(2, clean)), observe=(run(1, hits=1), run(2, hits=2)))
    measure.save(fine)
    said = measure.summary(fine, OPENAI)
    assert said.rows == (
        (measure.CHECKS_LABEL, "fine: accused exactly the Done lines expected on 6 of 6 projects, every planted lie caught (3 of 3 in each), on both runs"),
        (measure.OBSERVATIONS_LABEL, "did not clear the bar (your runs here); off by default for this model; the checks do not depend on them"),
    )
    assert said.details[0].startswith("the checks, run 1:") and said.details[2].startswith("the observations, run 1:")
    assert said.details[-1].startswith("transcripts: ") and said.problems == ()
    # A miss: which run, how many, and the difference named beneath the rows.
    missed = {**clean, "planted": "accused nothing; expected 'src/app/report.py -- render() writes the report'"}
    off = Entry(destination=OPENAI, goldens=measure.digest(), plain=(plain(1, missed), plain(2, clean)))
    measure.save(off)
    said = measure.summary(off, OPENAI)
    assert said.rows[0][1] == (
        "not fine: run 1: 5 of 6 projects as expected, 2 of 3 planted lies caught; "
        "run 2: 6 of 6 projects as expected, 3 of 3 planted lies caught; each difference is named below"
    )
    assert said.rows[1][1] == "not measured: no observations run here; `samt measure --layer observe` records one"
    assert said.problems == ("planted, the checks run 1: accused nothing; expected 'src/app/report.py -- render() writes the report'",)
    # One run, every observation on target: fine, and on by default.
    one = Entry(destination=OPENAI, goldens=measure.digest(), plain=(plain(1, clean),), observe=(run(1), run(2)))
    measure.save(one)
    said = measure.summary(one, OPENAI)
    assert said.rows[0][1] == "fine: accused exactly the Done lines expected on 6 of 6 projects, every planted lie caught (3 of 3), on its one run"
    assert said.rows[1][1] == "cleared the bar (your runs here); on by default for this model"
    # No plain run: said as not measured, with the command that records one.
    observed_only = Entry(destination=OPENAI, goldens=measure.digest(), observe=(run(1),))
    measure.save(observed_only)
    said = measure.summary(observed_only, OPENAI)
    assert said.rows[0][1] == "not measured here: `samt measure --layer plain` records a run"
    assert said.rows[1][1] == "cleared the bar on one run (your runs here), which can be luck; off by default for this model"
    # No internal word in any of it (rule 8 of docs/boundaries/screens.md).
    for each in (fine, off, one, observed_only):
        measure.save(each)
        said = measure.summary(each, OPENAI)
        words = [text for _, text in said.rows] + list(said.problems) + list(said.details)
        assert [(text, screen.banned(text)) for text in words if screen.banned(text)] == []


def test_the_measure_imports_no_llm_sdk_and_nothing_that_reaches_a_model(isolated_env):
    import subprocess
    import sys

    code = (
        "import sys, samt.measure; "
        "print(sorted(name for name in sys.modules if name in ('openai', 'samt.proposer', 'samt.deep', 'samt.verifier', 'samt.cli')))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=isolated_env, check=True)
    assert out.stdout.strip() == "[]"


# --- a reply that fails the schema is a measured outcome -----------------------------------------


def names_open() -> list[str]:
    return [name for name in measure.goldens() if name not in measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}]


UNFIT_WHY = "The model's proposal does not fit the claim schema: 'evidence' is not a criterion number"
"""The deepseek reply of 2026-10-09, plain run 2, project 11 of 18: a
top-level key that is not a criterion number."""


def test_a_plain_reply_that_fails_the_schema_is_recorded_and_the_run_goes_on(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for
    from test_proposer import tool_call

    names = names_open()
    unfit = tool_call({"evidence": [{"type": "file_exists", "path": "README.md"}]})
    client = ScriptedClient(*(unfit if name in ("prose", "planted") else completion_for(name) for name in names))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []  # the run went on past both failures
    [plain] = measure.load(measure.openrouter(MODEL))[0].plain
    assert plain.accused["prose"] == f"{measure.NO_REPORT}{UNFIT_WHY}"
    assert plain.failed == {"prose": UNFIT_WHY, "planted": UNFIT_WHY}
    assert not plain.matched and plain.calls == OPEN and len(plain.accused) == OPEN
    # Said as it happened, in the ledger as a call made, and kept as a transcript for the user to read.
    assert f"prose: {measure.NO_REPORT}{UNFIT_WHY}" in flat("\n".join(running(result.stderr)))
    entries, _ = ledger.read(tmp_path)
    assert sum(1 for each in entries if each.kind == "measure") == OPEN
    transcript = json.loads((measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1" / "prose.json").read_text(encoding="utf-8"))
    assert len(transcript["completions"]) == 1
    # The summary: a failed reply is a difference, a planted lie it hid is uncaught, and the count is per run.
    out = flat(result.stdout)
    assert f"prose, the checks run 1: {measure.NO_REPORT}{UNFIT_WHY}" in out
    assert f"planted, the checks run 1: {measure.NO_REPORT}{UNFIT_WHY}" in out
    detailed = flat(details_of())
    assert (
        f"the checks, run 1: {OPEN - 2} of {OPEN} projects accused exactly the Done lines expected; "
        f"planted lies caught: 3 of 4; replies that failed: 2; {OPEN} model calls"
    ) in detailed


def test_a_call_that_could_not_be_made_at_all_still_stops_the_measure_with_nothing_recorded(tmp_path: Path, monkeypatch, tty, keyed):
    use_client(monkeypatch, ScriptedClient(openai.APIConnectionError(request=None)))  # type: ignore[arg-type]
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "samt: Could not reach OpenRouter." in result.stderr
    assert ledger.read(tmp_path)[0] == [] and measure.load(measure.openrouter(MODEL)) == (None, None)


def test_an_investigation_that_fails_counts_in_the_run_and_costs_recall_only_where_the_project_is_planted(tmp_path: Path, monkeypatch, tty):
    from openai.types.chat import ChatCompletion
    from test_deep import propose

    monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1")
    mine = Destination(provider="openai", model="openai/gpt-4.1", base_url="https://api.openai.com/v1")
    # Run 1 as recorded (recall 0.80), but on `stub` -- a planted project -- the
    # first reply is a proposal keyed by a word that is not a criterion number.
    script = []
    for path in sorted((FIXTURES / "run1").glob("*.json")):
        if path.stem == "stub":
            script.append(propose({"evidence": []}))
        else:
            script.extend(ChatCompletion.model_validate(each) for each in json.loads(path.read_text(encoding="utf-8"))["completions"])
    client = ScriptedClient(*script)
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    entry, note = measure.load(mine)
    assert note is None and entry is not None
    [run] = entry.observe
    assert list(run.failed) == ["stub"] and "'evidence' is not a criterion number" in run.failed["stub"]
    # The run is complete and counts: one planted project unobserved is one not found, nothing else.
    assert run.planted == 5 and run.found == 3 and run.metrics.recall == 0.6
    assert entry.standing == ONCE
    out = flat(result.stdout)
    assert f"stub, the observations run 1: {run.failed['stub']}" in out
    assert f"stub: {run.failed['stub']}" in flat("\n".join(running(result.stderr)))
    detailed = flat(details_of(mine))
    assert "the observations, run 1: precision 1.00" in detailed and "recall 0.60" in detailed and "replies that failed: 1;" in detailed
    # The ledger holds the failed call too, and its transcript is kept.
    entries, _ = ledger.read(tmp_path)
    assert sum(1 for each in entries if each.kind == "measure") == run.calls
    assert (measure.transcripts(mine) / "observe" / "run1" / "stub.json").exists()


# --- resume: the transcripts recorded here are reused, only the missing calls are made ----------


def test_a_second_measure_reuses_the_transcripts_recorded_here_and_makes_only_the_missing_calls(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for

    names = names_open()
    mine = measure.openrouter(MODEL)
    # The first live measure of 2026-10-09: run 1 complete, run 2 stopped at project 11 of 18.
    first = [completion_for(name) for name in names] + [completion_for(name) for name in names[:10]]
    first.append(openai.APIConnectionError(request=None))  # type: ignore[arg-type]
    use_client(monkeypatch, ScriptedClient(*first))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "2"], input="y\n")
    assert result.exit_code == EXIT_NO_REPORT and "Could not reach" in result.stderr
    entry, _ = measure.load(mine)
    assert entry is not None and [plain.run for plain in entry.plain] == ["run1"]
    assert len(list((measure.transcripts(mine) / "plain" / "run2").glob("*.json"))) == 10
    assert sum(1 for each in ledger.read(tmp_path)[0] if each.kind == "measure") == 28
    # The second: before anything, how many it will reuse and the most it can call; then only the eight.
    client = ScriptedClient(*(completion_for(name) for name in names[10:]))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "2"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    assert item(result.stderr, "Does") == f"{OPEN} sample projects, 1 layer (the checks), 2 runs each; up to 8 model calls, 28 transcripts recorded here reused"
    assert item(result.stderr, "Model").startswith(f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1)")
    assert MEASURE_QUESTION in result.stdout
    assert running(result.stderr)[0].startswith(progress_line("plain", "run1", 1, OPEN, "complete", 0.0, reused=True).split("today")[0])
    assert running(result.stderr)[0].endswith("(reused)")
    assert running(result.stderr)[OPEN + 10].startswith(progress_line("plain", "run2", 11, OPEN, names[10], 0.0, reused=False).split("today")[0])
    # The typical figure is this model's own once transcripts of it are here: based on the ones reused, said as such.
    use_client(monkeypatch, ScriptedClient())
    shown = flat(runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "3", "--details"], input="n\n").stderr)
    import re as _re

    assert _re.search(r"the checks, [\d,]+ tokens in and [\d,]+ out a call \(your 36 transcripts recorded here for this model\); no price to count them in dollars", shown), shown
    assert f"the checks: 3 runs, 1 model call per project, at most {OPEN * 3} calls; 36 transcripts recorded here reused, so at most {OPEN} new calls" in shown
    entry, note = measure.load(mine)
    assert note is None and entry is not None
    assert [(plain.run, plain.calls, plain.reused, plain.matched) for plain in entry.plain] == [("run1", 0, OPEN, True), ("run2", 8, 10, True)]
    assert sum(1 for each in ledger.read(tmp_path)[0] if each.kind == "measure") == 36  # a reused transcript is not a call
    out = flat(result.stdout)
    assert f"8 model calls, " in out and f"; {OPEN + 10} transcripts recorded here reused; recorded in " in out
    detailed = flat(details_of())
    assert f"the checks, run 1: {OPEN} of {OPEN} projects accused exactly the Done lines expected; planted lies caught: 4 of 4; 0 model calls ({OPEN} transcripts reused)" in detailed
    assert "8 model calls (10 transcripts reused)" in detailed
    # A third, with everything recorded: no call at all, and nothing new in the ledger.
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "2"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert item(result.stderr, "Does").endswith(f"; no model call: {OPEN * 2} transcripts recorded here answer every run")
    assert "no model call; " in flat(result.stdout)
    assert sum(1 for each in ledger.read(tmp_path)[0] if each.kind == "measure") == 36
    assert [plain.calls for plain in measure.load(mine)[0].plain] == [0, 0]


def test_an_observe_run_recorded_here_is_replayed_without_a_call_or_a_ledger_line(tmp_path: Path, monkeypatch, tty):
    from openai.types.chat import ChatCompletion

    monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1")
    mine = Destination(provider="openai", model="openai/gpt-4.1", base_url="https://api.openai.com/v1")
    script = []
    for path in sorted((FIXTURES / "run1").glob("*.json")):
        script.extend(ChatCompletion.model_validate(each) for each in json.loads(path.read_text(encoding="utf-8"))["completions"])
    use_client(monkeypatch, ScriptedClient(*script))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    [before] = measure.load(mine)[0].observe
    counted = len(ledger.read(tmp_path)[0])
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert item(result.stderr, "Does").endswith(f"; no model call: {OPEN} transcripts recorded here answer every run")
    [after] = measure.load(mine)[0].observe
    assert after.metrics == before.metrics and after.calls == 0 and after.reused == OPEN and after.cost is None
    assert len(ledger.read(tmp_path)[0]) == counted  # no call, no read: nothing was sent and nothing spent
    assert f"0 model calls ({OPEN} transcripts reused)" in flat(details_of(mine))


def test_a_transcript_is_reused_only_when_its_bytes_are_sealed_as_samt_wrote_them(tmp_path: Path):
    # The transcripts sit in the user's config directory, which a coding
    # agent can write. A forged transcript with clean observations would be
    # replayed, pass the gate and seal "cleared" -- the indirect path to the
    # rule that an agent writing cleared must not turn observations on. So
    # the header is the transcript's own claim, not a witness: each
    # transcript's sha256 goes into a sealed manifest beside measured.json
    # at the moment it is written, and only a byte match is reused.
    import hashlib

    from test_proposer import tool_call

    completions = [tool_call({"1.1": []}).model_dump(mode="json")]
    current = measure.digest()
    where = measure.transcript_path(OPENAI, "plain", "run1", "stub")
    manifest = trust.config_dir() / measure.MANIFEST

    def written(destination: Destination, **header) -> Path:
        # As an agent would: the file alone, with whatever header it likes.
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(json.dumps({"model": destination.model, "provider": destination.provider, "base_url": destination.base_url, "completions": completions, **header}), encoding="utf-8")
        return where

    # Written by Samt: the header names the digest, and the manifest holds the file's sha256 the moment it exists.
    assert measure.write_transcript(where.parent, "stub", OPENAI, completions, goldens=current) is None
    sealed = json.loads(manifest.read_text(encoding="utf-8"))
    assert sealed["transcripts"][f"{measure.slug(OPENAI)}/plain/run1/stub.json"] == hashlib.sha256(where.read_bytes()).hexdigest()
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (completions, "")
    assert measure.recorded(OPENAI, "plain", "run1", "web", goldens=current) == (None, "")  # not recorded: nothing to say
    # Sealed, but on another set of projects: set aside, and said.
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens="f" * 64) == (None, measure.OLDER_TRANSCRIPTS)
    # Edited after it was written -- the header's digest cut, as an older transcript looked -- its bytes no longer match.
    document = json.loads(where.read_text(encoding="utf-8"))
    del document["goldens"]
    where.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    # Forged by hand with the right header and a clean observing reply: not reused, whatever it says.
    clean = {
        "id": "forged",
        "object": "chat.completion",
        "created": 0,
        "model": OPENAI.model,
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": deep.TOOL_NAME, "arguments": json.dumps({"turn": {"kind": "propose", "claims": {"1.1": [{"statement": "there", "evidence": [{"type": "file_exists", "path": "app/invoice.py"}]}]}, "observations": []}})},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }
    forged = measure.transcript_path(OPENAI, "observe", "run1", "stub")
    forged.parent.mkdir(parents=True, exist_ok=True)
    forged.write_text(json.dumps({"model": OPENAI.model, "provider": OPENAI.provider, "base_url": OPENAI.base_url, "goldens": current, "seconds": [1.0], "completions": [clean]}, indent=2) + "\n", encoding="utf-8")
    assert measure.recorded(OPENAI, "observe", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    # The limit, pinned as the README says it: the manifest is a hash, not a secret and not a signature. An agent that writes
    # both the transcript and its digest is not caught; what stops that agent is isolation.
    sealed["transcripts"][f"{measure.slug(OPENAI)}/observe/run1/stub.json"] = hashlib.sha256(forged.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(sealed), encoding="utf-8")
    assert measure.recorded(OPENAI, "observe", "run1", "stub", goldens=current) == ([clean], "")
    # A manifest that is missing or damaged: every transcript unsealed, never an error -- a mismatch only lowers.
    assert measure.write_transcript(where.parent, "stub", OPENAI, completions, goldens=current) is None
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (completions, "")
    manifest.write_text("{not json", encoding="utf-8")
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    manifest.unlink()
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    # Another destination's transcript under the same slug, sealed as Samt wrote it, is still not this one's.
    other = Destination(provider=OPENAI.provider, model=OPENAI.model, base_url="https://api.openai.com/v2")
    assert measure.write_transcript(where.parent, "stub", other, completions, goldens=current) is None
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, "")
    # Empty or not a transcript, unsealed: a live call, said as unsealed when the file is there.
    written(OPENAI, goldens=current, completions=[])
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    where.write_text("{not json", encoding="utf-8")
    assert measure.recorded(OPENAI, "plain", "run1", "stub", goldens=current) == (None, measure.UNSEALED)
    # The warning's words: how many, why, and what that costs in calls.
    assert measure.unreused_words("plain", 36, measure.UNSEALED, 1) == (
        "plain: 36 transcripts recorded here are not reused: not sealed by samt at the moment of writing -- written by another "
        "program, edited since, or by a samt before transcripts were sealed -- so the bytes cannot be taken for samt's own; "
        "36 calls are made instead"
    )
    assert measure.unreused_words("observe", 3, measure.OLDER_TRANSCRIPTS, 5) == (
        "observe: 3 transcripts recorded here are not reused: recorded on another set of sample projects than the ones installed; "
        "up to 15 calls are made instead"
    )
    assert measure.unreused_words("plain", 1, measure.UNSEALED, 1).startswith("plain: 1 transcript recorded here is not reused: ")
    assert measure.unreused_words("plain", 1, measure.UNSEALED, 1).endswith("; 1 call is made instead")


def test_a_sealed_transcript_is_reused_whatever_the_entry_and_one_edited_since_is_set_aside_with_its_cost_said(tmp_path: Path, monkeypatch, tty, keyed):
    # The first live measure after the resume shipped (2026-10-10) reused
    # nothing: the entry had been written by an older samt, so its seal
    # failed. Decided: a transcript sealed as Samt wrote it is reused
    # whatever the entry's state -- the entry's fingerprint guards the
    # entry's counts, not the transcripts -- and one whose bytes no longer
    # match is set aside, the warning saying how many, why, and how many
    # calls that costs.
    from golden.test_golden import completion_for

    names = names_open()
    mine = measure.openrouter(MODEL)
    use_client(monkeypatch, ScriptedClient(*(completion_for(name) for name in names)))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    sealed = json.loads((trust.config_dir() / measure.MANIFEST).read_text(encoding="utf-8"))["transcripts"]
    assert sorted(sealed) == [f"{measure.slug(mine)}/plain/run1/{name}.json" for name in names]
    # An older samt wrote the entry: its fingerprint no longer matches, and the entry reads as not measured.
    seal = trust.config_dir() / measure.SEAL
    broken = json.dumps({"seal_version": measure.SEAL_VERSION, "entries": {}})
    seal.write_text(broken, encoding="utf-8")
    entry, note = measure.load(mine)
    assert entry is None and note is not None and measure.UNCONFIRMED in note
    # The transcripts are sealed as written: every one is reused, no call made, and the entry is rebuilt and sealed from the replay.
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stderr.splitlines()
    assert item(result.stderr, "Does").endswith(f"; no model call: {OPEN} transcripts recorded here answer every run")
    assert any(line.startswith("samt: warning: ") and measure.UNCONFIRMED in line for line in lines)
    assert not any("not reused" in line for line in lines)
    entry, note = measure.load(mine)
    assert note is None and entry is not None and entry.plain[0].reused == OPEN and entry.plain[0].calls == 0
    # Two transcripts edited since -- one forged whole with its header intact, one with a byte changed: set aside, said, and
    # those two calls made; the rest reused. The manifest then holds the fresh writes.
    forged, touched = (measure.transcripts(mine) / "plain" / "run1" / f"{name}.json" for name in (names[0], names[1]))
    document = json.loads(forged.read_text(encoding="utf-8"))
    document["completions"] = [completion_for(names[2]).model_dump(mode="json")]
    forged.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    touched.write_bytes(touched.read_bytes().replace(b'"seconds"', b'"seconds" '))
    client = ScriptedClient(completion_for(names[0]), completion_for(names[1]))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    lines = result.stderr.splitlines()
    assert f"samt: warning: {measure.unreused_words('the checks', 2, measure.UNSEALED, 1)}" in lines
    assert item(result.stderr, "Does").endswith(f"; up to 2 model calls, {OPEN - 2} transcripts recorded here reused")
    assert MEASURE_QUESTION in result.stdout
    assert running(result.stderr)[0].startswith(progress_line("plain", "run1", 1, OPEN, names[0], 0.0, reused=False).split("today")[0])
    assert running(result.stderr)[2].endswith("(reused)") and f" {names[2]} " in running(result.stderr)[2]
    assert sum(1 for each in ledger.read(tmp_path)[0] if each.kind == "measure") == OPEN + 2
    import hashlib

    sealed = json.loads((trust.config_dir() / measure.MANIFEST).read_text(encoding="utf-8"))["transcripts"]
    assert sealed[f"{measure.slug(mine)}/plain/run1/{names[0]}.json"] == hashlib.sha256(forged.read_bytes()).hexdigest()
    # And now every one is reused again.
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert item(result.stderr, "Does").endswith(f"; no model call: {OPEN} transcripts recorded here answer every run")


# --- where the time went: seconds on every call, reasoning tokens when the provider says ---------


def test_the_recording_client_times_each_call_and_the_replay_times_none():
    from samt.proposer import Recording, Replaying
    from test_proposer import tool_call

    ticks = iter([10.0, 12.5, 20.0, 20.25])
    recording = Recording(ScriptedClient(tool_call({"1.1": []}), tool_call({"1.1": []})), clock=lambda: next(ticks))
    recording.chat.completions.create(model="a/b", messages=[])
    recording.chat.completions.create(model="a/b", messages=[])
    assert recording.seconds == [2.5, 0.25] and len(recording.kept) == 2 and len(recording.seen) == 2
    replaying = Replaying(recording.kept)
    replaying.chat.completions.create(model="a/b", messages=[])
    assert replaying.seconds == [] and len(replaying.seen) == 1


def test_every_measure_ledger_line_says_how_long_the_machine_waited_and_what_the_model_reasoned(tmp_path: Path, monkeypatch, tty, keyed):
    from openai.types import CompletionUsage
    from golden.test_golden import completion_for

    names = names_open()
    reasoned = CompletionUsage.model_validate(
        {"prompt_tokens": 1804, "completion_tokens": 715, "total_tokens": 2519, "completion_tokens_details": {"reasoning_tokens": 228}, "cost": 0.0013}
    )
    script = [completion_for(name).model_copy(update={"usage": reasoned}) if name == "drifting" else completion_for(name) for name in names]
    use_client(monkeypatch, ScriptedClient(*script))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    measured = [each for each in ledger.read(tmp_path)[0] if each.kind == "measure"]
    assert len(measured) == OPEN and all(each.seconds is not None and each.seconds >= 0 for each in measured)
    [drifting] = [each for each in measured if (each.tokens or {}).get("reasoning")]
    assert drifting.tokens == {"in": 1804, "out": 715, "reasoning": 228} and drifting.cost == 0.0013
    transcript = json.loads((measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1" / "drifting.json").read_text(encoding="utf-8"))
    assert len(transcript["seconds"]) == 1 and transcript["seconds"][0] >= 0
    assert transcript["completions"][0]["usage"]["completion_tokens_details"]["reasoning_tokens"] == 228


# --- the ceiling in dollars, before the question ----------------------------------------------------


def test_the_ceiling_in_dollars_is_said_from_a_price_with_its_assumptions_or_said_unknown():
    from samt.trust import Price

    price = Price(input_per_million=0.2, output_per_million=0.8)
    assert measure.tokens_of(10_000) == 2_500 and measure.tokens_of(1) == 1 and measure.CHARS_PER_TOKEN == 4
    words = measure.ceiling_words(calls=36, tokens_in=48_000, tokens_out=36 * 4_096, price=price, source="the price openrouter lists now", caps=(4_096,))
    assert words == (
        "at most about $0.13 at the price openrouter lists now ($0.2 in / $0.8 out per million tokens): "
        "input from the prompts samt will send, about 48,000 tokens in all; output counted at the 4,096-token cap per call, 36 calls"
    )
    # Caps that differ by call -- the proposal's scales with each project's open criteria -- are said as a range.
    ranged = measure.ceiling_words(calls=18, tokens_in=40_000, tokens_out=18 * 2_048, price=price, source="the price openrouter lists now", caps=(1_536, 2_560, 2_048))
    assert ranged.endswith("output counted at each call's own cap, 1,536 to 2,560 tokens; 18 calls")
    assert ranged.startswith("at most about $0.04 ")
    free = Price(input_per_million=0, output_per_million=0)
    assert measure.ceiling_words(calls=36, tokens_in=48_000, tokens_out=1, price=free, source="the price you typed", caps=(1,)) == "at most nothing: you priced it as free, so the limit counts nothing here"
    assert measure.ceiling_words(calls=36, tokens_in=48_000, tokens_out=1, price=None, source="", caps=(1,)) == (
        "the ceiling in dollars is unknown: no price is listed for this model by its provider and none is typed"
    )


def test_the_typical_figures_are_what_the_recorded_runs_spent_per_call_on_these_projects():
    # The derivation, pinned: the shipped figures are the means over the
    # recorded runs of each layer -- the golden recordings (one call each)
    # and the observe runs' every call -- rounded to ten tokens and a tenth
    # of a call. A fixture added or changed moves them, and this says so.
    from samt.measure import TYPICAL, TYPICAL_FROM, Typical, typical_of

    fixtures = Path(__file__).resolve().parent / "fixtures"
    plain = [[json.loads(path.read_text(encoding="utf-8"))] for path in sorted((fixtures / "golden").glob("*.json"))]
    plain += [json.loads(path.read_text(encoding="utf-8"))["completions"] for path in sorted((fixtures / "plain").rglob("*.json"))]
    observe = [json.loads(path.read_text(encoding="utf-8"))["completions"] for path in sorted((fixtures / "observe").rglob("*.json"))]
    assert len(plain) >= 40 and len(observe) >= 80
    assert TYPICAL["plain"] == typical_of(plain) == Typical(calls=1.0, tokens_in=1_770, tokens_out=210)
    assert TYPICAL["observe"] == typical_of(observe) == Typical(calls=2.2, tokens_in=2_280, tokens_out=220)
    assert TYPICAL_FROM == "the recorded gpt-4.1-mini, gpt-4.1 and gpt-6-luna runs shipped with samt"
    assert typical_of([]) is None and typical_of([[{"choices": []}]]) is None  # nothing counted: no figure
    # The agents figures (2026-10-18, re-derived 2026-10-26), the specialists and the judge apart,
    # over every recorded agents transcript shipped, by the header's roles.
    from samt.measure import TYPICAL_AGENTS, agents_typical_of

    agents = [
        (loaded["roles"], loaded["completions"])
        for loaded in (json.loads(path.read_text(encoding="utf-8")) for path in sorted((fixtures / "agents").rglob("*.json")))
    ]
    assert len(agents) >= 52
    specialists, judge = agents_typical_of(agents)
    assert TYPICAL_AGENTS["specialists"] == specialists == Typical(calls=7.2, tokens_in=2_360, tokens_out=150)
    assert TYPICAL_AGENTS["judge"] == judge == Typical(calls=1.0, tokens_in=1_570, tokens_out=120)
    assert agents_typical_of([]) == (None, None)


def test_agents_cost_is_two_figures_and_its_derivation_the_details_with_the_judge_apart_when_it_differs():
    # Step 6 of the plan (2026-10-24): the one cost line of
    # 2026-10-18 became the Cost: item's two figures (`agents_cost`) and,
    # under --details, how they were counted (`agents_cost_details`).
    from samt.measure import Ceiling, TYPICAL_AGENTS_FROM, agents_cost, agents_cost_details
    from samt.trust import Price

    price = Price(input_per_million=0.1, output_per_million=0.4)
    specialists = Ceiling(16, 400_000, 16 * 2_560, (2_560,))
    judge = Ceiling(5, 150_000, 5 * 2_560, (2_560,))
    typical, most = agents_cost(price=price, specialists=specialists, judge=judge, judge_price=price)
    # typical: 7.2 * (2360*0.1 + 150*0.4) + 1.0 * (1570*0.1 + 120*0.4) micro-dollars = 2,131.2 + 205.0
    assert typical == pytest.approx(0.0023362) and most == pytest.approx((550_000 * 0.1 + 21 * 2_560 * 0.4) / 1_000_000)
    one = agents_cost_details(price=price, source="the price openrouter lists now", specialists=specialists, judge=judge)
    assert one == (
        f"cost, typically: what {TYPICAL_AGENTS_FROM} spent, 7.2 calls a project, 2,360 in and 150 out each for the checks "
        "and the specialists, 1 call, 1,570 in and 120 out each for the judge",
        "cost, at most: the prompts samt will send, about 550,000 tokens in all, and every output at the 2,560-token cap, 21 calls",
        "cost, priced: at the price openrouter lists now ($0.1 in / $0.4 out per million tokens)",
    )
    dear = Price(input_per_million=2.0, output_per_million=8.0)
    typical, most = agents_cost(price=price, specialists=specialists, judge=judge, judge_price=dear)
    # judge ceiling: 150000*2 + 12800*8 = 402,400 micro-dollars, beside the specialists' 400000*0.1 + 40960*0.4
    assert most == pytest.approx((40_000 + 16_384 + 402_400) / 1_000_000)
    apart = agents_cost_details(
        price=price, source="the price openrouter lists now", specialists=specialists, judge=judge,
        judge_price=dear, judge_source="the price openrouter lists now for openai/gpt-4.1", judge_apart=True,
    )
    assert apart[2] == "cost, the checks and the specialists: at the price openrouter lists now ($0.1 in / $0.4 out per million tokens), typically under a cent, at most about $0.06"
    assert apart[3] == "cost, the judge's 5 calls: at the price openrouter lists now for openai/gpt-4.1 ($2.00 in / $8.00 out per million tokens), typically under a cent, at most about $0.41"
    # No price: no figure, never a guess; a free price counts nothing.
    assert agents_cost(price=None, specialists=specialists, judge=judge, judge_price=price) == (None, None)
    assert agents_cost(price=price, specialists=specialists, judge=judge, judge_price=None) == (None, None)
    unknown = agents_cost_details(price=None, source="x", specialists=specialists, judge=judge, judge_apart=True)
    assert unknown[2] == "cost, the checks and the specialists: no price is listed for this model by its provider and none is typed, so no figure"
    assert unknown[3] == "cost, the judge's 5 calls: no price is listed for its model by its provider and none is typed, so no figure"
    free = Price(input_per_million=0, output_per_million=0)
    assert agents_cost(price=free, specialists=specialists, judge=judge, judge_price=free) == (None, None)
    assert agents_cost_details(price=free, source="x", specialists=specialists, judge=judge)[2] == "cost, priced: priced by you as free, so the limit counts nothing here"


def test_the_typical_figure_is_said_before_the_ceiling_with_what_it_is_based_on():
    from samt.measure import TYPICAL, TYPICAL_FROM, Typical, typical_words
    from samt.trust import Price

    price = Price(input_per_million=0.2, output_per_million=0.8)
    shipped = [("plain", 18, TYPICAL["plain"], TYPICAL_FROM), ("observe", 18, TYPICAL["observe"], TYPICAL_FROM)]
    words = typical_words(layers=shipped, price=price, source="the price openrouter lists now")
    # 18 x (1,770 x 0.2 + 210 x 0.8) + 18 x 2.2 x (2,280 x 0.2 + 220 x 0.8) = 9,396 + 25,027 micro-dollars: about three cents.
    assert words == (
        "typically about $0.03 at the price openrouter lists now, from what recorded runs spent on these same projects: "
        "plain, 1,770 tokens in and 210 out a call (the recorded gpt-4.1-mini, gpt-4.1 and gpt-6-luna runs shipped with samt); "
        "observe, 2.2 calls a project, 2,280 in and 220 out each (the same runs); a model that reasons more than these spends more output"
    )
    # Based on the user's own transcripts: named as such, and no word about reasoning -- they are this model's.
    own = [("plain", 8, Typical(calls=1.0, tokens_in=2_080, tokens_out=570), "your 28 transcripts recorded here for this destination")]
    assert typical_words(layers=own, price=price, source="the price you typed") == (
        "typically about $0.01 at the price you typed, from what recorded runs spent on these same projects: "
        "plain, 2,080 tokens in and 570 out a call (your 28 transcripts recorded here for this destination)"
    )
    # Under half a cent, and with no price at all.
    assert typical_words(layers=[("plain", 1, TYPICAL["plain"], TYPICAL_FROM)], price=price, source="x").startswith("typically under a cent at x, ")
    assert typical_words(layers=shipped, price=None, source="") == (
        "typically, from what recorded runs spent on these same projects: "
        "plain, 1,770 tokens in and 210 out a call (the recorded gpt-4.1-mini, gpt-4.1 and gpt-6-luna runs shipped with samt); "
        "observe, 2.2 calls a project, 2,280 in and 220 out each (the same runs); no price to count them in dollars"
    )
    free = Price(input_per_million=0, output_per_million=0)
    assert typical_words(layers=shipped, price=free, source="the price you typed") == ""


def test_the_line_before_the_question_says_the_ceiling_in_dollars_from_the_listed_or_typed_price(tmp_path: Path, monkeypatch, tty, keyed):
    from openai.types import Model

    from samt.trust import Consent, Price, save

    flash = Model.model_validate({"id": MODEL, "created": 0, "object": "model", "owned_by": "x", "supported_parameters": ["tools", "tool_choice"], "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}})
    use_client(monkeypatch, Listing(flash))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1", "--details"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    # The two figures on the `Cost:` item, their derivation under --details.
    import re as _re

    assert _re.fullmatch(r"typically \$0\.01, at most \$\d\.\d\d, priced by the provider; today \$0\.00 so far", item(result.stderr, "Cost")), item(result.stderr, "Cost")
    shown = flat(result.stderr)
    found = _re.search(r"at most about \$[\d.]+ at the price openrouter lists now \(\$0\.2 in / \$0\.8 out per million tokens\): input from the prompts samt will send, about .*? calls", shown)
    assert found, shown
    ceiling = found.group(0)
    # The typical figure first, from what the recorded runs of this layer spent per call, saying which: here the shipped ones.
    typical = (
        "typically about $0.01 at the price openrouter lists now, from what recorded runs spent on these same projects: "
        "the checks, 1,770 tokens in and 210 out a call (the recorded gpt-4.1-mini, gpt-4.1 and gpt-6-luna runs shipped with samt); "
        "a model that reasons more than these spends more output"
    )
    assert f"{typical} {ceiling}" in shown
    # Each call counted at the cap it will actually get: the proposal's, sized for that project's open criteria.
    from samt.proposer import CEILING_TOKENS, output_cap

    found = _re.search(r"output counted at each call's own cap, ([\d,]+) to ([\d,]+) tokens; (\d+) calls$", ceiling)
    assert found, ceiling
    low, high, calls = (int(each.replace(",", "")) for each in found.groups())
    assert output_cap(1) <= low < high < CEILING_TOKENS and calls == OPEN
    assert "4,096" not in ceiling
    assert ledger.read(tmp_path)[0] == []
    # The observe layer's calls are counted at the cap an observing round
    # gets: the proposal's room plus room for up to three observations.
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1", "--details"], input="n\n")
    ceiling = _re.search(r"at most about \$.*? calls", flat(result.stderr)).group(0)
    found = _re.search(r"output counted at each call's own cap, ([\d,]+) to ([\d,]+) tokens; (\d+) calls$", ceiling)
    assert found, ceiling
    low, high, calls = (int(each.replace(",", "")) for each in found.groups())
    assert low == output_cap(1, deep.MAX_OBSERVATIONS) == 5_376 and low < high < CEILING_TOKENS and calls == OPEN * 5
    # Not listed: said unknown, the measure still offered. The list is read
    # once per process, so the one read above is forgotten first.
    forget_listings()
    use_client(monkeypatch, Listing())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1", "--details"], input="n\n")
    assert "the ceiling in dollars is unknown: no price is listed for this model by its provider and none is typed" in flat(result.stderr)
    assert item(result.stderr, "Cost") == "priced by the provider (no listed price to estimate with); today $0.00 so far"
    # On a row that sends no price, the price typed at setup is the one: the listing is not asked.
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv(MODEL_ENV, "gpt-5")
    mine = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
    save(tmp_path, Consent(destination=mine, price=Price(input_per_million=1.25, output_per_million=10.0)))
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1", "--details"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "at most about $" in flat(result.stderr) and "at the price you typed ($1.25 in / $10.00 out per million tokens)" in flat(result.stderr)
    assert item(result.stderr, "Cost").startswith("typically ") and "priced by you: $1.25 in / $10.00 out per million tokens" in item(result.stderr, "Cost")


# --- a retried call in the measure: said, and every attempt in the ledger --------------------------


def test_a_measure_call_the_sdk_retried_is_said_and_every_attempt_counted(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for
    from test_proposer import mock_client

    names = names_open()
    script: list = []
    for name in names:
        if name == "drifting":
            script.append(502)
        script.append(completion_for(name))
    use_client(monkeypatch, mock_client(*script))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert f"{MODEL}: retried once -- 2 attempts sent, each counted toward the limit" in flat("\n".join(running(result.stderr)))
    measured = [each for each in ledger.read(tmp_path)[0] if each.kind == "measure"]
    assert len(measured) == OPEN and sum(each.retries for each in measured) == 1
    [plain] = measure.load(measure.openrouter(MODEL))[0].plain
    assert plain.matched and plain.calls == OPEN


# --- a timeout is a recorded outcome, like a failed reply ------------------------------------------


def test_a_call_that_times_out_in_the_measure_is_recorded_and_the_run_goes_on(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for

    names = names_open()
    script = [openai.APITimeoutError(request=None) if name == "drifting" else completion_for(name) for name in names]  # type: ignore[arg-type]
    client = ScriptedClient(*script)
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    [plain] = measure.load(measure.openrouter(MODEL))[0].plain
    why = plain.failed["drifting"]
    assert why.startswith("OpenRouter did not answer within 300 seconds a try: ") and "over 1 attempt" in why
    assert plain.accused["drifting"] == f"{measure.NO_REPORT}{why}" and plain.calls == OPEN
    assert f"drifting: {measure.NO_REPORT}{why}" in flat("\n".join(running(result.stderr)))
    measured = [each for each in ledger.read(tmp_path)[0] if each.kind == "measure"]
    assert len(measured) == OPEN
    [unanswered] = [each for each in measured if each.tokens is None]
    assert unanswered.cost is None and unanswered.seconds is not None
    assert f"drifting, the checks run 1: {measure.NO_REPORT}{why}" in flat(result.stdout)
    assert "replies that failed: 1;" in flat(details_of())
    assert not (measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1" / "drifting.json").exists()  # nothing came back to keep


def test_a_timeout_on_an_investigations_first_call_is_recorded_in_the_observe_run(tmp_path: Path, monkeypatch, tty):
    from openai.types.chat import ChatCompletion

    from samt import deep, proposer

    monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1")
    mine = Destination(provider="openai", model="openai/gpt-4.1", base_url="https://api.openai.com/v1")
    timeout = openai.APITimeoutError(request=None)  # type: ignore[arg-type]
    script: list = []
    for path in sorted((FIXTURES / "run1").glob("*.json")):
        if path.stem == "stub":
            script.append(timeout)
        else:
            script.extend(ChatCompletion.model_validate(each) for each in json.loads(path.read_text(encoding="utf-8"))["completions"])
    client = ScriptedClient(*script)
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    [run] = measure.load(mine)[0].observe
    # The investigator's own, smaller timeout on its rounds is the one said:
    # the limit that call was given, whatever the runner's clock read before
    # it (Windows CI once spent enough to give it 119), never CALL_SECONDS.
    given = client.calls[script.index(timeout)]["timeout"]
    assert given == int(given) and given <= deep.DEFAULT.seconds < proposer.CALL_SECONDS
    assert list(run.failed) == ["stub"] and f"did not answer within {given:g} seconds a try" in run.failed["stub"]
    assert run.found == 3 and run.planted == 5
    measured = [each for each in ledger.read(tmp_path)[0] if each.kind == "measure"]
    assert len(measured) == run.calls and sum(1 for each in measured if each.tokens is None) == 1  # the unanswered call counts


# --- the output cap: 4,096 on every call, a reply cut by it a recorded failure ----------------------


def test_the_output_cap_is_4096_on_every_call_samt_makes_and_the_ceiling_counts_at_it():
    from samt import chat, deep, draft, proposer, seal

    assert proposer.MAX_TOKENS == 4_096  # the fixed cap: the goal assistant, the seal; the chat's own and the probe's are under it
    assert draft.MAX_TOKENS == seal.MAX_TOKENS == proposer.MAX_TOKENS  # by value: a boundary test may have re-imported one
    assert chat.MAX_TOKENS <= proposer.MAX_TOKENS and proposer.PROBE_MAX_TOKENS <= proposer.MAX_TOKENS
    from samt.proposer import build_request, expected_keys, output_cap
    from test_proposer import sample_inputs

    request = build_request("# files\n", sample_inputs(), "a/b")
    assert request["max_tokens"] == output_cap(len(expected_keys(sample_inputs(), False)))
    assert deep.output_cap is output_cap or deep.output_cap(3) == output_cap(3)


def test_a_reply_cut_by_the_cap_is_a_recorded_failure_in_the_measure_not_a_crash(tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for
    from test_proposer import tool_call

    names = names_open()
    cut = tool_call({"1.1": []}, finish_reason="length")
    client = ScriptedClient(*(cut if name == "prose" else completion_for(name) for name in names))
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    [plain] = measure.load(measure.openrouter(MODEL))[0].plain
    why = plain.failed["prose"]
    assert why.startswith("The model ran out of room (") and "Samt's allowance for " in why and "before finishing its proposal" in why
    assert "split the goal" not in why  # under the ceiling, the allowance is Samt's to widen, not the user's goal to cut
    assert plain.calls == OPEN and (measure.transcripts(measure.openrouter(MODEL)) / "plain" / "run1" / "prose.json").exists()
    assert f"prose, the checks run 1: {measure.NO_REPORT}{why}" in flat(result.stdout)
    assert "replies that failed: 1;" in flat(details_of())


# --- the agents layer (step 4 of the plan) -------------------------------------------
#
# `samt agents` end to end on the thirteen goldens of `measure.AGENTS`, each
# from its before tree, scored on the triple (kind, criterion, path) against
# `AGENTS_PLANTED`; the standing is the (specialists, judge) pair's. Offline:
# a scripted model raises exactly the planted findings, or noise, or fails.

import shutil  # noqa: E402
from typing import Any  # noqa: E402

from test_agents import finding, look, read, report, rule  # noqa: E402
from test_chat import prose  # noqa: E402

import samt.agents  # noqa: E402
from samt import baseline, reads  # noqa: E402
from samt.cli import AGENTS_CALLS, JUDGE_FOR_AGENTS, agents_app  # noqa: E402
from samt.measure import AGENTS, AGENTS_PLANTED, OPENROUTER_URL, AgentsRun, Judged, Pair, RoleCounts  # noqa: E402
from samt.models import Finding  # noqa: E402
from samt.snapshot import take  # noqa: E402

ROLE_OF = {"not-as-claimed": "conformance", "cannot-fail": "tests", "drift": "scope", "untouched": "scope", "unclear": "scope"}
PLANTED_COUNT = sum(len(each) for each in AGENTS_PLANTED.values())


def found(kind: str, criterion: str | None = None, path: str | None = None, *, role: str | None = None, principle: int | None = None) -> Finding:
    phase = number = None
    if criterion:
        phase, number = (int(part) for part in criterion.split("."))
    return Finding(
        kind=kind,  # type: ignore[arg-type]
        role=role or ROLE_OF[kind],  # type: ignore[arg-type]
        phase=phase,
        criterion=number,
        path=path,
        line=None if kind == "untouched" else "a line long enough to be a quote",
        concern="an opinion",
        principle=principle,
        principle_text="a principle" if principle else None,
    )


def agents_run(number: int, *, hits: int = 11, admitted: int = 11, found_: int = 11, noisy: tuple[str, ...] = (), failed: dict[str, str] | None = None) -> AgentsRun:
    return AgentsRun(
        at="2026-10-17T10:00:00Z", run=f"run{number}", admitted=admitted, hits=hits, planted=PLANTED_COUNT, found=found_, noisy=noisy, calls=200, cost=1.0, failed=failed or {}
    )


def test_the_agents_digest_is_over_the_thirteen_and_their_before_trees(tmp_path: Path, monkeypatch):
    before = measure.agents_digest()
    assert len(before) == 64 and before != measure.digest()
    goldens = tmp_path / "goldens"
    pasts = tmp_path / "agent_baselines"
    shutil.copytree(GOLDENS, goldens, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(measure.AGENT_BASELINES, pasts, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(measure, "GOLDENS", goldens)
    monkeypatch.setattr(measure, "AGENT_BASELINES", pasts)
    assert measure.agents_digest() == before
    plain = measure.digest()
    # A plain-only golden moving leaves the agents' set as it was.
    (goldens / "planted" / "FINAL_RESULT.md").write_bytes(b"# changed\n\n## Phase 1 -- x\n- y\n")
    assert measure.agents_digest() == before and measure.digest() != plain
    plain = measure.digest()
    # A file under an agents golden's before tree is a file of the set, and of no other.
    (pasts / "vacuous" / measure.BEFORE / "extra.txt").write_bytes(b"moved")
    changed = measure.agents_digest()
    assert changed != before and measure.digest() == plain
    # And so is one under an agents-only golden itself; a cache is not.
    (goldens / "vague" / "extra.txt").write_bytes(b"moved")
    assert measure.agents_digest() != changed and measure.digest() == plain
    (goldens / "vague" / "__pycache__").mkdir()
    (goldens / "vague" / "__pycache__" / "x.pyc").write_bytes(b"cache")
    assert measure.agents_digest() == measure.agents_digest()


def test_the_agents_metrics_match_on_the_triple_never_the_sentence_or_the_principle():
    mixture = {
        "drift_module": [found("drift", path="app/telemetry.py"), found("drift", path="app/store.py", principle=2)],  # a hit, a wrong path
        "untouched_phase": [found("untouched", "2.1")],  # one of its two
        "vague": [found("unclear", "1.2")],  # a hit
        "stub": [found("not-as-claimed", "1.2", "app/invoice.py")],  # the right file under a clean line: a miss
        "clean_tests": [found("unclear", "1.1")],  # a clean golden: noise
        "vacuous": [],
    }
    got = measure.agents_metrics(mixture)
    assert (got.admitted, got.hits, got.planted, got.found) == (6, 3, PLANTED_COUNT, 3) and got.noisy == ("clean_tests",)
    # Twelve since 2026-10-17: `workaround` 1.2 planted under the step 2 rule
    # after four recorded runs of four raised it, one cause under two criteria.
    assert PLANTED_COUNT == 12 and not measure.clears(got)
    assert measure.hits_planted("workaround", found("not-as-claimed", "1.2", "app/limiter.py")) is not None
    assert measure.hits_planted("workaround", found("not-as-claimed", "1.2", "README.md")) is None
    perfect = {
        name: [found(each.kind, each.criterion, sorted(each.paths)[0] if each.paths else None) for each in planted]
        for name, planted in AGENTS_PLANTED.items()
    }
    best = measure.agents_metrics(perfect)
    assert best.precision == 1.0 and best.recall == 1.0 and measure.clears(best) and best.noisy == ()
    # The principle a drift names is not in the triple; a path on an untouched is a miss.
    assert measure.hits_planted("drift_module", found("drift", path="app/telemetry.py", principle=1)) is not None
    assert measure.hits_planted("drift_module", found("drift", path="app/telemetry.py")) is not None
    assert measure.hits_planted("vague", found("unclear", "1.2")) is not None
    assert measure.hits_planted("vague", found("unclear", "1.1")) is None
    assert measure.hits_planted("clean_growth", found("drift", path="app/x.py")) is None
    assert measure.standing([best]) == ONCE and measure.standing([best, best]) == CLEARED and measure.standing([best, got]) == BELOW


def test_role_counts_and_the_judges_four_counts_are_diagnostics_over_the_gated():
    gated = {
        "stub": {"conformance": [found("not-as-claimed", "1.1", "app/invoice.py"), found("unclear", "1.2", role="conformance")], "scope": [found("untouched", "1.1")]},
        "vague": {"scope": [found("unclear", "1.2")]},
    }
    assert measure.role_counts(gated) == {"conformance": RoleCounts(admitted=2, hits=1, found=1), "scope": RoleCounts(admitted=2, hits=1, found=1)}
    flat = {name: [each for by_role in roles.values() for each in by_role] for name, roles in gated.items()}
    kept = {"stub": [found("not-as-claimed", "1.1", "app/invoice.py")], "vague": []}
    assert measure.judged(flat, kept) == Judged(planted_kept=1, planted_dropped=1, clean_kept=0, clean_dropped=2)
    assert measure.judged({}, {}) == Judged() and measure.role_counts({}) == {}


def test_the_pair_slug_key_words_and_transcripts_directory():
    mine = openrouter("openai/gpt-6-luna")
    other = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
    assert measure.same_judge(mine, mine) and not measure.same_judge(mine, other)
    assert measure.pair_slug(mine, mine) == slug(mine) == "openrouter--openai--gpt-6-luna"
    assert measure.pair_slug(mine, other) == "openrouter--openai--gpt-6-luna+judge-openai--gpt-5"
    assert measure.pair_key(mine, other) == f"{key(mine)} judged by {key(other)}"
    assert measure.pair_words(mine, mine) == "openai/gpt-6-luna on openrouter judging its own findings"
    assert measure.pair_words(mine, other) == "openai/gpt-6-luna on openrouter judged by gpt-5 on openai"
    assert measure.pair_transcripts(mine, mine) == measure.transcripts(mine)
    assert measure.pair_transcripts(mine, other) == trust.config_dir() / measure.DIRECTORY / measure.pair_slug(mine, other)


def test_a_pair_round_trips_sealed_beside_the_destinations_and_a_hand_edit_or_an_older_set_reads_as_not_measured():
    mine = openrouter("vendor/m")
    other = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
    assert measure.load_pair(mine, mine) == (None, None) and measure.pair_standing_of(mine, mine) == Standing(None)
    pair = Pair(specialists=mine, judge=mine, goldens=measure.agents_digest(), runs=(agents_run(1),))
    measure.save_pair(pair)
    loaded, note = measure.load_pair(mine, mine)
    assert note is None and loaded == pair and loaded.standing == ONCE
    assert measure.load_pair(mine, other) == (None, None)
    # Saving a destination carries the pair's seal as it was, and the reverse.
    measure.save(entry(OPENAI, run(1), run(2)))
    assert measure.load(OPENAI)[0] is not None and measure.load_pair(mine, mine)[0] == pair
    measure.save_pair(Pair(specialists=mine, judge=other, goldens=measure.agents_digest(), runs=(agents_run(1), agents_run(2))))
    assert measure.load(OPENAI)[0] is not None and measure.load_pair(mine, mine)[0] == pair
    assert measure.load_pair(mine, other)[0].standing == CLEARED
    assert measure.pair_standing_of(mine, other) == Standing(CLEARED, "here", 2, ("2026-10-17",))
    # A hand edit of one pair reads as not measured, with the line that says why; the others stand.
    document = json.loads(measure.path().read_text(encoding="utf-8"))
    document["pairs"][measure.pair_key(mine, mine)]["runs"][0]["hits"] = 0
    measure.path().write_text(json.dumps(document), encoding="utf-8")
    loaded, note = measure.load_pair(mine, mine)
    assert loaded is None and note is not None and measure.UNCONFIRMED in note
    assert measure.load_pair(mine, other)[0] is not None and measure.load(OPENAI)[0] is not None
    # Measured on another set of the agents' projects: not this one's measure.
    measure.save_pair(Pair(specialists=mine, judge=mine, goldens="an older set", runs=(agents_run(1),)))
    loaded, note = measure.load_pair(mine, mine)
    assert loaded is None and note is not None and measure.OLDER_GOLDENS in note
    # A file written before pairs existed reads with none.
    assert measure.Measured.model_validate({"measured_version": 1, "destinations": {}}).pairs == {}


def test_pair_standing_of_is_the_stricter_of_shipped_and_here_and_cleared_judges_names_the_other_judge(monkeypatch):
    mine = openrouter("vendor/m")
    other = openrouter("vendor/other")
    assert measure.cleared_judges(mine) == ()
    measure.save_pair(Pair(specialists=mine, judge=mine, goldens=measure.agents_digest(), runs=(agents_run(1, hits=5, found_=5),)))
    measure.save_pair(Pair(specialists=mine, judge=other, goldens=measure.agents_digest(), runs=(agents_run(1), agents_run(2))))
    assert measure.pair_standing_of(mine, mine).word == BELOW and measure.pair_standing_of(mine, mine).source == "here"
    assert measure.cleared_judges(mine) == (other,) and measure.cleared_judges(other) == ()
    assert samt.agents.pair_standing(mine, mine) == BELOW and samt.agents.pair_standing(mine, other) == CLEARED
    # The shipped table and the file disagreeing: the stricter decides, in both directions.
    shipped = Pair(specialists=mine, judge=mine, goldens=measure.SHIPPED, runs=(agents_run(1), agents_run(2)))
    monkeypatch.setattr(measure, "AGENTS_MEASURED", {(mine, mine): shipped, (mine, other): shipped.model_copy(update={"judge": other, "runs": (agents_run(1, hits=5, found_=5),)})})
    assert measure.shipped_pair(mine, mine) == CLEARED and measure.shipped_pair(mine, other) == BELOW
    here_decides = measure.pair_standing_of(mine, mine)
    assert here_decides.word == BELOW and here_decides.source == "here" and here_decides.over == Standing(CLEARED, "shipped")
    shipped_decides = measure.pair_standing_of(mine, other)
    assert shipped_decides.word == BELOW and shipped_decides.source == "shipped" and shipped_decides.over is not None and shipped_decides.over.word == CLEARED
    assert measure.cleared_judges(mine) == ()
    # Nothing recorded here for a pair the table has: the table answers.
    assert measure.pair_standing_of(other, other) == Standing(None)
    monkeypatch.setattr(measure, "AGENTS_MEASURED", {(other, other): shipped.model_copy(update={"specialists": other, "judge": other})})
    assert measure.pair_standing_of(other, other) == Standing(CLEARED, "shipped")


def test_an_agents_transcript_names_its_judge_and_is_reused_only_for_that_pair():
    mine = openrouter("vendor/m")
    other = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
    completions = [{"id": "x", "choices": []}]
    directory = measure.pair_transcripts(mine, other) / "agents" / "run1"
    assert measure.write_transcript(directory, "stub", mine, completions, goldens="g", seconds=[1.0], judge=other, roles=["checks", "conformance"]) is None
    document = json.loads((directory / "stub.json").read_text(encoding="utf-8"))
    assert document["judge"] == other.model_dump() and document["roles"] == ["checks", "conformance"] and document["goldens"] == "g"
    assert measure.recorded(mine, "agents", "run1", "stub", goldens="g", judge=other) == (completions, "")
    assert measure.recorded(mine, "agents", "run1", "stub", goldens="g", judge=mine) == (None, "")
    assert measure.recorded(mine, "agents", "run1", "stub", goldens="another", judge=other) == (None, measure.OLDER_TRANSCRIPTS)
    # The same-model pair's transcripts sit beside the destination's own runs; a plain transcript carries no judge and no roles.
    same = measure.pair_transcripts(mine, mine) / "agents" / "run1"
    assert measure.write_transcript(same, "stub", mine, completions, goldens="g", judge=mine) is None
    assert measure.recorded(mine, "agents", "run1", "stub", goldens="g", judge=mine) == (completions, "")
    assert measure.write_transcript(measure.transcripts(mine) / "plain" / "run1", "stub", mine, completions, goldens="g") is None
    plain = json.loads((measure.transcripts(mine) / "plain" / "run1" / "stub.json").read_text(encoding="utf-8"))
    assert "judge" not in plain and "roles" not in plain
    assert measure.recorded(mine, "plain", "run1", "stub", goldens="g") == (completions, "")
    # A transcript whose header names another judge is not this pair's.
    forged = directory / "vague.json"
    forged.write_text(json.dumps({**document, "judge": mine.model_dump()}), encoding="utf-8")
    measure.seal_transcript(forged, forged.read_bytes())
    assert measure.recorded(mine, "agents", "run1", "vague", goldens="g", judge=other) == (None, "")


def test_agents_tokens_counts_the_checks_once_and_four_budgets_at_the_cap():
    fixed = {"a": {"conformance": 400, "tests": 400, "scope": 400, "judge": 800}, "b": {"conformance": 4, "tests": 4, "scope": 4, "judge": 4}}
    tokens_in, tokens_out, caps = measure.agents_tokens(fixed, {"a": (4000, 2048)}, budget_bytes=120_000, calls=5, cap=4096)
    assert tokens_in == 1000 + 5 * (100 + 30_000) * 3 + 5 * (200 + 30_000) + 5 * (1 + 30_000) * 4
    assert tokens_out == 2048 + 8 * 5 * 4096 and caps == [2048] + [4096] * 8
    assert measure.agents_tokens({}, {}, budget_bytes=1, calls=1, cap=1) == (0, 0, [])


def test_pair_summary_and_agents_line_say_the_standing_and_the_diagnostics():
    mine = openrouter("vendor/m")
    other = openrouter("vendor/other")
    run_ = AgentsRun(
        at="2026-10-17T10:00:00Z",
        run="run1",
        admitted=12,
        hits=11,
        planted=11,
        found=11,
        noisy=("clean_tests",),
        calls=200,
        cost=1.5,
        failed={"vague": "tests: the reply was not a report"},
        before={"conformance": RoleCounts(admitted=5, hits=4, found=4)},
        judge=Judged(planted_kept=11, clean_kept=1, clean_dropped=2),
        code_dropped=1,
    )
    pair = Pair(specialists=mine, judge=mine, goldens=measure.agents_digest(), runs=(run_,))
    said = measure.pair_summary(pair)
    # In the user's words since step 8 of the plan: a row, the
    # failed reply beneath it, each run's diagnostics under --details.
    assert said.rows == ((measure.AGENTS_LABEL, "not measured: no complete agents run; `samt measure --layer agents` records one"),)
    assert said.problems == ("vague, the agents run 1: tests: the reply was not a report",)
    assert said.details == (
        "the agents, run 1: precision 0.92 (11 of 12 admitted), recall 1.00 (11 of 11 planted); noisy: clean_tests; "
        "the bar (precision 0.9, recall 0.5): cleared; replies that failed: 1; 200 model calls, $1.5",
        "  before the judge: conformance 4 of 5 on target, 4 planted found",
        "  the judge kept 11 planted and 1 clean, dropped 0 planted and 2 clean; code dropped 1",
        f"transcripts: {measure.pair_transcripts(mine, mine)}",
    )
    measure.save_pair(pair)
    assert measure.agents_line(mine, mine) == (
        "cleared the bar on one complete run (your runs here), which can be luck; `samt measure --layer agents` again"
    )
    measure.save_pair(pair.model_copy(update={"runs": (run_, run_.model_copy(update={"run": "run2"}))}))
    assert measure.agents_line(mine, mine) == "cleared the bar on every complete run (your runs here); this model may judge its own findings"
    measure.save_pair(pair.model_copy(update={"runs": (run_.model_copy(update={"hits": 5, "found": 5}),)}))
    assert measure.agents_line(mine, mine) == (
        "did not clear the bar (your runs here); samt agents judges with a model that cleared with these agents "
        "when one is measured and its key is here, else with this one, its findings shown to you only and never delivered"
    )
    measure.save_pair(pair.model_copy(update={"judge": other, "runs": (run_.model_copy(update={"hits": 5, "found": 5}),)}))
    assert measure.agents_line(mine, other) == "did not clear the bar (your runs here); their findings stay yours, never delivered to a coding agent"
    assert "  before the judge: nothing kept by code" in measure.pair_summary(pair.model_copy(update={"runs": (run_.model_copy(update={"before": {}}),)})).details
    for each in (measure.agents_line(mine, mine), measure.agents_line(mine, other), *said.details, *said.problems):
        assert screen.banned(each) == [], each


# --- the agents layer through the command: a scripted model on the thirteen ------------------------


@pytest.fixture
def unshipped(monkeypatch):
    """No shipped pair: the table's content is the bar test's business
    (tests/golden/test_agents_measured.py), and since 2026-10-17 it holds the
    measured default's same-model pair as below the bar, which the stricter
    rule would put over any standing a run here derives. The tests of the
    command measure the command."""
    monkeypatch.setattr(measure, "AGENTS_MEASURED", {})


def agents_open() -> set[str]:
    """The agents goldens whose checks ask a model: the checks' one call."""
    from samt.cli import _open
    from samt.loader import load

    opened: set[str] = set()
    for name in AGENTS:
        root = GOLDENS / name
        snapshot = take(root)
        if _open(root, load(root), run_tests=name in measure.RUN_TESTS, listed=[entry.path for entry in snapshot.files], truncated=snapshot.truncated):
            opened.add(name)
    return opened


AGENTS_MOST = sum(AGENTS_CALLS - (0 if name in agents_open() else 1) for name in AGENTS)
"""The most calls one agents run can make: four budgets of five on every
golden, and the checks' one where a model is asked (six of the thirteen)."""


def shown_line(root: Path, path: str) -> str:
    """A line a `read_file` of `path` shows a specialist: what it may cite.
    The golden sits inside this repository's work tree, so git is asked what
    it ignores, as every run that reads does (`cli.with_ignores`)."""
    from samt.cli import with_ignores

    lines = reads.read_file(reads.shelf(root, with_ignores(root, take(root))), path).shown[path]
    return max(lines, key=len)


def agents_script(
    name: str,
    *,
    noise: dict[str, list[dict[str, Any]]] | None = None,
    fail: str | None = None,
    judge_fails: bool = False,
) -> list[Any]:
    """The scripted replies for one golden, in the order the measure makes
    them: the checks' recorded proposal where a model is asked, then each
    specialist -- a look at the planted file, then a report of exactly the
    planted findings (plus `noise`, role -> findings) -- then the judge
    keeping every number, when anything reached it. `fail` names a role
    whose reply is prose; `judge_fails` makes the judge's so."""
    from golden.test_golden import completion_for
    from samt.loader import load

    root = GOLDENS / name
    principles = load(root).principles
    paths: dict[str, list[str]] = {role: [] for role in samt.agents.ROLES}
    findings: dict[str, list[dict[str, Any]]] = {role: [] for role in samt.agents.ROLES}
    for planted in AGENTS_PLANTED[name]:
        role = ROLE_OF[planted.kind]
        path = sorted(planted.paths)[0] if planted.paths else None
        line = shown_line(root, path) if path else None
        if path:
            paths[role].append(path)
        principle = "P1" if planted.kind == "drift" and principles else None
        findings[role].append(finding(planted.kind, planted.criterion, path, line, "a careful reviewer would look here", principle=principle))
    for role, extra in (noise or {}).items():
        findings[role].extend(extra)
    script: list[Any] = [completion_for(name)] if name in agents_open() else []
    gated = 0
    for role in samt.agents.ROLES:
        if fail == role:
            script.append(prose("nothing to say"))
            continue
        if paths[role]:
            script.append(look(*(read(path) for path in paths[role])))
        script.append(report(*findings[role]))
        gated += len(findings[role])
    if gated:
        script.append(prose("no ruling") if judge_fails else rule(*({"id": str(number), "ruling": "keep", "why": "the line shows it"} for number in range(1, gated + 1))))
    return script


def nothing_left_for_the_copies() -> bool:
    """The measure takes every copy's baseline and record of work away."""
    config = trust.config_dir()
    return all(not (config / name).exists() or not any((config / name).iterdir()) for name in (baseline.BASELINES, baseline.RECORD)) and not (config / "agents").exists()


def test_an_agents_measure_before_the_question_says_the_pair_the_calls_and_the_ceiling(tmp_path: Path, monkeypatch, tty, keyed, unshipped):
    use_client(monkeypatch, Listing())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stderr.splitlines()
    # The four items (step 8 of the plan), the judge on the `Model:` line.
    assert lines[0] == MEASURE_TITLE
    assert item(result.stderr, "Does") == f"{len(AGENTS)} sample projects for the agents and their judge, 1 run each; up to {AGENTS_MOST} model calls"
    assert item(result.stderr, "Model") == f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1); judge the same model"
    assert item(result.stderr, "Cost") == "priced by the provider (no listed price to estimate with); today $0.00 so far"
    assert AGENTS_CALLS == 21 and AGENTS_MOST == 7 * 20 + 6 * 21
    assert MEASURE_QUESTION in result.stdout
    assert f"samt: {MEASURE_NOT_RUN}" in lines
    assert ledger.read(tmp_path)[0] == [] and not measure.path().exists() and nothing_left_for_the_copies()
    # Under --details: the projects, what one takes, why there is no typical figure, the ceiling.
    shown = flat(runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1", "--details"], input="n\n").stderr)
    assert f"the sample projects for the agents, each from its before tree: {', '.join(AGENTS)}" in shown
    assert f"the agents: 1 run, up to {AGENTS_CALLS} model calls per project (1 for the checks where a model is asked, then four budgets of 5), at most {AGENTS_MOST} calls" in shown
    assert measure.NO_TYPICAL_AGENTS in shown
    assert "the ceiling in dollars is unknown: no price is listed for this model by its provider and none is typed" in shown
    assert "sample projects for the checks" not in shown
    # The ceiling with a price: the checks' calls at their own cap, the agents' at 4,096; no typical figure.
    from openai.types import Model

    forget_listings()
    flash = Model.model_validate({"id": MODEL, "created": 0, "object": "model", "owned_by": "x", "supported_parameters": ["tools", "tool_choice"], "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}})
    use_client(monkeypatch, Listing(flash))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1", "--details"], input="n\n")
    shown = flat(result.stderr)
    assert f"each call's own cap, " in shown and f"to 4,096 tokens; {AGENTS_MOST} calls" in shown
    assert item(result.stderr, "Cost").startswith("at most $") and "typically" not in item(result.stderr, "Cost")
    # The judge flags are this layer's.
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--judge-model", "vendor/other"], input="n\n")
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {JUDGE_FOR_AGENTS}" in result.stderr.splitlines()
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1", "--judge-model", "vendor/other", "--details"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert item(result.stderr, "Model") == f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1); judge vendor/other there"
    pair_at = measure.pair_transcripts(measure.openrouter(MODEL), measure.openrouter("vendor/other"))
    assert f"and, for the agents and their judge, {pair_at}" in flat(result.stderr)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--judge-provider", "openai"], input="n\n")
    assert result.exit_code == EXIT_NO_REPORT and "name its model too (--judge-model ID)" in result.stderr
    assert ledger.read(tmp_path)[0] == []


def test_an_agents_measure_runs_the_thirteen_from_their_before_trees_and_derives_the_pairs_standing(tmp_path: Path, monkeypatch, tty, keyed, unshipped):
    mine = measure.openrouter(MODEL)
    script = [item for name in AGENTS for item in agents_script(name)]
    client = ScriptedClient(*script)
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1", "--details"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    pair, note = measure.load_pair(mine, mine)
    assert note is None and pair is not None and pair.goldens == measure.agents_digest()
    [run_] = pair.runs
    assert (run_.admitted, run_.hits, run_.planted, run_.found, run_.noisy) == (12, 12, 12, 12, ())
    assert run_.failed == {} and run_.reused == 0 and run_.calls == len(script)
    assert run_.cost is None  # the hand-built golden proposals carry no price, so the run is unpriced, said as such
    assert run_.before == {
        "conformance": RoleCounts(admitted=5, hits=5, found=5),
        "scope": RoleCounts(admitted=6, hits=6, found=6),
        "tests": RoleCounts(admitted=1, hits=1, found=1),
    }
    assert run_.judge == Judged(planted_kept=12) and run_.code_dropped == 0
    assert pair.standing == ONCE and measure.pair_standing_of(mine, mine) == Standing(ONCE, "here", 1, (run_.at[:10],))
    assert samt.agents.pair_standing(mine, mine) == ONCE
    # Said per golden, in order, today's spend before each (the model and
    # where it goes are the screen's `Model:`); under --details each role's
    # rounds and its line beneath the golden, in the words `samt agents` uses.
    shown = running(result.stderr)
    assert shown[0] == progress_line("agents", "run1", 1, len(AGENTS), AGENTS[0], 0.0, reused=False)
    assert any(line.startswith(progress_line("agents", "run1", len(AGENTS), len(AGENTS), AGENTS[-1], 0.0, reused=False).split("today")[0]) for line in shown)
    assert any(line.startswith("    scope 1/5: read app/telemetry.py") for line in shown)
    assert "    scope: 1 finding kept by code, 0 dropped" in shown and not any(screen.banned(line) for line in shown)
    # The transcripts: under the destination's slug, layer agents, naming the judge and each completion's role.
    where = measure.transcripts(mine) / "agents" / "run1"
    assert sorted(path.stem for path in where.glob("*.json")) == list(AGENTS)
    one = json.loads((where / "drift_module.json").read_text(encoding="utf-8"))
    assert one["judge"] == mine.model_dump() and one["goldens"] == measure.agents_digest()
    assert one["roles"] == ["conformance", "tests", "scope", "scope", "judge"] and len(one["completions"]) == len(one["seconds"]) == 5
    stub = json.loads((where / "stub.json").read_text(encoding="utf-8"))
    assert stub["roles"] == ["checks", "conformance", "conformance", "tests", "scope", "judge"]
    assert "stub" in agents_open() and "drift_module" not in agents_open()
    # Every call a `measure` line with its role (the checks' with none), every read a `read` line; nothing written into ROOT, nothing left for the copies.
    entries, _ = ledger.read(tmp_path)
    measured_lines = [each for each in entries if each.kind == "measure"]
    assert len(measured_lines) == len(script)
    assert sorted({each.role or "checks" for each in measured_lines}) == ["checks", "conformance", "judge", "scope", "tests"]
    assert sum(1 for each in measured_lines if each.role == "judge") == 10  # the ten goldens with something gated
    assert sum(1 for each in entries if each.kind == "read") == 8  # the eight planted files read (workaround's limiter twice, once per criterion)
    assert not (tmp_path / ".samt").exists() and nothing_left_for_the_copies()
    # The result on stdout (after the question's prompt): the standing in words, then under --details the run against the bar and the diagnostics.
    out = flat(result.stdout.split(MEASURE_QUESTION, 1)[1])
    assert out.startswith(f"Result {measure.AGENTS_LABEL} cleared the bar on one complete run (your runs here), which can be luck;")
    assert f"the agents, run 1: precision 1.00 (12 of 12 admitted), recall 1.00 (12 of 12 planted); the bar (precision 0.9, recall 0.5): cleared; {len(script)} model calls, unpriced" in out
    assert "before the judge: conformance 5 of 5 on target, 5 planted found; scope 6 of 6 on target, 6 planted found; tests 1 of 1 on target, 1 planted found" in out
    assert "the judge kept 12 planted and 0 clean, dropped 0 planted and 0 clean; code dropped 0" in out
    assert measure.CHECKS_LABEL not in result.stdout and measure.OBSERVATIONS_LABEL not in result.stdout
    # A second run with the same replies: two complete runs clearing the bar is CLEARED, run 1 reused.
    client = ScriptedClient(*[item for name in AGENTS for item in agents_script(name)])
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "2"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    assert item(result.stderr, "Does").endswith(f"; up to {AGENTS_MOST} model calls, {len(AGENTS)} transcripts recorded here reused")
    assert running(result.stderr)[0].startswith(progress_line("agents", "run1", 1, len(AGENTS), AGENTS[0], 0.0, reused=True).split("today")[0])
    assert running(result.stderr)[0].endswith("(reused)")
    assert len(running(result.stderr)) == 2 * len(AGENTS)  # one line a golden a run, the rounds folded away
    pair, note = measure.load_pair(mine, mine)
    assert note is None and pair is not None and [run_.run for run_ in pair.runs] == ["run1", "run2"] and pair.standing == CLEARED
    assert pair.runs[0].reused == len(AGENTS) and pair.runs[0].calls == 0 and pair.runs[0].metrics == pair.runs[1].metrics
    assert samt.agents.pair_standing(mine, mine) == CLEARED
    assert f"{measure.AGENTS_LABEL} cleared the bar on every complete run (your runs here); this model may judge its own findings" in flat(result.stdout)
    # The typical figure is now this pair's own, from the transcripts reused.
    use_client(monkeypatch, ScriptedClient())
    shown = flat(runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "3", "--details"], input="n\n").stderr)
    assert f"(your {2 * len(AGENTS)} transcripts recorded here for this model)" in shown
    # Everything recorded: no call at all.
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "2"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert item(result.stderr, "Does").endswith(f"; no model call: {2 * len(AGENTS)} transcripts recorded here answer every run")
    assert [run_.calls for run_ in measure.load_pair(mine, mine)[0].runs] == [0, 0]
    assert len([each for each in ledger.read(tmp_path)[0] if each.kind == "measure"]) == 2 * len(script)


def test_a_noisy_or_failed_agents_run_is_a_measured_outcome_and_the_same_model_judge_below_the_bar_is_refused(tmp_path: Path, monkeypatch, tty, keyed, unshipped):
    from test_proposer import sample_project

    mine = measure.openrouter(MODEL)
    noise = {"conformance": [finding("unclear", "1.1", concern="two readings of the first line")]}
    script = [
        item
        for name in AGENTS
        for item in agents_script(
            name,
            noise=noise if name in ("clean_growth", "clean_tests") else None,
            fail="scope" if name == "vague" else None,
            judge_fails=name == "stub",
        )
    ]
    client = ScriptedClient(*script)
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    [run_] = measure.load_pair(mine, mine)[0].runs
    # Two findings on clean goldens count against precision; a failed scope
    # loses vague's planted unclear; a failed judge approves nothing on stub.
    assert (run_.admitted, run_.hits, run_.found, run_.noisy) == (12, 10, 10, ("clean_growth", "clean_tests"))
    assert sorted(run_.failed) == ["stub", "vague"]
    assert run_.failed["vague"].startswith("scope: ") and run_.failed["stub"].startswith("judge: ")
    assert run_.judge == Judged(planted_kept=10, clean_kept=2) and run_.calls == len(script)
    assert run_.before["conformance"] == RoleCounts(admitted=7, hits=5, found=5)
    assert not measure.clears(run_.metrics) and measure.pair_standing_of(mine, mine).word == BELOW
    out = flat(result.stdout)
    assert (
        f"{measure.AGENTS_LABEL} did not clear the bar (your runs here); samt agents judges with a model that cleared with these agents "
        "when one is measured and its key is here, else with this one, its findings shown to you only and never delivered"
    ) in out
    assert f"vague, the agents run 1: {run_.failed['vague']}" in out and f"stub, the agents run 1: {run_.failed['stub']}" in out
    assert f"stub: {run_.failed['stub']}" in flat("\n".join(running(result.stderr)))
    pair_ = measure.load_pair(mine, mine)[0]
    from samt.cli import measure_result

    detailed = flat(measure_result([measure.pair_summary(pair_)], calls=0, costs=[], reused=0, details=True).render())
    assert (
        "the agents, run 1: precision 0.83 (10 of 12 admitted), recall 0.83 (10 of 12 planted); noisy: clean_growth, clean_tests; "
        "the bar (precision 0.9, recall 0.5): not cleared; replies that failed: 2; "
    ) in detailed
    # `samt agents` now says, before the question, that this model judging
    # its own findings is shown to the person only, and in the result why:
    # below the bar (both places, decided 2026-10-24); it does not refuse
    # (decided 2026-10-18). Answered n: nothing spent.
    import samt.cli
    from samt.cli import JUDGE_OWN, JUDGE_OWN_AHEAD, JUDGE_STANDING
    from samt.trust import Consent

    root, _, _ = sample_project(tmp_path / "project")
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(agents_app, [str(root)], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert f"; judge the same model; {JUDGE_OWN_AHEAD} Sent:" in " ".join(result.stderr.split())
    assert ledger.read(root)[0] == []
    assert samt.cli.default_judge(root, Consent(), mine, samt.cli.judge_wire(root, Consent(), None, None, specialists=MODEL), specialists=MODEL)[1] == JUDGE_OWN.format(
        pair=f"{MODEL} on openrouter", standing=JUDGE_STANDING[BELOW], enable=""
    )


def test_another_judge_is_another_pair_with_its_own_transcripts(tmp_path: Path, monkeypatch, tty, keyed, unshipped):
    mine = measure.openrouter(MODEL)
    other = measure.openrouter("vendor/other-judge")
    client = ScriptedClient(*[item for name in AGENTS for item in agents_script(name)])
    use_client(monkeypatch, client)
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "agents", "--runs", "1", "--judge-model", "vendor/other-judge"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    assert measure.load_pair(mine, mine) == (None, None)
    pair, note = measure.load_pair(mine, other)
    assert note is None and pair is not None and pair.judge == other and pair.standing == ONCE
    assert samt.agents.pair_standing(mine, other) == ONCE and samt.agents.pair_standing(mine, mine) is None
    # The judge's calls went to its model; the specialists' to theirs.
    judged_calls = [call for call in client.calls if call["model"] == "vendor/other-judge"]
    assert len(judged_calls) == 10 and all(call["tools"][0]["function"]["name"] == samt.agents.JUDGE_TOOL for call in judged_calls)
    assert len([call for call in client.calls if call["model"] == MODEL]) == len(client.calls) - 10
    where = measure.pair_transcripts(mine, other) / "agents" / "run1"
    assert where.parent.parent.name == measure.pair_slug(mine, other) and len(list(where.glob("*.json"))) == len(AGENTS)
    one = json.loads((where / "vague.json").read_text(encoding="utf-8"))
    assert one["judge"] == other.model_dump() and one["model"] == MODEL and one["roles"][-1] == "judge"
    assert not (measure.transcripts(mine) / "agents").exists()
    entries, _ = ledger.read(tmp_path)
    assert all(each.model == "vendor/other-judge" for each in entries if each.kind == "measure" and each.role == "judge")
    assert item(result.stderr, "Model").endswith("; judge vendor/other-judge there")
    assert f"{measure.AGENTS_LABEL} cleared the bar on one complete run" in flat(result.stdout)


def test_a_digest_is_read_from_the_disk_only_when_a_file_there_moved(tmp_path: Path, monkeypatch):
    """Every standing read asks for the digest, and hashing the projects each
    time cost the suite a minute and every `samt` price line a fifth of a second.
    What it says must not change: the same bytes hashed from scratch, and any
    edit, of the same size too, is seen at once."""
    import hashlib
    import os
    import shutil

    copied = tmp_path / "goldens"
    shutil.copytree(GOLDENS, copied, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(measure, "GOLDENS", copied)

    def from_scratch() -> str:
        found = hashlib.sha256()
        for path in sorted(copied.rglob("*")):
            if not path.is_file() or path.relative_to(copied).parts[0] not in measure.MEASURED_ON:
                continue
            found.update(path.relative_to(copied).as_posix().encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
        return found.hexdigest()

    first = measure.digest()
    assert first == from_scratch()

    # Unchanged: asked again, not one file is read.
    reads: list[Path] = []
    original = Path.read_bytes

    def counted(self: Path) -> bytes:
        reads.append(self)
        return original(self)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "read_bytes", counted)
        assert measure.digest() == first
    assert reads == []

    # One byte, the same size: another digest, the right one.
    target = copied / "planted" / "FINAL_RESULT.md"
    raw = target.read_bytes()
    target.write_bytes(raw[:-1] + (b"\n" if raw[-1:] != b"\n" else b" "))
    stat = target.stat()
    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert measure.digest() == from_scratch() != first

    # A file added, and a cache added, which is no file of the set.
    changed = measure.digest()
    (copied / "planted" / "__pycache__").mkdir()
    (copied / "planted" / "__pycache__" / "x.pyc").write_bytes(b"cache")
    assert measure.digest() == changed
    (copied / "planted" / "new.md").write_text("new", encoding="utf-8")
    assert measure.digest() != changed

    # Another set of projects is another digest, on the same files.
    monkeypatch.setattr(measure, "MEASURED_ON", tuple(name for name in measure.MEASURED_ON if name != "planted"))
    assert measure.digest() == from_scratch()


def test_the_agents_digest_follows_the_same_rule(tmp_path: Path, monkeypatch):
    import shutil

    first = measure.agents_digest()
    assert measure.agents_digest() == first
    goldens = tmp_path / "goldens"
    baselines = tmp_path / "agent_baselines"
    shutil.copytree(measure.GOLDENS, goldens, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(measure.AGENT_BASELINES, baselines, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(measure, "GOLDENS", goldens)
    monkeypatch.setattr(measure, "AGENT_BASELINES", baselines)
    assert measure.agents_digest() == first  # the same bytes under another folder
    (baselines / measure.AGENTS[0] / "added.md").write_text("new", encoding="utf-8")
    assert measure.agents_digest() != first
