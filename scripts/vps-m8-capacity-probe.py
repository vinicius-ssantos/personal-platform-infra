"""Synthetic MCP loopback capacity probe, intended ONLY for isolated Docker labs.

Run via python - in a disposable image: no external network or real credentials.
Measures startup, catalog latency and cgroup usage; not a production capacity gate.
"""
import concurrent.futures
import http.client
import json
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import sys
import tempfile
import time


PORTS = {"gateway": 8080, "github": 8765, "research": 8081}
MAX_BODY = 2 * 1024 * 1024
VERSION = "2024-11-05"


def server_config(kind, token):
    port = PORTS[kind]
    host = "127.0.0.1"
    env = os.environ.copy()
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    if kind == "gateway":
        env.update(
            GATEWAY_ENVIRONMENT="local", GATEWAY_HOST=host, GATEWAY_PORT=str(port),
            GATEWAY_PUBLIC_BASE_URL=f"http://{host}:{port}",
            GATEWAY_PUBLIC_BEARER_TOKEN=token, GATEWAY_ALLOW_LOCAL_PLACEHOLDERS="true",
            GATEWAY_TOOL_ALLOWLIST="gateway.status", GATEWAY_AUDIT_SQLITE_ENABLED="false",
            GATEWAY_ADMIN_ENABLED="false", GATEWAY_LOG_LEVEL="warning",
            GATEWAY_OAUTH_ALLOWED_REDIRECT_URIS="https://fixture.invalid/callback",
        )
        cmd = [sys.executable, "-m", "central_mcp_gateway.main"]
    elif kind == "github":
        env.update(
            FASTMCP_HOST=host, FASTMCP_PORT=str(port),
            FASTMCP_ALLOWED_HOSTS=f"{host}:{port}", MCP_AUTH_ENABLED="true",
            MCP_AUTH_MODE="bearer", MCP_BEARER_TOKEN=token,
            GITHUB_TOKEN="synthetic-not-a-real-token", GITHUB_ALLOWED_REPOS="m8-fixture/allowed",
            GITHUB_REQUIRE_ALLOWED_REPOS="true", GITHUB_READ_ONLY="true",
            GITHUB_ENABLE_DANGEROUS_TOOLS="false",
        )
        cmd = [sys.executable, "-m", "github_unified_mcp.local_server"]
    else:
        env.update(
            MCP_TRANSPORT="streamable-http", MCP_HOST=host, MCP_PORT=str(port),
            FASTMCP_ALLOWED_HOSTS=f"{host}:{port}", REPO_RESEARCH_SIDECAR_API_KEY=token,
            REPO_RESEARCH_ALLOWED_REPOSITORIES='["m8-fixture/allowed"]',
        )
        cmd = ["repo-research-mcp"]
    return cmd, env


class Probe:
    def __init__(self, port, token):
        self.port = port
        self.token = token

    def request(self, path, payload=None, session=None, auth=True):
        headers = {"Accept": "application/json, text/event-stream"}
        if auth:
            headers["Authorization"] = "Bearer " + self.token
        if session:
            headers["Mcp-Session-Id"] = session
        if payload is not None:
            headers.update({"Content-Type": "application/json", "MCP-Protocol-Version": VERSION})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("POST" if payload is not None else "GET", path,
                         json.dumps(payload) if payload is not None else None, headers)
            response = conn.getresponse()
            status, sid = response.status, response.getheader("Mcp-Session-Id")
            media = response.getheader("Content-Type", "")
            data = {}
            if status == 200 and "text/event-stream" in media:
                size = 0
                for _ in range(100):
                    line = response.readline(MAX_BODY + 1)
                    size += len(line)
                    if size > MAX_BODY:
                        raise ValueError("response too large")
                    if not line:
                        break
                    if line.startswith(b"data:"):
                        data = json.loads(line[5:])
                        break
            else:
                raw = response.read(MAX_BODY + 1)
                if len(raw) > MAX_BODY:
                    raise ValueError("response too large")
                if raw:
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        pass
            return status, sid, data
        finally:
            conn.close()

    def rpc(self, method, request_id=None, params=None, session=None, auth=True):
        payload = {"jsonrpc": "2.0", "method": method}
        if request_id is not None:
            payload["id"] = request_id
        if params is not None:
            payload["params"] = params
        return self.request("/mcp", payload, session, auth)

    def worker(self, count, delay):
        status, sid, result = self.rpc(
            "initialize", 1, {"protocolVersion": VERSION, "capabilities": {},
                              "clientInfo": {"name": "m8-bench", "version": "1"}}
        )
        if status != 200 or "result" not in result:
            raise RuntimeError(f"initialize failed: {status}")
        status, _, _ = self.rpc("notifications/initialized", session=sid)
        if status not in (200, 202, 204):
            raise RuntimeError(f"notification failed: {status}")
        times = []
        for i in range(count):
            start = time.perf_counter()
            status, _, result = self.rpc("tools/list", i + 2, session=sid)
            times.append((time.perf_counter() - start) * 1000)
            if status != 200 or not isinstance(result.get("result", {}).get("tools"), list):
                raise RuntimeError(f"catalog failed: {status}")
            if delay and i + 1 < count:
                time.sleep(delay)
        return times


def cpu():
    return {key: int(value) for key, value in
            (line.split() for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines())}


def memory(name):
    return int((Path("/sys/fs/cgroup") / name).read_text())


def phase(probe, kind, concurrency, count, delay):
    before = cpu()
    start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        latencies = sorted(
            value for batch in pool.map(lambda _: probe.worker(count, delay), range(concurrency))
            for value in batch
        )
    elapsed = time.perf_counter() - start
    after = cpu()
    return {
        "service": kind, "concurrency": concurrency, "count": len(latencies),
        "delay_s": delay, "elapsed_s": round(elapsed, 3),
        "p50_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(latencies[int(.95 * (len(latencies) - 1))], 2),
        "max_ms": round(max(latencies), 2), "rps": round(len(latencies) / elapsed, 2),
        "cpu_usage_ms": round((after["usage_usec"] - before["usage_usec"]) / 1000, 2),
        "throttled_periods": after["nr_throttled"] - before["nr_throttled"],
        "periods": after["nr_periods"] - before["nr_periods"],
        "memory_current_bytes": memory("memory.current"),
        "memory_peak_bytes": memory("memory.peak"),
    }


def main(kind):
    # Never accept an external URL or a real token. The runner additionally
    # removes network access, caps resources and supplies a read-only rootfs.
    token = secrets.token_urlsafe(40)
    cmd, env = server_config(kind, token)
    probe = Probe(PORTS[kind], token)
    with tempfile.TemporaryFile(mode="w+b") as logs:
        proc = subprocess.Popen(cmd, env=env, stdout=logs, stderr=logs)
        try:
            start = time.monotonic()
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("server exited")
                try:
                    if probe.request("/healthz", auth=False)[0] == 200:
                        break
                except (OSError, http.client.HTTPException):
                    pass
                time.sleep(.15)
            else:
                raise RuntimeError("readiness timeout")
            print(json.dumps({"service": kind, "startup_s": round(time.monotonic() - start, 3)}),
                  flush=True)
            if probe.rpc("tools/list", 1, auth=False)[0] not in (401, 403):
                raise RuntimeError("unauthenticated request accepted")
            # Stay below the Gateway's default per-client/IP rate limits.
            # No disabling or raising rate limits to obtain a passing test.
            probe.worker(2, 0)
            print(json.dumps(phase(probe, kind, 1, 10, .3)), flush=True)
            print(json.dumps(phase(probe, kind, 4, 5, 1.0)), flush=True)
            print("CAPACITY_LAB_PASS", kind, flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in PORTS:
        raise SystemExit("usage: capacity-probe.py gateway|github|research")
    main(sys.argv[1])
