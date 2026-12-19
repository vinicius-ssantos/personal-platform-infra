import importlib.util
import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "vps_m8_restore_rdb_local", Path(__file__).parents[1] / "scripts" / "vps-m8-restore-rdb-local.py")
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)


class M8LocalRestoreTests(unittest.TestCase):
    def test_recovery_key_env_reads_only_the_named_setting(self):
        key = b"synthetic-key-material"
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "TOKEN_METADATA=not-read\n"
                "TOKEN_CONTENT=not-read\n"
                + restore.RECOVERY_KEY_ENV + "=" + base64.b64encode(key).decode() + "\n",
                encoding="utf-8")
            self.assertEqual(restore.read_recovery_key_from_env(env_file), key)

    def test_recovery_key_env_rejects_duplicate_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            encoded = base64.b64encode(b"synthetic").decode()
            env_file.write_text(
                f"{restore.RECOVERY_KEY_ENV}={encoded}\n"
                f"{restore.RECOVERY_KEY_ENV}={encoded}\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unable to load"):
                restore.read_recovery_key_from_env(env_file)

    def test_aggregate_requires_revocation_and_no_active_refresh(self):
        self.assertEqual(restore.parse_counts(b"1|0|1"), {
            "access_tokens": 1, "active_refresh_grants": 0, "revoked_families": 1})

    def test_aggregate_rejects_active_refresh(self):
        with self.assertRaisesRegex(ValueError, "did not match"):
            restore.parse_counts(b"1|1|1")

    def test_aggregate_rejects_missing_revocation_marker(self):
        with self.assertRaisesRegex(ValueError, "did not match"):
            restore.parse_counts(b"1|0|0")

    def test_aggregate_rejects_non_numeric_response(self):
        with self.assertRaisesRegex(ValueError, "response invalid"):
            restore.parse_counts(b"secret|0|1")

    def test_recovery_home_checks_only_pinned_fingerprint_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            home.chmod(0o700)
            fpr_line = ("fpr:::::::::" + restore.RECOVERY_FINGERPRINT).encode()
            runner = lambda *a, **k: SimpleNamespace(stdout=fpr_line)
            self.assertEqual(restore.verify_recovery_home(home, runner), home)

    def test_recovery_home_rejects_wrong_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            home.chmod(0o700)
            runner = lambda *a, **k: SimpleNamespace(stdout=b"fpr:::::::::" + b"0" * 40)
            with self.assertRaisesRegex(ValueError, "pinned recovery key"):
                restore.verify_recovery_home(home, runner)

    def test_restore_script_pins_no_network_container_and_tmpfs(self):
        source = Path(__file__).parents[1] / "scripts" / "vps-m8-restore-rdb-local.py"
        text = source.read_text(encoding="utf-8")
        self.assertIn('"--network", "none"', text)
        self.assertIn('"--read-only"', text)
        self.assertIn('"--tmpfs", "/data:rw,nosuid,nodev,mode=0700,uid=999,gid=999,size=32m"', text)
        self.assertIn('"--pull=never"', text)


if __name__ == "__main__":
    unittest.main()
