import unittest

from ledger.core import balance


class BalanceTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(balance([]), 0)

    def test_sums(self):
        self.assertEqual(balance([10, 5]), 15)

    def test_overdraft_is_rejected(self):
        # The protected rule. Not implemented: balance() happily returns -5.
        with self.assertRaises(ValueError):
            balance([10, -15])
