"""The trust file: outside the repo, Manual by default, Automatic never without a
limit, pause always folded in.

`tests/conftest.py` points `trust.config_dir` at a temporary directory for every
test, so nothing here touches the developer's own file; the first tests below
pin that the seam is the only path to the file.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from samt import trust
from samt.trust import (
    DEFAULT,
    FILE,
    MODES,
    Consent,
    Trust,
    TrustError,
    key,
    load,
    path,
    pause,
    platform_dir,
    read,
    resume,
    save,
)

NOW = datetime(2026, 9, 25, 12, 0, 0, tzinfo=timezone.utc)


# --- where the file lives -------------------------------------------------------


def test_the_file_lives_under_the_redirected_config_dir_and_nowhere_in_the_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    where = save(root, Consent(mode="balanced"), now=NOW)
    assert where == path() == trust.config_dir() / FILE
    assert where.is_file()
    assert not str(where).startswith(str(root))
    assert list(root.iterdir()) == []  # nothing written inside the project


def test_the_platform_rule(tmp_path):
    home = tmp_path / "home"
    assert platform_dir("win32", {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}, home) == Path(
        r"C:\Users\x\AppData\Local"
    ) / "samt"
    assert platform_dir("win32", {}, home) == home / "AppData" / "Local" / "samt"
    assert platform_dir("darwin", {"XDG_CONFIG_HOME": "/ignored"}, home) == home / "Library" / "Application Support" / "samt"
    assert platform_dir("linux", {"XDG_CONFIG_HOME": "/xdg"}, home) == Path("/xdg") / "samt"
    assert platform_dir("linux", {}, home) == home / ".config" / "samt"


def test_no_samt_variable_moves_the_file(monkeypatch):
    # The location is the platform's own rule; nothing a shell exports under
    # SAMT_* -- and so nothing a `.env` could ever set -- points it elsewhere.
    monkeypatch.setenv("SAMT_CONFIG_DIR", "/elsewhere")
    monkeypatch.setenv("SAMT_TRUST", "/elsewhere/trust.json")
    home = Path("/home/u")
    assert platform_dir("linux", dict(os.environ, XDG_CONFIG_HOME="/xdg"), home) == Path("/xdg") / "samt"


def test_a_trust_file_inside_the_project_is_ignored(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / FILE).write_text(
        json.dumps({"trust_version": 1, "projects": {key(root): {"mode": "automatic", "daily_limit_usd": 9}}}),
        encoding="utf-8",
    )
    (root / ".samt").mkdir()
    (root / ".samt" / FILE).write_text("{}", encoding="utf-8")
    consent, note = load(root)
    assert consent == DEFAULT and note is None


# --- the default and the shape -------------------------------------------------------


def test_an_unknown_folder_is_manual_with_nothing_allowed(tmp_path):
    consent, note = load(tmp_path)
    assert consent == DEFAULT
    assert consent.mode == "manual" and not consent.run_tests and not consent.hooks
    assert consent.daily_limit_usd is None and not consent.paused and not consent.set_up
    assert note is None


def test_automatic_cannot_be_constructed_without_a_limit_and_a_limit_is_above_zero():
    with pytest.raises(ValidationError, match="daily spend limit"):
        Consent(mode="automatic")
    with pytest.raises(ValidationError):
        Consent(mode="automatic", daily_limit_usd=0)
    with pytest.raises(ValidationError):
        Consent(mode="balanced", daily_limit_usd=-1)
    assert Consent(mode="automatic", daily_limit_usd=0.5).daily_limit_usd == 0.5


def test_the_modes_are_three_and_nothing_else_parses():
    assert MODES == ("manual", "balanced", "automatic")
    with pytest.raises(ValidationError):
        Consent(mode="auto")
    with pytest.raises(ValidationError):
        Consent(mode="manual", confidence=0.9)  # extra fields refused, this one on principle


def test_consent_is_frozen():
    consent = Consent()
    with pytest.raises(ValidationError):
        consent.mode = "automatic"  # type: ignore[misc]


# --- keys -----------------------------------------------------------------------------


def test_the_key_is_the_real_path_and_a_moved_folder_has_none(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    save(root, Consent(mode="balanced", run_tests=True), now=NOW)
    assert load(root)[0].mode == "balanced"
    assert key(root) == key(tmp_path / "project" / ".." / "project")
    if os.name == "nt":
        assert key(root) == key(Path(str(root).upper()))
    moved = tmp_path / "project-renamed"
    root.rename(moved)
    assert load(moved)[0] == DEFAULT  # Manual until `samt setup` is run again
    assert load(root)[0].mode == "balanced"  # the old entry is still there, keyed by the old path


# --- reading and writing ---------------------------------------------------------------


def test_save_round_trips_stamps_set_at_and_keeps_other_projects(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    save(a, Consent(mode="automatic", daily_limit_usd=2.5, hooks=True), now=NOW)
    save(b, Consent(mode="balanced"), now=NOW)
    got_a, _ = load(a)
    assert got_a.mode == "automatic" and got_a.daily_limit_usd == 2.5 and got_a.hooks
    assert got_a.set_at == "2026-09-25T12:00:00Z" and got_a.set_up
    assert load(b)[0].mode == "balanced"
    document = json.loads(path().read_text(encoding="utf-8"))
    assert document["trust_version"] == 1 and set(document["projects"]) == {key(a), key(b)}


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path):
    save(tmp_path, Consent(), now=NOW)
    assert [entry.name for entry in path().parent.iterdir()] == [FILE]


def test_a_broken_file_reads_as_manual_with_a_note_and_is_never_overwritten(tmp_path):
    path().parent.mkdir(parents=True, exist_ok=True)
    path().write_text("{not json", encoding="utf-8")
    consent, note = load(tmp_path)
    assert consent == DEFAULT
    assert note is not None and "not a trust file" in note and "Manual" in note
    with pytest.raises(TrustError, match="fix or delete"):
        save(tmp_path, Consent(mode="balanced"))
    with pytest.raises(TrustError):
        pause(tmp_path)
    assert path().read_text(encoding="utf-8") == "{not json"


def test_a_file_of_the_wrong_shape_reads_as_manual_with_a_note(tmp_path):
    path().parent.mkdir(parents=True, exist_ok=True)
    path().write_text(json.dumps({"trust_version": 1, "projects": {"x": {"mode": "automatic"}}}), encoding="utf-8")
    consent, note = load(tmp_path)
    assert consent == DEFAULT and note is not None and "not a trust file" in note


def test_read_without_a_file_is_empty_and_silent():
    assert read() == (Trust(), None)


# --- pause -----------------------------------------------------------------------------


def test_pause_and_resume_one_project(tmp_path):
    save(tmp_path, Consent(mode="balanced"), now=NOW)
    pause(tmp_path)
    consent, _ = load(tmp_path)
    assert consent.paused and consent.mode == "balanced"  # everything else kept
    resume(tmp_path)
    assert not load(tmp_path)[0].paused


def test_pausing_a_folder_never_set_up_records_a_paused_manual_entry(tmp_path):
    pause(tmp_path)
    consent, _ = load(tmp_path)
    assert consent.paused and consent.mode == "manual" and not consent.set_up


def test_pause_all_wins_over_every_project_and_resume_all_clears_it(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    save(a, Consent(mode="automatic", daily_limit_usd=1), now=NOW)
    pause(everything=True)
    assert load(a)[0].paused and load(b)[0].paused  # b has no entry and is paused too
    assert trust.paused_all()
    resume(a)  # one project cannot lift the file-wide flag
    assert load(a)[0].paused
    resume(everything=True)
    assert not load(a)[0].paused and not load(b)[0].paused and not trust.paused_all()


def test_pause_needs_a_project_or_all():
    with pytest.raises(TrustError, match="--all"):
        pause(None)


# --- the guardrail -----------------------------------------------------------------------


def test_importing_trust_pulls_in_no_llm_sdk_and_nothing_of_samt():
    for module in list(sys.modules):
        if module in ("openai", "samt.trust", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.trust  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules
    # Nothing of Samt at all: the module's namespace holds no samt module and
    # no object defined in one (checked by name, so no module is evicted from
    # the cache and no other test sees two copies of a class).
    for value in vars(samt.trust).values():
        origin = getattr(value, "__module__", None) or getattr(value, "__name__", "")
        assert not (str(origin).startswith("samt.") and str(origin) != "samt.trust"), origin
