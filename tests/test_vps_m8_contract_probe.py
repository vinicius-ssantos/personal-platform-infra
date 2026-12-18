"""Synthetic loopback HTTP server; no real credentials or upstreams."""
import copy
import importlib.util
import json
from pathlib import Path
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("probe", ROOT / "scripts/vps-m8-contract-probe.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
ISSUER = "https://m8-fixture.invalid"
TOKEN = "synthetic-test-only"
META = {
    "issuer": ISSUER,
    "authorization_endpoint": ISSUER + "/authorize",
    "token_endpoint": ISSUER + "/token",
    "code_challenge_methods_supported": ["S256"],
    "response_types_supported": ["code"],
    "grant_types_supported": ["authorization_code", "refresh_token"],
    "scopes_supported": ["workspace:read", "offline_access"],
    "token_endpoint_auth_methods_supported": ["none"],
}
TOOLS = [{"name": "fixture.read", "inputSchema": {"type": "object"},
          "annotations": {"readOnlyHint": True}}]


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, body=b"", media="application/json", session=False):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(body)))
        if session:
            self.send_header("Mcp-Session-Id", "fixture-session")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/.well-known/oauth-authorization-server":
            if self.server.mode == "redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1")
                self.end_headers()
                return
            doc = copy.deepcopy(META)
            if self.server.mode == "issuer":
                doc["issuer"] = "https://other.invalid"
            if self.server.mode == "pkce":
                doc["code_challenge_methods_supported"] = ["plain"]
            if self.server.mode == "no-refresh-grant":
                doc["grant_types_supported"].remove("refresh_token")
            if self.server.mode == "no-offline-access":
                doc["scopes_supported"].remove("offline_access")
            self.respond(200, json.dumps(doc).encode())
        else:
            self.respond(404)

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = msg["method"]
        self.server.methods.append(method)
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            self.respond(200 if self.server.mode == "open" else 401)
            return
        if method == "initialize":
            result = {"protocolVersion": probe.VERSION, "serverInfo": {"name": "fixture"},
                      "capabilities": {"tools": {}}}
        elif self.headers.get("Mcp-Session-Id") != "fixture-session":
            self.respond(400)
            return
        elif method == "notifications/initialized":
            self.respond(202)
            return
        elif method == "tools/list":
            result = {"tools": copy.deepcopy(TOOLS)}
            if self.server.mode == "extra":
                result["tools"].append({"name": "unexpected.write", "inputSchema": {"type": "object"}})
            if self.server.mode == "pagination":
                result["nextCursor"] = "next"
            if self.server.mode == "duplicate":
                result["tools"].extend(copy.deepcopy(TOOLS))
        else:
            self.respond(405)
            return
        reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        if self.server.mode == "bad-id":
            reply["id"] = 999
        if self.server.mode == "rpc-error":
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603}}
        raw = json.dumps(reply).encode()
        if self.server.mode == "sse":
            self.respond(200, b"event: message\ndata: " + raw + b"\n\n",
                         "text/event-stream", method == "initialize")
        else:
            self.respond(200, raw, session=method == "initialize")


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        self.server.mode = "normal"
        self.server.methods = []
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01})
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def run_probe(self):
        return probe.run(self.base, ISSUER, TOKEN, ["fixture.read"])

    def reject(self, mode):
        self.server.mode = mode
        with self.assertRaises(probe.ContractError):
            self.run_probe()

    def test_json(self):
        self.assertEqual(len(self.run_probe()), 64)
        self.assertNotIn("tools/call", self.server.methods)

    def test_sse(self):
        reference = self.run_probe()
        self.server.mode = "sse"
        self.assertEqual(self.run_probe(), reference)

    def test_issuer(self):
        self.reject("issuer")

    def test_pkce(self):
        self.reject("pkce")

    def test_refresh_grant_required(self):
        self.reject("no-refresh-grant")

    def test_offline_access_required(self):
        self.reject("no-offline-access")

    def test_public_endpoint(self):
        self.reject("open")

    def test_redirect(self):
        self.reject("redirect")

    def test_extra_tool(self):
        self.reject("extra")

    def test_duplicate(self):
        self.reject("duplicate")

    def test_pagination(self):
        self.reject("pagination")

    def test_bad_id(self):
        self.reject("bad-id")

    def test_rpc_error(self):
        self.reject("rpc-error")

    def test_external_origin(self):
        with self.assertRaises(probe.ContractError):
            probe.Probe("https://example.invalid")

    def test_schema_change_fingerprint(self):
        result = {"tools": copy.deepcopy(TOOLS)}
        initial = probe.catalog_fingerprint(result, ["fixture.read"])
        result["tools"][0]["annotations"]["readOnlyHint"] = False
        self.assertNotEqual(initial, probe.catalog_fingerprint(result, ["fixture.read"]))

    def test_cross_origin_discovery(self):
        metadata = dict(META, token_endpoint="https://other.invalid/token")
        with self.assertRaises(probe.ContractError):
            probe.discovery(metadata, ISSUER)

    def test_missing_public_client(self):
        metadata = dict(META, token_endpoint_auth_methods_supported=["client_secret_basic"])
        with self.assertRaises(probe.ContractError):
            probe.discovery(metadata, ISSUER)


if __name__ == "__main__":
    unittest.main()
