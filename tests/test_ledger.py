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
from samt.ledger import (
    HOW_TO_ALLOW,
    NO_TERMINAL,
    Call,
    Day,
    allowed,
    append,
    by_day,
    call,
    dollars,
    permit,
    price_line,
    read,
    render_days,
    today,
)
from samt.trust import Consent

NOW = datetime(2026, 9, 25, 12, 0, 0, tzinfo=timezone.utc)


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
    # limit it can never count toward is the window piece 2 closes with a
    # typed price; until then the call is refused and the reason says so.
    from samt.ledger import unpriced_reason

    consent = Consent(mode="automatic", daily_limit_usd=5.0)
    ok, why = allowed(consent, day(0.0), unpriced="openai")
    assert not ok
    assert why == unpriced_reason("openai")
    assert "the provider (openai) sends no price" in why
    assert "refused until Samt can take a typed price (planned, not built)" in why
    assert "typed at a terminal still goes" in why
    assert allowed(consent, day(0.0), unpriced=None) == (True, None)
    # Pause and mode are said first; the limit's absence too.
    assert "paused" in allowed(Consent(mode="automatic", daily_limit_usd=5.0, paused=True), day(), unpriced="openai")[1]
    assert "manual mode" in allowed(Consent(), day(), unpriced="openai")[1]


def test_permit_passes_the_unpriced_provider_through_and_a_terminal_still_goes():
    consent = Consent(mode="automatic", daily_limit_usd=5.0)
    assert permit(consent, day(), terminal=True, unpriced="groq") == (True, None)
    ok, why = permit(consent, day(), terminal=False, unpriced="groq")
    assert not ok and "the provider (groq) sends no price" in why and HOW_TO_ALLOW in why
    assert permit(consent, day(), terminal=False, unpriced=None) == (True, None)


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
    assert render_days(root, []).startswith("no model calls or commands recorded")
    append(root, priced(root, 0.001))
    append(root, priced(root, 0.5, minutes=60 * 24 * 3))
    text = render_days(root, by_day(read(root)[0]), skipped=1)
    rows = text.splitlines()
    assert rows[0].split()[:2] == ["day", "calls"]
    assert "$0.001" in rows[1] and "$0.5" in rows[2] and rows[3].startswith("total") and "$0.501" in rows[3]
    assert "1 unreadable line skipped" in text and str(ledger.file(root)) in text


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
    assert "file reads" not in without
    append(root, looked(root, tool="read_file", target="a.py", size=10))
    append(root, looked(root, tool="search", target="x", size=10))
    text = render_days(root, by_day(read(root)[0]))
    rows = text.splitlines()
    # The table is unchanged: one call, no command.
    assert rows[1].split()[1:3] == ["1", "0"] and rows[2].split()[1:3] == ["1", "0"]
    assert "(file reads by an investigation, not model calls: " in text and text.count(" 2)") == 1


# --- the guardrail ------------------------------------------------------------------------------


def test_importing_ledger_pulls_in_no_llm_sdk_and_nothing_of_the_pipeline(isolated_env):
    # In a fresh interpreter, so no module is evicted from this process's cache
    # (two copies of a class would break every isinstance check downstream).
    script = (
        "import sys; import samt.ledger; "
        "assert 'openai' not in sys.modules and 'samt.proposer' not in sys.modules; "
        "bad = [m for m in sys.modules if m.startswith('samt.') and m not in ('samt.ledger', 'samt.trust')]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=isolated_env)
