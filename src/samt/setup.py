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

**Where automatic work goes is decided at a terminal, and so is its
price.** At a terminal setup records the destination -- the model, provider
and endpoint a call would go to as it runs, the project's `.env` applied
-- says it back, and seals it beside the answers; off a terminal the
recorded one is kept, whatever the environment names now. Every row,
OpenRouter included: its model id decides which vendor is forwarded the
text. The price is asked only where the provider's row sends no price
(OpenRouter's does, and `--price-in` there is refused), for that
destination. Off a terminal any price is a raise, a price of 0 included: an
agent must not be able to price its row free from its shell. At a terminal
a price of 0 is typed with a confirmation that says the limit will count
nothing -- except for a server on this machine (`loopback`), which is
priced free by default and says so. Automatic is refused without a
destination (`NEEDS_DESTINATION`) and, on a row that sends no price,
without a price (`needs_price`): protection 4's shape, "no Automatic
without a limit", with "and a way to count toward it".

No LLM anywhere in this module: it asks, records, and hands the hooks half to
`hooks.py`. `providers` is imported for the row's name and whether it sends a
price -- a table of strings, nothing of the wire.
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from samt import hooks, trust
from samt.providers import PROVIDERS, Provider
from samt.trust import MODE_MEANING, MODES, NO_LIMIT, Consent, Destination, Mode, Price

if TYPE_CHECKING:
    from samt.measure import Listing  # the list's shape alone; setup imports nothing that reaches a model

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


NEEDS_DESTINATION = (
    "Automatic mode needs a destination -- the model, provider and endpoint automatic work may go to -- "
    "and none is recorded; `samt setup` at a terminal, with the provider selected, records it"
)


def price_words(price: Price) -> str:
    """`$0.4 in / $1.6 out`: a price in a raise or a note."""
    return f"${_usd(price.input_per_million)} in / ${_usd(price.output_per_million)} out"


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
        raised.append(f"price {was} -> {price_words(price)}")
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
    offer: "Offer | None" = None,
) -> Consent:
    """Turn flags plus, at a terminal, questions into the `Consent` to save.

    Every answer a flag gave is taken as is. At a terminal the rest are asked,
    with the current answers as defaults (Enter keeps them). Without a terminal
    a missing answer keeps the current one, no flag at all is a `SetupError`
    saying what may be lowered, and any raise (`raises`) is a `SetupError`
    naming every raise at once. The hooks question is skipped in Manual and
    the limit outside Automatic.

    `provider` and `model` are what a call would go to as setup runs (the
    caller resolves them; None when nothing is selected, and `model` None
    when the environment names none -- then, at a terminal, `offer` is what
    the model question offers and `ask_model` asks it). The price is asked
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
    if price_given and (provider is None or base_url is None):
        raise SetupError(NO_WIRE)
    if price_given and provider is not None and provider.priced:
        raise SetupError(priced_row(provider))
    if price_given and model is None and not (tty and offer is not None):
        raise SetupError(NO_WIRE)  # a price is for a model, and none is named or about to be asked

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
            ask,
            say,
            "Run the project's tests when Samt checks? (the test commands FINAL_RESULT.md quotes run on this machine)",
            current.run_tests,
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

    # The destination: at a terminal, what the environment names now, said
    # back -- or, where the environment names no model, the one the person
    # picks here (`ask_model`: Enter keeps the recorded one, else takes the
    # measured default; `list` opens the provider's list); off one, the
    # recorded one, whatever the environment names -- a .env is not a
    # terminal.
    destination = current.destination
    if tty and provider is not None and base_url is not None:
        if model is None and offer is not None:
            model = ask_model(ask, say, offer)
            if model is None:
                destination = None
                say(NO_MODEL_CHOSEN)
        if model is not None:
            destination = Destination(provider=provider.name, model=model, base_url=base_url)
            say(f"Destination: automatic work goes to {destination.where}; a .env or shell naming another is refused off a terminal.")
    same = destination is not None and destination == current.destination
    price = current.price if same else None
    typed: Price | None = None
    if price_given:
        assert provider is not None and base_url is not None  # NO_WIRE above
        if model is None:
            raise SetupError(NO_WIRE)  # typed for a model, and the question left it unset
        typed = Price(input_per_million=given.price_in, output_per_million=given.price_out)  # type: ignore[arg-type]
        price = typed
    elif tty and destination is not None and provider is not None and not provider.priced:
        price = _ask_price(ask, say, provider, destination, price, required=mode == "automatic")
    elif tty and provider is not None and provider.priced:
        price = None  # the provider's figure counts here; a price typed for another destination is not this one's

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
        and destination is not None
        and not (destination.provider == "local" and loopback(destination.base_url))
    ):
        # Typed at a terminal, in words: a price of 0 is a limit that counts
        # nothing. Only a server on this machine is spared the question.
        question = f"A price of 0 means the daily limit counts nothing on {destination.where}. Keep it?"
        if not _ask_yes_no(ask, say, question, False):
            raise SetupError(FREE_NOT_CONFIRMED)

    if mode == "automatic" and tty:
        # At a terminal, where a destination and a price can be recorded:
        # Automatic is refused without them. Off one nothing can be raised,
        # so an older entry is left as it is and the gate refuses its calls.
        if destination is None:
            raise SetupError(NEEDS_DESTINATION)
        row = PROVIDERS.get(destination.provider.lower())
        if row is not None and not row.priced and price is None:
            raise SetupError(f"{needs_price(row)}; `samt setup {FLAGS['price']}` at a terminal, or choose balanced")
    try:
        return Consent(
            mode=mode,
            run_tests=run_tests,
            hooks=installed_hooks,
            daily_limit_usd=limit,
            paused=current.paused,
            destination=destination,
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
    if consent.destination is None and consent.mode == "manual":
        # Nothing runs on its own in Manual, so there is nowhere for it to
        # go: a typed run's price line names its destination each time.
        lines.append("  destination none -- not needed in Manual: every run is one you type, and its price line says where it goes")
    elif consent.destination is None:
        lines.append("  destination none -- automatic work goes nowhere until `samt setup` at a terminal records one")
    else:
        lines.append(f"  destination {consent.destination.where} -- where automatic work may go")
    if consent.price is None:
        lines.append("  price       none -- the provider's figure, where it sends one")
    elif consent.price.free:
        lines.append("  price       free ($0 in / $0 out), typed for the destination")
    else:
        lines.append(
            f"  price       ${_usd(consent.price.input_per_million)} in / ${_usd(consent.price.output_per_million)} out "
            "per million tokens, typed for the destination"
        )
    if consent.paused:
        lines.append("  paused      yes -- nothing automatic until `samt resume`")
    if note is not None:
        lines.append(f"  note        {note}")
    lines.append(f"  file        {trust.path()}")
    return "\n".join(lines) + "\n"


# --- the model question: the recorded choice, the measured default, the list ---------
#
# The default model is derived, never written (the plan):
# a row's default is the best measured standing the provider's list still
# shows, and a row with none has no default at all. So where the environment
# names no model, setup at a terminal asks: Enter keeps the model recorded
# for this project, else takes the measured default -- choosing pins it, and
# Samt never switches it on its own -- and `list` opens the provider's list
# through Samt's hard filters, cheapest first, every entry labelled not
# measured. Off a terminal nothing is chosen, never a guess.

NO_MODEL_CHOSEN = (
    "No model chosen for this project: a typed run uses the measured default where the row has one, "
    "else refuses until `samt setup` picks one or SAMT_MODEL names one; automatic work has nowhere to go."
)
PAGE = 20
"""Candidates a screen of the list shows; `more` turns the page."""
MODEL_ENV = "SAMT_MODEL"


@dataclass(frozen=True)
class Candidate:
    """One id the provider's list offers, with its price where the list
    carries one (OpenRouter's does; the others' say nothing)."""

    model: str
    price: str = ""


@dataclass(frozen=True)
class Offer:
    """What the model question offers: the model recorded for this project
    on the selected row (and when it was chosen), the measured default and
    its words, the provider's list through the filters (`candidates`), and
    why the list could not be read when it could not."""

    provider: Provider
    recorded: str | None = None
    recorded_when: str = ""
    measured: str | None = None
    measured_words: str = ""
    candidates: tuple[Candidate, ...] = ()
    unread: str = ""
    env_file: str = ".env"
    """The project's `.env` as a path the user can open (`cli.model_offer`
    resolves it), named where the question says what else can name a model."""


def candidates(listing: "Listing | None", provider: Provider) -> tuple[Candidate, ...]:
    """The provider's list through Samt's hard filters, cheapest first. On
    OpenRouter -- the one list that says so -- only ids served with
    `tools` and `tool_choice`, and none with a variant suffix (`:free`,
    `:nitro`, `:batch` are routing hints, and batch is not chat; a variant
    stays typeable through `SAMT_MODEL`), ordered by price at Samt's own
    mix, input weighted ten to one over output (what a plain call spends).
    Every other row's list carries no capabilities and no price: nothing is
    filtered, the order is by name."""
    if listing is None:
        return ()
    found: list[Candidate] = []
    if listing.tools is None:
        return tuple(Candidate(each) for each in sorted(listing.ids))
    for each in sorted(listing.ids):
        if ":" in each or not listing.shows(each):
            continue
        prices = (listing.prices or {}).get(each)
        found.append(Candidate(each, f"${_usd(prices[0])} in / ${_usd(prices[1])} out" if prices else ""))

    def cost(candidate: Candidate) -> tuple[float, str]:
        prices = (listing.prices or {}).get(candidate.model)
        return ((prices[0] * 10 + prices[1]) / 11 if prices else float("inf"), candidate.model)

    return tuple(sorted(found, key=cost))


def ask_model(ask: Callable[[str], str], say: Callable[[str], None], offer: Offer) -> str | None:
    """The model question, at a terminal. With something to keep -- the
    recorded model, else the measured default -- Enter keeps it (end of
    input too: a non-answer keeps what Samt would use anyway), an id names
    one, `list` opens the list, `none` leaves it unset. With nothing to keep,
    the list opens at once. Returns the model, or None for unset."""
    provider = offer.provider
    default = offer.recorded or offer.measured
    say(f"Model on {provider.name} for this project ({MODEL_ENV} in the shell or {offer.env_file} names one instead):")
    if offer.recorded:
        say(f"  recorded: {offer.recorded} (chosen at samt setup{offer.recorded_when})")
    if offer.measured:
        say(f"  the measured default: {offer.measured} -- {offer.measured_words}")
    if default is None:
        say(f"  nothing is chosen for this project, and nothing measured on {provider.name} names a default.")
        return _pick(ask, say, offer)
    prompt = (
        f"model [Enter keeps {default}; an id; `list` for {provider.label}'s list through samt's filters, "
        "cheapest first; `none` to leave it unset]: "
    )
    answer = _read_or_end(ask, prompt).strip()
    if not answer:
        return default
    if answer.lower() == "none":
        return None
    if answer.lower() == "list":
        return _pick(ask, say, offer)
    return answer


def _pick(ask, say, offer: Offer) -> str | None:
    """The list screen: `PAGE` candidates at a time, a number or an id picks
    one, `more` turns the page, `none` (or end of input) leaves it unset."""
    label = offer.provider.label
    if not offer.candidates:
        why = f"could not be read ({offer.unread})" if offer.unread else "holds nothing samt's filters admit"
        say(f"  {label}'s list {why}.")
        answer = _read_or_end(ask, "model [an id; `none` to leave it unset]: ").strip()
        return None if not answer or answer.lower() == "none" else answer
    priced = offer.candidates[0].price != ""
    tail = "" if priced else f"; {label} lists no price, so samt setup asks for one where the ledger needs it"
    say(f"  {label}'s list today, through samt's filters, {'cheapest first' if priced else 'by name'} -- none is measured{tail}:")
    start = 0
    while True:
        for number, candidate in enumerate(offer.candidates[start : start + PAGE], start + 1):
            say(f"  {number:>4}  {candidate.model:<44} {candidate.price}".rstrip())
        more = start + PAGE < len(offer.candidates)
        prompt = "Type a number or an id (" + (f"`more` for the next {PAGE}, " if more else "") + "`none` to leave it unset): "
        answer = _read_or_end(ask, prompt).strip()
        if not answer or answer.lower() == "none":
            return None
        if answer.lower() == "more" and more:
            start += PAGE
            continue
        if answer.isdigit() and 1 <= int(answer) <= len(offer.candidates):
            return offer.candidates[int(answer) - 1].model
        return answer


def _read_or_end(ask: Callable[[str], str], prompt: str) -> str:
    """`ask`, with end of input read as an empty answer: for the model
    question alone, where no answer keeps what Samt would use anyway."""
    try:
        return ask(prompt)
    except EOFError:
        return ""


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
    ask, say, provider: Provider, destination: Destination, current: Price | None, *, required: bool
) -> Price | None:
    """The fifth question, on a row that sends no price: two numbers for the
    destination. `current` is the recorded price when the destination is the
    recorded one (the caller drops it otherwise), and is the default; on a
    server on this machine the default is free, and said; with neither,
    Enter is no price -- unless `required` (Automatic), when a number must
    be typed. One number typed makes the other required too."""
    if current is not None:
        defaults: tuple[float | None, float | None] = (current.input_per_million, current.output_per_million)
    elif provider.name == "local" and loopback(destination.base_url):
        say(f"Price: {LOCAL_FREE}.")
        defaults = (0.0, 0.0)
    elif provider.name == "local":
        say(f"Price: {OFF_MACHINE}.")
        defaults = (None, None)
    else:
        defaults = (None, None)
    where = f"{provider.label} at {destination.base_url}" if provider.key_env is None else provider.label
    need = ", required for Automatic" if required else ""
    say(
        f"Price of {destination.model} on {where}, in USD per million tokens "
        f"({provider.label} sends none with its responses{need}):"
    )
    value_in = _ask_number(ask, say, "  input", defaults[0], required)
    if value_in is None:
        return current
    value_out = _ask_number(ask, say, "  output", defaults[1], True)
    assert value_out is not None
    return Price(input_per_million=value_in, output_per_million=value_out)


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
