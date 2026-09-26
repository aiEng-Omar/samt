"""`samt setup`, `samt pause`, `samt resume`: the questions, the flags, and what
the answers do.

Three things are pinned. Without a terminal nothing is ever asked: every answer
is a flag or the command refuses, naming the flags, with nothing written. At a
terminal (faked by patching `setup.interactive`) the wizard asks, defaults to
the current answers, and skips what the mode makes moot. And the answers do
exactly what they say: the trust file gets the entry, the hooks are installed
or removed through `hooks.py`, and a refusal there leaves the trust file alone.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from samt import setup as samt_setup
from samt.cli import EXIT_NO_REPORT, EXIT_OK, main, pause_app, resume_app, setup_app
from samt.hooks import MARKER, PRE_COMMIT, SETTINGS
from samt.setup import HOOKS_IN_MANUAL, Answers, SetupError, resolve
from samt.trust import DEFAULT, Consent, load, path, save
from test_cli import declared_options, plain
from test_hooks import git_dir, sampled

runner = CliRunner()


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(samt_setup, "interactive", lambda: True)


@pytest.fixture
def no_tty(monkeypatch):
    monkeypatch.setattr(samt_setup, "interactive", lambda: False)


def project(root: Path) -> Path:
    return sampled(root)


# --- no terminal: flags or nothing ----------------------------------------------------


def test_without_a_terminal_and_without_flags_nothing_is_asked_and_nothing_written(no_tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root)], input="balanced\ny\ny\n")
    assert result.exit_code == EXIT_NO_REPORT
    assert "not a terminal" in result.stderr
    for flag in ("--mode", "--run-tests or --no-run-tests", "--hooks or --no-hooks"):
        assert flag in result.stderr
    assert "--limit" not in result.stderr  # only Automatic needs one
    assert "Mode --" not in result.stdout  # no question reached stdout
    assert not path().exists()
    assert load(root)[0] == DEFAULT


def test_without_a_terminal_every_flag_given_is_recorded(no_tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--run-tests", "--no-hooks"])
    assert result.exit_code == EXIT_OK, result.stderr
    consent, note = load(root)
    assert consent.mode == "balanced" and consent.run_tests and not consent.hooks and consent.set_up
    assert note is None
    assert "recorded in" in result.stderr
    assert "mode        balanced" in result.stdout


def test_automatic_without_a_limit_is_refused_with_nothing_written(no_tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root), "--mode", "automatic", "--run-tests", "--no-hooks"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "--limit USD" in result.stderr
    assert not path().exists()


def test_automatic_with_a_limit_is_recorded_and_a_zero_limit_refused(no_tty, tmp_path):
    root = project(tmp_path)
    bad = runner.invoke(setup_app, [str(root), "--mode", "automatic", "--no-run-tests", "--no-hooks", "--limit", "0"])
    assert bad.exit_code == EXIT_NO_REPORT and not path().exists()
    good = runner.invoke(setup_app, [str(root), "--mode", "automatic", "--no-run-tests", "--no-hooks", "--limit", "2.50"])
    assert good.exit_code == EXIT_OK, good.stderr
    assert load(root)[0].daily_limit_usd == 2.5
    assert "spend limit $2.50 per day" in good.stdout


def test_hooks_with_manual_is_refused_and_manual_needs_no_hooks_answer(no_tty, tmp_path):
    root = project(tmp_path)
    refused = runner.invoke(setup_app, [str(root), "--mode", "manual", "--no-run-tests", "--hooks"])
    assert refused.exit_code == EXIT_NO_REPORT and HOOKS_IN_MANUAL in refused.stderr
    assert not path().exists()
    fine = runner.invoke(setup_app, [str(root), "--mode", "manual", "--no-run-tests"])
    assert fine.exit_code == EXIT_OK, fine.stderr
    assert load(root)[0] == Consent(mode="manual", set_at=load(root)[0].set_at)


def test_an_unknown_mode_is_refused(no_tty, tmp_path):
    result = runner.invoke(setup_app, [str(project(tmp_path)), "--mode", "auto"])
    assert result.exit_code == EXIT_NO_REPORT and "manual, balanced, automatic" in result.stderr


def test_show_prints_the_answers_asks_nothing_and_writes_nothing(no_tty, tmp_path):
    root = project(tmp_path)
    fresh = runner.invoke(setup_app, [str(root), "--show"])
    assert fresh.exit_code == EXIT_OK
    assert "never set up -- Manual" in fresh.stdout and "mode        manual" in fresh.stdout
    assert not path().exists()
    save(root, Consent(mode="balanced", run_tests=True))
    shown = runner.invoke(setup_app, [str(root), "--show"])
    assert "mode        balanced" in shown.stdout and "run tests   yes" in shown.stdout
    assert str(path()) in shown.stdout


# --- a terminal: the wizard --------------------------------------------------------------


def test_the_wizard_asks_the_four_questions_and_records_the_answers(tty, tmp_path):
    root = git_dir(project(tmp_path))
    result = runner.invoke(setup_app, [str(root)], input="automatic\ny\nn\n3\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Mode --" in result.stdout and "Run the project's tests" in result.stdout
    assert "hooks" in result.stdout and "Daily spend limit" in result.stdout
    consent, _ = load(root)
    assert consent.mode == "automatic" and consent.run_tests and not consent.hooks
    assert consent.daily_limit_usd == 3.0


def test_the_wizard_skips_hooks_in_manual_and_the_limit_outside_automatic(tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root)], input="manual\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "not asked in Manual" in result.stdout
    assert "Daily spend limit" not in result.stdout
    assert load(root)[0].mode == "manual"


def test_enter_keeps_the_current_answers_so_rerunning_changes_only_what_is_typed(tty, tmp_path):
    root = project(tmp_path)
    save(root, Consent(mode="balanced", run_tests=True, hooks=False))
    result = runner.invoke(setup_app, [str(root)], input="\n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    consent, _ = load(root)
    assert consent.mode == "balanced" and consent.run_tests and not consent.hooks
    changed = runner.invoke(setup_app, [str(root)], input="\nn\n\n")
    assert changed.exit_code == EXIT_OK
    assert load(changed and root)[0].run_tests is False


def test_flags_answer_what_they_cover_and_the_wizard_asks_the_rest(tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root), "--mode", "balanced"], input="y\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Mode --" not in result.stdout
    consent, _ = load(root)
    assert consent.mode == "balanced" and consent.run_tests and not consent.hooks


def test_a_wrong_answer_is_asked_again_and_end_of_input_refuses_with_nothing_written(tty, tmp_path):
    root = project(tmp_path)
    again = runner.invoke(setup_app, [str(root)], input="sometimes\nbalanced\nmaybe\ny\nn\n")
    assert again.exit_code == EXIT_OK, again.stderr
    assert "one of: manual, balanced, automatic" in again.stdout and "y or n" in again.stdout
    assert load(root)[0].mode == "balanced"
    other = tmp_path / "other"
    other.mkdir()
    ended = runner.invoke(setup_app, [str(other)], input="balanced\n")
    assert ended.exit_code == EXIT_NO_REPORT and "end of input" in ended.stderr
    assert load(other)[0] == DEFAULT


def test_resolve_is_pure_and_names_every_missing_flag_at_once():
    with pytest.raises(SetupError) as exc_info:
        resolve(DEFAULT, Answers(mode="automatic"), tty=False)
    message = str(exc_info.value)
    assert "--run-tests or --no-run-tests" in message and "--hooks or --no-hooks" in message
    assert "--limit USD" in message
    consent = resolve(DEFAULT, Answers(mode="balanced", run_tests=False, hooks=True), tty=False)
    assert consent == Consent(mode="balanced", hooks=True)


# --- what the answers do -----------------------------------------------------------------


def test_hooks_yes_installs_both_halves_and_hooks_no_removes_ours(no_tty, tmp_path):
    root = git_dir(project(tmp_path))
    yes = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--no-run-tests", "--hooks"])
    assert yes.exit_code == EXIT_OK, yes.stderr
    assert (root / PRE_COMMIT).is_file() and (root / SETTINGS).is_file()
    assert "pre-commit hook installed" in yes.stderr
    assert load(root)[0].hooks
    no = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--no-run-tests", "--no-hooks"])
    assert no.exit_code == EXIT_OK, no.stderr
    assert not (root / PRE_COMMIT).exists() and not (root / SETTINGS).exists()
    assert not load(root)[0].hooks


def test_hooks_yes_on_a_plain_folder_installs_the_claude_half_and_says_why(no_tty, tmp_path):
    root = project(tmp_path)
    result = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--no-run-tests", "--hooks"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Samt never assumes git" in result.stderr
    assert (root / SETTINGS).is_file() and not (root / PRE_COMMIT).exists()


def test_a_foreign_pre_commit_refuses_the_whole_setup_with_the_trust_file_untouched(no_tty, tmp_path):
    root = git_dir(project(tmp_path))
    (root / PRE_COMMIT).write_bytes(b"#!/bin/sh\nexec my-own-checks\n")
    result = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--no-run-tests", "--hooks"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "not written by samt" in result.stderr
    assert not path().exists()
    assert (root / PRE_COMMIT).read_bytes() == b"#!/bin/sh\nexec my-own-checks\n"
    assert not (root / SETTINGS).exists()


def test_hooks_no_leaves_a_foreign_pre_commit_alone(no_tty, tmp_path):
    root = git_dir(project(tmp_path))
    (root / PRE_COMMIT).write_bytes(b"#!/bin/sh\nexec my-own-checks\n")
    result = runner.invoke(setup_app, [str(root), "--mode", "balanced", "--no-run-tests", "--no-hooks"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert (root / PRE_COMMIT).read_bytes() == b"#!/bin/sh\nexec my-own-checks\n"


def test_setup_writes_nothing_inside_the_project_but_the_hooks(no_tty, tmp_path):
    root = project(tmp_path)
    before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
    assert runner.invoke(setup_app, [str(root), "--mode", "balanced", "--run-tests", "--no-hooks"]).exit_code == EXIT_OK
    assert sorted(str(p.relative_to(root)) for p in root.rglob("*")) == before


def test_a_missing_root_is_refused(no_tty, tmp_path):
    result = runner.invoke(setup_app, [str(tmp_path / "nowhere"), "--mode", "manual", "--no-run-tests"])
    assert result.exit_code == EXIT_NO_REPORT and "not a directory" in result.stderr


# --- pause and resume ----------------------------------------------------------------------


def test_pause_and_resume_a_project(tmp_path):
    root = project(tmp_path)
    save(root, Consent(mode="balanced"))
    paused = runner.invoke(pause_app, [str(root)])
    assert paused.exit_code == EXIT_OK and "nothing automatic until `samt resume`" in paused.stderr
    assert load(root)[0].paused
    resumed = runner.invoke(resume_app, [str(root)])
    assert resumed.exit_code == EXIT_OK and "resumed" in resumed.stderr
    assert not load(root)[0].paused


def test_pause_all_and_resume_all(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(pause_app, ["--all"]).exit_code == EXIT_OK
    assert load(root)[0].paused
    assert runner.invoke(resume_app, ["--all"]).exit_code == EXIT_OK
    assert not load(root)[0].paused


def test_pause_on_a_folder_never_set_up_works_and_show_says_paused(no_tty, tmp_path):
    root = project(tmp_path)
    assert runner.invoke(pause_app, [str(root)]).exit_code == EXIT_OK
    shown = runner.invoke(setup_app, [str(root), "--show"])
    assert "paused      yes" in shown.stdout and "mode        manual" in shown.stdout


def test_pause_on_a_missing_root_is_refused(tmp_path):
    result = runner.invoke(pause_app, [str(tmp_path / "nowhere")])
    assert result.exit_code == EXIT_NO_REPORT and "not a directory" in result.stderr


# --- dispatch and help ---------------------------------------------------------------------


@pytest.mark.parametrize("word", ["setup", "pause", "resume"])
def test_the_words_are_dispatched_before_typer_sees_them(monkeypatch, capsys, word: str):
    monkeypatch.setattr(sys, "argv", ["samt", word, "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    assert f"samt {word}" in plain(capsys.readouterr().out)


def test_setup_declares_exactly_its_flags():
    assert declared_options(setup_app) == {
        "--mode": True,
        "--run-tests": True,
        "--no-run-tests": True,
        "--hooks": True,
        "--no-hooks": True,
        "--limit": True,
        "--show": True,
    }
    assert declared_options(pause_app) == {"--all": True} == declared_options(resume_app)


def test_setup_help_names_the_modes_and_says_nothing_is_asked_without_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["samt", "setup", "--help"])
    with pytest.raises(SystemExit):
        main()
    out = plain(capsys.readouterr().out)
    for word in ("manual", "balanced", "automatic", "--limit", "terminal"):
        assert word in out


# --- the guardrail ----------------------------------------------------------------------------


def test_importing_setup_pulls_in_no_llm_sdk_and_not_the_proposer(isolated_env):
    # In a fresh interpreter, so no module is evicted from this process's cache
    # (two copies of a class would break every isinstance check downstream).
    script = (
        "import sys; import samt.setup; "
        "assert 'openai' not in sys.modules and 'samt.proposer' not in sys.modules; "
        "bad = [m for m in sys.modules if m.startswith('samt.') and m not in ('samt.setup', 'samt.trust', 'samt.hooks', 'samt.sync', 'samt.loader', 'samt.models', 'samt.snapshot', 'samt.languages')]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=isolated_env)
