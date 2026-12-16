import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/vps-m6-k3s-sqlite-drill.py"
SPEC = importlib.util.spec_from_file_location("m6_sqlite_drill", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class K3sSQLiteDrillTests(unittest.TestCase):
    def test_consistent_copy_does_not_change_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "state.db"
            with closing(sqlite3.connect(source)) as db:
                db.execute("CREATE TABLE kine (id INTEGER PRIMARY KEY, value BLOB)")
                db.execute("INSERT INTO kine VALUES (1, ?)", (b"synthetic",))
                db.commit()
            before = source.read_bytes()
            result = MODULE.drill(source)
            self.assertEqual(result["kine_rows"], 1)
            self.assertFalse(result["full_k3s_boot"])
            self.assertFalse(result["external_backup"])
            self.assertEqual(source.read_bytes(), before)

    def test_empty_kine_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "state.db"
            with closing(sqlite3.connect(source)) as db:
                db.execute("CREATE TABLE kine (id INTEGER PRIMARY KEY)")
                db.commit()
            with self.assertRaises(RuntimeError):
                MODULE.drill(source)

    def test_missing_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                MODULE.drill(Path(tmp) / "missing.db")


if __name__ == "__main__":
    unittest.main()
