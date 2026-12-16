import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("cycle", Path(__file__).parents[1] /
    "scripts/vps-m6-backup-cycle.py")
cycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cycle)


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
            self.capture, self.upload, lambda: 100000)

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


if __name__ == "__main__":
    unittest.main()
