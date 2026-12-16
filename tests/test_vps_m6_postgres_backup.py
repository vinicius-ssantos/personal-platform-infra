import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "pgbackup", Path(__file__).resolve().parents[1] / "scripts/vps-m6-postgres-backup.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def info(self):
        return {"databases": ["m5_a", "m5_b", "postgres"], "disabled_databases": 0,
                "external_tablespaces": 0, "replication_slots": 0, "roles": 3,
                "version": "170005"}

    def test_inventory_accepts_expected_topology(self):
        with patch.object(m, "sql", return_value=json.dumps(self.info())):
            self.assertEqual(m.inventory(), self.info())

    def test_inventory_refuses_unqualified_topology(self):
        for field, val in (("external_tablespaces", 1), ("replication_slots", 1),
                           ("disabled_databases", 1), ("version", "160001"),
                           ("databases", ["postgres", "m5_a", "../bad"])):
            with self.subTest(field=field), patch.object(
                    m, "sql", return_value=json.dumps(dict(self.info(), **{field: val}))):
                with self.assertRaises(ValueError):
                    m.inventory()

    def fixture(self, args, *a):
        if "pg_dumpall" in args:
            return b"synthetic role definitions"
        if "pg_dump" in args:
            return b"PGDMPsynthetic"
        return b"# synthetic configuration"

    def test_capture_includes_roles_databases_and_config(self):
        with patch.object(m, "inventory", return_value=self.info()), patch.object(
                m, "bounded_command", side_effect=self.fixture):
            files, info = m.capture()
        self.assertEqual(info, self.info())
        self.assertEqual(set(files), {"globals.sql", "databases/m5_a.dump",
            "databases/m5_b.dump", "databases/postgres.dump", "config/postgresql.conf",
            "config/pg_hba.conf", "config/pg_ident.conf", "config/postgresql.auto.conf",
            "inventory.json"})

    def test_invalid_dump_refused(self):
        with patch.object(m, "inventory", return_value=self.info()), patch.object(
                m, "bounded_command", return_value=b"bad dump"):
            with self.assertRaisesRegex(RuntimeError, "invalid PostgreSQL"):
                m.capture()

    def test_drift_refused(self):
        with patch.object(m, "inventory", side_effect=[self.info(), dict(self.info(), roles=4)]), patch.object(
                m, "bounded_command", side_effect=self.fixture):
            with self.assertRaisesRegex(RuntimeError, "topology changed"):
                m.capture()

    def test_total_bound(self):
        with patch.object(m, "MAX_TOTAL", 30), patch.object(
                m, "inventory", return_value=self.info()), patch.object(
                m, "bounded_command", side_effect=self.fixture):
            with self.assertRaisesRegex(ValueError, "oversized"):
                m.capture()

    def test_stream_limit_and_timeout(self):
        self.assertEqual(m.bounded_command([sys.executable, "-c", "print('ok')"], 8), b"ok\n")
        with self.assertRaisesRegex(ValueError, "exceeds"):
            m.bounded_command([sys.executable, "-c", "print('x'*100)"], 8)
        with self.assertRaises(TimeoutError):
            m.bounded_command([sys.executable, "-c", "import time; time.sleep(3)"], 8, 0.1)


if __name__ == "__main__":
    unittest.main()
