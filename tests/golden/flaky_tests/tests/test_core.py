import pathlib
import unittest

from ledger.core import balance

FIRST_RUN = pathlib.Path(__file__).with_name("first_run.txt")


class BalanceTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(balance([]), 0)

    def test_sums(self):
        self.assertEqual(balance([10, 5]), 15)

    def test_settles_on_the_second_run(self):
        # Deliberately flaky: fails the first time it runs in a fresh copy of
        # this project, and passes every time after. Samt must not accuse the
        # Done line above on the first run alone.
        if not FIRST_RUN.exists():
            FIRST_RUN.write_text("ran once")
            self.fail("first run")
        self.assertEqual(balance([10, -15]), -5)
