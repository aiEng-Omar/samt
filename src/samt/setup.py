"""`samt setup`: the questions, asked once per project, and what the answers do.

Four answers — the mode, whether to run the project's tests, whether to install
the hooks, and a daily spend limit — and, on a provider that sends no price
with its responses, a fifth: the price, two numbers per million tokens for
the provider and model selected when setup ran, which the limit is then
counted in. Recorded by `trust.save` and read by every other command. Four
rules (docs/boundaries/consent.md):

**A terminal asks; anything else may only lower.** `interactive()` is true
only with a tty on both stdin and stdout. Without one nothing is asked and a
flag may only lower what is recorded -- a lower mode, a lower limit,
run-tests off, hooks off -- while a flag left out keeps the current answer;
raising anything (`raises`) is refused naming every raise at once, with
nothing written, because a coding agent's shell has no terminal and must not
be able to grant itself a budget. Nothing here can hang a pipe or a CI job. A
folder never set up is Manual, so CI runs nothing and spends nothing. `terminal()` is the other question -- a tty on stdin alone: did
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

**The price is a limit's input, so it is set like the limit: at a terminal,
for what is selected then.** It is asked only where the provider's row sends
no price (OpenRouter's does, and `--price-in` there is refused), and it is
for the provider and model selected when setup ran -- a dearer model under
the same numbers would make the limit count short. Off a terminal any price
is a raise, a price of 0 included: an agent must not be able to price its
row free from its shell. At a terminal a price of 0 is typed with a
confirmation that says the limit will count nothing -- except on the local
row, which is priced free by default and says so. Automatic on a row that
sends no price is refused without a price that covers it (`needs_price`):
protection 4's shape, "no Automatic without a limit", with "and a way to
count toward it".

No LLM anywhere in this module: it asks, records, and hands the hooks half to
`hooks.py`. `providers` is imported for the row's name and whether it sends a
price -- a table of strings, nothing of the wire.
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from samt import hooks, trust
from samt.providers import Provider
from samt.trust import MODE_MEANING, MODES, NO_LIMIT, Consent, Mode, Price

FLAGS = {
    "mode": "--mode manual|balanced|automatic",
    "run_tests": "--run-tests or --no-run-tests",
    "hooks": "--hooks or --no-hooks",
    "limit": "--limit USD",
    "price": "--price-in USD --price-out USD (per million tokens)",
}
"""How each answer is typed when there is no terminal to ask in."""

HOOKS_IN_MANUAL = "Manual mode has no hooks: a hook is an automatic check. Drop --hooks, or choose balanced or automatic"

BOTH_PRICES = "a price is two numbers: --price-in USD and --price-out USD, per million tokens"
PRICE_BELOW_ZERO = "a price is a number in USD per million tokens, 0 or above"
NO_WIRE = (
    "a price is for a provider and a model, and none is selected here: set a key or SAMT_PROVIDER "
    "(and SAMT_MODEL for a local server), then type the price again"
)
FREE_NOT_CONFIRMED = "a price of 0 was not confirmed; nothing recorded"
LOCAL_FREE = "a local server is priced free; --price-in and --price-out to say otherwise"
OFF_MACHINE = (
    "a server off this machine is priced like any other provider: type what it costs, "
    "or 0 to have the limit count nothing there"
)


def loopback(base_url: str) -> bool:
    """Is the server this machine? `localhost`, any 127.x address, `::1`.
    The one condition for "free by default" (found 2026-10-08: with the
    host not on the price, and free by default for the whole local row, a
    project's `.env` could point `SAMT_BASE_URL` at a remote host and have
    automatic work sent there at no counted cost). Anything else -- a name
    that merely contains `localhost`, a LAN address -- is priced by the user
    or not at all."""
    host = urlsplit(base_url).hostname or ""
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def priced_row(provider: Provider) -> str:
    """Why `--price-in` is refused on a row that sends a price."""
    return (
        f"{provider.label} sends a price with every response, so the limit is counted in its figure; "
        "--price-in and --price-out are for a provider that sends none"
    )


def needs_price(provider: Provider) -> str:
    """Why Automatic cannot be recorded on a row that sends no price until one is typed."""
    return (
        f"Automatic mode on {provider.name} needs a price to count toward the limit: {provider.label} "
        "sends none with its responses"
    )


def price_words(price: Price) -> str:
    """`$0.4 in / $1.6 out for openai gpt-4.1-mini`, the server named on the
    local row: a price in a raise or a note."""
    return f"${_usd(price.input_per_million)} in / ${_usd(price.output_per_million)} out for {price.where}"


def _usd(value: float) -> str:
    """`0.4`, `1.6`, `0.00`: enough that a small price never reads as free."""
    text = f"{value:.6f}".rstrip("0")
    return text + "00" if text.endswith(".") else text

LOWER_ONLY = (
    "not a terminal, so nothing is asked and a flag may only lower an answer -- "
    "--mode to a lower mode, --limit to a lower number, --no-run-tests, --no-hooks; "
    "a flag left out keeps the current answer -- and none was given, so nothing changed"
)
NEEDS_TERMINAL = "raising consent needs a terminal (a redirected stdin or stdout counts as none)"


def raises(
    current: Consent,
    *,
    mode: Mode,
    run_tests: bool,
    hooks: bool,
    limit: float | None,
    price: Price | None = None,
) -> list[str]:
    """Every way the answers would raise consent over `current`, named:
    a higher mode, a limit above the recorded one (or one where there was
    none), run-tests off -> on, hooks off -> on, and any price that is not
    the recorded one -- lower, higher or zero: a price is what the limit
    counts in, so every change to it is the limit's and needs a terminal.
    `limit` and `price` are the flags as given -- None means not given,
    never a lowering. Off a terminal any entry here is a refusal: a coding
    agent's shell has no terminal and must not be able to grant itself a
    budget, or price its row free. Equal answers are not a raise."""
    raised: list[str] = []
    if MODES.index(mode) > MODES.index(current.mode):
        raised.append(f"mode {current.mode} -> {mode}")
    if limit is not None and (current.daily_limit_usd is None or limit > current.daily_limit_usd):
        was = "none" if current.daily_limit_usd is None else f"{current.daily_limit_usd:.2f}"
        raised.append(f"limit {was} -> {limit:.2f}")
    if run_tests and not current.run_tests:
        raised.append("run-tests off -> on")
    if hooks and not current.hooks:
        raised.append("hooks off -> on")
    if price is not None and price != current.price:
        was = "none" if current.price is None else price_words(current.price)
        now = f"${_usd(price.input_per_million)} in / ${_usd(price.output_per_million)} out"
        if current.price is None or current.price.where != price.where:
            now += f" for {price.where}"
        raised.append(f"price {was} -> {now}")
    return raised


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
    price_in: float | None = None
    price_out: float | None = None

    @property
    def any(self) -> bool:
        return any(
            value is not None
            for value in (self.mode, self.run_tests, self.hooks, self.limit, self.price_in, self.price_out)
        )


def resolve(
    current: Consent,
    given: Answers,
    *,
    tty: bool,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
    provider: Provider | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> Consent:
    """Turn flags plus, at a terminal, questions into the `Consent` to save.

    Every answer a flag gave is taken as is. At a terminal the rest are asked,
    with the current answers as defaults (Enter keeps them). Without a terminal
    a missing answer keeps the current one, no flag at all is a `SetupError`
    saying what may be lowered, and any raise (`raises`) is a `SetupError`
    naming every raise at once. The hooks question is skipped in Manual and
    the limit outside Automatic.

    `provider` and `model` are what a call would go to as setup runs (the
    caller resolves them; None when nothing is selected). The price is asked
    only on a row that sends none, for that provider and model, and in
    Automatic it is required; Enter with no price to keep is none. Off a
    terminal the recorded price is kept as it is, whatever the row.
    """
    if not tty and not given.any:
        raise SetupError(LOWER_ONLY)
    if (given.price_in is None) != (given.price_out is None):
        raise SetupError(BOTH_PRICES)
    price_given = given.price_in is not None and given.price_out is not None
    if price_given and (given.price_in < 0 or given.price_out < 0):  # type: ignore[operator]
        raise SetupError(PRICE_BELOW_ZERO)
    if price_given and (provider is None or model is None or base_url is None):
        raise SetupError(NO_WIRE)
    if price_given and provider is not None and provider.priced:
        raise SetupError(priced_row(provider))

    if given.mode is not None:
        mode = given.mode
    elif tty:
        say("Mode -- how much Samt does on its own:")
        for candidate in MODES:
            say(f"  {candidate:<10} {MODE_MEANING[candidate]}")
        mode = _ask_choice(ask, say, "mode", MODES, current.mode)
    else:
        mode = current.mode

    if given.run_tests is not None:
        run_tests = given.run_tests
    elif tty:
        run_tests = _ask_yes_no(
            ask, say, "Run the project's tests when Samt checks (test_passes evidence)?", current.run_tests
        )
    else:
        run_tests = current.run_tests

    if given.hooks is not None:
        if mode == "manual" and given.hooks:
            raise SetupError(HOOKS_IN_MANUAL)
        installed_hooks = given.hooks and mode != "manual"
    elif mode == "manual":
        if tty:
            say("Hooks: not asked in Manual mode -- a hook is an automatic check.")
        installed_hooks = False
    elif tty:
        installed_hooks = _ask_yes_no(
            ask, say, "Install the git pre-commit and Claude Code Stop hooks (free checks)?", current.hooks
        )
    else:
        installed_hooks = current.hooks

    limit: float | None = None
    if mode == "automatic":
        if given.limit is not None:
            limit = given.limit
        elif tty:
            limit = _ask_limit(ask, say, current.daily_limit_usd)
        else:
            limit = current.daily_limit_usd
    elif given.limit is not None:
        limit = given.limit  # kept on the entry; it only gates Automatic
    elif not tty:
        limit = current.daily_limit_usd  # a flag left out keeps the answer

    price = current.price
    typed: Price | None = None
    if price_given:
        assert provider is not None and model is not None and base_url is not None  # NO_WIRE above
        typed = Price(
            provider=provider.name,
            model=model,
            base_url=base_url,
            input_per_million=given.price_in,  # type: ignore[arg-type]
            output_per_million=given.price_out,  # type: ignore[arg-type]
        )
        price = typed
    elif tty and provider is not None and model is not None and base_url is not None and not provider.priced:
        price = _ask_price(ask, say, provider, model, base_url, current.price, required=mode == "automatic")

    if not tty:
        # The one rule of a process with no terminal: it may lower and never
        # raise, and it hears every raise at once, on the answers as given --
        # before `Consent` can turn "automatic without a limit" into a
        # different complaint.
        raised = raises(current, mode=mode, run_tests=run_tests, hooks=installed_hooks, limit=given.limit, price=typed)
        if raised:
            raise SetupError(f"{NEEDS_TERMINAL}: {', '.join(raised)}; run `samt setup` at a terminal")
    elif (
        price is not None
        and price != current.price
        and price.free
        and not (price.provider == "local" and loopback(price.base_url))
    ):
        # Typed at a terminal, in words: a price of 0 is a limit that counts
        # nothing. Only a server on this machine is spared the question.
        if not _ask_yes_no(ask, say, f"A price of 0 means the daily limit counts nothing on {price.where}. Keep it?", False):
            raise SetupError(FREE_NOT_CONFIRMED)

    if mode == "automatic" and provider is not None and model is not None and not provider.priced:
        if price is None or not price.covers(provider.name, model, base_url):
            raise SetupError(
                f"{needs_price(provider)}; `samt setup {FLAGS['price']}` at a terminal, or choose balanced"
            )
    try:
        return Consent(
            mode=mode,
            run_tests=run_tests,
            hooks=installed_hooks,
            daily_limit_usd=limit,
            paused=current.paused,
            price=price,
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
    if consent.price is None:
        lines.append("  price       none -- the provider's figure, where it sends one")
    elif consent.price.free:
        lines.append(f"  price       free ($0 in / $0 out), typed for {consent.price.where}")
    else:
        lines.append(
            f"  price       ${_usd(consent.price.input_per_million)} in / ${_usd(consent.price.output_per_million)} out "
            f"per million tokens, typed for {consent.price.where}"
        )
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


def _ask_price(
    ask, say, provider: Provider, model: str, base_url: str, current: Price | None, *, required: bool
) -> Price | None:
    """The fifth question, on a row that sends no price: two numbers for
    `model` on `provider` at `base_url`. The recorded price is the default
    when it covers this endpoint; on the local row the default is free, and
    said; with neither, Enter is no price -- unless `required` (Automatic),
    when a number must be typed. One number typed makes the other required
    too."""
    covering = current if current is not None and current.covers(provider.name, model, base_url) else None
    if covering is not None:
        defaults: tuple[float | None, float | None] = (covering.input_per_million, covering.output_per_million)
    elif provider.name == "local" and loopback(base_url):
        say(f"Price: {LOCAL_FREE}.")
        defaults = (0.0, 0.0)
    elif provider.name == "local":
        say(f"Price: {OFF_MACHINE}.")
        defaults = (None, None)
    else:
        defaults = (None, None)
    where = f"{provider.label} at {base_url}" if provider.key_env is None else provider.label
    need = ", required for Automatic" if required else ""
    say(f"Price of {model} on {where}, in USD per million tokens ({provider.label} sends none with its responses{need}):")
    value_in = _ask_number(ask, say, "  input", defaults[0], required)
    if value_in is None:
        return current
    value_out = _ask_number(ask, say, "  output", defaults[1], True)
    assert value_out is not None
    return Price(
        provider=provider.name, model=model, base_url=base_url, input_per_million=value_in, output_per_million=value_out
    )


def _ask_number(ask, say, label: str, default: float | None, required: bool) -> float | None:
    shown = f" ({default:.2f})" if default is not None else ""
    while True:
        answer = _read(ask, f"{label}{shown}: ").strip().lstrip("$")
        if not answer:
            if default is not None:
                return default
            if not required:
                return None
            say(f"  {PRICE_BELOW_ZERO}")
            continue
        try:
            value = float(answer)
        except ValueError:
            say(f"  {PRICE_BELOW_ZERO}")
            continue
        if value >= 0:
            return value
        say(f"  {PRICE_BELOW_ZERO}")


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
