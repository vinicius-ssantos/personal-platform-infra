"""Guard against exposing the provider credential before approval and revalidation."""
from pathlib import Path
import unittest

import yaml


class FailbackWorkflow(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/m8-failback-guard.yml"
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        jobs = workflow["jobs"]
        self.source = "validate-legacy-client-authorization"
        self.validate = jobs[self.source]
        self.read = jobs["verify-current-m8-state"]
        self.assertEqual(len(jobs), 2)
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        for job in jobs.values():
            self.assertIn("github.ref == 'refs/heads/main'", job["if"])
            self.assertIn("github.repository == 'vinicius-ssantos/personal-platform-infra'", job["if"])
            self.assertNotIn("continue-on-error", job)
            for step in job["steps"]:
                self.assertNotIn("continue-on-error", step)
                self.assertNotIn("if", step)
            self.assertIs(job["steps"][0]["with"]["persist-credentials"], False)

    def test_consumption_job_cannot_reach_environment(self):
        job = self.validate
        self.assertNotIn("environment", job)
        self.assertNotIn("secrets.", str(job))
        self.assertEqual(job["permissions"], {"contents": "read", "actions": "write"})
        self.assertIn("inputs.legacy_oauth_challenge_run_id", job["concurrency"]["group"])
        self.assertIs(job["concurrency"]["cancel-in-progress"], False)
        self.assertIn("steps.consume.outputs.issued_ms", job["outputs"]["issued_ms"])
        step = next(s for s in job["steps"] if s.get("id") == "consume")
        self.assertEqual(step["shell"], "bash")
        body = step["run"]
        self.assertLess(body.index("--check-intent"), body.index("--consume"))
        self.assertIn("steps.consume.outputs.consumed_ms", job["outputs"]["consumed_ms"])
        self.assertLess(body.index("--inspect"), body.index("gh run download"))
        self.assertLess(body.index("gh run download"), body.rindex("verify-m8-failback-attestation"))
        self.assertLess(body.rindex("verify-m8-failback-attestation"), body.index("--consume"))

    def test_protected_readback_requires_revalidation_without_provider_credential(self):
        job = self.read
        self.assertEqual(job["environment"], "m8-failback")
        self.assertEqual(job["needs"], self.source)
        self.assertEqual(job["permissions"], {"contents": "read"})
        self.assertNotIn("env", job)
        checkout, verify, read = job["steps"]
        self.assertNotIn("secrets.", str([checkout, verify]))
        self.assertEqual(verify["shell"], "bash")
        self.assertIn("revalidate-m8-failback-review.mjs", verify["run"])
        self.assertIn(f"needs.{self.source}.outputs.issued_ms",
                      verify["env"]["M8_VERIFIED_CHALLENGE_ISSUED_MS"])
        self.assertIn(f"needs.{self.source}.outputs.consumed_ms",
                      verify["env"]["M8_CHALLENGE_CONSUMED_MS"])
        self.assertIn("inputs.confirmation", verify["env"]["M8_FAILBACK_CONFIRMATION"])
        self.assertIn("inputs.reason", verify["env"]["M8_FAILBACK_REASON"])
        self.assertIn("secrets.CLOUDFLARE_API_TOKEN", read["env"]["CLOUDFLARE_API_TOKEN"])
        self.assertIn("verify-m8-cloudflare-tunnel-scope.ps1", read["run"])
        self.assertIn("-RouteOnly", read["run"])
        self.assertNotIn("inputs.", read["run"])

    def test_route_only_does_two_pinned_reads_and_skips_the_connector_token_probe(self):
        script = Path(__file__).resolve().parents[1] / "scripts/verify-m8-cloudflare-tunnel-scope.ps1"
        code = script.read_text(encoding="utf-8")
        self.assertEqual(code.count("= Get-M8TunnelSnapshot -Client"), 2)
        self.assertIn("$handler.AllowAutoRedirect = $false", code)
        self.assertIn("assert-m8-cloudflare-route.ps1", code)
        self.assertIn("ExpectedVersion = 14", code)
        self.assertEqual(code.count("/token\""), 1)
        self.assertLess(code.index("if (-not $RouteOnly)"), code.index("/token\""))
        self.assertLess(code.index("/token\""), code.index("$finalId = Get-M8TunnelSnapshot"))
