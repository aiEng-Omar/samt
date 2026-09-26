"""The consent file: what the user allowed Samt to do in a project, kept outside it.

Every "may Samt spend money, run code or act on its own" answer used to be a
typed flag on one command. `samt setup` records the answers once per project
and every command reads them here. Three rules, in code rather than in a
prompt (CLAUDE.md, "The consent boundary"):

**Outside the repo, keyed by the project's path.** The file lives in the
user's config directory — `%LOCALAPPDATA%\\samt\\trust.json` on Windows,
`~/Library/Application Support/samt/trust.json` on macOS,
`${XDG_CONFIG_HOME:-~/.config}/samt/trust.json` elsewhere — never in the
project. A cloned repository therefore cannot enable anything for itself, and a
folder Samt has not been told about (new, moved or renamed) is Manual: the safe
direction, and `samt setup` is one command. Local, not roaming, because the keys
are this machine's paths. No Samt variable moves the file; tests redirect
`config_dir` instead.

**Manual is the default and every answer can only add a yes.** `DEFAULT` is
Manual with nothing allowed; `load` returns it whenever there is no entry, no
file, or a file that cannot be read (with a note, so the user learns why
everything is Manual). A typed `--run-tests` still does what it always did.

**Automatic cannot exist without a spend limit, and pause always wins.**
`Consent` refuses to construct an Automatic entry with no limit — the shape is
the rule. `paused` on a project, or `paused_all` on the file, is folded into
what `load` returns, and it is read fresh before every automatic action, so
`samt pause` typed in another terminal lands on the next event.

No LLM anywhere in this module, and nothing of Samt imported: it reads and
writes one small JSON file.
"""

import json
import os
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

APP = "samt"
FILE = "trust.json"
TRUST_VERSION = 1

Mode = Literal["manual", "balanced", "automatic"]
MODES: tuple[Mode, ...] = ("manual", "balanced", "automatic")

MODE_MEANING: dict[Mode, str] = {
    "manual": "you run every check yourself; only the built-in protections are on",
    "balanced": "free checks run on their own (on save, on commit); running your tests or spending money waits for you",
    "automatic": "everything runs on its own, within a daily spend limit you set",
}

NO_LIMIT = "Automatic mode needs a daily spend limit in USD; none was given"


class TrustError(Exception):
    """The trust file cannot be written, or would clobber one that cannot be read."""


class Consent(BaseModel):
    """One project's answers. Frozen: a change is a new `Consent` saved over the old."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Mode = "manual"
    run_tests: bool = False
    """A standing yes to `--run-tests`. Never a no: the typed flag still wins."""

    hooks: bool = False
    """Whether `samt setup` installed the two hooks (and keeps them installed)."""

    daily_limit_usd: float | None = Field(default=None, gt=0)
    """Required for Automatic; the ceiling on what automatic work may spend per local day."""

    paused: bool = False
    """`samt pause`: nothing automatic until `samt resume`."""

    set_at: str | None = None
    """UTC instant of the `samt setup` that wrote this; None for a folder never set up."""

    @model_validator(mode="after")
    def _automatic_needs_a_limit(self) -> "Consent":
        if self.mode == "automatic" and self.daily_limit_usd is None:
            raise ValueError(NO_LIMIT)
        return self

    @property
    def set_up(self) -> bool:
        return self.set_at is not None


class Trust(BaseModel):
    """The whole file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trust_version: int = TRUST_VERSION
    paused_all: bool = False
    projects: dict[str, Consent] = {}


DEFAULT = Consent()
"""A folder Samt has not been told about: Manual, nothing allowed."""


# --- where ----------------------------------------------------------------------


def config_dir() -> Path:
    """Samt's directory under the platform's user config location. The one seam
    tests redirect, so the suite never reads or writes the real file."""
    return platform_dir(sys.platform, os.environ, Path.home())


def platform_dir(platform: str, environ: Mapping[str, str], home: Path) -> Path:
    """The OS rule, pure: Windows `%LOCALAPPDATA%` (local, not roaming — the
    keys are this machine's paths), macOS Application Support, XDG elsewhere."""
    if platform == "win32":
        base = environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
    elif platform == "darwin":
        base = str(home / "Library" / "Application Support")
    else:
        base = environ.get("XDG_CONFIG_HOME") or str(home / ".config")
    return Path(base) / APP


def path() -> Path:
    return config_dir() / FILE


def key(root: Path) -> str:
    """The entry's key: the project's real path, case-folded where the file
    system is. A moved or renamed folder has a new key and no entry."""
    return os.path.normcase(os.path.realpath(Path(root)))


# --- reading ----------------------------------------------------------------------


def read() -> tuple[Trust, str | None]:
    """The file, or an empty `Trust` — with a note when a file exists but cannot
    be read, because then every project is Manual and the user should know why.
    Never raises."""
    where = path()
    try:
        raw = where.read_bytes()
    except FileNotFoundError:
        return Trust(), None
    except OSError as exc:
        return Trust(), f"{where} could not be read ({exc}); every project is Manual until it is fixed"
    try:
        return Trust.model_validate_json(raw), None
    except ValidationError as exc:  # invalid JSON included: pydantic reports both this way
        first = exc.errors()[0]
        return Trust(), f"{where} is not a trust file ({first['msg']}); every project is Manual until it is fixed"


def load(root: Path = Path(".")) -> tuple[Consent, str | None]:
    """`root`'s consent as it stands, pause folded in, and the file's note if any.

    `DEFAULT` for a folder with no entry. `paused_all` makes every project's
    answer read as paused, so one flag stops everything.
    """
    trust, note = read()
    consent = trust.projects.get(key(root), DEFAULT)
    if trust.paused_all and not consent.paused:
        consent = consent.model_copy(update={"paused": True})
    return consent, note


def paused_all() -> bool:
    return read()[0].paused_all


# --- writing ----------------------------------------------------------------------


def save(root: Path, consent: Consent, *, now: datetime | None = None) -> Path:
    """Record `consent` for `root` and return the file's path.

    The file is rewritten whole, temp-then-`os.replace`, with every other
    project's entry kept. A file that exists but cannot be read is never
    overwritten: `TrustError` names it and the user fixes or deletes it.
    """
    trust, note = read()
    if note is not None:
        raise TrustError(note.split("; every project")[0] + "; fix or delete it before running samt setup")
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = consent.model_copy(update={"set_at": stamp})
    projects = {**trust.projects, key(root): entry}
    _write(trust.model_copy(update={"projects": projects}))
    return path()


def pause(root: Path | None = None, *, everything: bool = False) -> None:
    """Stop everything automatic: for `root`, or for every project with
    `everything`. A folder with no entry gets a Manual one, paused, so the
    answer is the same wherever it is asked."""
    _set_paused(root, everything, True)


def resume(root: Path | None = None, *, everything: bool = False) -> None:
    """Undo `pause`. `everything` clears the file-wide flag and every project's."""
    _set_paused(root, everything, False)


def _set_paused(root: Path | None, everything: bool, value: bool) -> None:
    trust, note = read()
    if note is not None:
        raise TrustError(note.split("; every project")[0] + "; fix or delete it before pausing or resuming")
    if everything:
        projects = {name: entry.model_copy(update={"paused": value}) for name, entry in trust.projects.items()}
        _write(trust.model_copy(update={"paused_all": value, "projects": projects}))
        return
    if root is None:
        raise TrustError("pause and resume need a project, or --all")
    entry = trust.projects.get(key(root), DEFAULT).model_copy(update={"paused": value})
    _write(trust.model_copy(update={"projects": {**trust.projects, key(root): entry}}))


def _write(trust: Trust) -> None:
    where = path()
    payload = json.dumps(trust.model_dump(), indent=2, sort_keys=True).encode("utf-8") + b"\n"
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        temp = where.with_name(f"{where.name}.{os.getpid()}.tmp")
        temp.write_bytes(payload)
        os.replace(temp, where)
    except OSError as exc:
        raise TrustError(f"{where} could not be written: {exc}") from None
