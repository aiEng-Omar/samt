"""`samt setup`: the questions, asked once per project, and what the answers do.

Four answers — the mode, whether to run the project's tests, whether to install
the hooks, and a daily spend limit — recorded by `trust.save` and read by every
other command. Three rules (CLAUDE.md, "The consent boundary"):

**A terminal asks; anything else needs flags.** `interactive()` is true only
with a tty on both stdin and stdout. Without one, every answer must come from a
flag or the command refuses and names the flags to type; nothing here can hang
a pipe or a CI job. A folder never set up is Manual, so CI runs nothing and
spends nothing. `terminal()` is the other question -- a tty on stdin alone: did
a person type this? -- which every paid call asks through `ledger.permit`
(protection 8); the two are kept apart because a person's report may be piped.

**The answers are constrained by the mode.** Manual has no hooks question — a
hook is an automatic check — and an Automatic entry cannot be saved without a
limit (`trust.Consent` refuses to construct one). A `--hooks` typed with
`--mode manual` is refused rather than silently dropped.

**Hooks are installed and removed through `hooks.py`, planned before anything
is written.** A "yes" calls `hooks.plan_install` and a "no" on a project whose
hooks are ours calls `hooks.plan_uninstall`; a refusal there stops the whole
setup with the trust file untouched.

No LLM anywhere in this module: it asks, records, and hands the hooks half to
`hooks.py`.
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from samt import hooks, trust
from samt.trust import MODE_MEANING, MODES, NO_LIMIT, Consent, Mode

FLAGS = {
    "mode": "--mode manual|balanced|automatic",
    "run_tests": "--run-tests or --no-run-tests",
    "hooks": "--hooks or --no-hooks",
    "limit": "--limit USD",
}
"""How each answer is typed when there is no terminal to ask in."""

HOOKS_IN_MANUAL = "Manual mode has no hooks: a hook is an automatic check. Drop --hooks, or choose balanced or automatic"


class SetupError(Exception):
    """Refused: an answer missing with no terminal to ask in, an answer that
    contradicts the mode, a hooks plan that refused, or a trust file that
    could not be written."""


def interactive() -> bool:
    """Is there a person at a terminal to ask? Both streams: a question needs
    somewhere to be printed and somewhere to be answered."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def terminal() -> bool:
    """Did a person type this command? stdin alone, on purpose: `samt . --json
    > out.json` at a terminal is still a person's act, and a coding agent's
    shell has no tty on stdin. The test behind protection 8 (`ledger.permit`).
    Known limit: a harness that allocates a pty passes as a person."""
    return sys.stdin.isatty()


@dataclass(frozen=True)
class Answers:
    """What the flags said; None is "not given"."""

    mode: Mode | None = None
    run_tests: bool | None = None
    hooks: bool | None = None
    limit: float | None = None

    @property
    def any(self) -> bool:
        return any(value is not None for value in (self.mode, self.run_tests, self.hooks, self.limit))


def resolve(
    current: Consent,
    given: Answers,
    *,
    tty: bool,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
) -> Consent:
    """Turn flags plus, at a terminal, questions into the `Consent` to save.

    Every answer a flag gave is taken as is. At a terminal the rest are asked,
    with the current answers as defaults (Enter keeps them). Without a terminal
    a missing answer is a `SetupError` naming the flag to type. The hooks
    question is skipped in Manual and the limit outside Automatic.
    """
    missing: list[str] = []

    def need(name: str) -> None:
        missing.append(FLAGS[name])

    if given.mode is not None:
        mode = given.mode
    elif tty:
        say("Mode -- how much Samt does on its own:")
        for candidate in MODES:
            say(f"  {candidate:<10} {MODE_MEANING[candidate]}")
        mode = _ask_choice(ask, say, "mode", MODES, current.mode)
    else:
        need("mode")
        mode = current.mode

    if given.run_tests is not None:
        run_tests = given.run_tests
    elif tty:
        run_tests = _ask_yes_no(
            ask, say, "Run the project's tests when Samt checks (test_passes evidence)?", current.run_tests
        )
    else:
        need("run_tests")
        run_tests = current.run_tests

    mode_known = given.mode is not None or tty
    if given.hooks is not None:
        if mode == "manual" and given.hooks and mode_known:
            raise SetupError(HOOKS_IN_MANUAL)
        installed_hooks = given.hooks and mode != "manual"
    elif mode == "manual" and mode_known:
        if tty:
            say("Hooks: not asked in Manual mode -- a hook is an automatic check.")
        installed_hooks = False
    elif tty:
        installed_hooks = _ask_yes_no(
            ask, say, "Install the git pre-commit and Claude Code Stop hooks (free checks)?", current.hooks
        )
    else:
        need("hooks")
        installed_hooks = current.hooks

    limit: float | None = None
    if mode == "automatic":
        if given.limit is not None:
            limit = given.limit
        elif tty:
            limit = _ask_limit(ask, say, current.daily_limit_usd)
        else:
            need("limit")
    elif given.limit is not None:
        limit = given.limit  # kept on the entry; it only gates Automatic

    if missing:
        raise SetupError(
            "not a terminal, so every answer has to be a flag; missing: " + ", ".join(missing)
        )
    try:
        return Consent(
            mode=mode,
            run_tests=run_tests,
            hooks=installed_hooks,
            daily_limit_usd=limit,
            paused=current.paused,
        )
    except ValueError as exc:
        raise SetupError(NO_LIMIT if NO_LIMIT in str(exc) else str(exc)) from None


OFFER = "Run samt setup now -- the mode, your tests, the hooks? [Y/n] "
"""What `samt init --write` asks at a terminal once the files exist, so a new
user types two commands: `samt init --write`, then `samt watch`."""


def offer(ask: Callable[[str], str] = input) -> bool:
    """`samt init`'s closing question, at a terminal only (the caller checks).
    Enter means yes; end of input means no, never a hang."""
    try:
        answer = ask(OFFER).strip().lower()
    except EOFError:
        return False
    return answer in ("", "y", "yes")


def apply(root: Path, consent: Consent) -> tuple[str, ...]:
    """Save `consent` for `root` after doing what the hooks answer says.

    The hooks half is planned first: a refusal (a foreign pre-commit, settings
    JSON that will not parse) is a `SetupError` before the trust file is
    touched. Returns the lines to tell the user.
    """
    root = Path(root)
    lines: list[str] = []
    planned = None
    if consent.hooks:
        planned = hooks.plan_install(root)
    elif _ours_installed(root):
        planned = hooks.plan_uninstall(root)
    if planned is not None and planned.refusals:
        raise SetupError("; ".join(planned.refusals))
    try:
        where = trust.save(root, consent)
    except trust.TrustError as exc:
        raise SetupError(str(exc)) from None
    if planned is not None:
        try:
            hooks.apply(planned)
        except hooks.HooksError as exc:
            raise SetupError(f"answers saved, but the hooks could not be written: {exc}") from None
        lines.extend(planned.skips)
        lines.extend(artifact.note for artifact in planned.artifacts)
    lines.append(f"recorded in {where}")
    return tuple(lines)


def render(root: Path, consent: Consent, note: str | None) -> str:
    """`--show`: the answers as they stand, one line each, and where they live."""
    root = Path(root)
    lines = []
    if not consent.set_up:
        lines.append(f"{root.resolve()}: never set up -- Manual until `samt setup` is run here")
    else:
        lines.append(f"{root.resolve()}: set up {consent.set_at}")
    lines.append(f"  mode        {consent.mode} -- {MODE_MEANING[consent.mode]}")
    lines.append(f"  run tests   {'yes' if consent.run_tests else 'no'}")
    lines.append(f"  hooks       {'yes' if consent.hooks else 'no'}")
    limit = f"${consent.daily_limit_usd:.2f} per day" if consent.daily_limit_usd is not None else "none"
    lines.append(f"  spend limit {limit}")
    if consent.paused:
        lines.append("  paused      yes -- nothing automatic until `samt resume`")
    if note is not None:
        lines.append(f"  note        {note}")
    lines.append(f"  file        {trust.path()}")
    return "\n".join(lines) + "\n"


# --- the questions --------------------------------------------------------------


def _ask_choice(ask, say, name: str, choices: tuple[str, ...], default: str) -> str:
    while True:
        answer = _read(ask, f"{name} [{'/'.join(choices)}] ({default}): ").strip().lower()
        if not answer:
            return default
        if answer in choices:
            return answer
        say(f"  one of: {', '.join(choices)}")


def _ask_yes_no(ask, say, question: str, default: bool) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        answer = _read(ask, f"{question} {hint} ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        say("  y or n")


def _ask_limit(ask, say, default: float | None) -> float:
    shown = f" ({default:.2f})" if default is not None else ""
    while True:
        answer = _read(ask, f"Daily spend limit in USD, required for Automatic{shown}: ").strip().lstrip("$")
        if not answer and default is not None:
            return default
        try:
            value = float(answer)
        except ValueError:
            say("  a number, in USD, above zero")
            continue
        if value > 0:
            return value
        say("  a number, in USD, above zero")


def _read(ask: Callable[[str], str], prompt: str) -> str:
    try:
        return ask(prompt)
    except EOFError:
        raise SetupError("no answer (end of input); nothing recorded") from None


def _ours_installed(root: Path) -> bool:
    """Is either hook Samt's own, so a "no" has something to remove?"""
    try:
        planned = hooks.plan_uninstall(root)
    except hooks.HooksError:
        return False
    return any(artifact.changed for artifact in planned.artifacts)
