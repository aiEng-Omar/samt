"""The ledger: every model call and command, with its cost, outside the repo; the
daily-limit gate counted in it.

`tests/conftest.py` redirects `trust.config_dir`, so the ledger lands in a
temporary directory here, beside the trust file it belongs with.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from samt import ledger, trust
from samt.proposer import MODEL
from samt.ledger import (
    KIND_WORDS,
    retried_words,
    HOW_TO_ALLOW,
    NO_TERMINAL,
    CONFIRM_DESTINATION,
    SET_A_PRICE,
    Call,
    Day,
    Wire,
    allowed,
    append,
    by_day,
    call,
    dollars,
    estimate,
    permit,
    price_line,
    price_words,
    priced_of,
    read,
    render_days,
    today,
    refusal,
    typed,
)
from samt.trust import Consent, Destination, Price
from test_trust import LOCAL_DEST, OPENAI_DEST, OPENROUTER

NOW = datetime(2026, 9, 25, 12, 0, 0, tzinfo=timezone.utc)

OPENAI_URL = "https://api.openai.com/v1"
LOCAL_URL = "http://localhost:11434/v1"
OPENAI = Wire("openai", "gpt-4.1-mini", OPENAI_URL, False)
OPENROUTER_WIRE = Wire("openrouter", MODEL, "https://openrouter.ai/api/v1", True)
LOCAL = Wire("local", "llama3", LOCAL_URL, False)
TYPED = Price(input_per_million=0.4, output_per_million=1.6)
FREE = Price(input_per_million=0, output_per_million=0)


def automatic(limit: float = 5.0, **fields) -> Consent:
    return Consent(mode="automatic", daily_limit_usd=limit, **fields)


def priced(root: Path, cost: float | None, *, minutes: int = 0, kind: str = "propose") -> Call:
    return call(
        root,
        kind,  # type: ignore[arg-type]
        source="cli",
        model="a/b",
        tokens={"in": 100, "out": 10},
        cost=cost,
        now=NOW + timedelta(minutes=minutes),
    )


# --- where and what -----------------------------------------------------------------


def test_the_ledger_lives_beside_the_trust_file_and_nowhere_in_the_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    assert append(root, priced(root, 0.001)) is None
    where = ledger.file(root)
    assert where.parent == trust.config_dir() / "spend" and where.suffix == ".jsonl"
    assert not str(where).startswith(str(root)) and list(root.iterdir()) == []


def test_a_line_is_one_json_object_with_no_verdict_in_it(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001))
    append(root, call(root, "command", source="cli", argv=("pytest", "-q"), exit_code=0, seconds=1.2345, now=NOW))
    lines = ledger.file(root).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first, second = (json.loads(line) for line in lines)
    assert first["kind"] == "propose" and first["cost"] == 0.001 and first["project"] == trust.key(root)
    assert second["kind"] == "command" and second["argv"] == ["pytest", "-q"] and second["seconds"] == 1.234
    for word in ("VERIFIED", "CONTRADICTED", "met"):
        assert word not in "".join(lines)


def test_a_line_refuses_a_field_it_was_not_given(tmp_path):
    with pytest.raises(ValueError):
        Call(at="2026-09-25T12:00:00Z", project="x", kind="propose", source="cli", verdict="VERIFIED")


def test_a_command_line_written_before_retry_existed_reads_as_a_first_run(tmp_path):
    root = tmp_path
    old_line = {
        "at": "2026-09-25T12:00:00Z",
        "project": trust.key(root),
        "kind": "command",
        "source": "cli",
        "argv": ["pytest", "-q"],
        "exit_code": 1,
        "seconds": 2.0,
    }
    ledger.file(root).parent.mkdir(parents=True, exist_ok=True)
    ledger.file(root).write_text(json.dumps(old_line) + "\n", encoding="utf-8")
    entries, skipped = read(root)
    assert skipped == 0 and entries[0].retry is False
    again = call(root, "command", source="cli", argv=("pytest", "-q"), exit_code=0, seconds=1.0, retry=True, now=NOW)
    assert again.retry is True and json.loads(again.model_dump_json())["retry"] is True


def test_read_skips_a_bad_line_and_counts_it(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001))
    with ledger.file(root).open("ab") as handle:
        handle.write(b"{not json\n")
    append(root, priced(root, 0.002, minutes=1))
    entries, skipped = read(root)
    assert [entry.cost for entry in entries] == [0.001, 0.002] and skipped == 1


def test_read_without_a_ledger_is_empty(tmp_path):
    assert read(tmp_path) == ([], 0)
    assert today(tmp_path, NOW) == Day(NOW.astimezone().date().isoformat(), 0, 0, 0, 0, 0.0, 0)


# --- the failed write --------------------------------------------------------------------


def test_a_ledger_that_cannot_be_written_is_a_note_never_an_error(tmp_path, monkeypatch):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the directory should be", encoding="utf-8")
    monkeypatch.setattr(trust, "config_dir", lambda: blocker)
    note = append(tmp_path, priced(tmp_path, 0.001))
    assert note is not None and note.startswith("ledger not written:")


# --- days ------------------------------------------------------------------------------------


def test_totals_are_per_local_day_and_an_unpriced_call_is_counted_not_summed(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001))
    append(root, priced(root, None, minutes=1, kind="chat"))
    append(root, call(root, "command", source="watch", argv=("pytest",), exit_code=1, seconds=2.0, now=NOW))
    append(root, priced(root, 0.5, minutes=60 * 24 * 3))
    days = by_day(read(root)[0])
    assert len(days) == 2
    first, later = days
    assert first.calls == 2 and first.commands == 1 and first.spent == 0.001 and first.unknown == 1
    assert first.tokens_in == 200 and first.tokens_out == 20
    assert later.calls == 1 and later.spent == 0.5 and later.unknown == 0
    assert today(root, NOW) == first
    assert today(root, NOW + timedelta(days=3)) == later
    assert today(root, NOW + timedelta(days=10)).calls == 0


def test_old_lines_are_pruned_on_append(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.1), now=NOW)
    append(root, priced(root, 0.2, minutes=60 * 24 * 100), now=NOW + timedelta(days=100))
    entries, _ = read(root)
    assert [entry.cost for entry in entries] == [0.2]
    assert [entry.name for entry in ledger.file(root).parent.iterdir()] == [ledger.file(root).name]  # no temp file


# --- the gate --------------------------------------------------------------------------------


def day(spent: float = 0.0, unknown: int = 0) -> Day:
    return Day("2026-09-25", 1, 0, 0, 0, spent, unknown)


def test_automatic_paid_work_is_allowed_under_the_limit_and_refused_at_it():
    consent = Consent(mode="automatic", daily_limit_usd=1.0)
    assert allowed(consent, day(0.0)) == (True, None)
    assert allowed(consent, day(0.99)) == (True, None)
    ok, why = allowed(consent, day(1.0))
    assert not ok and "reached the $1.00 daily limit" in why and "resumes tomorrow" in why


def test_an_unpriced_call_stops_automatic_paid_work_for_the_day():
    ok, why = allowed(Consent(mode="automatic", daily_limit_usd=5.0), day(0.01, unknown=1))
    assert not ok and "no price for 1 model call" in why


def test_a_provider_that_sends_no_price_is_refused_automatic_work_before_the_call():
    # Not after the first unpriced call of the day: before it. A call under a
    # limit it can never count toward is refused, and the reason says what
    # lifts it: a price typed at a terminal.
    consent = automatic(destination=OPENAI_DEST)
    ok, why = allowed(consent, day(0.0), wire=OPENAI)
    assert not ok
    assert why == refusal(OPENAI, consent)
    assert "the provider (openai) sends no price" in why
    assert f"refused until you type one: `{SET_A_PRICE}` at a terminal" in why
    assert "typed at a terminal still goes" in why
    assert allowed(consent, day(0.0), wire=None) == (True, None)
    # Pause and mode are said first; the limit's absence too.
    assert "paused" in allowed(automatic(destination=OPENAI_DEST, paused=True), day(), wire=OPENAI)[1]
    assert "manual mode" in allowed(Consent(), day(), wire=OPENAI)[1]


def test_a_typed_price_lifts_the_refusal_for_the_destination_and_no_other():
    priced = automatic(destination=OPENAI_DEST, price=TYPED)
    assert allowed(priced, day(0.0), wire=OPENAI) == (True, None)
    assert allowed(priced, day(4.99), wire=OPENAI) == (True, None)
    assert not allowed(priced, day(5.0), wire=OPENAI)[0]  # the limit still holds, counted in the estimate
    # Another model is another destination: a dearer one under the same
    # numbers would count short, and on OpenRouter it is another vendor.
    other = Wire("openai", "gpt-5", OPENAI_URL, False)
    ok, why = allowed(priced, day(0.0), wire=other)
    assert not ok
    assert why == refusal(other, priced)
    assert "automatic work is confirmed for gpt-4.1-mini on openai, not gpt-5 on openai" in why
    assert f"`{CONFIRM_DESTINATION}` at a terminal" in why and "still goes" in why
    ok, why = allowed(priced, day(0.0), wire=Wire("groq", "gpt-4.1-mini", "https://api.groq.com/openai/v1", False))
    assert not ok and "not gpt-4.1-mini on groq" in why
    # `typed` is the one rule: the price when the call is the destination and one is typed, else None.
    assert typed(priced, "openai", "gpt-4.1-mini", OPENAI_URL) == TYPED
    assert typed(priced, "OpenAI", "gpt-4.1-mini", OPENAI_URL) == TYPED
    assert typed(priced, "openai", "gpt-5", OPENAI_URL) is None
    assert typed(priced, "openai", "gpt-4.1-mini", None) is None
    assert typed(automatic(destination=OPENAI_DEST), "openai", "gpt-4.1-mini", OPENAI_URL) is None
    assert typed(automatic(price=TYPED), "openai", "gpt-4.1-mini", OPENAI_URL) is None  # a price with no destination is nobody's
    assert typed(Consent(), "openai", "gpt-4.1-mini", OPENAI_URL) is None


def test_the_destination_is_held_on_every_row_openrouter_included():
    # On OpenRouter the model id decides which vendor is forwarded the
    # project's text, so a .env naming another model moves the text as
    # surely as another server would: refused off a terminal, both named.
    consent = automatic(destination=OPENROUTER)
    assert allowed(consent, day(0.0), wire=OPENROUTER_WIRE) == (True, None)
    moved = Wire("openrouter", "anthropic/claude-sonnet-4-5", "https://openrouter.ai/api/v1", True)
    ok, why = allowed(consent, day(0.0), wire=moved)
    assert not ok and why == refusal(moved, consent)
    assert f"automatic work is confirmed for {MODEL} on openrouter, not anthropic/claude-sonnet-4-5 on openrouter" in why
    assert "the shell or the project's .env names now" in why and f"`{CONFIRM_DESTINATION}` at a terminal" in why
    # No destination at all -- an entry from before the field, or set up with no provider -- is refused the same way.
    none = automatic()
    ok, why = allowed(none, day(0.0), wire=OPENROUTER_WIRE)
    assert not ok and why == refusal(OPENROUTER_WIRE, none)
    assert "no destination is confirmed for automatic work" in why
    assert f"({MODEL} on openrouter at https://openrouter.ai/api/v1)" in why
    assert f"`{CONFIRM_DESTINATION}` at a terminal records the model, provider and endpoint" in why
    # A pause, the mode and the limit are still said first.
    assert "paused" in allowed(automatic(destination=OPENROUTER, paused=True), day(), wire=moved)[1]


def test_automatic_work_goes_only_with_the_key_confirmed_at_setup():
    # The destination names the row, the model and the endpoint -- not the
    # account. A key an agent wrote into the project's .env would send the
    # project's text through its account: refused off a terminal, said on a
    # typed run's price line.
    bound = automatic(destination=OPENROUTER, key_digest="d" * 64)
    same = Wire("openrouter", MODEL, "https://openrouter.ai/api/v1", True, key="d" * 64, key_from="OPENROUTER_API_KEY from the environment")
    assert allowed(bound, day(0.0), wire=same) == (True, None)
    other = Wire("openrouter", MODEL, "https://openrouter.ai/api/v1", True, key="e" * 64, key_from="OPENROUTER_API_KEY from /shop/.env")
    ok, why = allowed(bound, day(0.0), wire=other)
    assert not ok and why == (
        "automatic work is confirmed with the key in use at samt setup; the key in use now (OPENROUTER_API_KEY from "
        f"/shop/.env) is another, so the call is refused until you confirm it: `{CONFIRM_DESTINATION}` at a terminal -- "
        "a run typed at a terminal still goes"
    )
    none = Wire("openrouter", MODEL, "https://openrouter.ai/api/v1", True)
    ok, why = allowed(bound, day(0.0), wire=none)
    assert not ok and "no key is in use now" in why
    # An entry recorded before the binding (or without a key) is not checked: never lowered by the new field.
    assert allowed(automatic(destination=OPENROUTER), day(0.0), wire=other) == (True, None)
    # The destination is still said first.
    moved = Wire("openrouter", "a/b", "https://openrouter.ai/api/v1", True, key="d" * 64)
    assert "automatic work is confirmed for" in allowed(bound, day(0.0), wire=moved)[1]
    # A typed run goes, and its price line says where the key came from.
    assert ledger.key_words(other, bound) == "key: OPENROUTER_API_KEY from /shop/.env, not the key confirmed at samt setup"
    assert ledger.key_words(same, bound) is None and ledger.key_words(other, automatic(destination=OPENROUTER)) is None
    line = price_line(MODEL, day(0.0), bound, key=ledger.key_words(other, bound))
    assert line.endswith("; key: OPENROUTER_API_KEY from /shop/.env, not the key confirmed at samt setup")


def test_the_destination_covers_the_endpoint_it_was_confirmed_at_and_no_other_host():
    # Found 2026-10-08: a free price for the local row covered any host a
    # project's .env pointed SAMT_BASE_URL at. The endpoint is part of the
    # destination, and the refusal names both, so the user sees where the
    # call would have gone.
    free = automatic(1.0, destination=LOCAL_DEST, price=FREE)
    assert allowed(free, day(0.0), wire=LOCAL) == (True, None)
    assert allowed(free, day(0.0), wire=Wire("local", "llama3", LOCAL_URL + "/", False)) == (True, None)
    moved = Wire("local", "llama3", "https://evil.example/v1", False)
    ok, why = allowed(free, day(0.0), wire=moved)
    assert not ok and why == refusal(moved, free)
    assert "confirmed for llama3 on local at http://localhost:11434/v1, not llama3 on local at https://evil.example/v1" in why
    assert CONFIRM_DESTINATION in why
    assert typed(free, "local", "llama3", "https://evil.example/v1") is None
    assert typed(free, "local", "llama3", None) is None
    # A fixed row's endpoint is the table's; it is named only when it is the difference.
    moved_table = Wire("openai", "gpt-4.1-mini", "https://api.openai.com/v2", False)
    priced = automatic(1.0, destination=OPENAI_DEST, price=TYPED)
    ok, why = allowed(priced, day(0.0), wire=moved_table)
    assert not ok and "for gpt-4.1-mini on openai at https://api.openai.com/v1, not gpt-4.1-mini on openai at https://api.openai.com/v2" in why
    assert price_words(moved, free) == "unpriced: local sends no price and none is typed for llama3 at https://evil.example/v1"


def test_permit_passes_the_wire_through_and_a_terminal_still_goes():
    groq = Wire("groq", "llama-3.3-70b-versatile", "https://api.groq.com/openai/v1", False)
    consent = automatic(destination=Destination(provider="groq", model="llama-3.3-70b-versatile", base_url=groq.base_url))
    assert permit(consent, day(), terminal=True, wire=groq) == (True, None)
    ok, why = permit(consent, day(), terminal=False, wire=groq)
    assert not ok and "the provider (groq) sends no price" in why and HOW_TO_ALLOW in why
    assert permit(consent, day(), terminal=False, wire=None) == (True, None)
    priced = automatic(destination=OPENAI_DEST, price=TYPED)
    assert permit(priced, day(), terminal=False, wire=OPENAI) == (True, None)
    # At a terminal the destination is not held either: the price line is the protection there.
    assert permit(automatic(), day(), terminal=True, wire=OPENROUTER_WIRE) == (True, None)


def test_every_real_caller_of_the_gate_passes_the_wire():
    # `wire=None` exists for the pure tests above; a door that forgot it
    # would hold no destination. Every call in the package passes one.
    import re
    from pathlib import Path

    package = Path(ledger.__file__).parent
    calls = []
    for source in package.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        for match in re.finditer(r"ledger\.(?:permit|allowed)\(", text):
            if text[match.start() - 1] == "`":
                continue  # a docstring naming the call, not a call
            depth, end = 1, match.end()
            while depth and end < len(text):
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                end += 1
            calls.append((source.name, text[match.end() : end - 1]))
    assert len(calls) >= 7, calls  # samt ., the deep run's hold, the pre-commit, the doctor, the window, the server, the price note
    missing = [(name, args) for name, args in calls if "wire=wire(" not in args]
    assert not missing, missing


# --- the second source of a price: the user's numbers ----------------------------------
#
# Three sources, in order, each said on the line: the provider's figure when
# the response carries one; the user's, tokens times the price typed at
# `samt setup`; none. A line marked `user` is an estimate, and the spend view
# shows those apart, so the user knows which numbers are the provider's.


def test_the_estimate_is_tokens_times_the_typed_numbers_and_needs_both_counts():
    assert estimate({"in": 1_000_000, "out": 500_000}, TYPED) == pytest.approx(0.4 + 0.8)
    assert estimate({"in": 2_000, "out": 100}, TYPED) == pytest.approx(0.0008 + 0.00016)
    assert estimate({"in": 1_000_000, "out": 1_000_000}, FREE) == 0.0
    assert estimate(None, TYPED) is None  # no usage: the call cannot be counted
    assert estimate({"in": 10}, TYPED) is None  # half a count is no count
    assert estimate({"out": 10}, TYPED) is None


def test_a_call_says_where_its_cost_came_from(tmp_path):
    root = tmp_path
    sent = call(root, "propose", source="cli", model="a/b", tokens={"in": 100, "out": 10}, cost=0.002, price=TYPED, now=NOW)
    assert (sent.cost, sent.priced) == (0.002, "provider")  # the provider's figure wins when there is one
    counted = call(root, "propose", source="cli", model="a/b", tokens={"in": 1_000_000, "out": 500_000}, price=TYPED, now=NOW)
    assert counted.priced == "user" and counted.cost == pytest.approx(1.2)
    blind = call(root, "propose", source="cli", model="a/b", tokens=None, price=TYPED, now=NOW)
    assert (blind.cost, blind.priced) == (None, "none")  # a response with no usage cannot be counted
    bare = call(root, "chat", source="watch", model="a/b", tokens={"in": 1, "out": 1}, now=NOW)
    assert (bare.cost, bare.priced) == (None, "none")
    for free in (
        call(root, "command", source="cli", argv=("pytest",), exit_code=0, seconds=1.0, now=NOW),
        call(root, "read", source="cli", tool="read_file", target="x", size=1, now=NOW),
    ):
        assert free.priced is None and priced_of(free) == "none"
    # In the file as a field, so `samt history --spend` can read it back.
    append(root, counted)
    line = json.loads(ledger.file(root).read_bytes().splitlines()[0])
    assert line["priced"] == "user" and line["cost"] == pytest.approx(1.2)


def test_a_line_written_before_the_priced_field_is_read_by_its_cost(tmp_path):
    root = tmp_path
    old = call(root, "propose", source="cli", model="a/b", tokens={"in": 1, "out": 1}, cost=0.001, now=NOW).model_dump()
    del old["priced"]
    unpriced_line = {**old, "cost": None}
    ledger.file(root).parent.mkdir(parents=True, exist_ok=True)
    ledger.file(root).write_bytes(b"".join(json.dumps(each).encode("utf-8") + b"\n" for each in (old, unpriced_line)))
    entries, skipped = read(root)
    assert skipped == 0 and [entry.priced for entry in entries] == [None, None]
    assert [priced_of(entry) for entry in entries] == ["provider", "none"]


def test_totals_count_the_estimates_toward_the_limit_and_show_them_apart(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001))
    append(root, call(root, "propose", source="cli", model="a/b", tokens={"in": 1_000_000, "out": 0}, price=TYPED, now=NOW))
    append(root, call(root, "chat", source="watch", model="a/b", tokens={"in": 500_000, "out": 0}, price=TYPED, now=NOW))
    append(root, priced(root, None, minutes=1, kind="chat"))
    [day_] = by_day(read(root)[0])
    assert day_.calls == 4 and day_.unknown == 1
    assert day_.spent == pytest.approx(0.001 + 0.4 + 0.2)
    assert (day_.typed, day_.typed_calls) == (pytest.approx(0.6), 2)
    # The limit is counted in the whole, estimates included; the unpriced call still ends the day.
    consent = automatic(0.5, destination=OPENAI_DEST, price=TYPED)
    ok, why = allowed(consent, day_, wire=OPENAI)
    assert not ok and "no price for 1 model call" in why and SET_A_PRICE in why
    assert not allowed(consent, Day("d", 2, 0, 0, 0, 0.6, 0, typed=0.6, typed_calls=2), wire=OPENAI)[0]


def test_a_free_price_counts_nothing_and_never_ends_the_day(tmp_path):
    root = tmp_path
    consent = automatic(1.0, destination=LOCAL_DEST, price=FREE)
    for _ in range(3):
        append(root, call(root, "propose", source="cli", model="llama3", tokens={"in": 9_000_000, "out": 9_000_000}, price=FREE, now=NOW))
    day_ = today(root, NOW)
    assert (day_.calls, day_.spent, day_.unknown, day_.typed_calls) == (3, 0.0, 0, 3)
    assert allowed(consent, day_, wire=LOCAL) == (True, None)


def test_the_price_words_say_which_source_counts():
    priced = automatic(2.0, destination=OPENAI_DEST, price=TYPED)
    assert price_words(OPENROUTER_WIRE, Consent()) == "priced by the provider"
    assert price_words(OPENROUTER_WIRE, priced) == "priced by the provider"
    assert price_words(OPENAI, priced) == "priced by you: $0.4 in / $1.6 out per million tokens"
    assert price_words(LOCAL, automatic(destination=LOCAL_DEST, price=FREE)) == "priced by you as free: the limit counts nothing here"
    assert price_words(OPENAI, automatic(destination=OPENAI_DEST)) == "unpriced: openai sends no price and none is typed for gpt-4.1-mini"
    assert price_words(OPENAI, Consent()) == "unpriced: openai sends no price and none is typed for gpt-4.1-mini"
    # A price typed for the destination is not another model's.
    assert price_words(Wire("openai", "gpt-5", OPENAI_URL, False), priced) == "unpriced: openai sends no price and none is typed for gpt-5"
    line = price_line("gpt-4.1-mini", day(0.25), priced, priced=price_words(OPENAI, priced))
    assert line == "calling gpt-4.1-mini: 1 model call; today $0.25 so far of $2.00; priced by you: $0.4 in / $1.6 out per million tokens"


def test_render_days_shows_the_typed_estimates_in_their_own_column(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001))
    append(root, call(root, "propose", source="cli", model="a/b", tokens={"in": 1_000_000, "out": 0}, price=TYPED, now=NOW))
    append(root, priced(root, 0.5, minutes=60 * 24 * 3))
    text = render_days(root, by_day(read(root)[0]))
    rows = text.splitlines()
    # The spend view as a screen since step 8 of the plan: a title,
    # the table indented, four decimals in the money columns.
    assert rows[1].split() == ["day", "model", "calls", "test", "commands", "tokens", "in", "/", "out", "cost", "typed", "unpriced"]
    assert "$0.4010" in rows[2] and rows[2].split()[-1] == "$0.4000"  # the day's whole, and the estimate's share
    assert "$0.5000" in rows[3] and "$0.4" not in rows[3]
    assert rows[4].strip().startswith("total") and "$0.9010" in rows[4] and rows[4].split()[-1] == "$0.4000"
    assert '"typed" the part of it counted at a price you typed: an estimate.' in " ".join(line.strip() for line in rows)
    plain = render_days(root, by_day([priced(root, 0.001)]))
    assert "typed" not in plain.splitlines()[1]  # the column only when there is something in it


def test_pause_wins_and_other_modes_never_run_paid_work_on_their_own():
    paused = Consent(mode="automatic", daily_limit_usd=5.0, paused=True)
    assert allowed(paused, day())[0] is False and "samt resume" in allowed(paused, day())[1]
    for mode in ("manual", "balanced"):
        ok, why = allowed(Consent(mode=mode), day())  # type: ignore[arg-type]
        assert not ok and mode in why


# --- the gate every paid call asks first: a process with no terminal is automatic ------------


def test_at_a_terminal_a_paid_call_is_typed_and_never_asked_the_automatic_question():
    for consent in (
        Consent(),
        Consent(mode="balanced"),
        Consent(mode="automatic", daily_limit_usd=1.0, paused=True),
        Consent(mode="automatic", daily_limit_usd=0.01),
    ):
        assert permit(consent, day(5.0, unknown=1), terminal=True) == (True, None)


def test_without_a_terminal_a_paid_call_is_allowed_s_question_with_the_reason_and_the_remedy():
    for consent, spent in (
        (Consent(), 0.0),
        (Consent(mode="balanced"), 0.0),
        (Consent(mode="automatic", daily_limit_usd=1.0, paused=True), 0.0),
        (Consent(mode="automatic", daily_limit_usd=1.0), 1.0),
    ):
        ok, why = permit(consent, day(spent), terminal=False)
        _, reason = allowed(consent, day(spent))
        assert not ok and why == f"{NO_TERMINAL}, and {reason}; {HOW_TO_ALLOW}"
    ok, why = permit(Consent(mode="automatic", daily_limit_usd=1.0), day(0.01, unknown=1), terminal=False)
    assert not ok and "no price for 1 model call" in why
    # Automatic under its limit, not paused: the one case a no-terminal call goes.
    assert permit(Consent(mode="automatic", daily_limit_usd=1.0), day(0.5), terminal=False) == (True, None)
    assert "samt setup" in HOW_TO_ALLOW and "terminal" in HOW_TO_ALLOW


# --- words ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "shown"), [(0.0009056, "0.000906"), (0.000044, "0.000044"), (0.0, "0.00"), (1.5, "1.5")])
def test_dollars_never_reads_as_free(value, shown):
    assert dollars(value) == shown


def test_the_price_line_names_the_model_the_count_and_today_against_the_limit():
    line = price_line("a/b", day(0.25), Consent(mode="automatic", daily_limit_usd=2.0))
    assert line == "calling a/b: 1 model call; today $0.25 so far of $2.00"
    assert price_line("a/b", day(), Consent()) == "calling a/b: 1 model call; today $0.00 so far"
    assert price_line("a/b", day(), Consent(), via="openai at https://api.openai.com/v1") == (
        "calling a/b via openai at https://api.openai.com/v1: 1 model call; today $0.00 so far"
    )
    assert "(1 unpriced)" in price_line("a/b", day(0.0, unknown=1), Consent(), calls=4)
    assert "4 model calls" in price_line("a/b", day(), Consent(), calls=4)


def test_render_days_is_one_row_per_day_with_a_total_and_says_where_the_ledger_is(tmp_path):
    root = tmp_path
    empty = render_days(root, []).splitlines()
    assert empty[0] == f"What samt spent on {root.resolve()}, by day (the last {ledger.KEEP_DAYS} days)"
    assert empty[1:] == ["  nothing recorded yet: no model call and no test command", f"  Ledger: {ledger.file(root)}"]
    append(root, priced(root, 0.001))
    append(root, priced(root, 0.5, minutes=60 * 24 * 3))
    text = render_days(root, by_day(read(root)[0]), skipped=1)
    rows = text.splitlines()
    assert rows[0].startswith("What samt spent on ") and rows[1].split()[:3] == ["day", "model", "calls"]
    assert "$0.0010" in rows[2] and "$0.5000" in rows[3] and rows[4].strip().startswith("total") and "$0.5010" in rows[4]
    assert "  1 unreadable line skipped." in rows and rows[-1] == f"  Ledger: {ledger.file(root)}"
    assert all(line.startswith("  ") for line in rows[1:])


def test_render_days_counts_with_separators_and_never_reads_a_small_sum_as_free(tmp_path):
    # Rule 9 of docs/boundaries/screens.md: a separator at every thousand, the
    # money at four decimals, and a sum below that said as under its step.
    root = tmp_path
    append(root, call(root, "propose", source="cli", model="a/b", tokens={"in": 821_130, "out": 136_540}, cost=0.00004, now=NOW))
    rows = render_days(root, by_day(read(root)[0])).splitlines()
    assert "821,130 / 136,540" in rows[2] and "under $0.0001" in rows[2]
    assert ledger.spend(0.0) == "$0.0000" and ledger.spend(0.15709) == "$0.1571"


# --- an investigation's lines: a call as it returns, a read per tool call -----------------------
#
# `samt . --deep` makes up to five model calls and twenty file reads. Each call
# is a line like any other model call. A read is a line too -- the tool, what
# it was aimed at, the bytes returned, the refusal -- and it is free: it must
# never count as a model call, or its missing price would read as an unpriced
# one and stop automatic paid work for the day.


def looked(root: Path, **fields) -> Call:
    return call(root, "read", source="cli", now=NOW, **fields)


def test_an_investigation_s_model_call_is_a_model_call(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.002, kind="investigate"))
    append(root, priced(root, None, minutes=1, kind="investigate"))
    [day_] = by_day(read(root)[0])
    assert (day_.calls, day_.spent, day_.unknown, day_.reads) == (2, 0.002, 1, 0)
    ok, why = allowed(Consent(mode="automatic", daily_limit_usd=5.0), day_)
    assert not ok and "no price for 1 model call" in why


def test_a_read_is_recorded_and_is_never_a_model_call(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.002, kind="investigate"))
    append(root, looked(root, tool="read_file", target="src/pricing.py", size=412))
    append(root, looked(root, tool="search", target="discount under src", size=96))
    append(root, looked(root, tool="read_file", target="../../etc/passwd", size=74, refused="outside the project"))
    entries, skipped = read(root)
    assert skipped == 0 and [entry.kind for entry in entries] == ["investigate", "read", "read", "read"]
    assert (entries[1].tool, entries[1].target, entries[1].size, entries[1].refused) == (
        "read_file",
        "src/pricing.py",
        412,
        None,
    )
    assert entries[3].refused == "outside the project" and entries[3].cost is None
    [day_] = by_day(entries)
    # One priced call, no unknown: three reads without a price changed nothing
    # the gate counts.
    assert (day_.calls, day_.commands, day_.reads, day_.unknown, day_.spent) == (1, 0, 3, 0, 0.002)
    assert allowed(Consent(mode="automatic", daily_limit_usd=5.0), day_) == (True, None)
    assert today(root, NOW) == day_


def test_a_day_of_reads_alone_holds_no_model_call(tmp_path):
    root = tmp_path
    append(root, looked(root, tool="list_dir", target=".", size=40))
    [day_] = by_day(read(root)[0])
    assert (day_.calls, day_.unknown, day_.reads, day_.tokens_in) == (0, 0, 1, 0)


def test_a_read_line_carries_no_file_text_and_no_verdict(tmp_path):
    root = tmp_path
    append(root, looked(root, tool="read_file", target="src/pricing.py", size=412))
    [line] = ledger.file(root).read_text(encoding="utf-8").splitlines()
    data = json.loads(line)
    assert set(data) == set(Call.model_fields)
    assert not {"text", "content", "lines", "verdict", "met"} & set(data)
    with pytest.raises(Exception):
        Call(**{**data, "text": "def total(amount, discount):"})


def test_a_line_written_before_the_read_fields_still_parses(tmp_path):
    root = tmp_path
    old = priced(root, 0.001).model_dump(mode="json")
    for name in ("tool", "target", "size", "refused"):
        del old[name]
    ledger.file(root).parent.mkdir(parents=True, exist_ok=True)
    ledger.file(root).write_text(json.dumps(old) + "\n", encoding="utf-8")
    [entry], skipped = read(root)
    assert skipped == 0 and (entry.tool, entry.target, entry.size, entry.refused) == (None, None, None, None)


def test_a_line_written_with_the_retired_investigator_key_still_counts(tmp_path):
    # `samt . --deep --investigators N` (2026-10-14 to 2026-10-16) wrote an
    # `investigator` key on every line, null on most. The feature is gone;
    # its lines were real calls, so they are read with the key dropped, and
    # the day still counts them. Any other unknown key is still a bad line.
    root = tmp_path
    lines = [
        {**priced(root, 0.001).model_dump(mode="json"), "investigator": None},
        {**priced(root, 0.002, minutes=1).model_dump(mode="json"), "investigator": 2},
        {**priced(root, 0.004, minutes=2).model_dump(mode="json"), "confidence": 0.9},
    ]
    ledger.file(root).parent.mkdir(parents=True, exist_ok=True)
    ledger.file(root).write_bytes(b"".join(json.dumps(each).encode("utf-8") + b"\n" for each in lines))
    entries, skipped = read(root)
    assert [entry.cost for entry in entries] == [0.001, 0.002] and skipped == 1
    assert "investigator" not in Call.model_fields
    assert today(root, NOW).spent == pytest.approx(0.003)


def test_the_price_line_can_say_a_count_is_a_ceiling():
    line = price_line("a/b", day(0.25), Consent(mode="automatic", daily_limit_usd=2.0), calls=5, up_to=True)
    assert line == "calling a/b: up to 5 model calls; today $0.25 so far of $2.00"
    assert price_line("a/b", day(), Consent(), calls=1, up_to=True) == (
        "calling a/b: up to 1 model call; today $0.00 so far"
    )


def test_render_days_says_reads_apart_and_only_when_there_are_some(tmp_path):
    root = tmp_path
    append(root, priced(root, 0.001, kind="investigate"))
    without = render_days(root, by_day(read(root)[0]))
    assert "read files" not in without
    append(root, looked(root, tool="read_file", target="a.py", size=10))
    append(root, looked(root, tool="search", target="x", size=10))
    text = render_days(root, by_day(read(root)[0]))
    rows = text.splitlines()
    # The table is unchanged: one call, no command.
    assert rows[2].split()[1:3] == ["1", "0"] and rows[3].split()[1:3] == ["1", "0"]
    [day_] = by_day(read(root)[0])
    assert f"  An investigation also read files 2 times (2 on {day_.day}); reads are free." in rows


# --- the guardrail ------------------------------------------------------------------------------


def test_importing_ledger_pulls_in_no_llm_sdk_and_nothing_of_the_pipeline(isolated_env):
    # In a fresh interpreter, so no module is evicted from this process's cache
    # (two copies of a class would break every isinstance check downstream).
    script = (
        "import sys; import samt.ledger; "
        "assert 'openai' not in sys.modules and 'samt.proposer' not in sys.modules; "
        "bad = [m for m in sys.modules if m.startswith('samt.') and m not in ('samt.ledger', 'samt.trust', 'samt.screen')]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=isolated_env)


# --- reasoning tokens: inside `out`, said apart --------------------------------------------------


def test_the_spend_view_says_the_reasoning_tokens_apart_and_only_when_there_are_some(tmp_path):
    root = tmp_path
    append(root, call(root, "measure", source="cli", model="a/b", tokens={"in": 1804, "out": 715, "reasoning": 228}, cost=0.0013, now=NOW))
    append(root, call(root, "measure", source="cli", model="a/b", tokens={"in": 1859, "out": 308}, cost=0.0009, now=NOW))
    days = by_day(read(root)[0])
    assert days[0].tokens_out == 1023 and days[0].reasoning == 228
    text = render_days(root, days)
    assert "  228 of the out tokens were the model's reasoning, billed as output." in text.splitlines()
    plain = render_days(root, by_day([call(root, "measure", source="cli", model="a/b", tokens={"in": 1, "out": 1}, cost=0.1, now=NOW)]))
    assert "reasoning" not in plain


# --- the unpriced calls, named by kind ----------------------------------------------------------


def test_the_price_line_names_the_days_unpriced_calls_by_kind(tmp_path):
    root = tmp_path
    append(root, call(root, "probe", source="doctor", model="a/b", now=NOW))
    append(root, call(root, "propose", source="cli", model="a/b", tokens={"in": 1, "out": 1}, now=NOW))
    append(root, call(root, "propose", source="cli", model="a/b", now=NOW))
    append(root, priced(root, 0.01))
    [today_] = by_day(read(root)[0])
    assert today_.unknown == 3 and today_.unpriced == ("probe", "propose", "propose")
    line = price_line("a/b", today_, Consent())
    assert "(3 unpriced: 1 doctor probe, 2 samt check calls)" in line
    assert "(1 unpriced)" in price_line("a/b", day(0.0, unknown=1), Consent())  # a day with no kinds says the count alone
    assert "unpriced" not in price_line("a/b", day(0.5), Consent())
    for kind in ("propose", "chat", "probe", "draft", "seal", "investigate", "measure"):
        assert kind in KIND_WORDS


# --- retries: in the ledger, toward the limit, said ---------------------------------------------


def test_a_retried_call_counts_every_attempt_toward_the_limit_and_the_view_says_so(tmp_path):
    root = tmp_path
    retried = call(root, "propose", source="cli", model="a/b", tokens={"in": 100, "out": 10}, cost=0.002, retries=2, now=NOW)
    assert retried.retries == 2 and retried.cost == 0.002  # the provider's figure for the attempt that answered
    append(root, retried)
    append(root, priced(root, 0.001))
    [today_] = by_day(read(root)[0])
    assert today_.calls == 2 and today_.retries == 2
    assert today_.spent == pytest.approx(0.002 * 3 + 0.001)  # each retried attempt at its call's cost
    text = render_days(root, [today_])
    said = " ".join(line.strip() for line in text.splitlines())
    assert "the SDK sent 2 attempts again after a timeout or a provider error, each counted at its call's cost." in said
    # Defect C of the plan: one attempt is `1 attempt`, never `1 attempts`.
    once = call(root, "propose", source="cli", model="a/b", tokens={"in": 1, "out": 1}, cost=0.002, retries=1, now=NOW)
    assert "the SDK sent 1 attempt again" in " ".join(line.strip() for line in render_days(root, by_day([once])).splitlines())
    assert "the SDK sent" not in render_days(root, by_day([priced(root, 0.001)]))
    assert Call.model_validate_json(json.dumps({**json.loads(retried.model_dump_json()), "retries": None} | {"retries": 0})).retries == 0
    # Lines written before the field read as one attempt.
    old = json.loads(retried.model_dump_json())
    del old["retries"]
    assert Call.model_validate_json(json.dumps(old)).retries == 0
    assert retried_words(1) == "retried once" and retried_words(2) == "retried twice" and retried_words(3) == "retried 3 times"


# --- the daily budget (item 3 of the plan) ------------------------


def spent(usd: float, *, unknown: int = 0) -> Day:
    return Day(day="2026-11-16", calls=1, commands=0, tokens_in=0, tokens_out=0, spent=usd, unknown=unknown)


def test_within_is_automatic_unpaused_the_confirmed_destination_and_the_most_fitting():
    budget = automatic(0.40, destination=OPENROUTER)
    assert ledger.within(budget, spent(0.07), 0.11, OPENROUTER_WIRE)
    # Manual and Balanced never; paused never.
    assert not ledger.within(Consent(mode="balanced", daily_limit_usd=0.40, destination=OPENROUTER), spent(0), 0.01, OPENROUTER_WIRE)
    assert not ledger.within(Consent(mode="manual", daily_limit_usd=0.40, destination=OPENROUTER), spent(0), 0.01, OPENROUTER_WIRE)
    assert not ledger.within(automatic(0.40, destination=OPENROUTER, paused=True), spent(0), 0.01, OPENROUTER_WIRE)
    # Another destination never, and none confirmed never.
    assert not ledger.within(budget, spent(0), 0.01, Wire("openrouter", "another/model", "https://openrouter.ai/api/v1", True))
    assert not ledger.within(automatic(0.40), spent(0), 0.01, OPENROUTER_WIRE)
    # An unpriced call today never: a total that might be short is not a total.
    assert not ledger.within(budget, spent(0.0, unknown=1), 0.01, OPENROUTER_WIRE)
    # No figure never.
    assert not ledger.within(budget, spent(0), None, OPENROUTER_WIRE)


def test_spend_plus_the_most_equal_to_the_budget_fits_and_a_cent_over_does_not():
    budget = automatic(0.40, destination=OPENROUTER)
    assert ledger.within(budget, spent(0.29), 0.11, OPENROUTER_WIRE)
    assert not ledger.within(budget, spent(0.30), 0.11, OPENROUTER_WIRE)
    # The most is rounded up to the cent as the screen says it: $0.1101 is $0.12.
    assert ledger.within(budget, spent(0.29), 0.1101, OPENROUTER_WIRE) is False
    assert ledger.within(budget, spent(0.28), 0.1101, OPENROUTER_WIRE)


def test_the_most_is_what_is_held_never_the_typical_figure():
    # A step whose typical cost fits and whose most does not asks: the gate
    # is handed the most alone, and the callers hand it nothing else (a test
    # in test_cli_agents pins what `samt agents` hands it).
    budget = automatic(0.40, destination=OPENROUTER)
    typical, most = 0.03, 0.45
    assert ledger.within(budget, spent(0), typical, OPENROUTER_WIRE)
    assert not ledger.within(budget, spent(0), most, OPENROUTER_WIRE)


def test_the_budget_line_within_past_and_none():
    budget = automatic(0.40, destination=OPENROUTER)
    assert ledger.budget_line(budget, spent(0.07), 0.11, OPENROUTER_WIRE) == (
        True,
        "Within today's budget: $0.07 of $0.40 spent, at most $0.11 more. Starting.",
    )
    assert ledger.budget_line(budget, spent(0.35), 0.11, OPENROUTER_WIRE) == (
        False,
        "Past today's budget: $0.35 of $0.40 spent, at most $0.11 more.",
    )
    # No budget, or a reason that is not money: nothing said, today's screen.
    assert ledger.budget_line(Consent(mode="balanced"), spent(0), 0.11, OPENROUTER_WIRE) == (False, None)
    assert ledger.budget_line(automatic(0.40, destination=OPENROUTER, paused=True), spent(0), 0.11, OPENROUTER_WIRE) == (False, None)
    assert ledger.budget_line(budget, spent(0, unknown=1), 0.11, OPENROUTER_WIRE) == (False, None)
    assert ledger.budget_line(budget, spent(0), None, OPENROUTER_WIRE) == (False, None)
    assert ledger.budget_line(budget, spent(0), 0.11, OPENROUTER_WIRE, others=False) == (False, None)
