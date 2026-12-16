import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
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
    def list_objects_v2(self, **kw):
        return {"IsTruncated": False, "Contents": [{"Size": len(x["Body"])} for x in self.objects.values()]}
    def put_object(self, **kw):
        assert kw["IfNoneMatch"] == "*"
        if kw["Key"] in self.objects:
            raise RuntimeError("precondition failed")
        self.objects[kw["Key"]] = kw
    def get_object(self, **kw):
        x = self.objects[kw["Key"]]
        return {"Body": io.BytesIO(x["Body"] + (b"x" if self.corrupt else b"")),
                "Metadata": x["Metadata"], "ContentLength": len(x["Body"])}

class Tests(unittest.TestCase):
    def test_round_trip(self):
        c = Fake()
        key, digest = m.transfer(c, "m6-synthetic", b"ciphertext-fixture")
        self.assertTrue(key.startswith(m.PREFIX))
        self.assertEqual(digest, m.sha(b"ciphertext-fixture"))
        self.assertEqual(c.objects[key]["Metadata"]["scope"], "synthetic")
    def test_conditional_replay_and_conflict(self):
        c = Fake()
        key = m.PREFIX + "fixed.gpg"
        data = b"same"
        first = m.put_verified(c, "m6-synthetic", key, data, m.sha(data), "synthetic", 64)
        self.assertFalse(first["reconciled_put"])
        again = m.put_verified(c, "m6-synthetic", key, data, m.sha(data), "synthetic", 64)
        self.assertTrue(again["reconciled_put"])
        with self.assertRaisesRegex(RuntimeError, "reconcile object"):
            m.put_verified(c, "m6-synthetic", key, b"other", m.sha(b"other"), "synthetic", 64)
        self.assertEqual(c.objects[key]["Body"], data)

    def test_uncertain_put_reconciled_without_retry(self):
        class Uncertain(Fake):
            calls = 0
            def put_object(self, **kw):
                self.calls += 1
                super().put_object(**kw)
                raise TimeoutError("simulated response loss")
        c = Uncertain()
        data = b"fixture"
        result = m.put_verified(c, "m6-synthetic", m.PREFIX+"lost.gpg",
                                data, m.sha(data), "synthetic", 64)
        self.assertTrue(result["reconciled_put"])
        self.assertEqual(c.calls, 1)

    def test_uncertain_put_missing_object_fails(self):
        class Missing(Fake):
            calls = 0
            def put_object(self, **kw):
                self.calls += 1
                raise TimeoutError("simulated no write")
        c = Missing()
        with self.assertRaisesRegex(RuntimeError, "reconcile object"):
            m.put_verified(c, "m6-synthetic", m.PREFIX+"missing.gpg",
                           b"x", m.sha(b"x"), "synthetic", 64)
        self.assertEqual(c.calls, 1)

    def test_metadata_scope_conflict(self):
        c = Fake()
        key = m.PREFIX+"scope.gpg"
        data = b"same"
        m.put_verified(c, "m6-synthetic", key, data, m.sha(data), "synthetic", 64)
        with self.assertRaisesRegex(RuntimeError, "verification failed"):
            m.put_verified(c, "m6-synthetic", key, data, m.sha(data), "other", 64)
        self.assertEqual(c.objects[key]["Metadata"]["scope"], "synthetic")

    def test_refuse_unsafe_key_and_wrong_hash(self):
        c = Fake()
        for key, digest in [(m.PREFIX+"../escape.gpg",m.sha(b"x")),
                            (m.PREFIX+"safe.gpg","0"*64)]:
            with self.assertRaises(ValueError):
                m.put_verified(c, "m6-synthetic", key, b"x", digest, "synthetic", 64)
        self.assertFalse(c.objects)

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
    def test_budget_exceeded(self):
        c = Fake()
        c.list_objects_v2 = lambda **kw: {"IsTruncated": False, "Contents": [{"Size": m.BUCKET_BUDGET_BYTES}]}
        with self.assertRaisesRegex(RuntimeError, "budget exceeded"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_budget_paginated(self):
        c = Fake()
        def page(**kw):
            if "ContinuationToken" not in kw:
                return {"IsTruncated": True, "NextContinuationToken": "p2", "Contents": [{"Size": m.BUCKET_BUDGET_BYTES-1}]}
            self.assertEqual(kw["ContinuationToken"], "p2")
            return {"IsTruncated": False, "Contents": [{"Size": 1}]}
        c.list_objects_v2 = page
        with self.assertRaisesRegex(RuntimeError, "budget exceeded"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_inventory_error_fails_closed(self):
        c = Fake()
        def fail(**kw):
            raise RuntimeError("listing denied")
        c.list_objects_v2 = fail
        with self.assertRaisesRegex(RuntimeError, "listing denied"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_invalid_pagination_fails_closed(self):
        c = Fake()
        c.list_objects_v2 = lambda **kw: {"IsTruncated": True, "NextContinuationToken": "same"}
        with self.assertRaisesRegex(RuntimeError, "pagination"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_invalid_size_fails_closed(self):
        c = Fake()
        c.list_objects_v2 = lambda **kw: {"IsTruncated": False, "Contents": [{"Size": -1}]}
        with self.assertRaisesRegex(RuntimeError, "invalid R2 object size"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_page_limit_fails_closed(self):
        c = Fake()
        pages = iter(str(i) for i in range(m.MAX_LIST_PAGES))
        c.list_objects_v2 = lambda **kw: {"IsTruncated": True, "NextContinuationToken": next(pages)}
        with self.assertRaisesRegex(RuntimeError, "page limit"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    def test_budget_refuses_oversize_even_when_empty(self):
        with self.assertRaises(ValueError):
            m.require_upload_budget(Fake(), "m6-synthetic", m.BUCKET_BUDGET_BYTES + 1)

    def test_invalid_contents_fails_closed(self):
        c = Fake()
        c.list_objects_v2 = lambda **kw: {"IsTruncated": False, "Contents": "invalid"}
        with self.assertRaisesRegex(RuntimeError, "invalid R2 inventory contents"):
            m.transfer(c, "m6-synthetic", b"x")
        self.assertFalse(c.objects)

    @unittest.skipUnless(os.name == "posix", "POSIX flock required")
    def test_writer_lock_contention_and_release(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            with m.writer_lock(path):
                inode = (path / "r2-writer.lock").stat().st_ino
                with self.assertRaisesRegex(RuntimeError, "already active"):
                    with m.writer_lock(path):
                        self.fail("second writer entered")
            with m.writer_lock(path):
                self.assertEqual((path / "r2-writer.lock").stat().st_ino, inode)

    @unittest.skipUnless(os.name == "posix", "POSIX flock required")
    def test_writer_lock_rejects_nonprivate_directory(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            path.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "private"):
                with m.writer_lock(path):
                    self.fail("unsafe directory accepted")

    @unittest.skipUnless(os.name == "posix", "POSIX flock required")
    def test_writer_lock_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            target = path / "target"
            target.write_text("unchanged")
            (path / "r2-writer.lock").symlink_to(target)
            with self.assertRaises(OSError):
                with m.writer_lock(path):
                    self.fail("symlink accepted")
            self.assertEqual(target.read_text(), "unchanged")

    @unittest.skipUnless(os.name == "posix", "POSIX flock required")
    def test_writer_lock_releases_on_exception(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                with m.writer_lock(Path(root)):
                    raise RuntimeError("fixture failure")
            with m.writer_lock(Path(root)):
                pass

    def test_invalid_fingerprint(self):
        with self.assertRaises(ValueError):
            m.encrypt(b"x", "short", Path("."))
    @patch.object(m.subprocess, "run")
    def test_secret_keyring_rejected(self, run):
        run.return_value.stdout = b"sec:fixture\n"
        with self.assertRaises(ValueError):
            m.encrypt(b"x", "A"*40, Path("."))
        self.assertEqual(run.call_count, 1)

    @unittest.skipUnless(shutil.which("gpg"), "GPG unavailable")
    def test_real_public_key_ciphertext(self):
        with tempfile.TemporaryDirectory(prefix="m6-gpg-fixture-") as root:
            recovery = Path(root) / "recovery"
            public = Path(root) / "public"
            recovery.mkdir(mode=0o700)
            public.mkdir(mode=0o700)
            base = ["gpg", "--homedir", str(recovery), "--batch", "--no-tty",
                    "--pinentry-mode", "loopback", "--passphrase", ""]
            def gpg(args, data=None):
                return subprocess.run(base + args, input=data, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=30, check=True).stdout
            try:
                gpg(["--quick-generate-key", "M6 disposable synthetic fixture",
                     "ed25519", "cert", "1d"])
                rows = gpg(["--with-colons", "--list-keys"]).decode().splitlines()
                fp = next(x.split(":")[9] for x in rows if x.startswith("fpr:"))
                gpg(["--quick-add-key", fp, "cv25519", "encr", "1d"])
                exported = gpg(["--export", fp])
                subprocess.run(["gpg","--homedir",str(public),"--batch","--import"],
                               input=exported, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=30, check=True)
                payload = b"m6 disposable synthetic content"
                encrypted = m.encrypt(payload, fp, public)
                self.assertNotEqual(encrypted, payload)
                self.assertNotIn(payload, encrypted)
                c = Fake()
                key, digest = m.transfer(c, "m6-synthetic", encrypted)
                ciphertext = c.get_object(Key=key)["Body"].read()
                self.assertEqual(m.sha(ciphertext), digest)
                self.assertEqual(gpg(["--decrypt"], ciphertext), payload)
                with self.assertRaises(ValueError):
                    m.encrypt(payload, fp, recovery)
            finally:
                for home in (public, recovery):
                    subprocess.run(["gpgconf","--homedir",str(home),"--kill","gpg-agent"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=10, check=False)

if __name__ == "__main__":
    unittest.main()
