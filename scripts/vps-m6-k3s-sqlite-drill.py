#!/usr/bin/env python3
"""Read-only K3s SQLite snapshot/copy integrity drill (not disaster recovery)."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def check(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed")
        count = db.execute("SELECT count(*) FROM kine").fetchone()[0]
        if count <= 0:
            raise RuntimeError("Kine table empty")
        return count


def drill(source):
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("SQLite source is not a regular file")
    old_umask = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="m6-k3s-drill-") as tmp:
            snapshot = Path(tmp) / "snapshot.db"
            restored = Path(tmp) / "restored.db"
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as src:
                with closing(sqlite3.connect(snapshot, timeout=15)) as dst:
                    src.backup(dst, pages=128, sleep=0.1)
            count = check(snapshot)
            shutil.copyfile(snapshot, restored)
            if check(restored) != count:
                raise RuntimeError("Isolated copy row count mismatch")
            return {"result": "PASS_K3S_SQLITE_ONLINE_BACKUP_ISOLATED_COPY",
                    "bytes": snapshot.stat().st_size, "kine_rows": count,
                    "production_mutation": False, "full_k3s_boot": False,
                    "external_backup": False}
    finally:
        os.umask(old_umask)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path,
                        default=Path("/var/lib/rancher/k3s/server/db/state.db"))
    args = parser.parse_args()
    print(json.dumps(drill(args.source)))
