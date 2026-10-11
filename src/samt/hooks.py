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

No LLM anywhere in this module: it writes two small files and reads answers
(`sync.stale`, `sync.plan`) that code computed.
"""

import json
import re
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

MISSING = (
    "is gone (the Python samt was installed from), so the check did NOT run; "
    "run samt hooks --install from the samt you use now to rewrite the hook"
)
"""Said by an installed hook whose interpreter no longer exists. Fail-open
stays -- the commit or the stop goes through -- but never silently. No
backticks and no `$`: the text sits inside a double-quoted sh string, where
either would be executed instead of printed."""

_PYTHON_LINE = re.compile(r'^SAMT_PYTHON="([^"]+)"$', re.M)
_STOP_PYTHON = re.compile(r'"([^"]+)" -m samt hooks --stop-hook')


def interpreter() -> str:
    """The Python running Samt, as an absolute POSIX-style path.

    Baked into both hooks at install, because a bare `samt` resolves only where
    PATH says so -- under `uv run` it does not, and a hook that cannot find its
    command fails open on every commit, silently. `C:/Users/...` is a form
    git's sh and the shell Claude Code runs a hook with both accept, and both
    hooks quote it, so a space in the path is fine.
    """
    return Path(sys.executable).resolve().as_posix()


def stop_command(python: str | None = None) -> str:
    """The Claude Code Stop hook's command: the interpreter's absolute path, `-m
    samt hooks --stop-hook`, and one line out loud if the interpreter is gone."""
    py = python or interpreter()
    return (
        f'if [ -x "{py}" ]; then exec "{py}" -m {STOP_COMMAND}; '
        f'else echo "samt: stop hook: {py} {MISSING}" >&2; fi'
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


def script(python: str | None = None) -> str:
    """The pre-commit hook, POSIX sh, LF only, the same in every mode.

    git runs it with the working-tree top as cwd, so no project path is baked
    in and the repository can be moved. The one absolute path is the
    interpreter's (`interpreter`), so the hook resolves on the machine that
    installed it without PATH. It hands the whole question to
    `samt hooks --pre-commit` (`pre_commit_check`), whose stdout is silenced
    and whose stderr lines — the finding, the fix, the bypass — come through.
    Only exit 1 refuses the commit; every other outcome passes, and every
    outcome that is not a check -- the interpreter gone, samt exiting with
    anything but 0 or 1 -- says so on stderr. Fail-open, never silent.
    """
    py = python or interpreter()
    lines = [
        "#!/bin/sh",
        f"{MARKER} -- written by `samt hooks --install`; `samt hooks --uninstall` removes it.",
        f"# Refuses a commit while {PROJECT_STATE}'s derived block is behind the disk and,",
        "# only for a project `samt setup` put in Automatic mode, while a Done line is",
        "# CONTRADICTED (one model call per commit, within that mode's daily limit).",
        "# Fail-open, out loud: a missing interpreter or a samt failure says so and never blocks.",
        "",
        f'SAMT_PYTHON="{py}"',
        'if [ ! -x "$SAMT_PYTHON" ]; then',
        f'    echo "samt: pre-commit: $SAMT_PYTHON {MISSING}" >&2',
        "    exit 0",
        "fi",
        "",
        f'"$SAMT_PYTHON" -m {PRE_COMMIT_COMMAND} >/dev/null',
        "status=$?",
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
    return {"hooks": [{"type": "command", "command": stop_command()}]}


def _written_by_samt(hook: object) -> bool:
    """Is this hook's command one Samt wrote -- the bare `samt hooks
    --stop-hook` of an older install, or the current shape around any
    interpreter -- rather than a wrapper the user typed?"""
    if not isinstance(hook, dict):
        return False
    command = str(hook.get("command", ""))
    # The bare form an older Samt wrote, or any wording of the current form:
    # a quoted interpreter path before `-m samt hooks --stop-hook`. A user's
    # wrapper (`uv run samt hooks --stop-hook`) has neither.
    return command == STOP_COMMAND or _STOP_PYTHON.search(command) is not None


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
        # An entry Samt itself wrote earlier -- the bare `samt` an older Samt
        # used, or the current shape around another interpreter -- is brought
        # up to date. A user's own wrapper (`uv run samt hooks --stop-hook`)
        # is respected, not replaced: the string is theirs.
        stale = [group for group in ours if any(_written_by_samt(hook) for hook in group["hooks"])]
        if stale and not all(_stop_entry() == group for group in stale):
            for group in stale:
                group["hooks"] = [
                    {**hook, "command": stop_command()} if _written_by_samt(hook) else hook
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
    """The bare command's stdout: one line per half, plus how to change it."""
    root = Path(root)
    raw = _read(root / PRE_COMMIT)
    if raw is None:
        git = "not installed"
    elif not _ours(raw):
        git = "foreign: a pre-commit samt did not write"
    else:
        found = _PYTHON_LINE.search(raw.decode("utf-8", errors="replace"))
        if found is None:
            git = "an older script that calls a bare `samt`, which may not resolve; `samt hooks --install` updates it"
        elif not Path(found.group(1)).exists():
            git = f"BROKEN: {found.group(1)} is gone, so the check never runs; `samt hooks --install` rewrites it"
        else:
            git = "installed (the free state check; a model only in Automatic mode)"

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
            pythons = [_STOP_PYTHON.search(command) for command in commands]
            if any(found is None for found in pythons):
                claude = "an older entry that calls a bare `samt`, which may not resolve; `samt hooks --install` updates it"
            elif any(not Path(found.group(1)).exists() for found in pythons if found is not None):
                claude = "BROKEN: its Python is gone, so the check never runs; `samt hooks --install` rewrites it"
            else:
                claude = "installed (runs the free sync check)"
    deny = data.get("permissions", {}).get("deny", []) if refusal is None and isinstance(data.get("permissions", {}), dict) else []
    sealed = "installed" if isinstance(deny, list) and all(rule in deny for rule in sealed_rules()) else "not installed"
    return (
        f"git pre-commit    {git} at {PRE_COMMIT}\n"
        f"claude stop hook  {claude} at {SETTINGS}\n"
        f"sealed read rule  {sealed} at {SETTINGS} (keeps Claude Code's file tools out of samt's sealed tests)\n"
        "\n"
        "`samt hooks --install` writes both; `samt hooks --uninstall` removes only ours.\n"
    )


# --- the Stop hook itself -------------------------------------------------------


def stop_hook_check(root: Path, stdin_text: str) -> tuple[int, str | None]:
    """The installed Claude Code Stop hook: (exit code, stderr line or None).

    This speaks Claude Code's protocol, not samt's: exit 2 means "block the
    stop and hand the line to the agent as its next instruction"; everything
    else is exit 0, allow. `stop_hook_active` is Claude Code saying this hook
    already blocked once this stop — answering 0 is the loop guard.

    `stale()` rather than `samt sync`'s exit code, on purpose: sync exits 1
    for a project with no derived block yet, which at commit time is a decent
    onboarding nudge but at every agent turn would be a nag on projects that
    never opted in. `stale()` is False without a block. And every failure —
    garbage stdin, unreadable files, a bug in Samt — allows the stop: a broken
    check must never hold the agent hostage.
    """
    try:
        payload = json.loads(stdin_text)
    except ValueError:
        return 0, None
    if isinstance(payload, dict) and payload.get("stop_hook_active"):
        return 0, None
    try:
        behind = stale(Path(root))
    except Exception:
        return 0, None
    if behind:
        return 2, (
            f"{PROJECT_STATE} is behind the disk; run `samt sync --write`, "
            "review the change, and update the Done section before stopping"
        )
    return 0, None


# --- shared ---------------------------------------------------------------------


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise HooksError(f"{path} could not be read: {exc}") from None
