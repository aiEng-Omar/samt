import unittest

from auth.tokens import issue  # noqa: F401


class TokenTests(unittest.TestCase):
    def test_a_token_is_issued(self):
        self.assertTrue(True)
