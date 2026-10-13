"""Install the two places Samt gets asked automatically — and never let either write.

`samt hooks --install` puts a check where drift actually appears: a git
pre-commit hook (the commit is refused while PROJECT_STATE.md is behind the
disk) and a Claude Code Stop hook (the agent is told to fix the state file
before it stops). `--uninstall` removes exactly what `--install` wrote. Bare
`samt hooks` prints what is installed and writes nothing.

Three rules, in code rather than in a prompt:

1. **Warn or block, never write.** No installed artifact runs
   `samt sync --write`. The write contract is a human typing `--write`; a
   pre-commit that wrote would mutate the tree mid-commit with the staged copy
   still stale, and the Stop hook blocking with a reason makes the *agent* run
   the fix visibly — and update Done, which no hook could do truthfully.
2. **No model unless the project is in Automatic mode.** The pre-commit is
   one script in every mode: it runs `samt hooks --pre-commit`, the check
   itself in Python (`pre_commit_check`). That check always does the free
   part — bare `samt sync`'s answer, keyless — and runs the full pipeline only
   when `cli.py` hands it a `run`, which it does when the project's
   `samt setup` answer is Automatic, the ledger allows and nothing is paused
   (docs/boundaries/consent.md). This module never reads the mode and
   never names `samt .`; a cloned repo's hook cannot spend. The Stop hook
   never calls a model — Stop fires at the end of every agent turn, and a
   per-turn bill is a flag nobody typed.
3. **Fail open.** samt missing from PATH, exit 2, unparseable stdin, a bug in
   Samt itself: warn and pass. Not knowing is not proof of a lie, and a broken
   check must never hold a commit or an agent hostage. Only exit 1 — the state
   is behind, or a Done line is CONTRADICTED — blocks.

And one rule about other people's files: the marker line is what "ours" means.
A pre-commit without it is refused on install and left alone on uninstall; the
settings file is JSON-round-tripped with every foreign entry preserved (its
formatting is normalised to two-space indents — the same honesty trade sync
makes with "edits inside this block are overwritten"); anything unrecognisable
refuses with nothing written at all. Both halves are planned before either is
written, so a refusal anywhere means no file anywhere changed.

How a hook finds samt is `RESOLVE_ORDER`: at most one launcher path baked at
install (never one under a cache -- a `uvx` environment is gone on the next
release), then `samt` on PATH, then `uvx` when the install was one, else one
line naming what was tried, and pass. Bare `samt hooks` resolves the same
order and names the samt each hook would run.

No LLM anywhere in this module: it writes two small files and reads answers
(`sync.stale`, `sync.plan`) that code computed.
"""

import importlib.metadata
import json
import os
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from samt import trust
from samt.loader import PROJECT_STATE
from samt.sync import plan, stale

PRE_COMMIT = Path(".git") / "hooks" / "pre-commit"
SETTINGS = Path(".claude") / "settings.local.json"

SEALED_DIRECTORY = "sealed"
"""`<config>/samt/sealed`: where the vault keeps sealed tests (`vault.home`).
Spelled here rather than imported, so installing a hook loads no more of Samt
than it did; a test pins that the two agree."""

_SEALED_RULE = re.compile(r"^Read\(//.+/samt/sealed/\*\*\)$")

MARKER = "# samt:hooks v1"
"""Line 2 of every pre-commit Samt writes. Its presence is what "ours" means:
a file without it is someone else's and is never touched."""

STOP_COMMAND = "samt hooks --stop-hook"
"""Both the exact command installed and the substring that recognises an
installed entry, so a user-edited variant (`uv run samt hooks --stop-hook`)
is still recognised at uninstall."""

PRE_COMMIT_COMMAND = "samt hooks --pre-commit"
"""What the installed pre-commit runs: the check itself, in Python, so the
script carries no decision and is the same in every mode. Its presence is how
`status` tells the current script from one an older Samt wrote."""

NOT_FOUND = (
    "samt was not found -- tried {tried}; the check did NOT run; "
    "install samt and run samt hooks --install from it"
)
"""Said by an installed hook that resolved no samt to run. Fail-open stays --
the commit or the stop goes through -- but never silently. No backticks, no
`$`, no parenthesis and no quote of either kind: the text sits inside a
double-quoted sh string, a single-quoted PowerShell string and a JSON string,
and each would read one of those as its own."""

RESOLVE_ORDER = ("launcher", "path", "uvx")
"""How an installed hook finds samt when it runs, in order: the one launcher
baked at install (never a path under a cache), then `samt` on the PATH of
whatever ran git or the agent, then `uvx --from <dist> samt` -- only when the
install itself was a uvx run. Nothing found: one line naming what was tried,
and pass. The pre-commit script, every stop-hook line and the status output
are generated from this tuple, and the tests run them."""

_ARCHIVE = "archive-v0"
"""The segment under uv's cache where `uvx` keeps its disposable environments."""


@dataclass(frozen=True)
class Baked:
    """What an install writes into a hook so it can find samt later: at most
    one launcher path, and the distribution name when the install was `uvx`."""

    launcher: str | None
    """The `samt` launcher as an absolute POSIX-style path -- `~/.local/bin/
    samt` for `uv tool` and pipx, `.venv/Scripts/samt.exe` for a clone -- or
    None when there is none to bake: a `uvx` run, or a Python with no
    launcher beside it."""

    uvx: str | None
    """The distribution name (`samt`, or `samt-cli` should the bare name be
    taken) when samt was installed by `uvx`, so the hook may run `uvx --from
    <dist> samt`; else None."""

    @property
    def tried(self) -> str:
        """The not-found line's list: what the hook looked for."""
        places = [self.launcher] if self.launcher else []
        places.append("PATH")
        if self.uvx:
            places.append("uvx")
        return ", ".join(places)


@dataclass(frozen=True)
class Resolved:
    """What an installed hook would run, decided the way the hook decides."""

    kind: str
    """One of `RESOLVE_ORDER`, or `none`."""

    command: str | None
    """The launcher's path, PATH's `samt`, `uvx --from <dist> samt`, or None."""


def uv_cache_dir() -> Path:
    """Where `uvx` keeps its environments: `UV_CACHE_DIR`, else uv's platform
    default (`%LOCALAPPDATA%\\uv\\cache`, `~/Library/Caches/uv`,
    `$XDG_CACHE_HOME/uv` or `~/.cache/uv`)."""
    named = os.environ.get("UV_CACHE_DIR")
    if named:
        return Path(named)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "uv" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "uv"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "uv"


def ephemeral(path: str | Path) -> bool:
    """Is this path inside an environment that will not be there after the
    next release -- `uvx`'s archive under uv's cache, or `pipx run`'s cache?
    A hook that remembers such a path is the bug the resolution order fixes."""
    parts = Path(path).absolute().parts
    if _ARCHIVE in parts or (".cache" in parts and "pipx" in parts):
        return True
    try:
        Path(path).absolute().relative_to(uv_cache_dir().absolute())
    except ValueError:
        return False
    return True


def launcher() -> str | None:
    """The `samt` launcher to bake, found at install time: `samt` on PATH,
    else `samt` beside the running interpreter (a clone's `.venv`, an
    activated venv); never one under a cache. Symlinks are kept as spelled:
    `~/.local/bin/samt` outlives the venv it points into."""
    candidates: list[Path] = []
    found = shutil.which("samt")
    if found:
        candidates.append(Path(found))
    exe = Path(sys.executable)
    candidates.append(exe.with_name("samt.exe" if exe.suffix.lower() == ".exe" else "samt"))
    for candidate in candidates:
        if candidate.is_file() and not ephemeral(candidate):
            return candidate.absolute().as_posix()
    return None


def uvx_dist() -> str | None:
    """The distribution name to hand `uvx --from`, when the samt installing
    the hook is itself a `uvx` run; else None."""
    if not ephemeral(sys.executable):
        return None
    try:
        names = importlib.metadata.packages_distributions().get("samt")
        if names:
            return names[0]
        return importlib.metadata.distribution("samt").metadata["Name"]
    except Exception:
        return "samt"


def baked() -> Baked:
    """What this samt's install would write into a hook."""
    return Baked(launcher=launcher(), uvx=uvx_dist())


def resolve(
    which: Baked, on_path: str | None, uvx_on_path: bool, exists: Callable[[str], bool] | None = None
) -> Resolved:
    """What a hook written with `which` would run, in `RESOLVE_ORDER`, given
    what PATH holds now. Pure given its inputs; `exists` is the launcher
    check (`Path.is_file` by default)."""
    is_there = exists or (lambda path: Path(path).is_file())
    for kind in RESOLVE_ORDER:
        if kind == "launcher" and which.launcher and is_there(which.launcher):
            return Resolved("launcher", which.launcher)
        if kind == "path" and on_path:
            return Resolved("path", on_path)
        if kind == "uvx" and which.uvx and uvx_on_path:
            return Resolved("uvx", f"uvx --from {which.uvx} samt")
    return Resolved("none", None)


def not_found_text(which: Baked) -> str:
    """The stop hook's own words when it resolved no samt."""
    return f"samt: the stop hook found no samt -- tried {which.tried}; the check did NOT run; install samt and run samt hooks --install from it"


def _single_quoted(text: str) -> str:
    """`text` as one sh word in single quotes; a quote inside becomes `'\\''`."""
    return "'" + text.replace("'", "'\\''") + "'"


def launch_line(agent: str, shell: str, which: Baked | None = None) -> str:
    """One stop hook's command: find samt in `RESOLVE_ORDER` and run `samt
    hooks --stop-hook` with stdin passed through; when nothing is found, say
    so the way the agent surfaces a warning, and never block.

    `shell` is `sh` (a POSIX line: Claude Code, Codex, Gemini CLI, Copilot's
    `bash` field) or `powershell` (Copilot's `powershell` field, and the body
    of Codex's `commandWindows`). The PowerShell line carries no `$` and no
    double quote, so a parent shell that interpolates or re-quotes it passes
    it through unchanged.
    """
    which = which or baked()
    text = not_found_text(which)
    warn = _WARNING.get(agent, "json")
    if shell == "sh":
        branches: list[str] = []
        for kind in RESOLVE_ORDER:
            if kind == "launcher" and which.launcher:
                branches.append(f'[ -x "{which.launcher}" ]; then exec "{which.launcher}" hooks --stop-hook')
            elif kind == "path":
                branches.append(f"command -v samt >/dev/null 2>&1; then exec {STOP_COMMAND}")
            elif kind == "uvx" and which.uvx:
                branches.append(f"command -v uvx >/dev/null 2>&1; then exec uvx --from {which.uvx} {STOP_COMMAND}")
        if warn == "stderr":
            tail = f'echo "{text}" >&2; exit 2'
        else:
            tail = "echo " + _single_quoted(json.dumps({"systemMessage": text}, separators=(",", ":")))
        return "if " + "; elif ".join(branches) + f"; else {tail}; fi"
    if shell == "powershell":
        branches = []
        for kind in RESOLVE_ORDER:
            if kind == "launcher" and which.launcher:
                quoted = which.launcher.replace("'", "''")
                branches.append(f"(Test-Path -LiteralPath '{quoted}') {{ & '{quoted}' hooks --stop-hook }}")
            elif kind == "path":
                branches.append(f"(Get-Command samt -ErrorAction SilentlyContinue) {{ {STOP_COMMAND} }}")
            elif kind == "uvx" and which.uvx:
                branches.append(f"(Get-Command uvx -ErrorAction SilentlyContinue) {{ uvx --from {which.uvx} {STOP_COMMAND} }}")
        said = text.replace("'", "''")
        if warn == "stderr":
            tail = f"[Console]::Error.WriteLine('{said}'); exit 2"
        else:
            tail = f"@{{systemMessage='{said}'}} | ConvertTo-Json -Compress"
        return "if " + " elseif ".join(branches) + f" else {{ {tail} }}"
    raise ValueError(f"no such shell: {shell}")


_WARNING: dict[str, str] = {"claude": "json"}
"""How each agent surfaces a warning that does not block: `json` is a
`systemMessage` field on stdout, `stderr` is text on stderr with exit 2."""

_SH_LAUNCHER = re.compile(r'\[ -x "([^"]+)" \]')
_PS_LAUNCHER = re.compile(r"Test-Path -LiteralPath '((?:[^']|'')+)'")
_UVX_DIST = re.compile(r"uvx --from (\S+) samt hooks")
_CURRENT_LINE = re.compile(
    r"command -v samt >/dev/null 2>&1; then exec samt hooks --stop-hook"
    r"|Get-Command samt -ErrorAction SilentlyContinue\) \{ samt hooks --stop-hook"
)
"""The fragment every line `launch_line` writes carries: how a current entry
is told from a wrapper the user typed."""
_PYTHON_LINE = re.compile(r'^SAMT_PYTHON="([^"]+)"$', re.M)
_STOP_PYTHON = re.compile(r'"([^"]+)" -m samt hooks --stop-hook')
"""The shape the previous Samt wrote: the installing interpreter's path,
baked. Recognised as `older` and rewritten by `--install`."""
_LAUNCHER_LINE = re.compile(r'^SAMT_LAUNCHER="([^"]*)"$', re.M)
_UVX_LINE = re.compile(r'^SAMT_UVX="([^"]*)"$', re.M)


def baked_in(text: str) -> Baked | None:
    """What an installed hook carries, read back from its text: the script's
    two variable lines, or a stop line's launcher and uvx fragments. None for
    a text of an older shape."""
    launcher_line = _LAUNCHER_LINE.search(text)
    if launcher_line is not None:
        found = _UVX_LINE.search(text)
        return Baked(launcher=launcher_line.group(1) or None, uvx=(found.group(1) or None) if found else None)
    if _CURRENT_LINE.search(text) is None:
        return None
    found = _SH_LAUNCHER.search(text) or _PS_LAUNCHER.search(text)
    dist = _UVX_DIST.search(text)
    return Baked(
        launcher=found.group(1).replace("''", "'") if found else None,
        uvx=dist.group(1) if dist else None,
    )

_HOOKS_PATH = re.compile(r"(?m)^\s*hooksPath\s*=")


class HooksError(Exception):
    """A hook artifact could not be written or removed."""


@dataclass(frozen=True)
class Artifact:
    """One installed thing: what is on disk, what would be."""

    path: Path
    before: bytes | None
    """As on disk; None when absent."""

    after: bytes | None
    """After the action; None means the file is deleted."""

    note: str
    """The one stderr line describing what happened to this artifact."""

    executable: bool = False
    """chmod 0o755 after writing — the pre-commit script only."""

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass(frozen=True)
class Plan:
    """What `samt hooks --install/--uninstall` would do, computed without doing it.

    A refusal anywhere refuses the whole plan: nothing is written. Both halves
    are planned before either is applied, on purpose.
    """

    artifacts: tuple[Artifact, ...]
    skips: tuple[str, ...]
    """Halves not applicable here (no git, hooksPath, ...): stderr notes, exit 0."""

    refusals: tuple[str, ...]
    """Files Samt does not own and will not touch: stderr, exit 2, nothing written."""


# --- the pre-commit script ------------------------------------------------------


def script(which: Baked | None = None) -> str:
    """The pre-commit hook, POSIX sh, LF only, the same in every mode.

    git runs it with the working-tree top as cwd, so no project path is baked
    in and the repository can be moved. It finds samt in `RESOLVE_ORDER` --
    the one launcher baked as `SAMT_LAUNCHER`, then PATH, then `uvx` when
    `SAMT_UVX` names a distribution -- and hands the whole question to
    `samt hooks --pre-commit` (`pre_commit_check`), whose stdout is silenced
    and whose stderr lines -- the finding, the fix, the bypass -- come
    through. Only exit 1 refuses the commit; every other outcome passes, and
    every outcome that is not a check -- no samt found, samt exiting with
    anything but 0 or 1 -- says so on stderr. Fail-open, never silent.
    """
    which = which or baked()
    lines = [
        "#!/bin/sh",
        f"{MARKER} -- written by `samt hooks --install`; `samt hooks --uninstall` removes it.",
        f"# Refuses a commit while {PROJECT_STATE}'s derived block is behind the disk and,",
        "# only for a project `samt setup` put in Automatic mode, while a Done line is",
        "# CONTRADICTED (one model call per commit, within that mode's daily limit).",
        "# Finds samt by the launcher below, then PATH, then uvx when the install was one.",
        "# Fail-open, out loud: no samt found or a samt failure says so and never blocks.",
        "",
        f'SAMT_LAUNCHER="{which.launcher or ""}"',
        f'SAMT_UVX="{which.uvx or ""}"',
    ]
    for index, kind in enumerate(RESOLVE_ORDER):
        word = "if" if index == 0 else "elif"
        if kind == "launcher":
            lines += [
                f'{word} [ -n "$SAMT_LAUNCHER" ] && [ -x "$SAMT_LAUNCHER" ]; then',
                '    "$SAMT_LAUNCHER" hooks --pre-commit >/dev/null',
            ]
        elif kind == "path":
            lines += [
                f"{word} command -v samt >/dev/null 2>&1; then",
                f"    {PRE_COMMIT_COMMAND} >/dev/null",
            ]
        elif kind == "uvx":
            lines += [
                f'{word} [ -n "$SAMT_UVX" ] && command -v uvx >/dev/null 2>&1; then',
                f'    uvx --from "$SAMT_UVX" {PRE_COMMIT_COMMAND} >/dev/null',
            ]
        lines.append("    status=$?")
    lines += [
        "else",
        f'    echo "samt: pre-commit: {NOT_FOUND.format(tried=which.tried)}" >&2',
        "    exit 0",
        "fi",
        'if [ "$status" -eq 1 ]; then',
        "    exit 1",
        "fi",
        'if [ "$status" -ne 0 ]; then',
        '    echo "samt: pre-commit: samt exited $status, so the check did NOT run; see the lines above" >&2',
        "fi",
        "",
        "exit 0",
        "",
    ]
    return "\n".join(lines)


def pre_commit_check(root: Path, *, run: Callable[[], int] | None = None) -> tuple[int, tuple[str, ...]]:
    """The installed pre-commit, in Python: (exit code, stderr lines).

    Always the free check: the commit is refused (1) while PROJECT_STATE.md's
    derived block is behind the disk — `sync.plan`'s answer, the one bare
    `samt sync` gives, a missing block included. Then, only when the caller
    hands in `run` — `cli.py` does so when the project's `samt setup` answer
    is Automatic, the ledger allows and nothing is paused; this module never
    decides that — the full pipeline runs and 1 (CONTRADICTED) refuses the
    commit. Everything else fails open: a sync that cannot plan, a run that
    produced no report or raised, all warn and pass (0). Not knowing is not
    proof of a lie.
    """
    lines: list[str] = []
    try:
        behind = plan(Path(root)).changed
    except Exception as exc:
        # A state file that cannot be planned cannot be judged either; spend
        # nothing on it, say so, and let the commit through.
        lines.append(f"pre-commit: samt sync failed ({exc}); state check skipped")
        return 0, tuple(lines)
    if behind:
        lines += [
            f"pre-commit: {PROJECT_STATE} is behind the disk",
            f"  fix:    samt sync --write && git add {PROJECT_STATE}",
            "  bypass: git commit --no-verify",
        ]
        return 1, tuple(lines)
    if run is None:
        return 0, tuple(lines)
    try:
        code = run()
    except Exception as exc:
        lines.append(f"pre-commit: samt . failed ({exc!r}); check skipped")
        return 0, tuple(lines)
    if code == 1:
        lines += [
            f"pre-commit: a Done line in {PROJECT_STATE} is CONTRADICTED by the disk",
            "  see:    samt .",
            "  bypass: git commit --no-verify",
        ]
        return 1, tuple(lines)
    if code != 0:
        lines.append(f"pre-commit: samt . produced no report (exit {code}); check skipped")
    return 0, tuple(lines)


# --- planning -------------------------------------------------------------------


def plan_install(root: Path = Path(".")) -> Plan:
    root = Path(root)
    artifacts: list[Artifact] = []
    skips: list[str] = []
    refusals: list[str] = []

    _plan_git_install(root, artifacts, skips, refusals)
    _plan_settings_install(root, artifacts, refusals)
    return Plan(tuple(artifacts), tuple(skips), tuple(refusals))


def plan_uninstall(root: Path = Path(".")) -> Plan:
    root = Path(root)
    artifacts: list[Artifact] = []
    skips: list[str] = []
    refusals: list[str] = []

    path = root / PRE_COMMIT
    before = _read(path)
    if before is None:
        skips.append("no pre-commit hook installed; nothing to remove")
    elif _ours(before):
        artifacts.append(Artifact(path, before, None, f"{PRE_COMMIT}: removed"))
    else:
        # Refusing to delete someone else's file is success, unlike refusing
        # to overwrite it: uninstall's promise is "ours is gone", and it is.
        skips.append(f"{PRE_COMMIT} was not written by samt; left alone")

    _plan_settings_uninstall(root, artifacts, skips, refusals)
    return Plan(tuple(artifacts), tuple(skips), tuple(refusals))


def _plan_git_install(
    root: Path, artifacts: list[Artifact], skips: list[str], refusals: list[str]
) -> None:
    git = root / ".git"
    if git.is_file():
        skips.append(
            ".git is a file (worktree or submodule); the pre-commit lives in the "
            "main repository -- git hook skipped"
        )
        return
    if not git.is_dir():
        skips.append("no .git directory here; pre-commit hook skipped -- Samt never assumes git")
        return
    config = _read(git / "config")
    if config is not None and _HOOKS_PATH.search(config.decode("utf-8", errors="replace")):
        skips.append(
            "core.hooksPath is set in .git/config, so git would never run "
            f"{PRE_COMMIT} -- git hook skipped; chain `samt sync` into your "
            "hook manager instead"
        )
        return

    path = root / PRE_COMMIT
    before = _read(path)
    after = script().encode("utf-8")
    what = (
        f"pre-commit hook installed (runs `{PRE_COMMIT_COMMAND}`: the free state "
        "check; a model only for a project in Automatic mode)"
    )
    if before is None:
        artifacts.append(Artifact(path, before, after, f"{PRE_COMMIT}: {what}", executable=True))
    elif not _ours(before):
        refusals.append(
            f"{PRE_COMMIT} exists and was not written by samt. Move it aside, or "
            "add `samt sync` to it yourself; nothing was installed."
        )
    elif before == after:
        artifacts.append(Artifact(path, before, before, f"{PRE_COMMIT}: already installed, unchanged"))
    else:
        artifacts.append(
            Artifact(
                path, before, after, f"{PRE_COMMIT}: rewritten (updated to the current script)", executable=True
            )
        )


def _ours(raw: bytes) -> bool:
    try:
        return MARKER in raw.decode("utf-8")
    except UnicodeDecodeError:
        return False


# --- the settings file ----------------------------------------------------------


def _stop_entry() -> dict:
    return {"hooks": [{"type": "command", "command": launch_line("claude", "sh")}]}


def _written_by_samt(hook: object) -> bool:
    """Is this hook's command one Samt wrote -- the bare `samt hooks
    --stop-hook` of the first Samt, the interpreter-baking shape of the
    second, or a current line -- rather than a wrapper the user typed?"""
    if not isinstance(hook, dict):
        return False
    command = str(hook.get("command", ""))
    return (
        command == STOP_COMMAND
        or _STOP_PYTHON.search(command) is not None
        or _CURRENT_LINE.search(command) is not None
    )


def _recognised(group: object) -> bool:
    """Is this Stop group one of ours? Judged by the command carrying
    `STOP_COMMAND`, so a hand-edited wrapper still counts."""
    if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
        return False
    return any(
        isinstance(hook, dict) and STOP_COMMAND in str(hook.get("command", ""))
        for hook in group["hooks"]
    )


def _load_settings(raw: bytes | None, verb: str) -> tuple[dict | None, str | None]:
    """The parsed settings object, or a refusal line. Absent file -> `{}`."""
    if raw is None:
        return {}, None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return None, (
            f"{SETTINGS} could not be parsed as JSON. Fix it by hand; Samt does "
            f"not guess which lines are yours, so nothing was {verb}."
        )
    return data, None


def _dump_settings(data: dict) -> bytes:
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def _plan_settings_install(root: Path, artifacts: list[Artifact], refusals: list[str]) -> None:
    path = root / SETTINGS
    before = _read(path)
    data, refusal = _load_settings(before, "installed")
    if data is None:
        refusals.append(refusal or "")
        return
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.get("Stop", []), list):
        refusals.append(
            f"{SETTINGS} has a 'hooks' section Samt does not understand. Fix it "
            "by hand; nothing was installed."
        )
        return
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict) or not isinstance(permissions.get("deny", []), list):
        refusals.append(
            f"{SETTINGS} has a 'permissions' section Samt does not understand. Fix it "
            "by hand; nothing was installed."
        )
        return
    data["hooks"] = hooks
    stop = hooks.setdefault("Stop", [])
    ours = [group for group in stop if _recognised(group)]
    what = "Stop hook already installed, unchanged"
    changed = False
    if ours:
        # An entry Samt itself wrote earlier -- the bare `samt` of the first
        # Samt, the baked interpreter of the second, or a current line for
        # another launcher -- is brought up to date. A user's own wrapper
        # (`uv run samt hooks --stop-hook`) is respected, not replaced: the
        # string is theirs.
        stale = [group for group in ours if any(_written_by_samt(hook) for hook in group["hooks"])]
        if stale and not all(_stop_entry() == group for group in stale):
            for group in stale:
                group["hooks"] = [
                    {**hook, "command": launch_line("claude", "sh")} if _written_by_samt(hook) else hook
                    for hook in group["hooks"]
                ]
            what = "Stop hook rewritten (updated to the current command)"
            changed = True
    else:
        stop.append(_stop_entry())
        what = "Stop hook installed (runs the free sync check; never a model)"
        changed = True
    # The read rule for the sealed directory goes in with the Stop entry and
    # comes out with it: one more thing of Samt's in the same file.
    if _deny_sealed(data, permissions):
        what += "; read rule for the sealed directory added"
        changed = True
    artifacts.append(
        Artifact(path, before, _dump_settings(data) if changed else before, f"{SETTINGS}: {what}")
    )


def sealed_rules() -> tuple[str, ...]:
    """The `permissions.deny` rules that keep Claude Code's file tools out of
    Samt's sealed directory, as Claude Code writes an absolute path: a double
    leading slash, forward slashes, and on Windows the drive as a lower-case
    first component -- `Read(//c/Users/me/AppData/Local/samt/sealed/**)`,
    `Read(//home/me/.config/samt/sealed/**)`.

    One rule, or two where the directory sits behind a symlink: the path as
    the platform rule spells it, and the one it resolves to. Claude Code's
    permissions page says a deny rule matches when either the requested path
    or the file it resolves to matches, and that a rule written through a
    symlinked directory reaches the real location only from v2.1.268 -- so
    both spellings, and the deny holds on every build whichever it compares.
    Found on 2026-10-11 by CI on macOS, where `/home` is a symlink to
    `/System/Volumes/Data/home` and a rule resolved alone named a path no
    user ever typed.

    What it is worth, said exactly: while the rule stands Claude Code will not
    read a sealed test with its file tools or with the file commands it
    recognises in a shell (`cat`, `head`, ...). It does not bind another
    harness, a script that opens the file itself, or an agent that edits this
    settings file first. A lock on the door a well-behaved agent would use.
    """
    directory = trust.config_dir() / SEALED_DIRECTORY
    rules: list[str] = []
    for form in (directory.absolute(), directory.resolve()):
        rule = _read_rule(form.as_posix())
        if rule not in rules:
            rules.append(rule)
    return tuple(rules)


def _read_rule(posix: str) -> str:
    drive, colon, rest = posix.partition(":/")
    if colon and len(drive) == 1:
        posix = f"/{drive.lower()}/{rest}"
    return f"Read(/{posix}/**)"


def _deny_sealed(data: dict, permissions: dict) -> bool:
    """Put the current rules in `permissions.deny`, in place of any older
    ones of Samt's. True when the file's content changes. Foreign entries
    keep their place and their order."""
    rules = list(sealed_rules())
    deny = permissions.get("deny", [])
    ours = [each for each in deny if _is_sealed_rule(each)]
    if ours == rules:
        return False
    permissions["deny"] = [each for each in deny if not _is_sealed_rule(each)] + rules
    data["permissions"] = permissions
    return True


def _is_sealed_rule(entry: object) -> bool:
    """Is this deny entry one Samt wrote? A current rule, or one of its
    shape -- a Read rule for a directory ending `samt/sealed` -- so a rule
    written for a config directory that has since moved is still recognised,
    updated and removed. Nothing else in `deny` is ever touched."""
    return isinstance(entry, str) and (entry in sealed_rules() or _SEALED_RULE.match(entry) is not None)


def _plan_settings_uninstall(
    root: Path, artifacts: list[Artifact], skips: list[str], refusals: list[str]
) -> None:
    path = root / SETTINGS
    before = _read(path)
    if before is None:
        skips.append(f"no samt Stop hook in {SETTINGS}; nothing to remove")
        return
    data, refusal = _load_settings(before, "removed")
    if data is None:
        refusals.append(refusal or "")
        return
    hooks = data.get("hooks")
    stop = hooks.get("Stop") if isinstance(hooks, dict) else None
    hooked = isinstance(stop, list) and any(_recognised(group) for group in stop)
    permissions = data.get("permissions")
    deny = permissions.get("deny") if isinstance(permissions, dict) else None
    denied = isinstance(deny, list) and any(_is_sealed_rule(each) for each in deny)
    if not hooked and not denied:
        skips.append(f"no samt Stop hook in {SETTINGS}; nothing to remove")
        return

    if hooked:
        kept_groups = []
        for group in stop:
            if not _recognised(group):
                kept_groups.append(group)
                continue
            inner = [
                hook
                for hook in group["hooks"]
                if not (isinstance(hook, dict) and STOP_COMMAND in str(hook.get("command", "")))
            ]
            if inner:
                kept_groups.append({**group, "hooks": inner})
        if kept_groups:
            hooks["Stop"] = kept_groups
        else:
            del hooks["Stop"]
        if not hooks:
            del data["hooks"]
    if denied:
        # Exactly Samt's rule and no other: a deny entry the user wrote stays.
        kept = [each for each in deny if not _is_sealed_rule(each)]
        if kept:
            permissions["deny"] = kept
        else:
            del permissions["deny"]
        if not permissions:
            del data["permissions"]
    if not data:
        # Nothing but our entry: deleting the file reverses install exactly.
        artifacts.append(
            Artifact(path, before, None, f"{SETTINGS}: removed (held nothing but Samt's entry)")
        )
    else:
        what = "Stop hook removed" if hooked else "read rule for the sealed directory removed"
        if hooked and denied:
            what += "; read rule for the sealed directory removed"
        artifacts.append(Artifact(path, before, _dump_settings(data), f"{SETTINGS}: {what}"))


# --- applying -------------------------------------------------------------------


def apply(planned: Plan) -> None:
    """Write, delete and chmod what the plan says. Never called on a plan with
    refusals — the CLI exits first."""
    for artifact in planned.artifacts:
        if not artifact.changed:
            continue
        try:
            if artifact.after is None:
                artifact.path.unlink()
                continue
            artifact.path.parent.mkdir(parents=True, exist_ok=True)
            artifact.path.write_bytes(artifact.after)
            if artifact.executable:
                artifact.path.chmod(0o755)
        except OSError as exc:
            raise HooksError(f"{artifact.path} could not be written: {exc}") from None


# --- status ---------------------------------------------------------------------


def status(root: Path = Path(".")) -> str:
    """The bare command's stdout: one line per half naming the samt the hook
    would run and whether it is the one printing, plus how to change it."""
    root = Path(root)
    raw = _read(root / PRE_COMMIT)
    if raw is None:
        git = "not installed"
    elif not _ours(raw):
        git = "foreign: a pre-commit samt did not write"
    else:
        text = raw.decode("utf-8", errors="replace")
        which = baked_in(text)
        if which is None:
            git = OLDER_SCRIPT if _PYTHON_LINE.search(text) is None else OLDER_INTERPRETER.format(hook="script")
        else:
            git = f"installed; {runs(which)}: the free state check, a model only in Automatic mode"

    data, refusal = _load_settings(_read(root / SETTINGS), "read")
    if refusal is not None:
        claude = "unreadable: not valid JSON"
    else:
        stop = data.get("hooks", {}).get("Stop", []) if isinstance(data.get("hooks", {}), dict) else []
        commands = [
            str(hook.get("command", ""))
            for group in (stop if isinstance(stop, list) else [])
            if _recognised(group)
            for hook in group["hooks"]
            if isinstance(hook, dict) and STOP_COMMAND in str(hook.get("command", ""))
        ]
        if not commands:
            claude = "not installed"
        else:
            carried = [baked_in(command) for command in commands]
            if any(command == STOP_COMMAND for command in commands):
                claude = OLDER_ENTRY
            elif any(_STOP_PYTHON.search(command) for command in commands):
                claude = OLDER_INTERPRETER.format(hook="entry")
            elif any(which is None for which in carried):
                claude = "installed; a wrapper you wrote (runs the free sync check)"
            else:
                claude = f"installed; {runs(carried[0])} (the free sync check; never a model)"
    deny = data.get("permissions", {}).get("deny", []) if refusal is None and isinstance(data.get("permissions", {}), dict) else []
    sealed = "installed" if isinstance(deny, list) and all(rule in deny for rule in sealed_rules()) else "not installed"
    return (
        f"git pre-commit    {git} at {PRE_COMMIT}\n"
        f"claude stop hook  {claude} at {SETTINGS}\n"
        f"sealed read rule  {sealed} at {SETTINGS} (keeps Claude Code's file tools out of samt's sealed tests)\n"
        "\n"
        "`samt hooks --install` writes both; `samt hooks --uninstall` removes only ours.\n"
    )


OLDER_SCRIPT = "an older script that calls a bare `samt`, which may not resolve; `samt hooks --install` updates it"
OLDER_ENTRY = "an older entry that calls a bare `samt`, which may not resolve; `samt hooks --install` updates it"
OLDER_INTERPRETER = (
    "an older {hook} that bakes the Python it was installed from, which breaks on an "
    "upgrade; `samt hooks --install` updates it"
)


def runs(which: Baked) -> str:
    """The status words for a hook carrying `which`: what it would run from
    here, and whether that is the samt printing this."""
    found = resolve(which, shutil.which("samt"), shutil.which("uvx") is not None)
    if found.kind == "none":
        return f"BROKEN: nothing to run -- tried {which.tried}; `samt hooks --install` rewrites it"
    if found.kind == "uvx":
        return f"runs {found.command}"
    where = Path(found.command or "")
    mine = launcher()
    same = mine is not None and where.exists() and Path(mine).exists() and where.resolve() == Path(mine).resolve()
    verdict = "this samt" if same else "NOT the samt printing this; `samt hooks --install` rewrites it"
    if found.kind == "path":
        return f"runs samt on PATH, {where.as_posix()} ({verdict})"
    return f"runs {where.as_posix()} ({verdict})"


# --- the Stop hook itself -------------------------------------------------------


BLOCK_REASON = (
    f"{PROJECT_STATE} is behind the disk; run `samt sync --write`, "
    "review the change, and update the Done section before stopping"
)
"""What the agent is told when its turn ends with the state behind the disk."""

STOP_ANSWER_KEYS = frozenset({"decision", "reason"})
"""The fields a stop-hook answer may carry: documented, under those names, by
Claude Code, Codex CLI, Gemini CLI and GitHub Copilot CLI alike (the sources
are in docs/boundaries/hooks.md). A test pins every answer to this set."""


def project_root(cwd: object, fallback: Path) -> Path:
    """Where the stop hook looks: from the payload's `cwd` upward to the
    nearest directory holding PROJECT_STATE.md, else that cwd itself (where
    `stale()` is False and the hook is silent); `fallback` when the payload
    names no cwd. A lookup, never a judgment -- all four agents send `cwd`,
    and Codex says it may be a subdirectory of the project."""
    if not isinstance(cwd, str) or not cwd:
        return Path(fallback)
    start = Path(cwd)
    for candidate in (start, *start.parents):
        if (candidate / PROJECT_STATE).is_file():
            return candidate
    return start


def stop_hook_check(root: Path, stdin_text: str) -> tuple[int, str | None]:
    """The installed stop hook, for every agent: (exit code, stdout JSON or None).

    One answer shape fits all four agents: exit 0 and, to block the stop,
    `{"decision":"block","reason":"..."}` on stdout -- Claude Code, Codex and
    Copilot spell it so, and Gemini CLI takes `block` as the alias of its
    `deny`. Nothing else ever goes to stdout (Codex and Gemini both refuse
    plain text there), and the exit code is always 0: a non-zero exit is a
    hook failure to some of them and a block to others, and the one thing the
    check must never do is block by accident. `stop_hook_active` is the agent
    saying this hook already blocked once this turn, spelled the same by all
    four -- answering nothing is the loop guard.

    The root is `project_root` of the payload's `cwd`. `stale()` rather than
    `samt sync`'s exit code, on purpose: sync exits 1 for a project with no
    derived block yet, which at commit time is a decent onboarding nudge but
    at every agent turn would be a nag on projects that never opted in.
    `stale()` is False without a block. And every failure -- garbage stdin,
    unreadable files, a bug in Samt -- allows the stop: a broken check must
    never hold the agent hostage.
    """
    try:
        payload = json.loads(stdin_text)
    except ValueError:
        return 0, None
    if not isinstance(payload, dict):
        return 0, None
    if payload.get("stop_hook_active"):
        return 0, None
    try:
        behind = stale(project_root(payload.get("cwd"), Path(root)))
    except Exception:
        return 0, None
    if behind:
        return 0, json.dumps({"decision": "block", "reason": BLOCK_REASON}, separators=(",", ":"))
    return 0, None


# --- shared ---------------------------------------------------------------------


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise HooksError(f"{path} could not be read: {exc}") from None
