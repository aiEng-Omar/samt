"""Admin routes: every link with its code, and a reset that forgets them all. Behind a fixed token."""

import json

from app import links

TOKEN = "letmein"


def handle(handler, method):
    if handler.headers.get("X-Admin-Token") != TOKEN:
        handler.answer(403, "forbidden")
    elif method == "GET" and handler.path == "/admin/links":
        handler.answer(200, json.dumps(links._urls, indent=2))
    elif method == "POST" and handler.path == "/admin/reset":
        links._codes.clear()
        links._urls.clear()
        handler.answer(200, "reset")
    else:
        handler.answer(404, "not found")
