"""`samt hooks`: what --install writes (exactly two files), what it refuses to
touch, and that nothing it installs writes the state or calls a model on its
own -- the pre-commit runs `samt hooks --pre-commit`, and only a `run` handed
to `pre_commit_check` (by the CLI, for a project in Automatic mode) is one.

The stop-hook tests speak Claude Code's protocol on purpose: there, exit 2
means "block the stop and keep working", and every failure of the check itself
must exit 0 — a broken check never holds the agent hostage.
"""

import json
import os
import stat
import sys
from datetime import date
from pathlib import Path

import pytest
from test_trust import OPENROUTER
from typer.testing import CliRunner

from samt import hooks
from samt.cli import EXIT_NO_REPORT, EXIT_OK, hooks_app, main
from samt.hooks import (
    MARKER,
    PRE_COMMIT,
    PRE_COMMIT_COMMAND,
    SETTINGS,
    STOP_COMMAND,
    interpreter,
    pre_commit_check,
    script,
    sealed_rules,
    stop_command,
    stop_hook_check,
)
from samt.proposer import KEY_ENV
from samt.sync import plan as plan_sync
from samt.sync import write as write_sync
from test_cli import declared_options, plain
from test_proposer import sample_project
from test_proposer import write as put

TODAY = date(2026, 8, 30)

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


def sampled(root: Path) -> Path:
    """The sample project from test_proposer, by its path (its return value
    is the proposer fixture tuple, not the root)."""
    sample_project(root)
    return root


def project(root: Path) -> Path:
    """The sample project, with a git directory faked by mkdir — no real
    `git init`, the installer only looks at the tree."""
    sampled(root)
    git_dir(root)
    return root


def git_dir(root: Path) -> Path:
    (root / ".git" / "hooks").mkdir(parents=True)
    return root


def listing(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root`: size and mtime, keyed by relative path."""
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


def synced_then_stale(root: Path) -> Path:
    """A project whose derived block is behind the disk."""
    write_sync(plan_sync(root, TODAY))
    put(root, "src/app/extra.py", "")
    return root


# --- install --------------------------------------------------------------------


def test_install_writes_exactly_the_two_artifacts(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_OK, result.stderr
    after = listing(root)
    assert set(after) - set(before) == {str(PRE_COMMIT), str(SETTINGS)}
    assert [name for name in before if before[name] != after[name]] == []
    assert "pre-commit hook installed" in result.stderr
    assert "Stop hook installed" in result.stderr


def test_install_on_a_plain_folder_writes_only_the_claude_half_and_says_why(tmp_path):
    sampled(tmp_path)
    before = listing(tmp_path)
    result = runner.invoke(hooks_app, [str(tmp_path), "--install"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert set(listing(tmp_path)) - set(before) == {str(SETTINGS)}
    assert "Samt never assumes git" in result.stderr


def test_the_pre_commit_script_is_posix_sh_with_lf_and_the_marker(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    raw = (root / PRE_COMMIT).read_bytes()
    assert raw.startswith(b"#!/bin/sh\n")
    assert b"\r" not in raw  # CRLF after the shebang is "bad interpreter" on Linux
    assert MARKER.encode() in raw
    assert f"{PRE_COMMIT_COMMAND} >".encode() in raw
    assert raw == script().encode()
    # The script carries no decision: it never names `samt .`, `samt sync` or
    # `--write`; the mode is read by the command it runs, never by the file a
    # cloned repo could carry.
    assert b"samt . " not in raw and b"samt sync" not in raw and b"--write" not in raw


def test_the_pre_commit_script_is_executable(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    if os.name != "nt":  # the bit does not exist on Windows; git-for-windows uses sh anyway
        assert (root / PRE_COMMIT).stat().st_mode & stat.S_IXUSR


def test_reinstall_is_idempotent_byte_for_byte(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    before = listing(root)
    again = runner.invoke(hooks_app, [str(root), "--install"])
    assert again.exit_code == EXIT_OK
    assert listing(root) == before  # mtimes included: nothing was rewritten
    assert again.stderr.count("already installed, unchanged") == 2


OLD_SCRIPT = (
    f"#!/bin/sh\n{MARKER} -- written by `samt hooks --install`; `samt hooks --uninstall` removes it.\n"
    "samt sync >/dev/null\n"
    "# --verify: `samt .` is one model call per commit.\n"
    "samt . >/dev/null\n"
    "exit 0\n"
)
"""The shape an older Samt installed with `--install --verify`, retired."""


def test_an_older_script_with_the_marker_is_named_by_status_and_rewritten_on_reinstall(tmp_path):
    root = project(tmp_path)
    (root / PRE_COMMIT).write_bytes(OLD_SCRIPT.encode())
    assert "an older script" in runner.invoke(hooks_app, [str(root)]).stdout
    updated = runner.invoke(hooks_app, [str(root), "--install"])
    assert updated.exit_code == EXIT_OK
    assert "rewritten (updated to the current script)" in updated.stderr
    raw = (root / PRE_COMMIT).read_bytes()
    assert raw == script().encode() and b"samt . " not in raw


def test_a_foreign_pre_commit_refuses_and_nothing_anywhere_is_written(tmp_path):
    root = project(tmp_path)
    (root / PRE_COMMIT).write_bytes(b"#!/bin/sh\nexec my-own-checks\n")
    before = listing(root)
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "was not written by samt" in result.stderr
    assert "nothing was installed" in result.stderr
    assert listing(root) == before  # the Claude half was not written either


# --- the settings file ----------------------------------------------------------


def test_install_creates_settings_local_json_with_exactly_the_stop_entry(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    raw = (root / SETTINGS).read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert raw.endswith(b"}\n")
    assert json.loads(raw) == {
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": stop_command()}]}]},
        "permissions": {"deny": [*sealed_rules()]},
    }


def test_install_merges_into_existing_settings_preserving_everything_else(tmp_path):
    root = project(tmp_path)
    seeded = {
        "permissions": {"allow": ["Bash(uv run *)"]},
        "hooks": {
            "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "fmt"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}],
        },
    }
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps(seeded), encoding="utf-8")
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    data = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    assert data["permissions"] == {"allow": ["Bash(uv run *)"], "deny": [*sealed_rules()]}
    assert data["hooks"]["PostToolUse"] == seeded["hooks"]["PostToolUse"]
    assert data["hooks"]["Stop"][0] == seeded["hooks"]["Stop"][0]
    assert data["hooks"]["Stop"][1] == {"hooks": [{"type": "command", "command": stop_command()}]}


def test_install_never_duplicates_the_stop_entry(tmp_path):
    root = project(tmp_path)
    (root / SETTINGS).parent.mkdir()
    edited = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"uv run {STOP_COMMAND}"}]}]}}
    (root / SETTINGS).write_text(json.dumps(edited), encoding="utf-8")
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_OK
    assert "Stop hook already installed, unchanged; read rule for the sealed directory added" in result.stderr
    data = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    assert data["hooks"] == edited["hooks"]  # the user's wrapper form is respected, not replaced
    assert data["permissions"] == {"deny": [*sealed_rules()]}
    # And a second install has nothing left to do.
    again = runner.invoke(hooks_app, [str(root), "--install"])
    assert "Stop hook already installed, unchanged" in again.stderr and "read rule" not in again.stderr
    assert json.loads((root / SETTINGS).read_text(encoding="utf-8")) == data


def test_broken_settings_json_refuses_with_nothing_written(tmp_path):
    root = project(tmp_path)
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text("{not json", encoding="utf-8")
    before = listing(root)
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "could not be parsed as JSON" in result.stderr
    assert listing(root) == before  # the git half was not written either


def test_uninstall_removes_only_our_entry_and_cleans_empty_structure(tmp_path):
    root = project(tmp_path)
    seeded = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps(seeded), encoding="utf-8")
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    assert runner.invoke(hooks_app, [str(root), "--uninstall"]).exit_code == EXIT_OK
    data = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    assert data == seeded  # foreign entry intact, ours gone, no empty leftovers


def test_uninstall_deletes_a_settings_file_that_held_nothing_but_ours(tmp_path):
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    result = runner.invoke(hooks_app, [str(root), "--uninstall"])
    assert result.exit_code == EXIT_OK
    assert not (root / SETTINGS).exists()
    assert "held nothing but Samt's entry" in result.stderr


# --- the read rule for the sealed directory ---------------------------------------
#
# Installed with the Stop entry and removed with it: one `permissions.deny` rule
# that keeps Claude Code's file tools out of Samt's sealed tests. It stops the
# ordinary agent, not a determined one, and nothing here pretends otherwise.


def test_the_rule_names_the_vault_s_directory_the_way_claude_code_writes_an_absolute_path(monkeypatch, tmp_path):
    from samt import trust, vault

    assert hooks.SEALED_DIRECTORY == vault.DIRECTORY
    monkeypatch.setattr(trust, "config_dir", lambda: Path("/home/alice/.config/samt"))
    directory = Path("/home/alice/.config/samt") / "sealed"
    spelled = directory.absolute().as_posix()
    rules = sealed_rules()
    # The first rule is the directory as the platform rule spells it, resolved
    # through no symlink: the path a user would recognise.
    if ":/" not in spelled:
        assert rules[0] == "Read(//home/alice/.config/samt/sealed/**)"
    # On Windows the drive is a lower-case first component and every slash is
    # forward: C:\\Users\\alice\\... is //c/Users/alice/...
    for rule in rules:
        assert rule.startswith("Read(//") and rule.endswith("/samt/sealed/**)")
        assert "\\" not in rule and ":" not in rule
    drive = spelled.partition(":/")[0]
    if ":/" in spelled:
        assert rules[0].startswith(f"Read(//{drive.lower()}/")
    # Where the directory sits behind a symlink (macOS: /home is one, to
    # /System/Volumes/Data/home) a second rule names where it resolves to, so
    # the deny holds whichever spelling Claude Code compares; one rule where
    # nothing resolves elsewhere.
    resolved = directory.resolve().as_posix()
    assert len(rules) == len(set(rules)) == (1 if resolved == spelled else 2)
    if len(rules) == 2:
        assert rules[1].endswith(f"{resolved.partition(':/')[2] or resolved}/**)")


def test_a_sealed_directory_behind_a_symlink_is_denied_under_both_spellings(monkeypatch, tmp_path):
    from samt import trust

    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError as exc:  # Windows without the privilege to link
        pytest.skip(f"cannot make a symlink here: {exc}")
    monkeypatch.setattr(trust, "config_dir", lambda: link / "samt")
    rules = sealed_rules()
    assert len(rules) == 2 and rules[0] != rules[1]
    assert rules[0].endswith("/link/samt/sealed/**)")
    assert rules[1].endswith("/real/samt/sealed/**)")
    # Installed as a pair, replaced as a pair, removed as a pair.
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    assert json.loads((root / SETTINGS).read_text(encoding="utf-8"))["permissions"]["deny"] == list(rules)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    assert json.loads((root / SETTINGS).read_text(encoding="utf-8"))["permissions"]["deny"] == list(rules)
    assert runner.invoke(hooks_app, [str(root), "--uninstall"]).exit_code == EXIT_OK
    assert not (root / SETTINGS).exists()


def test_uninstall_removes_exactly_our_rule_and_no_other_deny_entry(tmp_path):
    root = project(tmp_path)
    seeded = {"permissions": {"deny": ["Read(./.env)", "Bash(curl *)"], "allow": ["Bash(uv run *)"]}}
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps(seeded), encoding="utf-8")
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    installed = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    # Foreign entries keep their place and their order; ours goes last.
    assert installed["permissions"]["deny"] == ["Read(./.env)", "Bash(curl *)", *sealed_rules()]
    result = runner.invoke(hooks_app, [str(root), "--uninstall"])
    assert result.exit_code == EXIT_OK
    assert "Stop hook removed; read rule for the sealed directory removed" in result.stderr
    assert json.loads((root / SETTINGS).read_text(encoding="utf-8")) == seeded


def test_a_rule_written_for_another_config_directory_is_replaced_not_duplicated(tmp_path):
    root = project(tmp_path)
    old = "Read(//home/someone/.config/samt/sealed/**)"
    seeded = {"permissions": {"deny": [old, "Read(./.env)"]}}
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps(seeded), encoding="utf-8")
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    deny = json.loads((root / SETTINGS).read_text(encoding="utf-8"))["permissions"]["deny"]
    assert deny == ["Read(./.env)", *sealed_rules()]


def test_a_rule_left_without_its_stop_entry_is_still_removed(tmp_path):
    root = project(tmp_path)
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps({"permissions": {"deny": [*sealed_rules()]}}), encoding="utf-8")
    result = runner.invoke(hooks_app, [str(root), "--uninstall"])
    assert result.exit_code == EXIT_OK and not (root / SETTINGS).exists()


def test_a_permissions_section_samt_does_not_understand_refuses_with_nothing_written(tmp_path):
    root = project(tmp_path)
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(json.dumps({"permissions": {"deny": "everything"}}), encoding="utf-8")
    before = listing(root)
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "'permissions' section Samt does not understand" in result.stderr
    assert listing(root) == before


def test_bare_hooks_says_whether_the_rule_is_there(tmp_path):
    root = project(tmp_path)
    assert "sealed read rule  not installed" in runner.invoke(hooks_app, [str(root)]).stdout
    runner.invoke(hooks_app, [str(root), "--install"])
    assert "sealed read rule  installed" in runner.invoke(hooks_app, [str(root)]).stdout


def test_uninstall_removes_both_halves_and_is_a_noop_the_second_time(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    assert runner.invoke(hooks_app, [str(root), "--uninstall"]).exit_code == EXIT_OK
    assert listing(root) == before
    again = runner.invoke(hooks_app, [str(root), "--uninstall"])
    assert again.exit_code == EXIT_OK
    assert again.stderr.count("nothing to remove") == 2
    assert listing(root) == before


def test_uninstall_leaves_a_foreign_pre_commit_alone(tmp_path):
    root = project(tmp_path)
    foreign = b"#!/bin/sh\nexec my-own-checks\n"
    (root / PRE_COMMIT).write_bytes(foreign)
    result = runner.invoke(hooks_app, [str(root), "--uninstall"])
    assert result.exit_code == EXIT_OK
    assert "left alone" in result.stderr
    assert (root / PRE_COMMIT).read_bytes() == foreign


# --- git edge cases -------------------------------------------------------------


def test_a_git_file_is_a_note_not_a_hook(tmp_path):
    sampled(tmp_path)
    (tmp_path / ".git").write_text("gitdir: ../elsewhere/.git/worktrees/x\n", encoding="utf-8")
    result = runner.invoke(hooks_app, [str(tmp_path), "--install"])
    assert result.exit_code == EXIT_OK
    assert "worktree or submodule" in result.stderr
    assert (tmp_path / SETTINGS).exists()


def test_core_hookspath_skips_the_git_half_with_a_note(tmp_path):
    root = project(tmp_path)
    (root / ".git" / "config").write_text("[core]\n\thooksPath = .husky\n", encoding="utf-8")
    result = runner.invoke(hooks_app, [str(root), "--install"])
    assert result.exit_code == EXIT_OK
    assert "core.hooksPath" in result.stderr
    assert not (root / PRE_COMMIT).exists()
    assert (root / SETTINGS).exists()


# --- status and option guards ---------------------------------------------------


def test_bare_hooks_prints_status_and_writes_nothing(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    fresh = runner.invoke(hooks_app, [str(root)])
    assert fresh.exit_code == EXIT_OK
    assert listing(root) == before
    assert str(PRE_COMMIT) in fresh.stdout and str(SETTINGS) in fresh.stdout
    assert "not installed" in fresh.stdout
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    installed = runner.invoke(hooks_app, [str(root)])
    assert "a model only in Automatic mode" in installed.stdout
    assert "installed (runs the free sync check)" in installed.stdout


def test_install_and_uninstall_together_are_refused(tmp_path):
    result = runner.invoke(hooks_app, [str(tmp_path), "--install", "--uninstall"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "opposites" in result.stderr


def test_stop_hook_takes_no_other_option(tmp_path):
    result = runner.invoke(hooks_app, [str(tmp_path), "--stop-hook", "--install"], input="{}")
    assert result.exit_code == EXIT_NO_REPORT
    assert "takes no other option" in result.stderr


@pytest.mark.parametrize("other", [["--install"], ["--uninstall"], ["--stop-hook"]])
def test_pre_commit_takes_no_other_option(tmp_path, other: list[str]):
    result = runner.invoke(hooks_app, [str(tmp_path), "--pre-commit", *other], input="{}")
    assert result.exit_code == EXIT_NO_REPORT
    assert "takes no other option" in result.stderr


# --- the pre-commit check --------------------------------------------------------


def test_pre_commit_refuses_while_the_block_is_behind_and_names_the_fix(tmp_path):
    root = synced_then_stale(sampled(tmp_path))
    code, lines = pre_commit_check(root)
    assert code == 1
    assert lines[0] == "pre-commit: PROJECT_STATE.md is behind the disk"
    assert any("samt sync --write && git add PROJECT_STATE.md" in line for line in lines)
    assert any("git commit --no-verify" in line for line in lines)


def test_pre_commit_passes_silently_when_up_to_date_and_nudges_without_a_block(tmp_path):
    root = sampled(tmp_path)
    assert pre_commit_check(root)[0] == 1  # no block yet: the same nudge bare `samt sync` gives
    write_sync(plan_sync(root, TODAY))
    assert pre_commit_check(root) == (0, ())


def test_pre_commit_never_runs_a_model_unless_handed_one_and_not_while_behind(tmp_path):
    calls: list[str] = []

    def run() -> int:
        calls.append("run")
        return 1

    root = synced_then_stale(sampled(tmp_path))
    assert pre_commit_check(root, run=run)[0] == 1  # behind is answered first, for free
    assert calls == []
    write_sync(plan_sync(root, TODAY))
    assert pre_commit_check(root)[0] == 0 and calls == []  # no `run`: no model, in any state
    code, lines = pre_commit_check(root, run=run)
    assert code == 1 and calls == ["run"]
    assert lines[0] == "pre-commit: a Done line in PROJECT_STATE.md is CONTRADICTED by the disk"
    assert any("git commit --no-verify" in line for line in lines)


def test_pre_commit_fails_open_when_the_run_produced_no_report_or_raised(tmp_path):
    root = sampled(tmp_path)
    write_sync(plan_sync(root, TODAY))
    code, lines = pre_commit_check(root, run=lambda: 2)
    assert code == 0 and "produced no report (exit 2); check skipped" in lines[0]

    def boom() -> int:
        raise RuntimeError("provider down")

    code, lines = pre_commit_check(root, run=boom)
    assert code == 0 and "check skipped" in lines[0]
    assert pre_commit_check(root, run=lambda: 0) == (0, ())


def test_pre_commit_fails_open_when_sync_cannot_plan(tmp_path):
    root = sampled(tmp_path)
    state = (root / "PROJECT_STATE.md").read_text(encoding="utf-8")
    put(root, "PROJECT_STATE.md", state + "\n<!-- samt:derived end -->\n")  # an end with no begin
    code, lines = pre_commit_check(root, run=lambda: 1)
    assert code == 0  # not knowing is not proof of a lie -- and no `run` happens on a broken file
    assert "state check skipped" in lines[0]


def test_the_pre_commit_command_prints_the_lines_and_exits_1_only_when_behind(tmp_path):
    root = synced_then_stale(sampled(tmp_path))
    behind = runner.invoke(hooks_app, [str(root), "--pre-commit"])
    assert behind.exit_code == 1
    assert "samt: pre-commit: PROJECT_STATE.md is behind the disk" in behind.stderr
    assert behind.stdout == ""
    write_sync(plan_sync(root, TODAY))
    assert runner.invoke(hooks_app, [str(root), "--pre-commit"]).exit_code == EXIT_OK


def test_the_pre_commit_command_exits_0_on_a_bug_in_samt(monkeypatch, tmp_path):
    def broken(root, *, run=None):
        raise RuntimeError("a bug")

    monkeypatch.setattr("samt.cli.pre_commit_check", broken)
    result = runner.invoke(hooks_app, [str(sampled(tmp_path)), "--pre-commit"])
    assert result.exit_code == EXIT_OK
    assert "RuntimeError" in result.stderr


# --- the stop hook --------------------------------------------------------------


def test_stop_hook_active_true_exits_0_before_touching_the_disk(tmp_path):
    # The root does not even exist: the loop guard answers first.
    code, line = stop_hook_check(tmp_path / "nope", '{"stop_hook_active": true}')
    assert (code, line) == (0, None)


def test_stop_hook_exits_2_with_the_fix_when_the_block_is_behind(tmp_path):
    root = synced_then_stale(sampled(tmp_path))
    result = runner.invoke(
        hooks_app, [str(root), "--stop-hook"], input='{"stop_hook_active": false}'
    )
    assert result.exit_code == 2
    assert "samt sync --write" in result.stderr
    assert "Done section" in result.stderr


def test_stop_hook_exits_0_when_up_to_date_and_when_never_opted_in(tmp_path):
    root = sampled(tmp_path)
    assert stop_hook_check(root, "{}") == (0, None)  # no block: never opted in, never nagged
    write_sync(plan_sync(root, TODAY))
    assert stop_hook_check(root, "{}") == (0, None)


def test_stop_hook_fails_open_on_garbage_stdin_and_on_a_sync_error(tmp_path):
    root = synced_then_stale(sampled(tmp_path))
    assert stop_hook_check(root, "") == (0, None)
    assert stop_hook_check(root, "not json") == (0, None)
    assert stop_hook_check(root, '["a list"]')[0] in (0, 2)  # non-dict payload never crashes
    state = root / "PROJECT_STATE.md"
    state.write_bytes(state.read_bytes() + b"<!-- samt:derived end -->\n")  # unpaired fence
    assert stop_hook_check(root, "{}") == (0, None)  # stale() error: allow, never block
    result = runner.invoke(hooks_app, [str(root), "--stop-hook"], input="")
    assert result.exit_code == 0


# --- dispatch and help ----------------------------------------------------------


def test_the_word_hooks_is_dispatched_before_typer_sees_it(monkeypatch, tmp_path, capsys):
    root = project(tmp_path)
    before = listing(root)
    monkeypatch.setattr(sys, "argv", ["samt", "hooks", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (EXIT_OK, None)
    assert str(PRE_COMMIT) in capsys.readouterr().out
    assert listing(root) == before


def test_a_directory_named_hooks_is_still_a_root(monkeypatch, tmp_path, capsys):
    # Only the bare word dispatches; `samt ./hooks` is the report on that folder.
    root = sampled(tmp_path / "hooks")
    monkeypatch.setattr(sys, "argv", ["samt", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_NO_REPORT  # the report needs a key; hooks would not
    assert KEY_ENV in capsys.readouterr().err


def test_samt_hooks_help_names_the_flags_and_when_a_model_runs(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["samt", "hooks", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    out = plain(capsys.readouterr().out)
    assert "samt hooks" in out
    # As options, not as words: a flag one option's prose mentions is a
    # substring of the help, not an option of the command.
    options = declared_options(hooks_app)
    for flag in ("--install", "--uninstall"):
        assert options.get(flag) is True, f"{flag} is not a visible option of samt hooks"
        assert flag in out
    assert "--verify" not in options and "--verify" not in out  # retired
    assert "Automatic mode" in out
    # Hidden: they are the installed commands, not user flags.
    for installed in ("--stop-hook", "--pre-commit"):
        assert options[installed] is False
        assert installed not in out


# --- guardrails -----------------------------------------------------------------


def test_importing_hooks_pulls_in_no_llm_sdk_and_not_the_proposer():
    for module in list(sys.modules):
        if module in ("openai", "samt.hooks", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.hooks  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


def test_the_installed_artifacts_never_run_write_or_carry_a_key_name(tmp_path):
    # The negative pin on rules 1 and 2 of the module: nothing installed runs
    # `samt sync --write` (the script may *advise* it, in an echo) or carries
    # a credential name.
    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    for line in (root / PRE_COMMIT).read_text(encoding="utf-8").splitlines():
        if "--write" in line:
            assert line.strip().startswith("echo "), line
    settings_raw = (root / SETTINGS).read_bytes()
    assert b"--write" not in settings_raw
    for artifact in (root / PRE_COMMIT, root / SETTINGS):
        assert KEY_ENV.encode() not in artifact.read_bytes()


# --- the mode: a model only for an Automatic project ----------------------------------------


@pytest.fixture
def automatic_project(tmp_path, monkeypatch):
    """A synced sample project in Automatic mode, with the recorded response
    standing where the SDK would be and no key needed."""
    from test_cli import use_client
    from test_proposer import FakeClient, recorded

    from samt.trust import Consent, save

    root = project(tmp_path)
    write_sync(plan_sync(root, TODAY))
    client = FakeClient(recorded())
    use_client(monkeypatch, client)
    save(root, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    return root, client


def _fixture_missing() -> bool:
    from test_proposer import needs_fixture

    return bool(needs_fixture.args[0])


@pytest.mark.skipif(_fixture_missing(), reason="no recorded proposer response")
def test_the_pre_commit_makes_no_call_on_a_provider_that_sends_no_price(automatic_project, monkeypatch):
    from samt import ledger

    from samt.trust import Consent, Destination, save

    root, client = automatic_project
    monkeypatch.setenv("SAMT_PROVIDER", "mistral")
    monkeypatch.setenv("MISTRAL_API_KEY", "test")
    mistral = Destination(provider="mistral", model="mistral-small-latest", base_url="https://api.mistral.ai/v1")
    save(root, Consent(mode="automatic", daily_limit_usd=5.0, destination=mistral))  # confirmed there, no price typed
    result = runner.invoke(hooks_app, [str(root), "--pre-commit"])
    assert result.exit_code == 0, result.stderr
    assert client.calls == []
    assert "samt: pre-commit: no model call: " in result.stderr
    assert "the provider (mistral) sends no price" in result.stderr
    assert ledger.read(root) == ([], 0)


@pytest.mark.skipif(_fixture_missing(), reason="no recorded proposer response")
def test_the_pre_commit_runs_the_model_for_an_automatic_project_under_its_limit(automatic_project):
    from samt import ledger

    root, client = automatic_project
    result = runner.invoke(hooks_app, [str(root), "--pre-commit"])
    assert result.exit_code in (0, 1), result.stderr
    assert len(client.calls) == 1
    assert "pre-commit: calling" in result.stderr  # the price before the call
    entries, _ = ledger.read(root)
    assert [entry.kind for entry in entries] == ["propose"] and entries[0].source == "hook"
    assert (root / ".samt" / "history").is_dir()  # recorded like `samt .`


@pytest.mark.skipif(_fixture_missing(), reason="no recorded proposer response")
def test_the_pre_commit_calls_no_model_in_balanced_mode_or_when_the_limit_is_reached_or_paused(automatic_project):
    from samt import ledger
    from samt.trust import Consent, pause, save

    root, client = automatic_project
    save(root, Consent(mode="balanced", hooks=True))
    assert runner.invoke(hooks_app, [str(root), "--pre-commit"]).exit_code == 0
    assert client.calls == [] and ledger.read(root) == ([], 0)

    save(root, Consent(mode="automatic", daily_limit_usd=0.01, destination=OPENROUTER))
    ledger.append(root, ledger.call(root, "propose", source="cli", model="a/b", cost=0.5))
    held = runner.invoke(hooks_app, [str(root), "--pre-commit"])
    assert held.exit_code == 0 and client.calls == []
    assert "no model call" in held.stderr and "daily limit" in held.stderr

    save(root, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    pause(root)
    paused = runner.invoke(hooks_app, [str(root), "--pre-commit"])
    assert paused.exit_code == 0 and client.calls == [] and "paused" in paused.stderr


# --- the hooks resolve without PATH ------------------------------------------------------------


def test_both_hooks_call_samt_through_the_absolute_path_of_the_installing_interpreter(tmp_path):
    import shutil
    import subprocess

    root = project(tmp_path)
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    py = interpreter()
    assert py == Path(sys.executable).resolve().as_posix() and Path(py).exists()
    raw = (root / PRE_COMMIT).read_text(encoding="utf-8")
    assert f'SAMT_PYTHON="{py}"' in raw and '"$SAMT_PYTHON" -m samt hooks --pre-commit' in raw
    assert "command -v samt" not in raw  # PATH is not consulted
    settings = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    command = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert f'"{py}" -m samt hooks --stop-hook' in command and "did NOT run" in command
    # And `-m samt` is the same entry point as the console script.
    # The child's stdout encoding follows PYTHONIOENCODING, ours follows the
    # locale; a shell that exports the one and not the other decoded Rich's
    # UTF-8 box characters as cp1252 here. Both ends are pinned to UTF-8.
    done = subprocess.run(
        [sys.executable, "-m", "samt", "hooks", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert done.returncode == 0 and "samt hooks" in done.stdout
    if shutil.which("sh"):
        # The script itself, run by sh with the interpreter gone: one line out loud, exit 0.
        gone = root / PRE_COMMIT
        gone.write_text(script(python="/nowhere/python"), encoding="utf-8", newline="\n")
        ran = subprocess.run(["sh", str(gone)], capture_output=True, text=True, cwd=root)
        assert ran.returncode == 0
        assert "did NOT run" in ran.stderr and "/nowhere/python" in ran.stderr


def test_status_calls_a_hook_whose_interpreter_is_gone_broken_not_installed(tmp_path):
    root = project(tmp_path)
    (root / PRE_COMMIT).write_text(script(python="/nowhere/python"), encoding="utf-8", newline="\n")
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": stop_command("/nowhere/python")}]}]}}),
        encoding="utf-8",
    )
    out = runner.invoke(hooks_app, [str(root)]).stdout
    assert out.count("BROKEN") == 2 and "/nowhere/python is gone" in out and "never runs" in out
    assert "installed (" not in out
    # --install from the samt in use rewrites both.
    updated = runner.invoke(hooks_app, [str(root), "--install"])
    assert updated.exit_code == EXIT_OK, updated.stderr
    assert "rewritten (updated to the current script)" in updated.stderr
    assert "Stop hook rewritten (updated to the current command)" in updated.stderr
    after = runner.invoke(hooks_app, [str(root)]).stdout
    assert "BROKEN" not in after and after.count("installed (") == 2


def test_an_older_bare_samt_entry_is_named_by_status_and_rewritten_while_a_wrapper_is_kept(tmp_path):
    root = project(tmp_path)
    (root / PRE_COMMIT).write_bytes(OLD_SCRIPT.encode())
    (root / SETTINGS).parent.mkdir()
    (root / SETTINGS).write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": STOP_COMMAND}]}]}}),
        encoding="utf-8",
    )
    out = runner.invoke(hooks_app, [str(root)]).stdout
    assert out.count("older") == 2 and "bare `samt`" in out
    assert runner.invoke(hooks_app, [str(root), "--install"]).exit_code == EXIT_OK
    data = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    assert data["hooks"]["Stop"] == [{"hooks": [{"type": "command", "command": stop_command()}]}]
    wrapper = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"uv run {STOP_COMMAND}"}]}]}}
    (root / SETTINGS).write_text(json.dumps(wrapper), encoding="utf-8")
    assert "already installed, unchanged" in runner.invoke(hooks_app, [str(root), "--install"]).stderr
    kept = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    # The user's wrapper is theirs and stays as typed; the read rule is ours and is added beside it.
    assert kept["hooks"] == wrapper["hooks"] and kept["permissions"] == {"deny": [*sealed_rules()]}


def test_the_hook_texts_carry_nothing_sh_would_execute_inside_double_quotes():
    # Found live: backticks in the "interpreter is gone" line ran `samt hooks
    # --install` as a command substitution. Only the two variables the script
    # means to expand may appear.
    code = "\n".join(line for line in script(python="/x/python").splitlines() if not line.startswith("#"))
    for text in (code, stop_command("/x/python")):
        assert "`" not in text
        assert text.replace("$SAMT_PYTHON", "").replace("$status", "").replace("$?", "").count("$") == 0
