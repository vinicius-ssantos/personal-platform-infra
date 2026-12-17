import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).parents[1] / "scripts/vps-m6-backup-health.py"
spec = importlib.util.spec_from_file_location("health", SCRIPT)
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)
PUBLISHED = datetime(2026, 12, 16, 18, tzinfo=timezone.utc).timestamp()


def entry(asset="k3s", verified=PUBLISHED + 10):
    file = asset + "-20261216T180000Z-" + "a" * 32 + ".tar.gpg"
    return {"status": "verified", "file": file, "verified_at": verified,
            "sha256": "b" * 64, "evidence": {"object": "vps-m6/recovery/" + asset + "/" + file,
            "sha256": "b" * 64, "bytes": 100}}


class TestHealth(unittest.TestCase):
    def test_all_recovery_assets_healthy(self):
        self.assertEqual(health.assess({"assets": {a: entry(a) for a in health.cycle.ASSETS}},
            PUBLISHED + 100), {a: "healthy" for a in health.cycle.ASSETS})

    def test_missing_is_unhealthy(self):
        self.assertEqual(health.assess({"assets": {}}, PUBLISHED),
            {a: "missing" for a in health.cycle.ASSETS})

    def test_fresh_get_on_old_capture_not_fresh_backup(self):
        for age, expected in [(17, "healthy"), (18, "aging"), (23, "stale"), (24, "stale")]:
            now = PUBLISHED + age * 3600
            self.assertEqual(health.assess_asset("k3s", entry(verified=now - 1), now), expected)

    def test_pending_failure_blocked(self):
        for state, expected in [
            ({"status": "capturing", "attempts": 1}, "pending"),
            ({"status": "pending_upload", "attempts": 2, "error": "TimeoutError"}, "failed"),
            ({"status": "pending_upload", "attempts": 3}, "blocked"),
            ({"status": "capturing", "attempts": True}, "invalid"),
        ]:
            self.assertEqual(health.assess_asset("k3s", state, PUBLISHED), expected)

    def test_future_and_inconsistent_metadata_refused(self):
        for change in [{"verified_at": PUBLISHED - 1}, {"verified_at": PUBLISHED + 101},
                       {"verified_at": float("nan")}, {"file": "../../x"},
                       {"sha256": "x"}, {"evidence": {"bytes": 100}}]:
            self.assertEqual(health.assess_asset("k3s", {**entry(), **change},
                PUBLISHED + 100), "invalid")

    def test_invalid_calendar_date_and_unknown_asset(self):
        invalid = entry()
        invalid["file"] = invalid["file"].replace("20261216", "20260230")
        self.assertEqual(health.assess_asset("k3s", invalid, PUBLISHED + 100), "invalid")
        with self.assertRaises(ValueError):
            health.assess({"assets": {"foreign": {}}}, PUBLISHED)

    def test_cli_missing_and_unsafe_journal_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = [sys.executable, str(SCRIPT), "--journal-dir", tmp]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)["assets"]["k3s"], "missing")
            path = root / "cycle.json"
            path.write_text("synthetic-secret-do-not-print")
            path.chmod(0o600)
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)["assets"]["k3s"], "journal_invalid")
            self.assertNotIn("synthetic-secret", result.stdout + result.stderr)
            path.unlink()
            path.symlink_to(root / "not-present")
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)["assets"]["k3s"], "journal_invalid")

if __name__ == "__main__":
    unittest.main()
