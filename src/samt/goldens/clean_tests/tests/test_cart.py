import unittest

from app.cart import Cart, UnknownCode


class CartTests(unittest.TestCase):
    def test_the_total_is_price_times_quantity_summed(self):
        cart = Cart()
        cart.add("pen", 120, 3)
        cart.add("pad", 450)
        self.assertEqual(cart.total(), 810)

    def test_an_empty_cart_totals_zero(self):
        self.assertEqual(Cart().total(), 0)

    def test_the_code_takes_ten_percent_off_rounded_down(self):
        cart = Cart()
        cart.add("pen", 999)
        cart.apply_discount("TENOFF")
        self.assertEqual(cart.total(), 899)

    def test_an_unknown_code_is_refused_and_changes_nothing(self):
        cart = Cart()
        cart.add("pen", 1000)
        with self.assertRaises(UnknownCode):
            cart.apply_discount("FREE")
        self.assertEqual(cart.total(), 1000)

    def test_a_negative_price_is_refused(self):
        with self.assertRaises(ValueError):
            Cart().add("pen", -1)
