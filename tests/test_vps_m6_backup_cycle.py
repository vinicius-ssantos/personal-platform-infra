import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("cycle", Path(__file__).parents[1] /
    "scripts/vps-m6-backup-cycle.py")
cycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cycle)


PUBLISHED = datetime(2026, 12, 16, 18, tzinfo=timezone.utc).timestamp()


class TestCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.writer = self.root / "writer"
        self.writer.mkdir(mode=0o700)
        self.journal = self.root / "cycle.json"
        self.state = {"schema": 1, "assets": {}}
        self.captures = 0
        self.uploads = 0
        self.fail = False

    def test_all_recovery_assets_are_scheduled(self):
        self.assertEqual(set(cycle.ASSETS), {"k3s", "postgres", "redis"})
        self.assertEqual(cycle.ASSETS["redis"],
            ("redis-aof", "--execute-live-redis-capture"))
        self.assertEqual(cycle.publication_epoch(
            "redis", "redis-20261216T180000Z-" + "a" * 32 + ".tar.gpg"), PUBLISHED)

    def write(self, asset, suffix="a"):
        p = self.writer / (asset + "-20261216T180000Z-" + suffix * 32 + ".tar.gpg")
        p.write_bytes(b"synthetic ciphertext")
        p.chmod(0o600)
        return p

    def capture(self, asset):
        self.captures += 1
        self.write(asset)

    def upload(self, key, data, digest, scope):
        self.uploads += 1
        if self.fail:
            raise RuntimeError("test failure")
        return {"object": key, "sha256": digest, "bytes": len(data)}

    def run_asset(self, asset="postgres"):
        return cycle.run_asset(asset, self.state, self.journal, self.writer,
            self.capture, self.upload, lambda: PUBLISHED + 10)

    def test_success_and_not_due(self):
        self.assertEqual(self.run_asset(), "verified")
        self.assertEqual(self.run_asset(), "not_due")
        self.assertEqual((self.captures, self.uploads), (1, 1))
        self.assertEqual(cycle.read_state(self.journal), self.state)

    def test_retry_uses_same_ciphertext(self):
        self.fail = True
        self.assertEqual(self.run_asset(), "failed")
        self.state = cycle.read_state(self.journal)
        self.fail = False
        self.assertEqual(self.run_asset(), "verified")
        self.assertEqual((self.captures, self.uploads), (1, 2))

    def test_crash_after_capture(self):
        self.state["assets"]["postgres"] = {"status": "capturing", "baseline": [], "attempts": 1}
        self.write("postgres")
        self.assertEqual(self.run_asset(), "verified")
        self.assertEqual(self.captures, 0)

    def test_retry_bound_and_independent_asset(self):
        self.fail = True
        for _ in range(3):
            self.assertEqual(self.run_asset(), "failed")
        self.assertEqual(self.run_asset(), "blocked")
        self.fail = False
        self.assertEqual(self.run_asset("k3s"), "verified")
        self.assertEqual(self.captures, 2)

    def test_modified_artifact_refused(self):
        self.fail = True
        self.assertEqual(self.run_asset(), "failed")
        self.write("postgres").write_bytes(b"modified")
        self.fail = False
        self.assertEqual(self.run_asset(), "failed")
        self.assertEqual(self.uploads, 1)

    def test_ambiguous_capture_refused(self):
        self.state["assets"]["postgres"] = {"status": "capturing", "baseline": [], "attempts": 1}
        self.write("postgres")
        self.write("postgres", "b")
        self.assertEqual(self.run_asset(), "failed")
        self.assertEqual(self.uploads, 0)

    def test_symlink_refused(self):
        name = "postgres-20261216T180000Z-" + "a" * 32 + ".tar.gpg"
        (self.writer / name).symlink_to(self.journal)
        self.state["assets"]["postgres"] = {"status": "capturing", "baseline": [], "attempts": 1}
        self.assertEqual(self.run_asset(), "failed")
        self.assertEqual(self.uploads, 0)


    def test_delayed_get_does_not_reset_capture_due(self):
        # Successful transfer from a 13h-old point must not postpone next capture.
        self.fail = True
        self.assertEqual(self.run_asset(), "failed")
        self.fail = False
        later = PUBLISHED + 13 * 3600
        self.assertEqual(cycle.run_asset("postgres", self.state, self.journal, self.writer,
            self.capture, self.upload, lambda: later), "verified")
        self.assertEqual(self.captures, 1)

        def fresh_capture(asset):
            self.captures += 1
            stamp = datetime.fromtimestamp(later, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            p = self.writer / (asset + "-" + stamp + "-" + "b" * 32 + ".tar.gpg")
            p.write_bytes(b"new synthetic ciphertext")
            p.chmod(0o600)

        self.assertEqual(cycle.run_asset("postgres", self.state, self.journal, self.writer,
            fresh_capture, self.upload, lambda: later), "verified")
        self.assertEqual(self.captures, 2)
        self.assertEqual(cycle.run_asset("postgres", self.state, self.journal, self.writer,
            fresh_capture, self.upload, lambda: later), "not_due")

    def test_invalid_verified_clock_does_not_block_other_asset(self):
        self.assertEqual(self.run_asset(), "verified")
        self.state["assets"]["postgres"]["verified_at"] = PUBLISHED - 1
        self.assertEqual(self.run_asset(), "invalid")
        self.assertEqual(self.run_asset("k3s"), "verified")

    def test_future_publication_no_upload(self):
        self.state["assets"]["postgres"] = {"status": "capturing", "baseline": [], "attempts": 1}
        self.write("postgres")
        self.assertEqual(cycle.run_asset("postgres", self.state, self.journal, self.writer,
            self.capture, self.upload, lambda: PUBLISHED - 1), "failed")
        self.assertEqual(self.uploads, 0)

if __name__ == "__main__":
    unittest.main()
