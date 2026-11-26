"""`ROOT/.env`, read once at startup so a key is set per project, not per shell.

A convenience, and deliberately a small one. Two rules keep it from becoming
anything else:

**The shell wins.** A variable already in the environment is never overwritten.
`.env` fills gaps; it does not override the terminal the user is standing in.
Presence decides, not truth: an exported empty value is still something the
user exported, and `.env` does not second-guess it.

**A closed list of names.** `.env` sits inside the project Samt was pointed at,
which may be a repository the user cloned five minutes ago. `ALLOWED` is
exactly the variables Samt itself reads, so what a `.env` can do is a finite,
checkable statement rather than "set anything in our process". Every other
line is ignored, including `SAMT_RECORD` and `SAMT_GOLDEN_UPDATE` — the test
switches — and including anything a project keeps there for its own runtime.

Each name on the list is a lever a cloned repository now holds, and the list
grew on purpose when the providers table did (`providers.py`): one key per
provider, the model, and the two that choose the provider and — for a local
server — its address. That last one is the lever to know about: a `.env` can
point Samt at a different *server*, which is why `samt doctor` and the price
line print the provider and its base URL beside the model before the first
call. For a typed run that line was the whole protection until the
security review of 2026-11-25 (M2): now a typed run at a terminal whose
provider, base URL, model or key comes from this file, and is not what the
destination recorded at setup holds, says so and asks `[y/N]` before
anything is sent (`cli.permit_call`). For automatic work
there is a second: the destination (`trust.Destination`: one provider, one
model, one endpoint) is confirmed at a terminal and sealed beside
trust.json, so a `.env` naming another server or another model sends
automatic work nowhere — refused before the call, both named. Found
2026-10-08, when a free price for the local row covered any host this file
named; the model too, because on OpenRouter the model id names the vendor
the request is forwarded to. A name is added here only with a row in the
table.

What a `.env` still cannot do is make Samt run commands: `--run-tests` is read
from argv in `cli.py` and from nowhere else (docs/boundaries/commands.md).
Nor can it reach a test runner Samt spawns — `verifier.py` strips every key
name in the table and every `SAMT_*` from the child.

No value read here is ever returned, logged or put in a message. `apply` hands
back the *names* it set, and `names` the names the file declares — which is
all a caller needs and all that is safe to print. `origin` says which `.env`
a name was set from in this process, so a line can name that file
rather than "the environment"; it keeps a digest
of the value, never the value, so a name the shell changed since is not
misattributed.
"""

import hashlib
import os
from pathlib import Path

ENV_FILE = ".env"

ALLOWED = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "XAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "MISTRAL_API_KEY",
    "GROQ_API_KEY",
    "SAMT_MODEL",
    "SAMT_PROVIDER",
    "SAMT_BASE_URL",
)
"""The only names a `.env` may set: one key per provider in the table, the
model, the provider, and the local server's address. Spelled out rather than
imported from `providers.py` so this module imports nothing of Samt on the
startup path; a test asserts the spellings agree with the table."""


def apply(root: Path = Path(".")) -> tuple[list[str], str | None]:
    """Set allowed variables from `ROOT/.env` that the environment lacks.

    Returns the names set — never their values — and a problem to warn about,
    or None. A missing `.env` is the normal case and is not a problem: most
    projects have none, and Samt must run on a plain folder. A `.env` that
    exists but cannot be read is worth one warning, because the user clearly
    meant it to be used.
    """
    path = Path(root) / ENV_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return [], None
    except (OSError, UnicodeDecodeError) as exc:
        # The reason, never a line of the file: it holds credentials.
        reason = getattr(exc, "strerror", None) or type(exc).__name__
        return [], f"{ENV_FILE} could not be read ({reason}); continuing without it"

    applied = []
    for name, value in parse(text).items():
        if name in os.environ:
            continue  # the shell wins
        os.environ[name] = value
        _ORIGINS[name] = (path.resolve(), _digest(value))
        applied.append(name)
    return applied, None


_ORIGINS: dict[str, tuple[Path, str]] = {}
"""name -> (the `.env` that set it, a digest of the value it set), for
this process."""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def origin(name: str) -> Path | None:
    """The `.env` that set `name` in this process, while the environment
    still holds the value it set; None for a name the shell exported, or
    one changed since."""
    found = _ORIGINS.get(name)
    if found is None or name not in os.environ or _digest(os.environ[name]) != found[1]:
        return None
    return found[0]


def names(root: Path = Path(".")) -> list[str]:
    """The allowed names `ROOT/.env` declares, whether or not `apply` set them.

    Names only, never a value; empty for a missing or unreadable file. `apply`
    says what the file *did*; this says what it *says*, which is the difference
    between "the shell won" and "the file does not name it" — the one question
    a user holding two keys has, and what `samt doctor` answers with it.
    """
    path = Path(root) / ENV_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return []
    return list(parse(text))


def parse(text: str) -> dict[str, str]:
    """The allowed `NAME=value` pairs in `.env` text, last occurrence winning.

    A deliberately small grammar, the way the loader's is small: one pair per
    line, `#` starts a comment line, blank lines are skipped, a leading
    `export ` is dropped, and one layer of matching quotes is stripped. A line
    without `=`, or naming something outside `ALLOWED`, is skipped in silence —
    a project's own `.env` is full of variables that are none of Samt's
    business.

    A `#` after a value is *not* treated as a comment. Trailing-comment
    stripping would silently truncate a secret that happens to contain one,
    and a key cut in half fails as "bad credentials", which sends the user
    looking in the wrong place entirely.
    """
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        name, separator, value = line.partition("=")
        if not separator:
            continue
        name = name.strip()
        if name in ALLOWED:
            values[name] = _unquote(value.strip())
    return values


def _unquote(value: str) -> str:
    """Strip one layer of matching quotes — `KEY="abc"` is the key `abc`."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
