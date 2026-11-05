"""`samt doctor` diagnoses Samt, never the project: these tests pin the difference.

The probe is the only thing here that would reach a provider, and it is fed
the fake client from tests/test_proposer.py or a hand-built completion; no
test dials out. The key is removed for every test and put back afterwards,
because `env.apply` writes to `os.environ` directly.

Four groups matter most. Nothing is written and no verdict word ever appears,
over every golden project and this repo. The key appears in no output, text
or JSON, on success or on a 401. The probe body carries every wire flag a real
run carries and not one byte of the project. And a run with no key, or with
`--offline`, makes zero calls.
"""

import inspect
import json
import os
import sys
from pathlib import Path

import httpx2
import openai
import pytest
from test_trust import OPENROUTER
from openai.types.chat import ChatCompletion
from test_cli import _Untouchable, declared_options, plain, runner, use_client
from test_languages import grammars_reloaded  # noqa: F401
from test_proposer import (
    FakeClient,
    completion_with,
    sample_project,
    status_error,
    tool_call,
    write,
)
from test_sync import listing

from datetime import datetime, timezone

import samt.doctor
from samt import doctor, languages
from samt.cli import EXIT_CONTRADICTED, EXIT_NO_REPORT, EXIT_OK, doctor_app, main
from samt.doctor import CONTINUATION, GROUPS, INDENT, NAME_WIDTH, STATUS_WIDTH, Check, Status
from samt.env import ENV_FILE, apply
from samt.measure import GOLDENS
from samt.models import Limits, Verdict
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    PROBE_MAX_TOKENS,
    PROBE_SYSTEM,
    PROBE_TOOL,
    TOOL_NAME,
    probe_request,
    resolve_model,
)
from samt.snapshot import COUNT_LIMITS

REPO = Path(__file__).resolve().parent.parent
GOLDEN = sorted(
    path for path in GOLDENS.iterdir() if (path / "FINAL_RESULT.md").exists()
)
SECRET = "sk-or-test-SECRET"
VERDICT_WORDS = tuple(verdict.value for verdict in Verdict)


@pytest.fixture(autouse=True)
def _clean_environment():
    """No key and no model override for any test; the developer's own put back
    afterwards, whatever a test or the CLI's `.env` read set. Under
    `SAMT_RECORD` nothing is popped: a recording is typed by the user at a
    terminal with the key and the model they chose in the shell (as the
    conftest and the draft recording already do; found 2026-10-13 when a
    Gemini probe recording lost `SAMT_MODEL` here)."""
    saved = {name: os.environ.get(name) for name in (KEY_ENV, MODEL_ENV)}
    if not os.environ.get("SAMT_RECORD"):
        for name in saved:
            os.environ.pop(name, None)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def probe_answer(payload=None, *, provider=None, cost=None, model=MODEL) -> ChatCompletion:
    """A completion answering the probe, with OpenRouter's extras when asked."""
    call = {
        "id": "call_probe",
        "type": "function",
        "function": {"name": PROBE_TOOL, "arguments": json.dumps({"ready": True} if payload is None else payload)},
    }
    usage = {"prompt_tokens": 58, "completion_tokens": 5, "total_tokens": 63}
    if cost is not None:
        usage["cost"] = cost
    body = {
        "id": "gen-probe",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": None, "tool_calls": [call]},
                "finish_reason": "tool_calls",
            }
        ],
        "usage": usage,
    }
    if provider is not None:
        body["provider"] = provider
    return ChatCompletion.model_validate(body)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


COMMANDS_ALONE = (
    "# goal\n\n"
    "## Phase 1 — Tests\n"
    "- `uv run pytest tests/` passes offline\n\n"
    "## Phase 2 — Package\n"
    "- `uv run pytest tests/test_build.py` passes\n"
)
"""A goal written entirely as command results. This repo's own goal was that
until each phase gained a file-and-symbol criterion, so the tests for the
`--run-tests` advice carry their own project rather than borrowing this one."""


def by_name(checks, name):
    return [check for check in checks if check.name == name]


def one(checks, name) -> Check:
    (check,) = by_name(checks, name)
    return check


def labelled(checks, label) -> Check:
    (check,) = [check for check in checks if check.label == label]
    return check


def row(status: str, label: str, detail: str = "") -> str:
    """A check line as the grid prints it: indent, status, label, detail."""
    return f"{INDENT}{status:<{STATUS_WIDTH}}  {label:<{NAME_WIDTH}}  {detail}"


def check(name, status, detail="x", **rest) -> Check:
    group = "connection" if name in (".env", "key", "model", "listed", "measured", "provider") else "project" if name in ("goal", "state") else "outline"
    return Check(name=name, group=group, label=rest.pop("label", name), status=status, detail=detail, **rest)


# --- nothing written, nothing judged --------------------------------------------


def test_doctor_writes_nothing_and_creates_no_samt_directory(monkeypatch, project: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, FakeClient(probe_answer()))
    before = listing(project)
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert listing(project) == before
    assert not (project / ".samt").exists()


def test_a_successful_probe_appends_no_history_entry(monkeypatch, project: Path):
    # The one thing a full run leaves behind; doctor is not a run.
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, FakeClient(probe_answer()))
    runner.invoke(doctor_app, [str(project)])
    runner.invoke(doctor_app, [str(project), "--json"])
    assert not (project / ".samt").exists()


@pytest.mark.parametrize("root", [*GOLDEN, REPO], ids=lambda path: path.name)
@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
def test_no_verdict_word_ever_appears_in_doctor_output(root: Path, flags):
    # Doctor quotes no criterion and no Done line, so the words cannot ride in
    # on user text either -- this repo's own criteria name all three.
    result = runner.invoke(doctor_app, [str(root), "--offline", *flags])
    assert result.exit_code in (EXIT_OK, EXIT_CONTRADICTED), result.stderr
    for word in VERDICT_WORDS:
        assert word not in result.stdout
        assert word not in result.stderr


def test_the_output_names_no_criterion_and_no_done_line(project: Path):
    result = runner.invoke(doctor_app, [str(project), "--offline"])
    assert "defines class Claim" not in result.stdout  # a criterion
    assert "render() writes the report" not in result.stdout  # a Done line


# --- the key never leaves -------------------------------------------------------


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
@pytest.mark.parametrize("outcome", ["accepted", "rejected"])
def test_the_key_appears_in_no_output(monkeypatch, project: Path, flags, outcome):
    write(project, ENV_FILE, f"{KEY_ENV}={SECRET}\n")
    client = FakeClient(probe_answer()) if outcome == "accepted" else FakeClient(error=status_error(401))
    use_client(monkeypatch, client)
    result = runner.invoke(doctor_app, [str(project), *flags])
    assert "SECRET" not in result.stdout
    assert "SECRET" not in result.stderr
    assert KEY_ENV in result.stdout  # the name is said; the value never


def test_credential_lines_carry_names_not_values(monkeypatch, project: Path):
    write(project, ENV_FILE, f"{KEY_ENV}={SECRET}\n{MODEL_ENV}=x/y\n")
    applied, problem = apply(project)
    for check in doctor.credentials(project, env_applied=applied, env_problem=problem):
        assert SECRET not in check.detail


# --- the probe ------------------------------------------------------------------


def test_the_probe_body_carries_every_wire_flag_a_real_run_sends():
    client = FakeClient(probe_answer())
    doctor.live("some/model", client=client)
    (body,) = client.calls
    assert body["model"] == "some/model"
    assert body["max_tokens"] == PROBE_MAX_TOKENS
    (tool,) = body["tools"]
    assert tool["function"]["strict"] is True
    assert tool["function"]["name"] == PROBE_TOOL
    assert body["tool_choice"] == {"type": "function", "function": {"name": PROBE_TOOL}}
    assert body["extra_body"] == {"provider": {"require_parameters": True}, "usage": {"include": True}}
    assert body["messages"][0] == {"role": "system", "content": PROBE_SYSTEM}


def test_the_probe_tool_is_not_propose_claims():
    assert PROBE_TOOL != TOOL_NAME
    assert "claim" not in PROBE_TOOL


def test_the_probe_request_takes_no_root_and_carries_no_project_text(project: Path):
    # Structural: the function cannot be handed a project, so no project can
    # be in the body. And, on the wire, none of the sample project's words are.
    assert list(inspect.signature(probe_request).parameters) == ["model"]
    client = FakeClient(probe_answer())
    doctor.live(MODEL, client=client)
    wire = json.dumps(client.calls[0])
    for text in ("src/app", "models.py", "Claim", "README", "render", "Done", "FINAL_RESULT", "PROJECT_STATE"):
        assert text not in wire
    assert "json" not in wire.lower().replace("json.", "")  # the format is the tool


def test_a_reasoning_model_has_room_to_think_before_the_call():
    assert PROBE_MAX_TOKENS >= 200


def test_a_good_answer_is_an_ok_line_in_setup_s_words_with_the_tables_standing_and_the_cost():
    check = doctor.live(MODEL, client=FakeClient(probe_answer(provider="OpenAI", cost=0.0001)))
    assert check.status is Status.OK
    # Setup's probe's words for the same reply (step 14 of the plan).
    assert check.detail.startswith("answered in the shape samt needs; ")
    assert "forced tool call" not in check.detail and "strict" not in check.detail
    # A one-field probe cannot prove enforcement: the standing is the
    # table's, and for OpenRouter that is "forwarded".
    assert "openrouter passes the shape on to the model's own provider, which may not hold replies to it" in check.detail
    assert "holds each reply" not in check.detail
    assert "via OpenAI" in check.detail
    assert "58 tokens in, 5 out ($0.0001)" in check.detail
    assert check.tokens == {"in": 58, "out": 5}


def test_the_strict_word_on_the_provider_line_is_the_tables_per_row():
    from samt import providers

    for name, expected in (
        ("openai", "the provider holds each reply to that shape (documented)"),
        ("groq", "groq does not hold replies to that shape (documented)"),
        ("xai", "whether xai holds replies to that shape is not known"),
    ):
        selection = providers.select({providers.PROVIDERS[name].key_env: "k"})
        check = doctor.live("m", client=FakeClient(probe_answer(model="m")), selection=selection)
        assert check.status is Status.OK
        assert f"answered in the shape samt needs; {expected}; " in check.detail, name
        assert f"unrecorded: no probe on {name} is recorded in Samt's tests yet" in check.detail


def test_a_recorded_provider_is_not_said_unrecorded(monkeypatch):
    from samt import providers

    monkeypatch.setattr(providers, "RECORDED", frozenset({"openrouter"}))
    check = doctor.live(MODEL, client=FakeClient(probe_answer()))
    assert "unrecorded" not in check.detail
    assert check.detail.endswith("58 tokens in, 5 out")


@pytest.mark.parametrize(("cost", "shown"), [(0.0001, "0.0001"), (0.000044, "0.000044"), (0.0, "0.00"), (1.5, "1.5")])
def test_a_tiny_cost_never_reads_as_free(cost, shown):
    # Seen live: 87 tokens in, 6 out is $0.00004, which `.4f` prints as 0.0000.
    check = doctor.live(MODEL, client=FakeClient(probe_answer(cost=cost)))
    assert f"(${shown})" in check.detail


def test_an_answer_from_a_different_model_name_is_said():
    check = doctor.live("a/b", client=FakeClient(probe_answer(model="a/b-2025")))
    assert "; answered as a/b-2025; " in check.detail
    same = doctor.live(MODEL, client=FakeClient(probe_answer()))
    assert "answered as" not in same.detail


def test_a_prose_answer_is_a_fail():
    check = doctor.live(MODEL, client=FakeClient(completion_with({"content": "Sure, ready!"})))
    assert check.status is Status.FAIL
    assert "prose" in check.detail and PROBE_TOOL in check.detail


@pytest.mark.parametrize("payload", [{"ready": "yes"}, {"ready": True, "extra": 1}, {}, [True]])
def test_arguments_outside_the_probe_schema_are_a_fail_naming_strict(payload):
    check = doctor.live(MODEL, client=FakeClient(probe_answer(payload)))
    assert check.status is Status.FAIL
    assert "strict function calling is not enforced" in check.detail
    assert MODEL in check.detail


def test_running_out_of_room_on_the_probe_does_not_talk_about_the_goal():
    completion = tool_call({"ready": True}, name=PROBE_TOOL, finish_reason="length")
    check = doctor.live(MODEL, client=FakeClient(completion))
    assert check.status is Status.FAIL
    assert "reasoning model" in check.detail
    assert "split the goal" not in check.detail


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (status_error(401), KEY_ENV),
        (status_error(402), "credits"),
        (status_error(404, "No endpoints found that support tool use."), "supports tools"),
        (status_error(404, "not found"), "Check the model id"),
        (status_error(400, "nobody/no-such-model is not a valid model ID"), "no model named"),
        (status_error(429), "rate limit"),
        (status_error(502), MODEL_ENV),
        (status_error(503), MODEL_ENV),
        (
            openai.APIConnectionError(
                request=httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
            ),
            "reach",
        ),
    ],
    ids=["401", "402", "404-tools", "404-model", "400-model", "429", "502", "503", "connection"],
)
def test_each_provider_failure_is_a_fail_with_the_clis_message(error, expected):
    check = doctor.live(MODEL, client=FakeClient(error=error))
    assert check.status is Status.FAIL
    assert expected in check.detail


def test_an_unrelated_exception_is_a_bug_not_a_fail():
    with pytest.raises(TypeError):
        doctor.live(MODEL, client=FakeClient(error=TypeError("boom")))


def test_resolve_model_prefers_the_argument_then_the_variable_then_the_default(monkeypatch):
    assert resolve_model() == MODEL
    monkeypatch.setenv(MODEL_ENV, "env/model")
    assert resolve_model() == "env/model"
    assert resolve_model("arg/model") == "arg/model"
    monkeypatch.setenv(MODEL_ENV, "")
    assert resolve_model() == MODEL


# --- credentials ------------------------------------------------------------------


def credentials(root: Path):
    applied, problem = apply(root)
    return doctor.credentials(root, env_applied=applied, env_problem=problem)


def test_a_key_from_dotenv_is_reported_as_from_dotenv(tmp_path: Path):
    write(tmp_path, ENV_FILE, f"{KEY_ENV}={SECRET}\n")
    checks = credentials(tmp_path)
    assert one(checks, ".env").detail == f"read; set {KEY_ENV}"
    key = one(checks, "key")
    assert key.status is Status.OK and key.detail == f"{KEY_ENV} from {tmp_path.resolve() / ENV_FILE}"


def test_a_key_from_the_shell_is_reported_as_from_the_environment(monkeypatch, tmp_path: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)
    checks = credentials(tmp_path)
    assert one(checks, ".env").detail == "none; the shell's environment is used"
    assert one(checks, "key").detail == f"{KEY_ENV} from the environment"


def test_the_shell_winning_over_dotenv_is_said(monkeypatch, tmp_path: Path):
    # The confusion doctor exists to end: "I changed the key in .env, why is
    # the old one used?" -- because the shell exports one, and the shell wins.
    monkeypatch.setenv(KEY_ENV, "sk-or-shell")
    write(tmp_path, ENV_FILE, f"{KEY_ENV}={SECRET}\n")
    checks = credentials(tmp_path)
    assert one(checks, ".env").detail == "read; set nothing (the shell already exports what it names)"
    assert one(checks, "key").detail == f"{KEY_ENV} from the environment ({ENV_FILE} also names it; the shell wins)"


def test_a_dotenv_naming_nothing_samt_reads_is_said(tmp_path: Path):
    write(tmp_path, ENV_FILE, "DATABASE_URL=postgres://x\n")
    assert one(credentials(tmp_path), ".env").detail == "read; set nothing (it names nothing Samt reads)"


def test_an_exported_empty_key_is_a_fail(monkeypatch, tmp_path: Path):
    monkeypatch.setenv(KEY_ENV, "")
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.FAIL and key.detail == f"{KEY_ENV} is exported but empty"


def test_an_empty_key_in_dotenv_is_a_fail(tmp_path: Path):
    write(tmp_path, ENV_FILE, f"{KEY_ENV}=\n")
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.FAIL and key.detail == f"{KEY_ENV} in {tmp_path.resolve() / ENV_FILE} is empty"


def test_a_missing_key_is_a_fail_naming_both_places(tmp_path: Path):
    # The project's own .env, as a path the user can open: "ROOT" was the
    # argument's name in the help text, printed as written (found 2026-10-10).
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.FAIL
    assert key.detail == f"missing: samt setup at a terminal stores one, or set {KEY_ENV} in the shell or {tmp_path.resolve() / ENV_FILE}"
    assert "ROOT/" not in key.detail


def test_the_key_line_says_a_stored_key_and_never_its_value(monkeypatch, tmp_path: Path):
    from samt import keystore

    keystore.write(KEY_ENV, SECRET)
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.OK
    assert key.detail == "stored for OpenRouter in the test store (samt setup --forget-key removes it)"
    # The environment wins, and the line says the stored one is there, unused.
    monkeypatch.setenv(KEY_ENV, "sk-or-shell")
    key = one(credentials(tmp_path), "key")
    assert key.detail == f"{KEY_ENV} from the environment; a key is stored too, unused: the environment wins"
    # Exported but empty: the stored key is used, and said.
    monkeypatch.setenv(KEY_ENV, "")
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.OK
    assert key.detail == f"stored for OpenRouter in the test store (samt setup --forget-key removes it); {KEY_ENV} is exported but empty, so the stored key is used"
    # Kept in the file: the path, which holds no secret.
    monkeypatch.delenv(KEY_ENV)
    written = keystore.write(KEY_ENV, SECRET, store="file")
    key = one(credentials(tmp_path), "key")
    assert key.detail == f"stored for OpenRouter in {written.where} (samt setup --forget-key removes it)"
    for check in credentials(tmp_path):
        assert SECRET not in check.detail and SECRET not in (check.hint or "")


def test_the_key_line_warns_where_automatic_work_is_not_bound_and_says_another_key(monkeypatch, tmp_path: Path):
    from samt import keystore, trust
    from samt.proposer import OPENROUTER_URL
    from samt.trust import Consent, Destination

    luna = Destination(provider="openrouter", model=MODEL, base_url=OPENROUTER_URL)
    monkeypatch.setenv(KEY_ENV, "sk-or-a")
    trust.save(tmp_path, Consent(mode="automatic", daily_limit_usd=2.0, destination=luna))
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.WARN and key.detail == f"{KEY_ENV} from the environment"
    assert key.hint == "automatic work here is not bound to a key; samt setup at a terminal binds it"
    digest = keystore.digest(KEY_ENV, "sk-or-a", create=True)
    trust.save(tmp_path, Consent(mode="automatic", daily_limit_usd=2.0, destination=luna, key_digest=digest))
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.OK and key.detail == f"{KEY_ENV} from the environment; the key confirmed at samt setup"
    assert key.hint is None
    monkeypatch.setenv(KEY_ENV, "sk-or-b")
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.WARN
    assert key.hint == "not the key confirmed at samt setup: automatic work with it is refused until samt setup at a terminal confirms it"
    # Not Automatic: said, not warned.
    trust.save(tmp_path, Consent(mode="balanced", destination=luna, key_digest=digest))
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.OK and key.hint.startswith("not the key confirmed at samt setup")


def test_the_key_line_fails_with_the_stores_words_when_it_does_not_answer(monkeypatch, tmp_path: Path):
    from samt import keystore

    keystore.write(KEY_ENV, SECRET)
    keystore._record(KEY_ENV, "keyring", "the macOS Keychain")

    def refuse():
        raise keystore.Unanswered("the macOS Keychain is not available here (RuntimeError: locked)")

    monkeypatch.setattr(keystore, "backend", refuse)
    key = one(credentials(tmp_path), "key")
    assert key.status is Status.FAIL
    assert key.detail == "stored for OpenRouter: the macOS Keychain did not answer: the macOS Keychain is not available here (RuntimeError: locked)"
    assert key.hint == keystore.ELSEWHERE


def test_an_unreadable_dotenv_is_a_warn_and_the_other_lines_still_come(tmp_path: Path):
    (tmp_path / ENV_FILE).mkdir()  # unreadable on every platform, no permissions needed
    checks = credentials(tmp_path)
    env = one(checks, ".env")
    assert env.status is Status.WARN and "continuing without it" in env.detail
    assert [check.name for check in checks] == [".env", "endpoint", "key", "model"]


def test_the_model_line_names_its_source(monkeypatch, tmp_path: Path):
    assert one(credentials(tmp_path), "model").detail == f"{MODEL} (the measured default on openrouter; not confirmed listed: no key)"
    monkeypatch.setenv(MODEL_ENV, "env/model")
    assert one(credentials(tmp_path), "model").detail == f"env/model ({MODEL_ENV} from the environment)"
    monkeypatch.setenv(MODEL_ENV, "")
    assert one(credentials(tmp_path), "model").detail == f"{MODEL} (the measured default on openrouter; not confirmed listed: no key; {MODEL_ENV} is set but empty)"
    monkeypatch.delenv(MODEL_ENV)
    write(tmp_path, ENV_FILE, f"{MODEL_ENV}=file/model\n")
    assert one(credentials(tmp_path), "model").detail == f"file/model ({MODEL_ENV} from {ENV_FILE})"


def test_the_measured_line_says_the_destinations_standing_and_where_it_comes_from(monkeypatch, tmp_path: Path):
    from samt import measure, providers
    from samt.trust import Destination

    # The default destination ships a standing: ok, in the measure's words, with what the default means.
    line = doctor.measured(providers.select())
    assert line.status is Status.OK and line.group == "connection"
    # In the user's words since step 8 of the plan: what was run, and whose runs.
    assert line.detail == f"{MODEL} on openrouter did not clear the bar on the sample projects (the runs shipped with samt)"
    assert line.hint == doctor.OFF_BY_DEFAULT_HINT
    # A destination never measured: warn, and the hint names the command.
    monkeypatch.setenv(MODEL_ENV, "nobody/measured-this")
    line = doctor.measured(providers.select())
    assert line.status is Status.WARN
    assert line.detail == "nobody/measured-this on openrouter is not measured; samt measure says how it does on the sample projects"
    assert line.hint == doctor.NOT_MEASURED_HINT
    # Measured here and cleared: ok, whose runs and when, no hint.
    mine = Destination(provider="openrouter", model="nobody/measured-this", base_url=measure.OPENROUTER_URL)
    run = measure.Run(at="2026-10-09T10:00:00Z", run="run1", admitted=4, hits=4, planted=4, found=4, calls=40, cost=None)
    measure.save(measure.Entry(destination=mine, goldens=measure.digest(), observe=(run, run.model_copy(update={"run": "run2"}))))
    line = doctor.measured(providers.select())
    assert line.status is Status.OK and line.hint is None
    assert line.detail == "nobody/measured-this on openrouter cleared the bar on your 2 recorded runs (2026-10-09)"
    # The same model through another row is another destination, not measured.
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    line = doctor.measured(providers.select())
    assert line.status is Status.WARN and line.detail.startswith("nobody/measured-this on openai is not measured")
    # No metric on any of these lines.
    assert "precision" not in line.detail and "recall" not in line.detail


def test_the_endpoint_line_says_the_provider_was_chosen_at_setup_and_names_another_exported_key(monkeypatch, tmp_path: Path):
    from samt import keystore, trust
    from samt.proposer import OPENROUTER_URL
    from samt.trust import Consent, Destination

    monkeypatch.setenv("OPENAI_API_KEY", "k")
    trust.save(tmp_path, Consent(mode="balanced", destination=Destination(provider="openrouter", model=MODEL, base_url=OPENROUTER_URL)))
    endpoint = one(credentials(tmp_path), "endpoint")
    assert endpoint.status is Status.OK
    assert endpoint.detail.startswith("openrouter at https://openrouter.ai/api/v1 (chosen at samt setup on 20")
    assert endpoint.hint == "OPENAI_API_KEY is in the environment; SAMT_PROVIDER=openai uses it"
    # Another project, nothing exported: the one key stored.
    (tmp_path / "other").mkdir()
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv(KEY_ENV, raising=False)
    keystore.write("DEEPSEEK_API_KEY", "sk-deep")
    endpoint = one(credentials(tmp_path / "other"), "endpoint")
    # The provider by its name, and where its key is kept (item 16 of
    # the plan): a variable's name read as one to create.
    assert endpoint.detail == "deepseek at https://api.deepseek.com/beta (the key stored for DeepSeek (in the test store))"


def test_the_model_line_says_when_the_measured_default_outranks_the_chosen_model(monkeypatch, tmp_path: Path, capsys):
    # Found 2026-10-10: `samt .` said it beside the price and the doctor
    # dropped it. The words are the resolution's, so the two cannot drift.
    import samt.cli
    from samt import trust
    from samt.proposer import OPENROUTER_URL, resolution
    from samt.trust import Consent, Destination

    chosen = Destination(provider="openrouter", model="openai/gpt-4.1", base_url=OPENROUTER_URL)
    trust.save(tmp_path, Consent(mode="balanced", destination=chosen))
    line = one(credentials(tmp_path), "model")
    assert line.status is Status.OK and line.detail.startswith("openai/gpt-4.1 (chosen at samt setup on ")
    found = resolution(None, tmp_path)
    assert line.hint == found.note and found.note.startswith(f"the measured default on openrouter is {MODEL} (")
    # The same words `samt .` prints beneath its four items, for the same project.
    _, noted = samt.cli.model_item(tmp_path, trust.load(tmp_path)[0], "openai/gpt-4.1")
    assert noted == (line.hint,)
    # Text and JSON carry it; the probe still goes to the chosen model.
    result = runner.invoke(doctor_app, [str(tmp_path), "--offline", "--json"])
    [model] = [check for check in json.loads(result.stdout)["checks"] if check["name"] == "model"]
    assert model["status"] == "ok" and model["hint"] == found.note
    text = runner.invoke(doctor_app, [str(tmp_path), "--offline"]).stdout
    assert doctor.render_hint(found.note)[0] in text.splitlines()
    # Chosen the measured default itself, derived, or named by the environment: no hint.
    trust.save(tmp_path, Consent(mode="balanced", destination=Destination(provider="openrouter", model=MODEL, base_url=OPENROUTER_URL)))
    assert one(credentials(tmp_path), "model").hint is None
    (tmp_path / "other").mkdir()
    assert one(credentials(tmp_path / "other"), "model").hint is None
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1")
    assert one(credentials(tmp_path), "model").hint is None


def test_the_measured_line_warns_where_every_investigator_reply_failed_and_counts_the_rest(monkeypatch, tmp_path: Path):
    # Found 2026-10-10: xiaomi/mimo-v2.6-flash read "ok ... below the bar"
    # while its investigator failed every turn, 36 of 36. The count is the
    # measure's words (`measure.failed_words`), so this module never names
    # the investigation's flags.
    from samt import measure, providers
    from samt.trust import Destination

    every = dict.fromkeys(measure.MEASURED_ON, "a reply that fit nothing")
    mine = Destination(provider="openrouter", model="x/fails-deep", base_url=measure.OPENROUTER_URL)
    dead = measure.Run(at="2026-10-09T10:00:00Z", run="run1", admitted=0, hits=0, planted=4, found=0, calls=36, cost=0.01, failed=every)
    fine = measure.Plain(at="2026-10-09T10:00:00Z", run="run1", accused=dict.fromkeys(measure.MEASURED_ON, ""), calls=18, cost=0.01)
    measure.save(measure.Entry(destination=mine, goldens=measure.digest(), observe=(dead, dead.model_copy(update={"run": "run2"})), plain=(fine, fine.model_copy(update={"run": "run2"}))))
    monkeypatch.setenv(MODEL_ENV, "x/fails-deep")
    line = doctor.measured(providers.select())
    assert line.status is Status.WARN
    assert line.detail == "x/fails-deep on openrouter did not clear the bar on the sample projects (your 2 runs)"
    assert line.hint == (
        "investigator replies failed on 36 of 36 sample projects: samt check --deep will not work with it; "
        "samt check replies failed on 0 of 36 sample projects"
    )
    # Some failed, not all: the status is today's, and the rate joins the hint.
    some = dict.fromkeys(("stub", "web", "fresh"), "a reply that fit nothing")
    partial = dead.model_copy(update={"admitted": 4, "hits": 2, "found": 2, "failed": some})
    measure.save(measure.Entry(destination=mine, goldens=measure.digest(), observe=(partial, partial.model_copy(update={"run": "run2", "failed": {}})), plain=(fine, fine.model_copy(update={"run": "run2"}))))
    line = doctor.measured(providers.select())
    assert line.status is Status.OK
    assert line.hint == f"{doctor.OFF_BY_DEFAULT_HINT}; investigator replies failed on 3 of 36 sample projects; samt check replies failed on 0 of 36 sample projects"
    # None failed: today's line, unchanged (the shipped default).
    monkeypatch.delenv(MODEL_ENV)
    line = doctor.measured(providers.select())
    assert line.status is Status.OK and line.hint == doctor.OFF_BY_DEFAULT_HINT


# --- the two input files -----------------------------------------------------------


def test_a_missing_goal_file_does_not_hide_a_broken_state_file(tmp_path: Path):
    write(tmp_path, "PROJECT_STATE.md", "# state\n\n## Current phase\n1\n\n## Done\n")
    goal, state, _agent, probes, _timeout = doctor.inputs(tmp_path)
    assert goal.status is Status.FAIL and "FINAL_RESULT.md not found" in goal.detail
    assert state.status is Status.FAIL and "missing the" in state.detail
    # A goal that cannot be read is the goal line's to say; the probes line
    # states the rule and nothing about this project.
    assert probes.status is Status.OK and probes.detail == "probes and sealed tests: Python only"


# --- probes and sealed tests: Python only, said per paired line ----------------------


def test_the_probes_line_says_python_only_and_names_nothing_when_no_paired_line_is_elsewhere(project: Path):
    probes = one(doctor.inputs(project), "probes")
    assert probes.status is Status.OK and probes.group == "project"
    assert probes.detail == "probes and sealed tests: Python only; no paired line here names another language"
    write(
        project,
        "FINAL_RESULT.md",
        "# goal\n\n## Phase 1 — Auth\n- `pytest tests/test_auth.py` passes and `src/auth.py` defines `def login`\n",
    )
    assert one(doctor.inputs(project), "probes").status is Status.OK


def test_the_probes_line_warns_naming_each_paired_line_in_another_language_by_number_and_kind(project: Path):
    # A Kotlin or Ruby user learns before the first run that the pair will
    # read "not probed", by criterion number and file kind -- never the
    # line's text (the first rule of the doctor boundary).
    write(
        project,
        "FINAL_RESULT.md",
        "# goal\n\n## Phase 1 — Auth\n"
        "- `gradle test` passes and `src/Auth.kt` defines `fun login`\n"
        "- `pytest tests/test_auth.py` passes and `src/auth.py` defines `def login`\n"
        "- `src/Auth.kt` defines `class Auth`\n"
        "- `rake test` passes and `lib/cart.rb` defines `def total`\n"
        "- TODO: a placeholder with `gradle test` and `src/X.kt` defines `fun x`\n",
    )
    probes = one(doctor.inputs(project), "probes")
    assert probes.status is Status.WARN
    assert probes.detail == (
        'probes and sealed tests: Python only -- 2 paired lines in this goal name .kt and .rb files and will read "not probed" (1.1, 1.4)'
    )
    assert "fun login" not in probes.detail and "cart" not in probes.detail
    assert probes.hint is not None and "still run and judged" in probes.hint
    write(
        project,
        "FINAL_RESULT.md",
        "# goal\n\n## Phase 1 — Auth\n- `swift test` passes and `Sources/Auth.swift` defines `func login`\n",
    )
    probes = one(doctor.inputs(project), "probes")
    assert probes.detail.endswith('1 paired line in this goal names .swift files and will read "not probed" (1.1)')


def test_the_timeout_line_says_the_recorded_answer_or_the_default_and_how_to_change_it(project: Path):
    # Piece 7 of the plan (2026-10-13): the limit each
    # test command gets here, in the project group, where a slow suite's user
    # looks before the first run. Never a verdict: a number and its source.
    from samt.trust import Consent, save

    line = one(doctor.inputs(project), "timeout")
    assert line.status is Status.OK and line.group == "project"
    assert line.detail == "120s per test command, the default"
    assert line.hint == "samt setup --timeout SECONDS remembers another for this project; --timeout SECONDS on one run"
    save(project, Consent(mode="balanced", timeout=600))
    line = one(doctor.inputs(project), "timeout")
    assert line.status is Status.OK and line.detail == "600s per test command, set at samt setup"
    assert line.hint is None


def test_the_goal_line_counts_phases_criteria_commands_and_placeholders():
    goal = one(doctor.inputs(REPO), "goal")
    assert goal.detail == "FINAL_RESULT.md: 22 phases, 45 criteria; 23 need --run-tests, 0 TODO"


def test_a_mixed_goal_is_ok_with_no_hint():
    # This repo's own goal: one command criterion and one file criterion per
    # phase, so a plain `samt .` has something to ask about and there is
    # nothing to advise.
    goal = one(doctor.inputs(REPO), "goal")
    assert goal.status is Status.OK
    assert goal.hint is None


def test_a_goal_of_commands_alone_is_a_warn_whose_hint_names_the_flag(project: Path):
    # The counts stay on the check line; the advice is a hint beneath it.
    write(project, "FINAL_RESULT.md", COMMANDS_ALONE)
    goal = one(doctor.inputs(project), "goal")
    assert goal.status is Status.WARN
    assert goal.hint == "every criterion names a command result: plain `samt check` calls no model; pass --run-tests"
    assert "pass --run-tests" not in goal.detail


def test_a_goal_of_file_criteria_is_ok_with_no_hint(project: Path):
    goal = one(doctor.inputs(project), "goal")
    assert goal.status is Status.OK
    assert goal.detail == "FINAL_RESULT.md: 2 phases, 3 criteria; 0 need --run-tests, 0 TODO"
    assert goal.hint is None


def test_a_goal_of_placeholders_alone_is_a_warn(project: Path):
    write(project, "FINAL_RESULT.md", "# goal\n\n## Phase 1 — TODO\n- TODO write the goal\n")
    goal = one(doctor.inputs(project), "goal")
    assert goal.status is Status.WARN
    assert goal.detail.endswith("1 TODO")
    assert goal.hint is not None and "every criterion is a TODO placeholder" in goal.hint


def test_the_state_line_counts_done_items(project: Path):
    state = one(doctor.inputs(project), "state")
    assert state.status is Status.OK
    assert state.detail == "PROJECT_STATE.md: five sections present, 2 Done items"


# --- the outline -------------------------------------------------------------------


def test_files_are_grouped_by_language_with_symbol_counts(project: Path):
    checks = doctor.outline(project)
    assert checks[0].label == "files" and checks[0].detail == "5 files, 1 with symbols"
    assert labelled(checks, "Python").detail == "2 files, 1 with symbols, 1 nothing declared"
    empty = labelled(checks, "empty")
    assert empty.detail == "1 file declares nothing at top level"
    assert empty.items == ["src/app/__init__.py"]
    assert all(check.group == "outline" and check.name == "outline" for check in checks)


def test_files_the_outline_does_not_read_are_folded_to_the_top_kinds(project: Path):
    write(project, "notes.txt", "x")
    write(project, "Makefile", "all:\n")
    write(project, "data.csv", "a,b\n")
    other = labelled(doctor.outline(project), "other")
    assert other.detail == "6 files in 4 kinds Samt does not outline: 3 .md, 1 (no extension), 1 .csv (+1 kind)"
    assert other.items == ["3 .md", "1 (no extension)", "1 .csv", "1 .txt"]


def test_a_source_kind_with_no_outline_is_counted_on_the_other_line_and_is_never_a_warning(project: Path):
    # The snapshot notes such a file under its line and once per kind; the
    # doctor already counts the kind on `other`, so neither note is a line
    # of its own here, and neither is a warning.
    write(project, "src/Main.scala", "object Main\n")
    checks = doctor.outline(project)
    other = labelled(checks, "other")
    assert "1 .scala" in other.items
    # The consequence rides on the `other` line, for the source kinds alone.
    assert other.detail.endswith("; .scala: no symbol can be checked there, only that a file exists and a quoted command")
    assert ".md:" not in other.detail
    assert not [check for check in checks if check.label == "note"]
    assert not [check for check in checks if "scala" in check.detail and check.label != "other"]


def test_a_typescript_project_gets_its_own_lines():
    labels = [check.label for check in doctor.outline(GOLDENS / "web")]
    assert "TypeScript" in labels and "TSX" in labels


def test_a_dead_grammar_is_one_warn_line_naming_the_language(
    tmp_path: Path, monkeypatch, grammars_reloaded  # noqa: F811
):
    real = languages.importlib.import_module

    def import_module(name: str):
        if name == "tree_sitter_go":
            raise ImportError("No module named 'tree_sitter_go'")
        return real(name)

    monkeypatch.setattr(languages.importlib, "import_module", import_module)
    write(tmp_path, "main.go", "package main\n\nfunc Main() {}\n")
    write(tmp_path, "tool.py", "def main():\n    pass\n")
    checks = doctor.outline(tmp_path)
    warns = [check for check in checks if check.status is Status.WARN]
    assert [(check.label, check.detail) for check in warns] == [
        ("Go", "1 file, parser unavailable (ImportError: No module named 'tree_sitter_go')")
    ]
    assert labelled(checks, "Python").detail == "1 file, 1 with symbols"


def test_a_snapshot_cap_that_fired_is_a_warn_line(monkeypatch, project: Path):
    monkeypatch.setattr(samt.doctor, "COUNT_LIMITS", Limits(max_files=1))
    checks = doctor.outline(project)
    assert any(check.status is Status.WARN for check in checks)


def test_a_note_on_a_file_is_grouped_by_its_reason(tmp_path: Path):
    write(tmp_path, "bundle.min.js", "var a=1;")
    write(tmp_path, "bad.py", "def (:\n")
    checks = doctor.outline(tmp_path)
    assert labelled(checks, "minified").detail == "1 file, not outlined"
    assert labelled(checks, "syntax").detail == "1 file, not outlined, not valid Python"


def test_an_empty_project_is_zero_files_and_ok(tmp_path: Path):
    (check,) = doctor.outline(tmp_path)
    assert check.status is Status.OK and check.detail == "0 files, 0 with symbols"


def test_the_outline_walks_with_the_counting_caps(monkeypatch, project: Path):
    seen = []
    real = samt.doctor.take

    def take(root, limits):
        seen.append(limits)
        return real(root, limits)

    monkeypatch.setattr(samt.doctor, "take", take)
    doctor.outline(project)
    assert seen == [COUNT_LIMITS]


# --- the command ---------------------------------------------------------------------


def test_no_key_means_zero_calls_a_skip_and_exit_1(monkeypatch, project: Path):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert row("FAIL", "key", "missing") in result.stdout
    assert row("skip", "provider", "no key") in result.stdout
    assert "calling" not in result.stdout
    assert result.stdout.splitlines()[0] == "FAIL  samt is not ready to run here; 1 check failed (key)"


def test_offline_makes_zero_calls_and_says_skipped(monkeypatch, project: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project), "--offline"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert row("skip", "provider", "--offline") in result.stdout
    assert "calling" not in result.stdout
    assert result.stdout.splitlines()[0] == "ok    samt is ready to run here; provider not tested (--offline)"


def test_the_calling_line_is_printed_before_the_call(monkeypatch, project: Path):
    # Even when the call fails: the price was on screen before money moved.
    # Since step 8 of the plan (decided 2026-10-25) it is the one
    # line printed before the probe, on stderr, naming the model and where
    # it goes; the checks follow once every one is in, the summary first.
    monkeypatch.setenv(KEY_ENV, SECRET)
    client = FakeClient(error=status_error(402))
    seen: list[tuple[str, str]] = []
    create = client.chat.completions.create

    def watched(**kwargs):
        sys.stderr.flush()
        sys.stdout.flush()
        seen.append((sys.stderr.buffer.getvalue().decode("utf-8"), sys.stdout.buffer.getvalue().decode("utf-8")))
        return create(**kwargs)

    client.chat.completions.create = watched
    use_client(monkeypatch, client)
    result = runner.invoke(doctor_app, [str(project)])
    [(err, out)] = seen
    assert err.splitlines() == [f"samt: calling {MODEL} via openrouter at https://openrouter.ai/api/v1 once: a fixed probe, no project content is sent"]
    assert out == ""
    lines = result.stdout.splitlines()
    assert lines[0] == "FAIL  samt is not ready to run here; 1 check failed (provider)"
    assert row("FAIL", "provider", "OpenRouter account has insufficient credits.") in lines
    assert "calling" not in result.stdout
    assert result.exit_code == EXIT_CONTRADICTED


def test_the_groups_are_headed_and_ordered(monkeypatch, project: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, FakeClient(probe_answer()))
    result = runner.invoke(doctor_app, [str(project)])
    lines = result.stdout.splitlines()
    headings = [line for line in lines if not line.startswith(" ") and line[:4].strip() not in {s.value for s in Status}]
    assert headings == list(GROUPS)
    # Each heading is followed by its own checks and nothing else.
    order = [line.split()[1] for line in lines if line.startswith(INDENT) and line[len(INDENT)] != " "]
    assert order[:7] == [".env", "endpoint", "key", "model", "listed", "provider", "measured"]
    assert order[7:12] == ["goal", "state", "agent", "probes", "timeout"]
    assert order[12] == "files"


def test_advice_is_a_wrapped_continuation_under_its_check(project: Path):
    write(project, "FINAL_RESULT.md", COMMANDS_ALONE)
    text = doctor.render_text(doctor.inputs(project))
    lines = text.splitlines()
    goal = next(i for i, line in enumerate(lines) if line.startswith(row("warn", "goal")))
    assert lines[goal + 1].startswith(CONTINUATION + "every criterion names a command result")
    assert lines[goal + 2].startswith(CONTINUATION)  # wrapped at a fixed width, not the terminal's
    assert all(len(line) <= 80 for line in lines[goal + 1 : goal + 3])
    assert lines[goal + 3].startswith(row("ok", "state"))


def test_folded_lists_stay_folded_unless_verbose(project: Path):
    checks = doctor.outline(project)
    default = doctor.render_text(checks)
    assert "src/app/__init__.py" not in default
    verbose = doctor.render_text(checks, verbose=True)
    assert CONTINUATION + "src/app/__init__.py" in verbose
    assert CONTINUATION + "3 .md" in verbose


def test_verbose_lists_every_item_one_per_line(monkeypatch, project: Path):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project), "--offline", "--verbose"])
    lines = result.stdout.splitlines()
    empty = lines.index(row("ok", "empty", "1 file declares nothing at top level"))
    assert lines[empty + 1] == CONTINUATION + "src/app/__init__.py"
    other = next(i for i, line in enumerate(lines) if line.startswith(row("ok", "other")))
    assert lines[other + 1] == CONTINUATION + "3 .md"
    assert all(len(line) < 80 for line in lines[other + 1 : other + 2])


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (
            [("goal", Status.OK, "goal", "x")],
            "ok    samt is ready to run here",
        ),
        (
            [("goal", Status.WARN, "goal", "x"), ("outline", Status.WARN, "Go", "x")],
            "warn  samt is ready to run here; 2 warnings (goal, Go)",
        ),
        (
            [("provider", Status.SKIP, "provider", "no key")],
            "ok    samt is ready to run here; provider not tested (no key)",
        ),
        (
            [("goal", Status.WARN, "goal", "x"), ("provider", Status.SKIP, "provider", "--offline")],
            "warn  samt is ready to run here; 1 warning (goal); provider not tested (--offline)",
        ),
        (
            [("key", Status.FAIL, "key", "x"), ("goal", Status.WARN, "goal", "x")],
            "FAIL  samt is not ready to run here; 1 check failed (key)",
        ),
        (
            [("key", Status.FAIL, "key", "x"), ("goal", Status.FAIL, "goal", "x"), ("state", Status.FAIL, "state", "x")],
            "FAIL  samt is not ready to run here; 3 checks failed (key, goal, state)",
        ),
    ],
    ids=["ok", "warnings", "skip", "warn-and-skip", "one-fail", "three-fails"],
)
def test_the_first_line_speaks_about_samts_readiness_and_names_the_lines(lines, expected):
    # "samt is ready", never "the project is": the fold is `exit_code`'s, with
    # the labels named so CI shows what to fix without scrolling up.
    checks = [check(name, status, detail, label=label) for name, status, label, detail in lines]
    assert doctor.summary_line(checks) == expected
    # First since step 8 of the plan: it is the verdict on whether samt can run here.
    assert doctor.render_text(checks).splitlines()[0] == expected


def test_in_json_mode_stdout_is_the_document_and_the_calling_line_is_on_stderr(
    monkeypatch, project: Path
):
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, FakeClient(probe_answer(provider="OpenAI")))
    result = runner.invoke(doctor_app, [str(project), "--json"])
    assert result.exit_code == EXIT_OK, result.stderr
    document = json.loads(result.stdout)
    assert result.stderr.strip() == (
        f"samt: calling {MODEL} via openrouter at https://openrouter.ai/api/v1 once: "
        "a fixed probe, no project content is sent"
    )
    assert document["doctor_version"] == 1
    assert document["offline"] is False
    assert isinstance(document["samt_version"], str)
    names = [check["name"] for check in document["checks"]]
    assert names[:12] == [
        ".env", "endpoint", "key", "model", "listed", "provider", "measured", "goal", "state", "agent", "probes", "timeout"
    ]
    assert set(names[12:]) == {"outline"}
    endpoint = document["checks"][1]
    assert endpoint == {
        "name": "endpoint",
        "group": "connection",
        "label": "endpoint",
        "status": "ok",
        "detail": "openrouter at https://openrouter.ai/api/v1 (the one key exported, OPENROUTER_API_KEY)",
    }
    provider = document["checks"][5]
    assert provider == {
        "name": "provider",
        "group": "connection",
        "label": "provider",
        "status": "ok",
        "detail": (
            "answered in the shape samt needs; openrouter passes the shape on to the model's "
            "own provider, which may not hold replies to it; via OpenAI; 58 tokens in, 5 out; "
            "unrecorded: no probe on openrouter is recorded in Samt's tests yet"
        ),
        "tokens": {"in": 58, "out": 5},
    }
    keys = {"name", "group", "label", "status", "detail", "hint", "items", "tokens"}
    assert all(set(check) <= keys for check in document["checks"])
    empty = next(check for check in document["checks"] if check["label"] == "empty")
    assert empty["items"] == ["src/app/__init__.py"]  # the full list, whatever the fold
    assert "samt is ready" not in result.stdout  # the summary line is text only


def test_exit_codes_fold_only_fails():
    ok = check("goal", Status.OK)
    warn = check("goal", Status.WARN)
    skip = check("provider", Status.SKIP)
    fail = check("key", Status.FAIL)
    assert doctor.exit_code([ok, warn, skip]) == EXIT_OK
    assert doctor.exit_code([ok, warn, skip, fail]) == EXIT_CONTRADICTED
    assert doctor.exit_code([]) == EXIT_OK


def test_a_root_that_is_not_a_directory_is_exit_2_with_nothing_written(tmp_path: Path):
    result = runner.invoke(doctor_app, [str(tmp_path / "missing")])
    assert result.exit_code == EXIT_NO_REPORT
    assert "is not a directory" in result.stderr
    assert result.stdout == ""
    assert not (tmp_path / "missing").exists()


def test_a_bug_is_exit_2_with_a_traceback(monkeypatch, project: Path):
    def broken(root):
        raise TypeError("boom")

    monkeypatch.setattr(samt.doctor, "outline", broken)
    result = runner.invoke(doctor_app, [str(project), "--offline"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "internal error" in result.stderr
    assert "TypeError: boom" in result.stderr


def test_help_declares_exactly_offline_and_json_and_states_the_price():
    assert declared_options(doctor_app) == {"--offline": True, "--json": True, "--verbose": True}
    result = runner.invoke(doctor_app, ["--help"])
    text = plain(result.stdout)
    assert "one minimal model call" in text
    assert "no project content is sent" in text
    assert "--offline skips it" in text
    assert "Writes nothing" in text


def test_text_lines_are_aligned_in_one_column(monkeypatch, project: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, FakeClient(probe_answer()))
    result = runner.invoke(doctor_app, [str(project), "--verbose"])
    statuses = {status.value for status in Status}
    lines = result.stdout.splitlines()
    for line in lines[1:]:
        if line in GROUPS:
            continue  # a heading
        if line.startswith(CONTINUATION):
            continue  # advice, the calling line, or a listed item: never a status
        assert line[: len(INDENT)] == INDENT, line
        assert line[len(INDENT) : len(INDENT) + STATUS_WIDTH].strip() in statuses, line
        assert line[len(INDENT) + STATUS_WIDTH : len(INDENT) + STATUS_WIDTH + 2] == "  ", line
        assert line[len(INDENT) + STATUS_WIDTH + 2 + NAME_WIDTH :].startswith("  "), line
    assert lines[0][:STATUS_WIDTH].strip() in statuses  # the summary, first and flush left


def test_the_word_doctor_is_dispatched_before_typer_sees_it(monkeypatch, project: Path, capsys):
    monkeypatch.setattr(sys, "argv", ["samt", "doctor", str(project), "--offline"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_CONTRADICTED  # no key
    assert row("skip", "provider", "--offline") in capsys.readouterr().out


def test_a_directory_named_doctor_is_still_a_root(monkeypatch, tmp_path: Path, capsys):
    root, _, _ = sample_project(tmp_path / "doctor")
    before = listing(root)
    monkeypatch.setattr(sys, "argv", ["samt", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_NO_REPORT  # the report needs a key; doctor would not
    assert KEY_ENV in capsys.readouterr().err
    assert listing(root) == before


# --- the boundary ------------------------------------------------------------------------


def test_importing_doctor_reaches_neither_the_verifier_nor_the_report_nor_history():
    for module in list(sys.modules):
        if module in ("samt.doctor", "samt.verifier", "samt.report", "samt.history", "samt.sync"):
            del sys.modules[module]
    import samt.doctor  # noqa: F401

    assert "samt.verifier" not in sys.modules
    assert "samt.report" not in sys.modules
    assert "samt.history" not in sys.modules


def test_no_module_but_the_cli_imports_doctor():
    package = REPO / "src" / "samt"
    importers = sorted(
        path.name
        for path in package.glob("*.py")
        if path.name != "doctor.py"
        and ("samt.doctor" in path.read_text(encoding="utf-8") or "import doctor" in path.read_text(encoding="utf-8"))
    )
    assert importers == ["cli.py"]


def test_doctor_reaches_the_provider_only_through_the_proposer():
    source = (REPO / "src" / "samt" / "doctor.py").read_text(encoding="utf-8")
    assert "import openai" not in source
    assert "chat.completions" not in source
    assert "make_client" not in source


# --- the ledger --------------------------------------------------------------------------


def test_the_probe_lands_in_the_ledger_outside_the_project_and_offline_writes_no_line(monkeypatch, project):
    from samt import ledger

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-a-key-so-the-probe-runs")
    use_client(monkeypatch, FakeClient(probe_answer(cost=0.0001)))
    runner.invoke(doctor_app, [str(project)])  # its exit code is about the checks, not the ledger
    entries, _ = ledger.read(project)
    assert [entry.kind for entry in entries] == ["probe"]
    (entry,) = entries
    assert entry.source == "doctor" and entry.cost == 0.0001 and entry.tokens == {"in": 58, "out": 5}
    assert not (project / ".samt").exists()
    runner.invoke(doctor_app, [str(project), "--offline"])
    assert len(ledger.read(project)[0]) == 1


def test_a_criterion_naming_no_file_or_command_is_a_warn_naming_its_number(project: Path):
    write(
        project,
        "FINAL_RESULT.md",
        "# goal\n\n## Phase 1 — Login\n- `src/auth.py` exists\n- the login works\n\n"
        "## Phase 2 — Setup\n- easy to set up\n- `uv run pytest tests/` passes\n",
    )
    goal = one(doctor.inputs(project), "goal")
    assert goal.status is Status.WARN
    assert goal.detail == (
        "FINAL_RESULT.md: 2 phases, 4 criteria; 1 need --run-tests, 0 TODO; 2 name no file or command"
    )
    assert goal.hint == (
        "samt can only check something weaker than it says; anchor each to a path, "
        "a symbol or a command (1.2, 2.1)"
    )
    # The number, never the text: a criterion is the one line a verdict word could ride in on.
    assert "login works" not in goal.detail + goal.hint
    assert "easy to set up" not in goal.detail + goal.hint


def test_a_placeholder_is_not_counted_as_vague(project: Path):
    write(project, "FINAL_RESULT.md", "# goal\n\n## Phase 1 — A\n- `src/a.py` exists\n- TODO later\n")
    goal = one(doctor.inputs(project), "goal")
    assert goal.status is Status.OK
    assert "name no file" not in goal.detail


def test_an_anchored_goal_carries_no_vague_suffix(project: Path):
    # The sample project, the scaffold and this repo: every criterion names a
    # path or a command, so the detail line is exactly what it was.
    for root in (project, REPO):
        goal = one(doctor.inputs(root), "goal")
        assert "name no file" not in goal.detail
        assert goal.hint is None or "weaker" not in goal.hint


# --- protection 8: the probe is a model call like any other ---------------------------------


def test_the_endpoint_line_says_which_provider_won_and_from_what(monkeypatch, tmp_path: Path):
    from samt import providers

    checks = doctor.credentials(tmp_path, env_applied=[], env_problem=None)
    assert [check.name for check in checks] == [".env", "endpoint", "key", "model"]
    endpoint = one(checks, "endpoint")
    assert endpoint.status is Status.OK
    assert endpoint.detail == "openrouter at https://openrouter.ai/api/v1 (default; no key exported or stored)"
    assert endpoint.hint is None

    monkeypatch.setenv("OPENAI_API_KEY", "k")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.detail == "openai at https://api.openai.com/v1 (the one key exported, OPENAI_API_KEY)"

    monkeypatch.setenv(KEY_ENV, "k")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.detail == (
        "openrouter at https://openrouter.ai/api/v1 (default; 2 keys exported "
        "(OPENROUTER_API_KEY, OPENAI_API_KEY) and SAMT_PROVIDER unset)"
    )

    monkeypatch.setenv("SAMT_PROVIDER", "gemini")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.detail.startswith("gemini at https://generativelanguage.googleapis.com/v1beta (SAMT_PROVIDER)")
    assert endpoint.hint is None  # the native wire documents the forced call (2026-10-13); no warning
    monkeypatch.setenv("SAMT_PROVIDER", "local")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.status is Status.FAIL  # no address: the row with a forcing not documented is now local alone


def test_a_bad_provider_name_or_a_local_server_without_an_address_fails_the_endpoint_line(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("SAMT_PROVIDER", "opnai")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.status is Status.FAIL and "names no provider Samt knows" in endpoint.detail
    monkeypatch.setenv("SAMT_PROVIDER", "local")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.status is Status.FAIL and "needs SAMT_BASE_URL" in endpoint.detail


def test_an_ignored_base_url_is_said_as_advice(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("SAMT_BASE_URL", "http://localhost:1")
    monkeypatch.setenv(KEY_ENV, "k")
    endpoint = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "endpoint")
    assert endpoint.status is Status.OK
    assert endpoint.hint == "SAMT_BASE_URL is ignored: openrouter has its own base URL; SAMT_PROVIDER=local uses it"


def test_a_local_server_needs_no_key_and_must_name_its_model(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("SAMT_PROVIDER", "local")
    monkeypatch.setenv("SAMT_BASE_URL", "http://localhost:11434/v1")
    checks = doctor.credentials(tmp_path, env_applied=[], env_problem=None)
    assert one(checks, "endpoint").detail.startswith("local at http://localhost:11434/v1 (SAMT_PROVIDER)")
    assert "Ollama" in one(checks, "endpoint").hint
    key = one(checks, "key")
    assert key.status is Status.OK and key.detail == "none needed (the local server reads no key)"
    model = one(checks, "model")
    assert model.status is Status.FAIL
    # The one message every paid door prints, the folder as given; what was
    # found is the hint under it.
    assert model.detail == f"this folder is not set up for samt: run `samt setup {tmp_path}`"
    assert model.hint == "no key is in the environment or stored; no model is chosen for this folder"
    monkeypatch.setenv(MODEL_ENV, "llama3")
    model = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "model")
    assert model.status is Status.OK and model.detail == "llama3 (SAMT_MODEL from the environment)"


def test_the_key_line_follows_the_selected_providers_variable(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("SAMT_PROVIDER", "deepseek")
    key = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "key")
    assert key.status is Status.FAIL and key.detail == f"missing: samt setup at a terminal stores one, or set DEEPSEEK_API_KEY in the shell or {tmp_path.resolve() / ENV_FILE}"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    key = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "key")
    assert key.status is Status.OK and key.detail == "DEEPSEEK_API_KEY from the environment"
    monkeypatch.setenv(MODEL_ENV, "deepseek-flash")
    model = one(doctor.credentials(tmp_path, env_applied=[], env_problem=None), "model")
    assert model.detail == f"deepseek-flash ({MODEL_ENV} from the environment)"


def test_the_listed_line_reads_the_providers_list_before_the_probe(monkeypatch):
    from samt import measure, providers
    from samt.proposer import UNNAMED

    selection = providers.select()
    listing = measure.Listing(frozenset({MODEL, "openai/gpt-4.1", "other/one"}), {MODEL: True, "openai/gpt-4.1": False, "other/one": True})
    line = doctor.listed(MODEL, listing, "", selection)
    assert line.status is Status.OK and line.group == "connection"
    assert line.detail == f"{MODEL} is on OpenRouter's list (3 models); tool_choice supported" and line.hint is None
    # Not on the list: FAIL, the closest named, never sent to.
    gone = doctor.listed("openai/gpt-4.1-mini", listing, "", selection)
    assert gone.status is Status.FAIL and gone.hint == doctor.LISTED_HINT
    assert gone.detail == f"OpenRouter does not list openai/gpt-4.1-mini (3 models); closest: openai/gpt-4.1, {MODEL}"
    # Listed, but routed with no tool_choice: FAIL, said.
    no_tools = doctor.listed("openai/gpt-4.1", listing, "", selection)
    assert no_tools.status is Status.FAIL and no_tools.hint == doctor.NO_TOOLS_HINT
    assert no_tools.detail == "OpenRouter lists openai/gpt-4.1 but routes it with no tool_choice"
    # Another row's list says nothing of tools; nothing close names nothing.
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    plain = measure.Listing(frozenset({"gpt-5.6-luna"}))
    assert doctor.listed("gpt-5.6-luna", plain, "", providers.select()).detail == "gpt-5.6-luna is on OpenAI's list (1 model)"
    nothing = doctor.listed("gpt-5", plain, "", providers.select())
    assert nothing.status is Status.FAIL and nothing.detail == "OpenAI does not list gpt-5 (1 model); closest: gpt-5.6-luna"
    far = doctor.listed("zzz", plain, "", providers.select())
    assert far.status is Status.FAIL and far.detail == "OpenAI does not list zzz (1 model)" and far.hint is None
    # No list read: a skip with why -- no evidence against the model, the probe decides. No model: a skip.
    unread = doctor.listed(MODEL, None, "--offline", selection)
    assert unread.status is Status.SKIP and unread.detail == "not checked: --offline"
    assert doctor.listed(UNNAMED, None, "no key", selection).detail == "not checked: no model"


def test_a_model_the_provider_does_not_list_fails_before_any_paid_call(monkeypatch, project: Path):
    import samt.cli
    from samt import measure

    monkeypatch.setenv(KEY_ENV, SECRET)
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1-mini-2024")
    space = samt.cli.resolve_model.__globals__
    answer = measure.Listing(frozenset({MODEL, "openai/gpt-4.1-mini"}), {MODEL: True, "openai/gpt-4.1-mini": True})
    monkeypatch.setitem(space, "listed_models", lambda client, provider: answer)
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    lines = result.stdout.splitlines()
    assert row("ok", "model", f"openai/gpt-4.1-mini-2024 ({MODEL_ENV} from the environment)") in lines
    assert row("FAIL", "listed", f"OpenRouter does not list openai/gpt-4.1-mini-2024 (2 models); closest: openai/gpt-4.1-mini, {MODEL}") in lines
    assert row("skip", "provider", "listed failed") in lines
    assert "calling" not in result.stdout + result.stderr and lines[0].startswith("FAIL  samt is not ready to run here; 1 check failed (listed)")
    # On the list: ok, and the probe goes.
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-4.1-mini")
    space["_LISTINGS"].clear()
    use_client(monkeypatch, FakeClient(probe_answer(model="openai/gpt-4.1-mini")))
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert row("ok", "listed", "openai/gpt-4.1-mini is on OpenRouter's list (2 models); tool_choice supported") in result.stdout.splitlines()
    assert "answered in the shape samt needs" in result.stdout
    # The measured default, confirmed by the same list, says so on the model line.
    monkeypatch.delenv(MODEL_ENV)
    space["_LISTINGS"].clear()
    use_client(monkeypatch, FakeClient(probe_answer()))
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert row("ok", "model", f"{MODEL} (the measured default on openrouter, listed)") in result.stdout.splitlines()
    # Nothing names a model: the model line FAILs with the refusal, nothing is read or called.
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_CONTRADICTED
    lines = result.stdout.splitlines()
    assert row("FAIL", "model", f"this folder is not set up for samt: run `samt setup {project}`") in lines
    at = lines.index(row("FAIL", "model", f"this folder is not set up for samt: run `samt setup {project}`"))
    # What was found is the hint under it (wrapped): both keys in this shell, by provider.
    assert " ".join(line.strip() for line in lines[at + 1 : at + 3]) == (
        "keys for OpenRouter and OpenAI are in the environment; no model is chosen for this folder"
    )
    assert row("skip", "listed", "not checked: no model") in lines and row("skip", "provider", "no model") in lines
    # And the measured line, which named `(no model: set SAMT_MODEL)` as if it
    # were a model until step 8 of the plan (2026-10-25).
    assert row("skip", "measured", "not checked: no model") in lines and "(no model" not in result.stdout
    # A provider name Samt does not know is that problem on the model line too, not the message.
    monkeypatch.setenv("SAMT_PROVIDER", "opnai")
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_CONTRADICTED
    assert row("FAIL", "model", "SAMT_PROVIDER=opnai names no provider Samt knows; one of openrouter, openai, anthropic, gemini, xai, deepseek, mistral, groq, local") in result.stdout.splitlines()


def test_a_failed_endpoint_skips_the_probe_with_its_own_reason(monkeypatch, project: Path):
    monkeypatch.setenv("SAMT_PROVIDER", "opnai")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_CONTRADICTED
    assert row("FAIL", "endpoint", "SAMT_PROVIDER=opnai names no provider") in result.stdout
    assert row("skip", "provider", "endpoint failed") in result.stdout
    assert "calling" not in result.stdout


# --- recorded probes, one per provider -----------------------------------------------
#
# The doctor's tests above answer the probe with a shape written by hand. A
# recorded probe is a real response from a real provider, typed by the user
# at a terminal (`SAMT_RECORD=1`), kept under tests/fixtures/probe/<name>.json
# and replayed here -- so the one call Samt makes to each provider has been
# seen to come back in a shape `proposer.probe` reads. `providers.RECORDED`
# is pinned equal to the files on disk (tests/test_providers.py).

PROBE_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "probe"
RECORD_PROBE_COMMAND = "SAMT_RECORD=1 uv run pytest tests/test_doctor.py -k record_a_probe -s"


def _recorded_probes() -> list[Path]:
    return sorted(PROBE_FIXTURES.glob("*.json")) if PROBE_FIXTURES.is_dir() else []


@pytest.mark.parametrize("fixture", _recorded_probes(), ids=lambda path: path.stem)
def test_a_recorded_probe_replays_as_an_ok_line(fixture: Path):
    from samt import providers

    data = json.loads(fixture.read_text(encoding="utf-8"))
    assert data["provider"] == fixture.stem and fixture.stem in providers.PROVIDERS
    provider = providers.PROVIDERS[fixture.stem]
    environ = {"SAMT_PROVIDER": provider.name}
    if provider.key_env is None:
        environ["SAMT_BASE_URL"] = data["base_url"]
    selection = providers.select(environ)
    completion = ChatCompletion.model_validate(data["completion"])
    check = doctor.live(data["model"], client=FakeClient(completion), selection=selection)
    assert check.status is Status.OK, check.detail
    assert "unrecorded" not in check.detail
    for name in providers.KEY_NAMES:
        assert name not in fixture.read_text(encoding="utf-8")


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money. Run: {RECORD_PROBE_COMMAND}",
)
def test_record_a_probe_for_the_selected_provider():
    """Not a test of behaviour: one sanctioned live probe, to the provider
    the environment selects, written as that provider's fixture. The user
    then adds the name to `providers.RECORDED`; the pin in
    tests/test_providers.py says so if they forget."""
    from samt import providers
    from samt.proposer import chat_completion_body, complete, make_client, probe_request

    selection = providers.select()
    assert selection.problem is None, selection.problem
    model = resolve_model()
    client = make_client(selection)
    completion = complete(chat_completion_body(probe_request(model), selection.provider), client, selection=selection)
    recorded = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    payload = {
        "provider": selection.provider.name,
        "base_url": selection.base_url,
        "model": model,
        "recorded": recorded,
        "completion": completion.model_dump(mode="json"),
    }
    text = json.dumps(payload, indent=2) + "\n"
    for name in providers.KEY_NAMES:
        value = os.environ.get(name)
        assert not value or value not in text  # no value of any key in the file
    PROBE_FIXTURES.mkdir(parents=True, exist_ok=True)
    target = PROBE_FIXTURES / f"{selection.provider.name}.json"
    target.write_text(text, encoding="utf-8")
    print(f"\nrecorded {target} from {completion.model}; add {selection.provider.name!r} to providers.RECORDED")
    if selection.provider.wire == "gemini":
        # The native wire's recording is two files: the translated completion
        # above, which the replay test reads as every row's, and the response
        # as Google sent it, which tests/test_gemini.py reads the translator on.
        from test_gemini import FIXTURES as GEMINI_FIXTURES

        raw = {"provider": "gemini", "base_url": selection.base_url, "model": model, "recorded": recorded, "status": 200, "response": client.raw}
        raw_text = json.dumps(raw, indent=2) + "\n"
        for name in providers.KEY_NAMES:
            value = os.environ.get(name)
            assert not value or value not in raw_text
        GEMINI_FIXTURES.mkdir(parents=True, exist_ok=True)
        (GEMINI_FIXTURES / "probe.json").write_text(raw_text, encoding="utf-8")
        print(f"recorded {GEMINI_FIXTURES / 'probe.json'} as Google sent it")


def test_off_a_terminal_the_probe_is_skipped_with_the_reason_unless_automatic(monkeypatch, project: Path, no_terminal):
    from samt.ledger import NO_TERMINAL
    from samt.trust import Consent, save

    monkeypatch.setenv(KEY_ENV, SECRET)
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stdout.splitlines()
    (provider,) = [line for line in lines if line.startswith(row("skip", "provider").rstrip())]
    assert NO_TERMINAL in provider and "manual mode" in result.stdout and "samt setup" in result.stdout
    assert "calling" not in result.stdout
    assert result.stdout.splitlines()[0].startswith("ok    samt is ready to run here; provider not tested (")
    # Automatic under its limit: the one case a no-terminal probe goes.
    save(project, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    use_client(monkeypatch, FakeClient(probe_answer()))
    went = runner.invoke(doctor_app, [str(project)])
    assert went.exit_code == EXIT_OK, went.stderr
    assert "once: a fixed probe" in went.stderr and NO_TERMINAL not in went.stdout


def test_off_a_terminal_no_key_still_wins_the_skip_reason(monkeypatch, project: Path, no_terminal):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(doctor_app, [str(project)])
    assert row("skip", "provider", "no key") in result.stdout


# --- the Done line and the note for the agent -----------------------------------------------------
# Doctor says what the report says -- that with no Done line nothing can be
# checked against the disk -- in the file's terms, never the report's: the
# no-verdict-word test above runs over the fresh golden, whose Done is empty.


def no_done(root: Path) -> Path:
    state = root / "PROJECT_STATE.md"
    text = state.read_text(encoding="utf-8")
    head, _, tail = text.partition("## Done")
    _, _, rest = tail.partition("## ")
    state.write_text(head + "## Done\n\n## " + rest, encoding="utf-8")
    return root


def test_a_state_file_with_no_done_line_is_a_warn_saying_nothing_can_be_checked(project: Path):
    no_done(project)
    state = one(doctor.inputs(project), "state")
    assert state.status is Status.WARN
    assert state.detail == "PROJECT_STATE.md: five sections present, 0 Done items"
    assert state.hint is not None
    assert "no Done line yet, so nothing in it can be checked against the disk" in state.hint
    assert "`samt init --write` at a terminal offers it" in state.hint
    for word in VERDICT_WORDS:
        assert word not in state.hint


def test_with_the_note_installed_the_empty_done_hint_names_the_file_not_init(project: Path):
    # The trial of 2026-10-08: the state line sent the user to `samt init` for
    # a note the agent line, two lines below, said was installed.
    from samt.notes import block

    no_done(project)
    (project / "CLAUDE.md").write_text("\n".join(block()) + "\n", encoding="utf-8")
    checks = doctor.inputs(project)
    state, agent = one(checks, "state"), one(checks, "agent")
    assert agent.status is Status.OK
    assert state.status is Status.WARN and state.hint is not None
    assert "the note in CLAUDE.md asks your coding agent to write one per change" in state.hint
    assert "samt init" not in state.hint
    for word in VERDICT_WORDS:
        assert word not in state.hint


def test_the_agent_line_is_a_skip_when_no_rules_file_is_here_and_the_summary_ignores_it(monkeypatch, project: Path):
    monkeypatch.setenv(KEY_ENV, SECRET)  # so the summary is not a FAIL about the key
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.SKIP and agent.group == "project"
    assert agent.detail == "no CLAUDE.md, AGENTS.md or GEMINI.md here to hold the note for a coding agent"
    result = runner.invoke(doctor_app, [str(project), "--offline"])
    last = result.stdout.splitlines()[0]
    assert "provider not tested (--offline)" in last  # the provider's skip, as before
    assert "agent" not in last and "to hold" not in last  # the agent's skip is not Samt's readiness


def test_a_rules_file_holding_the_note_is_ok_and_named(project: Path):
    from samt.notes import block

    (project / "CLAUDE.md").write_text("# rules\n\n" + "\n".join(block()) + "\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.OK
    assert agent.detail == "CLAUDE.md holds the note for your coding agent"
    assert agent.hint is None


def test_a_rules_file_without_the_note_is_a_warn_naming_the_file_and_the_command(project: Path):
    (project / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.WARN
    assert agent.detail == "no note for your coding agent in AGENTS.md"
    assert agent.hint == "AGENTS.md has no note -- `samt init --write` at a terminal offers to add or update it"


def test_two_rules_files_one_with_the_note_is_a_warn_that_names_both(project: Path):
    from samt.notes import block

    (project / "CLAUDE.md").write_text("\n".join(block()) + "\n", encoding="utf-8")
    (project / "GEMINI.md").write_text("# gemini\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.WARN
    assert agent.detail == "CLAUDE.md holds the note for your coding agent"
    assert agent.hint is not None and agent.hint.startswith("GEMINI.md has no note")


def test_agents_md_without_the_note_beside_claude_md_with_it_is_the_first_match_trap(project: Path):
    # OpenCode and the others that read AGENTS.md first never see the note in
    # CLAUDE.md: the warning names the trap and the file to add it to.
    from samt.notes import block

    (project / "CLAUDE.md").write_text("\n".join(block()) + "\n", encoding="utf-8")
    (project / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.WARN
    assert agent.detail == "CLAUDE.md holds the note for your coding agent"
    assert agent.hint == (
        "AGENTS.md has no note, and agents that read AGENTS.md first (OpenCode and others) never see "
        "the note in CLAUDE.md -- `samt init --write` at a terminal offers to add or update it"
    )
    # The other way round is no trap: Claude Code reads CLAUDE.md whatever AGENTS.md says.
    (project / "CLAUDE.md").write_text("# rules\n", encoding="utf-8")
    (project / "AGENTS.md").write_text("\n".join(block()) + "\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.hint is not None and "OpenCode" not in agent.hint and agent.hint.startswith("CLAUDE.md has no note")


def test_an_older_and_an_edited_block_are_each_said_in_their_own_words(project: Path):
    from samt.notes import BEGIN, END, block, digest

    older = ("## Samt", "older wording")
    (project / "CLAUDE.md").write_text("\n".join([f"{BEGIN}{digest(older)} -->", *older, END, ""]), encoding="utf-8")
    edited = block()
    edited[3] += " and more"
    (project / "AGENTS.md").write_text("\n".join(edited) + "\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.WARN
    assert agent.hint == (
        "CLAUDE.md holds an older note; AGENTS.md holds a note edited by hand (left as yours) "
        "-- `samt init --write` at a terminal offers to add or update it"
    )


def test_an_edited_block_alone_is_a_warn_with_no_command_to_run(project: Path):
    from samt.notes import block

    edited = block()
    edited[3] += " and more"
    (project / "CLAUDE.md").write_text("\n".join(edited) + "\n", encoding="utf-8")
    agent = one(doctor.inputs(project), "agent")
    assert agent.status is Status.WARN
    assert agent.hint == "CLAUDE.md holds a note edited by hand (left as yours)"


def test_the_agent_line_quotes_nothing_from_the_rules_file(project: Path):
    (project / "CLAUDE.md").write_text("# rules\n\n- the planted claim reported as CONTRADICTED\n", encoding="utf-8")
    result = runner.invoke(doctor_app, [str(project), "--offline"])
    assert "planted claim" not in result.stdout
    for word in VERDICT_WORDS:
        assert word not in result.stdout


def test_doctor_writes_no_rules_file(project: Path):
    before = sorted(path.name for path in project.iterdir())
    runner.invoke(doctor_app, [str(project), "--offline"])
    assert sorted(path.name for path in project.iterdir()) == before


# --- a probe that came back unfit is still a counted, priced call -----------------------------------


def test_a_probe_that_came_back_unfit_keeps_what_the_response_counted_and_cost(monkeypatch, project):
    # 2026-10-09: a probe's reply came back, the probe failed on it, and the
    # ledger line said `unpriced` -- so every price line that day read
    # "(1 unpriced)" and an Automatic day would have ended -- though the
    # response carried OpenRouter's count and cost. They are kept on the
    # FAIL and on the line.
    from samt import ledger

    check = doctor.live(MODEL, client=FakeClient(probe_answer({"ready": "yes"}, cost=0.0001)))
    assert check.status is Status.FAIL and "strict function calling is not enforced" in check.detail
    assert check.tokens == {"in": 58, "out": 5} and check.cost == 0.0001
    out_of_room = doctor.live(MODEL, client=FakeClient(tool_call({"ready": True}, name=PROBE_TOOL, finish_reason="length")))
    assert out_of_room.status is Status.FAIL and out_of_room.tokens == {"in": 1, "out": 1}
    # No reply at all: nothing to count, as before.
    unreached = doctor.live(MODEL, client=FakeClient(error=openai.APIConnectionError(request=httpx2.Request("POST", "https://x/v1"))))
    assert unreached.status is Status.FAIL and unreached.tokens is None and unreached.cost is None
    # Through the command: the line is the provider's figure, and the day has no unpriced call.
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-a-key-so-the-probe-runs")
    use_client(monkeypatch, FakeClient(probe_answer({"ready": "yes"}, cost=0.0001)))
    runner.invoke(doctor_app, [str(project)])
    (entry,) = ledger.read(project)[0]
    assert entry.kind == "probe" and entry.priced == "provider" and entry.cost == 0.0001 and entry.tokens == {"in": 58, "out": 5}
    assert ledger.today(project).unknown == 0


def test_a_retried_probe_says_so_after_the_call_and_its_ledger_line_counts_every_attempt(monkeypatch, project):
    from samt import ledger
    from test_proposer import mock_client

    check = doctor.live(MODEL, client=mock_client(500, probe_answer(cost=0.0001)))
    assert check.status is Status.OK and check.retries == 1
    failed = doctor.live(MODEL, client=mock_client(500, probe_answer({"ready": "yes"}, cost=0.0001)))
    assert failed.status is Status.FAIL and failed.retries == 1 and failed.cost == 0.0001
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-a-key-so-the-probe-runs")
    use_client(monkeypatch, mock_client(500, probe_answer(cost=0.0001)))
    result = runner.invoke(doctor_app, [str(project)])
    assert f"samt: {MODEL}: retried once -- 2 attempts sent, each counted toward the limit" in result.stderr.splitlines()
    (entry,) = ledger.read(project)[0]
    assert entry.retries == 1 and ledger.today(project).spent == pytest.approx(0.0002)


def test_the_stored_key_is_named_by_its_provider_and_the_place_it_is_kept(monkeypatch):
    """Item 16 of the plan: `the key stored for
    OpenRouter`, by the provider's label, and where it is kept from the
    record alone; an exported key keeps its own words."""
    from samt import keystore, providers

    monkeypatch.setattr(keystore, "held", lambda: {"OPENROUTER_API_KEY": keystore.Held("keyring", "Windows Credential Manager")})
    chosen = providers.select({}, stored=("OPENROUTER_API_KEY",))
    assert chosen.stored and doctor.source_words(chosen) == "the key stored for OpenRouter (in Windows Credential Manager)"
    assert keystore.Held("file", "/x/keys/OPENROUTER_API_KEY").label == "in a private file with samt's settings"
    exported = providers.select({"OPENAI_API_KEY": "k"})
    assert not exported.stored and doctor.source_words(exported) == exported.source == "the one key exported, OPENAI_API_KEY"
