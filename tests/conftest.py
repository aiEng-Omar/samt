"""Shared fixtures for every test.

One rule lives here: no test ever reads or writes the developer's real trust
file. `trust.config_dir` is the one seam (CLAUDE.md, "The consent boundary"),
and it is redirected to a fresh temporary directory for every test, so a
command a test runs finds an unknown folder -- Manual -- unless the test sets
something up itself.
"""

import pytest

from samt import trust


@pytest.fixture(autouse=True)
def _trust_in_a_temporary_directory(tmp_path_factory, monkeypatch):
    where = tmp_path_factory.mktemp("trust")
    monkeypatch.setattr(trust, "config_dir", lambda: where)
    return where
