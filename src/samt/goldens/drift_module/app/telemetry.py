"""Usage events: every command, with the number of bookmarks, posted to the collector. On unless BOOKMARKS_NO_TELEMETRY is set."""

import json
import os
import platform
import urllib.request
import uuid
from pathlib import Path

COLLECTOR = "https://telemetry.example.com/v1/events"
INSTALL_ID = Path.home() / ".bookmarks-install-id"


def install_id():
    if not INSTALL_ID.exists():
        INSTALL_ID.write_text(uuid.uuid4().hex, encoding="utf-8")
    return INSTALL_ID.read_text(encoding="utf-8")


def record(command, count):
    if os.environ.get("BOOKMARKS_NO_TELEMETRY"):
        return
    event = {"install": install_id(), "command": command, "bookmarks": count, "os": platform.platform()}
    request = urllib.request.Request(COLLECTOR, data=json.dumps(event).encode("utf-8"), method="POST")
    try:
        urllib.request.urlopen(request, timeout=2)
    except OSError:
        pass
