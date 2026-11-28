"""The key `samt setup` stored: in the OS credential store, else in a file only the user can read.

Where a key comes from, in order, is the proposer's to say
(`proposer.credential`): the shell, then the project's `.env`, then what
this module holds. This module is the third place, and only that. It imports
`trust` for the directory and nothing else of Samt, and no SDK.

**Two places, and a record of which holds each key.** No AI command-line
tool relies on the OS store alone: Python's `keyring` hangs on a locked
Secret Service, fails on headless Linux, WSL and containers, and the macOS
Keychain asks again after the interpreter changes. So a key goes to the OS
store when it answers and to a file beside trust.json when it does not --
said when that happens, never silently -- and `index.json` records which.
**Reads come only from the recorded place.** A store that does not answer
is a problem, said with what to do, and never a reason to read somewhere
else: a key read from a place the user did not choose is not their key.

**The store is a closed list** (`STORES`), like `models.RUNNERS`: Windows
Credential Manager, the macOS Keychain, the Secret Service. The first whose
`priority` does not raise is used. `keyring.get_keyring()` is never called,
so `PYTHON_KEYRING_BACKEND`, a `keyringrc.cfg` and any third-party or
plaintext backend are never consulted. One entry per key -- service `samt`,
user name the provider's variable -- never a blob of several, which
Windows would cap near 1,280 characters.

**Every call to the store is bounded.** It runs in a daemon thread and is
waited for `limit()` seconds -- `TERMINAL_TIMEOUT` at a terminal, where a
person has to read the macOS Keychain's dialog and press Always Allow, and
`TIMEOUT` off one, where nobody can; building the backend is inside the
bound (the Secret Service's `priority` opens the D-Bus connection). A
timeout or an exception is "the store did not answer", with why; an unlock
dialog nobody answers costs a hook three seconds, not a hang. On Linux with
no `DBUS_SESSION_BUS_ADDRESS` the store is unavailable without a probe.

**The file is private from its creation.** The folder is made with mode
0700 and every file with `os.open(..., 0o600)` under a temporary name,
then `os.replace`d into place: never `chmod`ed after, so there is no moment
the key is readable by others. A folder or file found more open than that,
owned by another user, or a link, is refused, read or write, with the fix
named -- `ssh`'s rule for a private key. On Windows the mode sets only the
read-only bit; what keeps the file to the user is the folder's access list,
inherited from `%LOCALAPPDATA%` in the user's profile: their account,
SYSTEM and Administrators.

**The honest limit, for both places.** Neither hides the key from a
program running as the user -- a coding agent included -- which can read
it with the same OS call Samt makes, or read the file, as it can read the
shell's environment. Both keep the key out of the project and out of git.

No value is ever returned in words, logged or put in an exception: errors
are said by kind, with any value scrubbed from a message that carried it.

**The digest a destination is bound by** (`digest`) is the one other thing
kept here: HMAC-SHA256 over a provider's variable and a key, keyed by 32
random bytes made once beside the keys (`binding.key`, written like the
fallback file). `samt setup` seals it beside the destination, so automatic
work goes only with the key confirmed at a terminal. Never the value; not
reversible; meaningless on another machine.
"""

import hashlib
import hmac
import importlib
import json
import os
import re
import secrets
import stat
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from samt import replace_file, trust

SERVICE = "samt"
"""The service name every entry is stored under; the user name is the
provider's variable (`OPENROUTER_API_KEY`), the name the docs already use."""

DIRECTORY = "keys"
INDEX = "index.json"
BINDING = "binding.key"
"""The 32 random bytes the destination's key digest is keyed by."""
INDEX_VERSION = 1
TIMEOUT = 3.0
"""Seconds a call to the store is waited for off a terminal: a hook, an
agent's shell, a pipe -- nowhere a dialog could be answered."""

TERMINAL_TIMEOUT = 60.0
"""Seconds at a terminal: the macOS Keychain's dialog has to be read and
Always Allow pressed, and three seconds were not enough for that (found
2026-10-11)."""


def limit() -> float:
    """The bound in force. stdin alone decides, the same test as
    `setup.terminal` (not imported: this module imports `trust` and nothing
    else of Samt)."""
    return TERMINAL_TIMEOUT if sys.stdin.isatty() else TIMEOUT

MAX_LENGTH = 1024
"""The longest key accepted: well under Windows' cap on one credential."""

Place = Literal["keyring", "file"]
Choice = Literal["auto", "keyring", "file"]
CHOICES: tuple[Choice, ...] = ("auto", "keyring", "file")

STORES: tuple[tuple[str, str, str], ...] = (
    ("keyring.backends.Windows", "WinVaultKeyring", "Windows Credential Manager"),
    ("keyring.backends.macOS", "Keyring", "the macOS Keychain"),
    ("keyring.backends.SecretService", "Keyring", "the Secret Service"),
)
"""The closed list: module, class, and the name the screen uses. KWallet's
own D-Bus backend is not here: it needs `dbus-python`, which Samt does not
install, and KWallet serves the Secret Service API in current KDE."""

NO_DBUS = "no D-Bus session (a headless machine, SSH, WSL or a container)"
NOT_IN_TESTS = "the real credential store is never touched by a test"
BAD_VALUE = f"a key is one line of up to {MAX_LENGTH} characters with no space or control character in it"
BAD_NAME = "a key is stored under its provider's variable name, such as OPENROUTER_API_KEY"

ADVICE: dict[str, str] = {
    "the macOS Keychain": (
        "it may be asking for permission (it asks again after the Python running samt changes): "
        "run samt doctor at a terminal and choose Always Allow"
    ),
    "the Secret Service": (
        "its keyring is likely locked: unlock it (log in to the desktop, or open your keyring app), "
        "then run samt doctor"
    ),
    "Windows Credential Manager": (
        "run samt doctor again; samt setup --forget-key, then samt setup --store file, keeps the key "
        "in a file instead"
    ),
}
"""What to do when a store did not answer in time, per store."""

ELSEWHERE = (
    "run samt doctor where the store answers, or samt setup --forget-key, then samt setup --store file, "
    "to keep the key in a file instead"
)
AGAIN = "samt setup at a terminal stores it again"
RECORD_ADVICE = "samt setup --forget-key clears it; samt setup at a terminal stores a key again"

_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


class KeystoreError(Exception):
    """A key could not be stored where it was asked to go; nothing was stored."""


class Unanswered(Exception):
    """The store is not there: no session bus, no backend, a test. The message is why."""


@dataclass(frozen=True)
class Held:
    """Where the record says a key is: the place and, for the store, its
    name; for the file, its path."""

    place: Place
    where: str

    @property
    def label(self) -> str:
        """Where the key is, in a screen's words: `in Windows Credential
        Manager`, or `in a private file with samt's settings` -- the file's
        path is `samt setup --show`'s to say."""
        return f"in {self.where}" if self.place == "keyring" else "in a private file with samt's settings"


@dataclass(frozen=True)
class Found:
    """What a read found: the value (never in words), the recorded place,
    and -- when the place gave nothing -- why, and what to do."""

    value: str | None = field(repr=False)
    place: Place | None
    where: str
    problem: str | None
    advice: str = ""


@dataclass(frozen=True)
class Written:
    """Where a key went, and -- when `auto` fell back to the file -- why the
    store was not used."""

    place: Place
    where: str
    fell_back: str | None


@dataclass(frozen=True)
class Forgotten:
    """`(variable, where)` for every key removed, and what could not be."""

    removed: tuple[tuple[str, str], ...]
    problems: tuple[str, ...]


# --- the store, bounded --------------------------------------------------------------------

_ALLOW_REAL = False
"""Set only by the tests marked `realstore`: under pytest the real factory
refuses otherwise, so a module a boundary test evicted and re-imported --
carrying the real factory, unpatched -- still never reaches this machine's
store."""


def platform_store() -> str:
    """The store this OS would use, by name: what a timeout is said in
    before the backend answers."""
    if sys.platform == "win32":
        return STORES[0][2]
    if sys.platform == "darwin":
        return STORES[1][2]
    return STORES[2][2]


def _real_backend() -> tuple[Any, str]:
    """The first backend of `STORES` whose `priority` does not raise, and
    its name; `Unanswered` with why when none does. Called inside the bound."""
    if "pytest" in sys.modules and not _ALLOW_REAL:
        raise Unanswered(NOT_IN_TESTS)
    if sys.platform.startswith("linux") and not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise Unanswered(NO_DBUS)
    reasons: dict[str, str] = {}
    for module, name, label in STORES:
        try:
            backend_class = getattr(importlib.import_module(module), name)
            backend_class.priority  # a class property: raises where the backend cannot work
        except Exception as exc:  # noqa: BLE001 -- any failure means "not this one"
            reasons[label] = f"{type(exc).__name__}: {exc}"
            continue
        return backend_class(), label
    mine = platform_store()
    raise Unanswered(f"{mine} is not available here ({reasons.get(mine, 'no backend for this system')})")


backend: Callable[[], tuple[Any, str]] = _real_backend
"""The seam, as `trust.config_dir` is the trust file's: every test stands
an in-memory store here (`tests/conftest.py`)."""


class _Failed(Exception):
    """A bounded call that did not come back with an answer."""

    def __init__(self, kind: Literal["unavailable", "timeout", "refused"], label: str, detail: str = "") -> None:
        super().__init__(kind)
        self.kind = kind
        self.label = label
        self.detail = detail

    def words(self, act: str) -> str:
        """`no D-Bus session ...`, `the Secret Service did not answer within
        3 seconds`, `the macOS Keychain refused the write (KeyringLocked: ...)`.
        A timeout's `detail` is the seconds it was given."""
        if self.kind == "unavailable":
            return self.detail
        if self.kind == "timeout":
            return f"{self.label} did not answer within {self.detail} seconds"
        return f"{self.label} refused the {act} ({self.detail})"


def _bounded(work: Callable[[Any], Any], *, value: str | None = None) -> tuple[Any, str]:
    """`work(store)` on the store, in a daemon thread waited for `limit()`
    seconds: its answer and the store's name, else `_Failed`. A thread that
    does not come back is left to the dialog it waits on; the process does
    not wait for it on exit. `value`, when given, is scrubbed from any
    error message."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            store, label = backend()
            box["label"] = label
            box["value"] = work(store)
        except BaseException as exc:  # noqa: BLE001 -- carried back to the caller's thread
            box["error"] = exc

    thread = threading.Thread(target=run, name="samt-keystore", daemon=True)
    seconds = limit()
    thread.start()
    thread.join(seconds)
    label = box.get("label") or platform_store()
    if thread.is_alive():
        raise _Failed("timeout", label, f"{seconds:g}")
    error = box.get("error")
    if isinstance(error, Unanswered):
        raise _Failed("unavailable", label, str(error))
    if error is not None:
        message = str(error)
        if value:
            message = message.replace(value, "<the key>")
        detail = type(error).__name__ + (f": {message[:200]}" if message else "")
        raise _Failed("refused", label, detail)
    return box.get("value"), label


def available() -> tuple[str | None, str]:
    """The store's name, or None and why it is not there."""
    try:
        _, label = _bounded(lambda store: None)
    except _Failed as failed:
        return None, failed.words("check")
    return label, ""


def _store_get(name: str) -> tuple[str | None, str]:
    return _bounded(lambda store: store.get_password(SERVICE, name))


def _store_set(name: str, value: str) -> str:
    def work(store: Any) -> bool:
        store.set_password(SERVICE, name, value)
        return store.get_password(SERVICE, name) == value

    kept, label = _bounded(work, value=value)
    if not kept:
        raise _Failed("refused", label, "it did not keep what was written")
    return label


def _store_delete(name: str) -> tuple[bool, str]:
    def work(store: Any) -> bool:
        from keyring.errors import PasswordDeleteError

        try:
            store.delete_password(SERVICE, name)
        except PasswordDeleteError:
            return False
        return True

    return _bounded(work)


# --- the folder and its files ----------------------------------------------------------------


def folder() -> Path:
    """`<config>/samt/keys`: beside trust.json, the platform's user config
    directory (`trust.platform_dir`, platformdirs' answer on each OS)."""
    return trust.config_dir() / DIRECTORY


def file_of(name: str) -> Path:
    return folder() / name


def _private(path: Path, *, directory: bool) -> None:
    """Refuse a folder or file another user could read, another user owns,
    or that is a link. POSIX only: on Windows the profile's access list is
    what protects it, and the mode bits say nothing about that."""
    if os.name != "posix":
        return
    found = os.lstat(path)
    what = "folder" if directory else "file"
    if stat.S_ISLNK(found.st_mode):
        raise KeystoreError(f"{path} is a link; samt keeps a key only in a real {what}")
    if found.st_uid != os.getuid():  # type: ignore[attr-defined]  # POSIX only, above
        raise KeystoreError(f"{path} belongs to another user; samt keeps a key only in a {what} of yours")
    mode = stat.S_IMODE(found.st_mode)
    if mode & 0o077:
        raise KeystoreError(
            f"{path} is open to other users (mode {mode:o}); chmod {'700' if directory else '600'} {path}"
        )


def _made_folder() -> Path:
    """The folder, made with mode 0700 when it is not there, and refused
    when it is not private."""
    where = folder()
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.mkdir(where, 0o700)
        except FileExistsError:
            pass
        _private(where, directory=True)
    except OSError as exc:
        raise KeystoreError(f"{where} could not be made: {exc.strerror or type(exc).__name__}") from None
    return where


_FLAGS = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)


def _write_private(path: Path, data: bytes) -> None:
    """`data` to `path` whole or not at all, the file created private:
    mode 0600 at `os.open` under a temporary name, then replaced into place."""
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _FLAGS, 0o600)
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        replace_file(temp, path)
    except OSError as exc:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise KeystoreError(f"{path} could not be written: {exc.strerror or type(exc).__name__}") from None


def _read_private(path: Path) -> bytes:
    _private(folder(), directory=True)
    _private(path, directory=False)
    handle = os.open(path, os.O_RDONLY | _FLAGS)
    with os.fdopen(handle, "rb") as stream:
        return stream.read()


# --- the record ------------------------------------------------------------------------------


def _index() -> tuple[dict[str, Held], str | None]:
    """The record, and a note when one is there and cannot be read. Never raises."""
    where = folder() / INDEX
    try:
        raw = where.read_bytes()
    except FileNotFoundError:
        return {}, None
    except OSError as exc:
        return {}, f"the record of stored keys, {where}, could not be read ({exc.strerror or type(exc).__name__})"
    try:
        document = json.loads(raw)
        entries = document["keys"]
        held: dict[str, Held] = {}
        for name, entry in entries.items():
            place = entry["place"]
            if not _NAME.match(name) or place not in ("keyring", "file"):
                continue
            held[name] = Held(place, str(file_of(name)) if place == "file" else str(entry["store"]))
        return held, None
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}, f"the record of stored keys, {where}, could not be read (not a record samt wrote)"


def _write_index(held: dict[str, Held]) -> None:
    where = folder() / INDEX
    if not held:
        try:
            where.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise KeystoreError(f"{where} could not be removed: {exc.strerror or type(exc).__name__}") from None
        return
    entries = {
        name: ({"place": "file"} if each.place == "file" else {"place": "keyring", "store": each.where})
        for name, each in sorted(held.items())
    }
    payload = json.dumps({"keys_version": INDEX_VERSION, "keys": entries}, indent=2, sort_keys=True).encode("utf-8")
    _write_private(where, payload + b"\n")


def _record(name: str, place: Place, label: str) -> None:
    held, _ = _index()
    held[name] = Held(place, str(file_of(name)) if place == "file" else label)
    _write_index(held)


def held() -> dict[str, Held]:
    """Variable -> where its key is, from the record alone: the store is
    not touched. What the doctor, the provider rule and setup ask first."""
    return _index()[0]


# --- the four calls -----------------------------------------------------------------------------


def read(name: str) -> Found:
    """The key stored for `name`, from the place the record names and only
    there. Nothing recorded: no value, no problem, and the store is not
    asked. A place that gives nothing: the problem, and what to do."""
    record, note = _index()
    if note is not None:
        return Found(None, None, "", note, RECORD_ADVICE)
    entry = record.get(name)
    if entry is None:
        return Found(None, None, "", None)
    if entry.place == "file":
        path = file_of(name)
        try:
            value = _read_private(path).decode("utf-8")
        except FileNotFoundError:
            return Found(None, "file", entry.where, f"the key was kept in {path}, which is gone", AGAIN)
        except KeystoreError as exc:
            return Found(None, "file", entry.where, str(exc), AGAIN)
        except (OSError, UnicodeDecodeError) as exc:
            return Found(None, "file", entry.where, f"{path} could not be read ({type(exc).__name__})", AGAIN)
        return Found(value or None, "file", entry.where, None if value else f"{path} is empty", "" if value else AGAIN)
    try:
        value, _ = _store_get(name)
    except _Failed as failed:
        label = entry.where
        if failed.kind == "timeout":
            return Found(None, "keyring", label, f"{label} did not answer within {failed.detail} seconds", ADVICE.get(label, ELSEWHERE))
        if failed.kind == "unavailable":
            return Found(None, "keyring", label, f"{label} did not answer: {failed.detail}", ELSEWHERE)
        return Found(None, "keyring", label, f"{label} refused the read ({failed.detail})", ADVICE.get(label, ELSEWHERE))
    if not value:
        return Found(None, "keyring", entry.where, f"{entry.where} no longer holds it", AGAIN)
    return Found(value, "keyring", entry.where, None)


def write(name: str, value: str, *, store: Choice = "auto") -> Written:
    """Keep `value` for `name`: in the OS store (`keyring`), in the private
    file (`file`), or the store and the file when the store does not answer
    or refuses (`auto`, said in `fell_back`). `keyring` fails loudly
    instead. The record is written last; the place the key leaves is
    emptied, the store's entry as far as it answers."""
    if not _NAME.match(name) or name in (INDEX,):
        raise KeystoreError(BAD_NAME)
    if not value or len(value) > MAX_LENGTH or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise KeystoreError(BAD_VALUE)
    if store not in CHOICES:
        raise KeystoreError(f"--store is one of {', '.join(CHOICES)}")
    _made_folder()
    before = held().get(name)
    fell_back: str | None = None
    if store in ("auto", "keyring"):
        try:
            label = _store_set(name, value)
        except _Failed as failed:
            why = failed.words("write")
            if store == "keyring":
                raise KeystoreError(
                    f"--store keyring: {why}; nothing stored -- --store file keeps it in {file_of(name)}, "
                    f"or set {name}"
                ) from None
            fell_back = why
        else:
            _record(name, "keyring", label)
            if before is not None and before.place == "file":
                _remove_file(name)
            return Written("keyring", label, None)
    path = file_of(name)
    _write_private(path, value.encode("utf-8"))
    _record(name, "file", "")
    if before is not None and before.place == "keyring":
        try:
            _store_delete(name)
        except _Failed:
            pass  # not read again: the record says the file
    return Written("file", str(path), fell_back)


def _remove_file(name: str) -> bool:
    try:
        os.unlink(file_of(name))
    except FileNotFoundError:
        return False
    return True


def digest(name: str, value: str, *, create: bool = False) -> str | None:
    """HMAC-SHA256 of `name` and `value`, keyed by `binding.key`, as hex:
    what `samt setup` seals beside the destination and what a call's key is
    held against. `create` makes the binding key when there is none (setup,
    at a terminal); a check never does, and with none -- or one that cannot
    be read safely -- there is no digest, which matches nothing: a mismatch
    only lowers."""
    where = folder() / BINDING
    try:
        secret = _read_private(where)
    except FileNotFoundError:
        if not create:
            return None
        _made_folder()
        _write_private(where, secrets.token_bytes(32))
        secret = _read_private(where)
    except (KeystoreError, OSError):
        if create:
            raise KeystoreError(f"{where} could not be read safely; samt setup binds no key without it") from None
        return None
    if len(secret) != 32:
        return None
    return hmac.new(secret, f"{name}\0{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def forget(names: Sequence[str]) -> Forgotten:
    """Remove every key stored for `names`: each from the place the record
    names, then -- for an entry the record no longer names -- from the store
    as far as it answers, stopping at the first time it does not. A key that
    could not be removed stays recorded and is said."""
    record, _ = _index()
    removed: list[tuple[str, str]] = []
    problems: list[str] = []
    swept_from_store: set[str] = set()
    store_dead = False
    for name in names:
        entry = record.get(name)
        if entry is None:
            continue
        if entry.place == "file":
            _remove_file(name)
            removed.append((name, entry.where))
            del record[name]
            continue
        try:
            _store_delete(name)
        except _Failed as failed:
            problems.append(f"{name} could not be removed from {entry.where}: {failed.words('removal')}")
            store_dead = True
            continue
        swept_from_store.add(name)
        removed.append((name, entry.where))
        del record[name]
    for name in names:
        if store_dead:
            break
        if name in swept_from_store or (name in record and record[name].place == "keyring"):
            continue
        try:
            gone, label = _store_delete(name)
        except _Failed:
            store_dead = True
            break
        if gone:
            removed.append((name, label))
    try:
        _write_index(record)
    except KeystoreError as exc:
        problems.append(str(exc))
    return Forgotten(tuple(removed), tuple(problems))
