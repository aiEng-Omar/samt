import unittest

from shop.total import total


class TotalTests(unittest.TestCase):
    def test_prices_are_summed(self):
        self.assertEqual(total([2.0, 3.5]), 5.5)
