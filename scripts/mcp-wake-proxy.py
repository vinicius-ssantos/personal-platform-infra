"""Loopback-only wake proxy for the public MCP and OAuth routes."""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "compose" / "docker-compose.yml"
ENV_FILE = ROOT / ".env"
PORT = int(os.getenv("MCP_WAKE_PROXY_PORT", "8788"))
IDLE_SECONDS = int(os.getenv("MCP_WAKE_PROXY_IDLE_SECONDS", "900"))
SLOT_STATE = Path(os.getenv("MCP_WAKE_PROXY_SLOT_STATE", Path(os.getenv("LOCALAPPDATA", str(ROOT))) / "personal-platform" / "gateway-slot.json"))
SLOTS = {"legacy": ("central-mcp-gateway", 8040), "blue": ("central-mcp-gateway-blue", 8041), "green": ("central-mcp-gateway-green", 8042)}
CORE_SERVICES = ("github-unified-mcp", "repo-research-sidecar")
PROFILES = ("gateway", "github", "repo-research")


def allowed(method: str, path: str) -> bool:
    return (method == "POST" and path == "/mcp") or (method in {"GET", "POST"} and (path.startswith("/.well-known/") or path.startswith("/oauth/")))


def upstream_headers(headers: dict[str, str]) -> dict[str, str]:
    """Keep the original host so OAuth origin validation survives the local hop."""
    return {key: value for key, value in headers.items() if key.lower() != "connection"}


class InvalidSlotState(Exception):
    """A missing or invalid route must never silently select the legacy Gateway."""


def active_slot() -> tuple[str, int]:
    try:
        state = json.loads(SLOT_STATE.read_text(encoding="ascii"))
    except (OSError, UnicodeError, ValueError):
        raise InvalidSlotState from None
    slot = state.get("slot") if isinstance(state, dict) else None
    if not isinstance(slot, str) or slot not in SLOTS:
        raise InvalidSlotState
    return SLOTS[slot]


class Lifecycle:
    def __init__(self) -> None:
        self.lock = threading.Lock(); self.active = 0; self.last = time.monotonic(); self.last_service: str | None = None
    def wake(self, service: str) -> None:
        with self.lock:
            command = ["docker", "compose", "-f", str(COMPOSE), "--env-file", str(ENV_FILE)]
            for profile in PROFILES: command += ["--profile", profile]
            subprocess.run(command + ["up", "-d", "--no-recreate", "--wait", service, *CORE_SERVICES], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=90)
            self.last_service = service; self.active += 1; self.last = time.monotonic()
    def release(self) -> None:
        with self.lock: self.active -= 1; self.last = time.monotonic()
    def idle_loop(self) -> None:
        while True:
            time.sleep(1)
            with self.lock:
                if self.active or self.last_service is None or time.monotonic() - self.last < IDLE_SECONDS: continue
                subprocess.run(["docker", "compose", "-f", str(COMPOSE), "--env-file", str(ENV_FILE), "stop", self.last_service, *CORE_SERVICES], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                self.last = time.monotonic()


LIFECYCLE = Lifecycle()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, _format: str, *_args: object) -> None: pass
    def do_GET(self) -> None: self.proxy()
    def do_POST(self) -> None: self.proxy()
    def proxy(self) -> None:
        if not allowed(self.command, self.path): self.send_error(404); return
        try:
            service, port = active_slot()
        except InvalidSlotState:
            # Do not expose state file paths/values, nor run Docker on invalid state.
            self.send_error(503, "mcp route unavailable")
            return
        try: LIFECYCLE.wake(service)
        except (subprocess.SubprocessError, OSError): self.send_error(503, "mcp core unavailable"); return
        try:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
            headers = upstream_headers(dict(self.headers.items()))
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in {"connection", "transfer-encoding", "content-length"}: self.send_header(key, value)
            # Closing this backend hop gives Caddy an unambiguous end-of-stream
            # while allowing long MCP responses to flow without buffering.
            self.send_header("Connection", "close"); self.end_headers()
            while chunk := response.read(65536):
                self.wfile.write(chunk); self.wfile.flush()
            self.close_connection = True
        except OSError: self.send_error(502, "mcp core proxy failed")
        finally: LIFECYCLE.release()


if __name__ == "__main__":
    threading.Thread(target=LIFECYCLE.idle_loop, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
