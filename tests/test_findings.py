"""The store of `samt agents`' results (`findings.py`): sealed files outside
the repo, the goal version each finding carries, and what is said from
them. Scratch trees and the redirected config directory (conftest); no
model, no process."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from samt import baseline, findings, history, trust
from samt.findings import Result, Stored, current, stored
from samt.loader import load
from samt.models import Finding, Inputs, Phase, ProjectState
from samt.trust import Destination

HERE = Destination(provider="openrouter", model="openai/gpt-6-luna", base_url="https://openrouter.ai/api/v1")
OTHER = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
AT = datetime(2026, 10, 17, 10, 3, 22, tzinfo=timezone.utc)

GOAL = "# g\n\n- stays offline\n\n## Phase 1\n- the list is sorted\n- `app/x.py` defines `def f`\n\n## Phase 2\n- the README explains install\n"
STATE = "# s\n\n## Current phase\n1\n\n## Done\n- x\n\n## Structure notes\n-\n\n## Next step\n-\n\n## Protected rules\n-\n"


def write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_bytes(text.encode("utf-8"))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    write(root, "FINAL_RESULT.md", GOAL)
    write(root, "PROJECT_STATE.md", STATE)
    write(root, "app/x.py", "def f():\n    return [3, 1, 2]\n")
    return root


def drift(concern: str = "a") -> Finding:
    return Finding(kind="drift", role="scope", path="app/t.py", line="urllib.request.urlopen(URL)", concern=concern, principle=1, principle_text="stays offline")


def unclear(phase: int = 1, criterion: int = 1, line: str = "the list is sorted") -> Finding:
    return Finding(kind="unclear", role="conformance", phase=phase, criterion=criterion, line=line, concern="by what key?")


def result(inputs: Inputs, *found: Finding, at: datetime = AT, judge: Destination = HERE, **overrides) -> Result:
    given = dict(
        project="",
        at=findings.now_at(at),
        commit="a" * 40,
        specialists=HERE,
        judge=judge,
        complete=True,
        findings=tuple(stored(each, inputs) for each in found),
    )
    given.update(overrides)
    return Result(**given)


# --- versions ------------------------------------------------------------------------------


def test_a_keyed_findings_version_is_its_criterions_text_and_a_drifts_the_whole_goal(project: Path):
    inputs = load(project)
    assert findings.version_of(unclear(), inputs) == baseline.version("the list is sorted")
    assert findings.version_of(unclear(2, 1), inputs) == baseline.version("the README explains install")
    whole = findings.version_of(drift(), inputs)
    assert whole == findings.drift_version(inputs) and whole != baseline.version("the list is sorted")
    # A reworded principle makes a drift older and leaves a keyed finding current (corrected 2026-10-17).
    write(project, "FINAL_RESULT.md", GOAL.replace("- stays offline", "- stays offline, always"))
    reworded = load(project)
    assert findings.drift_version(reworded) != whole
    assert findings.version_of(unclear(), reworded) == baseline.version("the list is sorted")


def test_current_follows_the_text_so_a_renumbered_criterion_keeps_its_findings(project: Path):
    inputs = load(project)
    one = stored(unclear(), inputs)
    assert current(one, inputs) == ("1.1", None)
    # Renumbered: a line inserted above it. The finding follows the words.
    write(project, "FINAL_RESULT.md", GOAL.replace("## Phase 1\n", "## Phase 1\n- a new first line\n"))
    assert current(one, load(project)) == ("1.2", None)
    # Reworded: its number stands, its words do not.
    write(project, "FINAL_RESULT.md", GOAL.replace("- the list is sorted", "- the list is sorted by score"))
    assert current(one, load(project)) == (None, "on an older goal: 1.1 was reworded since this was raised")
    # Gone: the number is past the goal.
    write(project, "FINAL_RESULT.md", GOAL.replace("- the list is sorted\n", ""))
    assert current(stored(unclear(1, 2, "`app/x.py` defines `def f`"), inputs), load(project)) == ("1.1", None)
    assert current(one, load(project)) == (None, "on an older goal: 1.1 was reworded since this was raised")
    write(project, "FINAL_RESULT.md", "# g\n\n## Phase 1\n- only one\n")
    assert current(stored(unclear(2, 1, "the README explains install"), inputs), load(project)) == (None, "on an older goal: 2.1 is no longer in the goal")
    # A drift: the goal and the principles together.
    moved = stored(drift(), inputs)
    assert current(moved, inputs) == ("app/t.py", None)
    assert current(moved, load(project)) == (None, "on an older goal: the goal or its principles changed since this was raised")


def test_a_stored_finding_is_the_finding_plus_its_version_and_nothing_else(project: Path):
    inputs = load(project)
    one = stored(drift(), inputs)
    assert one.finding() == drift() and one.delivered == 0
    assert set(Stored.model_fields) == set(Finding.model_fields) | {"version", "delivered"}
    for extra in ("confidence", "score", "probability", "verdict", "met"):
        with pytest.raises(Exception):
            Stored.model_validate({**one.model_dump(), extra: 1})
        with pytest.raises(Exception):
            Result.model_validate({**result(inputs).model_dump(), extra: 1})


# --- the files -----------------------------------------------------------------------------


def test_a_result_round_trips_sealed_under_the_redirected_config_dir(project: Path):
    inputs = load(project)
    one = result(inputs, drift(), unclear(), project=trust.key(project))
    path = findings.write(project, one)
    assert path.parent == findings.directory(project) == trust.config_dir() / findings.DIRECTORY / baseline.slug(project)
    assert path.name == "20261017T100322Z.json" and path.with_suffix(".seal").exists()
    results, notes = findings.read(project)
    assert results == [one] and notes == []
    assert findings.latest(project) == one
    # A second result in the same second gets its own file; the newest is last.
    two = result(inputs, project=trust.key(project), complete=False, failed={"tests": "the reply was not a report"})
    findings.write(project, two)
    assert findings.latest(project) == two and len(findings.read(project)[0]) == 2
    assert findings.directory(project).parent.parent == trust.config_dir()
    assert not (project / ".samt").exists()  # nothing in the repo


def test_a_result_edited_by_hand_or_without_its_seal_or_another_projects_reads_as_none(project: Path, tmp_path: Path):
    inputs = load(project)
    path = findings.write(project, result(inputs, drift(), project=trust.key(project)))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["findings"][0]["concern"] = "edited"
    path.write_text(json.dumps(payload), encoding="utf-8")
    results, notes = findings.read(project)
    assert results == [] and notes == [f"{path} is not a result samt can confirm it wrote; skipped"]
    path.with_suffix(".seal").unlink()
    assert findings.read(project) == ([], [f"{path} is not a result samt can confirm it wrote; skipped"])
    # Another project's result, moved here with its seal: the seal is over the project's key.
    other = tmp_path / "other"
    write(other, "FINAL_RESULT.md", GOAL)
    write(other, "PROJECT_STATE.md", STATE)
    theirs = findings.write(other, result(inputs, project=trust.key(other)))
    path.unlink()
    (findings.directory(project) / theirs.name).write_bytes(theirs.read_bytes())
    (findings.directory(project) / theirs.with_suffix(".seal").name).write_bytes(theirs.with_suffix(".seal").read_bytes())
    results, notes = findings.read(project)
    assert results == [] and len(notes) == 1 and "not a result samt can confirm it wrote" in notes[0]
    assert findings.latest(project) is None and findings.read(tmp_path / "nowhere") == ([], [])


def test_the_store_is_pruned_to_the_windows_keep(project: Path):
    inputs = load(project)
    assert findings.KEEP == history.KEEP
    for second in range(5):
        findings.write(project, result(inputs, at=AT.replace(second=second), project=trust.key(project)), keep=3)
    names = sorted(p.name for p in findings.directory(project).iterdir())
    assert names == ["20261017T100302Z.json", "20261017T100302Z.seal", "20261017T100303Z.json", "20261017T100303Z.seal", "20261017T100304Z.json", "20261017T100304Z.seal"]


# --- what is said --------------------------------------------------------------------------


def test_the_lines_attribute_and_say_when_a_finding_is_on_an_older_goal(project: Path):
    inputs = load(project)
    one = result(inputs, drift("events leave the machine"), unclear(), project=trust.key(project))
    lines = findings.window_lines(one, inputs)
    # The concern on a line of its own beneath who raised what (item 8 of
    # the plan): the window's lines.
    assert lines == [
        "agents' findings, 2026-10-17 10:03 (complete; 2 kept; the agents' opinions, nothing above depends on them)",
        'scope raised drift on app/t.py against the goal\'s principle 1 ("stays offline")',
        "    events leave the machine",
        "    -- app/t.py: |urllib.request.urlopen(URL)",
        "conformance raised unclear on 1.1",
        "    by what key?",
        "    -- the criterion: |the list is sorted",
    ]
    # The writer's picture keeps its words byte for byte (`finding_lines`).
    assert findings.finding_lines(one.findings[0], inputs) == [
        'scope raised drift on app/t.py against the goal\'s principle 1 ("stays offline") events leave the machine',
        "    -- app/t.py: |urllib.request.urlopen(URL)",
    ]
    write(project, "FINAL_RESULT.md", GOAL.replace("- the list is sorted", "- the list is sorted by score"))
    later = load(project)
    for lines_of in (findings.finding_lines, findings.shown_lines):
        said = lines_of(one.findings[1], later)
        assert said[-1] == "    (on an older goal: 1.1 was reworded since this was raised)"
        assert lines_of(one.findings[0], later)[-1] == "    (on an older goal: the goal or its principles changed since this was raised)"
    assert not any(word in "\n".join(lines) for word in ("VERIFIED", "UNVERIFIED", "CONTRADICTED"))


def test_the_history_section_is_one_line_per_run_and_the_json_key_sits_beside_the_entries(project: Path):
    inputs = load(project)
    runs = [
        result(inputs, drift(), project=trust.key(project)),
        result(inputs, at=AT.replace(minute=30), project=trust.key(project), judge=OTHER, complete=False, failed={"tests": "no report"}),
        result(inputs, at=AT.replace(minute=40), project=trust.key(project), complete=False, judge_failed="prose", unchecked=4, commit=None),
    ]
    assert findings.history_lines(runs) == [
        "",
        "agents' findings (3 runs; opinions, never a verdict):",
        "  2026-10-17 10:03, aaaaaaa  openai/gpt-6-luna on openrouter; judge the same  complete; 1 kept",
        "  2026-10-17 10:30, aaaaaaa  openai/gpt-6-luna on openrouter; judge gpt-5 on openai  incomplete: the tests agent failed; 0 kept",
        "  2026-10-17 10:40  openai/gpt-6-luna on openrouter; judge the same  the judge failed, 4 unchecked; 0 kept",
    ]
    assert findings.history_lines([]) == []
    document = findings.history_json(runs)
    assert [each["complete"] for each in document] == [True, False, False]
    assert document[0]["kept"] == [{"kind": "drift", "role": "scope", "criterion": None, "path": "app/t.py", "concern": "a", "version": findings.drift_version(inputs)}]
    assert document[2]["judge_failed"] == "prose" and document[2]["unchecked"] == 4
    assert "line" not in document[0]["kept"][0]  # the triple and the words; never file text in the summary


def test_findings_imports_nothing_that_calls_a_model_or_judges():
    import sys

    source = (Path(findings.__file__)).read_text(encoding="utf-8")
    for word in ("samt.proposer", "samt.agents", "samt.verifier", "samt.report", "samt.history", "openai", "subprocess"):
        assert word not in source, word
    assert "samt.findings" in sys.modules


# --- delivery to the coding agent (step 4b) --------------------------------------------------


def test_each_finding_is_delivered_once_and_the_caps_are_the_gates():
    from samt import deep, reads

    assert findings.ROUNDS == 1
    assert findings.CONCERN_CHARS == deep.CONCERN_CHARS and findings.LINE_CHARS == reads.LINE_CHARS


def test_sanitized_keeps_printable_text_in_any_script_breaks_fences_and_caps():
    assert findings.sanitized("a\x1bb‮c​d\te\n f", 100) == "abcde f"
    assert findings.sanitized("x ``` y ``` z", 100) == "x ''' y ''' z"
    assert findings.sanitized("  é ع 字 ", 100) == "é ع 字"
    assert findings.sanitized("a" * 50, 10) == "a" * 7 + "..."
    assert findings.sanitized(42, 10) == "42"


def test_deliverable_chooses_current_undelivered_findings_of_a_complete_cleared_run_only(project: Path):
    inputs = load(project)
    one = result(inputs, drift(), unclear(), project=trust.key(project))
    assert findings.deliverable(one, inputs, cleared=False) == []
    assert findings.deliverable(one.model_copy(update={"complete": False}), inputs, cleared=True) == []
    assert findings.deliverable(one.model_copy(update={"complete": False, "judge_failed": "prose"}), inputs, cleared=True) == []
    chosen = findings.deliverable(one, inputs, cleared=True)
    assert [(index, where) for index, _, where in chosen] == [(0, "app/t.py"), (1, "1.1")]
    assert [found for _, found, _ in chosen] == list(one.findings)
    # Delivered `ROUNDS` times: left out.
    once = one.model_copy(update={"findings": (one.findings[0].model_copy(update={"delivered": findings.ROUNDS}), one.findings[1])})
    assert [index for index, _, _ in findings.deliverable(once, inputs, cleared=True)] == [1]
    # The goal moved: the drift's whole-goal version is older, so it stays; the renumbered criterion's finding follows its text.
    write(project, "FINAL_RESULT.md", GOAL.replace("- the list is sorted\n", "- `app/y.py` exists\n- the list is sorted\n"))
    later = load(project)
    assert [(index, where) for index, _, where in findings.deliverable(one, later, cleared=True)] == [(1, "1.2")]
    # Reworded: gone.
    write(project, "FINAL_RESULT.md", GOAL.replace("- the list is sorted", "- the list is sorted by score"))
    assert findings.deliverable(one, load(project), cleared=True) == []


def test_the_delivery_reason_says_check_this_attributes_every_finding_and_quotes_behind_a_gutter(project: Path):
    inputs = load(project)
    both = result(inputs, drift("events leave the machine"), unclear(), project=trust.key(project))
    reason = findings.delivery_reason(both, findings.deliverable(both, inputs, cleared=True))
    assert reason == (
        "Samt's agents (models, not checks; `samt agents`, 2026-10-17 10:03Z) raised 2 things to look at; "
        "nothing Samt reports depends on them. Check each and decide:\n"
        '[1] app/t.py against the goal\'s principle 1 ("stays offline") (drift, raised by the scope agent, kept by the judge): events leave the machine\n'
        "    -- app/t.py: |urllib.request.urlopen(URL)\n"
        "[2] 1.1 (unclear, raised by the conformance agent, kept by the judge): by what key?\n"
        "    -- the criterion: |the list is sorted"
    )
    one = result(inputs, unclear(), project=trust.key(project))
    assert "raised 1 thing to look at" in findings.delivery_reason(one, findings.deliverable(one, inputs, cleared=True))
    untouched = Finding(kind="untouched", role="scope", phase=2, criterion=1, concern="no file the record attributes to 2.1 changed")
    keyed = Finding(kind="cannot-fail", role="tests", phase=1, criterion=2, path="tests/test_x.py", line="assert True", concern="asserts on nothing f returns")
    more = result(inputs, untouched, keyed, project=trust.key(project))
    assert findings.delivery_reason(more, findings.deliverable(more, inputs, cleared=True)).splitlines()[1:] == [
        "[1] 2.1 (untouched, raised by the scope agent, kept by the judge): no file the record attributes to 2.1 changed",
        "[2] 1.2, tests/test_x.py (cannot-fail, raised by the tests agent, kept by the judge): asserts on nothing f returns",
        "    -- tests/test_x.py: |assert True",
    ]
    for word in ("VERIFIED", "UNVERIFIED", "CONTRADICTED", "```", "must"):
        assert word not in reason


def test_mark_delivered_rewrites_the_result_in_its_own_file_sealed_and_newest_skips_a_hand_edited_one(project: Path):
    inputs = load(project)
    path = findings.write(project, result(inputs, drift(), unclear(), project=trust.key(project)))
    newest = findings.newest(project)
    assert newest is not None and newest[0] == path
    updated = findings.mark_delivered(project, path, newest[1], [1])
    assert [each.delivered for each in updated.findings] == [0, 1]
    assert findings.newest(project) == (path, updated) and findings.read(project) == ([updated], [])
    assert sorted(each.name for each in path.parent.iterdir()) == [path.name, path.with_suffix(".seal").name]
    again = findings.mark_delivered(project, path, updated, [0, 1])
    assert [each.delivered for each in again.findings] == [1, 2] and findings.latest(project) == again
    # A newer result edited by hand is not a result: the one before it is the newest.
    two = findings.write(project, result(inputs, drift(), at=AT.replace(minute=5), project=trust.key(project)))
    payload = json.loads(two.read_text(encoding="utf-8"))
    payload["findings"][0]["concern"] = "edited"
    two.write_text(json.dumps(payload), encoding="utf-8")
    assert findings.newest(project) == (path, again)
    assert findings.newest(project.parent / "nowhere") is None
