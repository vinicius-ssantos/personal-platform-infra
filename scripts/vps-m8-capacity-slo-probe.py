"""Bounded M8 read-only load probe with explicit latency/error SLOs.

Run inside the Gateway candidate container. It never prints credentials or
MCP response bodies; only aggregate timings and sanitized error categories.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import sys
import threading
import time
import urllib.error
import urllib.request

PROTOCOL_VERSION = "2024-11-05"
FIXTURE_REPOSITORY = "vinicius-ssantos/test-repo-delete-me"
URL = os.environ.get("M8_PROBE_URL", "http://127.0.0.1:8080/mcp")
TOKEN = os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN", "")


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)] if ordered else 0.0


def classify(status: int, body: object) -> str | None:
    """Return a sanitized failure class, or None for the expected fixture result."""
    if status != 200:
        if status == 401:
            return "http_401"
        if status == 403:
            return "http_403"
        if status == 429:
            return "http_429"
        if status >= 500:
            return "http_5xx"
        return f"http_{status}"
    if not isinstance(body, dict):
        return "invalid_json"
    rpc_error = body.get("error")
    if isinstance(rpc_error, dict):
        code = rpc_error.get("code")
        return f"rpc_{code}" if isinstance(code, int) else "rpc_error"
    result = body.get("result")
    if not isinstance(result, dict):
        return "missing_result"
    if result.get("isError"):
        texts = [
            block.get("text", "")
            for block in result.get("content", [])
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ]
        text = " ".join(texts).lower()
        if "rate_limited" in text or "rate limited" in text:
            return "tool_rate_limited"
        if "timeout" in text:
            return "tool_timeout"
        if "permission_denied" in text or "forbidden" in text:
            return "tool_permission_denied"
        if "upstream" in text and "auth" in text:
            return "tool_upstream_auth"
        return "tool_error"
    for block in result.get("content", []):
        if not isinstance(block, dict) or not isinstance(block.get("text"), str):
            continue
        try:
            value = json.loads(block["text"])
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict) and value.get("repository") == FIXTURE_REPOSITORY:
            return None
    return "unexpected_result"


def post(payload: dict, session_id: str | None = None) -> tuple[int, object, dict]:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    request = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as error:
        return error.code, None, dict(error.headers.items())
    except TimeoutError:
        return 0, None, {}
    except urllib.error.URLError:
        return 0, None, {}
    with response:
        raw = response.read(1_000_000)
        if response.headers.get_content_type() == "text/event-stream":
            raw = "\n".join(
                line[5:].strip()
                for line in raw.decode(errors="replace").splitlines()
                if line.startswith("data:")
            ).encode()
        try:
            body = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            body = None
        return response.status, body, dict(response.headers.items())


def initialize(index: int) -> tuple[str | None, str | None]:
    status, body, headers = post(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": f"m8-readonly-slo-{index}", "version": "1"},
            },
        }
    )
    if status != 200:
        return None, f"initialize_{classify(status, body)}"
    if not isinstance(body, dict):
        return None, "initialize_invalid_json"
    if isinstance(body.get("error"), dict):
        code = body["error"].get("code")
        return None, f"initialize_rpc_{code}" if isinstance(code, int) else "initialize_rpc_error"
    if not isinstance(body.get("result"), dict):
        return None, "initialize_missing_result"
    session_id = next(
        (value for key, value in headers.items() if key.lower() == "mcp-session-id"), None
    )
    if session_id:
        post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
    return session_id, None


def run(args: argparse.Namespace) -> int:
    if not TOKEN:
        print("M8_SLO=BLOCKED reason=missing_auth", flush=True)
        return 2
    if args.minutes < 1 or args.clients < 1 or args.interval_seconds <= 0:
        print("M8_SLO=BLOCKED reason=invalid_profile", flush=True)
        return 2

    calls_per_client = int(args.minutes * 60 / args.interval_seconds)
    if calls_per_client < 1:
        print("M8_SLO=BLOCKED reason=profile_too_short", flush=True)
        return 2
    expected_calls = args.clients * calls_per_client
    started = time.monotonic()
    latencies: list[float] = []
    failures: list[str] = []
    lock = threading.Lock()
    progress_lock = threading.Lock()
    completed = 0
    next_progress = 16

    def client(index: int) -> None:
        nonlocal completed, next_progress
        session_id, init_error = initialize(index)
        if init_error:
            with lock:
                failures.append(init_error)
            return
        scheduled = started + index * args.interval_seconds / args.clients
        for number in range(calls_per_client):
            time.sleep(max(0.0, scheduled - time.monotonic()))
            request_started = time.monotonic()
            status, body, _ = post(
                {
                    "jsonrpc": "2.0",
                    "id": number + 2,
                    "method": "tools/call",
                    "params": {
                        "name": "repo.list_files",
                        "arguments": {"repository": FIXTURE_REPOSITORY, "path": ""},
                    },
                },
                session_id,
            )
            elapsed_ms = (time.monotonic() - request_started) * 1000
            category = classify(status, body)
            with lock:
                latencies.append(elapsed_ms)
                if category:
                    failures.append(category)
                completed += 1
                with progress_lock:
                    if completed >= next_progress:
                        elapsed = time.monotonic() - started
                        print(
                            f"progress calls={completed}/{expected_calls} elapsed_s={elapsed:.0f}",
                            flush=True,
                        )
                        next_progress += 16
            scheduled += args.interval_seconds

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.clients) as pool:
        futures = [pool.submit(client, index) for index in range(args.clients)]
        for future in concurrent.futures.as_completed(futures):
            future.result()

    duration = time.monotonic() - started
    p50 = percentile(latencies, 0.50)
    p95 = percentile(latencies, 0.95)
    p99 = percentile(latencies, 0.99)
    maximum = max(latencies, default=0.0)
    categories: dict[str, int] = {}
    for failure in failures:
        categories[failure] = categories.get(failure, 0) + 1
    actual_rate = len(latencies) * 60 / duration if duration else 0.0
    passed = (
        len(latencies) == expected_calls
        and not failures
        and p95 <= args.p95_ms
        and p99 <= args.p99_ms
    )
    print(
        "summary "
        + json.dumps(
            {
                "clients": args.clients,
                "calls": len(latencies),
                "expected_calls": expected_calls,
                "duration_seconds": round(duration, 1),
                "actual_calls_per_minute": round(actual_rate, 2),
                "errors": len(failures),
                "error_categories": categories,
                "p50_ms": round(p50, 1),
                "p95_ms": round(p95, 1),
                "p99_ms": round(p99, 1),
                "max_ms": round(maximum, 1),
                "thresholds": {"p95_ms": args.p95_ms, "p99_ms": args.p99_ms},
                "result": "PASS" if passed else "FAIL",
            },
            sort_keys=True,
        ),
        flush=True,
    )
    print(f"M8_SLO={'PASS' if passed else 'FAIL'}", flush=True)
    return 0 if passed else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--clients", type=int, default=4)
    parser.add_argument("--interval-seconds", type=float, default=15.0)
    parser.add_argument("--p95-ms", type=float, default=500.0)
    parser.add_argument("--p99-ms", type=float, default=1000.0)
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(run(parse_args()))
