import unittest

from auth.login import login


class LoginTests(unittest.TestCase):
    def test_the_right_password_signs_in(self):
        self.assertTrue(login("ada", "open sesame"))

    def test_the_wrong_password_does_not(self):
        self.assertFalse(login("ada", "guess"))
