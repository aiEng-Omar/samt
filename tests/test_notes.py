"""The note for the user's coding agent (`notes.py`): what it says, where it
may go, and what a write touches.

Four things are pinned here. What the note says and does not say: it names
the two files, says a Done line names the files it touched and that Samt
checks every one against the disk, and carries no verdict word and no hint
about how a check is made. Where it goes: one marked block appended to a file
the user already has (CLAUDE.md, AGENTS.md, GEMINI.md), never a fourth name.
What a second run does: Samt's own block is updated in place, a block the
user edited by hand is reported and left, and every line outside the block is
kept byte for byte. And what the module is not: no model, no key, no import
of anything that reaches one.
"""

import hashlib
import sys
from pathlib import Path

import pytest

from samt.loader import FINAL_RESULT, PROJECT_STATE
from samt.models import Verdict
from samt.notes import (
    BEGIN,
    DEFAULT,
    END,
    NAMES,
    NOTE,
    Note,
    NotesError,
    block,
    digest,
    inspect,
    install,
    installed,
    plan,
)
from test_sync import listing

VERDICT_WORDS = tuple(verdict.value for verdict in Verdict)


def put(root: Path, name: str, data: bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# --- what the note says ---------------------------------------------------------------------


def test_the_note_names_both_files_and_what_a_done_line_is():
    text = "\n".join(NOTE)
    assert FINAL_RESULT in text and PROJECT_STATE in text
    assert "## Done" in text
    # Every Done line names the file it touched, and Samt checks every one
    # against the disk: the two sentences the audit found missing.
    assert "naming the files you touched" in text
    assert "checks every Done line against the disk" in text
    assert "never counts" in text  # a count belongs to the derived block


def test_the_note_carries_no_verdict_word_and_no_hint_about_how_a_check_is_made():
    text = "\n".join(NOTE)
    for word in VERDICT_WORDS:
        assert word not in text
    # The only thing the note says about checking is that it happens, against
    # the disk. Nothing about evidence, symbols, anchors, backticks or the
    # verifier -- a hint there is a hint about passing without the work.
    for hint in ("evidence", "verif", "anchor", "symbol", "backtick", "contains", "exists", "claim"):
        assert hint not in text.lower(), hint


def test_the_note_is_short_and_addressed_to_the_agent():
    assert len(NOTE) <= 16
    assert NOTE[0].startswith("## ")  # a heading, so it sits in a rules file as one section
    assert "Samt" in NOTE[0]


# --- the marked block -------------------------------------------------------------------------


def test_the_block_is_the_note_between_two_markers_the_first_carrying_its_digest():
    lines = block()
    assert lines[0] == f"{BEGIN}{digest(NOTE)} -->"
    assert lines[-1] == END
    assert lines[1:-1] == list(NOTE)


def test_the_digest_is_over_the_lines_so_line_endings_do_not_change_it():
    assert digest(NOTE) == hashlib.sha256("\n".join(NOTE).encode("utf-8")).hexdigest()[:12]
    assert digest(tuple(line + "\r" for line in NOTE)) == digest(NOTE)


def test_the_three_names_and_the_one_created_by_default():
    assert NAMES == ("CLAUDE.md", "AGENTS.md", "GEMINI.md")
    assert DEFAULT == "AGENTS.md"


# --- which agent: the choice when none of the three files exists --------------------------------


def scripted(*answers: str):
    """An `ask` that returns the answers in turn, then ends the input."""
    queue = list(answers)

    def ask(prompt: str) -> str:
        if not queue:
            raise EOFError
        return queue.pop(0)

    return ask


def test_the_choice_lists_every_agent_with_the_file_it_reads():
    from samt.notes import choices_lines

    from samt.notes import OTHER_WRITES

    lines = choices_lines()
    # The question first, then what the note is for, then the rows (2026-10-12).
    assert lines[0] == "Which coding agent works on this project?"
    assert lines[1].startswith("  No CLAUDE.md, AGENTS.md or GEMINI.md here.")
    rows = lines[4:8]
    assert [line.split()[-1] for line in rows[:3]] == list(NAMES)
    assert "Claude Code" in rows[0] and "Gemini CLI" in rows[2]
    assert [line.strip()[0] for line in rows] == ["1", "2", "3", "4"]
    assert rows[3].strip().startswith("4  another agent") and rows[3].endswith(OTHER_WRITES)
    assert lines[8] == "  (Cline, Windsurf, Kiro and others keep their own rules file: choice 4.)"
    # One column for the files: a second trial (2026-10-09) read the long
    # lines 2 and 4 with their file names pushed out past the others.
    assert len({line.index(target) for line, target in zip(rows, [*NAMES, OTHER_WRITES])}) == 1
    assert all(len(line) <= 80 for line in lines)


def test_opencode_is_named_as_a_reader_of_agents_md_in_the_choice_and_the_readme():
    # OpenCode reads AGENTS.md first and CLAUDE.md only when there is none
    # (opencode.ai/docs/rules): a user choosing for it must see it listed.
    from samt.notes import READERS, choices_lines

    assert "OpenCode" in READERS["AGENTS.md"]
    assert "OpenCode" in choices_lines()[5] and choices_lines()[5].endswith("  AGENTS.md")
    readme = (Path(__file__).resolve().parents[1] / "docs" / "guide.md").read_text(encoding="utf-8")
    assert "| `AGENTS.md` | Codex, Cursor, Copilot, OpenCode and the others that read it" in readme


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("1", ("CLAUDE.md",)),
        ("3 1", ("CLAUDE.md", "GEMINI.md")),  # NAMES order, never the typed order
        ("1,2,3", NAMES),
        ("2 2", ("AGENTS.md",)),  # never twice
        ("none", ()),
        ("  NONE ", ()),
    ],
)
def test_choose_reads_numbers_in_names_order_and_none_is_none(typed, expected):
    from samt.notes import choices_lines, choose

    said: list[str] = []
    assert choose(scripted(typed), said.append) == expected
    assert said == choices_lines()  # the list is said once, before the question


def test_choose_says_and_asks_again_on_anything_that_is_not_a_listed_number():
    from samt.notes import choose

    said: list[str] = []
    assert choose(scripted("claude", "0", "5", "1"), said.append) == ("CLAUDE.md",)
    assert said.count("  numbers 1 to 4, or `none` for no file") == 3


def test_enter_at_the_choice_is_asked_once_more_with_the_reason_and_a_second_enter_is_none():
    # The owner pressed Enter here by habit (2026-10-12) and no CLAUDE.md was
    # written, so CONTRADICTED could never fire. Enter is not a silent skip.
    from samt.notes import ENTER_AGAIN, choices_lines, choose

    said: list[str] = []
    assert choose(scripted("", ""), said.append) == ()
    assert said == [*choices_lines(), *ENTER_AGAIN]
    assert "never told to write a Done line" in ENTER_AGAIN[0] and 'a false "done"' in ENTER_AGAIN[1]
    # The second try takes a number as the first would have.
    said = []
    assert choose(scripted("   ", "1"), said.append) == ("CLAUDE.md",)
    assert said.count(ENTER_AGAIN[0]) == 1
    # Enter, then end of input: none, the reason said once.
    said = []
    assert choose(scripted(""), said.append) == ()
    assert said.count(ENTER_AGAIN[0]) == 1
    # `none` typed skips without the question.
    said = []
    assert choose(scripted("none"), said.append) == ()
    assert said == choices_lines()


def test_end_of_input_at_the_choice_is_none():
    from samt.notes import choose

    assert choose(scripted(), lambda line: None) == ()


def test_the_number_typed_is_the_yes_and_no_create_question_exists():
    # Decided 2026-10-21 (the plan, question 5): choosing a file
    # creates it, and the `Create ...? Enter is no [y/N]` question that
    # followed is gone with its two helpers. The screen says so instead.
    import samt.notes as notes_module
    from samt.notes import ENTER_AGAIN, choices_lines, choose

    assert not hasattr(notes_module, "create_line") and not hasattr(notes_module, "offer_create")
    assert choose(scripted("1 3"), lambda line: None) == ("CLAUDE.md", "GEMINI.md")
    assert any(line.endswith("A number creates that file with the note in it.") for line in choices_lines())
    assert ENTER_AGAIN[2] == "  A number creates the file with the note; Enter again, or `none`, skips it."
    assert all(len(line) <= 80 for line in (*choices_lines(), *ENTER_AGAIN))


# --- detection ----------------------------------------------------------------------------------


def test_a_missing_file_is_not_a_note(tmp_path):
    note = inspect(tmp_path, "CLAUDE.md")
    assert note == Note(name="CLAUDE.md", readers=note.readers, exists=False, status=None, span=None)
    assert not note.exists and note.status is None


def test_a_file_without_a_block_is_none(tmp_path):
    put(tmp_path, "CLAUDE.md", b"# My rules\n\n- be brief\n")
    assert inspect(tmp_path, "CLAUDE.md").status == "none"


def test_a_file_holding_the_block_is_current_and_the_span_is_its_lines(tmp_path):
    body = "\n".join(["# My rules", "", *block()]) + "\n"
    put(tmp_path, "AGENTS.md", body.encode())
    note = inspect(tmp_path, "AGENTS.md")
    assert note.status == "current"
    assert note.span == (2, 2 + len(block()) - 1)


def test_an_older_note_of_samts_own_is_older_not_edited(tmp_path):
    older = ("## Samt", "", "An earlier wording of the note.")
    lines = ["# rules", "", f"{BEGIN}{digest(older)} -->", *older, END, ""]
    put(tmp_path, "GEMINI.md", "\n".join(lines).encode())
    assert inspect(tmp_path, "GEMINI.md").status == "older"


def test_a_block_whose_body_no_longer_matches_its_digest_was_edited_by_hand(tmp_path):
    lines = block()
    lines[3] = lines[3] + " (and one more thing I added)"
    put(tmp_path, "CLAUDE.md", ("\n".join(lines) + "\n").encode())
    assert inspect(tmp_path, "CLAUDE.md").status == "edited"


def test_crlf_and_a_bom_do_not_change_the_status(tmp_path):
    crlf = b"\xef\xbb\xbf" + ("\r\n".join(["# rules", "", *block()]) + "\r\n").encode()
    put(tmp_path, "CLAUDE.md", crlf)
    assert inspect(tmp_path, "CLAUDE.md").status == "current"


@pytest.mark.parametrize(
    "lines",
    [
        [f"{BEGIN}abc -->", "text"],  # begin without end
        ["text", END],  # end without begin
        [*block(), *block()],  # two blocks
        [END, f"{BEGIN}abc -->"],  # end before begin
    ],
    ids=["no-end", "no-begin", "twice", "reversed"],
)
def test_a_marker_without_its_partner_is_broken(tmp_path, lines):
    put(tmp_path, "CLAUDE.md", ("\n".join(lines) + "\n").encode())
    assert inspect(tmp_path, "CLAUDE.md").status == "broken"


def test_a_file_that_is_not_utf8_is_broken_not_an_error(tmp_path):
    put(tmp_path, "CLAUDE.md", b"\xff\xfe rules")
    assert inspect(tmp_path, "CLAUDE.md").status == "broken"


def test_plan_is_one_note_per_name_in_order(tmp_path):
    put(tmp_path, "GEMINI.md", b"# g\n")
    notes = plan(tmp_path)
    assert [note.name for note in notes] == list(NAMES)
    assert [note.exists for note in notes] == [False, False, True]


def test_installed_is_every_file_holding_a_block_whatever_its_state(tmp_path):
    put(tmp_path, "CLAUDE.md", ("\n".join(block()) + "\n").encode())
    older = ("## Samt", "older")
    put(tmp_path, "AGENTS.md", "\n".join([f"{BEGIN}{digest(older)} -->", *older, END, ""]).encode())
    put(tmp_path, "GEMINI.md", b"# nothing of samt's\n")
    assert [(note.name, note.status) for note in installed(tmp_path)] == [
        ("CLAUDE.md", "current"),
        ("AGENTS.md", "older"),
    ]


# --- the write ----------------------------------------------------------------------------------


def test_install_appends_one_block_and_keeps_every_other_byte(tmp_path):
    before = b"# My rules\n\n- be brief\n- run the tests\n"
    put(tmp_path, "CLAUDE.md", before)
    put(tmp_path, "other.md", b"untouched\n")
    listed = listing(tmp_path)
    said = install(tmp_path, "CLAUDE.md")
    after = (tmp_path / "CLAUDE.md").read_bytes()
    assert after.startswith(before)
    assert after == before + b"\n" + ("\n".join(block()) + "\n").encode()
    assert "added" in said and "CLAUDE.md" in said
    assert set(listing(tmp_path)) == set(listed)  # no new file
    assert listing(tmp_path)["other.md"] == listed["other.md"]
    assert inspect(tmp_path, "CLAUDE.md").status == "current"


def test_a_file_without_a_final_newline_still_gets_the_block_on_its_own_line(tmp_path):
    put(tmp_path, "AGENTS.md", b"# rules\n- one")
    install(tmp_path, "AGENTS.md")
    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert text.startswith("# rules\n- one\n\n" + BEGIN)


def test_crlf_and_a_bom_are_kept_and_the_block_uses_the_same_line_ending(tmp_path):
    before = b"\xef\xbb\xbf# rules\r\n\r\n- one\r\n"
    put(tmp_path, "CLAUDE.md", before)
    install(tmp_path, "CLAUDE.md")
    after = (tmp_path / "CLAUDE.md").read_bytes()
    assert after.startswith(before)
    assert after.count(b"\r\n") == before.count(b"\r\n") + 1 + len(block())
    assert b"\xef\xbb\xbf" not in after[3:]
    assert inspect(tmp_path, "CLAUDE.md").status == "current"


def test_install_creates_the_file_only_when_it_does_not_exist_and_the_caller_chose_it(tmp_path):
    listed = listing(tmp_path)
    said = install(tmp_path, "AGENTS.md")
    assert set(listing(tmp_path)) - set(listed) == {"AGENTS.md"}
    assert (tmp_path / "AGENTS.md").read_bytes() == ("\n".join(block()) + "\n").encode()
    assert "created" in said
    assert inspect(tmp_path, "AGENTS.md").status == "current"


def test_an_older_block_is_replaced_in_place_and_the_lines_around_it_are_kept(tmp_path):
    older = ("## Samt", "", "An earlier wording.")
    lines = ["# rules", "", f"{BEGIN}{digest(older)} -->", *older, END, "", "## After", "- kept"]
    put(tmp_path, "CLAUDE.md", ("\n".join(lines) + "\n").encode())
    said = install(tmp_path, "CLAUDE.md")
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text == "\n".join(["# rules", "", *block(), "", "## After", "- kept"]) + "\n"
    assert "updated" in said
    assert inspect(tmp_path, "CLAUDE.md").status == "current"


@pytest.mark.parametrize("state", ["current", "edited", "broken"])
def test_install_refuses_a_current_an_edited_and_a_broken_block_and_writes_nothing(tmp_path, state):
    lines = block()
    if state == "edited":
        lines[2] = lines[2] + " edited"
    elif state == "broken":
        lines = lines[:-1]
    put(tmp_path, "CLAUDE.md", ("\n".join(lines) + "\n").encode())
    before = listing(tmp_path)
    with pytest.raises(NotesError) as caught:
        install(tmp_path, "CLAUDE.md")
    assert "CLAUDE.md" in str(caught.value)
    assert listing(tmp_path) == before


def test_install_knows_only_the_three_names(tmp_path):
    with pytest.raises(NotesError):
        install(tmp_path, ".cursorrules")
    assert listing(tmp_path) == {}


def test_a_name_that_is_a_directory_is_broken_and_refused(tmp_path):
    (tmp_path / "CLAUDE.md").mkdir()
    assert inspect(tmp_path, "CLAUDE.md").status == "broken"
    with pytest.raises(NotesError):
        install(tmp_path, "CLAUDE.md")


# --- what the module is not --------------------------------------------------------------------------


def test_importing_notes_pulls_in_no_llm_sdk_and_not_the_proposer():
    import importlib
    import subprocess

    code = (
        "import sys, samt.notes; "
        "print(sorted(m for m in sys.modules if m in ('openai', 'samt.proposer', 'samt.deep', 'samt.draft')))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
    importlib.import_module("samt.notes")


# --- the fourth choice: another agent, with its own rules file ----------------------------------------
# Cline, Windsurf, Kiro and others keep a rules file Samt does not know. The
# note is printed to paste; no file is written.


def test_another_agent_is_the_fourth_choice_and_creates_nothing():
    from samt.notes import CHOICES, OTHER, choose

    assert CHOICES == (*NAMES, OTHER) and OTHER == "another agent"
    assert choose(scripted("4"), lambda line: None) == (OTHER,)
    assert choose(scripted("4 1"), lambda line: None) == ("CLAUDE.md", OTHER)  # files first, in NAMES order
    assert OTHER not in NAMES  # `install` refuses it: a file Samt does not know is never written


def test_paste_lines_are_the_note_without_markers_and_say_where_it_goes():
    from samt.notes import paste_lines

    lines = paste_lines()
    assert lines[0] == "The note, to paste into your agent's own rules file; nothing is written:"
    assert lines[2 : 2 + len(NOTE)] == list(NOTE)
    assert not any(BEGIN in line or END in line for line in lines)  # markers are for files Samt reads back


# --- the first-match trap: AGENTS.md without the note beside a CLAUDE.md that holds it -------------
# OpenCode reads AGENTS.md first and CLAUDE.md only when there is none
# (opencode.ai/docs/rules); others that prefer AGENTS.md do the same. For them
# the note in CLAUDE.md does not exist.


def test_shadowed_is_agents_md_without_the_note_beside_a_claude_md_that_holds_it(tmp_path):
    from samt.notes import shadowed

    put(tmp_path, "CLAUDE.md", ("\n".join(block()) + "\n").encode())
    put(tmp_path, "AGENTS.md", b"# rules\n")
    trap = shadowed(plan(tmp_path))
    assert trap is not None and trap.name == "AGENTS.md" and trap.status == "none"


def test_an_older_note_in_claude_md_still_shadows_and_a_note_in_agents_md_does_not(tmp_path):
    from samt.notes import shadowed

    older = ("## Samt", "older wording")
    put(tmp_path, "CLAUDE.md", "\n".join([f"{BEGIN}{digest(older)} -->", *older, END, ""]).encode())
    put(tmp_path, "AGENTS.md", b"# rules\n")
    assert shadowed(plan(tmp_path)) is not None
    install(tmp_path, "AGENTS.md")
    assert shadowed(plan(tmp_path)) is None  # the note is where the first reader looks


@pytest.mark.parametrize(
    "files",
    [
        {"AGENTS.md": b"# rules\n"},  # no CLAUDE.md: nothing to be shadowed by
        {"CLAUDE.md": b"# rules\n", "AGENTS.md": b"# rules\n"},  # neither holds it: two plain offers
        {"CLAUDE.md": None},  # the note in CLAUDE.md alone: no AGENTS.md to read first
        {"CLAUDE.md": None, "GEMINI.md": b"# g\n"},  # Gemini CLI reads its own file
    ],
    ids=["no-claude", "neither", "claude-alone", "gemini"],
)
def test_shadowed_is_none_everywhere_else(tmp_path, files):
    from samt.notes import shadowed

    for name, data in files.items():
        put(tmp_path, name, ("\n".join(block()) + "\n").encode() if data is None else data)
    assert shadowed(plan(tmp_path)) is None


def test_the_trapped_offer_says_why_this_file(tmp_path):
    from samt.notes import TRAP, offer, offer_line

    put(tmp_path, "AGENTS.md", b"# rules\n")
    note = inspect(tmp_path, "AGENTS.md")
    plain = offer_line(note)
    trapped = offer_line(note, trapped=True)
    assert TRAP not in plain and "never see" not in plain  # the readers list names OpenCode either way
    assert trapped.startswith("AGENTS.md has no note for your coding agent (")
    assert "Agents that read AGENTS.md first (OpenCode and others) never see the note in CLAUDE.md." in " ".join(trapped.split())
    assert trapped.endswith("  samt adds one marked block at the end; your text is untouched.\nAdd it? Enter is yes [Y/n] ")
    assert all(len(line) <= 80 for line in trapped.splitlines())
    assert offer(lambda prompt: "", note, trapped=True) is True  # Enter is still yes


# --- the README shows the note as it is written ---------------------------------------------------


def test_the_readme_carries_the_note_word_for_word():
    readme = (Path(__file__).resolve().parents[1] / "docs" / "guide.md").read_text(encoding="utf-8")
    assert "\n".join(NOTE) in readme  # universal newlines: a CRLF checkout reads the same
