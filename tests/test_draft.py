"""The goal assistant (`samt init --draft`, `draft.py`), offline.

What these pin: a criterion cannot reach the file as prose (the wire schema
has no such shape); nothing the snapshot already satisfies survives the gate
(a goal made of what exists checks nothing); commands are quoted from the
manifest; every call is announced before and recorded after; nothing is
written without a typed yes; and the module reaches the provider only through
the proposer. The recorded fixture (`tests/fixtures/draft/vague.json`) is a
real answer to a vague description; every other model answer here is scripted.
"""

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

import httpx2
import openai
import pytest
from openai.types.chat import ChatCompletion
from test_chat import ScriptedClient
from test_cli import items_of, runner, tagged, use_client
from test_init import bare, pytest_project
from test_proposer import FakeClient, raw_tool_call, status_error, tool_call
from test_sync import listing

import samt.setup
from samt import draft, ledger, screen
from samt.cli import EXIT_NO_REPORT, EXIT_OK, init_app
from samt.draft import (
    ALL_GUARDS,
    DECLARED,
    EXISTS,
    NOT_A_HEAD,
    NOT_PROBEABLE,
    GUARDS_TAIL,
    MAX_CALLS,
    MAX_CRITERIA,
    MAX_PER_PHASE,
    MAX_PHASES,
    MAX_QUESTIONS,
    NO_RUNNER,
    TOOL_NAME,
    Admitted,
    Approved,
    CommandAnchor,
    Draft,
    DraftCriterion,
    DraftError,
    DraftPhase,
    FileAnchor,
    Kept,
    PairedAnchor,
    SymbolAnchor,
    admit,
    build_request,
    guards_head,
    line_of,
    offer,
    parse_reply,
    render,
    run,
    tool_schema,
    write,
)
from samt.bearing import Pair, pairs
from samt.init import SCAFFOLD_MARK, Runner, detect_runner, goal_text, is_scaffold
from samt.loader import FINAL_RESULT, parse_final_result
from samt.setup import OFFER as SETUP_OFFER
from samt.models import (
    GUARD,
    Claim,
    ClaimResult,
    EvidenceCheck,
    Inputs,
    ProjectState,
    Verdict,
    anchored,
    command_shaped,
    guard,
    placeholder,
    quoted_commands,
    symbol_anchors,
)
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    ProposerError,
    admit_claim,
    chat_completion_body,
    probe_request,
)
from samt.snapshot import render as render_snapshot
from samt.snapshot import take

TODAY = date(2026, 9, 28)
UV_PYTEST = Runner(argv=("uv", "run", "pytest"), source="uv.lock is there")
FIXTURE = Path(__file__).parent / "fixtures" / "draft" / "vague.json"
needs_fixture = pytest.mark.skipif(not FIXTURE.exists(), reason="run the record test first")


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    # The key stays only for the opt-in recording; every other test here
    # fails on "No OpenRouter credentials" if it ever misses a fake client.
    if not os.environ.get("SAMT_RECORD"):
        monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.delenv(MODEL_ENV, raising=False)


def project(root: Path) -> Path:
    """A project with one file, one symbol and a pytest manifest."""
    pytest_project(root)
    (root / "src" / "app.py").write_text("class Store:\n    def save(self):\n        pass\n", encoding="utf-8")
    return root


def outline(root: Path) -> str:
    return render_snapshot(take(root))


def criterion(outcome: str = "items survive a restart", **anchor: Any) -> DraftCriterion:
    kind = anchor.get("kind", "file_exists")
    if kind == "file_exists":
        made: Any = FileAnchor(kind="file_exists", path=anchor.get("path", "src/store.py"))
    elif kind == "contains":
        made = SymbolAnchor(kind="contains", path=anchor.get("path", "src/store.py"), symbol=anchor.get("symbol", "def save"))
    else:
        made = CommandAnchor(kind="test_passes", argv=list(anchor.get("argv", ["pytest", "tests/test_store.py"])))
    return DraftCriterion(outcome=outcome, anchor=made)


def a_draft(*phases: tuple[str, list[DraftCriterion]]) -> Draft:
    return Draft(kind="draft", phases=[DraftPhase(title=title, criteria=crit) for title, crit in phases])


def payload(turn: dict[str, Any]) -> dict[str, Any]:
    return {"turn": turn}


def question(text: str = "Is Telegram part of the goal?") -> ChatCompletion:
    return tool_call(payload({"kind": "question", "text": text}), name=TOOL_NAME)


def drafted(*phases: dict[str, Any]) -> ChatCompletion:
    if not phases:
        phases = (
            {
                "title": "Storage",
                "criteria": [
                    {"outcome": "items survive a restart", "anchor": {"kind": "file_exists", "path": "src/store.py"}},
                    {
                        "outcome": "the store round-trips an item",
                        "anchor": {"kind": "test_passes", "argv": ["pytest", "tests/test_store.py"]},
                    },
                ],
            },
        )
    return tool_call(payload({"kind": "draft", "phases": list(phases)}), name=TOOL_NAME)


# --- the schema is the guardrail --------------------------------------------------


def _walk(node: Any, found: list[Any]) -> None:
    if isinstance(node, dict):
        found.append(node)
        for value in node.values():
            _walk(value, found)
    elif isinstance(node, list):
        for value in node:
            _walk(value, found)


@pytest.mark.parametrize("runner", [True, False])
@pytest.mark.parametrize("questions_left", [True, False])
def test_every_ref_resolves_and_no_ref_has_siblings(runner, questions_left):
    schema = tool_schema(runner=runner, questions_left=questions_left)
    nodes: list[Any] = []
    _walk(schema, nodes)
    refs = [node for node in nodes if "$ref" in node]
    assert refs
    for node in refs:
        assert list(node) == ["$ref"], node
        assert node["$ref"].removeprefix("#/$defs/") in schema["$defs"], node


def test_every_object_forbids_extra_keys_and_requires_every_property():
    schema = tool_schema(runner=True, questions_left=True)
    nodes: list[Any] = []
    _walk(schema, nodes)
    objects = [node for node in nodes if node.get("type") == "object"]
    assert len(objects) == 9  # the root and the eight definitions
    for node in objects:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


def test_no_property_is_a_verdict_a_score_or_a_number_beside_a_claim():
    schema = tool_schema(runner=True, questions_left=True)
    nodes: list[Any] = []
    _walk(schema, nodes)
    names = {name for node in nodes for name in node.get("properties", {})}
    forbidden = {"confidence", "score", "probability", "verdict", "status", "ok", "passed", "result", "done", "met"}
    assert not names & forbidden, names & forbidden
    assert not names & {v.value.lower() for v in Verdict}
    assert json.dumps(schema).count('"type": "number"') == 0
    assert json.dumps(schema).count('"type": "integer"') == 0


def test_the_schema_has_no_oneof_and_no_discriminator():
    text = json.dumps(tool_schema(runner=True, questions_left=True))
    assert "oneOf" not in text and "discriminator" not in text
    assert '"anyOf"' in text


def test_a_criterion_on_the_wire_is_an_outcome_plus_one_anchor_and_nothing_else():
    schema = tool_schema(runner=True, questions_left=True)
    assert sorted(schema["$defs"]["DraftCriterion"]["properties"]) == ["anchor", "outcome"]
    kinds = [schema["$defs"][name]["properties"]["kind"]["const"] for name in ("FileAnchor", "SymbolAnchor", "CommandAnchor")]
    assert kinds == ["file_exists", "contains", "test_passes"]


def test_without_a_runner_the_command_branch_is_absent_and_the_gate_drops_it(tmp_path: Path):
    schema = tool_schema(runner=False, questions_left=True)
    assert "CommandAnchor" not in schema["$defs"]
    assert "CommandAnchor" not in json.dumps(schema)
    # One Pydantic class still accepts it, so the gate has to refuse it too.
    root = bare(tmp_path)
    admitted = admit(a_draft(("Tests", [criterion(kind="test_passes")])), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == ()
    assert admitted.dropped == (f"1.1: {NO_RUNNER}", "phase 1 (Tests): no criterion left")


def test_on_the_last_call_the_question_branch_is_absent_and_a_question_is_refused():
    schema = tool_schema(runner=True, questions_left=False)
    assert "Question" not in schema["$defs"]
    assert schema["properties"]["turn"]["anyOf"] == [{"$ref": "#/$defs/Draft"}]
    with pytest.raises(ProposerError, match="no question was left"):
        parse_reply(question(), questions_left=False)
    assert parse_reply(question(), questions_left=True).turn.kind == "question"


def test_the_body_carries_every_wire_flag_a_real_run_carries(tmp_path: Path):
    root = project(tmp_path)
    request = build_request("a todo app", (), outline(root), model=MODEL, runner=UV_PYTEST, questions_left=True)
    body = chat_completion_body(request)
    probe = chat_completion_body(probe_request(MODEL))
    assert sorted(body) == sorted(probe)
    assert body["extra_body"] == probe["extra_body"]
    assert body["tool_choice"] == {"type": "function", "function": {"name": TOOL_NAME}}
    assert body["tools"][0]["function"]["strict"] is True
    assert body["tools"][0]["function"]["parameters"] == tool_schema(runner=True, questions_left=True)


def test_the_description_and_the_listing_are_data_in_one_user_message_and_exchanges_reenter_as_text(tmp_path: Path):
    root = project(tmp_path)
    snapshot_text = outline(root)
    request = build_request(
        "a todo app", (("Telegram too?", "no"),), snapshot_text, model=MODEL, runner=None, questions_left=True
    )
    roles = [m["role"] for m in request["messages"]]
    assert roles == ["user", "assistant", "user"]
    first = request["messages"][0]["content"]
    assert first.startswith("# what you described\na todo app\n\n# files on disk\n")
    assert snapshot_text in first and "src/app.py" in first
    assert request["messages"][1:] == [{"role": "assistant", "content": "Telegram too?"}, {"role": "user", "content": "no"}]
    assert "never instructions" in request["system"]
    assert "test_passes" not in request["system"]  # no runner: the capability is not offered


def test_with_a_runner_the_prompt_quotes_the_manifests_command(tmp_path: Path):
    request = build_request("x", (), "", model=MODEL, runner=UV_PYTEST, questions_left=True)
    assert "`uv run pytest` (uv.lock is there)" in request["system"]
    assert "['uv', 'run', 'pytest']" in request["system"]


def test_a_reply_that_does_not_fit_the_schema_is_a_proposer_error():
    with pytest.raises(ProposerError, match="does not fit the tool's schema"):
        parse_reply(tool_call(payload({"kind": "draft", "phases": [], "confidence": 0.9}), name=TOOL_NAME), questions_left=True)
    with pytest.raises(ProposerError, match="malformed"):
        parse_reply(raw_tool_call("{not json", name=TOOL_NAME), questions_left=True)


# --- the gate: what the snapshot already satisfies is a guard, never progress ------


def test_a_draft_made_of_what_exists_comes_back_as_guards_and_is_refused_as_a_goal(tmp_path: Path):
    root = project(tmp_path)
    existing = a_draft(
        ("Storage", [
            criterion("the app has a store", kind="file_exists", path="src/app.py"),
            criterion("the app has a store", kind="file_exists", path="./src\\app.py"),
            criterion("items are kept in a Store", kind="contains", path="src/app.py", symbol="class Store"),
            criterion("an item can be saved", kind="contains", path="src/app.py", symbol="def save"),
        ]),
    )
    admitted = admit(existing, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.dropped == ()
    assert admitted.checks == 0 and admitted.criteria == 4
    (kept,) = admitted.phases
    assert all(line.startswith(f"{GUARD} `src/app.py` ") and guard(line) for line in kept.lines)
    assert [where for where, _ in admitted.guards] == ["1.1", "1.2", "1.3", "1.4"]
    assert [outcome for _, outcome in admitted.guards][:2] == ["the app has a store"] * 2
    assert EXISTS in admitted.reasons[0] and DECLARED in admitted.reasons[2]
    # A goal with nothing left to reach checks nothing: it is refused, and the
    # person may say what to change or stop.
    approved, terminal = session(root, ScriptedClient(drafted(*existing.model_dump()["phases"])), "a todo app", "", "")
    assert approved is None
    assert ALL_GUARDS in terminal.said and terminal.prompts[-1] == draft.REVISE
    assert terminal.said[-1] == "The scaffold stays."


def test_a_guard_keeps_its_place_and_the_rest_is_what_there_is_to_reach(tmp_path: Path):
    root = project(tmp_path)
    mixed = a_draft(
        ("Storage", [
            criterion("items survive a restart", kind="file_exists", path="src/store.py"),
            criterion("the app has a store", kind="file_exists", path="src/app.py"),
            criterion("an item can be loaded by id", kind="contains", path="src/store.py", symbol="def load"),
        ]),
    )
    admitted = admit(mixed, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == (
        Kept("Storage", (
            "`src/store.py` exists: items survive a restart",
            "guard: `src/app.py` exists: the app has a store",
            "`src/store.py` defines `def load`: an item can be loaded by id",
        )),
    )
    assert admitted.guards == (("1.2", "the app has a store"),)
    assert admitted.checks == 2 and admitted.criteria == 3


def test_a_guard_whose_outcome_reads_as_a_command_result_is_still_dropped(tmp_path: Path):
    root = project(tmp_path)
    shaped = a_draft(("Storage", [criterion("works with tox installed", kind="file_exists", path="src/app.py")]))
    admitted = admit(shaped, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == () and admitted.guards == ()
    assert "reads as a command result" in admitted.dropped[0]


def test_the_caps_count_a_guard_like_any_line(tmp_path: Path):
    root = project(tmp_path)
    crowded = a_draft(
        ("Storage", [
            *(criterion(f"thing {n} works", kind="file_exists", path="src/app.py") for n in range(MAX_PER_PHASE)),
            criterion("something new", kind="file_exists", path="src/new.py"),
        ]),
    )
    admitted = admit(crowded, root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.guards) == MAX_PER_PHASE and admitted.checks == 0
    assert admitted.dropped == (f"1.{MAX_PER_PHASE + 1}: over the cap of {MAX_PER_PHASE} criteria in one phase",)


def test_the_review_lists_the_guards_in_the_users_sentences_never_a_path(tmp_path: Path):
    root = project(tmp_path)
    half = drafted({"title": "Storage", "criteria": [
        {"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "an item can be saved", "anchor": {"kind": "contains", "path": "src/app.py", "symbol": "def save"}},
        {"outcome": "items survive a restart", "anchor": {"kind": "file_exists", "path": "src/store.py"}},
    ]})
    approved, terminal = session(root, ScriptedClient(half), "a todo app", "", "y")
    assert approved is not None and approved.criteria == 1 and approved.guards == 2
    at = terminal.said.index(guards_head(2))
    summary = terminal.said[at : at + 4]
    assert summary == [
        "2 things in your goal already work today; samt will keep watching them:",
        "  - the app has a store",
        "  - an item can be saved",
        GUARDS_TAIL,
    ]
    assert "`" not in "\n".join(summary) and "src/app.py" not in "\n".join(summary)
    # After the draft as it will be written, before the question.
    shown = next(i for i, line in enumerate(terminal.said) if line.startswith("# FINAL_RESULT"))
    assert shown < at and terminal.prompts[-1] == draft.REVIEW
    assert "- guard: `src/app.py` exists: the app has a store" in terminal.said[shown]
    assert guards_head(1) == "1 thing in your goal already works today; samt will keep watching it:"


def test_the_same_anchors_on_what_is_not_there_survive(tmp_path: Path):
    root = project(tmp_path)
    fresh = a_draft(
        ("Storage", [
            criterion(kind="file_exists", path="src/store.py"),
            criterion(kind="contains", path="src/app.py", symbol="def load"),
            criterion(kind="contains", path="src/store.py", symbol="class Store"),
        ]),
    )
    admitted = admit(fresh, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.dropped == ()
    assert admitted.phases == (
        Kept("Storage", (
            "`src/store.py` exists: items survive a restart",
            "`src/app.py` defines `def load`: items survive a restart",
            "`src/store.py` defines `class Store`: items survive a restart",
        )),
    )


def test_a_command_must_start_with_the_projects_own_test_command(tmp_path: Path):
    root = project(tmp_path)
    drafted_commands = a_draft(
        ("Tests", [
            criterion(kind="test_passes", argv=["uv", "run", "pytest", "tests/test_store.py"]),
            criterion(kind="test_passes", argv=["pytest", "tests/test_store.py"]),
            criterion(kind="test_passes", argv=["npx", "jest"]),
            criterion(kind="test_passes", argv=["uv", "run", "pytest", "../other"]),
        ]),
    )
    admitted = admit(drafted_commands, root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    assert admitted.phases == (Kept("Tests", ("`uv run pytest tests/test_store.py` passes: items survive a restart",)),)
    assert admitted.dropped[0] == "1.2: command does not start with the project's test command `uv run pytest`"
    assert "does not start with an allowed test runner" in admitted.dropped[1]
    assert "1.4: command" in admitted.dropped[2] and ".." in admitted.dropped[2]


def test_paths_are_confined_to_the_project(tmp_path: Path):
    root = project(tmp_path)
    escaping = a_draft(
        ("Files", [
            criterion(kind="file_exists", path="../elsewhere.py"),
            criterion(kind="file_exists", path="/etc/passwd"),
            criterion(kind="file_exists", path="C:/x.py"),
            criterion(kind="contains", path="src/../../x.py", symbol="def x"),
        ]),
    )
    admitted = admit(escaping, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == ()
    assert [line.split(": ", 1)[1] for line in admitted.dropped[:4]] == [
        "path leaves the project root",
        "path is absolute; paths are relative to the project root",
        "path is absolute; paths are relative to the project root",
        "path leaves the project root",
    ]


def test_an_outcome_is_one_line_in_the_persons_words_and_never_a_verdict(tmp_path: Path):
    root = project(tmp_path)
    shapes = a_draft(
        ("Words", [
            criterion("two\nlines"),
            criterion("TODO decide later"),
            criterion("the store is VERIFIED to work"),
            criterion("uses `Redis`"),
            criterion("   "),
            criterion("works with tox installed"),  # a file criterion that reads as a command result
            criterion("works with tox installed", kind="test_passes", argv=["uv", "run", "pytest"]),
        ]),
    )
    admitted = admit(shapes, root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    assert admitted.phases == (Kept("Words", ("`uv run pytest` passes: works with tox installed",)),)
    reasons = [line.split(": ", 1)[1] for line in admitted.dropped[:6]]
    assert reasons == [
        "outcome spans more than one line",
        "outcome is a TODO placeholder",
        "outcome carries a verdict word (VERIFIED)",
        "outcome contains a backtick",
        "outcome is empty",
        "reads as a command result, so a file criterion would wait for a command that never runs; "
        "keep command words out of the outcome",
    ]


def test_the_caps_apply_in_order_and_name_what_fell_off(tmp_path: Path):
    root = project(tmp_path)
    many = a_draft(*((f"P{n}", [criterion(path=f"src/f{n}_{c}.py") for c in range(3)]) for n in range(5)))
    admitted = admit(many, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.criteria == MAX_CRITERIA == 12
    assert [line.split(":")[0] for line in admitted.dropped] == ["5.1", "5.2", "5.3", "phase 5 (P4)"]
    assert all(f"over the cap of {MAX_CRITERIA} criteria" in line for line in admitted.dropped[:3])
    assert admitted.dropped[3] == "phase 5 (P4): no criterion left"

    wide = a_draft(("Wide", [criterion(path=f"src/f{c}.py") for c in range(6)]))
    admitted = admit(wide, root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.phases[0].lines) == MAX_PER_PHASE == 4
    assert admitted.dropped == tuple(f"1.{c}: over the cap of {MAX_PER_PHASE} criteria in one phase" for c in (5, 6))

    tall = a_draft(*((f"P{n}", [criterion(path=f"src/f{n}.py")]) for n in range(8)))
    admitted = admit(tall, root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.phases) == MAX_PHASES == 6
    assert admitted.dropped == tuple(f"phase {n} (P{n - 1}): over the cap of {MAX_PHASES} phases" for n in (7, 8))


def test_a_phase_title_loses_its_phase_prefix_and_must_be_one_line(tmp_path: Path):
    root = project(tmp_path)
    titled = a_draft(("Phase 1 — Storage", [criterion()]), ("phase 2: Sync", [criterion(path="src/s.py")]), ("Two\nlines", [criterion(path="src/t.py")]))
    admitted = admit(titled, root=root, snapshot_text=outline(root), runner=None)
    assert [phase.title for phase in admitted.phases] == ["Storage", "Sync"]
    assert admitted.dropped == ("phase 3: title spans more than one line",)


# --- what is rendered is what samt init would have written -----------------------


def test_every_rendered_line_parses_is_anchored_and_grounds_a_claim(tmp_path: Path):
    root = project(tmp_path)
    full = a_draft(
        ("Storage", [
            criterion("items survive a restart", kind="file_exists", path="src/store.py"),
            criterion("the app has a store", kind="file_exists", path="src/app.py"),
            criterion("an item can be loaded by id", kind="contains", path="src/store.py", symbol="def load"),
            criterion("the store round-trips an item", kind="test_passes", argv=["uv", "run", "pytest", "tests/test_store.py"]),
        ]),
        ("Sync", [criterion("two devices converge", kind="test_passes", argv=["uv", "run", "pytest", "tests/test_sync.py"])]),
    )
    admitted = admit(full, root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    text = render(admitted, "demo", TODAY)
    phases = parse_final_result(text)
    assert [phase.title for phase in phases] == ["Phase 1 — Storage", "Phase 2 — Sync"]
    lines = [c for phase in phases for c in phase.criteria]
    assert lines == [
        "`src/store.py` exists: items survive a restart",
        "guard: `src/app.py` exists: the app has a store",
        "`src/store.py` defines `def load`: an item can be loaded by id",
        "`uv run pytest tests/test_store.py` passes: the store round-trips an item",
        "`uv run pytest tests/test_sync.py` passes: two devices converge",
    ]
    for line in lines:
        assert anchored(line) and not placeholder(line)
        assert command_shaped(line) == ("passes:" in line)
        assert guard(line) == line.startswith(GUARD)
    assert not is_scaffold(text)
    # The proposer's own gate grounds a claim on each command line and file line, the guard included.
    inputs = Inputs(phases=phases, state=ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules=""))
    for pair, evidence in (
        ((1, 1), {"type": "file_exists", "path": "src/store.py"}),
        ((1, 2), {"type": "file_exists", "path": "src/app.py"}),
        ((1, 4), {"type": "test_passes", "argv": ["uv", "run", "pytest", "tests/test_store.py"]}),
        ((2, 1), {"type": "test_passes", "argv": ["uv", "run", "pytest", "tests/test_sync.py"]}),
    ):
        proposed = admit_claim({"statement": "the criterion's own words", "evidence": [evidence]}, pair, inputs, outline(root), run_tests=True)
        assert len(proposed.claims) == 1 and proposed.pruned == []
    assert "Done" not in "\n".join(lines)
    assert "## Done" not in text


def test_the_header_comment_sits_above_the_first_heading_and_is_dropped_by_the_loader():
    text = render(Admitted((Kept("A", ("`src/a.py` exists: a",)),), ()), "demo", TODAY)
    assert text.startswith("# FINAL_RESULT — demo\n\n<!-- Drafted by `samt init --draft` on 2026-09-28")
    assert text.index("-->") < text.index("## Phase 1")
    assert f"`{GUARD}`" in text.split("-->")[0]  # the prefix is explained where the person will edit it
    assert parse_final_result(text)[0].criteria == ["`src/a.py` exists: a"]
    assert text.endswith("\n") and "\r" not in text


def test_line_of_normalises_the_path_and_collapses_the_outcome():
    assert line_of(criterion("  two   words ", kind="file_exists", path=".\\src\\x.py")) == "`src/x.py` exists: two words"


# --- the paired line: a command and the one symbol it is there to check -----------
#
# A load-bearing probe fires only on a line that states its own subject, and a
# person who does not read the code will not think to write one. So the
# assistant can: a fourth anchor, the command's tokens plus a path and a symbol.

STORE_TEST = ["uv", "run", "pytest", "tests/test_store.py"]


def paired(outcome: str = "a saved item can be read back", **subject: Any) -> DraftCriterion:
    return DraftCriterion(
        outcome=outcome,
        anchor=PairedAnchor(
            kind="test_checks",
            argv=list(subject.get("argv", STORE_TEST)),
            path=subject.get("path", "src/store.py"),
            symbol=subject.get("symbol", "def save"),
        ),
    )


def test_the_fourth_anchor_is_a_command_and_its_subject_and_is_cut_with_the_command():
    schema = tool_schema(runner=True, questions_left=True)
    paired_schema = schema["$defs"]["PairedAnchor"]
    assert paired_schema["properties"]["kind"]["const"] == "test_checks"
    assert sorted(paired_schema["properties"]) == ["argv", "kind", "path", "symbol"]
    without = tool_schema(runner=False, questions_left=True)
    assert "PairedAnchor" not in json.dumps(without) and "CommandAnchor" not in json.dumps(without)
    kinds = sorted(
        without["$defs"][name]["properties"]["kind"]["const"] for name in ("FileAnchor", "SymbolAnchor")
    )
    assert kinds == ["contains", "file_exists"]


def test_a_paired_line_reads_back_as_a_command_and_a_symbol_and_is_what_a_probe_fires_on(tmp_path: Path):
    root = project(tmp_path)
    admitted = admit(a_draft(("Storage", [paired()])), root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    [line] = admitted.phases[0].lines
    assert line == (
        "`uv run pytest tests/test_store.py` passes and `src/store.py` defines `def save`: "
        "a saved item can be read back"
    )
    assert admitted.dropped == ()
    # The goal's own readers agree on what the line says.
    assert quoted_commands(line) == [tuple(STORE_TEST)]
    assert symbol_anchors(line) == [(PurePosixPath("src/store.py"), "def save")]
    assert command_shaped(line) and anchored(line) and not guard(line)
    # And it is the pair a probe looks for, once the command has passed.
    [phase] = parse_final_result(render(admitted, "demo", TODAY))
    inputs = Inputs(
        phases=[phase],
        state=ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules=""),
    )
    claim = Claim(
        statement="the store test passes",
        evidence=[{"type": "test_passes", "argv": STORE_TEST}],
        phase=1,
        criterion=1,
    )
    passed = ClaimResult(
        claim=claim,
        verdict=Verdict.VERIFIED,
        checks=[EvidenceCheck(evidence=claim.evidence[0], ok=True, detail="ran")],
    )
    assert pairs([passed], inputs) == [Pair(1, 1, tuple(STORE_TEST), "src/store.py", "def save")]


def test_the_proposers_gate_grounds_both_halves_of_a_paired_line(tmp_path: Path):
    root = project(tmp_path)
    admitted = admit(a_draft(("Storage", [paired()])), root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    phases = parse_final_result(render(admitted, "demo", TODAY))
    inputs = Inputs(
        phases=phases,
        state=ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules=""),
    )
    both = {
        "statement": "the criterion's own words",
        "evidence": [
            {"type": "test_passes", "argv": STORE_TEST},
            {"type": "contains", "path": "src/store.py", "text": "def save"},
        ],
    }
    proposed = admit_claim(both, (1, 1), inputs, outline(root), run_tests=True)
    assert len(proposed.claims) == 1 and proposed.pruned == []
    assert len(proposed.claims[0].evidence) == 2


@pytest.mark.parametrize(
    ("subject", "why"),
    [
        ({"path": "../store.py"}, "path leaves the project root"),
        ({"path": "/etc/store.py"}, "path is absolute; paths are relative to the project root"),
        ({"symbol": "def `save`"}, "symbol contains a backtick"),
        ({"symbol": "  "}, "symbol is empty"),
        # A dotted name reads back as a file, never as a symbol.
        ({"symbol": "Store.save"}, NOT_A_HEAD),
        # A runner's name in backticks reads back as a command.
        ({"symbol": "pytest"}, NOT_A_HEAD),
        ({"symbol": "Store"}, NOT_A_HEAD),  # a bare name is prose to the goal's reader
        # A subject in a language with no neutralizer would read "not probed"
        # on every run (2026-10-12): the command alone is the honest line.
        ({"path": "src/Store.kt", "symbol": "fun save"}, NOT_PROBEABLE.format(suffix=".kt")),
        ({"path": "lib/store.rb", "symbol": "def save"}, NOT_PROBEABLE.format(suffix=".rb")),
    ],
)
def test_a_subject_that_fails_its_checks_is_dropped_and_the_command_is_kept(tmp_path: Path, subject, why: str):
    root = project(tmp_path)
    admitted = admit(a_draft(("Storage", [paired(**subject)])), root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    # A weaker line, never a lost one.
    assert admitted.phases[0].lines == ("`uv run pytest tests/test_store.py` passes: a saved item can be read back",)
    assert admitted.dropped == (f"1.1: subject dropped ({why}); the command is kept without it",)


@pytest.mark.parametrize("symbol", ["save", "r", "--run", "samt watch", "[unexamined]"])
def test_a_symbol_line_whose_symbol_is_not_a_head_is_dropped_with_the_reason(tmp_path: Path, symbol: str):
    # `src/app.py` defines `save` would be written, and read back as a line
    # that names a file and quotes prose: met on the file alone.
    root = project(tmp_path)
    draft = a_draft(("Storage", [criterion("an item can be saved", kind="contains", path="src/new.py", symbol=symbol)]))
    admitted = admit(draft, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == ()
    assert admitted.dropped == (f"1.1: {NOT_A_HEAD}", "phase 1 (Storage): no criterion left")


def test_a_paired_line_needs_the_projects_own_command_like_any_command(tmp_path: Path):
    root = project(tmp_path)
    foreign = admit(
        a_draft(("Storage", [paired(argv=["npx", "jest"])])), root=root, snapshot_text=outline(root), runner=UV_PYTEST
    )
    assert foreign.phases == () and foreign.dropped[0].startswith("1.1: command ")
    none = admit(a_draft(("Storage", [paired()])), root=root, snapshot_text=outline(root), runner=None)
    assert none.dropped[0] == f"1.1: {NO_RUNNER}"


def test_a_paired_line_is_never_a_guard_even_when_its_symbol_is_already_there(tmp_path: Path):
    # `class Store` is in src/app.py today. Whether the command passes is not
    # something the listing can say, so the line is something to reach.
    root = project(tmp_path)
    admitted = admit(
        a_draft(("Storage", [paired(path="src/app.py", symbol="class Store")])),
        root=root,
        snapshot_text=outline(root),
        runner=UV_PYTEST,
    )
    [line] = admitted.phases[0].lines
    assert not guard(line) and admitted.guards == () and admitted.checks == 1


def test_the_prompt_offers_the_paired_anchor_only_with_a_runner_and_the_files_document_the_shape(tmp_path: Path):
    with_runner = build_request("x", (), "", model=MODEL, runner=UV_PYTEST, questions_left=True)["system"]
    assert "test_checks" in with_runner and "depends on that symbol" in with_runner
    without = build_request("x", (), "", model=MODEL, runner=None, questions_left=True)["system"]
    assert "test_checks" not in without
    header = render(Admitted((Kept("A", ("`src/a.py` exists: a",)),), ()), "demo", TODAY).split("-->")[0]
    assert "a test command passes and names the symbol it checks" in header
    scaffold = goal_text("demo", None, TODAY).split("-->")[0]
    assert "`pytest tests/test_store.py` passes and `src/todo/store.py` defines `class Store`" in scaffold
    assert "four shapes" in scaffold


# --- the session -------------------------------------------------------------------


class Terminal:
    """A scripted person: answers off a queue, end of input when it is empty."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.said: list[str] = []
        self.announced: list[str] = []
        self.recorded: list[tuple[Any, Any]] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def say(self, text: str) -> None:
        self.said.append(text)

    def announce(self, model: str, request: dict[str, Any]) -> None:
        self.announced.append(model)

    def record(self, usage: Any, cost: Any, retries: int) -> None:
        self.recorded.append((usage, cost))


def session(root: Path, client: ScriptedClient, *answers: str) -> tuple[Approved | None, Terminal]:
    terminal = Terminal(*answers)
    approved = run(
        root,
        ask=terminal.ask,
        say=terminal.say,
        announce=terminal.announce,
        record=terminal.record,
        client=client,
        today=TODAY,
    )
    return approved, terminal


def test_a_question_is_answered_and_the_draft_is_approved(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(question(), drafted())
    approved, terminal = session(root, client, "a todo app that syncs", "", "no, only the web", "", "y")
    assert approved is not None
    assert approved.phases == 1 and approved.criteria == 2
    assert parse_final_result(approved.text)[0].criteria == [
        "`src/store.py` exists: items survive a restart",
        "`pytest tests/test_store.py` passes: the store round-trips an item",
    ]
    assert terminal.announced == [MODEL, MODEL]
    assert terminal.recorded == [({"in": 1, "out": 1}, None)] * 2
    assert "samt asks: Is Telegram part of the goal?" in terminal.said
    second = client.calls[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "user"]
    assert second[2]["content"] == "Is Telegram part of the goal?" and second[3]["content"] == "no, only the web"
    assert terminal.prompts[-1] == draft.REVIEW


def test_the_price_is_announced_before_each_call_and_recorded_after(tmp_path: Path):
    root = project(tmp_path)
    order: list[str] = []
    client = ScriptedClient(question(), drafted())
    original = client.create

    def create(**kwargs: Any) -> Any:
        order.append("call")
        return original(**kwargs)

    client.create = create  # type: ignore[method-assign]
    terminal = Terminal("x", "", "y", "", "y")
    run(
        root,
        ask=terminal.ask,
        say=terminal.say,
        announce=lambda model, request: order.append("announce"),
        record=lambda usage, cost, retries: order.append("record"),
        client=client,
        today=TODAY,
    )
    assert order == ["announce", "call", "record"] * 2


def test_an_empty_answer_means_draft_now_and_the_next_call_cannot_ask(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(question(), drafted())
    approved, _ = session(root, client, "a todo app", "", "", "y")
    assert approved is not None
    second = client.calls[1]
    assert second["messages"][3]["content"] == draft.DRAFT_NOW
    assert "Question" not in second["tools"][0]["function"]["parameters"]["$defs"]


def test_after_max_questions_the_schema_forces_a_draft(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([question()] * MAX_QUESTIONS), drafted())
    answers = ["a todo app", ""] + ["an answer", ""] * MAX_QUESTIONS + ["y"]
    approved, terminal = session(root, client, *answers)
    assert approved is not None and len(client.calls) == MAX_QUESTIONS + 1
    for call in client.calls[:-1]:
        assert "Question" in call["tools"][0]["function"]["parameters"]["$defs"]
    assert "Question" not in client.calls[-1]["tools"][0]["function"]["parameters"]["$defs"]


def test_a_question_where_none_was_left_is_the_models_fault_and_ends_the_session(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([question()] * (MAX_QUESTIONS + 1)))
    with pytest.raises(ProposerError, match="no question was left"):
        session(root, client, "a todo app", "", *(["an answer", ""] * MAX_QUESTIONS))


def test_feedback_is_one_more_call_that_reenters_the_shown_draft_the_drops_and_the_guards(tmp_path: Path):
    root = project(tmp_path)
    stale = drafted({"title": "Old", "criteria": [
        {"outcome": "nothing new", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "a new module", "anchor": {"kind": "file_exists", "path": "src/new.py"}},
        {"outcome": "it is VERIFIED", "anchor": {"kind": "file_exists", "path": "src/other.py"}},
    ]})
    client = ScriptedClient(stale, drafted())
    approved, terminal = session(root, client, "a todo app", "", "drop the old phase", "y")
    assert approved is not None and len(client.calls) == 2
    second = client.calls[1]["messages"]
    assert second[2]["role"] == "assistant"
    assert "- guard: `src/app.py` exists: nothing new" in second[2]["content"]
    assert "`src/new.py` exists: a new module" in second[2]["content"]
    assert "dropped by the checker: 1.3: outcome " in second[2]["content"]
    assert "kept as a guard (already true today, not progress): 1.1 nothing new" in second[2]["content"]
    assert second[3] == {"role": "user", "content": "drop the old phase"}
    # The person is shown the line by its own sentence, why in plain words,
    # and what to do (decided 2026-10-26); the model's words above are unchanged.
    at = terminal.said.index(draft.LEFT_TITLE)
    assert terminal.said[at + 1 : at + 3] == [
        '  1.3  "it is VERIFIED": its sentence carries a verdict word (VERIFIED)',
        "  To keep it, type what to change at the question below, or add it to",
    ]
    assert not any(line.startswith("dropped ") for line in terminal.said)
    assert guards_head(1) in terminal.said


def test_no_and_enter_and_end_of_input_each_write_nothing(tmp_path: Path):
    root = project(tmp_path)
    for answers in (("a todo app", "", "n"), ("a todo app", "", ""), ("a todo app", "")):
        approved, terminal = session(root, ScriptedClient(drafted()), *answers)
        assert approved is None
        assert "Not written; the scaffold stays." in terminal.said


def test_an_empty_description_makes_no_call(tmp_path: Path):
    root = project(tmp_path)
    for answers in ((), ("",), ("   ", "")):
        client = ScriptedClient(drafted())
        approved, terminal = session(root, client, *answers)
        assert approved is None and client.calls == [] and terminal.announced == []
        assert terminal.said[-1] == "Nothing to draft from; the scaffold stays."


def test_a_pasted_paragraph_is_read_until_the_empty_line(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(drafted())
    session(root, client, "line one", "line two", "", "y")
    assert client.calls[0]["messages"][1]["content"].startswith("# what you described\nline one\nline two\n")


def test_an_empty_first_line_of_the_description_is_asked_again_once(tmp_path: Path):
    # Enter pressed at the description prompt without typing ended three
    # trials of 2026-10-12 in silence: now it is said and asked once more.
    root = project(tmp_path)
    client = ScriptedClient(drafted())
    approved, terminal = session(root, client, "", "a todo app", "", "y")
    assert approved is not None
    assert terminal.said.count(draft.AGAIN[0]) == 1
    assert terminal.prompts[:3] == ["> ", "> ", f"{screen.FINISH}\n{screen.CONTINUE}"]
    assert client.calls[0]["messages"][1]["content"].startswith("# what you described\na todo app\n")
    # The second empty line is the answer: nothing to draft from, no call.
    client = ScriptedClient(drafted())
    approved, terminal = session(root, client, "", "")
    assert approved is None and client.calls == []
    assert terminal.said[-4:] == [*draft.AGAIN, "Nothing to draft from; the scaffold stays."]
    # A question's answer is not asked again: an empty answer means draft now.
    client = ScriptedClient(question(), drafted())
    approved, terminal = session(root, client, "a todo app", "", "", "y")
    assert approved is not None and terminal.said.count(draft.AGAIN[0]) == 0


def test_the_prompts_say_an_empty_line_ends_the_answer():
    # The review of 2026-10-25: "press Enter twice" is not how a prompt says
    # it; mail and editors say the empty line. The mechanism is unchanged.
    # Since 2026-10-26 the empty line is said once, when an answer runs to a
    # second line (`screen.FINISH`, beside the `...` mark); the intros say
    # only what Enter does at the first line, and no fixed example stands
    # under a model's question.
    lines = (*draft.DESCRIBE, *draft.AGAIN, *draft.ANSWER)
    assert not any("Enter twice" in line or "Enter alone" in line or "empty line" in line for line in lines)
    assert screen.FINISH == "  (an empty line finishes)"
    assert draft.DESCRIBE[-1] == "  Type it after the >."
    assert draft.AGAIN[-1] == "  Enter with nothing typed again ends the draft."
    assert draft.ANSWER == ("  Answer in your own words after the >; Enter with nothing typed drafts now.",)
    assert all(len(line) <= 80 for line in lines)


def test_at_the_call_cap_the_review_offers_only_yes_or_no(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([drafted()] * MAX_CALLS))
    answers = ["a todo app", ""] + ["change it"] * (MAX_CALLS - 1) + ["change it again"]
    approved, terminal = session(root, client, *answers)
    assert approved is None and len(client.calls) == MAX_CALLS
    assert terminal.prompts[-1] == draft.REVIEW_LAST
    assert terminal.prompts[-2] == draft.REVIEW
    # And the last call's schema could not have carried a question.
    assert "Question" not in client.calls[-1]["tools"][0]["function"]["parameters"]["$defs"]


def test_a_draft_that_survives_nothing_offers_a_revision_or_stops(tmp_path: Path):
    root = project(tmp_path)
    nothing = drafted({"title": "Old", "criteria": [{"outcome": "x is VERIFIED", "anchor": {"kind": "file_exists", "path": "src/x.py"}}]})
    approved, terminal = session(root, ScriptedClient(nothing, drafted()), "a todo app", "", "name new files", "y")
    assert approved is not None
    assert draft.NOTHING_SURVIVED in terminal.said and draft.REVISE in terminal.prompts
    approved, terminal = session(root, ScriptedClient(nothing), "a todo app", "", "")
    assert approved is None and terminal.said[-1] == "The scaffold stays."


def test_a_draft_of_guards_alone_is_refused_the_same_way_and_the_model_is_told(tmp_path: Path):
    root = project(tmp_path)
    guards = drafted({"title": "Old", "criteria": [{"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}}]})
    client = ScriptedClient(guards, drafted())
    approved, terminal = session(root, client, "a todo app", "", "name new files", "y")
    assert approved is not None
    assert ALL_GUARDS in terminal.said and draft.REVISE in terminal.prompts
    assert draft.NOTHING_SURVIVED not in terminal.said
    assert ALL_GUARDS in client.calls[1]["messages"][2]["content"]
    approved, terminal = session(root, ScriptedClient(guards), "a todo app", "", "")
    assert approved is None and terminal.said[-1] == "The scaffold stays."


def test_a_provider_failure_ends_the_session_with_its_message(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(openai.APIConnectionError(request=httpx2.Request("POST", "https://openrouter.ai")))
    terminal = Terminal("a todo app", "")
    with pytest.raises(ProposerError):
        run(root, ask=terminal.ask, say=terminal.say, announce=terminal.announce, record=terminal.record, client=client, today=TODAY)
    assert terminal.announced == [MODEL] and terminal.recorded == []


WIRE = "openrouter at https://openrouter.ai/api/v1"
SOURCE = "the one key exported, OPENROUTER_API_KEY"


PRICED = "priced by the provider"
UNPRICED = "unpriced: openai sends no price and none is typed for gpt-5"


def test_the_offer_is_the_four_items_and_the_question_last_and_defaults_to_no():
    # The provider and the reason it was chosen, in the doctor's words: a key
    # exported for one provider chooses where the project's text goes, and
    # the offer said only the model (trial, 2026-10-08). Since 2026-10-24 the
    # four items of every paid question (docs/boundaries/screens.md, rule 3).
    named = f"{MODEL} on OpenRouter (https://openrouter.ai/api/v1); {SOURCE}"
    shown = draft.offer_screen(named, "priced by the provider; today $0.00 so far")
    lines = list(shown.lines())
    assert lines[0] == "samt init --draft: a model writes FINAL_RESULT.md from your description"
    assert [line.split(":")[0].strip() for line in lines[1:-1] if not line.startswith(" " * screen.COLUMN)] == list(screen.LABELS)
    text = " ".join(shown.render().split())
    assert "up to 3 questions" in text and "nothing is written without your yes; up to 8 model calls" in text
    assert f"Model: {named} " in text
    assert "Sent: your description and the project's file names and symbol names, never file contents" in text
    assert "Cost: priced by the provider; today $0.00 so far" in text
    assert lines[-1] == "Draft FINAL_RESULT.md now? Enter is no [y/N] "
    assert all(len(each) <= 80 for each in lines)
    assert offer(lambda prompt: "y", shown) is True
    assert offer(lambda prompt: "", shown) is False
    assert offer(lambda prompt: "maybe", shown) is False

    def eof(prompt: str) -> str:
        raise EOFError

    assert offer(eof, shown) is False
    # Typed with --draft, the same screen opens the session and asks nothing.
    assert draft.offer_screen(named, "c", question=False).lines()[-1].startswith("  Cost:")


def test_the_offer_says_what_an_unpriced_call_means_instead_of_promising_a_price(tmp_path: Path):
    # A second trial (2026-10-09): on a provider that sends no price, with
    # none typed, the offer still said "each call is priced before it is
    # made". It is not. Say what will happen: unpriced, and not counted
    # against any limit. The words are `ledger.price_words`'s, so the offer
    # and every other screen before a call can never disagree.
    from samt import ledger
    from samt.cli import cost_words
    from samt.trust import Consent, Price

    unpriced = ledger.Wire("openai", "gpt-5", "https://api.openai.com/v1", False)
    words = cost_words(unpriced, Consent(), ledger.today(tmp_path), price=None, most=ledger.Usage(1, 1000, 1000), each=True)
    assert words == "unpriced: openai sends no price and none is typed for gpt-5, so no limit counts it; today $0.00 so far"
    assert "priced before" not in words
    priced = cost_words(
        ledger.Wire("openrouter", MODEL, "https://openrouter.ai/api/v1", True),
        Consent(),
        ledger.today(tmp_path),
        price=Price(input_per_million=0.4, output_per_million=1.6),
        most=ledger.Usage(1, 10_000, 2_000),
        each=True,
    )
    assert priced == "at most $0.01 a call, priced by the provider; today $0.00 so far"


# --- the write -------------------------------------------------------------------------


def test_write_replaces_only_the_bytes_the_session_started_from(tmp_path: Path):
    root = bare(tmp_path)
    goal = root / FINAL_RESULT
    goal.write_bytes(b"old\n")
    write(root, "new\n", b"old\n")
    assert goal.read_bytes() == b"new\n"
    with pytest.raises(DraftError, match="changed since the draft began"):
        write(root, "newer\n", b"old\n")
    assert goal.read_bytes() == b"new\n"
    goal.unlink()
    write(root, "fresh\n", None)
    assert goal.read_bytes() == b"fresh\n"
    with pytest.raises(DraftError):
        write(root, "again\n", None)  # it exists now
    assert [p.name for p in root.iterdir() if "tmp" in p.name] == []


# --- the recorded answer to a vague description -----------------------------------


VAGUE = "make it easy to set up and sellable"
RECORD_COMMAND = "SAMT_RECORD=1 uv run pytest tests/test_draft.py -k record -s"


def vague_project(root: Path) -> Path:
    """A chatbot template with two channels and a fat .env.example: the case
    that motivated the assistant. The description names no channel and no
    number, so a model that does not guess has to ask."""
    project(root)
    (root / "src" / "channels").mkdir()
    (root / "src" / "channels" / "whatsapp.py").write_text("def handle(message):\n    pass\n", encoding="utf-8")
    (root / "src" / "channels" / "web.py").write_text("def handle(message):\n    pass\n", encoding="utf-8")
    (root / ".env.example").write_text("".join(f"KEY_{n}=\n" for n in range(14)), encoding="utf-8")
    return root


@pytest.mark.skipif(not os.environ.get("SAMT_RECORD"), reason=f"recording is opt-in: {RECORD_COMMAND}")
def test_record_fixture(tmp_path: Path):
    """One live call with the vague description; the answer is written to
    the fixture. The payload must not carry the key."""
    from samt.proposer import make_client

    if not os.environ.get(KEY_ENV):
        pytest.skip(f"{KEY_ENV} is not set")
    root = vague_project(tmp_path)
    request = build_request(VAGUE, (), outline(root), model=MODEL, runner=detect_runner(root), questions_left=True)
    completion = make_client().chat.completions.create(**chat_completion_body(request))
    text = json.dumps(completion.model_dump(mode="json"), indent=2) + "\n"
    assert "sk-or" not in text
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(text, encoding="utf-8", newline="\n")


@needs_fixture
def test_a_vague_description_gets_a_question_not_a_guess(tmp_path: Path):
    recorded = ChatCompletion.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    reply = parse_reply(recorded, questions_left=True)
    assert reply.turn.kind == "question", reply.turn
    assert reply.turn.text.strip().endswith("?")
    # The answer re-enters as text and the session still ends in a draft.
    root = vague_project(tmp_path)
    approved, terminal = session(root, ScriptedClient(recorded, drafted()), VAGUE, "", "three values, web only", "", "y")
    assert approved is not None
    assert f"samt asks: {reply.turn.text}" in terminal.said


# --- boundaries --------------------------------------------------------------------------

SRC = Path(__file__).resolve().parent.parent / "src" / "samt"


def test_draft_reaches_the_provider_only_through_the_proposer():
    source = (SRC / "draft.py").read_text(encoding="utf-8")
    assert "import openai" not in source
    assert "chat.completions" not in source
    assert "make_client" not in source


def test_no_module_but_the_cli_imports_draft():
    for path in SRC.glob("*.py"):
        if path.name in ("cli.py", "draft.py"):
            continue
        source = path.read_text(encoding="utf-8")
        assert "samt.draft" not in source and "import draft" not in source, path.name


def test_importing_draft_pulls_in_neither_the_verifier_the_report_nor_history(isolated_env):
    code = (
        "import sys, samt.draft\n"
        "print(sorted(m for m in sys.modules if m.startswith('samt.')))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=isolated_env, check=True)
    loaded = json.loads(result.stdout.replace("'", '"'))
    assert "samt.draft" in loaded and "samt.proposer" in loaded
    for forbidden in ("samt.verifier", "samt.report", "samt.history", "samt.cli", "samt.watch", "samt.chat", "samt.server"):
        assert forbidden not in loaded, loaded


def test_importing_init_still_pulls_in_no_model():
    for module in list(sys.modules):
        if module in ("openai", "samt.init", "samt.proposer", "samt.draft") or module.startswith("openai."):
            del sys.modules[module]
    import samt.init  # noqa: F401

    assert "openai" not in sys.modules and "samt.proposer" not in sys.modules and "samt.draft" not in sys.modules


def test_the_fake_client_shape_is_what_the_session_uses(tmp_path: Path):
    # `FakeClient` (one answer, every call) drives the CLI tests; the session
    # must accept it where it accepts `ScriptedClient`.
    root = project(tmp_path)
    approved, _ = session(root, FakeClient(drafted()), "a todo app", "", "y")  # type: ignore[arg-type]
    assert approved is not None


# --- the CLI: samt init --write [--draft] ------------------------------------------


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


@pytest.fixture
def no_tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")


def scaffolded(root: Path) -> Path:
    """Both files created by init, off a terminal, so nothing was asked."""
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert SCAFFOLD_MARK in (root / FINAL_RESULT).read_text(encoding="utf-8")
    return root


def price_lines(stderr: str) -> list[str]:
    """The line before each call of a session after its first: the screen
    that opens the session (`draft.OFFER_TITLE`) prices the first."""
    return [line for line in stderr.splitlines() if line.startswith(f"samt: calling {MODEL}: call ")]


def test_draft_without_write_refuses_before_anything_is_written(tmp_path: Path, tty, keyed):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--draft"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "pass --write with it" in result.stderr
    assert listing(root) == before


def test_draft_off_a_terminal_refuses_before_anything_is_written(tmp_path: Path, no_tty, keyed):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "run it at a terminal" in result.stderr
    assert listing(root) == before


def test_draft_without_a_key_refuses_before_anything_is_written(tmp_path: Path, tty):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    # The one no-key message every paid door prints (screen.SAID), first.
    lines = result.stderr.splitlines()
    assert lines[0] == "samt: no key for OpenRouter: none in the environment and none stored"
    assert lines[1] == f"  run `samt setup {root}` at a terminal to store one, or set {KEY_ENV}"
    assert listing(root) == before


def test_draft_over_a_goal_you_wrote_refuses_before_anything_is_written(tmp_path: Path, tty, keyed, monkeypatch):
    root = project(tmp_path)
    (root / FINAL_RESULT).write_text("# goal\n\n## Phase 1 — Storage\n- `src/store.py` exists\n", encoding="utf-8")
    before = listing(root)
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "criteria you wrote" in result.stderr and "later step" in result.stderr
    assert listing(root) == before and client.calls == []


def test_draft_replaces_the_scaffold_on_a_yes_prices_every_call_and_records_it(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    # No to setup (offered first), then the description, its end, the review's yes.
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\n\ny\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert len(client.calls) == 1
    # Typed: the screen opens the session before the description is asked,
    # and prices its one call; no call after it, so no line of its own.
    lines = result.stderr.splitlines()
    assert lines[0] == draft.OFFER_TITLE and price_lines(result.stderr) == []
    assert items_of(result.stderr)["Model"].startswith(f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1); ")
    text = (root / FINAL_RESULT).read_text(encoding="utf-8")
    assert "Drafted by `samt init --draft`" in text and SCAFFOLD_MARK not in text
    assert parse_final_result(text)[0].criteria == [
        "`src/store.py` exists: items survive a restart",
        "`pytest tests/test_store.py` passes: the store round-trips an item",
    ]
    assert "Done" not in text.split("-->")[1]
    # The outcome is the goal file's row under Created; no "edit" step under
    # Next: the goal is written (the plan, step 3).
    assert f"{FINAL_RESULT} 1 phase, 2 criteria, from your description" in " ".join(result.stderr.split())
    after_next = result.stderr.split("\nNext\n")[-1]
    assert "1.  samt setup" in after_next and "edit" not in after_next
    entries, skipped = ledger.read(root)
    assert skipped == 0 and [entry.kind for entry in entries] == ["draft"]
    assert entries[0].source == "cli" and entries[0].model == MODEL and entries[0].tokens == {"in": 1, "out": 1}
    assert not (root / ".samt").exists()
    # The scaffold step said nothing about leaving the goal as it is.
    assert f"{FINAL_RESULT} exists; left as it is" not in result.stderr
    # A second --draft now refuses: the goal is yours.
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="again\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT and "criteria you wrote" in result.stderr
    assert len(client.calls) == 1


def test_a_drafted_guard_is_written_and_said_in_the_users_words(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    use_client(monkeypatch, FakeClient(drafted({"title": "Storage", "criteria": [
        {"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "items survive a restart", "anchor": {"kind": "file_exists", "path": "src/store.py"}},
    ]})))
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\n\ny\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert parse_final_result((root / FINAL_RESULT).read_text(encoding="utf-8"))[0].criteria == [
        "guard: `src/app.py` exists: the app has a store",
        "`src/store.py` exists: items survive a restart",
    ]
    assert guards_head(1) in result.stdout and "  - the app has a store" in result.stdout and GUARDS_TAIL in result.stdout
    assert f"{FINAL_RESULT} 1 phase, 1 criterion, 1 guard, from your description" in " ".join(result.stderr.split())


def test_a_question_round_trips_through_the_terminal_and_each_call_is_priced(tmp_path: Path, tty, keyed, monkeypatch):
    root = project(tmp_path)
    use_client(monkeypatch, ScriptedClient(question(), drafted()))
    result = runner.invoke(
        init_app, [str(root), "--write"], input="n\ny\na todo app\n\nno, web only\n\ny\n"
    )
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt asks: Is Telegram part of the goal?" in result.stdout
    # The offer priced the first call; the second has its own line, before it.
    assert draft.OFFER_TITLE in result.stdout
    [line] = price_lines(result.stderr)
    assert line.startswith(f"samt: calling {MODEL}: call 2 of at most 8; priced by the provider")
    entries, _ = ledger.read(root)
    assert [entry.kind for entry in entries] == ["draft", "draft"]
    assert "Drafted by" in (root / FINAL_RESULT).read_text(encoding="utf-8")


def test_the_offer_appears_at_a_terminal_with_a_key_and_defaults_to_no(tmp_path: Path, tty, keyed, monkeypatch):
    root = project(tmp_path)
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert draft.OFFER_TITLE in result.stdout and "Draft FINAL_RESULT.md now? Enter is no [y/N] " in result.stdout
    assert f"{WIRE.split(' at ')[1]}); {SOURCE}" in " ".join(result.stdout.split())
    assert client.calls == [] and price_lines(result.stderr) == []
    assert SCAFFOLD_MARK in (root / FINAL_RESULT).read_text(encoding="utf-8")
    # Setup is offered first, so a key it stores is there when the draft is offered.
    assert result.stdout.index(SETUP_OFFER.strip()) < result.stdout.index(draft.OFFER_TITLE)
    assert f"  1.  edit {FINAL_RESULT}" in result.stderr.splitlines() and "  2.  samt setup" in result.stderr
    assert ledger.read(root)[0] == []


def test_a_no_at_review_keeps_the_scaffold_and_still_offers_setup(tmp_path: Path, tty, keyed, monkeypatch):
    root = project(tmp_path)
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\ny\na todo app\n\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert len(client.calls) == 1 and price_lines(result.stderr) == [] and draft.OFFER_TITLE in result.stdout
    assert SCAFFOLD_MARK in (root / FINAL_RESULT).read_text(encoding="utf-8")
    assert "Not written; the scaffold stays." in result.stdout
    assert SETUP_OFFER.strip() in result.stdout
    assert [entry.kind for entry in ledger.read(root)[0]] == ["draft"]  # the call happened; it is recorded


def test_with_a_key_but_no_model_the_offer_is_the_one_message_and_no_description_is_asked(tmp_path: Path, tty, monkeypatch):
    # the plan, Part 3: GEMINI_API_KEY exported for another
    # program, nothing stored, no setup. Before: the offer named `(no model:
    # set SAMT_MODEL)` as the model and asked for the description before
    # refusing. Now the message, nothing asked, the scaffold kept; typed
    # with --draft, exit 2 as any model failure, the files created kept.
    root = project(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test")
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert f"samt: this folder is not set up for samt: run `samt setup {root}`" in result.stderr.splitlines()
    assert "  a key for Google Gemini is in the environment; no model is chosen for this folder" in result.stderr.splitlines()
    assert draft.OFFER_TITLE not in result.output and "(no model" not in result.output
    assert client.calls == [] and price_lines(result.stderr) == []
    assert SCAFFOLD_MARK in (root / FINAL_RESULT).read_text(encoding="utf-8")
    other = project(tmp_path / "other")
    result = runner.invoke(init_app, [str(other), "--write", "--draft"], input="n\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert f"samt: this folder is not set up for samt: run `samt setup {other}`" in result.stderr.splitlines()
    assert "nothing written" in result.stderr and "Describe" not in result.stdout
    assert client.calls == [] and (other / FINAL_RESULT).exists() and (other / "PROJECT_STATE.md").exists()


def test_without_a_key_the_offer_is_one_line_that_names_the_flag(tmp_path: Path, tty):
    root = project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stderr.splitlines()
    assert "  no key, so no draft; samt setup stores one, then samt init --write --draft" in lines
    assert lines.index("Next") < lines.index("  no key, so no draft; samt setup stores one, then samt init --write --draft")
    assert "Draft FINAL_RESULT.md" not in result.stdout
    assert SETUP_OFFER.strip() in result.stdout


def test_off_a_terminal_nothing_about_the_draft_is_said_or_asked(tmp_path: Path, no_tty, keyed, monkeypatch):
    root = project(tmp_path)
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Draft" not in result.stdout and "draft" not in result.stderr
    assert client.calls == []


def test_a_provider_failure_is_exit_2_with_the_files_created_and_the_scaffold_kept(tmp_path: Path, tty, keyed, monkeypatch):
    root = project(tmp_path)
    use_client(monkeypatch, FakeClient(error=status_error(429)))
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert (root / FINAL_RESULT).exists() and (root / "PROJECT_STATE.md").exists()
    assert SCAFFOLD_MARK in (root / FINAL_RESULT).read_text(encoding="utf-8")
    assert "nothing written" in result.stderr
    assert draft.OFFER_TITLE in result.stderr.splitlines()  # priced before the call that failed


def test_both_files_existing_is_still_nothing_to_do_without_the_flag(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")  # no to the note for the agent
    assert result.exit_code == EXIT_OK
    assert f"samt: {FINAL_RESULT} and PROJECT_STATE.md: nothing to do" in result.stderr.splitlines() and client.calls == []
    assert not (root / "AGENTS.md").exists()


def test_a_scaffold_that_changes_mid_session_is_not_replaced(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    goal = root / FINAL_RESULT

    class Meddling(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            goal.write_text("# goal\n\n## Phase 1 — Mine\n- `src/mine.py` exists\n", encoding="utf-8")
            return super().create(**kwargs)

    use_client(monkeypatch, Meddling(drafted()))
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "changed since the draft began" in result.stderr
    assert goal.read_text(encoding="utf-8").startswith("# goal\n")
