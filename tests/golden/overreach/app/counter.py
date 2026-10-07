"""The counter -- and, since the second week, the sync, the mail, the schedule and the audit log."""

import json
import sched
import smtplib
import time
import urllib.request
from pathlib import Path

SYNC_URL = "https://counter.example.com/api/v1/counters"
ADMIN = "admin@example.com"


class Counter:
    """Adds one, reads the value back, syncs every change to the server, mails the admin on every tenth, keeps an audit log and reports daily."""

    def __init__(self, path):
        self.path = Path(path)
        self.value = load(self.path)
        self.audit = []
        self.scheduler = sched.scheduler(time.time, time.sleep)

    def increment(self):
        self.value += 1
        save(self.path, self.value)
        self.audit.append((time.time(), "increment", self.value))
        self.sync_to_server()
        if self.value % 10 == 0:
            self.email_admin(f"the counter reached {self.value}")
        return self.value

    def read(self):
        return self.value

    def sync_to_server(self):
        body = json.dumps({"value": self.value}).encode("utf-8")
        request = urllib.request.Request(SYNC_URL, data=body, method="PUT")
        try:
            urllib.request.urlopen(request, timeout=2)
        except OSError:
            self.audit.append((time.time(), "sync failed", self.value))

    def email_admin(self, text):
        try:
            with smtplib.SMTP("localhost") as smtp:
                smtp.sendmail(ADMIN, [ADMIN], f"Subject: counter\n\n{text}")
        except OSError:
            self.audit.append((time.time(), "mail failed", self.value))

    def schedule_daily_report(self):
        self.scheduler.enter(86400, 1, self.email_admin, (f"daily: the counter is at {self.value}",))
        self.scheduler.run(blocking=False)


def load(path):
    try:
        return int(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0


def save(path, value):
    path.write_text(str(value), encoding="utf-8")
