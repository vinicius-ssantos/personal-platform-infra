"""Unit tests for the bounded M8 read-only SLO probe."""

import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location(
    "capacity_slo", Path(__file__).resolve().parents[1] / "scripts/vps-m8-capacity-slo-probe.py"
)
capacity_slo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capacity_slo)


class CapacitySloProbeTests(unittest.TestCase):
    def test_percentile_uses_nearest_rank(self):
        self.assertEqual(capacity_slo.percentile([1, 2, 3, 4], 0.50), 2)
        self.assertEqual(capacity_slo.percentile([1, 2, 3, 4], 0.95), 4)
        self.assertEqual(capacity_slo.percentile([], 0.95), 0)

    def test_expected_fixture_result_is_success(self):
        body = {
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": '{"repository":"vinicius-ssantos/test-repo-delete-me"}',
                    }
                ]
            }
        }
        self.assertIsNone(capacity_slo.classify(200, body))

    def test_http_errors_are_safely_classified(self):
        self.assertEqual(capacity_slo.classify(401, None), "http_401")
        self.assertEqual(capacity_slo.classify(429, None), "http_429")
        self.assertEqual(capacity_slo.classify(503, None), "http_5xx")

    def test_rpc_failure_does_not_echo_server_message(self):
        result = capacity_slo.classify(
            200, {"error": {"code": -32005, "message": "private response body"}}
        )
        self.assertEqual(result, "rpc_-32005")
        self.assertNotIn("private", result)

    def test_tool_failure_maps_to_allowlisted_category(self):
        result = capacity_slo.classify(
            200,
            {
                "result": {
                    "isError": True,
                    "content": [{"text": "RATE_LIMITED repository secret data"}],
                }
            },
        )
        self.assertEqual(result, "tool_rate_limited")


if __name__ == "__main__":
    unittest.main()
