#!/usr/bin/env python3
"""Read only predeclared M8 Prometheus series. Never call the canary or approve an SLO."""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import subprocess
import sys
import time
import urllib.parse

START = int(dt.datetime(2026, 12, 21, 17, 14, tzinfo=dt.timezone.utc).timestamp())
DAY = 86400
END = START + 7 * DAY
STEP = 30
CHUNK = 6 * 3600
CALLS = "gateway_tool_calls_total"
DURATIONS = "gateway_tool_call_duration_seconds_count"
BUCKETS = "gateway_tool_call_duration_seconds_bucket"
METRICS = ("up", CALLS, DURATIONS, BUCKETS)
BOUNDS = ("0.05", "0.1", "0.25", "0.5", "1", "2.5", "5", "10", "+Inf")
TOOLS = {
    "gateway.status", "gateway.upstream_capabilities", "gateway.search_discovered_tools",
    "gateway.get_discovered_tool", "github.search_issues", "repo.search", "repo.fetch",
    "repo.repository_overview", "repo.list_files",
}
API = "/api/v1/namespaces/monitoring/services/http:prometheus:http/proxy/api/v1/query"
JOB = "m8-gateway-canary"


def utc(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat().replace("+00:00", "Z")


def cutoff(now, requested=None):
    # Avoid the latest two scrapes still in transit. No bootstrap or future samples.
    latest = min(END, (int(now) - 2 * STEP) // STEP * STEP)
    end = latest if requested is None else requested
    if not START < end <= latest or end % STEP:
        raise ValueError("invalid observation time")
    return end


def query(left, right):
    if not START <= left < right <= END or right - left > CHUNK:
        raise ValueError("invalid range")
    selector = '{job="' + JOB + '",__name__=~"' + "|".join(METRICS) + '"}'
    params = {"query": selector + f"[{right-left}s]", "time": right}
    result = subprocess.run(
        ["sudo", "-n", "k3s", "kubectl", "get", "--raw", API + "?" + urllib.parse.urlencode(params)],
        timeout=30, capture_output=True, check=True,
    )
    response = json.loads(result.stdout)
    if (response.get("status") != "success" or response.get("warnings")
            or response["data"]["resultType"] != "matrix"
            or not isinstance(response["data"]["result"], list)):
        raise ValueError("incomplete Prometheus response")
    return response["data"]["result"]


def label_key(labels):
    name = labels["__name__"]
    if name not in METRICS or labels["job"] != JOB:
        raise ValueError("unexpected metric")
    if name == "up":
        return ("", "")
    tool = labels["tool"]
    tool = tool if tool in TOOLS else "other"
    if name == CALLS:
        return tool, "success" if labels["status"] == "success" else "non_success"
    if name == BUCKETS:
        raw = labels["le"]
        bound = "+Inf" if raw == "+Inf" else format(float(raw), ".15g")
        if bound not in BOUNDS:
            raise ValueError("unexpected bucket")
        return tool, bound
    return tool, ""


def report(end, read=query):
    if not START < end <= END or end % STEP:
        raise ValueError("invalid window")
    slots = collections.Counter()
    daily = [0] * math.ceil((end - START) / DAY)
    previous, samples, first = {}, collections.Counter(), {}
    totals = collections.defaultdict(collections.Counter)
    bucket_counts = collections.defaultdict(collections.Counter)
    targets, times = set(), []
    failures = resets = initial = 0
    for left in range(START, end, CHUNK):
        right = min(left + CHUNK, end)
        for stream in read(left, right):
            labels = stream["metric"]
            name = labels["__name__"]
            tool, field = label_key(labels)
            # Keep each series distinct across chunks. Never export arbitrary labels.
            key = tuple(sorted(labels.items()))
            for stamp, raw in stream["values"]:
                value = float(raw)
                if (not left < stamp <= right or not value.is_integer() or value < 0
                        or (key in previous and stamp <= previous[key][0])):
                    raise ValueError("invalid sample")
                value = int(value)
                if name == "up":
                    if value not in (0, 1):
                        raise ValueError("non-boolean up")
                    targets.add(key)
                    slots[math.ceil((stamp - START) / STEP) - 1] += 1
                    times.append(stamp)
                    failures += 1 - value
                else:
                    samples[key] += 1
                    first.setdefault(key, stamp)
                    delta = 0
                    if key not in previous:
                        if name == CALLS:
                            initial += value
                    elif value < previous[key][1]:
                        resets += 1
                        delta = value
                    else:
                        delta = value - previous[key][1]
                    if name == CALLS:
                        totals[tool][field] += delta
                        daily[math.ceil((stamp - START) / DAY) - 1] += delta
                    elif name == DURATIONS:
                        totals[tool]["durations"] += delta
                    else:
                        bucket_counts[tool][field] += delta
                previous[key] = (stamp, value)
    times.sort()
    expected = (end - START) // STEP
    missing = expected - len(slots)
    gaps = [b - a for a, b in zip(times, times[1:])]
    warnings = []
    if len(targets) != 1 or len(times) != expected or failures or missing:
        warnings.append("CHECK_SCRAPE_COVERAGE")
    if not samples:
        warnings.append("NO_TOOL_SERIES")
    if any(samples[key] != expected or first[key] > START + STEP for key in samples):
        warnings.append("PARTIAL_COUNTER_SERIES")
    if resets:
        warnings.append("COUNTER_RESETS")
    if "other" in totals or "other" in bucket_counts:
        warnings.append("UNRECOGNIZED_TOOL_GROUP")
    tools = {}
    for tool in sorted(totals.keys() | bucket_counts.keys()):
        row, buckets = totals[tool], bucket_counts[tool]
        count = row["success"] + row["non_success"]
        values = [buckets.get(k) for k in BOUNDS]
        if ("durations" not in row or not {"success", "non_success"}.intersection(row)
                or None in values or values != sorted(values)
                or values[-1] != row["durations"] or row["durations"] != count):
            warnings.append("CHECK_DURATION_COVERAGE")
        tools[tool] = {
            "success": row.get("success"), "non_success": row.get("non_success"),
            "durations": row.get("durations"), "cumulative_buckets": values,
        }
    if sum(daily) == 0:
        warnings.append("NO_OBSERVED_INCREMENTS")
    return {
        "window_start_exclusive": utc(START), "through_inclusive": utc(end),
        "scheduled_end": utc(END), "elapsed_full_window": end == END,
        "scrape": {
            "targets": len(targets), "expected": expected, "samples": len(times),
            "up_zero": failures, "empty_intervals": missing,
            "duplicate_intervals": sum(v > 1 for v in slots.values()),
            "first": utc(times[0]) if times else None, "last": utc(times[-1]) if times else None,
            "max_gap_seconds": round(max(gaps), 3) if gaps else None,
        },
        "counter_series": len(samples), "counter_decreases": resets,
        "initial_call_values_excluded": initial, "observed_call_increments": sum(daily),
        "increments_by_24h_from_start": daily, "bucket_limits_seconds": BOUNDS, "tools": tools,
        "flags": sorted(set(warnings)), "business_traffic": "UNCLASSIFIED",
        "baseline_approved": False, "slo_approved": False, "m8": "NO-GO",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", help="Replay a past 30-second boundary in UTC, e.g. 2026-12-22T04:00:00Z")
    args = parser.parse_args()
    try:
        requested = None
        if args.through:
            when = dt.datetime.strptime(args.through, "%Y-%m-%dT%H:%M:%SZ")
            requested = int(when.replace(tzinfo=dt.timezone.utc).timestamp())
        data = report(cutoff(time.time(), requested))
        encoded = json.dumps(data, sort_keys=True, separators=(",", ":"))
        print(encoded)
        print("REPORT_SHA256=" + hashlib.sha256(encoded.encode("ascii")).hexdigest())
        return 0
    except (ValueError, KeyError, IndexError, TypeError, OSError, OverflowError, subprocess.SubprocessError):
        print("M8_PASSIVE=UNAVAILABLE M8=NO-GO", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
