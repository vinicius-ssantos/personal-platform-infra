import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "backup", Path(__file__).resolve().parents[1] / "scripts/vps-m6-k3s-backup.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class FakeR2:
    def __init__(self, corrupt=False, used=0):
        self.objects = {}
        self.corrupt = corrupt
        self.used = used

    def list_objects_v2(self, **kw):
        return {"IsTruncated": False, "Contents": [{"Size": self.used}]}

    def put_object(self, **kw):
        assert kw["Bucket"] == m.BUCKET and kw["IfNoneMatch"] == "*"
        assert kw["Key"] not in self.objects
        self.objects[kw["Key"]] = kw

    def get_object(self, **kw):
        value = self.objects[kw["Key"]]
        data = value["Body"]
        if self.corrupt:
            data = b"x" * len(data)
        return {"Body": io.BytesIO(data), "ContentLength": len(data),
                "Metadata": value["Metadata"]}


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.config = self.root / "config"
        self.unit = self.root / "unit"
        self.state = self.root / "state"
        self.keyring = self.root / "public"
        self.db = self.data / "server/db/state.db"
        self.db.parent.mkdir(parents=True)
        for p in (self.config, self.unit, self.state, self.keyring):
            p.mkdir(mode=0o700)
        (self.data / "server/token").write_bytes(b"synthetic-token\n")
        (self.config / "config.yaml").write_text("secrets-encryption: true\n")
        (self.unit / "k3s.service").write_text("[Service]\nExecStart=/usr/local/bin/k3s server\n")
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE kine (id INTEGER PRIMARY KEY, value BLOB)")
            db.execute("INSERT INTO kine(value) VALUES (?)", (b"synthetic-record",))

    def args(self):
        return (self.data, self.config, self.unit, self.state, self.keyring,
                "A"*40, "k3s version fixture")

    def test_archive_integrity(self):
        with patch.object(m, "encrypt", side_effect=lambda data, *_: data):
            plain = m.capture(*self.args())
        with tarfile.open(fileobj=io.BytesIO(plain)) as archive:
            manifest = json.load(archive.extractfile("manifest.json"))
            self.assertEqual(manifest["asset"], "k3s-sqlite")
            for name, info in manifest["members"].items():
                data = archive.extractfile(name).read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), info["sha256"])
                self.assertEqual(len(data), info["bytes"])
            self.assertEqual(archive.extractfile("server/token").read(), b"synthetic-token\n")
            self.assertIn("server/db/state.db", archive.getnames())
        self.assertEqual(list(self.state.iterdir()), [])

    def test_missing_token(self):
        (self.data / "server/token").unlink()
        with self.assertRaises(FileNotFoundError):
            m.capture(*self.args())

    def test_token_symlink_escape(self):
        token = self.data / "server/token"
        token.unlink()
        token.symlink_to(self.unit / "k3s.service")
        with self.assertRaisesRegex(ValueError, "escapes"):
            m.capture(*self.args())

    def test_config_drift(self):
        real = m.snapshot_db
        def changed(src, dst):
            real(src, dst)
            (self.config / "config.yaml").write_text("secrets-encryption: false\n")
        with patch.object(m, "snapshot_db", side_effect=changed):
            with self.assertRaisesRegex(RuntimeError, "changed during"):
                m.capture(*self.args())
        self.assertEqual(list(self.state.iterdir()), [])

    def test_nonstandard_config_refused(self):
        (self.config / "config.yaml").write_text("datastore-endpoint: example\n")
        with self.assertRaisesRegex(ValueError, "nonstandard"):
            m.capture(*self.args())

    def test_empty_kine_refused(self):
        with sqlite3.connect(self.db) as db:
            db.execute("DELETE FROM kine")
        with self.assertRaisesRegex(RuntimeError, "Kine table empty"):
            m.capture(*self.args())

    def test_oversized_snapshot_refused(self):
        with patch.object(m, "MAX_DB", 1):
            with self.assertRaisesRegex(ValueError, "operational limit"):
                m.capture(*self.args())

    def test_local_mode_and_unique(self):
        a = m.store_local(self.state, b"ciphertext")
        b = m.store_local(self.state, b"ciphertext")
        self.assertNotEqual(a, b)
        self.assertEqual(a.stat().st_mode & 0o777, 0o600)
        self.assertEqual(a.read_bytes(), b"ciphertext")

    def test_local_budget(self):
        m.store_local(self.state, b"ciphertext")
        with patch.object(m, "MAX_LOCAL", 10):
            with self.assertRaisesRegex(RuntimeError, "local ciphertext budget"):
                m.store_local(self.state, b"second")

    def test_local_symlink_refused(self):
        (self.state / "bad").symlink_to(self.db)
        with self.assertRaisesRegex(ValueError, "unexpected entry"):
            m.store_local(self.state, b"ciphertext")

    def test_upload_roundtrip(self):
        name = "k3s-20261216T000000Z-" + "a"*32 + ".tar.gpg"
        c = FakeR2()
        r = m.upload(c, b"ciphertext", name)
        self.assertEqual(r["object"], m.PREFIX + name)
        self.assertEqual(r["sha256"], m.digest(b"ciphertext"))

    def test_upload_corruption(self):
        with self.assertRaisesRegex(RuntimeError, "verification failed"):
            m.upload(FakeR2(corrupt=True), b"ciphertext",
                     "k3s-20261216T000000Z-" + "a"*32 + ".tar.gpg")

    def test_upload_over_budget(self):
        c = FakeR2(used=m.transport.BUCKET_BUDGET_BYTES)
        with self.assertRaisesRegex(RuntimeError, "budget exceeded"):
            m.upload(c, b"ciphertext", "k3s-20261216T000000Z-" + "a"*32 + ".tar.gpg")
        self.assertFalse(c.objects)

    def test_wrong_account_refused(self):
        with patch.dict(os.environ, {"R2_ACCOUNT_ID": "a"*32,
                                     "R2_ACCESS_KEY_ID": "fixture", "R2_SECRET_ACCESS_KEY": "fixture"}):
            with self.assertRaisesRegex(ValueError, "dedicated R2"):
                m.r2_client()

    @unittest.skipUnless(Path("/usr/bin/gpg").is_file(), "GPG unavailable")
    def test_real_gpg_and_separate_keyrings(self):
        recovery = self.root / "recovery"
        recovery.mkdir(mode=0o700)
        base = ["/usr/bin/gpg", "--homedir", str(recovery), "--batch", "--no-tty",
                "--pinentry-mode", "loopback", "--passphrase", ""]
        def gpg(args, data=None):
            return subprocess.run(base+args, input=data, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, check=True, timeout=30).stdout
        try:
            gpg(["--quick-generate-key", "Disposable K3s backup test", "ed25519", "cert", "1d"])
            fp = next(x.split(":")[9] for x in gpg(["--with-colons", "--list-keys"]).decode().splitlines()
                      if x.startswith("fpr:"))
            gpg(["--quick-add-key", fp, "cv25519", "encr", "1d"])
            subprocess.run(["/usr/bin/gpg", "--homedir", str(self.keyring), "--batch", "--import"],
                           input=gpg(["--export", fp]), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=True, timeout=30)
            encrypted = m.capture(*self.args()[:-2], fp, "fixture")
            self.assertNotIn(b"synthetic-token", encrypted)
            plain = gpg(["--decrypt"], encrypted)
            with tarfile.open(fileobj=io.BytesIO(plain)) as archive:
                self.assertEqual(archive.extractfile("server/token").read(), b"synthetic-token\n")
            with self.assertRaises(ValueError):
                m.encrypt(plain, recovery, fp)
        finally:
            for home in (self.keyring, recovery):
                subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=10)


if __name__ == "__main__":
    unittest.main()
