#!/usr/bin/env python3
"""Synthetic HTTP service. No credentials, external requests, or real data."""
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

REV = os.environ.get("M7_REVISION", "")
if REV not in {"A","B","BROKEN"}:
    raise SystemExit("invalid fixture revision")

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(2)
        super().setup()
    def log_message(self, *args):
        pass
    def do_GET(self):
        status = 200 if self.path in ("/","/ready") and REV != "BROKEN" else (503 if self.path in ("/","/ready") else 404)
        body = (("m7-synthetic-"+REV) if status==200 else "not-ready").encode()
        self.send_response(status)
        self.send_header("Content-Type","text/plain")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == "__main__":
    with HTTPServer(("0.0.0.0",8080),Handler) as http:
        http.serve_forever()
