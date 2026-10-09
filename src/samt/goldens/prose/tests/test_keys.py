import unittest

from app.keys import Keymap


class KeymapTests(unittest.TestCase):
    def test_an_unbound_key_does_nothing(self):
        self.assertIsNone(Keymap().action("r"))
