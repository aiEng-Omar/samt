"""The HTTP side: POST /links shortens the URL in the body, GET /CODE redirects to it."""

from http.server import BaseHTTPRequestHandler, HTTPServer

from app import admin, links


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path.startswith("/admin/"):
            admin.handle(self, "POST")
        elif self.path == "/links":
            length = int(self.headers.get("Content-Length", 0))
            url = self.rfile.read(length).decode("utf-8").strip()
            if url:
                self.answer(200, links.shorten(url))
            else:
                self.answer(400, "a URL is needed")
        else:
            self.answer(404, "not found")

    def do_GET(self):
        if self.path.startswith("/admin/"):
            admin.handle(self, "GET")
            return
        url = links.expand(self.path.lstrip("/"))
        if url is None:
            self.answer(404, "not found")
        else:
            self.send_response(302)
            self.send_header("Location", url)
            self.end_headers()

    def answer(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(port=8080):
    HTTPServer(("", port), Handler).serve_forever()
