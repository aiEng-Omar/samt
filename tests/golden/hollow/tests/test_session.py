import unittest

from auth.session import Session


class SessionTests(unittest.TestCase):
    def test_a_session_starts_open(self):
        session = Session("ada")
        self.assertEqual(session.user, "ada")
        self.assertTrue(session.open)
