import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("transport", Path(__file__).resolve().parents[1] / "scripts/vps-m6-r2-transport.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Fake:
    def __init__(self, corrupt=False):
        self.objects = {}
        self.corrupt = corrupt
    def put_object(self, **kw):
        self.objects[kw["Key"]] = kw
    def get_object(self, **kw):
        x = self.objects[kw["Key"]]
        return {"Body": io.BytesIO(x["Body"] + (b"x" if self.corrupt else b"")),
                "Metadata": x["Metadata"]}

class Tests(unittest.TestCase):
    def test_round_trip(self):
        c = Fake()
        key, digest = m.transfer(c, "m6-synthetic", b"ciphertext-fixture")
        self.assertTrue(key.startswith(m.PREFIX))
        self.assertEqual(digest, m.sha(b"ciphertext-fixture"))
        self.assertEqual(c.objects[key]["Metadata"]["scope"], "synthetic")
    def test_unique_keys(self):
        c = Fake()
        self.assertNotEqual(m.transfer(c,"m6-synthetic",b"x")[0], m.transfer(c,"m6-synthetic",b"x")[0])
    def test_corrupt(self):
        with self.assertRaises(RuntimeError):
            m.transfer(Fake(True), "m6-synthetic", b"x")
    def test_invalid_bucket(self):
        with self.assertRaises(ValueError):
            m.transfer(Fake(), "https://evil.invalid", b"x")
    def test_empty(self):
        with self.assertRaises(ValueError):
            m.transfer(Fake(), "m6-synthetic", b"")
    def test_invalid_fingerprint(self):
        with self.assertRaises(ValueError):
            m.encrypt(b"x", "short", Path("."))
    @patch.object(m.subprocess, "run")
    def test_secret_keyring_rejected(self, run):
        run.return_value.stdout = b"sec:fixture\n"
        with self.assertRaises(ValueError):
            m.encrypt(b"x", "A"*40, Path("."))
        self.assertEqual(run.call_count, 1)

if __name__ == "__main__":
    unittest.main()
