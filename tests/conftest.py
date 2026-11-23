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

`pytest_runtest_setup` and `pytest_runtest_teardown`, around every fixture
of every test, name the test that wrote there, which the session's guard
could not: found 2026-11-03, the second time a test wrote
there -- a scratch test's `monkeypatch.undo()` took the redirect away and a
window's run added an entry to the real trust.json; the session's guard named
the last test of the run. Two layers, for every test. An audit hook
(`sys.addaudithook`) sees every open for writing, rename, removal, new
directory, chmod, utime and rmtree this process makes, from any thread and
through any copy of any module, and refuses one under the real directory
before it happens (`PermissionError`), keeping the stack that made it. And
the directory's files are stat-ed before and after each test, for what no
hook in this process sees: a child interpreter, a path through a link. Either
fails the test at its teardown, by name.

`isolated_env` is for tests that start a second interpreter: an environment
whose platform config variables all point at a temporary directory, so even an
accidental write in the child lands there.

`keystore_fake` stands an in-memory credential store where the OS store
would be (`keystore.backend`, the seam), for every test: the suite never
reads or writes this machine's Credential Manager, Keychain or Secret
Service. The tests marked `realstore` are the exception, and run only with
`--realstore`: CI passes it where a real store is set up for them (a
Secret Service under dbus-run-session on Linux, a temporary keychain on
macOS, the runner's Credential Manager on Windows), under a throwaway
service name.

`tmp_path` and the two per-test directories are made by `fresh_dir`, not by
pytest's numbered `mktemp`: the same names, without listing the whole session's
temporary directory for each one (found 2026-10-30, the suite at 17 minutes: an
empty test's setup cost more than most tests, and it grew with the square of
the number of tests).

One option lives here too: `--runslow`. A test marked `slow` (the runner parity
test, which runs this repo's own Phase 12 suite twice over) is skipped without
it, so a local run stays short; CI passes it. A flag, not an environment
variable: CI refuses any `SAMT_*` in its environment, and the goal file's own
`uv run pytest tests/...` commands must keep meaning exactly what they say.
"""

import hashlib
import os
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

COLOUR_SWITCHES = ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS")
"""Variables that make Typer force a colour terminal. `typer.rich_utils`
reads them once, when it is imported, and sets `FORCE_TERMINAL`. After that,
`--help` has ANSI codes between its words, so `"opinions only" in output`
is false. Found 2026-11-13 in the last full CI run: GitHub sets
`GITHUB_ACTIONS` on every runner, and three help tests failed on all four
systems. They are removed here, before the first import of samt (and so of
Typer), and child interpreters inherit the cleaned environment.
`tests/test_ci_environment.py` runs a help test under `GITHUB_ACTIONS=true`."""

for _name in COLOUR_SWITCHES:
    os.environ.pop(_name, None)

import samt.cli as ORIGINAL_CLI  # after the colour switches are gone
from samt import proposer as ORIGINAL_PROPOSER
from samt import env, keystore, setup, trust

REAL_CONFIG_DIR = trust.platform_dir(sys.platform, os.environ, Path.home())
"""Where Samt keeps the developer's own trust file and ledger on this machine.
Read once, before any fixture redirects anything."""


def pytest_addoption(parser):
    parser.addoption("--runslow", action="store_true", default=False, help="run the tests marked slow")
    parser.addoption(
        "--realstore",
        action="store_true",
        default=False,
        help="run the tests marked realstore against this machine's OS credential store",
    )


def pytest_collection_modifyitems(config, items):
    for option, marker in (("--runslow", "slow"), ("--realstore", "realstore")):
        if config.getoption(option):
            continue
        skip = pytest.mark.skip(reason=f"needs {option}")
        for item in items:
            if marker in item.keywords:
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


GUARDED: list[str] = [os.path.normcase(os.path.abspath(REAL_CONFIG_DIR))]
"""The directories no test may write under, as `_inside` compares them: the
real config directory, and a temporary one while `guarding` holds it."""

REFUSED: list[tuple[str, str, str]] = []
"""The writes the audit hook refused since the test began: (event, path, the
stack that made it)."""

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

_PATH_EVENTS = {
    # event -> which of its arguments are paths that the event writes
    "os.remove": (0,),
    "os.rmdir": (0,),
    "os.mkdir": (0,),
    "os.chmod": (0,),
    "os.chown": (0,),
    "os.utime": (0,),
    "os.truncate": (0,),
    "os.rename": (0, 1),
    "os.link": (1,),
    "os.symlink": (1,),
    "shutil.rmtree": (0,),
    "shutil.copyfile": (1,),
    "shutil.copytree": (1,),
    "shutil.move": (0, 1),
}
"""The audit events that change the file system by path (`os.replace` raises
`os.rename`; `Path.write_text`, `touch` and `tempfile` raise `open`)."""


def _inside(path: object) -> str | None:
    """The path, normalized, when it is under a guarded directory; else None.
    A file descriptor names no path, and is not looked at."""
    if isinstance(path, int) or path is None:
        return None
    try:
        name = os.path.normcase(os.path.abspath(os.fsdecode(os.fspath(path))))
    except (TypeError, ValueError):
        return None
    for root in GUARDED:
        if name == root or name.startswith(root + os.sep):
            return name
    return None


def _written(event: str, args: tuple) -> list[object]:
    """The paths an audit event writes: an open for writing, or one of
    `_PATH_EVENTS`."""
    if event == "open":
        path, mode, flags = (tuple(args) + (None, None, None))[:3]
        writing = (isinstance(mode, str) and any(letter in mode for letter in "wax+")) or bool((flags or 0) & _WRITE_FLAGS)
        return [path] if writing else []
    at = _PATH_EVENTS.get(event)
    if at is None:
        return []
    return [args[index] for index in at if index < len(args)]


def _refuse_writes_under_the_guarded(event: str, args: tuple) -> None:
    """The audit hook: a write under a guarded directory is refused before it
    happens, and kept with its stack for the test's teardown to name."""
    if event != "open" and event not in _PATH_EVENTS:
        return
    for path in _written(event, args):
        name = _inside(path)
        if name is not None:
            import traceback

            frames = [
                frame
                for frame in traceback.extract_stack()[:-1]
                if not any(part in frame.filename for part in ("pluggy", "_pytest", "conftest.py"))
            ]
            REFUSED.append((event, name, "".join(traceback.format_list(frames[-12:]))))
            raise PermissionError(f"a test may not write under {name}: refused by tests/conftest.py")


sys.addaudithook(_refuse_writes_under_the_guarded)


def _stamps(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root` with its size and modification time, read from
    the directory listing: cheap enough to take around every test."""
    stamps: dict[str, tuple[int, int]] = {}
    pending = [str(root)]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                        else:
                            stat = entry.stat(follow_symlinks=False)
                            stamps[entry.path] = (stat.st_size, stat.st_mtime_ns)
                    except OSError:
                        stamps[entry.path] = (-1, -1)
        except FileNotFoundError:
            continue
    return stamps


_STAMPED: dict[str, dict[str, tuple[int, int]]] = {}
"""The real directory's `_stamps` as each running test found it."""


def written_by(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> list[str]:
    """The files added, removed or changed between two `_stamps`."""
    return sorted(set(before) ^ set(after) | {name for name in before if name in after and before[name] != after[name]})


def no_write_said(refused: list[tuple[str, str, str]], changed: list[str]) -> str | None:
    """What fails a test that wrote under the real directory; None when it did not."""
    if not refused and not changed:
        return None
    said = [f"this test wrote under the real Samt config directory {REAL_CONFIG_DIR}"]
    said += [f"refused {event} {name}, from:\n{stack}" for event, name, stack in refused]
    if changed:
        said.append(f"changed there (by a child process, or a path the audit hook does not see): {changed}")
    said.append("Every test must go through the redirected trust.config_dir; find the path that did not.")
    return "\n".join(said)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    """Before any fixture of the test is set up: the real directory's stamps,
    and no refusal carried over."""
    _STAMPED[item.nodeid] = _stamps(REAL_CONFIG_DIR)
    REFUSED.clear()
    return (yield)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    """After every fixture of the test is torn down: the test that wrote under
    the real config directory -- refused by the audit hook, or done where it
    cannot see -- fails here, by name. A fixture's teardown is its test's."""
    raised: BaseException | None = None
    try:
        result = yield
    except BaseException as error:  # a fixture's teardown failed: still checked
        raised, result = error, None
    refused = list(REFUSED)
    REFUSED.clear()
    before = _STAMPED.pop(item.nodeid, None)
    changed = [] if before is None else written_by(before, _stamps(REAL_CONFIG_DIR))
    said = no_write_said(refused, changed)
    if said is not None:
        pytest.fail(said, pytrace=False)
    if raised is not None:
        raise raised
    return result


class guarding:
    """`GUARDED` with `root` in it too, for the guard's own tests: the writes
    refused under it are this object's `refused`, and leave `REFUSED` when it
    closes, so the test that made them on purpose is not failed for them."""

    def __init__(self, root: Path):
        self.root = os.path.normcase(os.path.abspath(root))
        self._kept: list[tuple[str, str]] | None = None

    def _mine(self) -> list[tuple[str, str, str]]:
        return [each for each in REFUSED if each[1] == self.root or each[1].startswith(self.root + os.sep)]

    @property
    def refused(self) -> list[tuple[str, str]]:
        """(event, path) of each write refused under `root`."""
        if self._kept is not None:
            return self._kept
        return [(event, name) for event, name, _ in self._mine()]

    def __enter__(self) -> "guarding":
        GUARDED.append(self.root)
        return self

    def __exit__(self, *_exc) -> None:
        GUARDED.remove(self.root)
        self._kept = self.refused
        for each in self._mine():
            REFUSED.remove(each)


_NUMBERS: Counter[str] = Counter()
"""The next number of each prefix `fresh_dir` was given, this session."""


def fresh_dir(factory: pytest.TempPathFactory, prefix: str) -> Path:
    """A new directory named as `factory.mktemp(prefix)` names one -- `trust0`,
    `trust1` -- for what `mktemp` costs on every call: it lists the session's
    whole temporary directory to find the highest number, and then tries a
    `current` symlink, which fails on Windows without the privilege. Three times
    per test, over a directory that ends the session with some 14,000 entries.
    Kept by the name's own rule: a directory `mktemp` took meanwhile is skipped."""
    while True:
        number = _NUMBERS[prefix]
        _NUMBERS[prefix] += 1
        try:
            return factory.mktemp(f"{prefix}{number}", numbered=False)
        except FileExistsError:
            continue


@pytest.fixture
def tmp_path(request, tmp_path_factory) -> Path:
    """pytest's `tmp_path`, through `fresh_dir`: the test's name cut as pytest
    cuts it, then its number. No retention setting is used here, so pytest's
    fixture would remove nothing after the test either."""
    return fresh_dir(tmp_path_factory, re.sub(r"[\W]", "_", request.node.name)[:30])


@pytest.fixture(autouse=True)
def _moments_in_utc(monkeypatch):
    """A screen shows a moment in this machine's time (`screen.ZONE`); the
    suite pins it to UTC, so no expected string depends on where it runs.
    By name, so the copy of `samt.screen` in use is the one patched."""
    from datetime import timezone

    monkeypatch.setattr("samt.screen.ZONE", timezone.utc)


@pytest.fixture(autouse=True)
def _trust_in_a_temporary_directory(tmp_path_factory, monkeypatch):
    where = fresh_dir(tmp_path_factory, "trust")
    monkeypatch.setattr(trust, "config_dir", lambda: where)
    return where


@pytest.fixture(autouse=True)
def _one_agent_at_home(tmp_path_factory, monkeypatch):
    """`samt hooks --install` writes a stop hook per coding agent it detects by a
    directory in the user's home (`hooks.detect`). The suite's home holds Claude
    Code's and no other, on every machine, so what a test installs never depends
    on who is logged in; a detection test points `hooks.home` elsewhere."""
    from samt import hooks

    home = fresh_dir(tmp_path_factory, "home")
    (home / ".claude").mkdir()
    monkeypatch.setattr(hooks, "home", lambda: home)
    # `Path.home` too: several import-guard tests evict `samt.*` modules and
    # leave a second copy behind, whose `home` a patch on this copy does not
    # reach; `pathlib.Path` is one class, and `hooks.home` reads it. Only
    # hooks and trust.config_dir (redirected above) ever ask for the home.
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("COPILOT_HOME", raising=False)
    return home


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


@pytest.fixture(autouse=True)
def _no_provider_list(monkeypatch):
    """No test reads a provider's model list over the network.

    The derived default (`proposer.resolution`) asks the selected endpoint
    for its list once per process (`listing_once`); here the one `GET`
    behind it (`listed_models`) is stood in for by a read that answers
    nothing, so every test sees the first ranked standing, not confirmed
    listed -- `no key`, or `<provider> did not answer the list` -- and
    nothing leaves the machine. The per-process memo is cleared too. A test
    of the listing itself stands its own answer in through the same seam.
    Patched through the globals of the `resolve_model` the CLI bound, as
    `use_client` patches `make_client`: a boundary test evicts
    `samt.proposer` from the module cache and re-imports it, so the module
    the test files bound at collection (imported here, at the top, before
    any test file) and the one in the cache now can differ, and both are
    patched -- the function's own globals are the ones `resolution` reads.
    """
    import samt.cli
    from samt import proposer

    import openai

    spaces = {
        id(space): space
        for space in (
            ORIGINAL_CLI.resolve_model.__globals__,
            vars(ORIGINAL_PROPOSER),
            samt.cli.resolve_model.__globals__,
            vars(proposer),
        )
    }
    for space in spaces.values():
        space["_LISTINGS"].clear()
        real = space["listed_models"]

        def guarded(client, provider, real=real):
            # A double that says it lists models (`lists_models = True`) is
            # read as the real client would be; the SDK's own client, which
            # would reach the network, and every other double are not.
            if isinstance(client, openai.OpenAI) or not getattr(client, "lists_models", False):
                return None
            return real(client, provider)

        monkeypatch.setitem(space, "listed_models", guarded)


class FakeStore:
    """An OS credential store in memory: what `keystore.backend` builds in
    every test. `items` is (service, name) -> value; `reads` counts reads."""

    label = "the test store"

    def __init__(self):
        self.items = {}
        self.reads = 0

    def get_password(self, service, name):
        self.reads += 1
        return self.items.get((service, name))

    def set_password(self, service, name, value):
        self.items[(service, name)] = value

    def delete_password(self, service, name):
        from keyring.errors import PasswordDeleteError

        if (service, name) not in self.items:
            raise PasswordDeleteError("No such password!")
        del self.items[(service, name)]


@pytest.fixture(autouse=True)
def keystore_fake(request, monkeypatch):
    """The in-memory store, for every test but the `realstore` ones. Also
    forgets which names this process set from a `.env` (`env.origin`): a
    test's `.env` must not attribute another test's key."""
    monkeypatch.setattr(env, "_ORIGINS", {})
    # No project is bound across tests (`proposer.bind`): every copy of the
    # module a boundary test may have re-imported starts unbound.
    import samt.proposer

    for module in {id(each): each for each in (ORIGINAL_PROPOSER, samt.proposer)}.values():
        monkeypatch.setattr(module, "_BOUND", None)
        monkeypatch.setattr(module, "_PICKED", None)
    if "realstore" in request.keywords:
        return None
    store = FakeStore()
    monkeypatch.setattr(keystore, "backend", lambda: (store, store.label))
    return store


def _no_key_typed(prompt):
    raise EOFError


def _keep_the_provider(ask, say, rows, current, **_):
    from samt.providers import PROVIDERS

    return PROVIDERS[current]


@pytest.fixture(autouse=True)
def _setup_keeps_the_provider_and_types_no_key(monkeypatch):
    """At a terminal `samt setup` now asks the provider and, with no key
    anywhere, the key -- before every question the rest of the suite
    scripts. Every test is a person who presses Enter at the provider
    question without a line of input and types no key at the hidden prompt
    (end of input), so the suite's scripted answers stay the ones they were
    written for, and no test ever reaches `getpass` on the real console.
    The two questions' own tests (`test_setup.py`, `real_questions`) put
    the real ones back."""
    monkeypatch.setattr(setup, "ask_provider", _keep_the_provider)
    monkeypatch.setattr(setup, "read_secret", _no_key_typed)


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


@pytest.fixture
def asked_as_before(monkeypatch):
    """The questions as `samt setup` and `samt init --write` ask them on a
    folder already set up: the guide's door (`cli.guided`) closed. Since
    the plan, step 1, a folder not set up opens on
    the guide at a terminal; the questions themselves are the same functions
    either way, and a test of them says which door it came through."""
    import samt.cli

    monkeypatch.setattr(samt.cli, "guided", lambda root: False)
