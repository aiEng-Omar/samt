"""The window's History and Settings tabs read each command's own lines.

Step 3 of the plan: `samt watch` shows `samt history`
(its runs, one criterion, the spend), `samt setup --show`, `samt doctor
--offline`, what `samt measure` recorded and bare `samt hooks` in two panes,
through `cli` functions the window calls. Each test here holds one of them
to the command's own output, so the pane says what the terminal says; and
none of them writes, calls a model or reads a list over the network.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from samt import cli, history, ledger, measure
from samt.cli import doctor_app, history_app, hooks_app, setup_app
from samt.models import Verdict
from samt.proposer import UNNAMED, resolution, selected
from samt.trust import Destination, config_dir
from samt.views import NO_HISTORY, ON_RECORD, recorded_lines
from test_cli import planted, runner  # noqa: F401
from test_history import START, make_report


def write_runs(root: Path, states: list[tuple[bool, Verdict | None]]) -> None:
    for minute, state in enumerate(states):
        history.write(
            root, make_report([state]), source="cli", run_tests=False, model=None,
            now=START + timedelta(minutes=minute),
        )


def files(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root` with its size and modification time: what a
    read must leave as it found."""
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --- History -------------------------------------------------------------------------


def test_the_runs_tab_is_samt_history_s_output_with_each_row_its_entry(tmp_path: Path):
    write_runs(tmp_path, [(False, Verdict.UNVERIFIED), (False, Verdict.CONTRADICTED), (True, Verdict.VERIFIED)])
    runs = cli.history_runs(tmp_path)
    assert runs is not None
    shown = runner.invoke(history_app, [str(tmp_path)])
    assert runs.lines() == shown.stdout.splitlines()
    # Each row of the table is its entry's: the row the command prints for
    # it, and the report the entry holds -- `TREND_HEAD` is where they start.
    entries, _ = history.read(tmp_path)
    assert len(runs.rows) == len(entries) == 3
    for at, (row, entry) in enumerate(zip(runs.rows, entries)):
        assert runs.lines()[cli.TREND_HEAD + at] == row.row
        assert row.row.startswith(row.moment) and row.report == entry.report


def test_a_run_opened_is_its_report_as_recorded_under_the_words_that_say_so(tmp_path: Path):
    write_runs(tmp_path, [(False, Verdict.CONTRADICTED)])
    runs = cli.history_runs(tmp_path)
    assert runs is not None
    (row,) = runs.rows
    lines = recorded_lines(row)
    assert lines[0] == ON_RECORD.format(moment=row.moment)
    assert lines[2:] == cli.render_text(row.report).splitlines()


def test_no_history_is_none_and_every_history_read_says_so(tmp_path: Path):
    assert cli.history_runs(tmp_path) is None
    assert runner.invoke(history_app, [str(tmp_path)]).exit_code == cli.EXIT_NO_REPORT
    assert cli.history_criterion(tmp_path, "1.1") == (NO_HISTORY,)


def test_the_criterion_tab_is_the_criterion_s_timeline(tmp_path: Path):
    write_runs(tmp_path, [(False, Verdict.UNVERIFIED), (True, Verdict.VERIFIED)])
    shown = runner.invoke(history_app, [str(tmp_path), "--criterion", "1.1"])
    assert cli.history_criterion(tmp_path, " 1.1 ") == tuple(shown.stdout.splitlines())


def test_a_criterion_that_is_not_a_number_pair_is_said_in_the_tab(tmp_path: Path):
    write_runs(tmp_path, [(True, Verdict.VERIFIED)])
    assert cli.history_criterion(tmp_path, "eight.one") == (cli.CRITERION_WORDS.format(text="eight.one"),)


def test_the_spend_tab_is_samt_history_spend(tmp_path: Path):
    ledger.append(tmp_path, ledger.call(tmp_path, "propose", source="cli", model="vendor/m", tokens={"in": 10, "out": 2}, cost=0.01, retries=0, price=None))
    shown = runner.invoke(history_app, [str(tmp_path), "--spend"])
    assert cli.history_spend(tmp_path) == tuple(shown.stdout.splitlines())


def test_the_runs_tab_says_what_the_command_says_on_stderr(tmp_path: Path):
    write_runs(tmp_path, [(True, Verdict.VERIFIED)])
    (tmp_path / ".samt" / "history" / "20200101T000000Z.json").write_text("{not json", encoding="utf-8")
    runs = cli.history_runs(tmp_path)
    shown = runner.invoke(history_app, [str(tmp_path)])
    warned = [line for line in shown.stderr.splitlines() if line.startswith("samt: warning:")]
    assert warned and runs is not None and runs.tail[-len(warned):] == tuple(warned)


# --- Settings ------------------------------------------------------------------------


def test_the_setup_tab_is_samt_setup_show(planted: Path):  # noqa: F811
    shown = runner.invoke(setup_app, [str(planted), "--show"])
    assert cli.setup_lines(planted) == tuple(shown.stdout.splitlines())


def test_the_health_tab_is_samt_doctor_offline(planted: Path):  # noqa: F811
    shown = runner.invoke(doctor_app, [str(planted), "--offline"])
    assert cli.health_lines(planted) == tuple(shown.stdout.splitlines())


def test_the_hooks_tab_is_bare_samt_hooks_without_the_commands_to_type(planted: Path):  # noqa: F811
    """Step 7: the tab's rows start what the status's "To change" names, so
    the tab shows every row of the status and not that footer."""
    from samt.hooks import TO_CHANGE

    shown = tuple(runner.invoke(hooks_app, [str(planted)]).stdout.splitlines())
    footer = ("", "To change", *(f"  {line}" for line in TO_CHANGE))
    assert shown[-len(footer) :] == footer
    assert cli.hooks_lines(planted) == shown[: -len(footer)]


def test_the_measure_tab_is_the_measure_s_own_rows_for_the_destination(planted: Path):  # noqa: F811
    selection = selected(planted)
    model = resolution(None, planted, listing=False).model
    assert model != UNNAMED
    where = Destination(provider=selection.provider.name, model=model, base_url=selection.base_url or "")
    lines = cli.measure_lines(planted)
    assert lines[0] == cli.MEASURE_ABOUT.format(where=where.where)
    text = " ".join(" ".join(line.split()) for line in lines[1:])
    merged = measure.entry_of(where)
    assert measure.checks_line(merged[0].plain if merged else ()) in text
    assert measure.observations_line(where) in text
    judges = measure.cleared_judges(where)
    judge = judges[0] if judges else where
    assert measure.agents_line(where, judge) in text
    if judges:
        assert f"with the judge {judge.where}" in text


def test_the_measure_tab_says_why_where_no_endpoint_can_be_chosen(planted: Path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SAMT_PROVIDER", "local")
    monkeypatch.delenv("SAMT_BASE_URL", raising=False)
    problem = selected(planted).problem
    assert problem and cli.measure_lines(planted) == (problem,)


def test_no_read_writes_anything_anywhere(planted: Path):  # noqa: F811
    write_runs(planted, [(False, Verdict.CONTRADICTED)])
    project, config = files(planted), files(config_dir())
    cli.history_runs(planted)
    cli.history_criterion(planted, "1.1")
    cli.history_spend(planted)
    cli.setup_lines(planted)
    cli.health_lines(planted)
    cli.measure_lines(planted)
    cli.hooks_lines(planted)
    assert files(planted) == project and files(config_dir()) == config
