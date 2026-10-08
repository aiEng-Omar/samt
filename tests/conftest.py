"""Shared fixtures for every test.

One rule lives here: no test ever reads or writes the developer's real trust
file or ledger. Two fixtures enforce it from two sides.

`_trust_in_a_temporary_directory` redirects `trust.config_dir` -- the one
seam (docs/boundaries/consent.md) -- to a fresh temporary directory for
every test, so a command a test runs finds an unknown folder (Manual) unless
the test sets something up itself.

`_the_real_config_directory_is_never_touched` fingerprints the real directory
once when the session starts and again when it ends, and fails the run if
anything under it changed. Found necessary: an import-boundary test once
evicted `samt.trust` from the module cache, a later test's `save` reached the
second copy of the module -- unpatched -- and 43 entries for pytest's temporary
folders landed in the real file. The per-test redirect could not see that; this
guard does.

`isolated_env` is for tests that start a second interpreter: an environment
whose platform config variables all point at a temporary directory, so even an
accidental write in the child lands there.

One option lives here too: `--runslow`. A test marked `slow` (the runner parity
test, which runs this repo's own Phase 12 suite twice over) is skipped without
it, so a local run stays short; CI passes it. A flag, not an environment
variable: CI refuses any `SAMT_*` in its environment, and the goal file's own
`uv run pytest tests/...` commands must keep meaning exactly what they say.
"""

import hashlib
import os
import sys
from pathlib import Path

import pytest

from samt import setup, trust

REAL_CONFIG_DIR = trust.platform_dir(sys.platform, os.environ, Path.home())
"""Where Samt keeps the developer's own trust file and ledger on this machine.
Read once, before any fixture redirects anything."""


def pytest_addoption(parser):
    parser.addoption("--runslow", action="store_true", default=False, help="run the tests marked slow")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--runslow"):
        return
    skip = pytest.mark.skip(reason="needs --runslow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


def _fingerprint(root: Path) -> dict[str, str]:
    """Every file under `root` with a hash of its bytes; empty when there is none."""
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.fixture(scope="session", autouse=True)
def _the_real_config_directory_is_never_touched():
    before = _fingerprint(REAL_CONFIG_DIR)
    yield
    after = _fingerprint(REAL_CONFIG_DIR)
    if before != after:
        changed = sorted(
            set(before) ^ set(after) | {name for name in before if name in after and before[name] != after[name]}
        )
        pytest.fail(
            f"the test run touched the real Samt config directory {REAL_CONFIG_DIR}: {changed}. "
            "Every test must go through the redirected trust.config_dir; find the path that did not.",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _trust_in_a_temporary_directory(tmp_path_factory, monkeypatch):
    where = tmp_path_factory.mktemp("trust")
    monkeypatch.setattr(trust, "config_dir", lambda: where)
    return where


@pytest.fixture(autouse=True)
def _typed_at_a_terminal(monkeypatch):
    """Every test is a person at a terminal unless it says otherwise.

    A paid call from a process with no terminal is an automatic action
    (protection 8), and `CliRunner`'s streams are never ttys: without this the
    whole suite would be refused in Manual mode. `no_terminal` is the opt-out
    for the tests of the refusal itself. `interactive` (may Samt ask?) stays
    what the per-file `tty` / `no_tty` fixtures make it.
    """
    monkeypatch.setattr(setup, "terminal", lambda: True)


@pytest.fixture(autouse=True)
def _one_provider_at_most(monkeypatch):
    """No test sees the developer's other providers.

    `providers.select` infers the provider from which key is exported, so a
    shell holding `OPENAI_API_KEY` beside the OpenRouter key the tests manage
    would flip every credentials test to a different message on this machine
    and not the next. Every provider key but OpenRouter's, the two selection
    variables and the model are removed for every test; a test that wants
    one sets it. The model too because the confirmed destination the tests
    record (`test_trust.OPENROUTER`) names the table's default, and because
    `env.apply` fills `SAMT_MODEL` from a `.env` a test writes into the real
    environment, where it would outlive that test. Under `SAMT_RECORD`
    nothing is removed: a recording is typed by the user at a terminal,
    against the provider they chose.
    """
    if os.environ.get("SAMT_RECORD"):
        return
    from samt import providers

    for name in providers.KEY_NAMES:
        if name != "OPENROUTER_API_KEY":
            monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv(providers.PROVIDER_ENV, raising=False)
    monkeypatch.delenv(providers.BASE_URL_ENV, raising=False)
    monkeypatch.delenv(providers.MODEL_ENV, raising=False)


@pytest.fixture
def no_terminal(monkeypatch):
    """A process with no terminal: a script, a pipe, a coding agent's shell."""
    monkeypatch.setattr(setup, "terminal", lambda: False)
    monkeypatch.setattr(setup, "interactive", lambda: False)


@pytest.fixture
def isolated_env(tmp_path):
    """An environment for a child interpreter whose config directory -- on
    every platform's rule -- is a temporary one."""
    home = tmp_path / "home"
    home.mkdir()
    return {
        **os.environ,
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "HOME": str(home),
        "USERPROFILE": str(home),
    }
