import io
import hashlib
import importlib.util
import tempfile
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "vps_m8_redis_backup", Path(__file__).parents[1] / "scripts" / "vps-m8-redis-backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


RECIPIENT = backup.RECOVERY_RECIPIENT
RDB = b"REDIS0011\xff" + b"fixture-rdb"


def deployment():
    return {
        "metadata": {"name": "m8-gateway-redis", "namespace": "mcp"},
        "spec": {
            "replicas": 1,
            "template": {"spec": {"containers": [{
                "image": backup.IMAGE,
                "args": ["redis-server", "--bind", "0.0.0.0", "--save", "",
                    "--appendonly", "no", "--protected-mode", "yes", "--requirepass",
                    "$(REDIS_PASSWORD)"],
                "env": [{"name": "REDIS_PASSWORD", "valueFrom": {"secretKeyRef": {
                    "name": backup.SECRET_NAME, "key": "REDIS_PASSWORD"}}}],
            }], "volumes": []}},
        },
        "status": {"readyReplicas": 1},
    }


class FakeProcess:
    def __init__(self, data, code=0):
        self.stdout = io.BytesIO(data)
        self.code = code

    def wait(self, timeout=None):
        return self.code

    def poll(self):
        return self.code

    def kill(self):
        self.code = -9


class FakeR2Body(io.BytesIO):
    pass


class FakeR2Client:
    def __init__(self, data, digest=None):
        self.data = data
        self.digest = digest or hashlib.sha256(data).hexdigest()

    def get_object(self, Bucket, Key):
        return {"Body": FakeR2Body(self.data), "ContentLength": len(self.data),
                "Metadata": {"sha256": self.digest, "scope": "m8-gateway-redis"}}


class M8RedisBackupTests(unittest.TestCase):
    def test_expected_deployment_passes_without_materializing_secret(self):
        self.assertTrue(backup.verify_deployment(deployment()))

    def test_wrong_deployment_image_is_rejected(self):
        obj = deployment()
        obj["spec"]["template"]["spec"]["containers"][0]["image"] = "redis:latest"
        with self.assertRaisesRegex(ValueError, "unexpected Redis image"):
            backup.verify_deployment(obj)

    def test_wrong_secret_reference_is_rejected(self):
        obj = deployment()
        obj["spec"]["template"]["spec"]["containers"][0]["env"][0]["valueFrom"]["secretKeyRef"]["name"] = "other"
        with self.assertRaisesRegex(ValueError, "expected Secret reference"):
            backup.verify_deployment(obj)

    def test_rdb_header_and_bound(self):
        self.assertEqual(backup.validate_rdb(RDB), __import__("hashlib").sha256(RDB).hexdigest())
        with self.assertRaisesRegex(ValueError, "invalid RDB header"):
            backup.validate_rdb(b"not-a-redis-file")
        with self.assertRaisesRegex(ValueError, "safe bound"):
            backup.validate_rdb(b"REDIS0011" + b"x" * backup.MAX_RDB)

    def test_capture_uses_pod_secret_in_process_and_only_streams_rdb(self):
        calls = []
        def popen(command, **kwargs):
            calls.append((command, kwargs))
            return FakeProcess(RDB)
        captured = backup.capture_rdb(kubectl=["kubectl"], popen=popen)
        self.assertEqual(captured, RDB)
        self.assertIn("deployment/m8-gateway-redis", calls[0][0])
        shell = calls[0][0][-1]
        self.assertIn('REDISCLI_AUTH="$REDIS_PASSWORD"', shell)
        self.assertIn("mktemp /dev/shm/m8-gateway-rdb.", shell)
        self.assertIn('--rdb "$snapshot"', shell)
        self.assertIn('trap \'rm -f "$snapshot"\'', shell)
        self.assertIn('cat "$snapshot"', shell)
        self.assertIs(calls[0][1]["stderr"], subprocess.DEVNULL)

    def test_capture_rejects_failed_remote_command(self):
        with self.assertRaisesRegex(ValueError, "capture failed"):
            backup.capture_rdb(kubectl=["kubectl"], popen=lambda *a, **k: FakeProcess(RDB, 1))

    def test_encrypt_requires_public_only_keyring_and_pinned_recipient(self):
        calls = []
        def runner(command, **kwargs):
            calls.append(command)
            if "--list-secret-keys" in command:
                return SimpleNamespace(stdout=b"pub:...")
            if "--list-public-keys" in command:
                return SimpleNamespace(stdout=("fpr:::::::::" + RECIPIENT).encode())
            return SimpleNamespace(stdout=b"ciphertext")
        self.assertEqual(backup.encrypt_rdb(RDB, "/keyring", RECIPIENT, runner), b"ciphertext")
        self.assertIn("--encrypt", calls[-1])
        self.assertNotIn("--decrypt", calls[-1])

    def test_encrypt_rejects_keyring_with_secret_key(self):
        def runner(command, **kwargs):
            return SimpleNamespace(stdout=b"sec:...")
        with self.assertRaisesRegex(ValueError, "must not contain private keys"):
            backup.encrypt_rdb(RDB, "/keyring", RECIPIENT, runner)

    def test_encrypt_rejects_unknown_recipient(self):
        with self.assertRaisesRegex(ValueError, "invalid recovery recipient"):
            backup.encrypt_rdb(RDB, "/keyring", "bad", lambda *a, **k: None)

    def test_download_checks_hash_and_writes_only_ciphertext(self):
        object_key = "vps-m6/recovery/m8-gateway-redis/20261219T050045Z-" + "a" * 32 + ".rdb.gpg"
        ciphertext = b"encrypted-only"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            directory.chmod(0o700)
            destination = directory / "backup.rdb.gpg"
            result = backup.download_ciphertext(FakeR2Client(ciphertext), "bucket",
                object_key, destination, lambda p: p.resolve())
            self.assertEqual(destination.read_bytes(), ciphertext)
            self.assertEqual(result["sha256"], hashlib.sha256(ciphertext).hexdigest())
            self.assertEqual(result["bytes"], len(ciphertext))

    def test_download_rejects_hash_mismatch_and_removes_partial_file(self):
        object_key = "vps-m6/recovery/m8-gateway-redis/20261219T050045Z-" + "a" * 32 + ".rdb.gpg"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            directory.chmod(0o700)
            destination = directory / "backup.rdb.gpg"
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                backup.download_ciphertext(FakeR2Client(b"cipher", "0" * 64), "bucket",
                    object_key, destination, lambda p: p.resolve())
            self.assertFalse(destination.exists())

    def test_download_does_not_overwrite_existing_file(self):
        object_key = "vps-m6/recovery/m8-gateway-redis/20261219T050045Z-" + "a" * 32 + ".rdb.gpg"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            directory.chmod(0o700)
            destination = directory / "backup.rdb.gpg"
            destination.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                backup.download_ciphertext(FakeR2Client(b"cipher"), "bucket",
                    object_key, destination, lambda p: p.resolve())
            self.assertEqual(destination.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
