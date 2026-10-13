"""The key `samt setup` stores: the OS credential store, else a private file.

Every test here runs against the in-memory store `tests/conftest.py`
installs (`keystore_fake`), never this machine's own -- except the ones
marked `realstore`, which run only with `--realstore` (CI passes it on
Linux under a real Secret Service, on macOS against a temporary keychain,
and on Windows against the runner's Credential Manager), under a throwaway
service name.
"""

import os
import secrets
import stat
import sys
import threading
from pathlib import Path

import pytest

from samt import keystore, trust
from samt.keystore import Found, Held, KeystoreError, Written

NAME = "OPENROUTER_API_KEY"
OTHER = "OPENAI_API_KEY"
SECRET = "sk-or-v1-keystore-test-value"
posix = pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX; Windows protects the file by its profile's access list")


class Untouchable:
    """A store any call to which fails the test: what "never consulted" means."""

    label = "the untouchable store"

    def __getattr__(self, name):
        raise AssertionError(f"the store was consulted ({name})")


def use(monkeypatch, store, label=None):
    monkeypatch.setattr(keystore, "backend", lambda: (store, label or getattr(store, "label", "the test store")))


def unavailable(monkeypatch, why="no D-Bus session (a headless machine, SSH, WSL or a container)"):
    def refuse():
        raise keystore.Unanswered(why)

    monkeypatch.setattr(keystore, "backend", refuse)


# --- the table ------------------------------------------------------------------------


def test_the_stores_are_a_closed_table_and_keyrings_own_choice_is_never_asked():
    assert keystore.STORES == (
        ("keyring.backends.Windows", "WinVaultKeyring", "Windows Credential Manager"),
        ("keyring.backends.macOS", "Keyring", "the macOS Keychain"),
        ("keyring.backends.SecretService", "Keyring", "the Secret Service"),
    )
    # `get_keyring` would read PYTHON_KEYRING_BACKEND, a keyringrc.cfg and any
    # installed third-party backend, plaintext ones included.
    import ast

    tree = ast.parse(Path(keystore.__file__).read_text(encoding="utf-8"))
    names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)} | {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
    }
    assert names.isdisjoint({"get_keyring", "set_keyring", "core"})
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names} | {
        node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    }
    assert imported <= {"hashlib", "hmac", "importlib", "json", "os", "re", "secrets", "stat", "sys", "threading", "collections.abc", "dataclasses", "pathlib", "typing", "samt", "keyring.errors"}, imported


# --- writing and reading ----------------------------------------------------------------


def test_nothing_is_stored_until_written_and_reading_then_touches_no_store(monkeypatch):
    use(monkeypatch, Untouchable())
    assert keystore.read(NAME) == Found(None, None, "", None)
    assert keystore.held() == {}


def test_auto_writes_to_the_store_one_entry_per_key_and_records_the_place(keystore_fake):
    written = keystore.write(NAME, SECRET)
    assert written == Written("keyring", "the test store", None)
    assert keystore_fake.items == {(keystore.SERVICE, NAME): SECRET}
    assert keystore.held() == {NAME: Held("keyring", "the test store")}
    found = keystore.read(NAME)
    assert found.value == SECRET and found.place == "keyring" and found.where == "the test store" and found.problem is None
    # A second key is its own entry, never a blob of several.
    keystore.write(OTHER, "sk-other")
    assert keystore_fake.items == {(keystore.SERVICE, NAME): SECRET, (keystore.SERVICE, OTHER): "sk-other"}
    # The record names places, never a value.
    record = (trust.config_dir() / keystore.DIRECTORY / keystore.INDEX).read_text(encoding="utf-8")
    assert SECRET not in record and "sk-other" not in record


def test_auto_falls_back_to_the_file_and_says_why_never_silently(monkeypatch):
    unavailable(monkeypatch)
    written = keystore.write(NAME, SECRET)
    assert written.place == "file" and written.fell_back == "no D-Bus session (a headless machine, SSH, WSL or a container)"
    where = trust.config_dir() / keystore.DIRECTORY / NAME
    assert written.where == str(where) and where.read_bytes() == SECRET.encode("utf-8")
    assert keystore.held() == {NAME: Held("file", str(where))}
    # Read back from the file; the store is never asked.
    use(monkeypatch, Untouchable())
    assert keystore.read(NAME).value == SECRET


def test_a_store_that_refuses_the_write_falls_back_under_auto(monkeypatch):
    class Refusing:
        label = "the test store"

        def set_password(self, service, name, value):
            raise RuntimeError(f"the vault is full ({value})")

    use(monkeypatch, Refusing())
    written = keystore.write(NAME, SECRET)
    assert written.place == "file" and "refused the write" in written.fell_back
    # The value is never in the words, even when an error message carried it.
    assert SECRET not in written.fell_back


def test_store_keyring_fails_loudly_instead_of_falling_back(monkeypatch):
    unavailable(monkeypatch)
    with pytest.raises(KeystoreError) as raised:
        keystore.write(NAME, SECRET, store="keyring")
    said = str(raised.value)
    assert said.startswith("--store keyring: no D-Bus session") and "nothing stored" in said and "--store file" in said
    assert keystore.held() == {} and not (trust.config_dir() / keystore.DIRECTORY / NAME).exists()


def test_store_file_never_touches_the_store(monkeypatch):
    use(monkeypatch, Untouchable())
    written = keystore.write(NAME, SECRET, store="file")
    assert written.place == "file" and written.fell_back is None
    assert keystore.read(NAME).value == SECRET


def test_writing_again_moves_the_key_and_leaves_nothing_behind(keystore_fake, monkeypatch):
    keystore.write(NAME, "sk-first", store="file")
    keystore.write(NAME, SECRET)  # auto: the store answers now
    assert keystore.held()[NAME].place == "keyring"
    assert not (trust.config_dir() / keystore.DIRECTORY / NAME).exists()
    keystore.write(NAME, "sk-third", store="file")
    assert keystore_fake.items == {} and keystore.read(NAME).value == "sk-third"


def test_a_value_with_whitespace_or_a_control_character_or_too_long_is_refused(keystore_fake):
    for bad in ("", "sk or", "sk\tor", "sk-\x00", "x" * (keystore.MAX_LENGTH + 1)):
        with pytest.raises(KeystoreError):
            keystore.write(NAME, bad)
    assert keystore_fake.items == {} and keystore.held() == {}
    keystore.write(NAME, "x" * keystore.MAX_LENGTH)


def test_a_name_outside_the_variables_shape_is_refused(keystore_fake):
    for bad in ("../trust.json", "index.json", "key", "OPENROUTER API KEY"):
        with pytest.raises(KeystoreError):
            keystore.write(bad, SECRET)


# --- reads come only from the recorded place -------------------------------------------------


def test_reads_come_only_from_the_recorded_place(keystore_fake, monkeypatch):
    keystore.write(NAME, SECRET)
    # A file planted beside the record is not read: the record says the store.
    (trust.config_dir() / keystore.DIRECTORY / NAME).write_bytes(b"sk-planted")
    assert keystore.read(NAME).value == SECRET
    # The store no longer answers: a problem, said, and never the file instead.
    unavailable(monkeypatch, "the Secret Service is neither running nor activatable")
    found = keystore.read(NAME)
    assert found.value is None and found.place == "keyring"
    assert found.problem == "the test store did not answer: the Secret Service is neither running nor activatable"
    # The store holds no entry any more: said, with how to put it back.
    use(monkeypatch, keystore_fake)
    keystore_fake.items.clear()
    found = keystore.read(NAME)
    assert found.value is None and found.problem == "the test store no longer holds it"
    assert found.advice == "samt setup at a terminal stores it again"


def test_a_recorded_file_that_is_gone_is_said(monkeypatch):
    keystore.write(NAME, SECRET, store="file")
    (trust.config_dir() / keystore.DIRECTORY / NAME).unlink()
    found = keystore.read(NAME)
    assert found.value is None and found.place == "file" and "is gone" in found.problem


def test_a_record_that_cannot_be_read_is_said_and_holds_nothing():
    folder = trust.config_dir() / keystore.DIRECTORY
    folder.mkdir(parents=True)
    (folder / keystore.INDEX).write_bytes(b"{not json")
    assert keystore.held() == {}
    found = keystore.read(NAME)
    assert found.value is None and "could not be read" in found.problem and "samt setup --forget-key" in found.advice


# --- bounded calls ----------------------------------------------------------------------------


class Blocking:
    """A store whose reads never come back until released: a dialog nobody answers."""

    def __init__(self, label):
        self.label = label
        self.release = threading.Event()
        self.answered = threading.Event()
        """Set once a call came back: a caller that saw it waited for the store."""

    def get_password(self, service, name):
        self.release.wait(10)
        self.answered.set()
        return SECRET

    def set_password(self, service, name, value):
        self.release.wait(10)
        self.answered.set()


@pytest.mark.parametrize(
    ("label", "advice"),
    [
        ("the macOS Keychain", "it may be asking for permission (it asks again after the Python running samt changes): run samt doctor at a terminal and choose Always Allow"),
        ("the Secret Service", "its keyring is likely locked: unlock it (log in to the desktop, or open your keyring app), then run samt doctor"),
        ("Windows Credential Manager", "run samt doctor again; samt setup --forget-key, then samt setup --store file, keeps the key in a file instead"),
    ],
)
def test_a_store_that_does_not_answer_is_abandoned_after_the_timeout_and_said_per_store(monkeypatch, label, advice):
    blocking = Blocking(label)
    use(monkeypatch, blocking, label)
    keystore.write(NAME, SECRET, store="file")  # the record first, by hand below
    keystore._record(NAME, "keyring", label)
    monkeypatch.setattr(keystore, "TIMEOUT", 0.2)
    try:
        found = keystore.read(NAME)
        # Abandoned, not waited for: the store's call had not come back when
        # the read did. An order of events, not a clock reading.
        assert not blocking.answered.is_set()
    finally:
        blocking.release.set()
    assert found.value is None and found.problem == f"{label} did not answer within 0.2 seconds"
    assert found.advice == advice


def test_the_store_is_given_sixty_seconds_at_a_terminal_and_three_off_one(monkeypatch):
    # A person at a terminal has to read the macOS Keychain's dialog and press
    # Always Allow; a hook or an agent's shell has nobody to. stdin alone is
    # the test, as `setup.terminal` has it.
    class Tty:
        def isatty(self):
            return True

    class Pipe:
        def isatty(self):
            return False

    monkeypatch.setattr(keystore.sys, "stdin", Tty())
    assert keystore.limit() == keystore.TERMINAL_TIMEOUT == 60.0
    monkeypatch.setattr(keystore.sys, "stdin", Pipe())
    assert keystore.limit() == keystore.TIMEOUT == 3.0
    # The bound a call was given is the one its message names.
    blocking = Blocking("the macOS Keychain")
    use(monkeypatch, blocking, "the macOS Keychain")
    monkeypatch.setattr(keystore, "limit", lambda: 0.3)
    try:
        written = keystore.write(NAME, SECRET)
    finally:
        blocking.release.set()
    assert written.fell_back == "the macOS Keychain did not answer within 0.3 seconds"


def test_a_write_the_store_does_not_answer_falls_back_under_auto_and_fails_under_keyring(monkeypatch):
    blocking = Blocking("the Secret Service")
    use(monkeypatch, blocking)
    monkeypatch.setattr(keystore, "TIMEOUT", 0.2)
    try:
        written = keystore.write(NAME, SECRET)
        assert written.place == "file" and written.fell_back == "the Secret Service did not answer within 0.2 seconds"
        with pytest.raises(KeystoreError, match="did not answer"):
            keystore.write(NAME, SECRET, store="keyring")
    finally:
        blocking.release.set()


def test_an_exception_from_the_store_is_said_by_its_kind(monkeypatch, keystore_fake):
    keystore.write(NAME, SECRET)

    class Locked:
        label = "the test store"

        def get_password(self, service, name):
            raise RuntimeError("Failed to unlock the collection!")

    use(monkeypatch, Locked())
    found = keystore.read(NAME)
    assert found.problem == "the test store refused the read (RuntimeError: Failed to unlock the collection!)"


def test_no_dbus_session_on_linux_is_unavailable_without_a_probe(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr(keystore, "_ALLOW_REAL", True)

    def no_import(name, *args, **kwargs):
        raise AssertionError(f"probed {name}")

    monkeypatch.setattr(keystore.importlib, "import_module", no_import)
    with pytest.raises(keystore.Unanswered) as raised:
        keystore._real_backend()
    assert str(raised.value) == keystore.NO_DBUS


def test_the_real_store_is_never_reached_from_a_test_that_did_not_ask_for_it():
    # A module evicted and re-imported by a boundary test would carry the
    # real factory: it refuses under pytest unless a `realstore` test allowed it.
    with pytest.raises(keystore.Unanswered, match="never touched by a test"):
        keystore._real_backend()


# --- the file ---------------------------------------------------------------------------------


@posix
def test_the_file_is_private_from_its_creation_and_never_chmodded(monkeypatch):
    unavailable(monkeypatch)

    def no_chmod(*args, **kwargs):
        raise AssertionError("chmod after creation")

    monkeypatch.setattr(os, "chmod", no_chmod)
    monkeypatch.setattr(os, "fchmod", no_chmod)
    keystore.write(NAME, SECRET)
    folder = trust.config_dir() / keystore.DIRECTORY
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / NAME).stat().st_mode) == 0o600
    assert stat.S_IMODE((folder / keystore.INDEX).stat().st_mode) == 0o600


@posix
def test_a_file_or_folder_open_to_others_is_refused_with_the_fix_named(monkeypatch):
    unavailable(monkeypatch)
    keystore.write(NAME, SECRET)
    folder = trust.config_dir() / keystore.DIRECTORY
    (folder / NAME).chmod(0o644)
    found = keystore.read(NAME)
    assert found.value is None and f"chmod 600 {folder / NAME}" in found.problem
    (folder / NAME).chmod(0o600)
    folder.chmod(0o755)
    with pytest.raises(KeystoreError, match=f"chmod 700 {folder}"):
        keystore.write(NAME, SECRET)
    assert keystore.read(NAME).value is None
    folder.chmod(0o700)
    assert keystore.read(NAME).value == SECRET


@posix
def test_a_link_in_place_of_the_file_is_refused(monkeypatch, tmp_path):
    unavailable(monkeypatch)
    keystore.write(NAME, SECRET)
    target = trust.config_dir() / keystore.DIRECTORY / NAME
    target.unlink()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_text("sk-elsewhere", encoding="utf-8")
    elsewhere.chmod(0o600)
    target.symlink_to(elsewhere)
    found = keystore.read(NAME)
    assert found.value is None and "is a link" in found.problem


def test_the_file_is_written_whole_or_not_at_all(monkeypatch):
    unavailable(monkeypatch)
    keystore.write(NAME, "sk-before", store="file")
    real_replace = os.replace

    def cut(src, dst, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", cut)
    with pytest.raises(KeystoreError):
        keystore.write(NAME, SECRET, store="file")
    monkeypatch.setattr(os, "replace", real_replace)
    folder = trust.config_dir() / keystore.DIRECTORY
    assert keystore.read(NAME).value == "sk-before"
    assert [each.name for each in folder.iterdir() if each.name.endswith(".tmp")] == []


# --- forgetting ------------------------------------------------------------------------------


def test_forget_removes_every_stored_key_from_its_place_and_sweeps_the_store(keystore_fake):
    keystore.write(NAME, SECRET)
    keystore.write(OTHER, "sk-other", store="file")
    keystore_fake.items[(keystore.SERVICE, "GROQ_API_KEY")] = "sk-orphan"  # its record was deleted
    forgotten = keystore.forget((NAME, OTHER, "GROQ_API_KEY", "MISTRAL_API_KEY"))
    assert forgotten.removed == (
        (NAME, "the test store"),
        (OTHER, str(trust.config_dir() / keystore.DIRECTORY / OTHER)),
        ("GROQ_API_KEY", "the test store"),
    )
    assert forgotten.problems == ()
    assert keystore_fake.items == {} and keystore.held() == {}
    assert not (trust.config_dir() / keystore.DIRECTORY / OTHER).exists()
    assert keystore.forget((NAME,)).removed == ()


def test_forget_stops_asking_a_store_that_does_not_answer(monkeypatch):
    keystore.write(OTHER, "sk-other", store="file")
    calls = []

    def refuse():
        calls.append(1)
        raise keystore.Unanswered("no D-Bus session (a headless machine, SSH, WSL or a container)")

    monkeypatch.setattr(keystore, "backend", refuse)
    forgotten = keystore.forget((NAME, OTHER, "GROQ_API_KEY"))
    assert forgotten.removed == ((OTHER, str(trust.config_dir() / keystore.DIRECTORY / OTHER)),)
    assert len(calls) == 1 and keystore.held() == {}


# --- the digest a destination is bound by ----------------------------------------------------------


def test_the_digest_is_keyed_stable_per_row_and_never_the_value(monkeypatch):
    # HMAC over the variable and the value, keyed by 32 random bytes made once
    # beside the keys: not reversible, and meaningless on another machine.
    assert keystore.digest(NAME, SECRET) is None  # no binding key yet, and none made by a check
    first = keystore.digest(NAME, SECRET, create=True)
    assert first is not None and len(first) == 64 and SECRET not in first
    assert keystore.digest(NAME, SECRET) == first
    assert keystore.digest(OTHER, SECRET) != first and keystore.digest(NAME, "sk-another") != first
    binding = trust.config_dir() / keystore.DIRECTORY / keystore.BINDING
    assert len(binding.read_bytes()) == 32
    if os.name == "posix":
        assert stat.S_IMODE(binding.stat().st_mode) == 0o600
    # Made once: another create keeps it.
    assert keystore.digest(NAME, SECRET, create=True) == first
    # Another binding key, another digest: a digest copied from another machine binds nothing.
    binding.write_bytes(b"x" * 32)
    assert keystore.digest(NAME, SECRET) != first
    # Forgetting the keys keeps the binding key: what was bound to an exported key stays bound.
    keystore.write(NAME, SECRET)
    keystore.forget((NAME,))
    assert binding.exists()


# --- the directory -----------------------------------------------------------------------------


def test_the_config_directory_is_the_one_platformdirs_names_on_this_os():
    # One rule for Samt's directory: the keys' fallback lives beside
    # trust.json, and trust's rule is platformdirs' answer on every OS CI runs.
    import platformdirs

    from conftest import REAL_CONFIG_DIR

    assert REAL_CONFIG_DIR == Path(platformdirs.user_config_dir("samt", appauthor=False, roaming=False))


# --- every OS in CI ----------------------------------------------------------------------------


def test_ci_runs_the_suite_on_every_os_and_the_keystore_against_a_real_store_on_each():
    from samt import providers

    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "os: [ubuntu-latest, ubuntu-26.04, macos-latest, windows-latest]" in workflow and "fail-fast: false" in workflow
    # Linux: a real Secret Service, unlocked from stdin under its own session bus (keyring's headless recipe),
    # on both Ubuntu rows: the step is keyed on the OS, never on one runner label.
    assert "gnome-keyring" in workflow and "dbus-run-session" in workflow and "gnome-keyring-daemon --unlock" in workflow
    assert "if: runner.os == 'Linux'" in workflow
    # macOS: a temporary keychain, never the runner's login keychain.
    assert "security create-keychain" in workflow and "security default-keychain" in workflow
    # Each OS runs the realstore tests, which nothing else runs.
    assert workflow.count("-m realstore --realstore") == 3
    # Still offline by construction: no secret, and every provider's key refused.
    assert "secrets." not in workflow
    for name in providers.KEY_NAMES:
        assert name in workflow, name


# --- the real stores (CI: --realstore) ---------------------------------------------------------


@pytest.fixture
def real(monkeypatch):
    monkeypatch.setattr(keystore, "SERVICE", f"samt-test-{secrets.token_hex(6)}")
    monkeypatch.setattr(keystore, "_ALLOW_REAL", True)
    monkeypatch.setattr(keystore, "backend", keystore._real_backend)
    yield
    keystore.forget((NAME, OTHER))


@pytest.mark.realstore
def test_the_real_store_keeps_reads_and_forgets_a_key(real):
    name, why = keystore.available()
    assert name is not None, why
    written = keystore.write(NAME, SECRET, store="keyring")
    assert written.place == "keyring" and written.where == name
    assert keystore.read(NAME).value == SECRET
    keystore.write(NAME, "sk-replaced", store="keyring")
    assert keystore.read(NAME).value == "sk-replaced"
    forgotten = keystore.forget((NAME, OTHER))
    assert forgotten.removed == ((NAME, name),) and keystore.read(NAME).value is None
