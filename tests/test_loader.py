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

from samt.loader import LoaderError, load, parse_final_result, parse_project_state

REPO_ROOT = Path(__file__).resolve().parents[1]


# --- this repo's FINAL_RESULT.md ---------------------------------------------


def test_load_returns_this_repo_five_phases():
    assert len(load(REPO_ROOT).phases) == 5


def test_load_returns_the_phase_titles_verbatim():
    titles = [phase.title for phase in load(REPO_ROOT).phases]
    assert titles == [
        "Phase 1 — Claim/evidence contracts and the two input files parse",
        "Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports",
        "Phase 3 — Full pipeline behind one CLI command, with --json",
        "Phase 4 — test_passes evidence: commands quoted from the goal run only under --run-tests",
        "Phase 5 — Samt as an MCP server: five read-only tools, verdicts from the verifier only",
    ]


def test_every_phase_has_at_least_one_criterion():
    assert all(phase.criteria for phase in load(REPO_ROOT).phases)


def test_a_wrapped_criterion_is_rejoined_into_one_string():
    # In the file this criterion spans two lines; it must come back as one.
    (criterion,) = load(REPO_ROOT).phases[0].criteria
    assert "tests/test_loader.py" in criterion
    assert "returns this file's 5 phases" in criterion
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


@pytest.mark.parametrize("heading", list(_HEADINGS))
def test_a_missing_section_is_an_error_naming_it(heading):
    text = _state().replace(f"## {heading}\n", "")
    with pytest.raises(LoaderError) as exc_info:
        parse_project_state(text)
    assert heading in str(exc_info.value)
    assert "PROJECT_STATE.md" in str(exc_info.value)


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
    assert len(load(str(REPO_ROOT)).phases) == 5


# --- the guardrail ------------------------------------------------------------


def test_importing_the_loader_pulls_in_no_llm_sdk():
    # The loader reads disk. If the SDK ever appears in its import graph, the
    # "pull, never push" boundary has been crossed somewhere upstream.
    for module in list(sys.modules):
        if module == "openai" or module.startswith("openai."):
            del sys.modules[module]
    import samt.loader  # noqa: F401

    assert "openai" not in sys.modules
