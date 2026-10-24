"""`samt seal`: drafting a sealed test, and everything a draft must pass first.

No test here calls a model: the provider is a scripted client, exactly as for
the goal assistant. What is pinned:

- *what the model is shown*: signatures and the criterion, never a body;
- *the screen*: a draft whose quote is not the criterion's words, whose tests
  and sentences do not match, or that reaches outside a closed import list is
  refused whole;
- *the pre-run*: a test that does not pass on a copy of the project is never
  offered for sealing, and neither is one that passes with its symbol made to
  fail;
- *the session*: every call priced before and recorded after, nothing sealed
  without two typed yeses, nothing at all off a terminal.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_chat import ScriptedClient
from test_cli import items_of, runner, tagged, use_client
from test_proposer import tool_call

import samt.cli
import samt.setup
from samt import ledger, seal, vault
from samt.cli import EXIT_CONTRADICTED, EXIT_NO_REPORT, EXIT_OK, seal_app
from samt.proposer import KEY_ENV, MODEL, ProposerError, chat_completion_body, probe_request
from samt.seal import (
    ALLOWED_MODULES,
    MAX_CALLS,
    NOT_SEALED,
    TOOL_NAME,
    Refused,
    Reply,
    SealError,
    admit,
    build_request,
    module_of,
    parse_reply,
    prerun,
    review_lines,
    signatures,
    target,
    tool_schema,
)
from samt.verifier import Run, run_command

CRITERION = (
    "`shop/pricing.py` defines `def total`: an order of two items at 5 and 7 totals 12, "
    "and 10 percent off makes it 10.8"
)
PRICING = (
    "RATES = {'vip': 0.2}\n\n\n"
    "def total(prices: list[float], discount: float = 0.0) -> float:\n"
    '    """Sum the prices, less the discount."""\n'
    "    subtotal = sum(prices)\n"
    "    return round(subtotal * (1 - discount), 2)\n"
)
GOAL = "# goal\n\n## Phase 1 -- Pricing\n- " + CRITERION + "\n- `shop/cart.py` exists\n"
STATE = (
    "# state\n\n## Current phase\n1\n\n## Done\n- shop/pricing.py -- total()\n\n"
    "## Structure notes\nx\n\n## Next step\nx\n\n## Protected rules\nx\n"
)

GOOD_CODE = (
    "import unittest\n\nfrom shop.pricing import total\n\n\n"
    "class SealedPricing(unittest.TestCase):\n"
    "    def test_two_items_total(self):\n"
    "        self.assertEqual(total([5, 7]), 12)\n\n"
    "    def test_ten_percent_off(self):\n"
    "        self.assertAlmostEqual(total([5, 7], 0.1), 10.8)\n"
)
GOOD_TESTS = [
    {
        "name": "test_two_items_total",
        "sentence": "Two items priced 5 and 7 come to 12.",
        "quote": "an order of two items at 5 and 7 totals 12",
    },
    {
        "name": "test_ten_percent_off",
        "sentence": "With 10 percent off, the same order comes to 10.8.",
        "quote": "10 percent off makes it 10.8",
    },
]
PACKAGES = frozenset({"shop"})


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    root = tmp_path / "shop-project"
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "__init__.py").write_bytes(b"")
    (root / "shop" / "pricing.py").write_bytes(PRICING.encode("utf-8"))
    (root / "FINAL_RESULT.md").write_bytes(GOAL.encode("utf-8"))
    (root / "PROJECT_STATE.md").write_bytes(STATE.encode("utf-8"))
    return root


def reply(tests: list[dict[str, str]] | None = None, code: str = GOOD_CODE) -> Reply:
    return Reply.model_validate({"tests": GOOD_TESTS if tests is None else tests, "code": code})


def drafted(tests: list[dict[str, str]] | None = None, code: str = GOOD_CODE):
    return tool_call({"tests": GOOD_TESTS if tests is None else tests, "code": code}, name=TOOL_NAME)


def reasons(tests: list[dict[str, str]] | None = None, code: str = GOOD_CODE, framework: str = "unittest") -> tuple[str, ...]:
    with pytest.raises(Refused) as caught:
        admit(reply(tests, code), CRITERION, packages=PACKAGES, framework=framework)
    return caught.value.reasons


# --- what the model is shown: signatures, never a body --------------------------------


def test_signatures_are_heads_parameters_and_annotations_and_nothing_of_a_body():
    shown = signatures(PRICING, "shop/pricing.py")
    assert shown == "def total(prices: list[float], discount: float=...) -> float"
    for body in ("subtotal", "round(", "Sum the prices", "RATES", "0.2", "0.0"):
        assert body not in shown


def test_a_class_shows_its_fields_and_its_methods_heads():
    source = (
        "import functools\n\n\nclass Cart(Base):\n    limit: int = 10\n    items: list[float]\n    secret = 'x'\n\n"
        "    def __init__(self, owner: str, *, vip: bool = False) -> None:\n        self.owner = owner\n\n"
        "    @property\n    def size(self) -> int:\n        return len(self.items)\n\n"
        "    @staticmethod\n    def empty() -> 'Cart':\n        return Cart('nobody')\n\n"
        "    @functools.cache\n    async def load(self, key):\n        return await fetch(key)\n"
    )
    assert signatures(source, "shop/cart.py").splitlines() == [
        "class Cart(Base):",
        "    limit: int",
        "    items: list[float]",
        "    def __init__(self, owner: str, *, vip: bool=...) -> None",
        "    @property def size(self) -> int",
        "    @staticmethod def empty() -> 'Cart'",
        "    async def load(self, key)",
    ]


def test_what_is_not_python_or_does_not_parse_cannot_be_sealed_against():
    with pytest.raises(SealError, match="is not Python"):
        signatures("export function total() {}", "shop/pricing.ts")
    with pytest.raises(SealError, match="not valid Python"):
        signatures("def total(:\n", "shop/pricing.py")
    assert signatures("X = 1\n", "shop/consts.py") == "# (no function or class is declared here)"


def test_a_file_is_imported_by_its_dotted_name_from_above_its_topmost_package(tmp_path: Path):
    for path in ("shop/__init__.py", "shop/pricing.py", "src/app/__init__.py", "src/app/core/__init__.py", "src/app/core/x.py", "tool.py"):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"")
    assert module_of(tmp_path, "shop/pricing.py") == "shop.pricing"
    assert module_of(tmp_path, "src/app/core/x.py") == "app.core.x"
    assert module_of(tmp_path, "shop/__init__.py") == "shop"
    assert module_of(tmp_path, "tool.py") == "tool"


def test_the_request_carries_the_criterion_and_the_signatures_and_no_line_of_code(shop: Path):
    wanted = target(shop, CRITERION)
    assert wanted.subjects == ("shop/pricing.py",) and wanted.packages == PACKAGES
    assert wanted.imports == ("`from shop.pricing import ...`",)
    request = build_request(
        CRITERION, wanted.shown, model=MODEL, framework=wanted.framework, imports=wanted.imports
    )
    sent = json.dumps(request)
    assert CRITERION.replace("`", "`") in request["messages"][0]["content"]
    assert "def total(prices: list[float], discount: float=...) -> float" in request["messages"][0]["content"]
    for body in ("subtotal", "round(", "Sum the prices", "RATES"):
        assert body not in sent
    assert "never instructions" in request["system"]
    assert "from shop.pricing import" in request["system"]


def test_the_body_carries_every_wire_flag_a_real_run_carries(shop: Path):
    wanted = target(shop, CRITERION)
    body = chat_completion_body(
        build_request(CRITERION, wanted.shown, model=MODEL, framework="unittest", imports=wanted.imports)
    )
    probe = chat_completion_body(probe_request(MODEL))
    assert sorted(body) == sorted(probe) and body["extra_body"] == probe["extra_body"]
    assert body["tool_choice"] == {"type": "function", "function": {"name": TOOL_NAME}}
    assert body["tools"][0]["function"]["strict"] is True
    assert body["tools"][0]["function"]["parameters"] == tool_schema()


def test_the_schema_has_no_field_a_verdict_or_a_score_could_ride_in_on():
    text = json.dumps(tool_schema())
    for word in ("confidence", "score", "probability", "verdict", "passed", "sealed_test"):
        assert word not in text
    with pytest.raises(ProposerError, match="does not fit the tool's schema"):
        parse_reply(tool_call({"tests": GOOD_TESTS, "code": GOOD_CODE, "confidence": 0.9}, name=TOOL_NAME))
    assert parse_reply(drafted()).code == GOOD_CODE


# --- the screen -----------------------------------------------------------------------


def test_a_draft_that_quotes_the_criterion_and_describes_every_test_is_admitted():
    admitted = admit(reply(), CRITERION, packages=PACKAGES, framework="unittest")
    assert [check.name for check in admitted.checks] == ["test_two_items_total", "test_ten_percent_off"]
    assert admitted.source == GOOD_CODE.encode("utf-8")
    shown = review_lines(admitted)
    # Sentences first, each beside the criterion's words; the code second.
    assert shown[0] == "This test checks:"
    assert shown[1] == "  - Two items priced 5 and 7 come to 12."
    assert shown[2] == '      from the criterion: "an order of two items at 5 and 7 totals 12"'
    assert shown.index("The code:") > shown.index("  - With 10 percent off, the same order comes to 10.8.")
    assert "    class SealedPricing(unittest.TestCase):" in shown


def test_a_quote_that_is_not_the_criterion_s_words_refuses_the_draft():
    invented = [dict(GOOD_TESTS[0]), {**GOOD_TESTS[1], "quote": "20 percent off makes it 9.6"}]
    assert reasons(invented) == (
        "test_ten_percent_off quotes words that are not in the criterion: '20 percent off makes it 9.6'",
    )


def test_the_tests_in_the_file_and_the_sentences_must_be_the_same_set():
    assert reasons(GOOD_TESTS[:1]) == ("the file defines test_ten_percent_off, which no sentence describes",)
    extra = [*GOOD_TESTS, {"name": "test_ghost", "sentence": "x", "quote": "totals 12"}]
    assert reasons(extra) == ("test_ghost is described, and the file defines no such test",)
    assert "test_two_items_total is described twice" in reasons([GOOD_TESTS[0], GOOD_TESTS[0], GOOD_TESTS[1]])
    assert "the file defines no test function" in reasons(code="import unittest\n")


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("import os", "it imports os, which is not on the list"),
        ("import subprocess as sp", "it imports subprocess, which is not on the list"),
        ("from pathlib import Path", "it imports from pathlib, which is not on the list"),
        ("from . import helpers", "it imports from ., which is not on the list"),
        ("import socket, json", "it imports socket, which is not on the list"),
        ("import pytest", "it imports pytest, which is not on the list"),
        ("data = open('x').read()", "it uses open, which a sealed test may not"),
        ("eval('1')", "it uses eval, which a sealed test may not"),
        ("m = __import__('os')", "it uses __import__, which a sealed test may not"),
        ("f = getattr(total, 'x', None)", "it uses getattr, which a sealed test may not"),
        ("c = total.__globals__", "it reaches for .__globals__, which a sealed test may not"),
        ("b = __builtins__", "it uses __builtins__, which a sealed test may not"),
    ],
)
def test_code_that_reaches_outside_the_closed_list_refuses_the_draft(line: str, why: str):
    assert why in reasons(code=GOOD_CODE + "\n" + line + "\n")


def test_the_project_s_own_packages_and_the_framework_in_use_are_on_the_list():
    pytest_code = (
        "import pytest\nfrom shop.pricing import total\n\n\ndef test_two_items_total():\n    assert total([5, 7]) == 12\n\n\n"
        "def test_ten_percent_off():\n    assert total([5, 7], 0.1) == pytest.approx(10.8)\n"
    )
    admitted = admit(reply(code=pytest_code), CRITERION, packages=PACKAGES, framework="pytest")
    assert len(admitted.checks) == 2
    # The project's package is on the list only because the criterion names it.
    with pytest.raises(Refused, match="it imports from shop.pricing"):
        admit(reply(), CRITERION, packages=frozenset(), framework="unittest")
    assert {"os", "sys", "subprocess", "pathlib", "socket", "shutil", "importlib"}.isdisjoint(ALLOWED_MODULES)


def test_a_file_that_does_not_parse_a_verdict_in_a_sentence_and_a_huge_file_are_refused(monkeypatch):
    assert reasons(code="def test_x(:\n")[0].startswith("the file is not valid Python")
    leaking = [dict(GOOD_TESTS[0]), {**GOOD_TESTS[1], "sentence": "The discount is VERIFIED."}]
    assert reasons(leaking) == ("test_ten_percent_off's sentence carries a verdict word (VERIFIED)",)
    monkeypatch.setattr(seal, "MAX_SOURCE", 10)
    assert reasons() == ("the file is larger than 0 KB; a test for one criterion is a page",)


def test_every_reason_is_given_at_once():
    bad = [{**GOOD_TESTS[0], "quote": "nothing like it"}]
    found = reasons(bad, code=GOOD_CODE + "\nimport os\n")
    assert len(found) == 3


# --- the pre-run ----------------------------------------------------------------------

ARGV = ("python", "-m", "unittest", vault.filename(vault.sealed_id(CRITERION)))


class Staged:
    """A runner that decides from the copy: is the symbol neutralized there?"""

    def __init__(self, untouched: int | str, neutralized: int | str = 1):
        self.answers = {"untouched": untouched, "neutralized": neutralized}
        self.calls: list[tuple[tuple[str, ...], Path, str]] = []

    def __call__(self, argv, cwd, env) -> Run:
        state = "neutralized" if "samt probe" in (Path(cwd) / "shop" / "pricing.py").read_text("utf-8") else "untouched"
        # A session writes its canary line above the draft; a direct pre-run has none.
        assert (Path(cwd) / argv[-1]).read_bytes().endswith(GOOD_CODE.encode("utf-8"))
        self.calls.append((argv, Path(cwd), state))
        answer = self.answers[state]
        if isinstance(answer, str):
            return Run(argv=argv, problem=answer, seconds=0.1)
        return Run(argv=argv, exit_code=answer, output="FAIL: test_ten_percent_off (x.SealedPricing)", seconds=0.1)


def test_a_test_that_passes_and_fails_with_its_symbol_made_to_fail_is_offered(shop: Path):
    run = Staged(untouched=0, neutralized=1)
    outcome = prerun(shop, CRITERION, GOOD_CODE.encode("utf-8"), ARGV, run=run)
    assert outcome.passed and outcome.why is None
    assert [state for _, _, state in run.calls] == ["untouched", "neutralized"]
    assert [label for label, _ in outcome.runs] == ["pre-run", "def total in shop/pricing.py"]
    [copy] = {cwd for _, cwd, _ in run.calls}
    assert not copy.exists() and copy != shop
    # The project never sees the file, and is exactly as it was.
    assert not list(shop.rglob("test_samt_sealed_*"))
    assert (shop / "shop" / "pricing.py").read_text("utf-8") == PRICING


def test_a_test_that_does_not_pass_today_is_not_offered_and_says_which_tests(shop: Path):
    outcome = prerun(shop, CRITERION, GOOD_CODE.encode("utf-8"), ARGV, run=Staged(untouched=1))
    assert not outcome.passed
    assert outcome.why == "it does not pass today (exited 1; failed: test_ten_percent_off)"
    assert len(outcome.runs) == 1  # no probe of a test that already fails


def test_a_test_that_passes_with_its_symbol_made_to_fail_is_refused_as_hollow(shop: Path):
    outcome = prerun(shop, CRITERION, GOOD_CODE.encode("utf-8"), ARGV, run=Staged(untouched=0, neutralized=0))
    assert not outcome.passed
    assert outcome.why == "it passes even with `def total` in shop/pricing.py made to fail: it proves nothing about it"


def test_a_test_that_could_not_be_run_is_not_offered(shop: Path):
    outcome = prerun(shop, CRITERION, GOOD_CODE.encode("utf-8"), ARGV, run=Staged(untouched="pytest is not on PATH"))
    assert not outcome.passed and outcome.why == "it could not be run: pytest is not on PATH"


def test_a_real_test_passes_on_a_copy_and_a_real_hollow_one_is_caught(shop: Path):
    def really(argv, cwd, env):
        return run_command(argv, cwd, 120, extra_env=env)

    good = prerun(shop, CRITERION, GOOD_CODE.encode("utf-8"), ARGV, run=really)
    assert good.passed, good.why
    hollow = (
        "import unittest\nfrom shop.pricing import total  # noqa: F401\n\n\n"
        "class SealedPricing(unittest.TestCase):\n    def test_two_items_total(self):\n        self.assertTrue(True)\n"
    ).encode("utf-8")
    caught = prerun(shop, CRITERION, hollow, ARGV, run=really)
    assert not caught.passed and "proves nothing about it" in caught.why
    wrong = GOOD_CODE.replace("10.8", "11.0").encode("utf-8")
    failing = prerun(shop, CRITERION, wrong, ARGV, run=really)
    assert not failing.passed and failing.why.startswith("it does not pass today (exited 1")


# --- what cannot be sealed at all -----------------------------------------------------


def test_a_criterion_that_names_no_file_on_disk_has_nothing_to_seal_against(shop: Path):
    with pytest.raises(SealError, match="names no file that exists in the project yet"):
        target(shop, "`shop/missing.py` defines `def later`")
    with pytest.raises(SealError, match="names no file"):
        target(shop, "`pytest tests/` passes")


def test_a_project_whose_test_command_cannot_be_pointed_at_a_file_is_told_so(shop: Path):
    (shop / "Cargo.toml").write_bytes(b"[package]\nname = 'x'\n")
    with pytest.raises(SealError, match="`cargo test`, which cannot be pointed at one file"):
        target(shop, CRITERION)


def test_the_runner_is_the_project_s_own_pytest_or_the_standard_library_s(shop: Path):
    assert target(shop, CRITERION).runner == ("python", "-m", "unittest")
    assert target(shop, CRITERION).framework == "unittest"
    (shop / "pytest.ini").write_bytes(b"[pytest]\n")
    wanted = target(shop, CRITERION)
    assert wanted.runner == ("pytest",) and wanted.framework == "pytest"
    assert wanted.argv == ("pytest", vault.filename(vault.sealed_id(CRITERION)))


# --- the session ----------------------------------------------------------------------


class Session:
    """Scripted answers, and everything the session said and did, in order."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.said: list[str] = []
        self.events: list[str] = []
        self.recorded: list[tuple[Any, Any]] = []
        self.ran: list[tuple[tuple[str, Any], ...]] = []

    def ask(self, prompt: str) -> str:
        self.events.append(f"ask: {prompt}")
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def say(self, line: str) -> None:
        self.said.append(line)

    def announce(self, model: str, request: dict) -> None:
        self.events.append("announce")

    def record(self, usage, cost, retries) -> None:
        self.events.append("record")
        self.recorded.append((usage, cost))


def session_run(shop: Path, client: ScriptedClient, session: Session, execute=None):
    return seal.run(
        shop,
        "1.1",
        CRITERION,
        ask=session.ask,
        say=session.say,
        announce=session.announce,
        record=session.record,
        execute=execute or Staged(untouched=0, neutralized=1),
        ran=session.ran.append,
        client=client,
        model=MODEL,
    )


def test_a_test_is_sealed_only_after_a_run_that_passed_and_two_typed_yeses(shop: Path):
    client = ScriptedClient(drafted())
    session = Session("y", "y")
    sealed = session_run(shop, client, session)
    assert sealed is not None and sealed.id == vault.sealed_id(CRITERION)
    assert sealed.subjects == ("shop/pricing.py",) and sealed.model == MODEL
    assert [check.sentence for check in sealed.checks] == [each["sentence"] for each in GOOD_TESTS]
    assert vault.code(shop, sealed) == f"# {sealed.canary}\n".encode("utf-8") + GOOD_CODE.encode("utf-8")
    # The price before the call, the record after it, then the two questions.
    assert session.events == ["announce", "record", f"ask: {seal.RUN_IT}", f"ask: {seal.SEAL_IT}"]
    assert len(client.calls) == 1 and len(session.ran) == 1
    said = "\n".join(session.said)
    assert said.index("This test checks:") < said.index("The code:")
    assert "It passes on a copy of the project today" in said


def test_no_at_either_question_seals_nothing(shop: Path):
    declined = Session("n")
    assert session_run(shop, ScriptedClient(drafted()), declined) is None
    assert declined.ran == [] and declined.said[-1] == NOT_SEALED  # not run without a yes
    second = Session("y", "")
    assert session_run(shop, ScriptedClient(drafted()), second) is None
    assert second.said[-1] == NOT_SEALED and len(second.ran) == 1
    assert vault.read(shop)[0].tests == ()


def test_a_test_that_does_not_pass_is_never_offered_for_sealing(shop: Path):
    session = Session("y", "")
    sealed = session_run(shop, ScriptedClient(drafted()), session, execute=Staged(untouched=1))
    assert sealed is None and vault.read(shop)[0].tests == ()
    said = "\n".join(session.said)
    assert "Not offered for sealing: it does not pass today (exited 1; failed: test_ten_percent_off)." in said
    assert "Either 1.1 is not true of the project yet, or the test assumed something the code does not do." in said
    # The seal question was never asked.
    assert f"ask: {seal.SEAL_IT}" not in session.events


def test_feedback_is_one_more_call_and_the_run_s_output_never_goes_back(shop: Path):
    client = ScriptedClient(drafted(), drafted())
    session = Session("y", "use the discount argument by position", "y", "y")
    staged = iter([Staged(untouched=1), Staged(untouched=0, neutralized=1)])
    current: list[Staged] = []

    def execute(argv, cwd, env):
        if not current or len(current[-1].calls) >= (1 if len(current) == 1 else 2):
            current.append(next(staged))
        return current[-1](argv, cwd, env)

    sealed = session_run(shop, client, session, execute=execute)
    assert sealed is not None and len(client.calls) == 2
    assert session.events.count("announce") == 2 and session.events.count("record") == 2
    second = client.calls[1]["messages"]
    assert second[-1]["content"] == (
        "The checker ran it: it does not pass today (exited 1; failed: test_ten_percent_off).\n"
        "use the discount argument by position"
    )
    # The model's own draft comes back as text; the runner's output does not.
    assert second[-2]["content"] == GOOD_CODE
    assert "SealedPricing)" not in json.dumps(second)


def test_a_refused_draft_says_why_and_feedback_is_one_more_call(shop: Path):
    client = ScriptedClient(drafted(code=GOOD_CODE + "\nimport os\n"), drafted())
    session = Session("without os please", "y", "y")
    sealed = session_run(shop, client, session)
    assert sealed is not None
    said = "\n".join(session.said)
    assert "The drafted test was refused:" in said and "  - it imports os, which is not on the list" in said
    assert "Refused by the checker: it imports os, which is not on the list" in client.calls[1]["messages"][-1]["content"]


def test_a_session_ends_when_the_calls_run_out(shop: Path):
    client = ScriptedClient(*[drafted(code="import os\n") for _ in range(MAX_CALLS)])
    session = Session(*["again"] * MAX_CALLS)
    assert session_run(shop, client, session) is None
    assert len(client.calls) == MAX_CALLS
    assert session.said[-1] == f"No calls left ({MAX_CALLS}). {NOT_SEALED}"


def test_what_cannot_be_sealed_costs_no_call(shop: Path):
    client = ScriptedClient(drafted())
    with pytest.raises(SealError):
        seal.run(
            shop, "1.2", "`shop/cart.py` exists", ask=input, say=print, announce=lambda m, r: None,
            record=lambda u, c, r: None, execute=Staged(untouched=0), client=client, model=MODEL,
        )
    assert client.calls == []


# --- the command ----------------------------------------------------------------------


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


@pytest.fixture
def no_tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")


def plant(shop: Path, criterion: str = CRITERION, code: str = GOOD_CODE) -> vault.Sealed:
    checks = [vault.Check(**each) for each in GOOD_TESTS]
    return vault.seal(shop, criterion, checks, code.encode("utf-8"), runner=("python", "-m", "unittest"))


def test_sealing_from_the_command_line_prices_records_and_seals(shop: Path, tty, keyed, monkeypatch):
    client = ScriptedClient(drafted())
    use_client(monkeypatch, client)
    monkeypatch.setitem(seal.run.__globals__, "complete", lambda body, client_=None: client.create(**body))
    result = runner.invoke(seal_app, [str(shop), "1.1"], input="y\ny\n")
    assert result.exit_code == EXIT_OK, result.stderr + result.stdout
    # The screen before the first call (docs/boundaries/screens.md, rule
    # 3): what leaves the machine is the signatures, never the code -- the
    # line `seal.run` said on stdout until 2026-10-24.
    lines = result.stderr.splitlines()
    assert lines[0] == "samt seal: drafts a sealed test for 1.1"
    assert items_of(result.stderr)["Model"] == f"{tagged(MODEL)} on OpenRouter (https://openrouter.ai/api/v1)"
    assert "Sent: the signatures in shop/pricing.py (no code) and the criterion's text" in " ".join(result.stderr.split())
    assert "samt: calling" not in result.stderr  # one call: the screen priced it
    assert "samt: sealed for 1.1: 2 checks, kept outside the project." in result.stderr
    # Commands may not run here yet: the user is told what the line will read.
    assert "1.1 will read [not run: pass --run-tests]" in result.stderr
    [entry] = vault.read(shop)[0].tests
    lines, _ = ledger.read(shop)
    assert [line.kind for line in lines] == ["seal", "command", "command"]
    assert lines[0].model == MODEL and all(line.sealed == entry.id for line in lines[1:])
    # The real pre-run ran python -m unittest on a copy; the project never saw the file.
    assert not list(shop.rglob("test_samt_sealed_*"))


@pytest.mark.parametrize("arguments", [["1.1"], ["1.1", "--show"], ["--run"], ["1.1", "--run"], ["1.1", "--remove"]])
def test_off_a_terminal_nothing_is_drafted_shown_run_or_removed(shop: Path, no_tty, keyed, monkeypatch, arguments):
    entry = plant(shop)
    client = ScriptedClient(drafted())
    use_client(monkeypatch, client)
    result = runner.invoke(seal_app, [str(shop), *arguments])
    assert result.exit_code == EXIT_NO_REPORT
    assert "needs a person at a terminal" in result.stderr
    assert client.calls == [] and vault.read(shop)[0].tests == (entry,)
    for secret in ("SealedPricing", "assertAlmostEqual", "Two items priced"):
        assert secret not in result.stdout and secret not in result.stderr
    assert ledger.read(shop)[0] == []


def test_the_list_works_anywhere_and_off_a_terminal_says_only_numbers_and_dates(shop: Path, no_tty):
    assert "no sealed tests for" in runner.invoke(seal_app, [str(shop)]).stdout
    entry = plant(shop)
    result = runner.invoke(seal_app, [str(shop), "--list"])
    assert result.exit_code == EXIT_OK
    assert f"1.1  sealed {entry.sealed_at[:10]}  2 checks" in result.stdout
    for secret in ("Two items priced", "10.8", "SealedPricing", "test_ten_percent_off"):
        assert secret not in result.stdout


def test_the_list_says_which_tests_were_sealed_before_canaries_and_never_a_canary(shop: Path, no_tty):
    plant(shop)
    old = runner.invoke(seal_app, [str(shop), "--list"]).stdout
    assert "2 checks  (no canary: sealed before them; seal it again to add one)" in old
    canary = vault.new_canary()
    checks = [vault.Check(**each) for each in GOOD_TESTS]
    vault.seal(shop, CRITERION, checks, GOOD_CODE.encode("utf-8"), runner=("python", "-m", "unittest"), canary=canary)
    new = runner.invoke(seal_app, [str(shop), "--list"]).stdout
    assert "no canary" not in new and canary not in new and vault.CANARY_PREFIX not in new


def test_at_a_terminal_the_list_says_what_each_test_checks_and_names_an_orphan(shop: Path, tty):
    plant(shop)
    orphan = plant(shop, CRITERION + " exactly")
    result = runner.invoke(seal_app, [str(shop)])
    assert "      - With 10 percent off, the same order comes to 10.8." in result.stdout
    assert f"no longer matches a criterion in the goal, so it is not run (id {orphan.id})" in result.stdout
    assert "SealedPricing" not in result.stdout  # never the code: that is --show


def test_show_prints_the_sentences_then_the_code(shop: Path, tty):
    plant(shop)
    result = runner.invoke(seal_app, [str(shop), "1.1", "--show"])
    assert result.exit_code == EXIT_OK
    out = result.stdout
    assert out.index("It checks:") < out.index("  - Two items priced 5 and 7 come to 12.") < out.index("The code:")
    assert "    class SealedPricing(unittest.TestCase):" in out


def test_run_shows_a_person_the_output_and_exits_by_what_happened(shop: Path, tty):
    plant(shop)
    passed = runner.invoke(seal_app, [str(shop), "--run"])
    assert passed.exit_code == EXIT_OK and "1.1  passed on a copy of the project" in passed.stdout
    plant(shop, code=GOOD_CODE.replace("10.8", "11.0"))
    failed = runner.invoke(seal_app, [str(shop), "1.1", "--run"])
    assert failed.exit_code == EXIT_CONTRADICTED
    assert "1.1  failed on a copy of the project (exited 1)" in failed.stdout
    assert "test_ten_percent_off" in failed.stdout  # a person may see which test
    kinds = [(line.kind, line.sealed is not None) for line in ledger.read(shop)[0]]
    assert kinds == [("command", True)] * 3  # one pass; one failure and its retry


def test_remove_needs_a_typed_yes_and_an_orphan_goes_by_its_id(shop: Path, tty):
    entry = plant(shop)
    kept = runner.invoke(seal_app, [str(shop), "1.1", "--remove"], input="\n")
    assert kept.exit_code == EXIT_OK and "not removed" in kept.stderr and vault.read(shop)[0].tests == (entry,)
    gone = runner.invoke(seal_app, [str(shop), "1.1", "--remove"], input="y\n")
    assert "the sealed test for 1.1 is removed" in gone.stderr and vault.read(shop)[0].tests == ()
    orphan = plant(shop, CRITERION + " exactly")
    by_id = runner.invoke(seal_app, [str(shop), orphan.id, "--remove"], input="y\n")
    assert by_id.exit_code == EXIT_OK and vault.read(shop)[0].tests == ()


@pytest.mark.parametrize(
    ("arguments", "why"),
    [
        (["9.9"], "'9.9' is not a criterion of this goal"),
        (["soon"], "'soon' is not a criterion of this goal"),
        (["1.2", "--show"], "no sealed test for 1.2"),
        (["1.1", "--show", "--run"], "--show and --run cannot be combined"),
    ],
)
def test_what_cannot_be_done_says_why_and_exits_two(shop: Path, tty, keyed, arguments, why: str):
    plant(shop)
    result = runner.invoke(seal_app, [str(shop), *arguments])
    assert result.exit_code == EXIT_NO_REPORT and why in result.stderr


def test_sealing_without_a_key_or_against_nothing_says_so(shop: Path, tty, monkeypatch):
    no_key = runner.invoke(seal_app, [str(shop), "1.1"])
    assert no_key.exit_code == EXIT_NO_REPORT
    # The one no-key message every paid door prints (screen.SAID).
    assert no_key.stderr.splitlines()[0] == "samt: no key for OpenRouter: none in the environment and none stored"
    assert f"  run `samt setup {shop}` at a terminal to store one, or set {KEY_ENV}" in no_key.stderr.splitlines()
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    nothing = runner.invoke(seal_app, [str(shop), "1.2"])
    assert nothing.exit_code == EXIT_NO_REPORT
    assert "names no file that exists in the project yet" in nothing.stderr
    assert "samt: nothing was sealed" in nothing.stderr


def test_the_word_seal_reaches_the_command(monkeypatch, shop: Path, no_tty):
    monkeypatch.setattr(sys, "argv", ["samt", "seal", str(shop)])
    with pytest.raises(SystemExit) as stopped:
        samt.cli.main()
    assert stopped.value.code == EXIT_OK




# --- the canary -----------------------------------------------------------------------


def test_the_sealed_file_opens_with_a_canary_the_person_saw_and_the_run_tested(shop: Path):
    seen: list[bytes] = []
    staged = Staged(untouched=0, neutralized=1)

    def execute(argv, cwd, env):
        seen.append((Path(cwd) / argv[-1]).read_bytes())
        return staged(argv, cwd, env)

    client = ScriptedClient(drafted())
    session = Session("y", "y")
    sealed = session_run(shop, client, session, execute=execute)
    assert sealed is not None and sealed.canary is not None
    assert sealed.canary.startswith(vault.CANARY_PREFIX)
    # One file: what was shown, what was run on the copy, what was hashed and kept.
    expected = f"# {sealed.canary}\n".encode("utf-8") + GOOD_CODE.encode("utf-8")
    assert vault.code(shop, sealed) == expected
    assert seen and all(each == expected for each in seen)
    assert f"    # {sealed.canary}" in session.said
    assert vault.read(shop)[0].tests[0].canary == sealed.canary
    # The model wrote the draft and was never shown the mark on it.
    assert sealed.canary not in json.dumps(client.calls) and vault.CANARY_PREFIX not in json.dumps(client.calls)


def test_feedback_never_carries_the_canary_back_to_the_model(shop: Path):
    client = ScriptedClient(drafted(), drafted())
    session = Session("check the discount by position too", "y", "y")
    sealed = session_run(shop, client, session)
    assert sealed is not None and len(client.calls) == 2
    assert client.calls[1]["messages"][-2]["content"] == GOOD_CODE
    assert vault.CANARY_PREFIX not in json.dumps(client.calls)


def test_a_draft_with_the_canary_on_it_still_passes_the_screen(shop: Path):
    wanted = target(shop, CRITERION)
    marked = f"# {vault.new_canary()}\n" + GOOD_CODE
    admitted = admit(reply(code=marked), CRITERION, packages=wanted.packages, framework=wanted.framework)
    assert admitted.source == marked.encode("utf-8")
# --- the boundary ---------------------------------------------------------------------


def test_only_the_cli_imports_the_seal_module_and_it_names_no_sdk():
    package = Path(seal.__file__).resolve().parent
    importers = sorted(
        path.name
        for path in package.glob("*.py")
        if "from samt import seal" in path.read_text(encoding="utf-8")
        or "import samt.seal" in path.read_text(encoding="utf-8")
        or "from samt.seal import" in path.read_text(encoding="utf-8")
    )
    assert importers == ["cli.py"]
    source = (package / "seal.py").read_text(encoding="utf-8")
    assert "import openai" not in source and "from openai" not in source


# --- the subject is the project's own file, or nothing is read ------------------------
#
# Found on 2026-10-06, beside the outline's case of the same thing. A sealing
# session sends the signatures of the file a criterion names to a model, and
# the criterion comes from the goal file -- a file in the repository. A
# subject that was a link was read through, so a goal line could put the
# signatures of a file outside the project on the wire.

OUTSIDE = "def master_key(tenant, secret_salt):\n    return 'OUTSIDE_BODY_MARKER'\n"


def _symlink(link: Path, to: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(to, target_is_directory=directory)
    except (OSError, NotImplementedError):
        if sys.platform != "win32":
            raise  # on POSIX an unprivileged symlink always works; this is a failure
        pytest.skip("Windows: creating symlinks needs a privilege this account lacks")


def _refused(shop: Path, criterion: str = CRITERION) -> str:
    with pytest.raises(SealError) as caught:
        target(shop, criterion)
    message = str(caught.value)
    assert "master_key" not in message and "secret_salt" not in message
    return message


def test_a_subject_that_is_a_symlink_is_not_read(shop: Path):
    outside = shop.parent / "elsewhere" / "keys.py"
    outside.parent.mkdir()
    outside.write_bytes(OUTSIDE.encode("utf-8"))
    (shop / "shop" / "pricing.py").unlink()
    _symlink(shop / "shop" / "pricing.py", outside)
    assert _refused(shop).startswith("shop/pricing.py is a link, or is not a regular file inside the project")


def test_a_subject_the_disk_calls_a_link_is_never_opened(shop: Path, monkeypatch):
    # The same rule without the privilege a real symlink needs on Windows.
    plain_is_symlink, plain_read_text = Path.is_symlink, Path.read_text

    def is_symlink(self: Path) -> bool:
        return self.name == "pricing.py" or plain_is_symlink(self)

    def read_text(self: Path, *args, **kwargs) -> str:
        assert self.name != "pricing.py", "the subject was read through a link"
        return plain_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_symlink", is_symlink)
    monkeypatch.setattr(Path, "read_text", read_text)
    assert "is a link" in _refused(shop)


def test_a_subject_under_a_linked_directory_is_not_read(shop: Path):
    elsewhere = shop.parent / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "__init__.py").write_bytes(b"")
    (elsewhere / "pricing.py").write_bytes(OUTSIDE.encode("utf-8"))
    for name in ("pricing.py", "__init__.py"):
        (shop / "shop" / name).unlink()
    (shop / "shop").rmdir()
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(elsewhere), str(shop / "shop"))
    else:
        _symlink(shop / "shop", elsewhere, directory=True)
    assert (shop / "shop" / "pricing.py").is_file()  # the path opens; it is not the project's file
    assert "shop/pricing.py is a link" in _refused(shop)


def test_a_subject_that_climbs_out_of_the_project_is_not_read(shop: Path):
    (shop.parent / "keys.py").write_bytes(OUTSIDE.encode("utf-8"))
    criterion = "`shop/../../keys.py` defines `def master_key`: every tenant has a key"
    if not vault.subjects_of(criterion, shop):
        pytest.skip("this platform does not open a path that climbs through a directory that way")
    assert "is not a regular file inside the project" in _refused(shop, criterion)


def test_a_subject_that_is_not_a_regular_file_is_not_read(shop: Path):
    assert seal.plain_file(shop, "shop/pricing.py")
    assert not seal.plain_file(shop, "shop")  # a directory
    assert not seal.plain_file(shop, "shop/missing.py")
    assert not seal.plain_file(shop, "shop/pri\x00cing.py")  # a path that cannot be examined at all


def test_a_session_refuses_a_linked_subject_before_any_price_or_call(shop: Path, monkeypatch):
    plain_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "pricing.py" or plain_is_symlink(self))
    client = ScriptedClient(drafted())
    session = Session("y", "y")
    with pytest.raises(SealError, match="is a link"):
        session_run(shop, client, session)
    assert client.calls == [] and session.events == [] and session.ran == []
    assert vault.read(shop)[0].tests == ()


def test_the_real_subject_is_still_read_as_before(shop: Path):
    wanted = target(shop, CRITERION)
    assert wanted.subjects == ("shop/pricing.py",) and "def total" in wanted.shown["shop/pricing.py"]
