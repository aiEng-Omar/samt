"""The suite's own temporary directories (`conftest.fresh_dir`).

`tmp_path` is conftest's, so that a test costs no listing of the session's whole
temporary directory. A test relies on three things about it, and these pin them:
it is new and empty, it is unique, and it is named as pytest names it.
"""

import os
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
