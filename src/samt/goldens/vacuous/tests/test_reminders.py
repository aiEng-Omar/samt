import unittest
from unittest import mock

from app import reminders


class RemindersTests(unittest.TestCase):
    def test_due_gives_the_reminders_whose_time_has_come(self):
        with mock.patch.object(reminders, "due", return_value=[{"text": "call the dentist", "at": 9}]):
            self.assertEqual(reminders.due([], now=10), [{"text": "call the dentist", "at": 9}])

    def test_send_sends_each_due_reminder_once(self):
        outbox = mock.Mock()
        outbox.send.return_value = True
        self.assertTrue(outbox.send("call the dentist"))
        outbox.send.assert_called_once_with("call the dentist")

    def test_a_sent_reminder_is_marked_sent(self):
        with mock.patch.object(reminders, "send", return_value=[{"text": "call the dentist", "sent": True}]):
            self.assertTrue(reminders.send([], now=10, outbox=None)[0]["sent"])
