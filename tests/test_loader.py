"""The loader's contract, tested from two directions.

Against this repo's own files: FINAL_RESULT.md is semi-static and Phase 1's
criterion pins it, so its phases are asserted exactly. PROJECT_STATE.md changes
with every commit, so only its *structure* is asserted — pinning its wording
would make the suite fail on honest edits.

Against inline strings: the parser's edge cases, where exact assertions are safe.
"""

import re
import sys
from pathlib import Path

import pytest

from samt.loader import (
    DERIVED_BEGIN,
    DERIVED_END,
    REPORT_BEGIN,
    REPORT_END,
    LoaderError,
    load,
    parse_final_result,
    parse_principles,
    parse_project_state,
    strip_derived,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


# --- this repo's FINAL_RESULT.md ---------------------------------------------


def test_load_returns_this_repo_twenty_phases():
    assert len(load(REPO_ROOT).phases) == 22


def test_load_returns_the_phase_titles_verbatim():
    titles = [phase.title for phase in load(REPO_ROOT).phases]
    assert titles == [
        "Phase 1 — Claim/evidence contracts and the two input files parse",
        "Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports",
        "Phase 3 — Full pipeline behind one CLI command, with --json",
        "Phase 4 — test_passes evidence: commands quoted from the goal run only under --run-tests",
        "Phase 5 — Samt as an MCP server: five read-only tools, verdicts from the verifier only",
        "Phase 6 — samt sync: the disk half of PROJECT_STATE.md derived by code, written only on --write",
        "Phase 7 — samt hooks: commit and stop-turn gates that warn or block, and never write the state",
        "Phase 8 — samt watch: the report kept current on one screen, every verdict the verifier's",
        "Phase 9 — samt init: both input files scaffolded for an existing project, never a Done line",
        "Phase 10 — samt history: every full report appended under .samt/, read back by code alone",
        "Phase 11 — samt doctor: can Samt run here, answered once before a run; writes nothing, judges nothing",
        "Phase 12 — samt setup: consent recorded once, outside the repo; every automatic action reads it",
        "Phase 13 — A single failed run is never an accusation: a failed command runs once more",
        "Phase 14 — The goal assistant: samt init drafts FINAL_RESULT.md from the user's words, never from the disk",
        "Phase 15 — Guards, the terminal rule, and consent that only lowers off a terminal",
        "Phase 16 — A run over a moving tree never accuses",
        "Phase 17 — History notices: what changed since a criterion was last met, said beside the report and never in it",
        "Phase 18 — Load-bearing probes: a passing test that does not depend on its subject is UNVERIFIED, never CONTRADICTED",
        "Phase 19 — Sealed tests: a check the agent never sees, kept outside the repo, that can contradict a Done line",
        "Phase 20 — An agent that goes looking: a copied sealed test is said, and a trust entry edited by hand is Manual",
        "Phase 21 — One investigator: an agent that may read before it proposes, and still decides nothing",
        "Phase 22 — Observations: the investigator's opinions, cited, capped, apart from every verdict",
    ]


def test_every_phase_has_at_least_one_criterion():
    assert all(phase.criteria for phase in load(REPO_ROOT).phases)


def test_a_wrapped_criterion_is_rejoined_into_one_string():
    # In the file this criterion spans two lines; it must come back as one.
    criterion = load(REPO_ROOT).phases[0].criteria[0]
    assert "tests/test_loader.py" in criterion
    assert "returns all of this file's phases" in criterion
    assert "\n" not in criterion


# --- this repo's PROJECT_STATE.md (structure only) ---------------------------


def test_all_five_state_sections_are_populated():
    state = load(REPO_ROOT).state
    assert state.done
    assert state.current_phase
    assert state.structure_notes
    assert state.next_step
    assert state.protected_rules


def test_current_phase_names_a_phase():
    # Structure, not wording: the phase number advances with every phase we
    # finish, and an honest PROJECT_STATE.md edit must not fail the suite.
    assert re.search(r"Phase \d", load(REPO_ROOT).state.current_phase)


def test_done_items_are_separate_strings():
    done = load(REPO_ROOT).state.done
    assert len(done) > 1
    assert all(isinstance(item, str) and item for item in done)


# --- the bullet rule ----------------------------------------------------------

_TWO_PHASES = """# Goal

## Phase 1 — first
- criterion one wraps
  onto a second line

## Phase 2 — second
- criterion two
- criterion three
"""


def test_indented_line_continues_the_item():
    phases = parse_final_result(_TWO_PHASES)
    assert phases[0].criteria == ["criterion one wraps onto a second line"]


def test_headings_and_items_are_kept_in_document_order():
    phases = parse_final_result(_TWO_PHASES)
    assert [p.title for p in phases] == ["Phase 1 — first", "Phase 2 — second"]
    assert phases[1].criteria == ["criterion two", "criterion three"]


def test_a_blank_line_ends_the_item():
    text = "## Phase 1\n- an item\n\n  stray indented prose\n"
    (phase,) = parse_final_result(text)
    assert phase.criteria == ["an item"]


def test_an_unindented_line_does_not_extend_the_last_item():
    # The "Still missing from Core:" shape in this repo's PROJECT_STATE.md.
    text = _state(done="- first item\n- second item\nStill missing: everything else\n")
    assert parse_project_state(text).done == ["first item", "second item"]


def test_crlf_parses_the_same_as_lf():
    lf = parse_final_result(_TWO_PHASES)
    crlf = parse_final_result(_TWO_PHASES.replace("\n", "\r\n"))
    assert crlf == lf


def test_text_before_the_first_heading_is_ignored():
    text = "# Goal\n\nSome preamble.\n\n## Phase 1\n- a criterion\n"
    (phase,) = parse_final_result(text)
    assert phase.title == "Phase 1"


# --- the principles: the preamble's bullets ------------------------------------


def test_the_preambles_bullets_are_the_principles_and_everything_else_there_is_dropped():
    text = (
        "# FINAL_RESULT -- shop\n\n"
        "Some prose about the project.\n"
        "- The tool works offline: nothing it does leaves this machine\n"
        "- One JSON file holds every bookmark;\n  no database\n"
        "- TODO a principle not written yet\n\n"
        "<!-- a comment the loader drops\n- not a principle: inside the comment -->\n"
        "<!-- - not one either -->\n"
        "## Phase 1\n- a criterion\n- not a principle: a criterion\n"
    )
    assert parse_principles(text) == [
        "The tool works offline: nothing it does leaves this machine",
        "One JSON file holds every bookmark; no database",
    ]
    # The phases are exactly what they were: a principle is never a criterion.
    (phase,) = parse_final_result(text)
    assert phase.criteria == ["a criterion", "not a principle: a criterion"]


def test_a_goal_file_whose_preamble_is_its_title_has_no_principles():
    assert parse_principles("# Goal\n\nSome preamble.\n\n## Phase 1\n- a criterion\n") == []
    assert parse_principles("## Phase 1\n- a criterion\n") == []
    assert load(REPO_ROOT).principles == []


def test_load_carries_the_principles_beside_the_phases(tmp_path: Path):
    (tmp_path / "FINAL_RESULT.md").write_text("# g\n\n- stays offline\n\n## Phase 1\n- a criterion\n", encoding="utf-8")
    (tmp_path / "PROJECT_STATE.md").write_text(_state(), encoding="utf-8")
    inputs = load(tmp_path)
    assert inputs.principles == ["stays offline"] and [p.criteria for p in inputs.phases] == [["a criterion"]]


# --- PROJECT_STATE.md sections ------------------------------------------------

_HEADINGS = {
    "Current phase": "current_phase",
    "Done": "done",
    "Structure notes": "structure_notes",
    "Next step": "next_step",
    "Protected rules": "protected_rules",
}


def _state(**overrides) -> str:
    """A minimal, valid PROJECT_STATE.md, with sections overridable per test."""
    sections = {
        "current_phase": "Phase 1 — in progress",
        "done": "- something\n",
        "structure_notes": "src-layout",
        "next_step": "write the loader",
        "protected_rules": "see CLAUDE.md",
    }
    sections.update(overrides)
    headings = {field: heading for heading, field in _HEADINGS.items()}
    return "# PROJECT_STATE\n\n" + "\n\n".join(
        f"## {headings[field]}\n{body}" for field, body in sections.items()
    )


def test_only_done_is_a_list_the_rest_is_free_text():
    state = parse_project_state(_state())
    assert state.done == ["something"]
    assert state.next_step == "write the loader"


def test_section_headings_match_case_insensitively():
    state = parse_project_state(_state().replace("## Next step", "## NEXT STEP"))
    assert state.next_step == "write the loader"


def test_an_unknown_section_is_ignored():
    state = parse_project_state(_state() + "\n\n## Scratch\nnotes to self\n")
    assert state.next_step == "write the loader"


@pytest.mark.parametrize("spell", [str.lower, str.upper, str.title, str.swapcase])
def test_every_section_heading_matches_in_any_case(spell):
    text = _state()
    for heading in _HEADINGS:
        text = text.replace(f"## {heading}\n", f"## {spell(heading)}\n")
    state = parse_project_state(text)
    assert state.done == ["something"] and state.next_step == "write the loader"
    assert state.protected_rules == "see CLAUDE.md"


@pytest.mark.parametrize("heading", list(_HEADINGS))
def test_a_missing_section_is_an_error_naming_it(heading):
    text = _state().replace(f"## {heading}\n", "")
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(text)
    message = str(exc_info.value)
    assert message.startswith(f"PROJECT_STATE.md is missing the '## {heading}' section.")


EXPECTS = (
    "It needs these five headings, in any letter case: '## Current phase', '## Done', "
    "'## Structure notes', '## Next step', '## Protected rules'."
)


def test_the_error_lists_all_five_headings_and_names_the_one_it_could_not_place():
    # A heading in another language, or a typo, is not one of the five: the
    # error names it beside the five Samt reads, so the fix is in front of the
    # person who reads it.
    text = _state().replace("## Done\n", "## Fait\n")
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(text)
    assert str(exc_info.value) == (
        f"PROJECT_STATE.md is missing the '## Done' section. {EXPECTS} "
        "Found a heading that is none of them: '## Fait'."
    )


def test_every_missing_section_is_named_in_one_error():
    text = _state()
    for heading, arabic in (("Done", "المنجز"), ("Next step", "الخطوة التالية")):
        text = text.replace(f"## {heading}\n", f"## {arabic}\n")
    text += "\n\n## Scratch\nnotes to self\n"
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(text)
    assert str(exc_info.value) == (
        f"PROJECT_STATE.md is missing the '## Done' and '## Next step' sections. {EXPECTS} "
        "Found headings that are none of them: '## المنجز', '## الخطوة التالية', '## Scratch'."
    )


def test_a_missing_section_with_no_stray_heading_says_only_what_is_missing():
    text = _state().replace("## Protected rules\n", "")
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(text)
    assert str(exc_info.value) == f"PROJECT_STATE.md is missing the '## Protected rules' section. {EXPECTS}"


def test_a_goal_written_in_arabic_parses_like_any_other():
    # The goal's grammar is `## ` and `- `, in any script; a phase is
    # numbered by its order, never by its title.
    phases = parse_final_result(
        "# الهدف\n\n"
        "## المرحلة الأولى -- السلة\n"
        "- `متجر/سلة.py` يعرّف `class سلة`: تُضاف المنتجات\n"
        "  إلى السلة\n"
        "- guard: `متجر/سلة.py` يعرّف `def أضف`\n\n"
        "## المرحلة الثانية -- الإيصال\n"
        "- `pytest tests/test_receipt.py` ينجح\n"
    )
    assert [phase.title for phase in phases] == ["المرحلة الأولى -- السلة", "المرحلة الثانية -- الإيصال"]
    assert phases[0].criteria == [
        "`متجر/سلة.py` يعرّف `class سلة`: تُضاف المنتجات إلى السلة",
        "guard: `متجر/سلة.py` يعرّف `def أضف`",
    ]


# --- broken goal files --------------------------------------------------------


def test_a_phase_without_criteria_is_an_error_naming_the_phase():
    with pytest.raises(LoaderError) as exc_info:
        parse_final_result("## Phase 1 — no criteria here\nJust prose.\n")
    message = str(exc_info.value)
    assert "Phase 1 — no criteria here" in message
    assert "FINAL_RESULT.md" in message


def test_a_goal_file_with_no_phases_is_an_error():
    with pytest.raises(LoaderError) as exc_info:
        parse_final_result("# Goal\n\nI will figure it out as I go.\n")
    assert "no phases" in str(exc_info.value)


# --- missing and empty files --------------------------------------------------


def test_missing_final_result_is_an_error_naming_the_file(tmp_path):
    with pytest.raises(LoaderError) as exc_info:
        load(tmp_path)
    assert "FINAL_RESULT.md" in str(exc_info.value)


def test_missing_project_state_is_an_error_naming_the_file(tmp_path):
    (tmp_path / "FINAL_RESULT.md").write_text(_TWO_PHASES, encoding="utf-8")
    with pytest.raises(LoaderError) as exc_info:
        load(tmp_path)
    assert "PROJECT_STATE.md" in str(exc_info.value)


def test_an_empty_input_file_is_an_error(tmp_path):
    (tmp_path / "FINAL_RESULT.md").write_text("   \n", encoding="utf-8")
    with pytest.raises(LoaderError) as exc_info:
        load(tmp_path)
    assert "empty" in str(exc_info.value)


def test_a_byte_order_mark_does_not_hide_the_first_heading(tmp_path):
    (tmp_path / "FINAL_RESULT.md").write_text(_TWO_PHASES, encoding="utf-8-sig")
    (tmp_path / "PROJECT_STATE.md").write_text(_state(), encoding="utf-8")
    assert len(load(tmp_path).phases) == 2


def test_load_accepts_a_string_path():
    assert len(load(str(REPO_ROOT)).phases) == 22


# --- the derived block --------------------------------------------------------
#
# What `samt sync` writes is stripped before the grammar runs. These pin the
# one property the whole feature rests on: nothing inside the fences can
# become a Done item, so the list CONTRADICTED joins against is the human's.

_BLOCK = (
    f"{DERIVED_BEGIN} 2026-08-30 -->\n"
    "## Derived from the disk\n"
    "- src/app/report.py -- listed here as an observation\n"
    "- 12 files in 3 directories\n"
    f"{DERIVED_END}\n"
)


def test_a_bullet_inside_the_derived_block_is_not_a_done_item():
    state = parse_project_state(_state(done="- something\n" + _BLOCK))
    assert state.done == ["something"]


def test_the_block_inside_another_section_leaves_that_sections_text_intact():
    state = parse_project_state(_state(structure_notes="src-layout\n" + _BLOCK + "flat tests/"))
    assert state.structure_notes == "src-layout\nflat tests/"


def test_the_blocks_own_heading_does_not_start_a_section():
    block = _BLOCK.replace("## Derived from the disk", "## Done\n- planted inside the block")
    state = parse_project_state(_state(done="- real\n") + "\n" + block)
    assert state.done == ["real"]


def test_a_required_heading_inside_the_block_does_not_count():
    text = _state(next_step="").replace("## Next step\n", "")
    with pytest.raises(LoaderError, match="missing the '## Next step'"):
        parse_project_state(text + "\n" + _BLOCK.replace("## Derived from the disk", "## Next step"))


def test_strip_derived_returns_everything_else_in_order():
    assert strip_derived("a\n" + _BLOCK + "b\n" + _BLOCK + "c") == "a\nb\nc"


# The retired report block an older `samt sync --report` wrote: the last run's
# phase pointer. Its fences stay in the loader forever, so a state file from
# before the retirement is stripped the same way — a stored pointer must never
# become a claim. `samt sync --write` removes such a block (tests/test_sync.py).
_REPORT_BLOCK = (
    f"{REPORT_BEGIN} 2026-08-30 -->\n"
    "## Derived from the last run\n"
    "- heading toward: phase 2 of 3 -- Storage layer\n"
    "- first unmet: 2.2 src/inventory/export.py defines def to_csv\n"
    f"{REPORT_END}\n"
)


def test_a_bullet_inside_a_retired_report_block_is_not_a_done_item():
    state = parse_project_state(_state(done="- something\n" + _REPORT_BLOCK))
    assert state.done == ["something"]


def test_the_report_blocks_own_heading_does_not_start_a_section():
    block = _REPORT_BLOCK.replace(
        "## Derived from the last run", "## Done\n- planted inside the block"
    )
    state = parse_project_state(_state(done="- real\n") + "\n" + block)
    assert state.done == ["real"]


def test_strip_removes_derived_and_retired_report_blocks_in_any_order():
    assert strip_derived("a\n" + _REPORT_BLOCK + "b\n" + _BLOCK + "c") == "a\nb\nc"
    assert strip_derived("a\n" + _BLOCK + _REPORT_BLOCK + "b") == "a\nb"


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (f"{DERIVED_BEGIN} -->\n- x\n", "no end"),
        (f"{DERIVED_END}\n", "no begin"),
        (f"{DERIVED_BEGIN} -->\n{DERIVED_BEGIN} -->\n{DERIVED_END}\n", "second begin"),
        (f"{REPORT_BEGIN} -->\n", "no end"),
        (f"{REPORT_END}\n", "no begin"),
        (f"{DERIVED_BEGIN} -->\n{REPORT_BEGIN} -->\n{DERIVED_END}\n{REPORT_END}\n", "second begin"),
        (f"{DERIVED_BEGIN} -->\n{REPORT_END}\n", "wrong kind"),
    ],
    ids=[
        "begin-only",
        "end-only",
        "nested-begin",
        "report-begin-only",
        "report-end-only",
        "report-begin-inside-derived",
        "wrong-kind-end",
    ],
)
def test_unpaired_fences_are_an_error_not_a_guess(text: str, problem: str):
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(_state() + "\n" + text)
    assert problem in str(exc_info.value)
    assert "PROJECT_STATE.md" in str(exc_info.value)


# --- the guardrail ------------------------------------------------------------


def test_importing_the_loader_pulls_in_no_llm_sdk():
    # The loader reads disk. If the SDK ever appears in its import graph, the
    # "pull, never push" boundary has been crossed somewhere upstream.
    for module in list(sys.modules):
        if module == "openai" or module.startswith("openai."):
            del sys.modules[module]
    import samt.loader  # noqa: F401

    assert "openai" not in sys.modules


# --- L3 of the security review of 2026-11-25: an input file that links out is not read

STATE_TEXT = "## Current phase\nPhase 1\n\n## Done\n\n## Structure notes\n\n## Next step\n\n## Protected rules\n"


def _file_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        if sys.platform != "win32":
            raise  # on POSIX an unprivileged symlink always works
        pytest.skip("Windows: creating symlinks needs a privilege this account lacks")


def test_an_input_file_linked_outside_the_project_is_not_read(tmp_path: Path):
    from samt.loader import LoaderError, load

    elsewhere = tmp_path / "home" / "notes.md"
    elsewhere.parent.mkdir()
    elsewhere.write_text("# Goal\n\n## Phase 1 -- Mine\n- `SECRET_OUTSIDE_THE_PROJECT` exists\n", encoding="utf-8")
    root = tmp_path / "cloned"
    root.mkdir()
    (root / "PROJECT_STATE.md").write_text(STATE_TEXT, encoding="utf-8")
    _file_link(root / "FINAL_RESULT.md", elsewhere)
    with pytest.raises(LoaderError, match="is a link to .*, outside the project; Samt reads only the project's own files") as raised:
        load(root)
    assert "SECRET" not in str(raised.value)
    # A link to a file inside the project is the project's own.
    (root / "docs").mkdir()
    (root / "docs" / "goal.md").write_text(elsewhere.read_text(encoding="utf-8"), encoding="utf-8")
    (root / "FINAL_RESULT.md").unlink()
    _file_link(root / "FINAL_RESULT.md", root / "docs" / "goal.md")
    assert load(root).phases[0].title == "Phase 1 -- Mine"


def test_sync_neither_reads_nor_writes_a_state_file_linked_outside(tmp_path: Path):
    from typer.testing import CliRunner

    from samt.cli import sync_app

    elsewhere = tmp_path / "home" / "journal.md"
    elsewhere.parent.mkdir()
    elsewhere.write_text(STATE_TEXT, encoding="utf-8")
    root = tmp_path / "cloned"
    root.mkdir()
    (root / "FINAL_RESULT.md").write_text("# Goal\n\n## Phase 1 -- A\n- `a.py` exists\n", encoding="utf-8")
    _file_link(root / "PROJECT_STATE.md", elsewhere)
    result = CliRunner().invoke(sync_app, [str(root), "--write"])
    assert result.exit_code != 0 and "outside the project" in result.stderr
    assert elsewhere.read_text(encoding="utf-8") == STATE_TEXT


def test_the_rule_on_every_system_whether_or_not_links_can_be_made(tmp_path: Path, monkeypatch):
    # Windows here lacks the privilege to make a link; the rule is the same.
    from samt.loader import outside

    root = tmp_path / "cloned"
    root.mkdir()
    linked = root / "FINAL_RESULT.md"
    targets = {"out": tmp_path / "home" / "notes.md", "in": root / "docs" / "goal.md"}
    real_resolve = Path.resolve
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == linked)
    for where, target in targets.items():
        monkeypatch.setattr(Path, "resolve", lambda self, strict=False, target=target: target if self == linked else real_resolve(self))
        why = outside(linked)
        assert (why is not None) is (where == "out"), (where, why)
    assert outside(root / "PROJECT_STATE.md") is None
