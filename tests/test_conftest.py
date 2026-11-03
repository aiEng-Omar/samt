"""The suite's own temporary directories (`conftest.fresh_dir`).

`tmp_path` is conftest's, so that a test costs no listing of the session's whole
temporary directory. A test relies on three things about it, and these pin them:
it is new and empty, it is unique, and it is named as pytest names it.

And the guard on the real config directory (`conftest.GUARDED`): every way of
writing under it refused before it happens, a write no hook sees found by the
stamps, and the test that wrote failing by its own name.
"""

import os
import sys
from pathlib import Path

import conftest
import pytest


def test_tmp_path_is_new_empty_and_named_for_its_test(tmp_path: Path):
    assert tmp_path.is_dir() and list(tmp_path.iterdir()) == []
    assert tmp_path.name == "test_tmp_path_is_new_empty_and0"  # 30 characters, then its number


@pytest.mark.parametrize("value", ["a/b", "c d"])
def test_tmp_path_cuts_a_parametrized_name_as_pytest_does(tmp_path: Path, value: str):
    assert tmp_path.name.startswith("test_tmp_path_cuts_a_parametri")
    assert tmp_path.name[30:].isdigit()


def test_a_prefix_counts_up_from_zero_and_lists_no_directory(tmp_path_factory, monkeypatch):
    def listed(*_args, **_kwargs):
        raise AssertionError("listed a directory")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "scandir", listed)
        made = [conftest.fresh_dir(tmp_path_factory, "countingup") for _ in range(3)]
    assert [path.name for path in made] == ["countingup0", "countingup1", "countingup2"]
    assert all(path.is_dir() and path.parent == tmp_path_factory.getbasetemp() for path in made)


def test_a_name_pytest_took_meanwhile_is_skipped(tmp_path_factory):
    taken = tmp_path_factory.mktemp("sharedprefix")
    assert taken.name == "sharedprefix0"
    assert conftest.fresh_dir(tmp_path_factory, "sharedprefix").name == "sharedprefix1"


def test_trust_and_home_are_a_directory_each_per_test(_trust_in_a_temporary_directory, _one_agent_at_home):
    assert _trust_in_a_temporary_directory.is_dir() and _one_agent_at_home.is_dir()
    assert _trust_in_a_temporary_directory != _one_agent_at_home
    assert (_one_agent_at_home / ".claude").is_dir()


# --- no test writes the real config directory --------------------------------------------------
#
# Twice a test wrote to the developer's real config directory: an evicted copy
# of `samt.trust` (the session's guard came of it), then a scratch test's
# `monkeypatch.undo()`, which took the redirect away before a window's run
# saved a trust entry. The audit hook refuses such a write before it happens;
# the stamps find one no hook in this process sees; either fails its test.


def test_every_way_of_writing_under_a_guarded_directory_is_refused_before_it_happens(tmp_path: Path):
    import shutil
    import threading

    guarded = tmp_path / "config"
    guarded.mkdir()
    (guarded / "kept.json").write_text("{}", encoding="utf-8")
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    attempts = {
        "write_text": lambda: (guarded / "trust.json").write_text("{}", encoding="utf-8"),
        "append": lambda: open(guarded / "kept.json", "a").close(),
        "read and write": lambda: open(guarded / "kept.json", "r+b").close(),
        "os.open": lambda: os.close(os.open(guarded / "new", os.O_CREAT | os.O_WRONLY)),
        "replace into": lambda: os.replace(outside, guarded / "moved.json"),
        "replace out of": lambda: os.replace(guarded / "kept.json", tmp_path / "taken.json"),
        "mkdir": lambda: (guarded / "sub" / "deeper").mkdir(parents=True),
        "unlink": lambda: (guarded / "kept.json").unlink(),
        "touch": lambda: (guarded / "kept.json").touch(),
        "utime": lambda: os.utime(guarded / "kept.json"),
        "copy into": lambda: shutil.copyfile(outside, guarded / "copied.json"),
        "rmtree": lambda: shutil.rmtree(guarded),
    }
    with conftest.guarding(guarded) as guard:
        for name, attempt in attempts.items():
            with pytest.raises(PermissionError):
                attempt()
            assert guard.refused, name
        # From another thread too: a window's worker writes from one.
        raised: list[BaseException] = []

        def worker():
            try:
                (guarded / "from-a-thread.json").write_text("{}", encoding="utf-8")
            except BaseException as error:  # noqa: BLE001 -- kept for the assertion below
                raised.append(error)

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        assert [type(error) for error in raised] == [PermissionError]
        # Reading is not writing.
        assert (guarded / "kept.json").read_text(encoding="utf-8") == "{}"
        assert sorted(path.name for path in guarded.iterdir()) == ["kept.json"]
        refused = list(guard.refused)
    assert {event for event, _ in refused} >= {"open", "os.rename", "os.mkdir", "os.remove", "os.utime", "shutil.rmtree"}
    assert all(name.startswith(os.path.normcase(str(guarded))) for _, name in refused)
    # Closed: the directory is no longer guarded, and this test is not failed
    # for the writes it made on purpose.
    assert guard.refused == refused and conftest.REFUSED == []
    (guarded / "after.json").write_text("{}", encoding="utf-8")
    assert outside.exists()


def test_the_trust_file_saved_with_the_redirect_gone_is_refused(tmp_path: Path):
    """The incident of 2026-11-03: `trust.config_dir` back on the directory
    the platform names, and a run saving its entry there."""
    from samt import trust

    landed = tmp_path / "real"
    with conftest.guarding(landed) as guard, pytest.MonkeyPatch.context() as patch:
        patch.setattr(trust, "config_dir", lambda: landed)
        with pytest.raises(trust.TrustError, match="refused by tests/conftest.py"):
            trust.save(tmp_path / "project", trust.Consent(mode="balanced"))
    assert guard.refused and not (landed / trust.FILE).exists()


def test_a_file_a_child_process_writes_is_found_by_the_stamps(tmp_path: Path):
    import subprocess

    (tmp_path / "same.json").write_text("{}", encoding="utf-8")
    before = conftest._stamps(tmp_path)
    script = f"open(r'{tmp_path / 'child.json'}', 'w').write('{{}}')"
    subprocess.run([sys.executable, "-c", script], check=True)
    assert conftest.written_by(before, conftest._stamps(tmp_path)) == [str(tmp_path / "child.json")]
    assert conftest.written_by(before, before) == []


PLANTED_WRITES = '''
import os
import subprocess
import sys
from pathlib import Path

import conftest
from samt import trust


def test_writes_nothing():
    assert True


def test_undoes_the_redirect_and_saves(monkeypatch, tmp_path):
    monkeypatch.undo()
    try:
        trust.save(tmp_path, trust.Consent(mode="balanced"))
    except OSError:
        pass  # refused; the test must fail anyway


def test_writes_there_directly():
    Path(conftest.REAL_CONFIG_DIR).mkdir(parents=True, exist_ok=True)


def test_a_child_writes_there():
    script = "import os, sys; os.makedirs(sys.argv[1], exist_ok=True); open(os.path.join(sys.argv[1], 'ledger.jsonl'), 'a').close()"
    subprocess.run([sys.executable, "-c", script, str(conftest.REAL_CONFIG_DIR)], check=True)
'''


def test_a_test_that_writes_under_the_real_directory_fails_by_its_own_name(tmp_path: Path, isolated_env):
    """A pytest run of its own, with this conftest and a config directory the
    platform names under a temporary home: each planted write fails the test
    that made it, however it got there, and the test that wrote nothing passes."""
    import shutil
    import subprocess

    run = tmp_path / "run"
    run.mkdir()
    shutil.copyfile(Path(conftest.__file__), run / "conftest.py")
    (run / "test_planted.py").write_text(PLANTED_WRITES, encoding="utf-8")
    env = {key: value for key, value in isolated_env.items() if key != "PYTEST_ADDOPTS"}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", str(run)],
        cwd=run,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    out = done.stdout
    assert done.returncode != 0, out
    assert "PASSED test_planted.py::test_writes_nothing" in out, out
    for name in ("test_undoes_the_redirect_and_saves", "test_writes_there_directly", "test_a_child_writes_there"):
        assert f"ERROR test_planted.py::{name}" in out, out
    assert out.count("this test wrote under the real Samt config directory") >= 3, out
    assert "refused open" in out or "refused os.mkdir" in out, out
    assert "by a child process" in out, out
