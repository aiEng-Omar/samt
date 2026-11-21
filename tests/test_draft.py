"""The goal assistant (`samt init --draft`, `draft.py`), offline.

What these pin: a criterion cannot reach the file as prose (the wire schema
has no such shape); nothing the snapshot already satisfies survives the gate
(a goal made of what exists checks nothing); commands are quoted from the
manifest; every call is announced before and recorded after; nothing is
written without a typed yes; and the module reaches the provider only through
the proposer. The recorded fixture (`tests/fixtures/draft/vague.json`) is a
real answer to a vague description; every other model answer here is scripted.
"""

import hashlib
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
    Principle,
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
from samt.loader import FINAL_RESULT, parse_final_result, parse_principles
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
PROMPT_FILE = FIXTURE.with_suffix(".prompt")
"""Beside the fixture, written when it is recorded: the digest of the
prompt it was recorded on (`prompt_digest`)."""


def prompt_digest() -> str:
    """What a draft recording was made on: the system prompt, the runner's
    part, the tool's description and its four schemas. A recording stored
    with another digest is the answer to a prompt that no longer exists, so
    its replay is skipped by name until it is recorded again (step 4 of
    the plan), never mended by editing it."""
    parts = [
        draft.SYSTEM,
        draft.RUNNER,
        draft.TOOL_DESCRIPTION,
        *(
            json.dumps(tool_schema(runner=runner, questions_left=left), sort_keys=True)
            for runner in (False, True)
            for left in (False, True)
        ),
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


STALE = (
    "recorded on an earlier prompt (a line to reach is false today, 2026-11-21); "
    "paid to re-record: "
    "SAMT_RECORD=1 uv run pytest tests/test_draft.py -k test_record_fixture -s"
)
needs_fixture = pytest.mark.skipif(
    not FIXTURE.exists() or not PROMPT_FILE.exists() or PROMPT_FILE.read_text(encoding="utf-8").strip() != prompt_digest(),
    reason=STALE,
)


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


NAMED = "the thing the person asked for"
"""What every scripted line covers unless a test says otherwise, so a test
of something else never meets a behaviour drop or an uncovered one."""


def criterion(outcome: str = "items survive a restart", covers: str = NAMED, **anchor: Any) -> DraftCriterion:
    kind = anchor.get("kind", "file_exists")
    if kind == "file_exists":
        made: Any = FileAnchor(kind="file_exists", path=anchor.get("path", "src/store.py"))
    elif kind == "contains":
        made = SymbolAnchor(kind="contains", path=anchor.get("path", "src/store.py"), symbol=anchor.get("symbol", "def save"))
    else:
        made = CommandAnchor(kind="test_passes", argv=list(anchor.get("argv", ["pytest", "tests/test_store.py"])))
    return DraftCriterion(covers=covers, outcome=outcome, anchor=made)


def a_draft(
    *phases: tuple[str, list[DraftCriterion]],
    behaviours: list[str] | None = None,
    principles: tuple[tuple[str, str], ...] = (),
) -> Draft:
    """A draft whose behaviours are, unless given, every line's `covers`;
    each principle a `(name, rule)`."""
    if behaviours is None:
        behaviours = list(dict.fromkeys(c.covers for _, crit in phases for c in crit)) or [NAMED]
    return Draft(
        kind="draft",
        behaviours=behaviours,
        principles=[Principle(name=name, rule=rule) for name, rule in principles],
        phases=[DraftPhase(title=title, criteria=crit) for title, crit in phases],
    )


def payload(turn: dict[str, Any]) -> dict[str, Any]:
    return {"turn": turn}


def question(text: str = "Is Telegram part of the goal?") -> ChatCompletion:
    return tool_call(payload({"kind": "question", "text": text}), name=TOOL_NAME)


def drafted(
    *phases: dict[str, Any], behaviours: list[str] | None = None, principles: tuple[tuple[str, str], ...] = ()
) -> ChatCompletion:
    """A scripted draft on the wire; as `a_draft`, a line without `covers`
    covers `NAMED` and the behaviours are every line's `covers`; each
    principle a `(name, rule)`."""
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
    phases = tuple(
        {**phase, "criteria": [{"covers": NAMED, **c} for c in phase["criteria"]]} for phase in phases
    )
    if behaviours is None:
        behaviours = list(dict.fromkeys(c["covers"] for phase in phases for c in phase["criteria"])) or [NAMED]
    said = [{"name": name, "rule": rule} for name, rule in principles]
    turn = {"kind": "draft", "behaviours": behaviours, "principles": said, "phases": list(phases)}
    return tool_call(payload(turn), name=TOOL_NAME)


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
    assert len(objects) == 10  # the root and the nine definitions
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


def test_a_criterion_on_the_wire_is_an_outcome_plus_one_anchor_and_the_behaviour_it_covers():
    schema = tool_schema(runner=True, questions_left=True)
    assert sorted(schema["$defs"]["DraftCriterion"]["properties"]) == ["anchor", "covers", "outcome"]
    assert schema["$defs"]["DraftCriterion"]["properties"]["covers"]["type"] == "string"
    kinds = [schema["$defs"][name]["properties"]["kind"]["const"] for name in ("FileAnchor", "SymbolAnchor", "CommandAnchor")]
    assert kinds == ["file_exists", "contains", "test_passes"]


def test_a_draft_on_the_wire_lists_the_behaviours_named_and_the_principles():
    """Cause 1 and 3 of the plan: nothing listed what the
    person named, and nothing had room for a principle."""
    schema = tool_schema(runner=False, questions_left=True)
    draft_schema = schema["$defs"]["Draft"]
    assert list(draft_schema["properties"]) == ["kind", "behaviours", "principles", "phases"]
    assert draft_schema["properties"]["behaviours"] == {"items": {"type": "string"}, "minItems": 1, "title": "Behaviours", "type": "array"}
    assert draft_schema["properties"]["principles"]["items"] == {"$ref": "#/$defs/Principle"}
    assert "minItems" not in draft_schema["properties"]["principles"]
    # A principle is a name and the rule a change would break (item 2 of
    # the plan): two strings, nothing else.
    principle = schema["$defs"]["Principle"]
    assert list(principle["properties"]) == ["name", "rule"]
    assert all(principle["properties"][key]["type"] == "string" for key in ("name", "rule"))


def test_the_declaration_is_listed_first_and_the_existence_check_last():
    """Cause 2: file_exists stood first in the union and in the prompt."""
    criterion_schema = tool_schema(runner=True, questions_left=True)["$defs"]["DraftCriterion"]
    order = [branch["$ref"].removeprefix("#/$defs/") for branch in criterion_schema["properties"]["anchor"]["anyOf"]]
    assert order == ["SymbolAnchor", "PairedAnchor", "CommandAnchor", "FileAnchor"]
    system = build_request("x", (), "", model=MODEL, runner=None, questions_left=True)["system"]
    assert system.index("- contains:") < system.index("- file_exists:")
    assert "never for a source file" in system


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
    assert "uv run pytest (uv.lock is there)" in request["system"]
    assert "['uv', 'run', 'pytest']" in request["system"]
    assert request["system"].index("- test_checks:") < request["system"].index("- test_passes:")


@pytest.mark.parametrize("runner", [None, UV_PYTEST])
def test_the_prompt_quotes_nothing_in_backticks_and_says_why_an_outcome_has_none(runner):
    """Cause 4: the prompt put code in backticks and never said the rule, so
    a model copying it lost the line."""
    request = build_request("x", (), "", model=MODEL, runner=runner, questions_left=True)
    assert "`" not in request["system"]
    assert "Write it without backticks" in request["system"]
    for name in ("FileAnchor", "SymbolAnchor", "DraftCriterion", "Draft"):
        assert "`" not in tool_schema(runner=True, questions_left=True)["$defs"][name].get("description", ""), name
    assert "no backticks" in tool_schema(runner=True, questions_left=True)["$defs"]["DraftCriterion"]["description"]


def test_the_prompt_asks_for_each_behaviour_named_and_puts_a_constraint_in_principles():
    """Causes 1-3: the prompt asked for one location line per phase, never
    per behaviour, never said what an answer naming files is for, and never
    said the word principle."""
    system = build_request("x", (), "", model=MODEL, runner=None, questions_left=True)["system"]
    assert "location of the work" not in system
    assert "at least one criterion per behaviour" in system
    assert "cover every behaviour named" in system and "Never pad." in system
    assert "An answer that names files says where the anchors go" in system
    assert "never a criterion, so it is never part of an outcome" in system
    assert "never a question" in system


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
    approved, terminal = session(root, ScriptedClient(drafted(*existing.model_dump()["phases"])), "a todo app", "")
    assert approved is None
    # Enter at the refusal is its mark, `c`: what is still to build; nothing typed stops.
    assert draft.REFUSED_TITLES[ALL_GUARDS] in terminal.said and terminal.prompts[-1] == "> "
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


def test_a_full_phase_is_split_and_a_guard_counts_like_any_line(tmp_path: Path):
    """The walkthrough of 2026-11-10: a fifth behaviour was dropped because a
    phase keeps four lines. It is split into phases instead, in order."""
    root = project(tmp_path)
    crowded = a_draft(
        ("Storage", [
            *(criterion(f"thing {n} works", kind="file_exists", path="src/app.py") for n in range(MAX_PER_PHASE)),
            criterion("something new", kind="file_exists", path="src/new.py"),
        ]),
    )
    admitted = admit(crowded, root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.guards) == MAX_PER_PHASE and admitted.checks == 1
    assert admitted.dropped == ()
    assert [(phase.title, len(phase.lines)) for phase in admitted.phases] == [("Storage", MAX_PER_PHASE), ("Storage, part 2", 1)]
    assert admitted.split == (("Storage", MAX_PER_PHASE + 1, 2),)
    assert " ".join(draft.split_lines(admitted)) == (
        f'"Storage" had 5 lines, more than the {MAX_PER_PHASE} a phase keeps: written as 2 phases, in order.'
    )


def test_the_review_lists_the_guards_in_the_users_sentences_never_a_path(tmp_path: Path):
    root = project(tmp_path)
    half = drafted({"title": "Storage", "criteria": [
        {"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "an item can be saved", "anchor": {"kind": "contains", "path": "src/app.py", "symbol": "def save"}},
        {"outcome": "items survive a restart", "anchor": {"kind": "file_exists", "path": "src/store.py"}},
    ]})
    approved, terminal = session(root, ScriptedClient(half), "a todo app", "y")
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
    shown = terminal.said.index("Phase 1 — Storage")
    assert shown < at and terminal.prompts[-1] == f"{draft.CHOICE} Enter is n: "
    assert terminal.said[shown + 1] == "  1.1  guard: `src/app.py` exists: the app has a store"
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
            criterion("   "),
            criterion("works with tox installed"),  # a file criterion that reads as a command result
            criterion("works with tox installed", kind="test_passes", argv=["uv", "run", "pytest", "tests/test_tox.py"]),
        ]),
    )
    admitted = admit(shapes, root=root, snapshot_text=outline(root), runner=UV_PYTEST)
    assert admitted.phases == (Kept("Words", ("`uv run pytest tests/test_tox.py` passes: works with tox installed",)),)
    reasons = [line.split(": ", 1)[1] for line in admitted.dropped[:5]]
    assert reasons == [
        "outcome spans more than one line",
        "outcome is a TODO placeholder",
        "outcome carries a verdict word (VERIFIED)",
        "outcome is empty",
        "reads as a command result, so a file criterion would wait for a command that never runs; "
        "keep command words out of the outcome",
    ]


def test_backticks_are_removed_from_the_persons_words_and_the_line_is_kept(tmp_path: Path):
    """Cause 4: a whole criterion was lost to two characters. Removed from an
    outcome, a title, a behaviour and a principle; the rest of the rules then
    run on what is left."""
    root = project(tmp_path)
    quoted = a_draft(
        ("The `store`", [
            criterion("uses `Redis`  and `notes/store.py`", covers="save a `note`"),
            criterion("the store is `VERIFIED`", covers="save a note"),
        ]),
        behaviours=["save a `note`"],
        principles=(("Works `offline`", "it makes no `network` request"),),
    )
    admitted = admit(quoted, root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == (Kept("The store", ("`src/store.py` exists: uses Redis and notes/store.py",)),)
    assert admitted.dropped == ("1.2: outcome carries a verdict word (VERIFIED)",)
    assert admitted.principles == ("Works offline: it makes no network request.",)
    assert admitted.uncovered == ()


def test_a_cleaned_outcome_naming_a_second_file_leaves_the_lines_anchors_unchanged(tmp_path: Path):
    """What removing backticks could change: a bare path or symbol left in
    an outcome. The goal's readers still find the one anchor and no command."""
    root = project(tmp_path)
    line = criterion("`src/cli.py` calls `def load` from `src/app.py`", kind="contains", path="src/store.py", symbol="def load")
    admitted = admit(a_draft(("Store", [line])), root=root, snapshot_text=outline(root), runner=None)
    [[kept]] = [phase.lines for phase in admitted.phases]
    assert kept == "`src/store.py` defines `def load`: src/cli.py calls def load from src/app.py"
    assert symbol_anchors(kept) == [(PurePosixPath("src/store.py"), "def load")]
    assert quoted_commands(kept) == [] and not command_shaped(kept)


@pytest.mark.parametrize(
    "outcome",
    [
        "What maximum note length, in characters, should the CLI allow?",  # run2's notes-new, 2026-10-27
        "هل تعمل الأداة دون اتصال بالإنترنت؟",
        "最大の長さは？",
        "Does it `work`?  ",
    ],
)
def test_an_outcome_that_is_a_question_is_dropped_and_said(tmp_path: Path, outcome: str):
    root = project(tmp_path)
    admitted = admit(a_draft(("Notes", [criterion(outcome), criterion("a note can be added", path="src/n.py")])), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.dropped == ("1.1: outcome is a question",)
    [(where, words)] = admitted.left
    assert where == "1.1" and words.endswith(": its sentence is a question")


def test_a_question_mark_inside_an_outcome_is_not_a_question(tmp_path: Path):
    root = project(tmp_path)
    admitted = admit(a_draft(("Notes", [criterion("delete asks 'sure?' before it removes a note")])), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.dropped == ()


def test_a_line_that_covers_nothing_named_is_kept_said_and_covers_nothing(tmp_path: Path):
    """Cause 1: nothing tied a criterion to what the person named. A line
    whose covers is none of the behaviours is kept and said -- a weaker
    line, never a lost one: on 2026-10-28 dropping it cost converter run1
    every conversion line, its covers having drifted from the list."""
    root = project(tmp_path)
    lines = [
        criterion("a note can be added", covers="`Add` a  NOTE", path="src/a.md"),
        criterion("notes are exported", covers="export notes", path="src/b.md"),
    ]
    admitted = admit(a_draft(("Notes", lines), behaviours=["add a note", "list notes"]), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.phases == (Kept("Notes", ("`src/a.md` exists: a note can be added", "`src/b.md` exists: notes are exported")),)
    assert admitted.dropped == () and admitted.left == ()
    assert admitted.unnamed == (("1.2", "notes are exported", "export notes"),)
    assert admitted.uncovered == ("list notes",)
    shown = draft.unnamed_lines(admitted, last=False)
    assert shown[:2] == [draft.UNNAMED_TITLE, '  1.2  "notes are exported"']
    assert "Kept as written; c says what it should check." in " ".join(" ".join(shown).split())
    assert draft.unnamed_lines(Admitted((), ()), last=False) == []


def test_a_line_that_covers_nothing_named_is_told_to_the_model_on_a_revision(tmp_path: Path):
    root = project(tmp_path)
    drifted = drafted(
        {"title": "Notes", "criteria": [{"covers": "export notes", "outcome": "notes are exported", "anchor": {"kind": "file_exists", "path": "docs/export.md"}}]},
        behaviours=["add a note"],
    )
    client = ScriptedClient(drifted, drafted())
    approved, terminal = session(root, client, "a notes app", "c", "cover the right thing", "y")
    assert approved is not None
    assert draft.UNNAMED_TITLE in terminal.said
    told = client.calls[1]["messages"][2]["content"]
    assert f'{draft.COVERS_NOTHING} (covers "export notes", which is none of the behaviours listed; kept): 1.1 notes are exported' in told
    assert "`docs/export.md` exists: notes are exported" in told


def test_a_behaviour_no_kept_line_covers_is_said_and_a_guard_covers(tmp_path: Path):
    root = project(tmp_path)  # src/app.py defines class Store and def save
    named = ["add a note", "save a note", "search notes by a word", "list notes"]
    lines = [
        criterion("a note can be added", covers="add a note", kind="contains", path="src/notes.py", symbol="def add"),
        criterion("a note can be saved", covers="save a note", kind="contains", path="src/app.py", symbol="def save"),
        criterion("notes are listed", covers="list notes", kind="contains", path="src/notes.py", symbol="def `list`"),
    ]
    admitted = admit(a_draft(("Notes", lines), behaviours=named), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.guards == (("1.2", "a note can be saved"),)
    assert admitted.dropped == ("1.3: symbol contains a backtick",)
    assert admitted.uncovered == ("search notes by a word", "list notes")
    shown = draft.uncovered_lines(admitted, last=False)
    assert shown[:3] == [f"{draft.UNCOVERED_MANY}:", "    - search notes by a word", "    - list notes"]
    one = Admitted((), (), uncovered=("search notes by a word",))
    assert draft.uncovered_lines(one, last=True) == [
        f"{draft.UNCOVERED_ONE}: search notes by a word",
        "  To check it, add a line for it to FINAL_RESULT.md yourself after the draft is",
        "  written.",
    ]
    assert draft.uncovered_lines(Admitted((), ()), last=False) == []


def test_a_behaviour_whose_words_fail_is_not_shown_but_its_line_still_covers_it(tmp_path: Path):
    root = project(tmp_path)
    lines = [criterion("a note can be added", covers="add a VERIFIED note", path="src/a.py")]
    admitted = admit(a_draft(("Notes", lines), behaviours=["add a VERIFIED note", "two\nlines"]), root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.phases) == 1 and admitted.uncovered == ()
    assert admitted.dropped == ("behaviour 1: carries a verdict word (VERIFIED)", "behaviour 2: spans more than one line")


def test_principles_are_capped_cleaned_and_written_as_the_preambles_bullets(tmp_path: Path):
    """Cause 3: the wire and the file had nowhere to put a principle, so a
    drafted goal always had none for `samt agents` to read."""
    root = project(tmp_path)
    given = (
        ("Works offline", "It makes no network request."),
        ("No account", "it stores no password or user record"),
        ("works offline.", "nothing leaves this machine"),
        ("It is VERIFIED", "it is checked"),
        ("Runs on Windows", "it calls nothing only POSIX has"),
        ("MIT licence", "every file it ships carries the MIT header"),
        ("No telemetry", "it sends no usage data anywhere"),
        ("One more", "it has one more rule"),
    )
    admitted = admit(a_draft(("Notes", [criterion()]), principles=given), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.principles == (
        "Works offline: it makes no network request.",
        "No account: it stores no password or user record.",
        "Runs on Windows: it calls nothing only POSIX has.",
        "MIT licence: every file it ships carries the MIT header.",
        "No telemetry: it sends no usage data anywhere.",
    )
    assert admitted.rules[0] == ("Works offline", "it makes no network request")
    assert admitted.dropped == (
        "principle 4: name carries a verdict word (VERIFIED)",
        f"principle 8: over the cap of {draft.MAX_PRINCIPLES} principles",
    )
    text = render(admitted, "demo", TODAY)
    assert parse_principles(text) == list(admitted.principles)
    assert parse_final_result(text)[0].criteria == ["`src/store.py` exists: items survive a restart"]
    assert text.index("- Works offline") > text.index("-->") and text.index("- No telemetry") < text.index("## Phase 1")
    assert "principle" in text.split("-->")[0]
    assert parse_principles(render(Admitted((Kept("A", ("`src/a.py` exists: a",)),), ()), "demo", TODAY)) == []


@pytest.mark.parametrize(
    ("name", "rule", "dropped", "said"),
    [
        ("Works offline", "  ", "rule is empty", "it says no rule"),
        ("Works offline", "does it ever go online?", "rule is a question", "its rule is a question"),
        ("Works offline", "The app works offline.", "rule repeats the name", "only repeats its name"),
        ("No accounts", "it must always have no accounts", "rule repeats the name", "only repeats its name"),
    ],
)
def test_a_principle_whose_rule_is_empty_a_question_or_its_name_again_is_dropped_and_said(
    tmp_path: Path, name: str, rule: str, dropped: str, said: str
):
    """Item 2 of the plan: "Works offline." gave the
    scope specialist nothing to hold a fetch with a cached fallback to. A
    principle is kept only with a rule a change could break."""
    root = project(tmp_path)
    admitted = admit(a_draft(("Notes", [criterion()]), principles=((name, rule),)), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.principles == () and admitted.rules == ()
    assert admitted.dropped == (f"principle 1: {dropped}",)
    [(where, words)] = admitted.left
    assert where == "principle 1" and words.startswith(f'"{name}": ') and said in words
    assert said in " ".join(draft.left_lines(admitted, last=False))


def test_a_principle_is_written_as_its_name_and_rule_and_read_back_as_one(tmp_path: Path):
    root = project(tmp_path)
    given = (("Works offline", "it makes no network request, and nothing it does leaves this machine"),)
    admitted = admit(a_draft(("Notes", [criterion()]), principles=given), root=root, snapshot_text=outline(root), runner=None)
    text = render(admitted, "demo", TODAY)
    assert "- Works offline: it makes no network request, and nothing it does leaves this machine.\n" in text
    assert parse_principles(text) == ["Works offline: it makes no network request, and nothing it does leaves this machine."]


def test_the_review_shows_each_principle_beside_its_rule_and_never_the_header_comment(tmp_path: Path):
    """Screen 3b, and the walkthrough of 2026-11-10: the review showed the
    file's long header comment above every draft."""
    root = project(tmp_path)
    given = (
        ("Works offline", "it makes no network request, and nothing it does leaves this machine"),
        ("Money in whole cents, never in floating point numbers", "an amount is an int of cents"),
    )
    admitted = admit(a_draft(("Notes", [criterion(), criterion("b", path="src/b.py")]), principles=given), root=root, snapshot_text=outline(root), runner=None)
    shown = draft.review_lines(admitted)
    assert shown[0] == draft.PRINCIPLES_TITLE
    assert shown[1].startswith("  Works offline") and "it makes no network request" in shown[1]
    # A name too long for the column has its rule beneath it.
    at = shown.index("  Money in whole cents, never in floating point numbers")
    assert shown[at + 1].strip() == "an amount is an int of cents"
    assert shown[-3:] == ["Phase 1 — Notes", "  1.1  `src/store.py` exists: items survive a restart", "  1.2  `src/b.py` exists: b"]
    assert not any("<!--" in line or "-->" in line for line in shown)
    assert all(len(line) <= 80 for line in shown)
    # A quoted command or head is never broken across two lines.
    long = (
        "`uv run pytest tests/test_store.py` passes and `notes/store.py` defines "
        "`def save_notes`: notes are saved in one JSON file in the home folder"
    )
    wrapped = draft.review_lines(Admitted((Kept("Notes", (long,)),), ()))[1:]
    assert len(wrapped) == 2 and all(line.count("`") % 2 == 0 for line in wrapped)
    assert " ".join(line.strip() for line in wrapped) == f"1.1  {long}"


def test_with_a_test_command_a_draft_that_quotes_none_is_said_and_told(tmp_path: Path):
    """The walkthrough of 2026-11-10: `uv run pytest` was chosen, and the
    draft quoted no test command at all. Said at review, told on a revision;
    a draft that quotes one says nothing."""
    root = project(tmp_path)
    runner = detect_runner(root)
    assert runner is not None
    declared = drafted({"title": "Notes", "criteria": [{"outcome": "a note is saved", "anchor": {"kind": "contains", "path": "src/notes.py", "symbol": "def save"}}]})
    client = ScriptedClient(declared, drafted())
    approved, terminal = session(root, client, "a notes CLI", "c", "add tests", "y")
    assert approved is not None
    said = " ".join(" ".join(terminal.said).split())
    assert draft.NO_COMMAND.format(command=runner.command) in said
    assert "c asks for a test of each thing." in said
    told = client.calls[1]["messages"][2]["content"]
    assert f"no kept criterion quotes the test command {runner.command}" in told
    admitted = admit(a_draft(("Notes", [criterion(kind="test_passes", argv=list(runner.argv))])), root=root, snapshot_text=outline(root), runner=runner)
    assert admitted.commanded == 1 and draft.no_command_lines(admitted, runner, last=False) == []


def test_the_prompt_asks_for_sharp_principles_says_a_description_is_not_one_and_states_the_caps():
    """Item 2 and the walkthrough of 2026-11-10: the prompt's first example
    of a principle was the vague sentence the draft wrote ("works offline"),
    the rule against vague words covered criteria only, "The app is a
    command-line app in Python." came back as a principle, and nothing told
    the model a phase keeps four lines."""
    system = build_request("x", (), "", model=MODEL, runner=None, questions_left=True)["system"]
    flat_system = " ".join(system.split())
    assert "(works offline, no account, runs on Windows)" not in system
    assert '"Works offline" with the rule "it makes no network request, and nothing it does leaves this machine"' in flat_system
    assert '"No accounts" with "it stores no password or user record"' in flat_system
    assert "is a description, not a principle" in flat_system
    assert f"A phase keeps at most {MAX_PER_PHASE} criteria and a draft at most {MAX_PHASES} phases and {MAX_CRITERIA} criteria" in flat_system
    assert "split into two, never cut short" in flat_system


def test_the_prompt_words_a_rule_as_kept_never_asks_about_a_principle_and_pairs_only_where_probed():
    """The fix round of step 4 (the recordings of 2026-11-11): "what a line
    of code would have to do to break it" came back as the breaking act ("No
    user data is logged: it writes user data to a log"); "offline ... is a
    question, not a criterion and not a principle" spent every question on
    offline and wrote the principle as a criterion, or the unanswered
    question as one; and "in place of contains" paired every .ts line, which
    the gate cuts to its command, so no declaration was left."""
    system = build_request("x", (), "", model=MODEL, runner=None, questions_left=True)["system"]
    flat_system = " ".join(system.split())
    assert "what a line of code would have to do to break it" not in flat_system
    assert "a rule: what the project keeps to, as a fact about the code that a change could make false — never the act that breaks it" in flat_system
    assert '"Never deletes a note" with "no code path removes a note", never "a code path removes a note"' in flat_system
    assert "not a principle: ask" not in flat_system and "offline, private, secure" not in flat_system
    assert "works — is a question, not a criterion: ask" in flat_system
    assert "A principle is never a question: propose its rule; the person sees it at review." in flat_system
    schema = json.dumps(draft.Principle.model_json_schema())
    assert "never the act that breaks it" in schema and "would have to do to break it" not in schema
    with_runner = " ".join(build_request("x", (), "", model=MODEL, runner=UV_PYTEST, questions_left=True)["system"].split())
    assert "For a symbol in a Python file this is the anchor for every behaviour a test can show, in place of contains" in with_runner
    assert "the function or class in the code that the test checks, never the test's own function" in with_runner
    assert "In a file of any other language the checker cannot confirm that yet, so a behaviour there keeps its contains line." in with_runner
    assert "{probed}" not in with_runner


def test_an_existence_line_on_a_source_file_is_kept_and_said(tmp_path: Path):
    """Cause 1: `_problem` took any file_exists; an empty file meets one on
    a source file. Kept (decided 2026-10-27), said, told to the model."""
    root = project(tmp_path)
    lines = [
        criterion("notes are stored", path="notes/store.py"),
        criterion("a README says how to run it", path="README.md"),
        criterion("a client sets three values", path=".env.example"),
        criterion("the app has a store", path="src/app.py"),  # on disk: a guard, and as weak
    ]
    admitted = admit(a_draft(("Notes", lines)), root=root, snapshot_text=outline(root), runner=None)
    assert admitted.criteria == 4
    assert admitted.existence == (("1.1", "notes/store.py"), ("1.4", "src/app.py"))
    shown = draft.existence_lines(admitted, last=False)
    assert shown[0] == draft.EXISTENCE_TITLE
    assert shown[1] == "  1.1  checks only that notes/store.py exists; an empty file meets it."
    assert "c asks for the function each must define." in " ".join(" ".join(shown).split())
    assert draft.existence_lines(Admitted((), ()), last=False) == []


def test_the_review_says_what_nothing_checks_the_weak_lines_and_the_ceiling_without_a_runner(tmp_path: Path):
    root = bare(tmp_path)
    assert detect_runner(root) is None
    weak = drafted(
        {"title": "Notes", "criteria": [{"covers": "add a note", "outcome": "notes are stored", "anchor": {"kind": "file_exists", "path": "notes/store.py"}}]},
        behaviours=["add a note", "search notes by a word"],
        principles=(("Works offline", "it makes no network request"),),
    )
    client = ScriptedClient(weak, drafted())
    approved, terminal = session(root, client, "a notes CLI", "c", "anchor the functions", "y")
    assert approved is not None
    said = "\n".join(terminal.said)
    assert f"{draft.UNCOVERED_ONE}: search notes by a word" in said
    assert "1.1  checks only that notes/store.py exists; an empty file meets it." in said
    assert " ".join(draft.NO_TEST_COMMAND.split()) in " ".join(said.split())
    assert draft.PRINCIPLES_TITLE in terminal.said
    assert "  Works offline  it makes no network request" in terminal.said
    assert "<!--" not in said
    told = client.calls[1]["messages"][2]["content"]
    assert "no kept criterion covers this behaviour: search notes by a word" in told
    assert "checks only that a file exists (an empty file meets it; anchor the function it must define): 1.1 notes/store.py" in told


def test_with_a_runner_the_ceiling_is_not_said(tmp_path: Path):
    root = project(tmp_path)
    approved, terminal = session(root, ScriptedClient(drafted()), "a todo app", "y")
    assert approved is not None
    assert "There is no test command here" not in " ".join(" ".join(terminal.said).split())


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
    assert [len(phase.lines) for phase in admitted.phases] == [MAX_PER_PHASE, 2] and MAX_PER_PHASE == 4
    assert admitted.dropped == ()

    # A split past the last phase a draft keeps drops what is left, by line.
    full = a_draft(
        *((f"P{n}", [criterion(path=f"src/g{n}.py")]) for n in range(5)),
        ("Wide", [criterion(path=f"src/w{c}.py") for c in range(6)]),
    )
    admitted = admit(full, root=root, snapshot_text=outline(root), runner=None)
    assert len(admitted.phases) == MAX_PHASES and admitted.criteria == 5 + MAX_PER_PHASE
    assert admitted.dropped == tuple(f"6.{c}: over the cap of {MAX_PHASES} phases" for c in (5, 6))
    assert admitted.split == ()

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
        covers=NAMED,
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


def test_a_paired_line_naming_a_new_test_file_is_never_a_guard_even_when_its_symbol_is_already_there(tmp_path: Path):
    # `class Store` is in src/app.py today, but tests/test_store.py is not:
    # the line is false until the work adds it, so it is something to reach.
    root = project(tmp_path)
    admitted = admit(
        a_draft(("Storage", [paired(path="src/app.py", symbol="class Store")])),
        root=root,
        snapshot_text=outline(root),
        runner=UV_PYTEST,
    )
    [line] = admitted.phases[0].lines
    assert not guard(line) and admitted.guards == () and admitted.checks == 1


def command_line(argv: list[str], outcome: str = "search ignores letter case") -> DraftCriterion:
    return DraftCriterion(covers=NAMED, outcome=outcome, anchor=CommandAnchor(kind="test_passes", argv=argv))


def admitted_of(root: Path, *lines: DraftCriterion) -> Admitted:
    return admit(a_draft(("Fix", list(lines))), root=root, snapshot_text=outline(root), runner=UV_PYTEST)


def test_a_test_line_that_names_nothing_the_work_adds_on_a_folder_with_code_is_a_guard(tmp_path: Path):
    """The trial of 2026-11-21: on a folder with code the draft wrote
    "`uv run pytest` passes" lines that already held, and the check had the
    goal reached at once. A line to reach is false today."""
    root = project(tmp_path)
    (root / "tests" / "test_store.py").write_text("def test_save():\n    pass\n", encoding="utf-8")
    for argv in (
        ["uv", "run", "pytest"],
        ["uv", "run", "pytest", "tests/test_store.py"],
        ["uv", "run", "pytest", "tests/test_store.py::test_save"],
        ["uv", "run", "pytest", "-k", "search_ignores_case"],
    ):
        admitted = admitted_of(root, command_line(argv))
        [line] = admitted.phases[0].lines
        assert guard(line) and admitted.checks == 0, argv
        assert admitted.reasons == (f"`{' '.join(argv)}` {draft.MAY_PASS}",)
    # A paired line whose symbol is already declared, on the command alone.
    admitted = admitted_of(root, paired(argv=["uv", "run", "pytest"], path="src/app.py", symbol="class Store"))
    assert guard(admitted.phases[0].lines[0]) and admitted.checks == 0


def test_a_test_line_naming_a_new_test_file_function_or_symbol_is_work_to_reach(tmp_path: Path):
    root = project(tmp_path)
    (root / "tests" / "test_store.py").write_text("def test_save():\n    pass\n", encoding="utf-8")
    for line in (
        command_line(["uv", "run", "pytest", "tests/test_search.py"]),
        command_line(["uv", "run", "pytest", "tests/test_store.py::test_search_ignores_case"]),
        paired(argv=["uv", "run", "pytest"], path="src/app.py", symbol="def search"),
    ):
        admitted = admitted_of(root, line)
        assert not guard(admitted.phases[0].lines[0]) and admitted.checks == 1, line
    # A folder with no code yet: nothing there a test could already pass on.
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "pyproject.toml").write_text('[project]\nname = "app"\n', encoding="utf-8")
    admitted = admitted_of(empty, command_line(["uv", "run", "pytest"]))
    assert not guard(admitted.phases[0].lines[0]) and admitted.checks == 1


def test_a_draft_whose_lines_may_all_already_pass_is_refused_as_nothing_new_and_says_why(tmp_path: Path):
    root = project(tmp_path)
    held = drafted({"title": "Fix", "criteria": [
        {"outcome": "search ignores letter case", "anchor": {"kind": "test_passes", "argv": ["pytest"]}},
    ]})
    client = ScriptedClient(held, drafted())
    approved, terminal = session(root, client, "fix the search", "c", "add a test for it", "y")
    assert approved is not None
    assert draft.REFUSED_TITLES[draft.NOTHING_NEW] in terminal.said
    assert draft.REFUSED_TITLES[ALL_GUARDS] not in terminal.said
    told = client.calls[1]["messages"][2]["content"]
    assert draft.NOTHING_NEW in told and "kept as a guard (it may already pass, not progress): 1.1" in told
    # Beside lines to reach, the guard is said as one that may pass, never as working.
    mixed = admitted_of(root, command_line(["uv", "run", "pytest"]), command_line(["uv", "run", "pytest", "tests/test_new.py"], "a new test"))
    said = draft.guard_lines(mixed)
    assert " ".join(said[:2]) == draft.may_pass_head(1) and "  - search ignores letter case" in said
    assert not any("already work" in line for line in said)


def test_one_behaviour_one_symbol_a_second_line_on_a_symbol_is_left_out_and_its_behaviour_said(tmp_path: Path):
    """The trial of 2026-11-21: add, list and search all on `def main`,
    though the person named notes/cli.py and notes/store.py. A second line
    on a symbol checks nothing the first does not."""
    root = bare(tmp_path)
    admitted = admit(
        a_draft(
            ("Notes", [
                criterion("a note can be added", "add a note", kind="contains", path="notes/cli.py", symbol="def main"),
                criterion("notes are listed newest first", "list notes", kind="contains", path="notes/cli.py", symbol="def main"),
                criterion("notes are found by a word", "search notes", kind="contains", path="./notes/cli.py", symbol="def  main"),
                criterion("notes are stored", "store notes", kind="contains", path="notes/store.py", symbol="def main"),
            ]),
        ),
        root=root,
        snapshot_text=outline(root),
        runner=None,
    )
    assert admitted.phases[0].lines == (
        "`notes/cli.py` defines `def main`: a note can be added",
        "`notes/store.py` defines `def main`: notes are stored",
    )
    assert admitted.dropped == (
        "1.2: checks def main in notes/cli.py, the symbol 1.1 already checks: one behaviour, one symbol",
        "1.3: checks def main in notes/cli.py, the symbol 1.1 already checks: one behaviour, one symbol",
    )
    assert admitted.left[0] == ("1.2", '"notes are listed newest first": it checks def main in notes/cli.py, the symbol 1.1 already checks, so it checks nothing more')
    assert admitted.uncovered == ("list notes", "search notes")
    # A paired line on a symbol already checked keeps its command.
    twice = admit(
        a_draft(("Notes", [
            criterion("a note can be added", "add a note", kind="contains", path="src/app.py", symbol="def add"),
            paired("a note can be found", argv=["uv", "run", "pytest", "tests/test_find.py"], path="src/app.py", symbol="def add"),
        ])),
        root=root,
        snapshot_text=outline(root),
        runner=UV_PYTEST,
    )
    assert twice.phases[0].lines[1] == "`uv run pytest tests/test_find.py` passes: a note can be found"
    assert twice.dropped[0].startswith("1.2: subject dropped (checks def add in src/app.py, the symbol 1.1 already checks")


def test_a_principle_listed_as_a_behaviour_is_never_said_as_one_nothing_checks(tmp_path: Path):
    """The trial of 2026-11-21: "Works offline" showed under "Nothing checks
    this yet" as if it were a missing behaviour. Principles are not
    behaviours."""
    root = bare(tmp_path)
    admitted = admit(
        a_draft(
            ("Notes", [criterion("a note can be added", "add a note", kind="contains", path="notes/store.py", symbol="def add")]),
            behaviours=["add a note", "Works offline", "it works offline", "never deletes a note", "search notes"],
            principles=(("Works offline", "it makes no network request"), ("Never deletes a note", "no code path removes a note")),
        ),
        root=root,
        snapshot_text=outline(root),
        runner=None,
    )
    assert admitted.uncovered == ("search notes",)
    assert flat_said(draft.uncovered_lines(admitted, last=False)).startswith(f"{draft.UNCOVERED_ONE}: search notes")


def flat_said(lines: list[str]) -> str:
    return " ".join(" ".join(lines).split())


def test_the_prompt_says_a_line_to_reach_is_false_today():
    system = build_request("x", (), "", model=MODEL, runner=UV_PYTEST, questions_left=True)["system"]
    assert "A criterion to reach is false today" in system
    assert "tests/test_store.py::test_search_ignores_case" in system
    assert "names something not there yet" in system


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
    approved, terminal = session(root, client, "a todo app that syncs", "no, only the web", "y")
    assert approved is not None
    assert approved.phases == 1 and approved.criteria == 2
    assert parse_final_result(approved.text)[0].criteria == [
        "`src/store.py` exists: items survive a restart",
        "`pytest tests/test_store.py` passes: the store round-trips an item",
    ]
    assert terminal.announced == [MODEL, MODEL]
    assert terminal.recorded == [({"in": 1, "out": 1}, None)] * 2
    assert "Is Telegram part of the goal?" in terminal.said  # the screen's title, as the model wrote it
    second = client.calls[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "user"]
    assert second[2]["content"] == "Is Telegram part of the goal?" and second[3]["content"] == "no, only the web"
    assert terminal.prompts[-1] == f"{draft.CHOICE} Enter is n: "


def test_the_price_is_announced_before_each_call_and_recorded_after(tmp_path: Path):
    root = project(tmp_path)
    order: list[str] = []
    client = ScriptedClient(question(), drafted())
    original = client.create

    def create(**kwargs: Any) -> Any:
        order.append("call")
        return original(**kwargs)

    client.create = create  # type: ignore[method-assign]
    terminal = Terminal("x", "y", "y")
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
    approved, _ = session(root, client, "a todo app", "", "y")
    assert approved is not None
    second = client.calls[1]
    assert second["messages"][3]["content"] == draft.DRAFT_NOW
    assert "Question" not in second["tools"][0]["function"]["parameters"]["$defs"]


def test_after_max_questions_the_schema_forces_a_draft(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([question()] * MAX_QUESTIONS), drafted())
    answers = ["a todo app"] + ["an answer"] * MAX_QUESTIONS + ["y"]
    approved, terminal = session(root, client, *answers)
    assert approved is not None and len(client.calls) == MAX_QUESTIONS + 1
    for call in client.calls[:-1]:
        assert "Question" in call["tools"][0]["function"]["parameters"]["$defs"]
    assert "Question" not in client.calls[-1]["tools"][0]["function"]["parameters"]["$defs"]


def test_a_question_where_none_was_left_is_the_models_fault_and_ends_the_session(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([question()] * (MAX_QUESTIONS + 1)))
    with pytest.raises(ProposerError, match="no question was left"):
        session(root, client, "a todo app", *(["an answer"] * MAX_QUESTIONS))


def test_feedback_is_one_more_call_that_reenters_the_shown_draft_the_drops_and_the_guards(tmp_path: Path):
    root = project(tmp_path)
    stale = drafted({"title": "Old", "criteria": [
        {"outcome": "nothing new", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "a new module", "anchor": {"kind": "file_exists", "path": "src/new.py"}},
        {"outcome": "it is VERIFIED", "anchor": {"kind": "file_exists", "path": "src/other.py"}},
    ]})
    client = ScriptedClient(stale, drafted())
    approved, terminal = session(root, client, "a todo app", "c", "drop the old phase", "y")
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
        "  c keeps it; or add it to FINAL_RESULT.md yourself later.",
    ]
    assert not any(line.startswith("dropped ") for line in terminal.said)
    assert guards_head(1) in terminal.said


def test_no_and_enter_and_end_of_input_each_write_nothing(tmp_path: Path):
    root = project(tmp_path)
    for answers in (("a todo app", "n"), ("a todo app", ""), ("a todo app",)):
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


def test_a_pasted_paragraph_is_read_whole_while_its_lines_wait_and_one_enter_ends_a_typed_one(tmp_path: Path):
    root = project(tmp_path)
    # A paste: its second line is already waiting when the first is read.
    client = ScriptedClient(drafted())
    waiting = iter([True, False])
    terminal = Terminal("line one", "line two", "y")
    run(root, ask=terminal.ask, say=terminal.say, announce=terminal.announce, record=terminal.record,
        client=client, today=TODAY, waiting=lambda: next(waiting, False))
    assert client.calls[0]["messages"][1]["content"].startswith("# what you described\nline one\nline two\n")


def test_an_empty_first_line_of_the_description_is_asked_again_once(tmp_path: Path):
    # Enter pressed at the description prompt without typing ended three
    # trials of 2026-10-12 in silence: now it is said and asked once more.
    root = project(tmp_path)
    client = ScriptedClient(drafted())
    approved, terminal = session(root, client, "", "a todo app", "y")
    assert approved is not None
    assert terminal.said.count(draft.AGAIN[0]) == 1
    # One Enter answers (the plan, item 3): the
    # description's line, and the review's question is the next prompt.
    assert terminal.prompts[:2] == ["> ", "> "] and terminal.prompts[2] != ""
    assert client.calls[0]["messages"][1]["content"].startswith("# what you described\na todo app\n")
    # The second empty line is the answer: nothing to draft from, no call.
    client = ScriptedClient(drafted())
    approved, terminal = session(root, client, "", "")
    assert approved is None and client.calls == []
    assert terminal.said[-4:] == [*draft.AGAIN, "Nothing to draft from; the scaffold stays."]
    # A question's answer is not asked again: an empty answer means draft now.
    client = ScriptedClient(question(), drafted())
    approved, terminal = session(root, client, "a todo app", "", "y")
    assert approved is not None and terminal.said.count(draft.AGAIN[0]) == 0


def test_the_prompts_say_one_enter_answers():
    # The review of 2026-10-25: "press Enter twice" is not how a prompt says
    # it. Since 2026-11-04 one Enter answers (the plan,
    # item 3): no empty line finishes anything, so nothing says one does;
    # the intros say Enter, and no fixed example stands under a model's
    # question.
    lines = (*draft.DESCRIBE, *draft.AGAIN, *draft.ANSWER)
    assert not any("Enter twice" in line or "Enter alone" in line or "empty line" in line for line in lines)
    assert not hasattr(screen, "FINISH")
    assert draft.DESCRIBE[-1] == "  Type it after the > and press Enter."
    assert draft.AGAIN[-1] == "  Enter with nothing typed again ends the draft."
    assert draft.ANSWER == ("  Enter with nothing typed drafts now.",)  # its first line went (the plan)
    assert all(len(line) <= 80 for line in lines)


def test_at_the_call_cap_the_review_offers_only_yes_or_no(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(*([drafted()] * MAX_CALLS))
    answers = ["a todo app"] + ["c", "change it"] * (MAX_CALLS - 1) + ["c"]
    approved, terminal = session(root, client, *answers)
    assert approved is None and len(client.calls) == MAX_CALLS
    # The last review has no `c` row: `c` there is asked again, and end of input is no.
    assert terminal.prompts[-2:] == [f"{draft.CHOICE} Enter is n: "] * 2
    assert terminal.said.count("  c  Change something") == MAX_CALLS - 1
    assert "  y or n, or Enter for n" in terminal.said
    # And the last call's schema could not have carried a question.
    assert "Question" not in client.calls[-1]["tools"][0]["function"]["parameters"]["$defs"]


def test_a_draft_that_survives_nothing_offers_a_revision_or_stops(tmp_path: Path):
    root = project(tmp_path)
    nothing = drafted({"title": "Old", "criteria": [{"outcome": "x is VERIFIED", "anchor": {"kind": "file_exists", "path": "src/x.py"}}]})
    approved, terminal = session(root, ScriptedClient(nothing, drafted()), "a todo app", "c", "name new files", "y")
    assert approved is not None
    assert draft.REFUSED_TITLES[draft.NOTHING_SURVIVED] in terminal.said and f"{draft.CHOICE} Enter is c: " in terminal.prompts
    approved, terminal = session(root, ScriptedClient(nothing), "a todo app", "")
    assert approved is None and terminal.said[-1] == "The scaffold stays."


def test_a_draft_of_guards_alone_is_refused_the_same_way_and_the_model_is_told(tmp_path: Path):
    root = project(tmp_path)
    guards = drafted({"title": "Old", "criteria": [{"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}}]})
    client = ScriptedClient(guards, drafted())
    approved, terminal = session(root, client, "a todo app", "c", "name new files", "y")
    assert approved is not None
    assert draft.REFUSED_TITLES[ALL_GUARDS] in terminal.said and f"{draft.CHOICE} Enter is c: " in terminal.prompts
    assert draft.NOTHING_SURVIVED not in terminal.said
    assert ALL_GUARDS in client.calls[1]["messages"][2]["content"]
    approved, terminal = session(root, ScriptedClient(guards), "a todo app", "")
    assert approved is None and terminal.said[-1] == "The scaffold stays."


def test_a_provider_failure_ends_the_session_with_its_message(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(openai.APIConnectionError(request=httpx2.Request("POST", "https://openrouter.ai")))
    terminal = Terminal("a todo app")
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
RECORD_COMMAND = "SAMT_RECORD=1 uv run pytest tests/test_draft.py -k test_record_fixture -s"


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
def test_record_fixture(tmp_path: Path, monkeypatch):
    """One live call with the vague description; the answer is written to
    the fixture. The key is found the way `samt .` finds it: the shell, else
    this repository's `.env`. The model and the request's size are said
    before the call. The payload must not carry the key."""
    from samt import env
    from samt.proposer import make_client, request_tokens

    repo = Path(__file__).resolve().parent.parent
    for name in env.apply(repo)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))
    if not os.environ.get(KEY_ENV):
        pytest.skip(f"{KEY_ENV} is not set")
    root = vague_project(tmp_path)
    request = build_request(VAGUE, (), outline(root), model=MODEL, runner=detect_runner(root), questions_left=True)
    print(f"\ncalling {MODEL}: 1 call, about {request_tokens(request):,} tokens in, output capped at {draft.MAX_TOKENS}")
    completion = make_client().chat.completions.create(**chat_completion_body(request))
    text = json.dumps(completion.model_dump(mode="json"), indent=2) + "\n"
    assert "sk-or" not in text
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(text, encoding="utf-8", newline="\n")
    PROMPT_FILE.write_text(prompt_digest() + "\n", encoding="utf-8", newline="\n")


def test_a_recording_is_replayed_only_on_the_prompt_it_was_recorded_on(monkeypatch):
    """Step 4 of the plan: the recordings stay as
    they were, and a replay waits, skipped by name, for one made on the
    prompt as it stands; a fixture is never edited to pass."""
    before = prompt_digest()
    assert prompt_digest() == before
    monkeypatch.setattr(draft, "SYSTEM", draft.SYSTEM + "One more sentence.")
    assert prompt_digest() != before


@needs_fixture
def test_a_vague_description_gets_a_question_not_a_guess(tmp_path: Path):
    recorded = ChatCompletion.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    reply = parse_reply(recorded, questions_left=True)
    assert reply.turn.kind == "question", reply.turn
    assert reply.turn.text.strip().endswith("?")
    # The answer re-enters as text and the session still ends in a draft.
    root = vague_project(tmp_path)
    approved, terminal = session(root, ScriptedClient(recorded, drafted()), VAGUE, "three values, web only", "y")
    assert approved is not None
    assert reply.turn.text in terminal.said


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
    approved, _ = session(root, FakeClient(drafted()), "a todo app", "y")  # type: ignore[arg-type]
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
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "run it at a terminal" in result.stderr
    assert listing(root) == before


def test_draft_without_a_key_refuses_before_anything_is_written(tmp_path: Path, tty):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\ny\n")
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
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "criteria you wrote" in result.stderr and "later step" in result.stderr
    assert listing(root) == before and client.calls == []


def test_draft_replaces_the_scaffold_on_a_yes_prices_every_call_and_records_it(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    client = FakeClient(drafted())
    use_client(monkeypatch, client)
    # No to setup (offered first), then the description, its end, the review's yes.
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\ny\n")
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
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="again\ny\n")
    assert result.exit_code == EXIT_NO_REPORT and "criteria you wrote" in result.stderr
    assert len(client.calls) == 1


def test_a_drafted_guard_is_written_and_said_in_the_users_words(tmp_path: Path, tty, keyed, monkeypatch):
    root = scaffolded(project(tmp_path))
    use_client(monkeypatch, FakeClient(drafted({"title": "Storage", "criteria": [
        {"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}},
        {"outcome": "items survive a restart", "anchor": {"kind": "file_exists", "path": "src/store.py"}},
    ]})))
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\ny\n")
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
        init_app, [str(root), "--write"], input="n\ny\na todo app\nno, web only\ny\n"
    )
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Is Telegram part of the goal?" in result.stdout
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
    result = runner.invoke(init_app, [str(root), "--write"], input="n\ny\na todo app\nn\n")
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
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\ny\n")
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
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="n\na todo app\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "changed since the draft began" in result.stderr
    assert goal.read_text(encoding="utf-8").startswith("# goal\n")


# The questions as asked on a folder already set up: a folder not set up
# opens on the guide at a terminal (tests/test_guide.py).
pytestmark = pytest.mark.usefixtures("asked_as_before")


# --- the review is a choice of three (the plan, item 2) ------------


def test_the_review_is_a_choice_of_three_and_only_y_writes(tmp_path: Path):
    root = project(tmp_path)
    for typed, written in (("y", True), ("", False), ("n", False), ("x", False)):
        approved, terminal = session(root, ScriptedClient(drafted()), "a todo app", typed)
        assert (approved is not None) is written, typed
        at = terminal.said.index(draft.REVIEW_QUESTION)
        assert terminal.said[at + 2 : at + 5] == ["  y  Write it", "  c  Change something", "  n  Don't write it"]
        assert terminal.prompts[1] == f"{draft.CHOICE} Enter is n: "
        if not written:
            assert terminal.said[-1] == "Not written; the scaffold stays."


def test_c_at_the_review_asks_what_should_change_and_nothing_typed_is_the_review_again(tmp_path: Path):
    root = project(tmp_path)
    client = ScriptedClient(drafted(), drafted())
    approved, terminal = session(root, client, "a todo app", "c", "", "y")
    assert approved is not None and len(client.calls) == 1  # nothing typed: no call
    assert draft.CHANGE_QUESTION in terminal.said
    assert f"{screen.INDENT}{draft.REDRAFTS.format(number=2, most=draft.MAX_CALLS)}" in terminal.said
    assert f"{screen.INDENT}For example: {draft.CHANGE_EXAMPLE}" in terminal.said
    assert terminal.said.count(draft.REVIEW_QUESTION) == 2


def test_a_refused_draft_offers_what_is_still_to_build_or_the_description(tmp_path: Path):
    root = project(tmp_path)
    guards = drafted({"title": "Old", "criteria": [{"outcome": "the app has a store", "anchor": {"kind": "file_exists", "path": "src/app.py"}}]})
    approved, terminal = session(root, ScriptedClient(guards), "a todo app", "n")
    assert approved is None and terminal.said[-1] == "The scaffold stays."
    at = terminal.said.index(draft.REFUSED_TITLES[ALL_GUARDS])
    assert terminal.said[at + 2] == f"{screen.INDENT}{draft.REFUSED_PLAIN}"
    assert terminal.said[at + 4 : at + 6] == ["  c  Say what is still to build", "  n  Back to the description"]
    # The model is still told what it was told before (the checker's notes).
    client = ScriptedClient(guards, drafted())
    approved, terminal = session(root, client, "a todo app", "c", "name new files", "y")
    assert approved is not None and ALL_GUARDS in client.calls[1]["messages"][2]["content"]
    assert draft.STILL_TO_BUILD in terminal.said


def test_the_drafts_requests_are_the_same_bytes_whatever_the_review_asks(tmp_path: Path):
    """No wire change (the plan, step 2): a change typed
    after `c` is sent as a change typed at the review was, the draft and the
    checker's notes before it."""
    root = project(tmp_path)
    client = ScriptedClient(question(), drafted(), drafted())
    session(root, client, "a todo app", "no", "c", "drop phase 2", "y")
    first, second, third = (call["messages"] for call in client.calls)
    assert second[-1] == {"role": "user", "content": "no"}
    assert third[-1] == {"role": "user", "content": "drop phase 2"}
    assert third[: len(second)] == second
