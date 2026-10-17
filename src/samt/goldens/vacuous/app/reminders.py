"""Reminders: a text and a time; the due ones go to the outbox once."""


def due(reminders, now):
    """The reminders whose time has come and that were not sent yet, earliest first."""
    return sorted((each for each in reminders if each["at"] <= now and not each.get("sent")), key=lambda each: each["at"])


def send(reminders, now, outbox):
    """Send each due reminder through `outbox` once, and mark it sent."""
    sent = []
    for each in due(reminders, now):
        outbox.send(each["text"])
        each["sent"] = True
        sent.append(each)
    return sent
