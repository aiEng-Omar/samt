"""The three read-only tools an investigation may use, and nothing else.

`samt . --deep` lets one agent read the project before it proposes claims
(`deep.py`). What it may read is decided here, by code, and not by a sentence
in a prompt: agents handed tools under evaluation have left the task and gone
for the answer key, so the tools are built so that there is no key to reach.

- `list_dir` -- the names directly under a directory;
- `read_file` -- a window of a file's lines;
- `search` -- the lines holding a literal string.

Confinement is by construction. The universe is the walk's own listing
(`Snapshot.files`, held by a `Shelf`): a path the model writes is *looked up*
there, and what gets opened is the listed entry -- never the model's string
joined onto the root. So there is nothing to escape with: `..`, an absolute
path, a drive, a stream, a device name are simply not in the listing, and
neither is anything under `snapshot.SKIP_DIRS` -- `.git`, and `.samt`, where
past verdicts live. On top of the lookup, every open is vetted (`_vet`): a
regular file by `lstat` with one name, the handle opened is that same file,
the resolved path is the listed one (no link anywhere on the way) and is not
under `trust.config_dir()` -- the sealed directory, the trust file and the
ledger stay unreadable even when the root contains them. A closed list of
names that hold credentials is withheld (`WITHHELD`), and so are the two input
files: the goal is already on the wire, and the state file is testimony.

Every refusal has a fixed reason and serves no file text. A search goes
through the same vetting file by file, and a file it may not read is neither
shown nor counted -- a count would be a probe.

What a tool returns is text for the model plus two things for code: its size
in bytes, for the budget, and `shown` -- the whole lines it showed, per file,
that may ground a `contains` claim as a *quote*
(docs/boundaries/investigation.md). Every file line goes back behind a gutter
code writes, so a file cannot forge a header.

This module spawns nothing, opens no socket and writes nothing; it imports no
LLM, not the proposer, the verifier, the ledger, the vault or the history. A
test pins both.
"""

import hashlib
import os
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from samt import trust
from samt.loader import FINAL_RESULT, PROJECT_STATE, casefolds
from samt.models import Snapshot
from samt.snapshot import skipped

READ_LINES = 200
"""Lines one `read_file` returns at most."""

READ_BYTES = 8_000
"""Bytes of text one tool call returns at most, whatever the budget has left."""

MIN_ROOM = 256
"""The least room a tool call is worth making in: enough for any refusal and
any header. A caller with less left has reached its limit; with this much or
more, no result is ever larger than the room it was given -- headers and
trailers included -- so a budget of bytes is a ceiling and not an estimate."""

LINE_CHARS = 400
"""A longer line is shown cut, and a cut line is never a quote."""

SEARCH_HITS = 30
"""Lines one `search` returns at most."""

LIST_ENTRIES = 200
"""Names one `list_dir` returns at most."""

MAX_FILE_BYTES = 1_000_000
"""A larger file is not read: generated or vendored, and not worth the wire."""

SCAN_BYTES = 16_000_000
"""What one `search` reads at most before it stops and says so."""

MIN_QUOTE = 12
"""A shown line shorter than this, stripped, is not a quote: `pass`, `}` and
`return x` are in every file."""

MIN_PATTERN, MAX_PATTERN = 3, 200
"""The length a search's literal must have."""

TARGET_CHARS = 120
"""How much of a model-written string is kept for the ledger."""

WITHHELD = (
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".htpasswd",
    "*.tfstate",
    "*.tfstate.*",
    "credentials",
    "credentials.json",
    "credentials.yml",
    "credentials.yaml",
    "credentials.toml",
    "credentials.ini",
    "credentials.yml.enc",
    "*-credentials.json",
    "*_credentials.json",
    "service-account*.json",
    "serviceaccount*.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "secrets.toml",
    "secrets.ini",
    "*.secret",
    "*.secrets",
    ".git-credentials",
    "*.tfvars",
    "*.tfvars.json",
    "kubeconfig",
    "*.kubeconfig",
    "*.p8",
    "*.ppk",
    "*.keytab",
    "*.ovpn",
    ".pgpass",
    ".my.cnf",
    ".s3cfg",
    ".boto",
    ".dockercfg",
    ".vault-token",
)
"""File names, matched whole and without regard to case, that are never read:
where credentials are kept by convention. A closed list, extended on purpose:
on 2026-11-26 (M3 of the security review of 2026-11-25) with `.envrc`,
`*.env`, `.git-credentials`, Terraform's variables, `kubeconfig`,
service-account keys and the other names tools keep a token under. With git
present a file git ignores is never read either (`Shelf.ignored`).
It is names, not contents -- a secret written into source code is read like
any line, and the line before the first call says so."""

COMMENTS: dict[str, tuple[str, ...]] = {
    ".py": ("#",),
    ".js": ("//", "/*", "* ", "*/"),
    ".jsx": ("//", "/*", "* ", "*/"),
    ".mjs": ("//", "/*", "* ", "*/"),
    ".cjs": ("//", "/*", "* ", "*/"),
    ".ts": ("//", "/*", "* ", "*/"),
    ".tsx": ("//", "/*", "* ", "*/"),
    ".mts": ("//", "/*", "* ", "*/"),
    ".cts": ("//", "/*", "* ", "*/"),
    ".go": ("//", "/*", "* ", "*/"),
    ".rs": ("//", "/*", "* ", "*/"),
    ".java": ("//", "/*", "* ", "*/"),
    ".cs": ("//", "/*", "* ", "*/"),
    ".kt": ("//", "/*", "* ", "*/"),
    ".kts": ("//", "/*", "* ", "*/"),
    ".swift": ("//", "/*", "* ", "*/"),
    ".php": ("//", "#", "/*", "* ", "*/"),
    ".rb": ("#", "=begin", "=end"),
}
"""How a comment-only line starts, by extension, for every language the
outline covers. Such a line is shown and is not a quote: a comment is the
cheapest line to plant for an investigator to find. A test pins the keys
against `languages`. In a file no outline covers (markdown, a config) every
line is the file's own content."""

OUTSIDE = "outside the project: a path is relative to the project root, with no `..`"
UNLISTED = "not in the listing of the project's files"
A_DIRECTORY = "a directory: list it, or read a file inside it"
CREDENTIALS = "withheld: a file that holds credentials is never read"
IGNORED = "withheld: git ignores this file, so it is never read"
UNASKED = "withheld: git could not say which files it ignores here, so no file is read"
NEVER_SENT = ".env files, files named as keys or credentials, and files git ignores are never sent"
"""What every screen before a run that sends file text says is held back:
true to `WITHHELD` and `Shelf.ignored`, the one sentence for all of them."""
AN_INPUT = "withheld: the goal and the state file are already in front of you"
SAMT_OWN = "withheld: Samt's own files are never read"
LINKED = "not read: it is a link, or not a regular file"
NOT_TEXT = "not read: it is not UTF-8 text"
TOO_LARGE = f"not read: it is over {MAX_FILE_BYTES} bytes"
UNREADABLE = "could not be read"
BAD_PATTERN = f"a search needs {MIN_PATTERN} to {MAX_PATTERN} characters on one line"
NO_ROOM = "not run: the investigation's limit on text returned is reached"


@dataclass(frozen=True)
class Shelf:
    """What an investigation may reach: the project root and the walk's
    listing of it. Built once per run by `shelf`, from the snapshot the run
    already took -- the tools walk nothing themselves."""

    root: Path
    files: tuple[str, ...]
    """Every listed file, in the walk's order, forward slashes."""

    directories: frozenset[str]
    """Every directory the listing implies or names."""

    casefold: bool = False
    """Whether the disk under `root` folds case (`loader.casefolds`): then
    a lookup folds it too, and only then."""

    ignored: frozenset[str] | None = None
    """The listed files git ignores, as the snapshot was told by
    `cli.with_ignores` (`Snapshot.ignored`): never served. None when git was
    never asked, or could not answer -- then, inside a git work tree
    (`in_git`), no file is served at all, so a run that forgot to ask
    withholds rather than sends (M3 of the security review of 2026-11-25)."""

    in_git: bool = False
    """Whether `root` is inside a git work tree (`in_git_tree`)."""

    _known: frozenset[str] = field(default=frozenset(), repr=False)
    _folded: Mapping[str, str] = field(default_factory=dict, repr=False)
    _folded_directories: Mapping[str, str] = field(default_factory=dict, repr=False)

    def has(self, path: str) -> bool:
        return self.listed(path) is not None

    def listed(self, path: str) -> str | None:
        """The listed spelling of `path`, or None when the walk listed no such
        file. Exact first; where the disk folds case, the listed file the
        spelling reaches by `str.lower` (the rule `models.same_tail` folds
        by), so a model's `src/Auth.py` opens the listed `src/auth.py` and
        is served, recorded and quoted under that spelling. Never a path
        joined onto the root: the listing stays the universe."""
        if path in self._known:
            return path
        return self._folded.get(path.lower()) if self.casefold else None

    def directory(self, path: str) -> str | None:
        """The listed spelling of a directory, by the same rule."""
        if path in self.directories:
            return path
        return self._folded_directories.get(path.lower()) if self.casefold else None


def shelf(root: Path, snapshot: Snapshot) -> Shelf:
    """The universe of one investigation: the files the snapshot listed.

    A listed path with a skipped directory anywhere in it is left out -- the
    walk never produces one, and this is the second lock on that door."""
    files = tuple(
        path
        for path in (entry.path.replace("\\", "/") for entry in snapshot.files)
        if not any(skipped(part) for part in path.split("/")[:-1])
    )
    directories = {directory.replace("\\", "/") for directory in snapshot.directories}
    for path in files:
        parts = path.split("/")
        for index in range(1, len(parts)):
            directories.add("/".join(parts[:index]))
    casefold = casefolds(Path(root))
    return Shelf(
        root=Path(root),
        files=files,
        directories=frozenset(directories),
        casefold=casefold,
        ignored=snapshot.ignored,
        in_git=in_git_tree(Path(root)),
        _known=frozenset(files),
        _folded={path.lower(): path for path in files} if casefold else {},
        _folded_directories={name.lower(): name for name in directories} if casefold else {},
    )


@dataclass(frozen=True)
class Result:
    """What one tool call came to.

    `text` goes back to the model. `size` is its length in bytes, counted
    against the budget. `refused` is the fixed reason nothing was served, or
    None. `target` is what the call was about, for the ledger and the line
    the user sees: the listed path, or the model's own string made safe to
    store. `shown` is the whole lines this result showed, per file, that may
    be quoted as `contains` evidence."""

    tool: str
    target: str
    text: str
    refused: str | None = None
    shown: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.text.encode("utf-8"))


def neutral(text: object) -> str:
    """A model-written string made safe to store and print: printable ASCII,
    one line, capped. The ledger sits outside the project and is rendered to
    a terminal; nothing a model wrote goes there raw."""
    plain = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(text))
    return plain if len(plain) <= TARGET_CHARS else plain[: TARGET_CHARS - 3] + "..."


def quotable(path: str, line: str) -> str | None:
    """The line as a quote -- stripped -- or None when it may not be one:
    too short to mean anything, cut for length, or nothing but a comment in a
    language the outline covers."""
    text = line.strip()
    if len(text) < MIN_QUOTE or len(line) > LINE_CHARS:
        return None
    name = path.rsplit("/", 1)[-1]
    extension = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if text.startswith(COMMENTS.get(extension, ())):
        return None
    return text


# --- the three tools ---------------------------------------------------------------


def list_dir(shelf: Shelf, path: str, *, room: int = READ_BYTES) -> Result:
    """The names directly under `path`, from the listing alone: directories
    first, each with a trailing slash, in at most `room` bytes. No disk is
    touched."""
    target = neutral(path)
    where, why = _lexical(path)
    if why:
        return _refusal("list_dir", target, why)
    if where:
        listed = shelf.directory(where)
        if listed is None:
            why = "a file: read it instead" if shelf.has(where) else UNLISTED
            return _refusal("list_dir", target, why)
        where = listed
    prefix = f"{where}/" if where else ""
    directories = sorted(
        d[len(prefix) :] for d in shelf.directories if d.startswith(prefix) and "/" not in d[len(prefix) :]
    )
    files = sorted(f[len(prefix) :] for f in shelf.files if f.startswith(prefix) and "/" not in f[len(prefix) :])
    names = [f"{name}/" for name in directories if name] + files
    header = f"# list {where or '.'}: {_count(len(directories), 'directory', 'directories')}, {_count(len(files), 'file')}"
    limit = min(room, READ_BYTES) - _size(header) - _size(f"# {len(names)} more not shown")
    if limit < 0:
        return _refusal("list_dir", where or ".", NO_ROOM)
    shown: list[str] = []
    used = 0
    for name in names[:LIST_ENTRIES]:
        if used + _size(name) > limit:
            break
        shown.append(name)
        used += _size(name)
    trailer = [f"# {len(names) - len(shown)} more not shown"] if len(shown) < len(names) else []
    return Result(tool="list_dir", target=where or ".", text="\n".join([header, *shown, *trailer]) + "\n")


def read_file(shelf: Shelf, path: str, start: int = 1, *, room: int = READ_BYTES) -> Result:
    """Up to `READ_LINES` lines of `path` from line `start`, each behind a
    numbered gutter, in at most `room` bytes."""
    target = neutral(path)
    where, why = _lexical(path)
    listed = shelf.listed(where) if not why else None
    if not why and listed is None:
        why = A_DIRECTORY if not where or shelf.directory(where) is not None else UNLISTED
    if why or listed is None:
        return _refusal("read_file", target, why or UNLISTED)
    where = listed
    text, why = _text(shelf, where)
    if text is None:
        return _refusal("read_file", where, why or UNREADABLE)
    lines = text.splitlines()
    first = max(1, start if isinstance(start, int) and not isinstance(start, bool) else 1)
    if first > len(lines):
        return Result(
            tool="read_file",
            target=where,
            text=f"# {where} has {_count(len(lines), 'line')}; nothing at line {first}\n",
        )
    # The header and the trailer are part of what is returned, so their
    # room is set aside first, at their longest.
    reserve = _size(f"# {where} lines {first}-{len(lines)} of {len(lines)}") + _size(
        f"# more: read_file from line {len(lines) + 1}"
    )
    limit = min(room, READ_BYTES) - reserve
    body: list[str] = []
    quotes: set[str] = set()
    used = 0
    last = first - 1
    for number in range(first, min(len(lines), first + READ_LINES - 1) + 1):
        line = lines[number - 1]
        rendered = gutter(str(number), line)
        cost = _size(rendered)
        if used + cost > limit:
            break
        body.append(rendered)
        used += cost
        last = number
        quote = quotable(where, line)
        if quote is not None:
            quotes.add(quote)
    if not body:
        return _refusal("read_file", where, NO_ROOM)
    header = f"# {where} lines {first}-{last} of {len(lines)}"
    trailer = [f"# more: read_file from line {last + 1}"] if last < len(lines) else []
    return Result(
        tool="read_file",
        target=where,
        text="\n".join([header, *body, *trailer]) + "\n",
        shown={where: frozenset(quotes)} if quotes else {},
    )


def search(
    shelf: Shelf,
    text: str,
    under: str = "",
    *,
    room: int = READ_BYTES,
    expired: Callable[[], bool] = lambda: False,
) -> Result:
    """The lines that hold `text` -- a literal, case and all -- in the listed
    files under `under` (a directory or one file; empty for the project).

    Not a regular expression: a model-written pattern is code with unbounded
    running time. Stops at `SEARCH_HITS` lines, at `SCAN_BYTES` read, at
    `room` bytes returned, or when `expired` says the time is up, and says
    which. A file that may not be read is neither shown nor counted."""
    target = neutral(text)
    if not isinstance(text, str) or not MIN_PATTERN <= len(text.strip()) <= MAX_PATTERN or "\n" in text or "\r" in text:
        return _refusal("search", target, BAD_PATTERN)
    where, why = _lexical(under)
    if not why and where:
        listed = shelf.directory(where) or shelf.listed(where)
        if listed is None:
            why = UNLISTED
        else:
            where = listed
    if why:
        return _refusal("search", f"{target} under {neutral(under)}", why)
    prefix = f"{where}/" if where else ""
    scope = f" under {where}" if where else ""
    reserve = _size(f"# search{scope}: {SEARCH_HITS} lines in {SEARCH_HITS} files") + _size(
        f"# stopped: {_LONGEST_STOP}; narrow the search for the rest"
    )
    limit = min(room, READ_BYTES) - reserve
    if limit < 0:
        return _refusal("search", f"{target} under {where}" if where else target, NO_ROOM)
    hits: list[str] = []
    shown: dict[str, set[str]] = {}
    matched: set[str] = set()
    used = scanned = 0
    stopped = None
    for path in shelf.files:
        if not (path == where or path.startswith(prefix)):
            continue
        if expired():
            stopped = "the investigation's time is up"
            break
        if scanned >= SCAN_BYTES:
            stopped = f"{SCAN_BYTES // 1_000_000} MB were read"
            break
        content, _ = _text(shelf, path)
        if content is None:
            continue
        scanned += len(content)
        for number, line in enumerate(content.splitlines(), start=1):
            if text not in line:
                continue
            rendered = gutter(f"{path}:{number}", line)
            cost = _size(rendered)
            if len(hits) >= SEARCH_HITS or used + cost > limit:
                stopped = f"{SEARCH_HITS} lines are shown" if len(hits) >= SEARCH_HITS else "the limit on text returned"
                break
            hits.append(rendered)
            used += cost
            matched.add(path)
            quote = quotable(path, line)
            if quote is not None:
                shown.setdefault(path, set()).add(quote)
        if stopped:
            break
    header = f"# search{scope}: {_count(len(hits), 'line')} in {_count(len(matched), 'file')}"
    trailer = [f"# stopped: {stopped}; narrow the search for the rest"] if stopped else []
    return Result(
        tool="search",
        target=f"{target} under {where}" if where else target,
        text="\n".join([header, *hits, *trailer]) + "\n",
        shown={path: frozenset(lines) for path, lines in shown.items()},
    )


# --- looking a path up, and opening what was found ---------------------------------


def _lexical(path: object) -> tuple[str, str | None]:
    """The model's string as a listing key -- forward slashes, no `./`, no
    trailing slash, `.` and empty for the root -- or why it cannot be one.
    Only words are judged here; whether the key names anything is the
    listing's to say."""
    if not isinstance(path, str) or any(ord(ch) < 32 for ch in path):
        return "", OUTSIDE
    text = path.strip().replace("\\", "/")
    if text.startswith("/") or (len(text) > 1 and text[1] == ":"):
        return "", OUTSIDE
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if ".." in parts:
        return "", OUTSIDE
    return "/".join(parts), None


def in_git_tree(root: Path) -> bool:
    """Is `root`, or a folder above it, a git work tree's top -- a `.git`
    directory or file there? Asked of the disk alone (`os.lstat`), no
    process: whether git must be asked what it ignores."""
    for folder in (root, *root.resolve().parents):
        try:
            os.lstat(folder / ".git")
        except OSError:
            continue
        return True
    return False


def withheld(path: str) -> str | None:
    """Why a listed file is never read, by its name alone, or None."""
    if path.lower() in (FINAL_RESULT.lower(), PROJECT_STATE.lower()):
        return AN_INPUT
    name = path.rsplit("/", 1)[-1].lower()
    if any(fnmatchcase(name, pattern) for pattern in WITHHELD):
        return CREDENTIALS
    return None


def _text(shelf: Shelf, listed: str) -> tuple[str | None, str | None]:
    """A listed file's text as the verifier would read it (`utf-8-sig`), or
    None and the fixed reason. Never raises."""
    data, why = served(shelf, listed)
    if data is None:
        return None, why
    return data.decode("utf-8-sig"), None


def served(shelf: Shelf, listed: str) -> tuple[bytes | None, str | None]:
    """The bytes of a listed file `read_file` would serve -- not withheld,
    vetted (`_vet`), UTF-8 text with no NUL -- or None and the fixed reason.
    What a baseline keeps of a file (`baseline.take`): the same files, the
    same refusals, so nothing `read_file` would withhold is ever copied out
    of the project. Never raises."""
    why = withheld(listed)
    if why:
        return None, why
    if shelf.ignored is None and shelf.in_git:
        return None, UNASKED
    if shelf.ignored and listed in shelf.ignored:
        return None, IGNORED
    data, why = _vet(shelf, listed)
    if data is None:
        return None, why
    if b"\x00" in data:
        return None, NOT_TEXT
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, NOT_TEXT
    return data, None


def digest(shelf: Shelf, listed: str) -> tuple[str, int] | None:
    """The sha256 and the size of a listed file, whatever its name, size or
    encoding -- vetted as `read_file` vets a file, and read in chunks that
    are hashed and never kept. None when the file may not be opened (a
    link, Samt's own directory, unreadable). A digest is not text: a
    withheld name or a file over `MAX_FILE_BYTES` is hashed, so a change
    to it can be said, and its bytes go nowhere. Never raises."""
    found = hashlib.sha256()
    size = 0

    def feed(chunk: bytes) -> None:
        nonlocal size
        found.update(chunk)
        size += len(chunk)

    data, _ = _vet(shelf, listed, whole=True, feed=feed)
    return None if data is None else (found.hexdigest(), size)


def _vet(
    shelf: Shelf, listed: str, *, whole: bool = False, feed: Callable[[bytes], None] | None = None
) -> tuple[bytes | None, str | None]:
    """The bytes of one listed file, or None and why not.

    The checks a lookup cannot make, because the disk may have changed since
    the walk: it is one regular file with one name (`lstat`: not a link, not
    a pipe, not hard-linked from elsewhere); its resolved path is the listed
    one, so no directory on the way is a link either; it is not under Samt's
    own config directory; and the handle that gets read is the file that was
    checked, read to a cap -- so nothing swapped in between is served.

    With `feed`, every chunk goes to it and none is kept (the bytes returned
    are empty), and `whole` reads past `MAX_FILE_BYTES`: `digest`'s way."""
    cap = None if whole else MAX_FILE_BYTES
    location = shelf.root / listed
    try:
        before = os.lstat(location)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink > 1:
            return None, LINKED
        base = shelf.root.resolve()
        resolved = location.resolve(strict=True)
        if resolved != base / listed:
            return None, LINKED
        config = trust.config_dir().resolve()
        if resolved == config or config in resolved.parents:
            return None, SAMT_OWN
        if cap is not None and before.st_size > cap:
            return None, TOO_LARGE
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(location, flags)
        try:
            after = os.fstat(descriptor)
            if not stat.S_ISREG(after.st_mode) or not os.path.samestat(before, after):
                return None, LINKED
            chunks: list[bytes] = []
            held = 0
            while cap is None or held <= cap:
                chunk = os.read(descriptor, 65_536 if cap is None else min(65_536, cap + 1 - held))
                if not chunk:
                    break
                if feed is None:
                    chunks.append(chunk)
                else:
                    feed(chunk)
                held += len(chunk)
        finally:
            os.close(descriptor)
    except (OSError, ValueError):
        return None, UNREADABLE
    if cap is not None and held > cap:
        return None, TOO_LARGE
    return b"".join(chunks), None


def _refusal(tool: str, target: str, why: str) -> Result:
    return Result(tool=tool, target=target, text=f"# refused: {why}\n", refused=why)


def gutter(label: str, line: str) -> str:
    """One file line as it is shown: behind a gutter code writes, cut at
    `LINE_CHARS` with the cut said."""
    if len(line) > LINE_CHARS:
        line = f"{line[:LINE_CHARS]} ...[{len(line) - LINE_CHARS} more characters]"
    return f"{label:>6}| {line}"


_LONGEST_STOP = "the investigation's time is up"
"""The longest thing a search says it stopped for; a test pins that it is."""


def _size(line: str) -> int:
    """What one line costs in a result: its bytes and its newline."""
    return len(line.encode("utf-8")) + 1


def _count(number: int, singular: str, plural: str | None = None) -> str:
    return f"{number} {singular if number == 1 else plural or singular + 's'}"
