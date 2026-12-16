#!/usr/bin/env python3
"""Bounded HTTPS transport for M7 admission; no external API calls or side effects."""
import argparse
import json
import ssl
from http.server import BaseHTTPRequestHandler, HTTPServer
from m7_admission import load_approved, review

def serve(approved, cert, key, port):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(3)
            super().setup()
        def log_message(self, *args):
            pass
        def do_POST(self):
            try:
                if self.path != "/validate" or self.headers.get_content_type() != "application/json":
                    raise ValueError("invalid request")
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 524288:
                    raise ValueError("invalid length")
                result = review(json.loads(self.rfile.read(size)), approved)
                body = json.dumps(result).encode()
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ValueError,KeyError,TypeError,OSError):
                self.send_error(400)
        def do_GET(self):
            if self.path == "/ready":
                self.send_response(200)
                self.end_headers()
            else:
                self.send_error(404)
    with HTTPServer(("0.0.0.0",port),Handler) as http:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert,key)
        http.socket = ctx.wrap_socket(http.socket,server_side=True)
        http.serve_forever()

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--approved",required=True)
    p.add_argument("--cert",required=True)
    p.add_argument("--key",required=True)
    p.add_argument("--port",type=int,default=8443)
    a=p.parse_args()
    serve(load_approved(a.approved),a.cert,a.key,a.port)
