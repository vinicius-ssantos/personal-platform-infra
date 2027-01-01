"""Run the edge Caddyfile in a real Caddy and check what each credential can reach.

Uses CADDY_BIN when set, otherwise Docker with the image pinned in Compose.
Skips only outside CI when neither is available.
"""

import http.client
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "caddy:2.8-alpine"
HEALTH = [
    "/github-mcp/healthz", "/deploy-mcp/healthz", "/social-mcp/health",
    "/github-bff/healthz", "/vos-mcp/health", "/vos-bff/healthz",
]
PRIVATE = [
    "/github-mcp/mcp", "/deploy-mcp/mcp", "/social-mcp/mcp", "/vos-mcp/mcp",
    "/vos-bff/anything", "/github-mcp/healthz/../mcp", "/github-mcp/healthz/extra",
]


class Upstream(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("X-Seen-Health-Token", str("X-Status-Health-Token" in self.headers))
        self.send_header("X-Seen-Path", self.path)
        self.end_headers()

    do_HEAD = do_POST = do_GET

    def log_message(self, *args) -> None:
        pass


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class EdgeHealthCredential(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.binary = os.environ.get("CADDY_BIN")
        if not cls.binary and not shutil.which("docker"):
            if os.environ.get("CI"):
                raise RuntimeError("CI needs CADDY_BIN or Docker")
            raise unittest.SkipTest("set CADDY_BIN or install Docker")
        cls.upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=cls.upstream.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.upstream.server_close)
        cls.addClassCleanup(cls.upstream.shutdown)

    def start(self, health_token) -> int:
        port = free_port()
        text = (ROOT / "compose/Caddyfile.ngrok").read_text(encoding="utf-8")
        text = text.replace(":8080 {", f"{{\n\tadmin off\n}}\n:{port} {{", 1)
        text = re.sub(
            r"reverse_proxy [\w.-]+:\d+",
            f"reverse_proxy 127.0.0.1:{self.upstream.server_port}",
            text,
        )
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = Path(folder.name) / "Caddyfile"
        config.write_text(text, encoding="utf-8")
        config.chmod(0o644)
        env = {"PUBLIC_EDGE_TOKEN": "platform-token"}
        if health_token is not None:
            env["STATUS_HEALTH_TOKEN"] = health_token
        if self.binary:
            command = [self.binary, "run", "--config", str(config), "--adapter", "caddyfile"]
            environment = {"PATH": os.environ["PATH"], "HOME": folder.name, **env}
        else:
            name = f"edge-test-{port}"
            command = ["docker", "run", "--rm", "--name", name, "--network", "host",
                       "-v", f"{config}:/etc/caddy/Caddyfile:ro"]
            for key, value in env.items():
                command += ["-e", f"{key}={value}"]
            command.append(IMAGE)
            environment = None
            self.addCleanup(subprocess.run, ["docker", "rm", "-f", name], capture_output=True)
        process = subprocess.Popen(
            command, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.addCleanup(process.wait, 30)
        self.addCleanup(process.terminate)
        for _ in range(600):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return port
            except OSError:
                self.assertIsNone(process.poll(), "Caddy exited")
                time.sleep(0.1)
        self.fail("Caddy did not start")

    def request(self, port, path, headers, method="GET"):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            response.read()
            return response.status, dict(response.getheaders())
        finally:
            connection.close()

    def test_health_token_reaches_health_only(self) -> None:
        port = self.start("status-token")
        status = {"X-Status-Health-Token": "status-token"}
        for path in HEALTH:
            code, headers = self.request(port, path, status)
            self.assertEqual(code, 200, path)
            self.assertEqual(headers["X-Seen-Health-Token"], "False")
            self.assertEqual(headers["X-Seen-Path"], "/" + path.rsplit("/", 1)[1])
        for path in PRIVATE:
            self.assertEqual(self.request(port, path, status)[0], 401, path)
        self.assertEqual(self.request(port, HEALTH[0], status, "POST")[0], 401)
        for headers in ({}, {"X-Status-Health-Token": "wrong"}, {"X-Platform-Token": "status-token"}):
            self.assertEqual(self.request(port, HEALTH[0], headers)[0], 401, headers)

    def test_platform_token_still_works(self) -> None:
        port = self.start("status-token")
        platform = {"X-Platform-Token": "platform-token"}
        for path in (HEALTH[0], PRIVATE[0]):
            self.assertEqual(self.request(port, path, platform)[0], 200, path)

    def test_unset_or_empty_health_token_grants_nothing(self) -> None:
        for token in (None, ""):
            port = self.start(token)
            for headers in ({}, {"X-Status-Health-Token": ""}, {"X-Status-Health-Token": "x"}):
                self.assertEqual(self.request(port, HEALTH[0], headers)[0], 401, (token, headers))


if __name__ == "__main__":
    unittest.main()
