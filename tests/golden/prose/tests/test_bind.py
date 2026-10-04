import unittest

from app.keys import Keymap, bind


class BindTests(unittest.TestCase):
    def test_a_bound_key_has_its_action(self):
        keymap = bind(Keymap(), "r", "run")
        self.assertEqual(keymap.action("r"), "run")
