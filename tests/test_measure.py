"""The measure's own module: the shipped projects, the standing, and the file beside trust.json.

The arithmetic of `metrics` and `clears` is pinned in
`tests/golden/test_observed.py`, which imports it from here so that the test
and `samt measure` share one source. This file pins what is new with the
command: the shipped set and its digest, the standing keyed by a destination
rather than a model name, the shipped table consulted before the file, and
the file -- round-tripped, sealed with a fingerprint, bound to the digest of
the projects it was measured on, and read as "not measured" when any of
that is off. `tests/conftest.py` redirects `trust.config_dir`, so nothing
here touches the developer's own file.
"""

import json
from pathlib import Path

import pytest

from samt import measure, trust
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


def run(number: int, *, hits: int = 4, admitted: int = 4, found: int = 4, at: str = "2026-10-09T10:00:00Z") -> Run:
    return Run(at=at, run=f"run{number}", admitted=admitted, hits=hits, planted=4, found=found, calls=40, cost=0.5)


def entry(destination: Destination = OPENAI, *runs: Run, goldens: str | None = None) -> Entry:
    return Entry(destination=destination, goldens=measure.digest() if goldens is None else goldens, observe=tuple(runs))


# --- the shipped projects -------------------------------------------------------------------


def test_the_shipped_projects_are_inside_the_package_and_the_digest_follows_their_bytes(tmp_path: Path, monkeypatch):
    assert GOLDENS.parent.name == "samt" and GOLDENS.name == "goldens"
    assert "planted" in measure.goldens() and "moving" in measure.goldens()
    assert measure.EXCLUDED == {"moving"} and measure.EXCLUDED < set(measure.goldens())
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
    goal = copied / "planted" / "FINAL_RESULT.md"
    goal.write_bytes(goal.read_bytes() + b"\n- one more line\n")
    assert measure.digest() != before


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
    assert set(measure.MEASURED.values()) <= {CLEARED, BELOW, ONCE}
    assert all(each.provider == "openrouter" and each.base_url == measure.OPENROUTER_URL for each in measure.MEASURED)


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
    assert said(standing_of(OPENAI), OPENAI) == "gpt-5 on openai measured below the bar on your recorded runs"
    # Plain runs alone are a record, not a standing.
    measure.save(Entry(destination=LOCAL, goldens=measure.digest(), plain=(Plain(at="2026-10-09T10:00:00Z", run="run1", accused={"planted": ""}, calls=18),)))
    assert measure.load(LOCAL)[0].plain[0].matched and standing_of(LOCAL).word is None
    # Saving one destination keeps the other.
    assert measure.load(OPENAI)[0] is not None


def test_the_shipped_table_is_consulted_before_the_file():
    through_openrouter = openrouter("openai/gpt-4.1-mini")
    measure.save(entry(through_openrouter, run(1), run(2)))
    assert standing_of(through_openrouter) == Standing(BELOW, "shipped")
    assert said(standing_of(through_openrouter), through_openrouter) == "openai/gpt-4.1-mini on openrouter measured below the bar on its recorded runs"
    assert said(Standing(CLEARED, "shipped"), through_openrouter) == "openai/gpt-4.1-mini on openrouter cleared the bar on every recorded run"
    assert said(Standing(ONCE, "shipped"), through_openrouter).endswith("every recorded run cleared the bar, but one run can be luck")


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


def test_transcripts_live_beside_the_result_under_the_destinations_slug():
    where = measure.transcripts(OPENAI)
    assert where == trust.config_dir() / measure.DIRECTORY / "openai--gpt-5"
    assert measure.next_run(OPENAI) == "run1"
    (where / "run1").mkdir(parents=True)
    (where / "run2").mkdir()
    assert measure.next_run(OPENAI) == "run3"


def test_the_measure_imports_no_llm_sdk_and_nothing_that_reaches_a_model(isolated_env):
    import subprocess
    import sys

    code = (
        "import sys, samt.measure; "
        "print(sorted(name for name in sys.modules if name in ('openai', 'samt.proposer', 'samt.deep', 'samt.verifier', 'samt.cli')))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=isolated_env, check=True)
    assert out.stdout.strip() == "[]"
