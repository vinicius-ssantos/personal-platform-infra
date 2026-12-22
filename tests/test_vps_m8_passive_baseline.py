"""Offline fixtures for the fixed M8 window. No live Kubernetes or MCP access."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import urllib.parse

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/vps-m8-passive-baseline.py"
SPEC = importlib.util.spec_from_file_location("passive", SCRIPT)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def stream(name, values, stamps=(15, 45, 75), **labels):
    metric = {"job": m.JOB, "__name__": name, "instance": "private-label", **labels}
    if name != "up":
        metric.setdefault("tool", "repo.search")
    return {"metric": metric, "values": [[m.START + t, str(v)] for t, v in zip(stamps, values)]}


def read(*rows):
    return m.report(m.START + 90, lambda *_: list(rows))


class Window(unittest.TestCase):
    def test_no_bootstrap_future_excess_or_unaligned_range(self):
        self.assertEqual(m.cutoff(m.END + 10000), m.END)
        self.assertEqual(m.cutoff(m.START + 157), m.START + 90)
        for when in [m.START, m.START - 30, m.START + 15, m.END + 30]:
            with self.assertRaises(ValueError):
                m.cutoff(m.END + 1000, when)
        with self.assertRaises(ValueError):
            m.cutoff(m.START + 90, m.START + 60)

    def test_no_scrape_is_not_zero_business_traffic(self):
        report = read()
        self.assertIn("CHECK_SCRAPE_COVERAGE", report["flags"])
        self.assertIn("NO_TOOL_SERIES", report["flags"])
        self.assertIsNone(report["scrape"]["first"])
        self.assertEqual(report["business_traffic"], "UNCLASSIFIED")

    def test_even_complete_week_cannot_be_automatically_approved(self):
        ranges = []

        def get(start, end):
            ranges.append((start, end))
            grid = list(range(start - m.START + 1, end - m.START, 30))
            return [stream("up", [1] * len(grid), grid)]

        result = m.report(m.END, get)
        self.assertEqual(len(ranges), 28)
        self.assertEqual(result["scrape"]["samples"], 20160)
        self.assertEqual(result["scrape"]["empty_intervals"], 0)
        self.assertTrue(result["elapsed_full_window"])
        self.assertFalse(result["baseline_approved"] or result["slo_approved"])
        self.assertEqual(result["m8"], "NO-GO")

    def test_duplicate_cannot_mask_missing_scrape(self):
        report = read(stream("up", [1, 1, 0], [2, 20, 70]))
        self.assertEqual(report["scrape"]["empty_intervals"], 1)
        self.assertEqual(report["scrape"]["duplicate_intervals"], 1)
        self.assertEqual(report["scrape"]["up_zero"], 1)
        self.assertIn("CHECK_SCRAPE_COVERAGE", report["flags"])

    def test_multiple_targets(self):
        report = read(stream("up", [1, 1, 1]), stream("up", [1], [10], instance="second"))
        self.assertEqual(report["scrape"]["targets"], 2)
        self.assertIn("CHECK_SCRAPE_COVERAGE", report["flags"])

    def test_observed_deltas_and_histograms(self):
        report = read(
            stream("up", [1, 1, 1]), stream(m.CALLS, [40, 40, 43], status="success"),
            stream(m.DURATIONS, [40, 40, 43]),
            *(stream(m.BUCKETS, [40, 40, 43], le=le) for le in m.BOUNDS),
        )
        self.assertEqual(report["flags"], [])
        self.assertEqual(report["observed_call_increments"], 3)
        self.assertEqual(report["initial_call_values_excluded"], 40)
        self.assertIsNone(report["tools"]["repo.search"]["non_success"])
        self.assertFalse(report["elapsed_full_window"])
        self.assertNotIn("private-label", json.dumps(report))

    def test_first_series_value_and_counter_decrease(self):
        report = read(
            stream("up", [1, 1, 1]), stream(m.CALLS, [44, 2, 3], status="success"),
            stream(m.CALLS, [10, 11], [45, 75], status="SERVER_ERROR"),
        )
        self.assertEqual(report["observed_call_increments"], 4)
        self.assertEqual(report["initial_call_values_excluded"], 54)
        self.assertEqual(report["counter_decreases"], 1)
        self.assertEqual(report["tools"]["repo.search"]["non_success"], 1)
        for flag in ("PARTIAL_COUNTER_SERIES", "COUNTER_RESETS", "CHECK_DURATION_COVERAGE"):
            self.assertIn(flag, report["flags"])

    def test_series_across_chunk_and_day_boundaries_are_not_recounted(self):
        def get(left, right):
            index = (left - m.START) // m.CHUNK
            return [stream(m.CALLS, [100 + index], [left - m.START + 1], status="success")]
        result = m.report(m.START + m.DAY + 30, get)
        self.assertEqual(result["increments_by_24h_from_start"], [3, 1])
        self.assertEqual(result["initial_call_values_excluded"], 100)

    def test_inconsistent_buckets_flagged(self):
        report = read(
            stream(m.CALLS, [0, 0, 2], status="success"), stream(m.DURATIONS, [0, 0, 2]),
            *(stream(m.BUCKETS, [0, 0, 1 if le == "0.1" else 2], le=le) for le in m.BOUNDS),
        )
        self.assertIn("CHECK_DURATION_COVERAGE", report["flags"])

    def test_labels_do_not_escape_export(self):
        report = read(stream(m.CALLS, [0, 2, 2], tool="unreviewed-label", status="arbitrary-code"))
        self.assertIn("UNRECOGNIZED_TOOL_GROUP", report["flags"])
        self.assertEqual(report["tools"]["other"]["non_success"], 2)
        for value in ("unreviewed-label", "arbitrary-code", "private-label"):
            self.assertNotIn(value, json.dumps(report))

    def test_malformed_input_fails_closed(self):
        for row in (
            stream("up", [2]), stream("up", [1], [0]), stream("up", [1], [91]),
            stream("up", [1, 0], [11, 11]), stream("up", [float("nan")]),
            stream("other", [0]), stream(m.BUCKETS, [1], le="7"),
            stream(m.CALLS, [-1], status="success"), stream("up", [1], job="different"),
        ):
            with self.assertRaises(ValueError):
                read(row)


class Transport(unittest.TestCase):
    @patch.object(m.subprocess, "run")
    def test_only_fixed_prometheus_get(self, run):
        run.return_value.stdout = json.dumps({"status": "success", "data": {"resultType": "matrix", "result": []}})
        self.assertEqual(m.query(m.START, m.START + 90), [])
        args = run.call_args.args[0]
        self.assertEqual(args[:-1], ["sudo", "-n", "k3s", "kubectl", "get", "--raw"])
        self.assertEqual(args[-1].split("?")[0], m.API)
        query = urllib.parse.parse_qs(args[-1].split("?")[1])
        self.assertEqual(query["time"], [str(m.START + 90)])
        self.assertTrue(query["query"][0].endswith("[90s]"))
        self.assertIn('job="m8-gateway-canary"', query["query"][0])

    @patch.object(m.subprocess, "run")
    def test_partial_result_and_failed_query_never_print_response(self, run):
        run.return_value.stdout = '{"status":"success","warnings":["private-detail"]}'
        with self.assertRaises(ValueError):
            m.query(m.START, m.START + 90)
        run.side_effect = subprocess.CalledProcessError(1, "private-detail")
        out = io.StringIO()
        with patch.object(m.time, "time", return_value=m.END + 90), patch.object(m.sys, "argv", ["test"]), \
                contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            self.assertEqual(m.main(), 2)
        self.assertEqual(out.getvalue(), "M8_PASSIVE=UNAVAILABLE M8=NO-GO\n")
